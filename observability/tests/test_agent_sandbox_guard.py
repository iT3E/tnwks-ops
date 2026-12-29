"""The start guard of the sandboxes (tnwks-coe effort 0017).

shared/scripts/sandbox-guard.sh runs before a gateway can use a sandbox. In
mode mirror it deletes each sandbox that is not proved to come from the image
of the config, and it stops the start on a failed read, a delete that is not
confirmed, a record that it can not write or its deadline. These tests run it with a fake
openshell, pin the household gateway that runs it, and hold that a gateway in
mode mirror has no share at a workspace path.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SCRIPT = AGENTS / "shared/scripts/sandbox-guard.sh"
AGENT = AGENTS / "household/agent"
NAMES = {"coordinator": "oc-1mby7fbturlgxujj", "finance": "oc-5acepqz0eukpja2x", "health": "oc-25avgnm0dieobjqf"}
NEW = "ghcr.io/it3e/tnwks-sandbox-image:0.1.0@sha256:" + "2" * 64
OLD = ("docker.io/library/python:3.13-slim"
       "@sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90")
REMOTE = ("ghcr.io/it3e/tnwks-sandbox-image:0.1.0"
          "@sha256:260f72bb4d05ff72dfbf5e4187ed9d584555482f446f56ea184389ddc2a3017f")
CLEAN = "sandbox-guard result=ok mode=mirror other-image-sandboxes=0"
FAKE = """#!/bin/sh
echo "$*" >> "$FAKE/log"
[ "$1" = --gateway-endpoint ] || exit 9
shift 2
case "$1 $2" in
  "sandbox get")
    if [ -e "$FAKE/hang-get" ]; then exec tail -f /dev/null; fi
    if [ -e "$FAKE/down" ]; then echo "Error: transport error" >&2; exit 1; fi
    if [ -e "$FAKE/$3.json" ]; then echo "warning: x" >&2; cat "$FAKE/$3.json"; exit 0; fi
    echo "Error: sandbox not found" >&2; exit 1 ;;
  "sandbox delete")
    [ ! -e "$FAKE/refuse" ] || exit 1
    if [ -e "$FAKE/hang-delete" ]; then exec tail -f /dev/null; fi
    if [ -e "$FAKE/hang-confirm" ]; then : > "$FAKE/hang-get"; fi
    [ -e "$FAKE/keep" ] || rm "$FAKE/$3.json"
    exit 0 ;;
