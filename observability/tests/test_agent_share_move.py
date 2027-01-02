"""The move of infra onto its share (tnwks-coe effort 0017, phase 3, task 5.3).

shared/scripts/sandbox-reset.sh re-creates a sandbox with the create
arguments of OpenClaw v2026.12.14, and refuses a bare delete of the sandbox of
infra. shared/scripts/share-move.sh runs the init steps copy-in and
sandbox-reset of the infra gateway once, behind a marker on the share. These
tests run both scripts with a fake openshell, and pin the gateway that runs
them.
"""
import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "kubernetes/apps/ai/agents/shared/scripts"
AGENT = ROOT / "kubernetes/apps/ai/agents/infra/agent"
INFRA = "oc-1xq4os1q6gv2p7xa"
OTHER = "oc-0123456789abcdef"
EXPORT = "10.5.0.3:/agents-infra"
WORKSPACE_DIR = "/home/node/data/state/workspace-infra"
MARKER = ".tnwks-workspace-moved"
MARK = ".tnwks-copy-in"
SENTINEL = ".openshell-initialized"

FAKE = """#!/bin/sh
echo "$*" >> "$FAKE_LOG"
case "$*" in
  *"sandbox get"*)
    if [ -e "$FAKE_STATE" ]; then cat "$FAKE_STATE"; exit 0; fi
    echo "Error: sandbox not found" >&2; exit 1 ;;
  *"sandbox delete"*) rm -f "$FAKE_STATE"; exit 0 ;;
  *"sandbox create --help"*)
    echo "  --name <NAME>"
    if [ "$FAKE_DETACH" = 1 ]; then echo "      --detach    Return when the sandbox is ready"; fi
    exit 0 ;;
  *"sandbox create"*)
    [ "$FAKE_CREATE_RC" = 0 ] || exit 1
    printf '{\\n  "annotations": {\\n    "%s": "%s"\\n  }\\n}\\n' "${12%%=*}" "${12#*=}" > "$FAKE_STATE"; exit 0 ;;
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
    def __init__(self, tmp: Path, exists=True, detach=True, create_rc=0):
        self.tmp = tmp
        self.bin = tmp / "bin"
        self.bin.mkdir()
        fake = self.bin / "openshell"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        self.log = tmp / "openshell.log"
        self.log.write_text("")
        self.state = tmp / "sandbox-exists"
        if exists:
            self.state.write_text("")
        self.share = tmp / "share"
        self.vault = tmp / "vault"
        self.workspace = tmp / "workspace"
        for d in (self.share, self.vault, self.workspace):
            d.mkdir()
        self.mounts = tmp / "mounts"
        self.mounts.write_text(f"{EXPORT} {self.share} nfs4 rw,relatime,vers=4.1,hard 0 0\n")
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_LOG=str(self.log),
                        FAKE_STATE=str(self.state), FAKE_DETACH="1" if detach else "0",
                        FAKE_CREATE_RC=str(create_rc), SHARE=str(self.share), EXPORT=EXPORT,
                        MOUNTS=str(self.mounts), VAULT=str(self.vault), WORKSPACE=str(self.workspace),
                        RESET_SCRIPT=str(SCRIPTS / "sandbox-reset.sh"))
        self.env.update({k: v for k, v in env_of(init("sandbox-reset")).items() if k not in ("SHARE", "EXPORT")})
        # OpenClaw, and so the script, refuses a policy that another user can write.
        tmp.chmod(0o700)
        self.policy = tmp / "sandbox-policy.yaml"
        self.policy.write_text("version: 1\n")
        self.policy.chmod(0o600)
        self.env["OPENSHELL_POLICY"] = str(self.policy)

    def run(self, script, *args):
        return subprocess.run(["sh", str(SCRIPTS / script), *args], env=self.env, capture_output=True,
                              text=True, timeout=60, check=False)

    def calls(self):
        return [line.split()[2:] for line in self.log.read_text().splitlines()]


def expected_create(name, detach, policy):
    """createArgs of extensions/openshell/src/backend.ts lines 759 to 780
    (OpenClaw v2026.12.14) for the openshell entry of the infra config;
    test_agent_sandbox_source.py has the creation source."""
    entry = config()["plugins"]["entries"]["openshell"]["config"]
    assert entry.get("autoProviders") is False
    assert not entry.get("gpu") and not entry.get("providers")
    pair = f'["image:{entry["from"]}","sha256:{hashlib.sha256(policy.read_bytes()).hexdigest()}"]'
    args = ["sandbox", "create", "--name", name, "--from", entry["from"], "--policy", str(policy), "--annotation",
            f"openclaw.ai/creation-source=v1:{hashlib.sha256(pair.encode()).hexdigest()}", "--no-auto-providers"]
    return args + (["--detach", "--", "sleep", "infinity"] if detach else ["--", "true"])


@pytest.mark.parametrize("detach", [True, False])
def test_reset_deletes_then_creates_with_the_arguments_of_openclaw(tmp_path, detach):
    rig = Rig(tmp_path, detach=detach)
    result = rig.run("sandbox-reset.sh", "reset", INFRA)
    assert result.returncode == 0, result.stderr
    calls = rig.calls()
    delete = calls.index(["sandbox", "delete", INFRA])
    (create,) = [c for c in calls if c[:2] == ["sandbox", "create"] and c[2] != "--help"]
    assert create == expected_create(INFRA, detach, rig.policy)
    assert calls.index(create) > delete
    assert calls[-1] == ["sandbox", "get", INFRA, "--output", "json"]


def test_reset_of_a_missing_sandbox_creates_it(tmp_path):
    rig = Rig(tmp_path, exists=False)
    result = rig.run("sandbox-reset.sh", "reset", INFRA)
    assert result.returncode == 0, result.stderr
    assert ["sandbox", "delete", INFRA] not in rig.calls()
    assert expected_create(INFRA, True, rig.policy) in rig.calls()


def test_a_bare_delete_of_the_sandbox_of_infra_is_refused(tmp_path):
    rig = Rig(tmp_path)
    result = rig.run("sandbox-reset.sh", "delete", INFRA)
    assert result.returncode == 2
    assert "refused" in result.stderr
    assert rig.calls() == []


def test_a_delete_of_another_sandbox_deletes_only(tmp_path):
    rig = Rig(tmp_path)
    result = rig.run("sandbox-reset.sh", "delete", OTHER)
    assert result.returncode == 0, result.stderr
    assert ["sandbox", "delete", OTHER] in rig.calls()
    assert not [c for c in rig.calls() if c[:2] == ["sandbox", "create"]]


@pytest.mark.parametrize("args", [[INFRA], [], ["recreate", INFRA], ["reset", "infra"]])
def test_any_other_form_is_refused(tmp_path, args):
    rig = Rig(tmp_path)
    result = rig.run("sandbox-reset.sh", *args)
    assert result.returncode == 2
    assert rig.calls() == []


def test_reset_with_no_create_input_deletes_nothing(tmp_path):
    rig = Rig(tmp_path)
    del rig.env["OPENSHELL_FROM"]
    result = rig.run("sandbox-reset.sh", "reset", INFRA)
    assert result.returncode != 0
    assert rig.calls() == []


def test_reset_with_no_policy_file_deletes_nothing(tmp_path):
    rig = Rig(tmp_path)
    rig.policy.unlink()
    result = rig.run("sandbox-reset.sh", "reset", INFRA)
    assert result.returncode == 2
    assert "policy file" in result.stderr
    assert rig.calls() == []


def fill(rig):
    (rig.vault / "notes").mkdir()
    (rig.vault / "notes/a.md").write_text("note a\n")
    (rig.vault / ".obsidian").mkdir()
    (rig.workspace / "AGENTS.md").write_text("agents\n")
    (rig.workspace / "memory").mkdir()
    (rig.workspace / "memory/2026-12-14.md").write_text("day\n")


def test_the_move_runs_once(tmp_path):
    rig = Rig(tmp_path)
    fill(rig)
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode == 0, result.stderr
    assert (rig.share / "notes/a.md").read_text() == "note a\n"
    assert (rig.share / "memory/2026-12-14.md").read_text() == "day\n"
    assert (rig.share / SENTINEL).read_text() == "initialized"
    assert (rig.share / MARK).exists() and not (rig.share / MARKER).exists()
    result = rig.run("share-move.sh", "reset")
    assert result.returncode == 0, result.stderr
    assert expected_create(INFRA, True, rig.policy) in rig.calls()
    assert (rig.share / MARKER).read_text().split()[1] == INFRA
    assert not (rig.share / MARK).exists()
    # A later start: the agent changed a file, and both steps skip.
    (rig.share / "AGENTS.md").write_text("changed\n")
    rig.log.write_text("")
    for step in ("copy-in", "reset"):
        result = rig.run("share-move.sh", step)
        assert result.returncode == 0, result.stderr
        assert "result=skipped reason=marker" in result.stdout
    assert rig.calls() == []
    assert (rig.share / "AGENTS.md").read_text() == "changed\n"


def test_copy_in_writes_its_mark_first_and_a_stopped_run_copies_again(tmp_path):
    rig = Rig(tmp_path)
    fill(rig)
    fake = rig.bin / "cp"
    fake.write_text('#!/bin/sh\n[ -e "$SHARE/.tnwks-copy-in" ] && echo mark-first > "$SHARE/../cp.log"\nexit 1\n')
    fake.chmod(0o755)
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode != 0
    assert (tmp_path / "cp.log").read_text() == "mark-first\n"
    assert sorted(p.name for p in rig.share.iterdir()) == [MARK]
    fake.unlink()
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode == 0, result.stderr
    assert (rig.share / "memory/2026-12-14.md").read_text() == "day\n"


@pytest.mark.parametrize("step", ["copy-in", "reset"])
def test_a_stray_mark_beside_the_marker_is_removed_and_nothing_runs(tmp_path, step):
    rig = Rig(tmp_path)
    fill(rig)
    (rig.share / MARKER).write_text("2026-12-14T00:00:00Z oc-1xq4os1q6gv2p7xa\n")
    (rig.share / MARK).write_text("")
    result = rig.run("share-move.sh", step)
    assert result.returncode == 0, result.stderr
    assert "result=skipped reason=marker" in result.stdout
    assert sorted(p.name for p in rig.share.iterdir()) == [MARKER]
    assert rig.calls() == []


def test_a_failed_reset_writes_no_marker_and_the_next_start_runs_both_again(tmp_path):
    rig = Rig(tmp_path, create_rc=1)
    fill(rig)
    assert rig.run("share-move.sh", "copy-in").returncode == 0
    result = rig.run("share-move.sh", "reset")
    assert result.returncode == 1
    assert "reason=sandbox-reset" in result.stderr
    assert not (rig.share / MARKER).exists()
    rig.env["FAKE_CREATE_RC"] = "0"
    assert rig.run("share-move.sh", "copy-in").returncode == 0
    assert rig.run("share-move.sh", "reset").returncode == 0
    assert (rig.share / MARKER).exists()


@pytest.mark.parametrize("step", ["copy-in", "reset"])
def test_a_share_that_is_not_the_mount_of_the_export_fails(tmp_path, step):
    rig = Rig(tmp_path)
    fill(rig)
    for line in ("", f"10.5.0.3:/agents-scratch {rig.share} nfs4 rw 0 0\n", f"/dev/sda1 {rig.share} ext4 rw 0 0\n"):
        rig.mounts.write_text(line)
        result = rig.run("share-move.sh", step)
        assert result.returncode == 1
        assert "reason=no-mount" in result.stderr
    assert list(rig.share.iterdir()) == [] and rig.calls() == []


@pytest.mark.parametrize("step", ["copy-in", "reset"])
def test_a_share_that_can_not_be_read_fails_and_is_not_a_share_with_no_marker(tmp_path, step):
    if os.geteuid() == 0:
        pytest.skip("root reads a folder of mode 0")
    rig = Rig(tmp_path)
    fill(rig)
    rig.share.chmod(0)
    try:
        result = rig.run("share-move.sh", step)
    finally:
        rig.share.chmod(stat.S_IRWXU)
    assert result.returncode == 1
    assert "reason=unreadable" in result.stderr
    assert list(rig.share.iterdir()) == [] and rig.calls() == []


def test_copy_in_refuses_a_share_with_other_content(tmp_path):
    rig = Rig(tmp_path)
    fill(rig)
    (rig.share / "HOST-SEED").write_text("x")
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode == 1
    assert "reason=share-not-empty" in result.stderr
    assert sorted(p.name for p in rig.share.iterdir()) == ["HOST-SEED"]


def test_copy_in_lists_each_clash_and_writes_nothing(tmp_path):
    rig = Rig(tmp_path)
    fill(rig)
    (rig.vault / "memory").mkdir()
    (rig.vault / "AGENTS.md").write_text("a note\n")
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode == 1
    assert "reason=clash" in result.stderr
    assert "copy-in clash AGENTS.md" in result.stdout and "copy-in clash memory" in result.stdout
    assert list(rig.share.iterdir()) == []


def test_reset_before_copy_in_fails(tmp_path):
    rig = Rig(tmp_path)
    result = rig.run("share-move.sh", "reset")
    assert result.returncode == 1
    assert "reason=no-copy-in" in result.stderr
    assert rig.calls() == []


def test_the_gateway_runs_both_steps_after_prepare_and_before_openclaw():
    names = [c["name"] for c in pod()["initContainers"]]
    assert names.index("copy-in") == names.index("archive") + 1
    assert names.index("sandbox-reset") == names.index("copy-in") + 1
    assert names.index("prepare") < names.index("sandbox-reset") < names.index("recover-lock")
    assert init("copy-in")["command"] == ["sh", "/scripts/share-move.sh", "copy-in"]
    assert init("sandbox-reset")["command"] == ["sh", "/scripts/share-move.sh", "reset"]
    for name in ("copy-in", "sandbox-reset"):
        env = env_of(init(name))
        assert env["SHARE"] == "/share" and env["EXPORT"] == EXPORT, name
        mounts = {m["name"]: m for m in init(name)["volumeMounts"]}
        assert mounts["workspace-share"]["mountPath"] == "/share" and not mounts["workspace-share"].get("readOnly")
    env = env_of(init("copy-in"))
    assert env["WORKSPACE"] == WORKSPACE_DIR
    assert config()["agents"]["entries"]["infra"]["workspace"] == WORKSPACE_DIR
    mounts = {m["name"]: m for m in init("copy-in")["volumeMounts"]}
    assert mounts["state"]["readOnly"] is True
    # The old vault is not mounted since the end of the vault servers (WS10).
    assert "VAULT" not in env and "vault" not in mounts


def test_copy_in_with_no_old_vault_skips_a_moved_share_and_fails_on_an_empty_one(tmp_path):
    """The step as the gateway runs it now, with no VAULT: a share with the
    marker passes, and one with no marker stops the start and gets nothing."""
    rig = Rig(tmp_path)
    fill(rig)
    del rig.env["VAULT"]
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode != 0
    assert "VAULT" in result.stderr
    assert list(rig.share.iterdir()) == []
    (rig.share / ".tnwks-workspace-moved").write_text("")
    result = rig.run("share-move.sh", "copy-in")
    assert result.returncode == 0, result.stderr
    assert "result=skipped reason=marker" in result.stdout
    assert [p.name for p in rig.share.iterdir()] == [".tnwks-workspace-moved"]


def test_the_reset_step_uses_the_openshell_entry_of_the_config():
    env = env_of(init("sandbox-reset"))
    entry = config()["plugins"]["entries"]["openshell"]["config"]
    assert env["SANDBOX"] == INFRA
    assert env["OPENSHELL_GATEWAY_ENDPOINT"] == entry["gatewayEndpoint"]
    assert env["OPENSHELL_FROM"] == entry["from"]
    assert env["OPENSHELL_POLICY"] == entry["policy"]
    assert env["OPENSHELL_PROVIDERS"] == ""
    mounts = {m["mountPath"]: m.get("readOnly", False) for m in init("sandbox-reset")["volumeMounts"]}
    assert mounts["/home/node/config"] is True and mounts["/home/node/.config"] is True
    assert "/home/node/data" not in mounts


def test_the_share_is_the_workspace_of_the_gateway():
    spec = pod()
    (volume,) = [v for v in spec["volumes"] if v["name"] == "workspace-share"]
    assert volume["persistentVolumeClaim"] == {"claimName": "workspace-share"}
    users = [c for c in spec["initContainers"] + spec["containers"]
             if any(m["mountPath"] == "/home/node/data" for m in c.get("volumeMounts", []))]
    for container in users:
        mounts = {m["mountPath"]: m for m in container["volumeMounts"]}
        if container["name"] in ("prepare", "archive", "copy-in"):
            assert WORKSPACE_DIR not in mounts, container["name"]
        else:
            assert mounts[WORKSPACE_DIR]["name"] == "workspace-share", container["name"]
            assert not mounts[WORKSPACE_DIR].get("readOnly"), container["name"]
    (archive,) = [c for c in spec["initContainers"] if c["name"] == "archive"]
    assert archive["command"] == ["env", "ARCHIVE_SKIP=workspace-infra", "sh", "/scripts/archive-state.sh"]


def test_the_config_of_phase_3():
    cfg = config()
    assert cfg["plugins"]["entries"]["openshell"]["config"]["mode"] == "remote"
    assert cfg["agents"]["defaults"]["sandbox"]["prune"] == {"idleHours": 0, "maxAgeDays": 0}
    assert cfg["memory"]["search"]["extraPaths"] == [{"path": ".", "pattern": "**/*.md"}]
    assert "vault" not in cfg["mcp"]["servers"]


def test_the_scripts_are_in_the_scripts_of_the_pod():
    kustomization = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    (scripts,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "agent-scripts"]
    assert "sandbox-reset.sh=../../../shared/scripts/sandbox-reset.sh" in scripts["files"]
    assert "share-move.sh=../../../shared/scripts/share-move.sh" in scripts["files"]
