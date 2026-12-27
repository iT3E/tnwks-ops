"""The shares of the three household agents (tnwks-coe effort 0017).

The policies of kubernetes/apps/ai/agents/admission/app/household-share.yaml
pick the claim by pod name and image; their cases run on a throwaway API
server (test_agent_workspace_admission.py). These tests hold what those cases
can not see: that the image stands for the mode in each gateway config, that
the policies name the claims that git makes, that the backups cover each
share, and that the check Job reads only. The script of the Job runs here.
"""

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
HOUSEHOLD = AGENTS / "household"
POLICIES = AGENTS / "admission/app/household-share.yaml"
SCRIPT = HOUSEHOLD / "share-check/app/share_check.py"
SHARES = {
    "coordinator": ("default--oc-1mby7fbturlgxujj", "/vault-main"),
    "finance": ("default--oc-5acepqz0eukpja2x", "/vault-finance"),
    "health": ("default--oc-25avgnm0dieobjqf", "/agents-household-health"),
}
NAMESPACE = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "agents-household"}}}
SANDBOX_IMAGE = re.compile(r"^ghcr[.]io/it3e/tnwks-sandbox-image[:@]")
POLICY_IMAGE = re.compile(r"matches[(]'(\^ghcr[^']*)'[)]")


def docs(path):
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc]


def configs():
    return sorted(AGENTS.glob("*/agent/config/openclaw*.json"))


@pytest.mark.parametrize("path", configs(), ids=lambda p: f"{p.parents[2].name}-{p.stem}")
def test_the_sandbox_image_stands_for_the_mode_remote(path):
    # Mode mirror empties the workspace before its upload, and the admission
    # policies see the image only: the two must change together.
    entry = json.loads(path.read_text()).get("plugins", {}).get("entries", {}).get("openshell")
    if not entry or "from" not in entry.get("config", {}):
        pytest.skip("no OpenShell image in this config")
    config = entry["config"]
    assert (config["mode"] == "remote") == bool(SANDBOX_IMAGE.match(config["from"])), (config["mode"], config["from"])


def test_the_digest_of_the_policy_is_the_one_of_both_household_configs():
    # The policy refuses any other digest: no sandbox would start.
    (pattern,) = {p for p in POLICY_IMAGE.findall(POLICIES.read_text()) if "sha256" in p}
    assert re.search(r"tnwks-sandbox-image.*@sha256:[0-9a-f]{64}[$]$", pattern), pattern
    entries = [json.loads(path.read_text())["plugins"]["entries"]["openshell"]["config"]
               for path in configs() if path.parents[2].name == "household"]
    assert len(entries) == 2 and entries[0] == entries[1]
    for entry in entries:
        assert (entry["mode"] == "remote") == bool(re.search(pattern, entry["from"])), (entry["mode"], entry["from"])


def test_the_household_configs_are_checked():
    names = {path.name for path in configs() if path.parents[2].name == "household"}
    assert {"openclaw.json", "openclaw-port.json"} <= names


def test_the_policies_name_the_claims_of_git():
    claims = {doc["metadata"]["name"] for doc in docs(HOUSEHOLD / "workspace-share/app/claims.yaml")}
    assert claims == {f"workspace-share-{agent}{ro}" for agent in SHARES for ro in ("", "-ro")}
    found = docs(POLICIES)
    want = {pod: f"workspace-share-{agent}" for agent, (pod, _) in SHARES.items()}
    lists = [v["expression"] for doc in found for v in doc["spec"].get("variables", []) if v["name"] == "claims"]
    assert len(lists) == 2
    for expression in lists:
        assert dict(re.findall(r"'(default--oc-\w+)': '([\w-]+)'", expression)) == want
    (mutation,) = [doc for doc in found if doc["kind"] == "MutatingAdmissionPolicy"]
    (names,) = [c["expression"] for c in mutation["spec"]["matchConditions"] if c["name"] == "is-a-household-agent"]
    assert set(re.findall(r"'(default--oc-\w+)'", names)) == set(want)


