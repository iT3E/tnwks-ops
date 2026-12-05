"""Turns of the agent itself in listed sessions (agent image 0.15.0).

A turn that infra starts itself (the end of a sub-agent, the wake of a
watcher) has, at OpenClaw 2026.12.1, a web requester with no sender ID and
no device, so the requester check of the host approval plugin refused each
promptTools call on it before a card (the shape line of 2026-12-04 20:23).
The optional host-mode key webAgentTurnSessions of image 0.15.0 lists
session keys: such a turn in a listed session gets a card for a promptTools
tool, as a turn of the approver does. A host server call of such a turn
stays refused. The plugin takes the list only with webApproverDeviceIds.

The tests check the form of the list on each agent, the one session of
infra (the Control UI session of the owner), and that the pods of infra
run an image that reads the key.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
INFRA = AGENTS / "infra/agent"
CONFIGS = sorted(AGENTS.glob("*/agent/config/openclaw.json"))
MAX_SESSIONS = 8
# A session key, as the plugin reads it: agent:<agent ID>:<the rest>, no space.
SESSION_ID = re.compile(r"^agent:[a-z0-9][a-z0-9_-]{0,63}:\S{1,200}$")
# The agent image whose approval plugin reads webAgentTurnSessions.
SESSIONS_SINCE = (0, 15, 0)
AGENT_IMAGE = re.compile(r"^ghcr\.io/it3e/tnwks-agent-image:(\d+)\.(\d+)\.(\d+)@sha256:[0-9a-f]{64}$")
# The Control UI session of the owner with infra (owner decision 2026-12-05).
INFRA_SESSIONS = ["agent:infra:dashboard:7ce9a782-c5fd-406c-a041-00f581590c9d"]


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def plugin_config(c: dict) -> dict:
    return c.get("plugins", {}).get("entries", {}).get("host-approval", {}).get("config", {})


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.parts[-4])
def test_each_session_list_has_the_form_of_the_plugin_and_a_device_list(path):
    entry = plugin_config(load(path))
    if "webAgentTurnSessions" not in entry:
        return
    sessions = entry["webAgentTurnSessions"]
    assert isinstance(sessions, list) and len(sessions) <= MAX_SESSIONS, path
    assert all(isinstance(s, str) and SESSION_ID.fullmatch(s) for s in sessions), path
    assert len(set(sessions)) == len(sessions), path
    # A session of the agent itself only.
    agent = path.parts[-4]
    assert all(s.startswith(f"agent:{agent}:") for s in sessions), path
    if sessions:
        assert entry.get("webApproverDeviceIds"), path


def test_infra_lists_the_control_ui_session_of_the_owner_only():
    c = load(INFRA / "config/openclaw.json")
    assert plugin_config(c)["webAgentTurnSessions"] == INFRA_SESSIONS
    # The cards of such a turn go to the approver and show in the session.
    assert c["approvals"]["plugin"]["mode"] == "both"


def test_the_pods_of_infra_run_an_image_that_reads_the_session_list():
    docs = list(yaml.safe_load_all((INFRA / "app/deployment.yaml").read_text()))
    (d,) = [d for d in docs if d and d["kind"] == "Deployment"]
    pod = d["spec"]["template"]["spec"]
    seen = 0
    for c in pod["initContainers"] + pod["containers"]:
        m = AGENT_IMAGE.match(c["image"])
        if m:
            seen += 1
            assert tuple(int(x) for x in m.groups()) >= SESSIONS_SINCE, c["name"]
    assert seen > 0
