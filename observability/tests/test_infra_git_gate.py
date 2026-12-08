"""The git gate of infra (docs/apps/git-gate.md): the manifests, the sandbox
policy that lets git reach it, and the pieces that must agree."""

import re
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


def test_allow_list_is_every_repository_the_github_root_names():
    # The entries of local.repositories in the GitHub root, whose key is the
    # name; sops_repositories (names from SOPS) stay off this public list.
    root = (ROOT / "infrastructure/terraform/environments/prod/github/main.tf").read_text()
    block = root.split("\n  repositories = {\n", 1)[1].split("\n  sops_repositories = {\n", 1)[0]
    keys = re.findall(r'^    "?([A-Za-z0-9._-]+)"? = \{$', block, re.MULTILINE)
    lines = (APP / "allow-repositories.txt").read_text().splitlines()
    allow = [x for x in lines if x.strip() and not x.startswith("#")]
    assert len(allow) == len(set(allow))
    assert sorted(allow) == sorted(f"iT3E/{k}" for k in keys)
    assert "iT3E/tnwks-git-gate" in allow


def test_only_supervisors_of_infra_and_the_host_reach_it():
    policy = one(APP / "networkpolicy.yaml", "CiliumNetworkPolicy")["spec"]
    (sandboxes, host) = policy["ingress"]
    (sel,) = sandboxes["fromEndpoints"]
    assert sel["matchLabels"]["openshell.ai/boundary-role"] == "supervisor"
    assert sel["matchLabels"]["io.kubernetes.pod.namespace"] == "agents-infra"
    assert host["fromEntities"] == ["host"]
    fqdns = [f["matchName"] for rule in policy["egress"] for f in rule.get("toFQDNs", [])]
    assert fqdns == ["github.com"]


def test_sandbox_policy_lets_git_reach_the_gate_only():
    policy = yaml.safe_load((INFRA / "agent/config/sandbox-policy.yaml").read_text())
    (rule,) = policy["network_policies"].values()
    (endpoint,) = rule["endpoints"]
    service = one(APP / "deployment.yaml", "Service")
    assert endpoint["host"] == f"{service['metadata']['name']}.agents-infra.svc.cluster.local"
    assert endpoint["port"] == service["spec"]["ports"][0]["port"]
    assert {b["path"] for b in rule["binaries"]} == {"/usr/bin/git", "/usr/lib/git-core/git-remote-http"}
    config = (INFRA / "agent/config/openclaw.json").read_text()
    assert '"policy": "/home/node/config/sandbox-policy.yaml"' in config
    assert "sandbox-policy.yaml=../config/sandbox-policy.yaml" in (INFRA / "agent/app/kustomization.yaml").read_text()
