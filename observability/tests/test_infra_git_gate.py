"""The git gate of infra (docs/apps/git-gate.md): the manifests, the sandbox
policy that lets git reach it, and the pieces that must agree."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
APP = INFRA / "git-gate/app"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def one(path: Path, kind: str) -> dict:
    (found,) = [d for d in docs(path) if d["kind"] == kind]
    return found


def gate() -> dict:
    return one(APP / "deployment.yaml", "Deployment")["spec"]["template"]["spec"]


def test_image_is_a_release_by_digest():
    (c,) = gate()["containers"]
    image = c["image"]
    assert image.startswith("ghcr.io/it3e/tnwks-git-gate:")
    tag, _, digest = image.split(":", 1)[1].partition("@sha256:")
    assert tag.count(".") == 2 and len(digest) == 64


def test_hardened_and_no_service_account_token():
    spec = gate()
    assert spec["automountServiceAccountToken"] is False
    assert spec["securityContext"]["runAsNonRoot"] is True
    (c,) = spec["containers"]
    assert c["securityContext"]["readOnlyRootFilesystem"] is True
    assert c["securityContext"]["capabilities"]["drop"] == ["ALL"]


def test_secrets_are_directory_mounts_that_the_env_names():
    spec = gate()
    (c,) = spec["containers"]
    env = {e["name"]: e["value"] for e in c["env"]}
    mounts = {m["name"]: m for m in c["volumeMounts"]}
    assert all("subPath" not in m for m in mounts.values())
    secrets = {v["name"]: v["secret"] for v in spec["volumes"] if "secret" in v}
    assert secrets["token"]["secretName"] == "github-mcp-app-token"
    assert secrets["terms"]["secretName"] == "write-guard-terms"
    assert env["GATE_TOKEN_FILE"] == mounts["token"]["mountPath"] + "/GITHUB_MCP_TOKEN"
    assert env["GATE_DENYLIST"] == mounts["terms"]["mountPath"] + "/PRIVACY_TERMS"
    assert env["GATE_UPSTREAM_BASE"] == "https://github.com"


def test_gate_has_no_allow_list():
    # The gate serves any repository when GATE_ALLOW is not set: GitHub
    # decides, as for the GitHub MCP tools (docs/apps/git-gate.md).
    (c,) = gate()["containers"]
    assert "GATE_ALLOW" not in {e["name"] for e in c["env"]}
    assert not (APP / "allow-repositories.txt").exists()


def test_workflow_changes_are_allowed_in_tnwks_ops_alone():
    # GATE_ALLOW_WORKFLOWS (gate v0.6.0 on) names the file of the ConfigMap
    # git-gate-allow-workflows, the only generated ConfigMap.
    spec = gate()
    (c,) = spec["containers"]
    env = {e["name"]: e["value"] for e in c["env"]}
    mounts = {m["name"]: m for m in c["volumeMounts"]}
    maps = {v["name"]: v["configMap"]["name"] for v in spec["volumes"] if "configMap" in v}
    assert maps == {"allow-workflows": "git-gate-allow-workflows"}
    assert mounts["allow-workflows"]["readOnly"] is True
    assert env["GATE_ALLOW_WORKFLOWS"] == mounts["allow-workflows"]["mountPath"] + "/allow-workflows"
    gen = yaml.safe_load((APP / "kustomization.yaml").read_text())["configMapGenerator"]
    assert gen == [{"name": "git-gate-allow-workflows", "files": ["allow-workflows=./allow-workflows.txt"]}]
    lines = (APP / "allow-workflows.txt").read_text().splitlines()
    assert [x for x in lines if x.strip() and not x.startswith("#")] == ["iT3E/tnwks-ops"]


def test_only_supervisors_of_infra_and_the_host_reach_it():
    policy = one(APP / "networkpolicy.yaml", "CiliumNetworkPolicy")["spec"]
    (sandboxes, host) = policy["ingress"]
    (sel,) = sandboxes["fromEndpoints"]
    assert sel["matchLabels"]["openshell.ai/boundary-role"] == "supervisor"
    assert sel["matchLabels"]["io.kubernetes.pod.namespace"] == "agents-infra"
    assert host["fromEntities"] == ["host"]
    fqdns = [f["matchName"] for rule in policy["egress"] for f in rule.get("toFQDNs", [])]
    assert fqdns == ["github.com", "api.github.com"]
    dns = [
        n["matchName"]
        for rule in policy["egress"]
        for port in rule.get("toPorts", [])
        for n in port.get("rules", {}).get("dns", [])
    ]
    assert dns == ["github.com", "api.github.com"]


def test_sandbox_policy_lets_git_reach_the_gate_only():
    policy = yaml.safe_load((INFRA / "agent/config/sandbox-policy.yaml").read_text())
    (rule,) = policy["network_policies"].values()
    (endpoint,) = rule["endpoints"]
    service = one(APP / "deployment.yaml", "Service")
    assert endpoint["host"] == f"{service['metadata']['name']}.agents-infra.svc.cluster.local"
    assert endpoint["port"] == service["spec"]["ports"][0]["port"]
    assert {b["path"] for b in rule["binaries"]} == {
        "/usr/bin/git",
        "/usr/lib/git-core/git-remote-http",
    }
    rules = [(r["allow"]["method"], r["allow"]["path"]) for r in endpoint["rules"]]
    assert rules == [("GET", "/**"), ("POST", "/**")]
    config = (INFRA / "agent/config/openclaw.json").read_text()
    assert '"policy": "/home/node/config/sandbox-policy.yaml"' in config
    assert (
        "sandbox-policy.yaml=../config/sandbox-policy.yaml"
        in (INFRA / "agent/app/kustomization.yaml").read_text()
    )
