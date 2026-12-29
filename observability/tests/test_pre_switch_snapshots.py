"""The four snapshots right before the switch of the household agents to their
shares (tnwks-coe effort 0017): the three shares and the state volume of the
gateway. This file goes out with household/workspace-snapshots.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HOUSEHOLD = ROOT / "kubernetes/apps/ai/agents/household"
SNAPSHOTS = HOUSEHOLD / "workspace-snapshots"
# Each policy, with its claim and the user that can read it: the user of the
# agent image for the state, the uid that the exports squash to for a share.
POLICIES = {
    "agent-state": ("agent-state", 1000),
    "workspace-coordinator": ("workspace-share-coordinator", 10001),
    "workspace-finance": ("workspace-share-finance", 10001),
    "workspace-health": ("workspace-share-health", 10001),
}


def docs(path):
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc]


def policies():
    """The policies of the nightly snapshots, with the Kustomization of each."""
    found = {}
    for folder, ks in (("agent/app", "agent/ks.yaml"), ("workspace-backup/app", "workspace-backup/ks.yaml")):
        (flux,) = [doc for doc in docs(HOUSEHOLD / ks) if doc["spec"]["path"].endswith(f"/household/{folder}")]
        assert flux["spec"]["targetNamespace"] == "agents-household"
        assert "./backup.yaml" in docs(HOUSEHOLD / folder / "kustomization.yaml")[0]["resources"]
        for doc in docs(HOUSEHOLD / folder / "backup.yaml"):
            if doc["kind"] == "SnapshotPolicy":
                found[doc["metadata"]["name"]] = (flux["metadata"]["name"], doc["spec"])
    return found


def test_there_is_one_pinned_snapshot_of_each_share_and_of_the_state():
    found = docs(SNAPSHOTS / "app/snapshots.yaml")
    assert sorted(doc["spec"]["policyRef"]["name"] for doc in found) == sorted(POLICIES)
    for doc in found:
        assert doc["kind"] == "Snapshot"
        assert doc["metadata"]["name"].startswith(doc["spec"]["policyRef"]["name"] + "-pre-switch-")
        # The snapshot outlives this object and the retention of the policy.
        assert doc["spec"]["deletionPolicy"] == "Retain" and doc["spec"]["pin"] is True


def test_each_policy_reads_its_claim_as_the_nightly_snapshot_does():
    found = policies()
    claims = {doc["metadata"]["name"] for path in ("agent/app/pvc.yaml", "workspace-share/app/claims.yaml")
              for doc in docs(HOUSEHOLD / path) if doc["kind"] == "PersistentVolumeClaim"}
    for name, (claim, user) in POLICIES.items():
        _, spec = found[name]
        assert spec["sources"] == [{"pvc": {"name": claim}}] and claim in claims
        assert spec["repository"] == {"kind": "ClusterRepository", "name": "agents-household"}
        assert spec["mover"]["podSecurityContext"]["runAsUser"] == spec["mover"]["securityContext"]["runAsUser"] == user
        # The live claim: the gateway keeps its volume while the mover reads.
        assert spec["copyMethod"] == "Direct"
        # With ignoreIdenticalSnapshots a run can end with no snapshot to pin.
        assert "files" not in spec


def test_the_snapshots_wait_for_their_policies_and_hold_nothing():
    (flux,) = docs(SNAPSHOTS / "ks.yaml")
    assert flux["spec"]["targetNamespace"] == "agents-household" and flux["spec"]["wait"] is False
    needed = {found[0] for name, found in policies().items() if name in POLICIES}
    assert {entry["name"] for entry in flux["spec"]["dependsOn"]} == needed
    assert "./workspace-snapshots/ks.yaml" in docs(HOUSEHOLD / "kustomization.yaml")[0]["resources"]