def test_the_policies_act_in_the_household_only_and_fail_closed():
    found = {doc["kind"]: doc for doc in docs(POLICIES)}
    assert len(found) == len(docs(POLICIES)) == 4
    for kind in ("MutatingAdmissionPolicy", "ValidatingAdmissionPolicy"):
        assert found[kind]["spec"]["failurePolicy"] == "Fail"
        assert found[f"{kind}Binding"]["spec"]["matchResources"] == NAMESPACE
        assert found[f"{kind}Binding"]["spec"]["policyName"] == found[kind]["metadata"]["name"]
    assert found["ValidatingAdmissionPolicyBinding"]["spec"]["validationActions"] == ["Deny"]
    assert "./household-share.yaml" in yaml.safe_load((POLICIES.parent / "kustomization.yaml").read_text())["resources"]


def test_each_share_has_a_nightly_snapshot():
    found = docs(HOUSEHOLD / "workspace-backup/app/backup.yaml")
    policies = {doc["metadata"]["name"]: doc["spec"] for doc in found if doc["kind"] == "SnapshotPolicy"}
    schedules = {doc["spec"]["policyRef"]["name"]: doc["spec"]["schedule"] for doc in found if doc["kind"] == "SnapshotSchedule"}
    assert set(policies) == set(schedules) == {f"workspace-{agent}" for agent in SHARES}
    for agent in SHARES:
        spec = policies[f"workspace-{agent}"]
        assert spec["repository"] == {"kind": "ClusterRepository", "name": "agents-household"}
        assert spec["sources"] == [{"pvc": {"name": f"workspace-share-{agent}"}}]
        assert spec["mover"]["podSecurityContext"]["runAsUser"] == 10001
        assert schedules[f"workspace-{agent}"]["cron"] == "H 2 * * *"


def test_the_check_job_reads_only_and_holds_nothing():
    (job,) = docs(HOUSEHOLD / "share-check/app/job.yaml")
    assert job["spec"]["backoffLimit"] == 0
    # The deadline deletes the pod and its log: the script ends 15 minutes before.
    (limit,) = re.findall(r'"LIMIT", "(\d+)"', SCRIPT.read_text())
    assert job["spec"]["activeDeadlineSeconds"] - int(limit) >= 900
    assert "LIMIT" not in {e["name"] for e in job["spec"]["template"]["spec"]["containers"][0]["env"]}
    # A Job that Flux finds deleted runs again.
    assert "ttlSecondsAfterFinished" not in job["spec"]
    pod = job["spec"]["template"]["spec"]
    # The log names files of the household: it does not go to Loki.
    assert "logs.home.arpa/ship" not in job["spec"]["template"]["metadata"]["labels"]
    assert pod["automountServiceAccountToken"] is False and "initContainers" not in pod
    claims = {v["persistentVolumeClaim"]["claimName"]: v["persistentVolumeClaim"] for v in pod["volumes"] if "persistentVolumeClaim" in v}
    assert set(claims) == {"agent-state", *(f"workspace-share-{agent}-ro" for agent in SHARES)}
    assert all(claim["readOnly"] is True for claim in claims.values())
    (container,) = pod["containers"]
    assert all(mount["readOnly"] is True and "subPath" not in mount for mount in container["volumeMounts"])
    (agent,) = [doc for doc in docs(HOUSEHOLD / "agent/app/deployment.yaml") if doc["kind"] == "Deployment"]
    assert pod["nodeSelector"] == agent["spec"]["template"]["spec"]["nodeSelector"]
    (ks,) = docs(HOUSEHOLD / "share-check/ks.yaml")
    assert ks["spec"]["wait"] is False
    # Nothing waits for the check.
    for path in (ROOT / "kubernetes").rglob("*ks.yaml"):
        assert "- name: agents-household-share-check" not in path.read_text(), path


@pytest.fixture
def trees(tmp_path):
    for agent in SHARES:
        (tmp_path / f"state/workspace-{agent}").mkdir(parents=True)
        (tmp_path / f"shares/{agent}").mkdir(parents=True)
    write_mounts(tmp_path)
    return tmp_path


def write_mounts(tmp_path, options="ro,relatime,vers=4.1"):
    rows = [f"10.5.0.3:{export} {tmp_path}/shares/{agent} nfs4 {options} 0 0" for agent, (_, export) in SHARES.items()]
    (tmp_path / "mounts").write_text("\n".join(rows) + "\n")


