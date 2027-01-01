"""The creation source of a sandbox (tnwks-coe effort 0017).

OpenClaw uses a sandbox only when its annotation openclaw.ai/creation-source
says what it was made from. sandbox-reset.sh makes the sandboxes of the agents
on a share, so it must compute the value that OpenClaw computes. The formula is
withOpenShellCreationSource in extensions/openshell/src/creation-source.ts:
"v1:" and the sha256 of JSON.stringify([source, policy]), with source
"image:<from of the config>" and policy "sha256:<of the bytes of the file>".

READ_AT names the agent images whose OpenClaw was read for this. A new agent
image fails here: read creation-source.ts and createArgs of backend.ts at its
version of OpenClaw, change the script if they changed, then add the image.
"""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SCRIPT = AGENTS / "shared/scripts/sandbox-reset.sh"
READ_AT = {"0.35.1": "2026.12.14", "0.37.0": "2026.12.21", "0.37.1": "2026.12.21",
           "0.38.1": "2026.12.22", "0.39.0": "2026.12.24",
           "0.41.0": "2026.12.24"}
NAME = "oc-0123456789abcdef"
PROTECTED = ["oc-1xq4os1q6gv2p7xa", "oc-1mby7fbturlgxujj", "oc-5acepqz0eukpja2x", "oc-25avgnm0dieobjqf"]

FAKE = """#!/bin/sh
shift 2
case "$*" in
  "sandbox create --help") echo "      --detach    x" ;;
  "sandbox get "*)
    if [ ! -e "$FAKE/box" ]; then echo "Error: sandbox not found" >&2; exit 1; fi
    cat "$FAKE/box" ;;
  "sandbox delete "*) echo delete >> "$FAKE/log"; rm -f "$FAKE/box" ;;
  "sandbox create "*)
    for a in "$@"; do printf '%s\\n' "$a"; done > "$FAKE/create"
    echo create >> "$FAKE/log"
    if [ -e "$FAKE/lose" ]; then echo '{}' > "$FAKE/box"; exit 0; fi
    printf '{\\n  "annotations": {\\n    "%s": "%s"\\n  }\\n}\\n' "${10%%=*}" "${10#*=}" > "$FAKE/box" ;;
esac
"""


def source(image: str, policy: bytes) -> str:
    pair = [f"image:{image}", f"sha256:{hashlib.sha256(policy).hexdigest()}"]
    text = json.dumps(pair, separators=(",", ":"), ensure_ascii=False)
    return "v1:" + hashlib.sha256(text.encode()).hexdigest()


class Rig:
    def __init__(self, tmp, image, policy: bytes):
        tmp.chmod(0o700)
        self.tmp = tmp
        (tmp / "bin").mkdir()
        (tmp / "bin/openshell").write_text(FAKE)
        (tmp / "bin/openshell").chmod(0o755)
        self.policy = tmp / "policy.yaml"
        self.policy.write_bytes(policy)
        self.policy.chmod(0o644)
        self.env = dict(os.environ, PATH=f"{tmp}/bin:{os.environ['PATH']}", FAKE=str(tmp),
                        OPENSHELL_GATEWAY_ENDPOINT="https://gateway", OPENSHELL_FROM=image,
                        OPENSHELL_POLICY=str(self.policy), OPENSHELL_PROVIDERS="")

    def run(self, mode, name=NAME):
        return subprocess.run(["sh", str(SCRIPT), mode, name], env=self.env, capture_output=True, text=True,
                              timeout=60, check=False)

    def log(self):
        return (self.tmp / "log").read_text().split() if (self.tmp / "log").exists() else []


def entry(agent):
    config = json.loads((AGENTS / agent / "agent/config/openclaw.json").read_text())
    return config["plugins"]["entries"]["openshell"]["config"]


@pytest.mark.parametrize("agent", ["infra", "household"])
def test_the_openclaw_of_the_agent_image_was_read_for_the_formula(agent):
    text = (AGENTS / agent / "agent/app/deployment.yaml").read_text()
    tags = set(re.findall(r"ghcr\.io/it3e/tnwks-agent-image:([0-9.]+)@", text))
    assert tags and tags <= set(READ_AT), \
        f"read creation-source.ts and backend.ts at the OpenClaw of {tags - set(READ_AT)}, then add it to READ_AT"


