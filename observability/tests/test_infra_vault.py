"""The vault server and the backup of the infra share
(docs/apps/agent-platform.md, "The vault shares"): the parts of main in the
infra trust domain, with its own share, route, key and repository (R6).
"""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def as_infra(node):
    return yaml.safe_load(yaml.safe_dump(node).replace("agents-main", "agents-infra")
                          .replace("agents/main/", "agents/infra/").replace("main-vault", "infra-vault"))


def test_the_server_and_the_backup_of_infra_are_those_of_main_in_its_trust_domain():
    for part, names in {"vault-server": ("ks.yaml", "app/kustomization.yaml", "app/deployment.yaml",
                                         "app/networkpolicy.yaml"),
                        "vault-backup": ("ks.yaml", "app/kustomization.yaml", "app/backup.yaml")}.items():
        for name in names:
            main = docs(AGENTS / "main" / part / name)
            infra = docs(AGENTS / "infra" / part / name)
            assert [as_infra(d) for d in main] == infra, (part, name)


def test_the_server_writes_the_share_of_infra_and_the_backup_reads_it_to_the_repository_of_infra():
    (deployment,) = [d for d in docs(AGENTS / "infra/vault-server/app/deployment.yaml") if d["kind"] == "Deployment"]
    assert deployment["spec"]["template"]["spec"]["volumes"] == [
        {"name": "vault", "persistentVolumeClaim": {"claimName": "vault-rw"}}]
    (policy,) = [d for d in docs(AGENTS / "infra/vault-backup/app/backup.yaml") if d["kind"] == "SnapshotPolicy"]
    assert policy["spec"]["repository"] == {"kind": "ClusterRepository", "name": "agents-infra"}
    assert policy["spec"]["sources"] == [{"pvc": {"name": "vault-ro"}}]
    (state,) = [d for d in docs(AGENTS / "infra/agent/app/backup.yaml") if d["kind"] == "SnapshotPolicy"]
    assert state["spec"]["repository"] == policy["spec"]["repository"]
    (ks,) = docs(AGENTS / "infra/vault-backup/ks.yaml")
    assert ks["spec"]["dependsOn"] == [{"name": "agents-infra-vault-share"},
                                       {"name": "kopiur-agents-infra-repository"}]
    (ks,) = docs(AGENTS / "infra/vault-server/ks.yaml")
    assert ks["spec"]["dependsOn"] == [{"name": "agents-infra-vault-share"}]


def test_the_server_and_the_backup_are_listed_after_the_share():
    resources = yaml.safe_load((AGENTS / "infra/kustomization.yaml").read_text())["resources"]
    share = resources.index("./vault-share/ks.yaml")
    assert resources.index("./vault-server/ks.yaml") > share
    assert resources.index("./vault-backup/ks.yaml") > share


def test_the_route_takes_the_key_of_infra_and_its_probe_only():
    routes = {r["name"]: r for r in yaml.safe_load(GATEWAY_CONFIG.read_text())["routes"]}
    keys = routes["infra-vault"]["policies"]["apiKey"]["keys"]
    assert [k["metadata"] for k in keys] == [{"client": "infra", "route": "infra-vault"},
                                             {"client": "infra-probe", "route": "infra-vault"}]
    # The hash of the infra agent on its read routes, and of its probe.
    cluster = {k["metadata"]["client"]: k["keyHash"] for k in routes["infra-cluster"]["policies"]["apiKey"]["keys"]}
    assert {k["metadata"]["client"]: k["keyHash"] for k in keys} == cluster
    (target,) = routes["infra-vault"]["backends"][0]["mcp"]["targets"]
    assert target["mcp"]["host"] == "http://vault-server.agents-infra.svc.cluster.local:8080/mcp"


READ_TOOLS = ["read_text_file", "read_multiple_files", "list_directory", "directory_tree", "search_files",
              "get_file_info"]
# The three write tools, since the seed of the share on 2026-12-02.
WRITE_TOOLS = ["write_file", "edit_file", "create_directory"]


