"""HA-MCP for the household coordinator (docs/apps/home-assistant.md, "HA-MCP
route"): the class of each tool of the pinned image, the two routes of the
gateway, the guardrails G-C to G-F, the server, its network rule, the
coordinator and the probe.

The container tests at the end send a table of calls through the pinned
gateway to a fake server, and check that a call the guardrails or the rule
refuse never reaches it (CI only).
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "kubernetes/apps/ai/mcp-gateway/tools"
sys.path.insert(0, str(TOOLS))
import hamcp_tools
from test_hass_tools import plugin_matches
from test_mcp_gateway import config

SPEC = hamcp_tools.classes()
DUMP = hamcp_tools.dump()
ROUTE, ASK = hamcp_tools.ROUTE, hamcp_tools.ASK_ROUTE
ROUTES = {ROUTE: 48, ASK: 16}
APP = ROOT / "kubernetes/apps/ai/agents/household/ha-mcp"
PUPPET = ROOT / "kubernetes/apps/ai/agents/household/puppet"
LOVELACE = ROOT / "kubernetes/apps/home-automation/home-assistant/app/config/lovelace/dashboards"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"
HOUSEHOLD_AGENT = ROOT / "kubernetes/apps/ai/agents/household/agent/config/openclaw.json"
HOUSEHOLD_POLICY = ROOT / "kubernetes/apps/ai/agents/household/agent/config/policy.jsonc"
PLATFORM_CHECKS = ROOT / "kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py"
SERVER = "http://ha-mcp.agents-household.svc.cluster.local:8086/mcp"
PUPPET_URL = "http://puppet.agents-household.svc.cluster.local:10000"

# The tools that the owner turned off: none is on a route, and the server
# disables each (DISABLED_TOOLS).
MUST_BE_OFF = ["ha_call_delete_tool", "ha_call_event", "ha_call_read_tool", "ha_call_write_tool",
               "ha_config_get_yaml", "ha_config_set_yaml", "ha_dev_manage_server", "ha_dev_manage_settings",
               "ha_eval_template", "ha_get_app", "ha_get_camera_image", "ha_manage_app", "ha_manage_backup",
               "ha_manage_custom_tool", "ha_manage_hacs", "ha_manage_security_policy", "ha_manage_updates",
               "ha_report_issue", "ha_search_tools"]
# The file tools of the house content (G-F), and the two calls that a person
# confirms on a card.
FREE_FILE_TOOLS = ["ha_list_files", "ha_read_file", "ha_write_file"]
ASK_FILE_AND_RESTART = ["ha_delete_file", "ha_restart"]
# A remove that stays on the free route: an item of a to do list, as
# todo__HassListRemoveItem on household-hass.
FREE_REMOVES = {"ha_remove_todo_item"}


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def route(name: str) -> dict:
    (r,) = [r for r in config()["routes"] if r["name"] == name]
    return r


def route_text(name: str) -> str:
    text = GATEWAY_CONFIG.read_text()
    return re.search(rf"(?ms)^  - name: {re.escape(name)}\n.*?(?=^  - name: |^  # |\Z)", text).group(0)


def names(route_name: str) -> list[str]:
    return hamcp_tools.route_names(SPEC, route_name)


def test_each_tool_of_the_dump_has_one_class_and_each_class_one_route():
    assert hamcp_tools.problems(SPEC, DUMP["tools"]) == []


def test_a_new_tool_of_the_server_fails_until_it_has_a_class():
    tools = sorted([*DUMP["tools"], {"name": "ha_new_tool", "file": "x.py", "hint": "write"}],
                   key=lambda t: t["name"])
    assert hamcp_tools.problems(SPEC, tools) == ["ha_new_tool of the dump has no class"]


def test_a_tool_in_two_classes_and_a_route_with_the_class_off_fail():
    spec = copy.deepcopy(SPEC)
    spec["classes"]["device-control"]["tools"].append("ha_eval_template")
    spec["routes"][ASK]["classes"].append("off")
    found = hamcp_tools.problems(spec, DUMP["tools"])
    assert "ha_eval_template is in the classes device-control and off" in found
    assert f"route {ASK} has the class off" in found


def test_the_dump_is_of_the_pinned_image():
    image = app_container()["image"]
    assert re.fullmatch(r"\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", image["tag"])
    assert DUMP["image"] == f"{image['repository']}:{image['tag']}"


@pytest.mark.parametrize("name", ROUTES)
def test_each_route_has_its_count_of_tools(name):
    assert len(names(name)) == ROUTES[name]


def test_the_tools_the_owner_turned_off_are_off():
    owner = hamcp_tools.class_of(SPEC)
    assert [n for n in MUST_BE_OFF if owner.get(n) != "off"] == []


def test_the_file_tools_are_free_and_a_delete_and_the_restart_ask_a_person():
    assert SPEC["classes"]["house-files"]["tools"] == FREE_FILE_TOOLS
    assert set(FREE_FILE_TOOLS) <= set(names(ROUTE)) and not set(FREE_FILE_TOOLS) & set(names(ASK))
    assert set(ASK_FILE_AND_RESTART) <= set(names(ASK)) and not set(ASK_FILE_AND_RESTART) & set(names(ROUTE))


def test_each_remove_and_delete_asks_a_person_or_is_off():
    owner = hamcp_tools.class_of(SPEC)
    for tool in DUMP["tools"]:
        name = tool["name"]
        if re.search(r"_(remove|delete)_", name) and name not in FREE_REMOVES:
            assert name in names(ASK) or owner[name] == "off", name
    assert "ha_set_integration" in names(ASK)
    assert not set(names(ROUTE)) & set(names(ASK))


def test_the_rule_of_each_route_names_its_tools_and_reaches_the_server():
    for name in ROUTES:
        (listed,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", route_text(name), re.DOTALL)
        assert sorted(re.findall(r'"([^"]+)"', listed)) == names(name), name
        r = route(name)
        assert [t["mcp"]["host"] for b in r["backends"] for t in b["mcp"]["targets"]] == [SERVER]
        assert "backendAuth" not in json.dumps(r)


def test_the_coordinator_and_the_probe_open_the_free_route_and_the_coordinator_alone_the_ask_route():
    def clients(name):
        return [k["metadata"]["client"] for k in route(name)["policies"]["apiKey"]["keys"]]

    assert clients(ROUTE) == ["coordinator", "household-probe"]
    assert clients(ASK) == ["coordinator"]
    assert route_text(ASK).count('] && apiKey.client == "coordinator"') == 1


def test_the_guardrails_run_on_the_free_route_then_the_probe_guard():
    processors = route(ROUTE)["policies"]["mcpGuardrails"]["processors"]
    assert [p["condition"] for p in processors[:-1]] == list(hamcp_tools.GUARDS.values())
    assert [p["reject"] for p in processors[:-1]] == [hamcp_tools.REJECTS[g] for g in hamcp_tools.GUARDS]
    assert all(p["methods"] == {"tools/call": "request"} for p in processors)
    for guard, condition in hamcp_tools.GUARDS.items():
        tools = re.findall(r"'(ha_\w+)'", condition)
        assert tools and set(tools) <= set(names(ROUTE)), guard
    probe = processors[-1]["condition"]
    assert probe.startswith("apiKey.client == 'household-probe' &&")
    assert sorted(re.findall(r"'(ha_\w+)'", probe)) == names(ROUTE)


def test_the_ask_route_checks_the_path_of_a_delete():
    (processor,) = route(ASK)["policies"]["mcpGuardrails"]["processors"]
    assert processor == {"kind": "expression", "methods": {"tools/call": "request"},
                         "condition": hamcp_tools.ASK_GUARDS["G-F"], "reject": hamcp_tools.ASK_REJECTS["G-F"]}
    assert re.findall(r"'(ha_\w+)'", processor["condition"]) == ["ha_delete_file"]


def test_the_rule_gives_the_probe_no_file_tool():
    """The guardrails of the gateway run before the rule, so the probe finds
    G-F with no right to a file tool."""
    text = route_text(ROUTE)
    (own,) = re.findall(r'apiKey\.client == "household-probe" &&\s*\((.*?)\)', text, re.DOTALL)
    assert re.findall(r'mcp\.tool\.name == "(\w+)"', own) == ["ha_call_service"]


# The optional arguments of ha_call_service and ha_set_entity as a client sends
# them when it fills in the defaults of the schema (null). On 2026-12-09 the
# coordinator's calls came in this form, and G-C and G-E refused each one.
CALL_SERVICE_NULLS = {
    "entity_id": None, "data": None, "return_response": None, "wait": None, "verbose": None,
    "result_fields": None, "result_attribute_keys": None, "ws_command": None,
}
SET_ENTITY_NULLS = {"entity_id_parts": None, "expose_new_entities": None, "expose_to": None, "new_entity_id": None}


# The paths of G-F. A read, a write and a delete take a file of the house
# content, a list takes a folder of it.
HOUSE_FILES = [
    "packages/lights.yaml", "packages/rooms/kitchen.yaml", "packages/..a.yaml", "dashboards/house.yaml",
    "www/tnwks-kitchen/kitchen-cards.js", "www/tnwks-security/person-alerts-card.js",
    "custom_components/kitchen_lists/__init__.py", "custom_components/pacific_power_credits/translations/en.json",
    "lovelace/resources/house.yaml", "lovelace/dashboards/house.yaml",
]
HOUSE_FOLDERS = [
    "packages", "packages/", "dashboards/", "www/tnwks-kitchen", "www/tnwks-security/",
    "custom_components/kitchen_lists/", "custom_components/pacific_power_credits",
    "lovelace/resources", "lovelace/resources/", "lovelace/dashboards", "lovelace/dashboards/",
]
# G-F reads the name only: for a read, a write or a delete, a folder below a
# house folder has the form of a file, and the server refuses it.
HOUSE_SUBFOLDERS = ["packages/rooms", "packages/rooms/", "custom_components/pacific_power_credits/translations"]
# Refused by each file tool.
OTHER_PATHS = [
    "", ".", "..", "/", "configuration.yaml", "secrets.yaml", ".storage/auth", "home-assistant.log",
    "/config/packages/lights.yaml", "/packages/lights.yaml", "/share/x", "./packages/lights.yaml",
    "../packages/lights.yaml", "packages/..", "packages/../configuration.yaml", "packages/./lights.yaml",
    "packages/a/../../configuration.yaml", "packages/lights.yaml/..", "packages//lights.yaml", "packages//",
    "packages\\lights.yaml", "packages/..\\configuration.yaml", "packages/%2e%2e/configuration.yaml",
    "packages/%2E%2E%2Fconfiguration.yaml", "packages/lights.yaml%00", "packages/lights.yaml\n", "packages/a b.yaml",
    " packages/lights.yaml", "Packages/lights.yaml", "packages2/lights.yaml", "packages2", "packages.yaml",
    "x/packages/lights.yaml", "dashboards2/house.yaml", "www", "www/", "www/other.js", "www/tnwks-kitchen2/x.js",
    "www/tnwks-kitchen/../other.js", "custom_components", "custom_components/ha_mcp_tools/__init__.py",
    "custom_components/kitchen_lists2/x.py", "lovelace", "lovelace/", "lovelace/resources/infra.yaml",
    "lovelace/dashboards/infra.yaml", "lovelace/resources/house_yaml", "lovelace/resources/house.yaml.bak",
    "lovelace/resources/house.yaml/x", "themes/x.yaml", "custom_templates/x.jinja", "blueprints/x.yaml",
    None, 5, True, ["packages/lights.yaml"], {"path": "packages/lights.yaml"},
]


def file_calls(tool: str) -> list[tuple]:
    """The calls of a file tool with each path, good and bad, and none."""
    more = {"ha_write_file": {"content": "x"}, "ha_delete_file": {"confirm": True}}.get(tool, {})
    good, other = ([*HOUSE_FOLDERS, *HOUSE_SUBFOLDERS], []) if tool == "ha_list_files" else (HOUSE_FILES, HOUSE_FOLDERS)
    return [
        *((tool, {**more, "path": p}, None) for p in good),
        *((tool, {**more, "path": p}, "G-F") for p in [*other, *OTHER_PATHS]),
        (tool, more, "G-F"),
        (tool, {**more, "Path": "packages/lights.yaml"}, "G-F"),
    ]


# The calls of G-G. The three dashboards of the house and a name that is not
# in git pass, with each view.
SHOT = "ha_get_dashboard_screenshot"
SHOT_NULLS = {"dashboard_path": None, "view_path": None, "viewport_presets": None, "orientation": None, "theme": None,
              "language": None, "dark_mode": False, "full_page": False}
HOUSE_DASHBOARDS = ["kitchen-display", "home-hub", "home-security", "garden-plan", "new-2027-board"]
OTHER_PAGES = [
    "home-monitoring", "developer-tools", "media-browser", "voice-satellite", "shopping-list", "config", "profile",
    "history", "logbook", "energy", "map", "todo", "calendar", "hacs", "lovelace", "default", "home", "security", "0",
    "", " ", "-", "a-", "-a", "a--b", "Home-Hub", "HOME-MONITORING", "home_hub", " home-hub", "home-hub ", "home-hub\n",
    "/home-hub", "home-hub/", "home-hub/home", "home-hub/../config", "../config", "home-hub#x", "home-hub?x=1",
    "home%2Dhub", "home-hub%2f..%2fconfig", "%63onfig-x", "config/tools", "home-hub\\config", "höme-hub",
    "home‐hub", "http://home-hub", None, 0, 1, True, ["home-hub"], {"a": "home-hub"},
]
VIEWS = ["home", "robovac", "energy", "0", "3", "a_b-C1"]
OTHER_VIEWS = ["", "..", ".", "../config", "home/..", "/config", "home/x", "home#calendar", "home?x", "%2e%2e", "a b",
               "home\n", 0, True, ["home"]]
SCREENSHOT_CALLS = [
    *((SHOT, {"url_path": u}, None) for u in HOUSE_DASHBOARDS),
    *((SHOT, {**SHOT_NULLS, "url_path": u}, None) for u in HOUSE_DASHBOARDS),
    *((SHOT, {"url_path": "home-hub", "view_path": v}, None) for v in VIEWS),
    *((SHOT, {"url_path": u}, "G-G") for u in OTHER_PAGES),
    *((SHOT, {"url_path": "home-hub", "view_path": v}, "G-G") for v in OTHER_VIEWS),
    (SHOT, {}, "G-G"),
    (SHOT, SHOT_NULLS, "G-G"),
    (SHOT, {"view_path": "home"}, "G-G"),
    (SHOT, {"Url_path": "home-hub"}, "G-G"),
    # A raw path, also of a house dashboard, and next to a good url_path.
    *((SHOT, {"dashboard_path": p}, "G-G") for p in ("home-hub", "home-hub/home", "config", "lovelace/0", "", 0)),
    (SHOT, {"url_path": "home-hub", "dashboard_path": "config"}, "G-G"),
    # The two options that use the same browser.
    *((tool, {option: True, "url_path": u}, None) for tool, option in hamcp_tools.SCREENSHOT_OPTIONS.items()
      for u in HOUSE_DASHBOARDS),
    *((tool, {option: on, "url_path": u}, "G-G") for tool, option in hamcp_tools.SCREENSHOT_OPTIONS.items()
      for on in (True, "true", "True", 1) for u in ("home-monitoring", "developer-tools", "config", None)),
    *((tool, {option: True, "url_path": "home-hub", "view_path": "../config"}, "G-G")
      for tool, option in hamcp_tools.SCREENSHOT_OPTIONS.items()),
    *((tool, {option: True}, "G-G") for tool, option in hamcp_tools.SCREENSHOT_OPTIONS.items()),
    # With no screenshot the config of each dashboard stays free, as before.
    *((tool, {option: off, "url_path": "home-monitoring"}, None)
      for tool, option in hamcp_tools.SCREENSHOT_OPTIONS.items() for off in (False, None)),
    ("ha_config_get_dashboard", {"list_only": True}, None),
    ("ha_config_get_dashboard", {"url_path": "lovelace"}, None),
]


FILE_CALLS = [c for tool in ("ha_list_files", "ha_read_file", "ha_write_file") for c in file_calls(tool)] + [
    ("ha_list_files", {"path": "packages/", "pattern": "*.yaml"}, None),
    ("ha_list_files", {"path": "packages/", "pattern": None}, None),
    ("ha_read_file", {"path": "packages/lights.yaml", "tail_lines": None, "yaml_path": None}, None),
    ("ha_write_file", {"path": "dashboards/house.yaml", "content": None, "overwrite": False, "create_dirs": True,
                       "edits": [{"old": "a", "new": "b"}]}, None),
]
# The calls of the ask route (after the card): G-F on a delete, and no
# guardrail on the restart or a remove.
ASK_CALLS = [
    *file_calls("ha_delete_file"),
    ("ha_restart", {"confirm": True}, None),
    ("ha_config_remove_automation", {"identifier": "automation.x"}, None),
]


# Each call of the table: the tool, its arguments, and the guardrail that
# refuses it (None: it goes through). The container test sends the same
# table through the pinned gateway.
CALLS = [
    ("ha_call_service", {"domain": "light", "service": "turn_on", "entity_id": "light.kitchen"}, None),
    ("ha_call_service", {"domain": "homeassistant", "service": "turn_off", "entity_id": "switch.fan"}, None),
    ("ha_call_service", {"domain": "homeassistant", "service": "toggle", "entity_id": "switch.fan"}, None),
    ("ha_call_service", {"domain": "homeassistant", "service": "update_entity", "entity_id": "sensor.x"}, None),
    ("ha_call_service", {"domain": "homeassistant", "service": "reload_core_config"}, None),
    ("ha_call_service", {"domain": "homeassistant", "service": "reload_all"}, None),
    ("ha_call_service", {"domain": "notify", "service": "mobile_app_phone", "data": {"message": "hi"}}, None),
    ("ha_call_service", {"domain": "automation", "service": "trigger", "entity_id": "automation.x"}, None),
    ("ha_call_service", {"domain": "script", "service": "turn_on", "entity_id": "script.x"}, None),
    ("ha_call_service", {"domain": "scene", "service": "turn_on", "entity_id": "scene.x"}, None),
    ("ha_call_service", {"domain": "input_boolean", "service": "toggle", "entity_id": "input_boolean.x"}, None),
    ("ha_call_service", {"domain": "timer", "service": "start", "entity_id": "timer.x"}, None),
    ("ha_call_service", {"domain": "counter", "service": "increment", "entity_id": "counter.x"}, None),
    ("ha_call_service", {"domain": "climate", "service": "set_temperature", "return_response": False}, None),
    ("ha_call_service", {"domain": "homeassistant", "service": "restart"}, "G-C"),
    ("ha_call_service", {"domain": "homeassistant", "service": "stop"}, "G-C"),
    ("ha_call_service", {"domain": "homeassistant", "service": "set_location", "data": {"latitude": 0}}, "G-C"),
    ("ha_call_service", {"domain": "homeassistant", "service": "check_config"}, "G-C"),
    ("ha_call_service", {"domain": "homeassistant", "service": "reload_"}, "G-C"),
    ("ha_call_service", {"domain": "hassio", "service": "host_reboot"}, "G-C"),
    ("ha_call_service", {"domain": "backup", "service": "create"}, "G-C"),
    ("ha_call_service", {"domain": "update", "service": "install", "entity_id": "update.x"}, "G-C"),
    ("ha_call_service", {"domain": "recorder", "service": "purge"}, "G-C"),
    ("ha_call_service", {"domain": "shell_command", "service": "x"}, "G-C"),
    ("ha_call_service", {"domain": "python_script", "service": "x"}, "G-C"),
    ("ha_call_service", {"domain": "pyscript", "service": "x"}, "G-C"),
    ("ha_call_service", {"domain": "cloud", "service": "remote_connect"}, "G-C"),
    ("ha_call_service", {"domain": "person", "service": "reload"}, "G-C"),
    ("ha_call_service", {"domain": "auth", "service": "x"}, "G-C"),
    ("ha_call_service", {"domain": "HomeAssistant", "service": "restart"}, "G-C"),
    ("ha_call_service", {"domain": "homeassistant", "service": "Restart"}, "G-C"),
    ("ha_call_service", {"domain": " hassio", "service": "host_reboot"}, "G-C"),
    ("ha_call_service", {"ws_command": "auth/current_user"}, "G-C"),
    ("ha_call_service", {"domain": "light", "service": "turn_on", "ws_command": "backup/generate"}, "G-C"),
    ("ha_call_service", {"service": "restart"}, "G-C"),
    ("ha_call_service", {"domain": "homeassistant"}, "G-C"),
    ("ha_call_service", {"domain": 5, "service": "restart"}, "G-C"),
    ("ha_call_service", {"domain": None, "service": "restart"}, "G-C"),
    ("ha_get_logs", {"source": "logbook"}, None),
    ("ha_get_logs", {"source": "system"}, None),
    ("ha_get_logs", {"source": "error_log"}, None),
    ("ha_get_logs", {"source": "supervisor"}, "G-D"),
    ("ha_get_logs", {"source": "system_service"}, "G-D"),
    ("ha_get_logs", {"source": "logbook", "sources": ["host"]}, "G-D"),
    ("ha_set_entity", {"entity_id": "light.x", "name": "Kitchen"}, None),
    ("ha_set_entity", {"entity_id": "light.x", "area_id": "kitchen", "labels": ["a"]}, None),
    ("ha_set_entity", {"entity_id": "light.x", "new_entity_id": "light.y"}, "G-E"),
    ("ha_set_entity", {"entity_id": "lock.door", "expose_to": {"conversation": True}}, "G-E"),
    ("ha_set_entity", {"entity_id": "light.x", "expose_new_entities": True}, "G-E"),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "automation", "service": "trigger", "entity_id": "automation.x"}, None),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "automation", "service": "turn_off", "entity_id": "automation.x"}, None),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "logbook", "service": "log", "data": {"name": "Alfred", "message": "test"}}, None),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "homeassistant", "service": "update_entity", "entity_id": "sensor.x"}, None),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "persistent_notification", "service": "create", "data": {"message": "test"}}, None),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "notify", "service": "mobile_app_phone", "data": {"message": "test"}}, None),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "homeassistant", "service": "restart"}, "G-C"),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "backup", "service": "create"}, "G-C"),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "ws_command": "auth/current_user"}, "G-C"),
    ("ha_call_service", {**CALL_SERVICE_NULLS, "domain": "light", "service": "turn_on", "ws_command": "backup/generate"}, "G-C"),
    ("ha_get_logs", {"source": "logbook", "sources": None}, None),
    ("ha_get_logs", {"source": "supervisor", "sources": None}, "G-D"),
    ("ha_set_entity", {**SET_ENTITY_NULLS, "entity_id": "automation.x", "enabled": False}, None),
    ("ha_set_entity", {**SET_ENTITY_NULLS, "entity_id": "light.x", "new_entity_id": "light.y"}, "G-E"),
    ("ha_set_entity", {**SET_ENTITY_NULLS, "entity_id": "light.x", "entity_id_parts": {"object_id": "y"}}, "G-E"),
    ("ha_set_entity", {**SET_ENTITY_NULLS, "entity_id": "lock.door", "expose_to": {"conversation": True}}, "G-E"),
    ("ha_get_state", {"domain": "homeassistant", "service": "restart"}, None),
]


ALL_CALLS = [*CALLS, *FILE_CALLS, *SCREENSHOT_CALLS, *ASK_CALLS]


@pytest.mark.parametrize(("name", "arguments", "guard"), ALL_CALLS,
                         ids=[f"{i}-{c[0]}" for i, c in enumerate(ALL_CALLS)])
def test_the_guardrails_refuse_the_calls_of_the_table(name, arguments, guard):
    assert hamcp_tools.refused_by(name, arguments) == guard


def test_the_refused_domains_are_the_ones_of_the_owner():
    assert set(hamcp_tools.REFUSED_DOMAINS) == {"auth", "backup", "cloud", "hassio", "person", "pyscript",
                                                "python_script", "recorder", "shell_command", "update"}
    for domain in hamcp_tools.REFUSED_DOMAINS:
        assert hamcp_tools.refused_by("ha_call_service", {"domain": domain, "service": "turn_on"}) == "G-C"


def hr() -> dict:
    (release,) = docs(APP / "app/helmrelease.yaml")
    return release


def app_container() -> dict:
    return hr()["spec"]["values"]["controllers"]["ha-mcp"]["containers"]["app"]


def test_the_server_runs_with_the_token_of_its_own_user_and_disables_the_class_off():
    c = app_container()
    assert c["command"] == ["ha-mcp-web"]
    env = {e["name"]: e for e in c["env"]}
    assert env["HOMEASSISTANT_TOKEN"]["valueFrom"] == {
        "secretKeyRef": {"name": "ha-mcp-token", "key": "HOMEASSISTANT_TOKEN"}}
    assert env["HOMEASSISTANT_URL"]["value"] == "http://home-assistant.home-automation.svc.cluster.local:8123"
    assert env["MCP_PORT"]["value"] == "8086"
    assert env["DISABLED_TOOLS"]["value"] == hamcp_tools.disabled(SPEC)
    # The file tools need their flag and the master flag of the beta features,
    # and each other beta flag is false by name. ENABLE_YAML_EDIT_CONFIRM, a
    # confirmation of the YAML tool, keeps its default true.
    for flag in ("ENABLE_BETA_FEATURES", "HAMCP_ENABLE_FILESYSTEM_TOOLS", "HAMCP_ENABLE_DASHBOARD_SCREENSHOT"):
        assert env[flag]["value"] == "true", flag
    for flag in ("ENABLE_TOOL_SEARCH", "ENABLE_CODE_MODE", "HAMCP_ENABLE_DEV_MODE", "ENABLE_YAML_CONFIG_EDITING",
                 "ENABLE_YAML_PACKAGES_AUTOMATION", "ENABLE_YAML_PACKAGES_SCRIPT", "ENABLE_YAML_PACKAGES_SCENE",
                 "ENABLE_LITE_DOCSTRINGS", "ENABLE_SECURITY_POLICY_TOOL"):
        assert env[flag]["value"] == "false", flag
    assert "ENABLE_YAML_EDIT_CONFIRM" not in env
    assert env["HAMCP_DASHBOARD_SCREENSHOT_ENGINE_URL"]["value"] == PUPPET_URL
    assert env["HA_MCP_DISABLE_SETTINGS_UI"]["value"] == "true"
    assert "# renovate: datasource=docker depName=ghcr.io/homeassistant-ai/ha-mcp" in (
        APP / "app/helmrelease.yaml").read_text()


def test_the_server_runs_as_a_user_with_a_read_only_root():
    values = hr()["spec"]["values"]
    pod = values["defaultPodOptions"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["runAsUser"] == 999
    c = app_container()
    assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]}}
    assert c["resources"]["limits"]["memory"]
    assert {"liveness", "readiness", "startup"} <= set(c["probes"])
    assert "ingress" not in values
    assert values["service"]["app"]["ports"]["http"]["port"] == 8086


def test_the_secret_of_the_token_is_listed_with_its_file():
    (kustomization,) = docs(APP / "app/kustomization.yaml")
    assert ("./secret.sops.yaml" in kustomization["resources"]) == (APP / "app/secret.sops.yaml").exists()
    (household,) = docs(APP.parent / "kustomization.yaml")
    assert "./ha-mcp/ks.yaml" in household["resources"]


def test_only_the_gateway_reaches_the_server_and_the_server_only_the_api_of_home_assistant():
    (policy,) = docs(APP / "app/networkpolicy.yaml")
    spec = policy["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "ha-mcp"}}
    (rule,) = spec["ingress"]
    (peer,) = rule["fromEndpoints"]
    assert peer["matchLabels"]["io.kubernetes.pod.namespace"] == "ai"
    assert peer["matchLabels"]["app.kubernetes.io/name"] == "mcp-gateway"
    assert rule["toPorts"] == [{"ports": [{"port": "8086", "protocol": "TCP"}]}]
    home_assistant, puppet, dns = spec["egress"]
    (peer,) = home_assistant["toEndpoints"]
    assert peer["matchLabels"]["io.kubernetes.pod.namespace"] == "home-automation"
    assert peer["matchLabels"]["app.kubernetes.io/name"] == "home-assistant"
    assert home_assistant["toPorts"] == [
        {"ports": [{"port": "8123", "protocol": "TCP"}], "rules": {"http": [{"path": "/api/.*"}]}}]
    (peer,) = puppet["toEndpoints"]
    assert peer["matchLabels"]["io.kubernetes.pod.namespace"] == "agents-household"
    assert peer["matchLabels"]["app.kubernetes.io/name"] == "puppet"
    assert puppet["toPorts"] == [{"ports": [{"port": "10000", "protocol": "TCP"}]}]
    assert dns["toPorts"][0]["rules"] == {"dns": [
        {"matchName": "home-assistant.home-automation.svc.cluster.local"},
        {"matchName": "puppet.agents-household.svc.cluster.local"}]}
    for r in spec["egress"]:
        assert not set(r) & {"toCIDR", "toCIDRSet", "toFQDNs", "toEntities", "toServices"}, r


def puppet_docs() -> dict:
    return {d["kind"]: d for name in ("deployment", "networkpolicy") for d in docs(PUPPET / f"app/{name}.yaml")}


def test_only_ha_mcp_reaches_puppet_and_puppet_only_home_assistant():
    spec = puppet_docs()["CiliumNetworkPolicy"]["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "puppet"}}
    (rule,) = spec["ingress"]
    assert rule == {
        "fromEndpoints": [{"matchLabels": {
            "io.kubernetes.pod.namespace": "agents-household", "app.kubernetes.io/name": "ha-mcp",
            "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}"}}],
        "toPorts": [{"ports": [{"port": "10000", "protocol": "TCP"}]}]}
    home_assistant, dns = spec["egress"]
    (peer,) = home_assistant["toEndpoints"]
    assert peer["matchLabels"]["io.kubernetes.pod.namespace"] == "home-automation"
    assert peer["matchLabels"]["app.kubernetes.io/name"] == "home-assistant"
    assert home_assistant["toPorts"] == [{"ports": [{"port": "8123", "protocol": "TCP"}]}]
    assert dns["toPorts"][0]["rules"] == {"dns": [{"matchName": "home-assistant.home-automation.svc.cluster.local"}]}
    for r in spec["egress"]:
        assert set(r) == {"toEndpoints", "toPorts"}, r


def test_puppet_reads_the_token_of_the_proxy_and_runs_with_no_rights():
    found = puppet_docs()
    deployment = found["Deployment"]
    assert deployment["metadata"]["annotations"] == {"reloader.stakater.com/auto": "true"}
    pod = deployment["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False and pod["enableServiceLinks"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True and pod["securityContext"]["runAsUser"] == 1000
    (render,), (app,) = pod["initContainers"], pod["containers"]
    for c in (render, app):
        assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"]}}
        assert c["resources"]["limits"]["memory"]
        assert re.search(r"@sha256:[0-9a-f]{64}$", c["image"])
    # The token is in the init container and in the volume in memory, not in
    # the env of the browser.
    env = {e["name"]: e for e in render["env"]}
    assert env["HASS_TOKEN"]["valueFrom"] == {"secretKeyRef": {"name": "hass-proxy-token", "key": "HASS_TOKEN"}}
    assert env["HASS_URL"]["value"] == "http://home-assistant.home-automation.svc.cluster.local:8123"
    assert app["env"] == [{"name": "HOME", "value": "/tmp"}, {"name": "TZ", "value": "${TIMEZONE}"}]
    for probe in ("readinessProbe", "livenessProbe"):
        assert all(isinstance(x, str) for x in app[probe]["exec"]["command"]), probe
    assert {v["name"]: v for v in pod["volumes"]}["options"]["emptyDir"]["medium"] == "Memory"
    assert {"name": "options", "mountPath": "/data", "readOnly": True} in app["volumeMounts"]
    assert [p["port"] for p in found["Service"]["spec"]["ports"]] == [10000]
    # The Secret belongs to the Home Assistant proxy: no copy here.
    assert not list(PUPPET.rglob("*.sops.yaml"))
    (ks,) = docs(PUPPET / "ks.yaml")
    assert ks["spec"]["dependsOn"] == [{"name": "agents-household-hass-proxy"}]
    (household,) = docs(APP.parent / "kustomization.yaml")
    assert "./puppet/ks.yaml" in household["resources"]


@pytest.mark.parametrize(("token", "code"), [("a.b-1.c_2", 0), ("", 1), ("a.b", 1), ('a.b.c"', 1), ("a.b.c\nx", 1)])
def test_the_options_of_puppet_hold_a_token_only_and_are_for_its_user_only(tmp_path, token, code):
    script = tmp_path / "render.py"
    options = tmp_path / "options.json"
    script.write_text((PUPPET / "app/config/render.py").read_text().replace("/data/options.json", str(options)))
    for _ in range(2):
        got = subprocess.run([sys.executable, "-I", str(script)], capture_output=True, text=True, check=False,
                             env={"HASS_TOKEN": token, "HASS_URL": "http://ha:8123"})
        assert got.returncode == code
        assert not token or token not in got.stdout + got.stderr
    assert options.exists() == (code == 0)
    if code == 0:
        assert options.stat().st_mode & 0o777 == 0o400
        assert json.loads(options.read_text()) == {
            "access_token": token, "home_assistant_url": "http://ha:8123", "keep_browser_open": False}


def test_the_refuse_list_of_the_screenshots_has_each_dashboard_of_infra():
    """A new dashboard of infra fails here until G-G refuses it. The ones of
    the house pass, and so does each name that Home Assistant takes."""
    infra = yaml.safe_load((LOVELACE / "infra.yaml").read_text())
    assert sorted(infra) == sorted(hamcp_tools.INFRA_DASHBOARDS)
    for name in yaml.safe_load((LOVELACE / "house.yaml").read_text()):
        assert hamcp_tools.refused_by("ha_get_dashboard_screenshot", {"url_path": name}) is None, name


def test_the_coordinator_has_both_routes_and_asks_for_each_call_of_the_ask_route():
    cfg = json.loads(HOUSEHOLD_AGENT.read_text())
    servers = cfg["mcp"]["servers"]
    for entry, name in (("coord_hamcp", ROUTE), ("coord_hamcp_ask", ASK)):
        server = servers[entry]
        assert server["url"] == f"http://mcp-gateway.ai.svc.cluster.local:3000/{name}/mcp"
        assert server["transport"] == "streamable-http"
        assert server["headers"] == {"Authorization": "Bearer ${MCP_KEY_COORDINATOR}"}
        assert server["toolFilter"]["include"] == names(name)
    assert {"coord_hass", "coord_hass_ask"} <= set(servers)
    agents = cfg["agents"]["entries"]
    assert {"coord_hamcp__*", "coord_hamcp_ask__*"} <= set(agents["coordinator"]["tools"]["alsoAllow"])
    for other in ("finance", "health"):
        assert not any("hamcp" in t for t in agents[other]["tools"].get("alsoAllow", []))
    always_ask = cfg["plugins"]["entries"]["host-approval"]["config"]["alwaysAskTools"]
    assert "coord_hamcp_ask__*" in always_ask
    assert all(plugin_matches(always_ask, f"coord_hamcp_ask__{n}") for n in names(ASK))
    assert not [n for n in names(ROUTE) if plugin_matches(always_ask, f"coord_hamcp__{n}")]
    assert '"coord_hamcp_ask__*"' in HOUSEHOLD_POLICY.read_text()


def probe_constants() -> dict:
    """The HA-MCP constants of platform_checks.py, read from its source: the
    module wants the env of the probe pod to load."""
    tree = ast.parse(PLATFORM_CHECKS.read_text())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name.startswith("HAMCP_") and name != "HAMCP_HOUSEHOLD_ROUTE":
                out[name] = ast.literal_eval(node.value)
    return out


def test_the_probe_finds_the_restart_refused_by_the_gateway_and_by_the_guard():
    checks = SimpleNamespace(**probe_constants())
    assert "ha_restart" in checks.HAMCP_HOUSEHOLD_REFUSED
    assert not set(checks.HAMCP_HOUSEHOLD_REFUSED) & set(names(ROUTE))
    assert ("G-C: homeassistant.restart", {"domain": "homeassistant", "service": "restart"}) in checks.HAMCP_GUARD_TESTS
    for _, arguments in checks.HAMCP_GUARD_TESTS:
        assert hamcp_tools.refused_by("ha_call_service", arguments) == "G-C", arguments
    assert hamcp_tools.refused_by("ha_call_service", checks.HAMCP_PROBE_GUARD_TEST) is None


def test_the_probe_finds_g_g_with_calls_that_open_no_page():
    checks = SimpleNamespace(**probe_constants())
    tool = "ha_get_dashboard_screenshot"
    refused = [arguments for _, arguments in checks.HAMCP_SCREENSHOT_REFUSED]
    assert {"url_path": "home-monitoring"} in refused and {"url_path": "config"} in refused
    assert {"url_path": "developer-tools"} in refused
    assert [hamcp_tools.refused_by(tool, a) for a in refused] == ["G-G"] * len(refused)
    through = [arguments for _, arguments in checks.HAMCP_SCREENSHOT_LET_THROUGH]
    assert {"url_path": "home-security"} in through
    house = yaml.safe_load((LOVELACE / "house.yaml").read_text())
    assert any(a["url_path"] not in house for a in through)
    assert [hamcp_tools.refused_by(tool, a) for a in through] == [None] * len(through)


def test_the_probe_finds_g_f_with_calls_that_can_write_nothing():
    checks = SimpleNamespace(**probe_constants())
    paths = [arguments["path"] for _, arguments in checks.HAMCP_FILE_TESTS]
    assert "configuration.yaml" in paths and any("/../" in p for p in paths)
    for _, arguments in checks.HAMCP_FILE_TESTS:
        # With no content and no edits the server refuses the call itself.
        assert set(arguments) == {"path"}
        assert hamcp_tools.refused_by("ha_write_file", arguments) == "G-F", arguments
    assert "ha_delete_file" in checks.HAMCP_HOUSEHOLD_REFUSED


# The container tests: the pinned gateway with this config (the key hashes of
# the coordinator and the probe replaced by test keys) in front of a fake
# HA-MCP that lists the tools of the dump and records each call.
FAKE_SERVER = r'''
import http.server, json, sys
TOOLS = json.loads(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def answer(self, code, obj=None):
        body = b"" if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        self.answer(405)
    def do_DELETE(self):
        self.answer(405)
    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        method = msg.get("method")
        if method == "tools/call":
            with open("/rec/calls.jsonl", "a") as f:
                f.write(json.dumps({"tool": msg["params"]["name"], "arguments": msg["params"].get("arguments")}) + "\n")
            size = (msg["params"].get("arguments") or {}).get("test_picture_bytes")
            if size:
                # An event stream, as HA-MCP answers (render_check.py).
                result = {"content": [{"type": "image", "mimeType": "image/png", "data": "A" * size}]}
                body = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result})
                body = f"event: message\ndata: {body}\n\n".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"],
                                     "result": {"content": [{"type": "text", "text": "done"}]}})
        if "id" not in msg:
            return self.answer(202)
        if method == "initialize":
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {
                "protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-ha-mcp", "version": "0"}}})
        if method == "tools/list":
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": [
                {"name": t, "description": t, "inputSchema": {"type": "object"}} for t in TOOLS]}})
        return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {}})
http.server.ThreadingHTTPServer(("0.0.0.0", 8086), H).serve_forever()
'''

CLIENT = r'''
import json, sys, urllib.request, urllib.error
keys, cases = json.loads(sys.argv[1]), json.loads(sys.argv[2])
out = {}
for name, (route, client, body) in cases.items():
    req = urllib.request.Request(f"http://mcp-gateway.ai.svc.cluster.local:3000/{route}/mcp", method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {keys[client]}", "Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode()
            # Of a long answer the start, the end and the length.
            out[name] = [r.status, text if len(text) <= 20000 else f"{text[:20000]} ... {text[-300:]} {len(text)}"]
    except urllib.error.HTTPError as e:
        out[name] = [e.code, e.read().decode(errors="replace")[:2000]]
print(json.dumps(out))
'''


def docker():
    from test_write_guard import docker as guard_docker

    return guard_docker()


def call(name: str, arguments: dict, i: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


@pytest.fixture(scope="module")
def hamcp_lab(tmp_path_factory):
    tool = docker()
    from test_mcp_gateway import client_hashes, gateway_image, probe_python
    from test_write_guard import lab_run

    work = tmp_path_factory.mktemp("hamcp-lab")
    work.chmod(0o755)
    rec = work / "rec"
    rec.mkdir()
    rec.chmod(0o777)
    for name, text in (("server.py", FAKE_SERVER), ("client.py", CLIENT)):
        (work / name).write_text(text)
        (work / name).chmod(0o644)
    text = GATEWAY_CONFIG.read_text()
    hashes = client_hashes(text)
    keys = {}
    for client in ("coordinator", "household-probe"):
        keys[client] = f"test-{client}-{uuid.uuid4().hex}"
        text = text.replace(hashes[client], "sha256:" + hashlib.sha256(keys[client].encode()).hexdigest())
    keys["random"] = f"test-random-{uuid.uuid4().hex}"
    (work / "config.yaml").write_text(text)
    (work / "config.yaml").chmod(0o644)
    tag = uuid.uuid4().hex[:8]
    front, back = f"hamcplab-front-{tag}", f"hamcplab-back-{tag}"
    containers = {n: f"hamcplab-{n}-{tag}" for n in ("server", "gateway")}
    python = probe_python()
    try:
        for net in (front, back):
            lab_run([tool, "network", "create", "--internal", net])
        lab_run([tool, "run", "-d", "--name", containers["server"], "--network", back, "--network-alias",
                 "ha-mcp.agents-household.svc.cluster.local", "--read-only", "--cap-drop", "ALL", "--user", "65534",
                 "-v", f"{work}/server.py:/server.py:ro", "-v", f"{rec}:/rec", python, "python3", "-I", "/server.py",
                 json.dumps([t["name"] for t in DUMP["tools"]])])
        lab_run([tool, "create", "--name", containers["gateway"], "--network", back, "--read-only", "--tmpfs", "/tmp",
                 "--cap-drop", "ALL", "--user", "65532", "-v", f"{work}/config.yaml:/config/config.yaml:ro",
                 gateway_image(), "-f", "/config/config.yaml"])
        lab_run([tool, "network", "connect", "--alias", "mcp-gateway.ai.svc.cluster.local", front, containers["gateway"]])
        lab_run([tool, "start", containers["gateway"]])

        def client(cases: dict) -> dict:
            out = lab_run([tool, "run", "--rm", "--network", front, "--read-only", "--cap-drop", "ALL",
                           "--user", "65534", "-v", f"{work}/client.py:/client.py:ro", python, "python3", "-I",
                           "/client.py", json.dumps(keys), json.dumps(cases)])
            return json.loads(out.stdout)

        ready = {"list": [ROUTE, "coordinator", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}]}
        for _ in range(60):
            if "ha_call_service" in client(ready)["list"][1]:
                break
            time.sleep(2)
        else:
            pytest.fail("the gateway did not list the tools of the fake server")
        yield {"client": client, "rec": rec}
    finally:
        for name in containers.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        for net in (front, back):
            subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def recorded(rec: Path) -> list[dict]:
    path = rec / "calls.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


@pytest.mark.parametrize(("on", "calls"), [(ROUTE, CALLS), (ROUTE, FILE_CALLS), (ROUTE, SCREENSHOT_CALLS), (ASK, ASK_CALLS)],
                         ids=["calls", "files", "screenshots", "ask"])
def test_the_pinned_gateway_lets_through_only_the_calls_that_the_guardrails_let_through(hamcp_lab, on, calls):
    before = len(recorded(hamcp_lab["rec"]))
    cases = {f"{i}-{name}": [on, "coordinator", call(name, arguments, i + 1)]
             for i, (name, arguments, _) in enumerate(calls)}
    got = hamcp_lab["client"](cases)
    reached = [(c["tool"], json.dumps(c["arguments"], sort_keys=True)) for c in recorded(hamcp_lab["rec"])[before:]]
    want = [(name, json.dumps(arguments, sort_keys=True)) for name, arguments, guard in calls if guard is None]
    assert reached == want, (reached, got)
    for (key, (status, body)), (_, _, guard) in zip(got.items(), calls, strict=True):
        if guard is None:
            assert status == 200 and "done" in body, (key, status, body)
        else:
            assert "done" not in body, (key, status, body)


def test_the_pinned_gateway_passes_the_picture_of_a_screenshot(hamcp_lab):
    """An image block of 8 MiB, far more than a screenshot of a dashboard has
    (render_check.py prints the sizes), comes through whole."""
    size = 8 * 1024 * 1024
    status, body = hamcp_lab["client"]({"big": [ROUTE, "coordinator", call(
        SHOT, {"url_path": "home-hub", "test_picture_bytes": size})]})["big"]
    assert status == 200 and '"image/png"' in body, (status, body[:300])
    assert int(body.rsplit(" ", 1)[1]) > size


def test_the_probe_key_and_the_ask_route_reach_only_what_they_should(hamcp_lab):
    before = len(recorded(hamcp_lab["rec"]))
    tools_list = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    restart = {"domain": "homeassistant", "service": "restart"}
    cases = {
        "probe:list": [ROUTE, "household-probe", tools_list],
        "probe:restart": [ROUTE, "household-probe", call("ha_call_service", restart)],
        "probe:let-through-by-g-c": [ROUTE, "household-probe",
                                     call("ha_call_service", {"domain": "light", "service": "turn_on"})],
        "probe:a-read": [ROUTE, "household-probe", call("ha_get_state", {"entity_id": "light.x"})],
        "probe:g-f": [ROUTE, "household-probe", call("ha_write_file", {"path": "configuration.yaml"})],
        "probe:a-write-that-g-f-lets-through": [
            ROUTE, "household-probe", call("ha_write_file", {"path": "packages/x.yaml", "content": "x"})],
        "probe:ask-route": [ASK, "household-probe", call("ha_config_remove_automation", {"identifier": "x"})],
        "random:list": [ROUTE, "random", tools_list],
        "coordinator:off": [ROUTE, "coordinator", call("ha_restart", {})],
        "coordinator:remove-on-the-free-route": [ROUTE, "coordinator",
                                                 call("ha_config_remove_automation", {"identifier": "x"})],
        "ask:list": [ASK, "coordinator", tools_list],
        "ask:remove": [ASK, "coordinator", call("ha_config_remove_automation", {"identifier": "automation.x"})],
        "ask:off": [ASK, "coordinator", call("ha_eval_template", {"template": "x"})],
        "ask:a-free-tool": [ASK, "coordinator", call("ha_call_service", restart)],
    }
    got = hamcp_lab["client"](cases)
    reached = [c["tool"] for c in recorded(hamcp_lab["rec"])[before:]]
    assert reached == ["ha_config_remove_automation"], (reached, got)
    assert got["probe:ask-route"][0] == 401
    # The probe row wants the reject text of G-F, not of the probe guard.
    assert hamcp_tools.REJECTS["G-F"] in got["probe:g-f"][1], got["probe:g-f"]
    assert "the tests of the probe only" in got["probe:a-write-that-g-f-lets-through"][1]
    assert got["random:list"][0] == 401
    for key, want in (("probe:list", names(ROUTE)), ("ask:list", names(ASK))):
        assert sorted(set(re.findall(r'"name":\s*"(ha_\w+)"', got[key][1]))) == want, key