@pytest.mark.parametrize("agent", ["infra", "household"])
def test_the_annotation_and_the_arguments_are_those_of_openclaw(tmp_path, agent):
    config = entry(agent)
    assert config["autoProviders"] is False and not config.get("gpu") and not config.get("providers")
    policy = (AGENTS / agent / "agent/config/sandbox-policy.yaml").read_bytes()
    rig = Rig(tmp_path, config["from"], policy)
    result = rig.run("reset")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "create").read_text().splitlines() == [
        "sandbox", "create", "--name", NAME, "--from", config["from"], "--policy", str(rig.policy),
        "--annotation", f"openclaw.ai/creation-source={source(config['from'], policy)}",
        "--no-auto-providers", "--detach", "--", "sleep", "infinity"]


def test_the_formula_on_fixed_values():
    """The hash of a fixed text, so that a change of source() shows."""
    text = b'["image:example.org/a:1","sha256:' + hashlib.sha256(b"version: 1\n").hexdigest().encode() + b'"]'
    assert source("example.org/a:1", b"version: 1\n") == "v1:" + hashlib.sha256(text).hexdigest()


def test_check_tells_a_sandbox_of_another_source_and_changes_nothing(tmp_path):
    rig = Rig(tmp_path, "example.org/a:1", b"version: 1\n")
    assert rig.run("check").returncode == 3 and rig.log() == []
    assert rig.run("reset").returncode == 0
    assert rig.run("check").returncode == 0
    rig.env["OPENSHELL_FROM"] = "example.org/a:2"
    assert rig.run("check").returncode == 3
    rig.env["OPENSHELL_FROM"] = "example.org/a:1"
    rig.policy.write_bytes(b"version: 2\n")
    assert rig.run("check").returncode == 3
    assert rig.log() == ["create"]
    (tmp_path / "bin/openshell").write_text("#!/bin/sh\necho transport error >&2\nexit 1\n")
    assert rig.run("check").returncode == 2


def test_a_create_that_loses_the_annotation_fails(tmp_path):
    rig = Rig(tmp_path, "example.org/a:1", b"version: 1\n")
    (tmp_path / "lose").write_text("")
    result = rig.run("reset")
    assert result.returncode == 2 and "has no annotation" in result.stderr


@pytest.mark.parametrize("case", ["group can write", "two names", "open folder", "folder", "local image", "archive"])
def test_a_source_that_openclaw_would_refuse_is_refused_before_the_delete(tmp_path, case):
    rig = Rig(tmp_path, "example.org/a:1", b"version: 1\n")
    (tmp_path / "box").write_text("{}\n")
    if case == "group can write":
        rig.policy.chmod(0o664)
    elif case == "two names":
        os.link(rig.policy, tmp_path / "second")
    elif case == "open folder":
        tmp_path.chmod(0o777)
    elif case == "folder":
        rig.env["OPENSHELL_POLICY"] = str(tmp_path / "bin")
    elif case == "local image":
        rig.env["OPENSHELL_FROM"] = "./image"
    else:
        rig.env["OPENSHELL_FROM"] = "rootfs.tar.gz"
    result = rig.run("reset")
    assert result.returncode == 2 and "refused" in result.stderr
    assert rig.log() == []


def test_a_policy_behind_the_links_of_a_config_volume_is_taken(tmp_path):
    rig = Rig(tmp_path, "example.org/a:1", b"version: 1\n")
    (tmp_path / "..now").mkdir(mode=0o755)
    rig.policy.rename(tmp_path / "..now/policy.yaml")
    (tmp_path / "..data").symlink_to("..now")
    rig.policy.symlink_to("..data/policy.yaml")
    assert rig.run("reset").returncode == 0


@pytest.mark.parametrize("name", PROTECTED)
def test_a_bare_delete_of_a_protected_sandbox_is_refused(tmp_path, name):
    rig = Rig(tmp_path, "example.org/a:1", b"version: 1\n")
    (tmp_path / "box").write_text("{}\n")
    result = rig.run("delete", name)
    assert result.returncode == 2 and "protected" in result.stderr and rig.log() == []


def test_the_runbook_leaves_a_sandbox_on_a_share_as_it_is():
    """A reset while the gateway runs lets OpenClaw make the sandbox and empty the share."""
    text = (ROOT / "docs/apps/agent-platform-runbook.md").read_text()
    section = text.split("### AgentSandboxToolsFailing\n")[1].split("\n### ")[0]
    fix = " ".join(section.split("**Fix.**")[1].split())
    on_a_share = fix.split("For any other agent")[0]
    assert "do not reset, do not recreate and do not delete the sandbox" in on_a_share
    assert "ask the owner" in on_a_share and "The gateway container does not run." in on_a_share
