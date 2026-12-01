"""The restore test of the household state (task 6.1 of effort 0007 in
tnwks-coe; kubernetes/apps/ai/agents/household/agent/restore-test/): the
form of the restore test of finance, for agents-household and its own
repository.

- It is a template: the kustomization of agents-household lists it for one
  run only, and only with the name of a real snapshot, never the
  placeholder.
- The Restore reads a snapshot of the household policy into a scratch claim
  of the size and class of the state volume, after the household
  repository, and the check Job waits for the Restore.
- The check Job mounts the scratch claim read only, at the path of the
  agent pod, on the image of the agent, and checks the directory of each
  agent of openclaw.json.
"""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HOUSEHOLD = ROOT / "kubernetes/apps/ai/agents/household"
APP = HOUSEHOLD / "agent/app"
TEST = HOUSEHOLD / "agent/restore-test"
CONFIG = HOUSEHOLD / "agent/config/openclaw.json"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def one(path: Path) -> dict:
    (doc,) = docs(path)
    return doc


def listed() -> bool:
    return "./agent/restore-test/ks.yaml" in yaml.safe_load((HOUSEHOLD / "kustomization.yaml").read_text())["resources"]


def test_the_restore_test_is_never_listed_with_the_placeholder_snapshot():
    name = one(TEST / "restore/restore.yaml")["spec"]["source"]["snapshotRef"]["name"]
    # A nightly snapshot (agent-state-<time>) or the one of step 7 of the
    # move of the finance agent (agent-state-now-<time>, runbook).
    if listed():
        assert re.fullmatch(r"agent-state-(now-)?\d{14}", name), name
    else:
        # The first of the two cleanup changes takes the test out of the
        # list and keeps the name; the second puts the placeholder back.
        assert name == "agent-state-SET-ME" or re.fullmatch(r"agent-state-(now-)?\d{14}", name), name


def test_the_restore_reads_the_household_repository_into_a_scratch_claim():
    spec = {d["metadata"]["name"]: d["spec"] for d in docs(TEST / "ks.yaml")}
    test = spec["agents-household-restore-test"]
    check = spec["agents-household-restore-check"]
    assert test["targetNamespace"] == check["targetNamespace"] == "agents-household"
    assert test["path"] == "./kubernetes/apps/ai/agents/household/agent/restore-test/restore"
    assert check["path"] == "./kubernetes/apps/ai/agents/household/agent/restore-test/check"
    assert test["dependsOn"] == [{"name": "kopiur-agents-household-repository"}]
    assert check["dependsOn"] == [{"name": "agents-household-restore-test"}]
    assert test["wait"] is True and test["prune"] is True and check["prune"] is True
    restore = one(TEST / "restore/restore.yaml")
    claim = one(TEST / "restore/pvc.yaml")
    state = one(APP / "pvc.yaml")
    assert restore["spec"]["target"] == {"pvcRef": {"name": claim["metadata"]["name"]}}
    assert claim["metadata"]["name"] != state["metadata"]["name"]
    assert claim["spec"]["resources"] == state["spec"]["resources"]
    assert claim["spec"]["storageClassName"] == state["spec"]["storageClassName"]
    assert restore["spec"]["credentialProjection"] == {"enabled": True}


def test_the_check_reads_the_claim_on_the_agent_image_and_names_each_agent():
    job = one(TEST / "check/job.yaml")
    pod = job["spec"]["template"]["spec"]
    (container,) = pod["containers"]
    deployment = next(d for d in docs(APP / "deployment.yaml") if d["kind"] == "Deployment")
    (agent,) = [c for c in deployment["spec"]["template"]["spec"]["containers"] if c["name"] == "agent"]
    assert container["image"] == agent["image"]
    claim = one(TEST / "restore/pvc.yaml")["metadata"]["name"]
    assert pod["volumes"] == [{"name": "restored", "persistentVolumeClaim": {"claimName": claim, "readOnly": True}}]
    assert container["volumeMounts"] == [{"name": "restored", "mountPath": "/home/node/data", "readOnly": True}]
    assert pod["securityContext"]["runAsUser"] == 1000 and pod["automountServiceAccountToken"] is False
    ids = sorted(json.loads(CONFIG.read_text())["agents"]["entries"])
    (loop,) = re.findall(r"for a in ([a-z ]+); do", container["args"][0])
    assert sorted(loop.split()) == ids
    # The check Kustomization substitutes nothing: the script has shell
    # variables only.
    check = next(d for d in docs(TEST / "ks.yaml") if d["metadata"]["name"] == "agents-household-restore-check")
    assert check["metadata"]["labels"] == {"substitution.flux.home.arpa/disabled": "true"}
