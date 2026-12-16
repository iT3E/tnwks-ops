"""The way back of infra from its share (tnwks-coe effort 0017, task 5.2).

shared/scripts/share-back.sh runs two init steps of the infra gateway.
copy-back copies the share into the old host workspace and then removes the
marks of the move from the share, behind markers on agent-state. reset
re-creates the sandbox of infra with sandbox-reset.sh reset, once, and only
after copy-back copied. These tests run both on folders with a fake openshell,
and pin the gateway that runs them.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "kubernetes/apps/ai/agents/shared/scripts"
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
AGENT = INFRA / "agent"
SANDBOX = "oc-1xq4os1q6gv2p7xa"
EXPORT = "10.5.0.3:/agents-infra"
WORKSPACE_DIR = "/home/node/data/state/workspace-infra"
MARKER = ".tnwks-workspace-moved"
MARK = ".tnwks-copy-in"
SENTINEL = ".openshell-initialized"

FAKE = """#!/bin/sh
echo "$*" >> "$FAKE_LOG"
case "$*" in
  *"sandbox get"*)
    if [ -e "$FAKE_STATE" ]; then echo '{}'; exit 0; fi
    echo "Error: sandbox not found" >&2; exit 1 ;;
  *"sandbox delete"*) rm -f "$FAKE_STATE"; exit 0 ;;
  *"sandbox create --help"*) echo "      --detach    Return when the sandbox is ready"; exit 0 ;;
  *"sandbox create"*)
    [ "$FAKE_CREATE_RC" = 0 ] || exit 1
    : > "$FAKE_STATE"; exit 0 ;;
