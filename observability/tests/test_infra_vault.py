"""The old vault of the infra agent (docs/apps/agent-platform.md, "The vault
shares"). Its notes are in the workspace since phase 3 of effort 0017, and no
pod mounts the old files any more. They and their nightly snapshot stay until
the owner deletes the export /vault-infra.
"""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def test_the_two_volumes_keep_their_data_and_their_claims():
    volumes = {d["metadata"]["name"]: d["spec"] for d in docs(AGENTS / "infra/vault-share/app/volumes.yaml")}
    claims = {d["metadata"]["name"]: d["spec"] for d in docs(AGENTS / "infra/vault-share/app/claims.yaml")}
    assert set(volumes) == {"nfs-vault-infra-rw", "nfs-vault-infra-ro"}
    assert set(claims) == {"vault-rw", "vault-ro"}
    for name, spec in volumes.items():
        assert spec["persistentVolumeReclaimPolicy"] == "Retain", name
        claim = name.removeprefix("nfs-").replace("-infra", "")
        assert spec["claimRef"] == {"namespace": "agents-infra", "name": claim}
        assert spec["nfs"] == {"server": "10.5.0.3", "path": "/vault-infra", "readOnly": claim == "vault-ro"}
        assert claims[claim]["volumeName"] == name


def test_the_backup_reads_the_old_vault_to_the_repository_of_infra():
    objects = docs(AGENTS / "infra/vault-backup/app/backup.yaml")
    assert [(d["kind"], d["metadata"]["name"]) for d in objects] == [("SnapshotPolicy", "vault"),
                                                                      ("SnapshotSchedule", "vault")]
    policy, schedule = (d["spec"] for d in objects)
    assert policy["repository"] == {"kind": "ClusterRepository", "name": "agents-infra"}
    assert policy["sources"] == [{"pvc": {"name": "vault-ro"}}]
    assert policy["retention"] == {"keepLatest": 3, "keepDaily": 7, "keepWeekly": 4, "keepMonthly": 6}
    # The old files belong to 1000, the user that the export squashes to.
    for context in ("podSecurityContext", "securityContext"):
        user = policy["mover"][context]
        assert (user["runAsNonRoot"], user["runAsUser"], user["runAsGroup"]) == (True, 1000, 1000)
    assert schedule["policyRef"] == {"name": "vault"}
    (state,) = [d for d in docs(AGENTS / "infra/agent/app/backup.yaml") if d["kind"] == "SnapshotPolicy"]
    assert state["spec"]["repository"] == policy["repository"]
    (ks,) = docs(AGENTS / "infra/vault-backup/ks.yaml")
    assert ks["spec"]["dependsOn"] == [{"name": "agents-infra-vault-share"},
                                       {"name": "kopiur-agents-infra-repository"}]
    resources = yaml.safe_load((AGENTS / "infra/kustomization.yaml").read_text())["resources"]
    assert resources.index("./vault-backup/ks.yaml") > resources.index("./vault-share/ks.yaml")


def test_the_agent_mounts_no_old_vault_and_indexes_its_workspace():
    """The notes are in the workspace (the share), and the index reads the
    whole workspace (C7 of the Execution Plan). The gateway polls: a write of
    a sandbox gives no file event on NFS."""
    (deployment,) = [d for d in docs(AGENTS / "infra/agent/app/deployment.yaml") if d["kind"] == "Deployment"]
    pod = deployment["spec"]["template"]["spec"]
    claims = {v["persistentVolumeClaim"]["claimName"] for v in pod["volumes"] if "persistentVolumeClaim" in v}
    assert "workspace-share" in claims
    assert not claims & {"vault-ro", "vault-rw"}
    for c in pod["initContainers"] + pod["containers"]:
        assert not [m for m in c.get("volumeMounts", []) if m["mountPath"].startswith("/vault")], c["name"]
        assert not [e for e in c.get("env", []) if e["name"] == "VAULT"], c["name"]
    (agent,) = [c for c in pod["containers"] if c["name"] == "agent"]
    assert {"name": "CHOKIDAR_USEPOLLING", "value": "1"} in agent["env"]
    config = json.loads((AGENTS / "infra/agent/config/openclaw.json").read_text())
    assert config["memory"]["search"]["extraPaths"] == [{"path": ".", "pattern": "**/*.md"}]


def test_the_agent_has_no_vault_tools_and_its_guidance_names_the_workspace():
    config = json.loads((AGENTS / "infra/agent/config/openclaw.json").read_text())
    assert "vault" not in config["mcp"]["servers"]
    (entry,) = config["agents"]["entries"].values()
    for tools in (entry["tools"]["alsoAllow"], config["tools"]["sandbox"]["tools"]["alsoAllow"]):
        assert [t for t in tools if t.startswith("vault__")] == []
    guidance = (AGENTS / "infra/agent/config/read-guidance.md").read_text()
    assert "vault" not in guidance.lower()
    assert "/sandbox" in guidance
