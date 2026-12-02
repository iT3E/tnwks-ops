"""The vault server and the backup of the infra share
(docs/apps/agent-platform.md, "The vault shares"): the parts of main in the
infra trust domain, with its own share, route, key and repository (R6).
"""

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