esac
exit 3
"""


def config():
    return json.loads((AGENT / "config/openclaw.json").read_text())


def pod():
    return yaml.safe_load((AGENT / "app/deployment.yaml").read_text())["spec"]["template"]["spec"]


def init(name):
    (container,) = [c for c in pod()["initContainers"] if c["name"] == name]
    return container


def env_of(container):
    return {e["name"]: e["value"] for e in container.get("env", [])}


class Rig:
    def __init__(self, tmp: Path, create_rc=0):
        self.share = tmp / "share"
        self.state = tmp / "state"
        self.workspace = self.state / "workspace"
        for d in (self.share, self.workspace):
            d.mkdir(parents=True)
        (self.workspace / "AGENTS.md").write_text("old\n")
        (self.workspace / "old-only.md").write_text("kept\n")
        self.done = self.state / ".tnwks-copy-back"
        self.copied = self.state / ".tnwks-copy-back.copied"
        self.reset_done = self.state / ".tnwks-sandbox-back"
        self.mounts = tmp / "mounts"
        self.mounts.write_text(f"{EXPORT} {self.share} nfs4 rw,relatime,vers=4.1,hard 0 0\n")
        self.bin = tmp / "bin"
        self.bin.mkdir()
        fake = self.bin / "openshell"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        self.log = tmp / "openshell.log"
        self.log.write_text("")
        self.sandbox = tmp / "sandbox-exists"
        self.sandbox.write_text("")
        self.policy = tmp / "sandbox-policy.yaml"
        self.policy.write_text("version: 1\n")
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_LOG=str(self.log),
                        FAKE_STATE=str(self.sandbox), FAKE_CREATE_RC=str(create_rc))
        self.env.update(env_of(init("copy-back")))
        self.env.update(env_of(init("sandbox-back")))
        self.env.update(SHARE=str(self.share), WORKSPACE=str(self.workspace), DONE=str(self.done),
                        RESET_DONE=str(self.reset_done), MOUNTS=str(self.mounts), OPENSHELL_POLICY=str(self.policy),
                        RESET_SCRIPT=str(SCRIPTS / "sandbox-reset.sh"))

    def run(self, *args):
        return subprocess.run(["sh", str(SCRIPTS / "share-back.sh"), *args], env=self.env, capture_output=True,
                              text=True, timeout=60, check=False)

    def calls(self):
        return [line.split()[2:] for line in self.log.read_text().splitlines()]

    def creates(self):
        return [c for c in self.calls() if c[:2] == ["sandbox", "create"] and c[2] != "--help"]


def moved(rig):
    for mark in (MARKER, MARK, SENTINEL):
        (rig.share / mark).write_text("x")
    (rig.share / "AGENTS.md").write_text("new\n")
    (rig.share / "notes").mkdir()
    (rig.share / "notes/after-the-move.md").write_text("note\n")


def test_copy_back_copies_then_removes_the_marks_then_writes_its_marker(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    result = rig.run("copy-back")
    assert result.returncode == 0, result.stderr
    assert f"result=ok files=3 removed={MARKER}" in result.stdout
    assert (rig.workspace / "AGENTS.md").read_text() == "new\n"
    assert (rig.workspace / "notes/after-the-move.md").read_text() == "note\n"
    assert (rig.workspace / "old-only.md").read_text() == "kept\n"
    assert not [m for m in (MARKER, MARK, SENTINEL) if (rig.workspace / m).exists()]
    assert not (rig.share / MARKER).exists() and not (rig.share / MARK).exists()
    assert rig.done.read_text().split()[1] == "copied" and not rig.copied.exists()
    # A later start: the step skips, and the share is not read again.
    (rig.share / "AGENTS.md").write_text("later\n")
    result = rig.run("copy-back")
    assert result.returncode == 0, result.stderr
    assert "result=skipped reason=marker" in result.stdout
    assert (rig.workspace / "AGENTS.md").read_text() == "new\n"


def test_a_share_with_no_marker_is_skipped_and_nothing_is_written(tmp_path):
    rig = Rig(tmp_path)
    (rig.share / "AGENTS.md").write_text("half a copy-in\n")
    for _ in range(2):
        result = rig.run("copy-back")
        assert result.returncode == 0, result.stderr
        assert "result=skipped reason=not-moved" in result.stdout
        assert not rig.done.exists() and not rig.copied.exists()
    assert (rig.workspace / "AGENTS.md").read_text() == "old\n"
    # The way back stays armed: once the marker is there, a start copies.
    (rig.share / MARKER).write_text("x")
    assert rig.run("copy-back").returncode == 0
    assert (rig.workspace / "AGENTS.md").read_text() == "half a copy-in\n"


def test_a_stop_before_the_marks_go_copies_again(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    fake = rig.bin / "rm"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    result = rig.run("copy-back")
    assert result.returncode != 0
    assert rig.copied.exists() and not rig.done.exists()
    assert (rig.share / MARKER).exists()
    fake.unlink()
    result = rig.run("copy-back")
    assert result.returncode == 0, result.stderr
    assert "result=ok files=" in result.stdout
    assert rig.done.exists() and not rig.copied.exists() and not (rig.share / MARKER).exists()


def test_a_stop_after_the_marks_went_finishes_at_the_next_start(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    (rig.share / MARKER).unlink()
    rig.copied.write_text("2026-12-14T00:00:00Z copied\n")
    result = rig.run("copy-back")
    assert result.returncode == 0, result.stderr
    assert "result=ok reason=finished" in result.stdout
    assert rig.done.read_text().split()[1] == "copied" and not rig.copied.exists()
    assert not (rig.share / MARK).exists()


def test_a_share_that_is_not_the_mount_of_the_export_fails(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    for line in ("", f"10.5.0.3:/agents-scratch {rig.share} nfs4 rw 0 0\n", f"/dev/sda1 {rig.share} ext4 rw 0 0\n"):
        rig.mounts.write_text(line)
        result = rig.run("copy-back")
        assert result.returncode == 1
        assert "reason=no-mount" in result.stderr
    assert not rig.done.exists() and (rig.share / MARKER).exists()
    assert (rig.workspace / "AGENTS.md").read_text() == "old\n"


def test_a_share_that_can_not_be_read_fails(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads a folder of mode 0")
    rig = Rig(tmp_path)
    moved(rig)
    rig.share.chmod(0)
    try:
        result = rig.run("copy-back")
    finally:
        rig.share.chmod(0o700)
    assert result.returncode == 1
    assert "reason=unreadable" in result.stderr
    assert not rig.done.exists() and (rig.share / MARKER).exists()


def test_no_room_on_agent_state_fails_before_a_copy(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    df = rig.bin / "df"
    df.write_text("#!/bin/sh\nprintf 'Filesystem 1024-blocks Used Available Capacity Mounted on\\nx 10 10 0 100%% /\\n'\n")
    df.chmod(0o755)
    result = rig.run("copy-back")
    assert result.returncode == 1
    assert "reason=no-space" in result.stderr
    assert (rig.workspace / "AGENTS.md").read_text() == "old\n"
    assert not rig.done.exists() and (rig.share / MARKER).exists()


@pytest.mark.parametrize("args", [(), ("copy-in",), ("copy-back", "x"), ("",)])
def test_any_other_form_is_refused(tmp_path, args):
    rig = Rig(tmp_path)
    moved(rig)
    result = rig.run(*args)
    assert result.returncode == 2
    assert not rig.done.exists() and rig.calls() == []


def test_reset_runs_once_after_copy_back(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    assert rig.run("copy-back").returncode == 0
    result = rig.run("reset")
    assert result.returncode == 0, result.stderr
    assert f"result=ok sandbox={SANDBOX}" in result.stdout
    assert ["sandbox", "delete", SANDBOX] in rig.calls()
    (create,) = rig.creates()
    assert create[:4] == ["sandbox", "create", "--name", SANDBOX]
    assert rig.reset_done.exists()
    rig.log.write_text("")
    result = rig.run("reset")
    assert "result=skipped reason=marker" in result.stdout
    assert rig.calls() == []


def test_reset_with_no_copy_back_touches_no_sandbox(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    for done in (None, "2026-12-14T00:00:00Z not-moved\n"):
        if done:
            rig.done.write_text(done)
        result = rig.run("reset")
        assert result.returncode == 0, result.stderr
        assert "result=skipped reason=no-copy-back" in result.stdout
        assert rig.calls() == [] and not rig.reset_done.exists()


def test_a_failed_reset_writes_no_marker(tmp_path):
    rig = Rig(tmp_path, create_rc=1)
    moved(rig)
    assert rig.run("copy-back").returncode == 0
    result = rig.run("reset")
    assert result.returncode == 1
    assert "reason=sandbox-reset" in result.stderr
    assert not rig.reset_done.exists()


def test_on_a_share_that_never_moved_both_steps_do_nothing(tmp_path):
    # A merge of the way back with no phase 3 before it.
    rig = Rig(tmp_path)
    for step in ("copy-back", "reset"):
        result = rig.run(step)
        assert result.returncode == 0, result.stderr
        assert "result=skipped" in result.stdout
    assert rig.calls() == [] and list(rig.state.iterdir()) == [rig.workspace]
    assert list(rig.share.iterdir()) == []


def test_the_gateway_runs_copy_back_then_sandbox_back_before_archive():
    spec = pod()
    names = [c["name"] for c in spec["initContainers"]]
    assert names.index("prepare") < names.index("copy-back")
    assert names.index("sandbox-back") == names.index("copy-back") + 1 == names.index("archive") - 1
    assert init("copy-back")["command"] == ["sh", "/scripts/share-back.sh", "copy-back"]
    assert init("sandbox-back")["command"] == ["sh", "/scripts/share-back.sh", "reset"]
    assert env_of(init("copy-back")) == {"SHARE": "/share", "EXPORT": EXPORT, "WORKSPACE": WORKSPACE_DIR,
                                         "DONE": "/home/node/data/.tnwks-copy-back"}
    mounts = {m["name"]: m for m in init("copy-back")["volumeMounts"]}
    assert mounts["workspace-share"] == {"name": "workspace-share", "mountPath": "/share"}
    assert mounts["state"]["mountPath"] == "/home/node/data" and not mounts["state"].get("readOnly")
    (volume,) = [v for v in spec["volumes"] if v["name"] == "workspace-share"]
    assert volume["persistentVolumeClaim"] == {"claimName": "workspace-share"}
    others = [c["name"] for c in spec["initContainers"] + spec["containers"] if c["name"] != "copy-back"
              and any(m["name"] == "workspace-share" for m in c.get("volumeMounts", []))]
    assert others == []
    assert {"copy-in", "sandbox-reset"}.isdisjoint(names)


def test_sandbox_back_uses_the_openshell_entry_of_the_config():
    env = env_of(init("sandbox-back"))
    entry = config()["plugins"]["entries"]["openshell"]["config"]
    assert env["SANDBOX"] == SANDBOX
    assert env["DONE"] == "/home/node/data/.tnwks-copy-back"
    assert env["RESET_DONE"] == "/home/node/data/.tnwks-sandbox-back"
    assert env["OPENSHELL_GATEWAY_ENDPOINT"] == entry["gatewayEndpoint"]
    assert env["OPENSHELL_FROM"] == entry["from"]
    assert env["OPENSHELL_POLICY"] == entry["policy"]
    assert env["OPENSHELL_PROVIDERS"] == ""
    mounts = {m["mountPath"]: m.get("readOnly", False) for m in init("sandbox-back")["volumeMounts"]}
    assert mounts["/home/node/config"] is True and mounts["/home/node/.config"] is True
    assert mounts["/home/node/data"] is False


def test_infra_is_back_on_mode_mirror():
    cfg = config()
    assert cfg["plugins"]["entries"]["openshell"]["config"]["mode"] == "mirror"
    assert "prune" not in cfg["agents"]["defaults"]["sandbox"]
    assert "vault" in cfg["mcp"]["servers"]
    assert "agents.home.arpa/workspace-share" not in (INFRA / "namespace.yaml").read_text()


def test_the_scripts_are_in_the_scripts_of_the_pod():
    kustomization = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    (scripts,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "agent-scripts"]
    assert "share-back.sh=../../../shared/scripts/share-back.sh" in scripts["files"]
    assert "sandbox-reset.sh=../../../shared/scripts/sandbox-reset.sh" in scripts["files"]
    assert not [f for f in scripts["files"] if "share-move" in f]