def test_the_agent_mounts_the_share_read_only_at_vault_and_indexes_it():
    """The claim vault-ro at /vault, read only on the claim and on each mount,
    with no subPath, in each container that mounts the state volume; the
    index reads its notes and the gateway polls (a write of the vault server
    gives no file event on NFS)."""
    (deployment,) = [d for d in docs(AGENTS / "infra/agent/app/deployment.yaml") if d["kind"] == "Deployment"]
    pod = deployment["spec"]["template"]["spec"]
    (volume,) = [v for v in pod["volumes"] if v["name"] == "vault"]
    assert volume == {"name": "vault", "persistentVolumeClaim": {"claimName": "vault-ro", "readOnly": True}}
    for c in pod["initContainers"] + pod["containers"]:
        mounts = [m for m in c.get("volumeMounts", []) if m["name"] == "vault"]
        if any(m["name"] == "state" for m in c.get("volumeMounts", [])) and c["name"] not in ("values-check",
                                                                                                "prepare", "archive"):
            assert mounts == [{"name": "vault", "mountPath": "/vault", "readOnly": True}], c["name"]
        else:
            assert not mounts, c["name"]
    (agent,) = [c for c in pod["containers"] if c["name"] == "agent"]
    assert {"name": "CHOKIDAR_USEPOLLING", "value": "1"} in agent["env"]
    config = json.loads((AGENTS / "infra/agent/config/openclaw.json").read_text())
    assert config["memory"]["search"]["extraPaths"] == [{"path": "/vault", "pattern": "**/*.md"}]


def test_the_agent_calls_the_nine_tools_of_the_vault_on_its_route_with_its_key():
    """The six read tools, and the three write tools since the seed of the
    share: the nine of the gateway rule, no delete."""
    config = json.loads((AGENTS / "infra/agent/config/openclaw.json").read_text())
    vault = config["mcp"]["servers"]["vault"]
    assert vault["url"] == "http://mcp-gateway.ai.svc.cluster.local:3000/infra-vault/mcp"
    assert vault["headers"] == {"Authorization": "Bearer ${MCP_KEY_INFRA}"}
    assert vault["toolFilter"] == {"include": READ_TOOLS + WRITE_TOOLS}
    names = [f"vault__{t}" for t in READ_TOOLS + WRITE_TOOLS]
    (entry,) = config["agents"]["entries"].values()
    for tools in (entry["tools"]["alsoAllow"], config["tools"]["sandbox"]["tools"]["alsoAllow"]):
        assert [t for t in tools if t.startswith("vault__")] == names


def test_the_seed_of_infra_is_the_seed_of_finance_in_its_trust_domain():
    """The seed Job of finance (test_vault_seed.py) with the names of infra,
    and the decisions of the owner on its findings (SKIP, TAKE). It is
    listed for its run only, after the owner put the infra notes on the
    state volume."""
    def as_infra_seed(node):
        return yaml.safe_load(yaml.safe_dump(node).replace("agents-finance", "agents-infra")
                              .replace("agents/finance/", "agents/infra/"))

    def without_decisions(node):
        for d in node:
            if d["kind"] != "Job":
                continue
            spec = d["spec"]["template"]["spec"]
            for c in spec.get("initContainers", []) + spec["containers"]:
                for e in c.get("env", []):
                    if e["name"] in ("SKIP", "TAKE"):
                        e["value"] = ""
        return node
    for name in ("ks.yaml", "app/kustomization.yaml", "app/job.yaml"):
        finance = docs(AGENTS / "finance/vault-seed" / name)
        infra = docs(AGENTS / "infra/vault-seed" / name)
        assert [as_infra_seed(d) for d in finance] == without_decisions(infra), name
    assert (AGENTS / "infra/vault-seed/app/seed.mjs").read_bytes() == \
        (AGENTS / "finance/vault-seed/app/seed.mjs").read_bytes()
    resources = yaml.safe_load((AGENTS / "infra/kustomization.yaml").read_text())["resources"]
    assert {r for r in resources if "seed" in r} <= {"./vault-seed/ks.yaml"}