def run(tmp_path, **more):
    env = {**os.environ, **more, "STATE": str(tmp_path / "state"), "SHARES": str(tmp_path / "shares"), "MOUNTS": str(tmp_path / "mounts")}
    result = subprocess.run([sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True, timeout=60, check=False, env=env)
    return result.returncode, result.stdout


def snapshot(tmp_path):
    return {str(p): (p.lstat().st_mode, p.lstat().st_mtime_ns) for p in sorted(tmp_path.rglob("*"))}


def test_the_check_reports_counts_git_reserved_names_and_each_clash(trees):
    old, share = trees / "state/workspace-coordinator", trees / "shares/coordinator"
    for root in (old, share):
        (root / "memory").mkdir()
        (root / ".git").mkdir()
        (root / ".git/HEAD").write_text("x")
    (old / "a.md").write_text("same")
    (share / "a.md").write_text("same")
    (old / "memory/b.md").write_text("old")
    (share / "memory/b.md").write_text("new")
    (old / "memory/only-old.md").write_text("12345")
    (old / "c").symlink_to("a.md")
    (share / "c").mkdir()
    (old / "line\nbreak").write_text("")
    (share / "line\nbreak").write_text("")
    (old / ".openshell-initialized").write_text("initialized")
    before = snapshot(trees)
    code, out = run(trees)
    assert code == 0, out
    assert snapshot(trees) == before
    prefix = "household-share-check agent=coordinator step="
    lines = [line.removeprefix(prefix) for line in out.splitlines() if line.startswith(prefix)]
    assert "old-workspace files=5 bytes=23 dirs=1 links=1 other=0 git-at-root=yes git-files=1 git-bytes=1" in lines
    assert "share files=3 bytes=7 dirs=2 links=0 other=0 git-at-root=yes git-files=1 git-bytes=1" in lines
    assert "reserved-name where=old-workspace name=.openshell-initialized" in lines
    assert 'folder-in-both-roots path="memory"' in lines
    assert [line for line in lines if line.startswith("clash ")] == [
        'clash path="a.md" old=file share=file same-content=yes',
        'clash path="c" old=link share=dir same-content=no',
        'clash path="line\\nbreak" old=file share=file same-content=yes',
        'clash path="memory/b.md" old=file share=file same-content=no',
    ]
    assert any(re.fullmatch(r"space free-bytes=\d+ needed-bytes=23 fits=yes", line) for line in lines)
    assert "result result=complete clashes=4 same-content=2 not-read=0" in lines
    assert out.splitlines()[-1] == "household-share-check result=complete"


@pytest.mark.parametrize("fault", ["not-mounted", "writable", "no-workspace"])
def test_the_check_is_not_complete_when_a_part_can_not_be_read(trees, fault):
    if fault == "not-mounted":
        (trees / "mounts").write_text("")
    elif fault == "writable":
        write_mounts(trees, "rw,relatime")
    else:
        (trees / "state/workspace-health").rmdir()
    code, out = run(trees)
    assert code == 1
    assert "agent=health step=result result=incomplete" in out
    assert out.splitlines()[-1] == "household-share-check result=incomplete"


def test_the_check_ends_itself_with_a_partial_result_when_a_read_hangs(trees):
    # The list of mounts is a pipe that gives its lines once. The read for the
    # second agent then hangs, as a read does when the NFS server is away.
    mounts = trees / "mounts"
    rows = mounts.read_text()
    mounts.unlink()
    os.mkfifo(mounts)
    threading.Thread(target=mounts.write_text, args=(rows,), daemon=True).start()
    code, out = run(trees, LIMIT="4")
    assert code == 1, out
    prefix = "household-share-check agent="
    results = [line.removeprefix(prefix) for line in out.splitlines() if " step=result " in line]
    assert results == [
        "coordinator step=result result=complete clashes=0 same-content=0 not-read=0",
        "finance step=result result=incomplete reason=time-limit at=mounts",
        "health step=result result=incomplete reason=time-limit at=not-started",
    ]
    assert out.splitlines()[-1] == "household-share-check result=incomplete reason=time-limit seconds=4"
