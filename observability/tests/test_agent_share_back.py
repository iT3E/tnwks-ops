"""The way back of infra from its share (tnwks-coe effort 0017, task 5.2).

shared/scripts/share-back.sh copies the share into the old host workspace
once, behind a marker on agent-state, so mode mirror starts with the current
files. These tests run it on folders, and pin the gateway that runs it and the
config of mode mirror.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "kubernetes/apps/ai/agents/shared/scripts/share-back.sh"
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
AGENT = INFRA / "agent"
EXPORT = "10.5.0.3:/agents-infra"
WORKSPACE_DIR = "/home/node/data/state/workspace-infra"
MOVED = ".tnwks-workspace-moved"
MARKS = (MOVED, ".tnwks-copy-in", ".openshell-initialized")


def pod():
    return yaml.safe_load((AGENT / "app/deployment.yaml").read_text())["spec"]["template"]["spec"]


def init(name):
    (container,) = [c for c in pod()["initContainers"] if c["name"] == name]
    return container


class Rig:
    def __init__(self, tmp: Path):
        self.share = tmp / "share"
        self.state = tmp / "state"
        self.workspace = self.state / "workspace"
        for d in (self.share, self.workspace):
            d.mkdir(parents=True)
        (self.workspace / "AGENTS.md").write_text("old\n")
        (self.workspace / "old-only.md").write_text("kept\n")
        self.done = self.state / ".tnwks-copy-back"
        self.mounts = tmp / "mounts"
        self.mounts.write_text(f"{EXPORT} {self.share} nfs4 ro,relatime,vers=4.1,hard 0 0\n")
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, SHARE=str(self.share), EXPORT=EXPORT, WORKSPACE=str(self.workspace),
                        DONE=str(self.done), MOUNTS=str(self.mounts), PATH=f"{self.bin}:{os.environ['PATH']}")

    def run(self, *args):
        return subprocess.run(["sh", str(SCRIPT), *(args or ("copy-back",))], env=self.env, capture_output=True,
                              text=True, timeout=60, check=False)


def moved(rig):
    for mark in MARKS:
        (rig.share / mark).write_text("x")
    (rig.share / "AGENTS.md").write_text("new\n")
    (rig.share / "notes").mkdir()
    (rig.share / "notes/after-the-move.md").write_text("note\n")


def test_copy_back_copies_the_share_into_the_old_workspace_once(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    result = rig.run()
    assert result.returncode == 0, result.stderr
    assert "result=ok" in result.stdout
    assert (rig.workspace / "AGENTS.md").read_text() == "new\n"
    assert (rig.workspace / "notes/after-the-move.md").read_text() == "note\n"
    assert (rig.workspace / "old-only.md").read_text() == "kept\n"
    assert not [m for m in MARKS if (rig.workspace / m).exists()]
    assert rig.done.exists()
    # A later start: the step skips, and the share is never read again.
    (rig.share / "AGENTS.md").write_text("later\n")
    result = rig.run()
    assert result.returncode == 0, result.stderr
    assert "result=skipped reason=marker" in result.stdout
    assert (rig.workspace / "AGENTS.md").read_text() == "new\n"


def test_a_share_with_no_marker_of_the_move_copies_nothing(tmp_path):
    rig = Rig(tmp_path)
    (rig.share / "AGENTS.md").write_text("half a copy-in\n")
    result = rig.run()
    assert result.returncode == 0, result.stderr
    assert "result=skipped reason=not-moved" in result.stdout
    assert (rig.workspace / "AGENTS.md").read_text() == "old\n"
    assert rig.done.exists()


def test_a_share_that_is_not_the_mount_of_the_export_fails(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    for line in ("", f"10.5.0.3:/agents-scratch {rig.share} nfs4 ro 0 0\n", f"/dev/sda1 {rig.share} ext4 rw 0 0\n"):
        rig.mounts.write_text(line)
        result = rig.run()
        assert result.returncode == 1
        assert "reason=no-mount" in result.stderr
    assert not rig.done.exists()
    assert (rig.workspace / "AGENTS.md").read_text() == "old\n"


def test_a_share_that_can_not_be_read_fails(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads a folder of mode 0")
    rig = Rig(tmp_path)
    moved(rig)
    rig.share.chmod(0)
    try:
        result = rig.run()
    finally:
        rig.share.chmod(0o700)
    assert result.returncode == 1
    assert "reason=unreadable" in result.stderr
    assert not rig.done.exists()


def test_no_room_on_agent_state_fails_before_a_copy(tmp_path):
    rig = Rig(tmp_path)
    moved(rig)
    df = rig.bin / "df"
    df.write_text("#!/bin/sh\nprintf 'Filesystem 1024-blocks Used Available Capacity Mounted on\\nx 10 10 0 100%% /\\n'\n")
    df.chmod(0o755)
    result = rig.run()
    assert result.returncode == 1
    assert "reason=no-space" in result.stderr
    assert (rig.workspace / "AGENTS.md").read_text() == "old\n"
    assert not rig.done.exists()


@pytest.mark.parametrize("args", [("copy-in",), ("copy-back", "x"), ("",)])
def test_any_other_form_is_refused(tmp_path, args):
    rig = Rig(tmp_path)
    moved(rig)
    result = rig.run(*args)
    assert result.returncode == 2
    assert not rig.done.exists()


def test_the_gateway_runs_copy_back_before_archive():
    spec = pod()
    names = [c["name"] for c in spec["initContainers"]]
    assert names.index("prepare") < names.index("copy-back") == names.index("archive") - 1
    container = init("copy-back")
    assert container["command"] == ["sh", "/scripts/share-back.sh", "copy-back"]
    env = {e["name"]: e["value"] for e in container["env"]}
    assert env == {"SHARE": "/share", "EXPORT": EXPORT, "WORKSPACE": WORKSPACE_DIR,
                   "DONE": "/home/node/data/.tnwks-copy-back"}
    mounts = {m["name"]: m for m in container["volumeMounts"]}
    assert mounts["workspace-share"] == {"name": "workspace-share", "mountPath": "/share", "readOnly": True}
    assert mounts["state"]["mountPath"] == "/home/node/data" and not mounts["state"].get("readOnly")
    (volume,) = [v for v in spec["volumes"] if v["name"] == "workspace-share"]
    assert volume["persistentVolumeClaim"] == {"claimName": "workspace-share", "readOnly": True}
    others = [c["name"] for c in spec["initContainers"] + spec["containers"] if c["name"] != "copy-back"
              and any(m["name"] == "workspace-share" for m in c.get("volumeMounts", []))]
    assert others == []
    assert {"copy-in", "sandbox-reset"}.isdisjoint(names)


def test_infra_is_back_on_mode_mirror():
    config = json.loads((AGENT / "config/openclaw.json").read_text())
    assert config["plugins"]["entries"]["openshell"]["config"]["mode"] == "mirror"
    assert "prune" not in config["agents"]["defaults"]["sandbox"]
    assert "vault" in config["mcp"]["servers"]
    assert "agents.home.arpa/workspace-share" not in (INFRA / "namespace.yaml").read_text()


def test_the_script_is_in_the_scripts_of_the_pod():
    kustomization = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    (scripts,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "agent-scripts"]
    assert "share-back.sh=../../../shared/scripts/share-back.sh" in scripts["files"]
    assert not [f for f in scripts["files"] if "share-move" in f or "sandbox-reset" in f]