esac
exit 9
"""
# CI has node; a workstation can miss it.
node = pytest.mark.skipif(shutil.which("node") is None and not os.environ.get("CI"), reason="no node here")


def openclaw(name="openclaw.json"):
    return json.loads((AGENT / "config" / name).read_text())


def live():
    """The openshell entry of mode mirror: the live one, with the mode and the
    image of a way back."""
    return {**openclaw()["plugins"]["entries"]["openshell"]["config"], "mode": "mirror", "from": OLD}


def annotation(image, policy):
    """withOpenShellCreationSource of creation-source.ts (v2026.12.14)."""
    ids = [f"image:{image}", f"sha256:{hashlib.sha256(policy).hexdigest()}"]
    return "v1:" + hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()


class Rig:
    def __init__(self, tmp):
        self.tmp, self.fake, self.data = tmp, tmp / "fake", tmp / "data"
        for folder in (tmp / "bin", tmp / "tmp", self.fake, self.data):
            folder.mkdir()
        # The pauses of the script take no time here.
        for name, text in {"openshell": FAKE, "sleep": "#!/bin/sh\nexit 0\n"}.items():
            (tmp / "bin" / name).write_text(text)
            (tmp / "bin" / name).chmod(0o755)
        self.policy = (AGENT / "config/sandbox-policy.yaml").read_bytes()
        (tmp / "policy.yaml").write_bytes(self.policy)
        self.config()

    def config(self, **change):
        entry = {**live(), "policy": str(self.tmp / "policy.yaml"), **change}
        (self.tmp / "openclaw.json").write_text(json.dumps({"plugins": {"entries": {"openshell": {"config": entry}}}}))

    def sandbox(self, agent, image=None, policy=None, **change):
        value = {"openclaw.ai/creation-source": annotation(image or live()["from"], policy or self.policy)}
        body = {"name": NAMES[agent], "phase": "Ready", "annotations": value, **change}
        (self.fake / f"{NAMES[agent]}.json").write_text(json.dumps(body))

    def run(self, **more):
        env = {**os.environ, "PATH": f"{self.tmp}/bin:{os.environ['PATH']}", "FAKE": str(self.fake), "TMPDIR": str(self.tmp / "tmp"),
               "OPENCLAW_CONFIG_PATH": str(self.tmp / "openclaw.json"), "DATA": str(self.data),
               "GUARD_SANDBOXES": " ".join(f"{a}={n}" for a, n in NAMES.items()), **more}
        result = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120, check=False)
        return result.returncode, result.stdout + result.stderr

    def deleted(self):
        log = self.fake / "log"
        return [line.split()[-1] for line in (log.read_text().splitlines() if log.exists() else []) if " sandbox delete " in line]

    def record(self):
        path = self.data / ".tnwks-mirror-start"
        return path.read_text() if path.is_file() else None


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


@node
def test_mode_mirror_keeps_each_sandbox_of_the_old_image(rig):
    for agent in NAMES:
        rig.sandbox(agent)
    code, out = rig.run()
    assert code == 0, out
    assert rig.deleted() == []
    assert out.count("result=kept") == 3 and out.splitlines()[-1] == CLEAN
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\n", rig.record())


@node
def test_no_sandbox_is_fine_and_each_start_renews_the_record(rig):
    (rig.data / ".tnwks-mirror-start").write_text("2026-01-01T00:00:00Z\n")
    code, out = rig.run()
    assert code == 0 and out.count("result=absent") == 3, out
    assert not rig.record().startswith("2026-01-01T")
    assert not (rig.data / ".tnwks-mirror-start.partial").exists()


@node
@pytest.mark.parametrize("fault", ["new-image", "no-annotation", "null-annotations", "other-policy", "other-form"])
def test_a_sandbox_that_is_not_proved_is_deleted_and_confirmed(rig, fault):
    rig.sandbox("finance")
    rig.sandbox("coordinator", **{
        "new-image": {"image": NEW}, "no-annotation": {"annotations": {}}, "null-annotations": {"annotations": None},
        "other-policy": {"policy": b"x"}, "other-form": {"annotations": {"openclaw.ai/creation-source": live()["from"]}},
    }[fault])
    code, out = rig.run()
    assert code == 0, out
    assert rig.deleted() == [NAMES["coordinator"]]
    assert f"agent=coordinator name={NAMES['coordinator']} result=deleted" in out
    assert out.splitlines()[-1] == CLEAN and rig.record()


@node
@pytest.mark.parametrize("fault", ["down", "not-json", "other-name"])
def test_a_failed_read_stops_the_start_and_deletes_nothing(rig, fault):
    rig.sandbox("coordinator", image=NEW)
    if fault == "down":
        (rig.fake / "down").write_text("")
    elif fault == "not-json":
        (rig.fake / f"{NAMES['coordinator']}.json").write_text("half {")
    else:
        rig.sandbox("coordinator", image=NEW, name="oc-0000000000000000")
    code, out = rig.run()
    assert code == 1 and "reason=read agent=coordinator" in out, out
    assert rig.deleted() == [] and rig.record() is None and CLEAN not in out


@node
@pytest.mark.parametrize("fault,reason", [("keep", "delete-not-confirmed"), ("refuse", "delete")])
def test_a_delete_that_is_not_confirmed_stops_the_start(rig, fault, reason):
    rig.sandbox("health", image=NEW)
    (rig.fake / fault).write_text("")
    code, out = rig.run()
    assert code == 1 and f"reason={reason} agent=health" in out, out
    assert rig.record() is None and CLEAN not in out


@node
@pytest.mark.parametrize("step,deleted", [("get", 0), ("delete", 1), ("confirm", 1)])
def test_a_sandbox_gateway_that_hangs_ends_at_one_deadline_and_no_more_is_deleted(rig, step, deleted):
    for agent in NAMES:
        rig.sandbox(agent, image=NEW)
    (rig.fake / f"hang-{step}").write_text("")
    start = time.monotonic()
    code, out = rig.run(GUARD_SECONDS="4")
    # One call has up to 60 seconds, and there are 150 tries.
    assert time.monotonic() - start < 30
    said = {"get": "read"}.get(step, step)
    assert code == 1 and f"result=failed reason=deadline seconds=4 step={said} agent=coordinator" in out, out
    assert rig.deleted() == [NAMES["coordinator"]] * deleted
    assert rig.record() is None and CLEAN not in out


@node
def test_a_deadline_that_is_over_deletes_nothing(rig):
    rig.sandbox("coordinator", image=NEW)
    code, out = rig.run(GUARD_SECONDS="0")
    assert code == 1 and "reason=deadline seconds=0" in out, out
    assert rig.deleted() == [] and rig.record() is None


@node
@pytest.mark.parametrize("name", [".tnwks-mirror-start", ".tnwks-mirror-start.partial"])
def test_a_record_that_can_not_be_written_stops_the_start(rig, name):
    # A folder at the name: root in a test container can write any file.
    (rig.data / name).mkdir()
    code, out = rig.run()
    assert code == 1 and "reason=record" in out, out
    assert CLEAN not in out


@node
@pytest.mark.parametrize("change,reason", [
    ({"mode": "remote"}, "image-of-mode-mirror-in-mode-remote"), ({"mode": "other"}, "mode-unknown"),
    ({"from": NEW}, "image-of-mode-remote-in-mode-mirror"), ({"policy": "/none"}, "config"), ({"mode": None}, "config"),
])
def test_a_config_that_the_guard_does_not_know_stops_the_start(rig, change, reason):
    rig.sandbox("coordinator", image=NEW)
    rig.config(**change)
    code, out = rig.run()
    assert code == 1 and f"reason={reason}" in out, out
    assert rig.deleted() == [] and rig.record() is None


def deployment():
    """The pod of the gateway as Flux gets it."""
    if shutil.which("kustomize"):
        out = subprocess.run(["kustomize", "build", "--load-restrictor", "LoadRestrictionsNone", str(AGENT / "app")],
                             capture_output=True, text=True, check=True).stdout
    else:
        assert not os.environ.get("CI"), "CI renders the manifest"
        out = (AGENT / "app/deployment.yaml").read_text()
    (doc,) = [d for d in yaml.safe_load_all(out) if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    return doc["spec"]["template"]["spec"]


def container(pod, name):
    (found,) = [c for c in pod.get("initContainers", []) + pod["containers"] if c["name"] == name]
    return found


def config_path(found):
    (value,) = [e["value"] for e in found["env"] if e["name"] == "OPENCLAW_CONFIG_PATH"]
    return value


def test_the_household_gateway_runs_the_guard_before_any_step_that_uses_a_sandbox():
    pod = deployment()
    names = [c["name"] for c in pod["initContainers"]]
    # prepare copies the client certificate that the guard needs, and the copy
    # comes before the guard, which makes the sandboxes again on the shares.
    start = names.index("prepare")
    assert names[start:start + 4] == ["prepare", "copy-in", "sandbox-guard", "archive"]
    guard = container(pod, "sandbox-guard")
    env = {e["name"]: e["value"] for e in guard["env"]}
    assert dict(pair.split("=") for pair in env["GUARD_SANDBOXES"].split()) == NAMES
    # The deadline is the one of the script: 5 minutes for the whole guard.
    assert "GUARD_SECONDS" not in env and "${GUARD_SECONDS:-300}" in SCRIPT.read_text()
    # The config that the gateway reads.
    assert config_path(guard) == config_path(container(pod, "agent")) == "/home/node/config/openclaw.json"
    # The names of the admission policy, without the prefix of the pod.
    policy = (AGENTS / "admission/app/household-share.yaml").read_text()
    assert {f"default--{n}" for n in NAMES.values()} == set(re.findall(r"default--oc-\w{16}", policy))
    # No Kubernetes token.
    assert pod["automountServiceAccountToken"] is False


def shares_in_mirror(pod, config):
    """The mounts of the gateway container that mode mirror must not have: at,
    below or above a workspace path, on another volume than the state."""
    if config["plugins"]["entries"]["openshell"]["config"]["mode"] != "mirror":
        return []
    claims = {v["name"]: v.get("persistentVolumeClaim", {}).get("claimName") for v in pod["volumes"]}
    found = []
    for mount in container(pod, "agent")["volumeMounts"]:
        path = mount["mountPath"].rstrip("/") + "/"
        for entry in config["agents"]["entries"].values():
            workspace = entry["workspace"].rstrip("/") + "/"
            if (path.startswith(workspace) or workspace.startswith(path)) and claims[mount["name"]] != "agent-state":
                found.append((mount["name"], mount["mountPath"]))
    return found


@pytest.mark.parametrize("name", ["openclaw.json", "openclaw-port.json"])
def test_mode_mirror_has_no_share_at_a_workspace_path_of_the_gateway(name):
    pod, config = deployment(), openclaw(name)
    assert {e["workspace"] for e in config["agents"]["entries"].values()} == {f"/home/node/data/state/workspace-{a}" for a in NAMES}
    assert shares_in_mirror(pod, config) == []


@pytest.mark.parametrize("path", ["/home/node/data/state/workspace-finance", "/home/node/data/state/workspace-finance/memory",
                                  "/home/node/data/state"])
def test_the_check_of_the_workspace_paths_finds_a_share(path):
    pod, config = deployment(), openclaw()
    config["plugins"]["entries"]["openshell"]["config"]["mode"] = "mirror"
    pod["volumes"].append({"name": "share", "persistentVolumeClaim": {"claimName": "workspace-share-finance"}})
    container(pod, "agent")["volumeMounts"].append({"name": "share", "mountPath": path})
    assert ("share", path) in shares_in_mirror(pod, config)


WORKSPACE = "/home/node/data/state/workspace-"


def share_faults(pod):
    """What is wrong with the shares in the pod: the copy, the guard and each
    step that works in a workspace need each share, at its own path."""
    claims = {v["name"]: v["persistentVolumeClaim"]["claimName"] for v in pod["volumes"] if "persistentVolumeClaim" in v}
    want = {a: f"workspace-share-{a}" for a in NAMES}
    # sandbox-start and automations-sync have no state volume; values-check and
    # policy-check read no workspace; prepare and archive work around them.
    at_workspace = ["sandbox-guard", "recover-lock", "port", "official-plugins", "auth-keys", "memory-index", "agent", "backup"]
    faults = []
    for found in pod["initContainers"] + pod["containers"]:
        shares = {m["mountPath"]: claims[m["name"]] for m in found.get("volumeMounts", [])
                  if claims.get(m["name"], "").startswith("workspace-share") and not m.get("readOnly") and not m.get("subPath")}
        base = "/shares/" if found["name"] == "copy-in" else WORKSPACE if found["name"] in at_workspace else None
        if shares != ({base + a: c for a, c in want.items()} if base else {}):
            faults.append(found["name"])
    return faults


def test_each_step_that_works_in_a_workspace_has_the_three_shares():
    assert share_faults(deployment()) == []


@pytest.mark.parametrize("name", ["copy-in", "sandbox-guard", "agent", "backup", "archive"])
def test_a_share_on_the_wrong_path_is_a_fault(name):
    pod = json.loads(json.dumps(deployment()))
    mounts = container(pod, name)["volumeMounts"]
    if name == "archive":
        mounts.append({"name": "workspace-share-health", "mountPath": WORKSPACE + "health"})
    else:
        a, b = [m for m in mounts if m["name"] in ("workspace-share-finance", "workspace-share-health")]
        a["name"], b["name"] = b["name"], a["name"]
    assert share_faults(pod) == [name]


def test_the_copy_names_the_export_of_the_claim_of_each_agent():
    """share-move.sh proves with /proc/mounts that SHARES/AGENT is the export
    of its argument; the volumes of the claims say the same export."""
    volumes = {}
    for path in (AGENTS / "household/workspace-share").rglob("*.yaml"):
        if ".sops." in path.name:
            continue
        for doc in yaml.safe_load_all(path.read_text()):
            if doc and doc.get("kind") == "PersistentVolume" and "claimRef" in doc["spec"]:
                volumes[doc["spec"]["claimRef"]["name"]] = doc["spec"]
    pod = deployment()
    copy = container(pod, "copy-in")
    assert copy["command"][:3] == ["sh", "/scripts/share-move.sh", "in-place"]
    specs = dict(s.split("=") for s in copy["command"][3:])
    assert list(specs) == list(NAMES)
    for agent, export in specs.items():
        spec = volumes[f"workspace-share-{agent}"]
        assert export == f"{spec['nfs']['server']}:{spec['nfs']['path']}", agent
    assert {e["name"]: e["value"] for e in copy["env"]} == {
        "SHARES": "/shares", "STATE": "/home/node/data/state", "RECORDS": "/home/node/data"}


def pair(config):
    """The mode of the plugin with the image of its sandboxes. The admission
    gives a share to the image of mode remote only, and mode mirror empties a
    share: the image of one mode never goes with the other mode."""
    entry = config["plugins"]["entries"]["openshell"]["config"]
    assert (entry["mode"], entry["from"]) in (("remote", REMOTE), ("mirror", OLD)), (entry["mode"], entry["from"])


def test_both_configs_have_the_mode_and_the_image_of_that_mode():
    entries = [openclaw(n)["plugins"]["entries"]["openshell"]["config"] for n in ("openclaw.json", "openclaw-port.json")]
    for name in ("openclaw.json", "openclaw-port.json"):
        pair(openclaw(name))
    assert entries[0] == entries[1]
    # The image of the admission policy, repository and digest.
    policy = (AGENTS / "admission/app/household-share.yaml").read_text()
    assert REMOTE.split("@")[1] in policy and REMOTE.split(":")[0] in policy


@pytest.mark.parametrize("name", ["openclaw.json", "openclaw-port.json"])
@pytest.mark.parametrize("mode,image", [("mirror", "REMOTE"), ("remote", "OLD"), ("remote", "tag"), ("mirror", "digest")])
def test_the_image_of_the_other_mode_fails(name, mode, image):
    config = openclaw(name)
    value = {"REMOTE": REMOTE, "OLD": OLD, "tag": REMOTE.split("@")[0], "digest": OLD[:-1] + "1"}[image]
    config["plugins"]["entries"]["openshell"]["config"].update({"mode": mode, "from": value})
    with pytest.raises(AssertionError):
        pair(config)


def reasons(name):
    """Each reason that a script can log, from its code without the comments.
    Of share-move.sh the part before the one of infra, which has a section of
    its own."""
    code = re.sub(r"(?m)^\s*#.*$", "", (AGENTS / "shared/scripts" / name).read_text())
    if name == "share-move.sh":
        code = code.split("\nSHARE=")[0]
    found = set(re.findall(r'\b(?:bad|die|fail|stop|hold) "?([a-z][a-z-]*[a-z])(?![a-z$-])', code))
    found |= set(re.findall(r"delete-refused ([a-z][a-z-]+)(?![a-z=-])", code)) | set(re.findall(r"result=failed reason=([a-z-]+[a-z])", code))
    if "unreadable-$2" in code:
        found |= {"unreadable-share", "unreadable-workspace"}
    return found


STOPS = {"share-move.sh": "copy-in stopped the start", "share-back.sh": "copy-back stopped the way back",
         "sandbox-guard.sh": "The guard of mode remote stopped the start"}


@pytest.mark.parametrize("script", STOPS)
def test_each_reason_of_a_script_has_a_line_in_the_runbook(script):
    text = (ROOT / "docs/apps/agent-platform-runbook.md").read_text()
    section = re.split(r"\n##+ ", text.split(f"\n### {STOPS[script]}\n")[1])[0]
    rows = [line.split("|") for line in section.splitlines() if line.startswith("| `")]
    named = {word for row in rows for word in re.findall(r"`([a-z-]+)`", row[1])}
    found = reasons(script)
    # The search sees the reasons of each kind of call.
    seen = {"share-move.sh": {"clash", "copy-differs", "unreadable-share", "folder-at-a-reserved-name", "way-back-not-finished"},
            "share-back.sh": {"no-mirror-record", "copy-differs", "unreadable-share", "no-folder-at-a-reserved-name", "list"},
            "sandbox-guard.sh": {"read", "config", "deadline", "not-ready", "share-not-mounted", "share-of-another-export",
                                 "delete-refused", "the-gateway-runs", "compare-no-answer"}}[script]
    assert seen <= found, seen - found
    assert found == named, (found - named, named - found)
    assert all(len(row) == 5 and row[2].strip() and row[3].strip() for row in rows)


def test_the_log_of_the_guard_names_its_section_and_the_runbook_each_sandbox():
    (title,) = re.findall(r"^RUNBOOK='([^']+)'$", SCRIPT.read_text(), re.MULTILINE)
    assert title == STOPS["sandbox-guard.sh"]
    text = (ROOT / "docs/apps/agent-platform-runbook.md").read_text()
    for agent, name in NAMES.items():
        assert f"{agent}={name}" in text, agent


def test_the_guard_of_mode_remote_has_the_exports_of_the_copy():
    pod = deployment()
    env = {e["name"]: e["value"] for e in container(pod, "sandbox-guard")["env"]}
    if openclaw()["plugins"]["entries"]["openshell"]["config"]["mode"] == "mirror":
        assert "GUARD_EXPORTS" not in env
    else:
        assert env["GUARD_EXPORTS"].split() == container(pod, "copy-in")["command"][3:]


CONFIG_AT = "kubernetes/apps/ai/agents/household/agent/config"
STOP_LINES = {"staged": "STOP: there are staged changes", "no way back": "STOP: a fetch above failed",
              "no switch": "STOP: a fetch above failed", "old way back": "STOP: the way back branch does not have"}


@pytest.mark.parametrize("case", ["root", "docs", CONFIG_AT, "conflict", *STOP_LINES])
@pytest.mark.parametrize("recipe", ["-way-back-$(date", "-way-back-after-revert-$(date"])
def test_the_recipes_of_the_way_back_push_the_whole_way_back_or_nothing(tmp_path, recipe, case):
    """The blocks as they stand in the runbook, pasted into a shell that goes
    on after an error. An old way back head holds the reverse of main, and git
    apply leaves out each path outside the current folder with no error."""
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_EDITOR": "true"}
    env |= {f"GIT_{who}_{what}": "a@example.invalid" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    work, remote, person = tmp_path / "work", tmp_path / "remote", tmp_path / "person"
    page, mode, image, copy_back = "docs/page", f"{CONFIG_AT}/mode", "kubernetes/image", "kubernetes/copy_back"

    def git(*args, cwd=work):
        return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(files):
        for name, text in files.items():
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", "a change")

    git("init", "-q", "-b", "main", str(work), cwd=tmp_path)
    git("init", "-q", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    commit({page: "mirror", mode: "mirror", image: "1"})
    git("switch", "-q", "-c", "switch")
    commit({page: "remote", mode: "remote"})
    git("switch", "-q", "-c", "back")
    commit({page: "mirror again", mode: "mirror", copy_back: "yes"})
    old = git("rev-parse", "HEAD")
    git("switch", "-q", "main")
    commit({image: "2"})
    git("switch", "-q", "switch")
    git("merge", "-q", "--no-edit", "main")
    git("switch", "-q", "back")
    git("merge", "-q", "--no-edit", "switch")
    want = git("rev-parse", "HEAD^{tree}")
    git("switch", "-q", "main")
    git("merge", "-q", "--squash", "switch")
    git("commit", "-q", "-m", "the switch")
    revert = git("rev-parse", "HEAD")
    if "revert" in recipe:
        git("revert", "--no-edit", revert)
        revert = git("rev-parse", "HEAD")
    if case == "conflict":
        commit({page: "another text"})
    git("push", "-q", str(remote), "main", *([] if case == "no switch" else ["switch:refs/pull/3367/head"]))
    if case != "no way back":
        git("push", "-q", str(remote),
            f"{old if case == 'old way back' else 'back'}:refs/heads/agent/effort-0017-household-switch-back")
    git("clone", "-q", str(remote), str(person), cwd=tmp_path)
    if case == "staged":
        (person / "private.txt").write_text("not for the pull request")
        git("add", "private.txt", cwd=person)

    text = (ROOT / "docs/apps/agent-platform-runbook.md").read_text()
    blocks = re.findall(r"(?ms)^```sh\n(.*?)^```$", text)
    # The shell still has the hashes of an earlier run, and the clone has their
    # commits: after a failed fetch the recipe must not use them.
    git("fetch", "-q", str(work), "switch", "back", cwd=person)
    pasted = f"switch={git('rev-parse', 'switch')} back={git('rev-parse', 'back')}\n"
    for key in ("refs/pull/3367/head", recipe):
        (block,) = [b for b in blocks if key in b]
        pasted += block
    pasted = pasted.replace("REVERT_COMMIT", revert).replace("/tmp/household", f"{tmp_path}/household")
    # The shell of the person is still there after the block, in its folder.
    pasted += 'echo "ended=$? folder=$PWD"\n'
    folder = person / case if case in ("docs", CONFIG_AT) else person
    before = git("for-each-ref", cwd=remote)
    done = subprocess.run(["bash", "--norc"], input=pasted, cwd=folder, env=env, check=False, capture_output=True, text=True)
    said = done.stdout + done.stderr
    ended = re.findall(r"(?m)^ended=(\d+) folder=(.*)$", done.stdout)
    assert len(ended) == 1 and Path(ended[0][1]) == folder.resolve(), said
    if case in ("root", "docs", CONFIG_AT):
        assert ended[0][0] == "0", said
        branch = git("branch", "--show-current", cwd=person)
        assert re.fullmatch(r"agent/household-way-back-(after-revert-)?\d{8}-\d{4}", branch)
        assert git("rev-parse", f"{branch}^{{tree}}", cwd=remote) == want
        assert git("show", f"{branch}:{image}", cwd=remote) == "2"
        return
    assert ended[0][0] != "0" and git("for-each-ref", cwd=remote) == before, said
    if case != "conflict":
        assert next(line for line in done.stdout.splitlines() if line.startswith("STOP: ")).startswith(STOP_LINES[case]), said
        assert done.stdout.count("STOP: ") == 1, said
        assert git("branch", "--format=%(refname:short)", cwd=person) == "main"
        assert git("status", "--porcelain", cwd=person) == ("A  private.txt" if case == "staged" else "")
