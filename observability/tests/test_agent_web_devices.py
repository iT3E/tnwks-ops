"""The paired devices of the approver, and the plugin cards in the session
that asked (agent image 0.13.0, OpenClaw 2026.12.1).

The host approval plugin of the image takes an optional host-mode key,
webApproverDeviceIds: at most 8 paired device IDs of the approver (no empty
ID, no space). A Control UI turn (channel "webchat") whose
requester.deviceId is in the list counts as a turn of the approver. With
that list, and only with it, the plugin allows approvals.plugin.mode
"both" (the card also shows in the session that asked; the targets stay
the approver only, in his Telegram direct chat) and, from image 0.22.0,
"session" with no targets (the card shows only in the session that asked).

The tests check:

- infra sets mode "session" and a list of the form; each host-mode agent
  config with mode "both" or "session" has such a list (the load check of
  the plugin, mirrored);
- infra forwards no card, and its approver is still the one on Telegram;
- the values check of infra runs the check of the plugin with the same
  rule, and the pods of infra run an image that reads the key;
- the host prompt is in the read guidance of infra, which the Agent
  Guidance plugin adds on each channel, and no longer a Telegram-only
  system prompt.

The container run of the plugin on this config is in test_write_guard.py
(the ask tools) and test_infra_flux_writes.py (the Flux writes).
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
MAX_DEVICES = 8
DEVICE_ID = re.compile(r"^\S{1,256}$")
# The agent image whose approval plugin reads webApproverDeviceIds.
DEVICES_SINCE = (0, 13, 0)
# The agent image whose approval plugin takes the mode "session" with no targets.
SESSION_SINCE = (0, 22, 0)
AGENT_IMAGE = re.compile(r"^ghcr\.io/it3e/tnwks-agent-image:(\d+)\.(\d+)\.(\d+)@sha256:[0-9a-f]{64}$")
APPROVER = "${TELEGRAM_ALLOW_FROM}"


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def plugin_config(c: dict) -> dict:
    return c.get("plugins", {}).get("entries", {}).get("host-approval", {}).get("config", {})


def product_errors(c: dict) -> list[str]:
    """The mode rule of checkProductConfig (lib.js) with the allowBoth that
    index.js gives it: "both" and "session" only with a device of the
    approver; under "session" no targets, under the others the approver
    only. A device
    list of a bad form is refused before (splitWebApprover)."""
    errors = []
    devices = plugin_config(c).get("webApproverDeviceIds")
    if devices is not None and not (isinstance(devices, list) and len(devices) <= MAX_DEVICES
                                    and all(isinstance(d, str) and DEVICE_ID.fullmatch(d) for d in devices)):
        return ["webApproverDeviceIds: a list of at most 8 paired device IDs"]
    allow_both = bool(devices)
    plugin = c.get("approvals", {}).get("plugin", {})
    mode = plugin.get("mode")
    session_only = allow_both and mode == "session"
    if mode != "targets" and not (allow_both and mode == "both") and not session_only:
        errors.append("approvals.plugin.mode")
    entry = plugin_config(c)
    targets = plugin.get("targets", [])
    if session_only:
        if "targets" in plugin and plugin["targets"] != []:
            errors.append("approvals.plugin.targets")
    elif (len(targets) != 1 or targets[0].get("channel") != entry.get("approvalChannel")
            or str(targets[0].get("to")) != entry.get("approverId") or "threadId" in targets[0]):
        errors.append("approvals.plugin.targets")
    return errors


def test_infra_shows_the_cards_in_the_session_only_with_a_device_list():
    c = load(INFRA / "config/openclaw.json")
    assert c["approvals"]["plugin"]["mode"] == "session"
    devices = plugin_config(c)["webApproverDeviceIds"]
    assert isinstance(devices, list) and 1 <= len(devices) <= MAX_DEVICES
    assert len(set(devices)) == len(devices)
    for d in devices:
        assert isinstance(d, str) and DEVICE_ID.fullmatch(d), d
    # The Control UI user of 0.11.0 stays.
    assert plugin_config(c)["webApproverId"] == "c1fdf292-2ec5-43ba-b478-c732ac70ee25"
    assert product_errors(c) == []


def test_infra_forwards_no_card_and_the_approver_stays():
    c = load(INFRA / "config/openclaw.json")
    entry = plugin_config(c)
    assert entry["approverId"] == APPROVER and entry["approvalChannel"] == "telegram"
    # Each card shows only in the session that asked: no targets, so no copy
    # in the Telegram direct chat of the owner.
    assert c["approvals"]["plugin"] == {"enabled": True, "mode": "session"}
    assert c["channels"]["telegram"]["execApprovals"] == {"enabled": True, "approvers": [APPROVER]}


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.parts[-4])
def test_each_host_mode_agent_with_the_mode_both_or_session_has_a_device_list(path):
    c = load(path)
    if c.get("approvals", {}).get("plugin", {}).get("mode") not in ("both", "session"):
        return
    # The household mode has its own check (household.js).
    if plugin_config(c).get("mode") == "household":
        return
    devices = plugin_config(c).get("webApproverDeviceIds")
    assert isinstance(devices, list) and 1 <= len(devices) <= MAX_DEVICES, path
    assert all(isinstance(d, str) and DEVICE_ID.fullmatch(d) for d in devices), path
    assert product_errors(c) == [], path


def both(devices) -> dict:
    c = load(INFRA / "config/openclaw.json")
    c["approvals"]["plugin"] = {"enabled": True, "mode": "both",
                                "targets": [{"channel": "telegram", "to": APPROVER}]}
    if devices is None:
        del plugin_config(c)["webApproverDeviceIds"]
    else:
        plugin_config(c)["webApproverDeviceIds"] = devices
    return c


@pytest.mark.parametrize("devices", [None, [], [""], ["a b"], ["x" * 257], [f"d{i}" for i in range(9)], "d1", [1]],
                         ids=["no key", "empty", "empty ID", "space", "too long", "nine", "a string", "a number"])
def test_the_mode_both_with_no_device_or_a_bad_list_is_refused(devices):
    assert product_errors(both(devices))


def test_the_mode_both_with_a_device_list_and_another_target_is_refused():
    c = both(["d1"])
    c["approvals"]["plugin"]["targets"].append({"channel": "telegram", "to": "1000000002"})
    assert product_errors(c) == ["approvals.plugin.targets"]
    c = both(["d1"])
    c["approvals"]["plugin"]["targets"] = [{"channel": "webchat", "to": APPROVER}]
    assert product_errors(c) == ["approvals.plugin.targets"]


def test_the_mode_targets_needs_no_device():
    c = both(None)
    c["approvals"]["plugin"]["mode"] = "targets"
    assert product_errors(c) == []


def session(devices) -> dict:
    c = both(devices)
    c["approvals"]["plugin"] = {"enabled": True, "mode": "session"}
    return c


@pytest.mark.parametrize("devices", [None, [], [""], ["a b"], ["x" * 257], [f"d{i}" for i in range(9)], "d1", [1]],
                         ids=["no key", "empty", "empty ID", "space", "too long", "nine", "a string", "a number"])
def test_the_mode_session_with_no_device_or_a_bad_list_is_refused(devices):
    assert product_errors(session(devices))


@pytest.mark.parametrize("targets", [[{"channel": "telegram", "to": APPROVER}], [{"channel": "webchat", "to": APPROVER}],
                                     None, {}],
                         ids=["the approver", "webchat", "null", "an object"])
def test_the_mode_session_with_any_target_is_refused(targets):
    c = session(["d1"])
    c["approvals"]["plugin"]["targets"] = targets
    assert product_errors(c) == ["approvals.plugin.targets"]


def test_the_mode_session_with_a_device_and_no_targets_passes():
    c = session(["d1"])
    assert product_errors(c) == []
    c["approvals"]["plugin"]["targets"] = []
    assert product_errors(c) == []


def infra_pod() -> dict:
    (d,) = [d for d in yaml.safe_load_all((INFRA / "app/deployment.yaml").read_text())
            if d and d["kind"] == "Deployment"]
    return d["spec"]["template"]["spec"]


def test_the_values_check_of_infra_allows_both_only_with_devices():
    (check,) = [c for c in infra_pod()["initContainers"] if c["name"] == "values-check"]
    script = check["command"][2]
    assert "splitWebApprover(entry.config)" in script
    assert re.search(r"lib\.checkProductConfig\(c, parsed\.config, process\.env,\s*\{ allowBoth: "
                     r"web\.devices\.length > 0 \}\)", script)


def test_the_pods_of_infra_run_an_image_that_reads_the_device_list():
    pod = infra_pod()
    for c in pod["initContainers"] + pod["containers"]:
        m = AGENT_IMAGE.match(c["image"])
        if m:
            assert tuple(int(x) for x in m.groups()) >= DEVICES_SINCE, c["name"]


def test_the_pods_of_infra_run_an_image_that_takes_the_mode_session():
    seen = 0
    for c in infra_pod()["initContainers"] + infra_pod()["containers"]:
        m = AGENT_IMAGE.match(c["image"])
        if m:
            seen += 1
            assert tuple(int(x) for x in m.groups()) >= SESSION_SINCE, c["name"]
    assert seen


def words(text: str) -> str:
    return " ".join(text.replace("`", "").split())


def test_the_host_prompt_is_in_the_read_guidance_on_each_channel():
    c = load(INFRA / "config/openclaw.json")
    # No Telegram-only system prompt: the text is in the read guidance.
    assert "systemPrompt" not in json.dumps(c["channels"])
    assert "direct" not in c["channels"]["telegram"]
    guidance = c["plugins"]["entries"]["agent-guidance"]["config"]
    assert guidance["agents"] == ["infra"] and "read-guidance.md" in guidance["append"]
    path = INFRA / "config/read-guidance.md"
    # The limit of a file of the Agent Guidance plugin.
    assert len(path.read_bytes()) <= 16 * 1024
    text = words(path.read_text())
    for line in (
        (
            "The host means the Windows hosts and the WSL distros that the host__ tools reach "
            "(host__list-connections names them). It is never your sandbox and never a node of a cluster."
        ),
        (
            "For a command on a host, call host__read-command. A command that is not on the read list asks the "
            "owner before it runs, so call it anyway and let him decide."
        ),
        "Never answer a question about a host with exec in your sandbox or with the cluster tools.",
    ):
        assert line in text, line
