"""The tools of the MCP server of Home Assistant (effort 0013, Design Doc
4.1.2, 4.1.3 and 4.1.7; kubernetes/apps/ai/mcp-gateway/tools/hass_tools.py).

Each tool of the dump is in one class or in "unclassified", and each name of
the class file is in the dump. The routes have the tools of the design: the
infra route reads only, the ask route shares config__start_flow only with the
household route, and no route names a tool of the class off. The dump holds
no name of a to do list. These tests read files only.
"""

import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "kubernetes/apps/ai/mcp-gateway/tools"
sys.path.insert(0, str(TOOLS))
import hass_tools

SPEC = hass_tools.classes()
DUMP = hass_tools.dump()
BY_NAME = {t["name"]: t for t in DUMP["tools"]}
# The size of each route in the Design Doc (4.1.2).
ROUTES = {"infra-hass": 6, "household-hass": 62, "household-hass-ask": 7}
# Never on a route: any action, any template, and the core settings.
NEVER = ["homeassistant__call_action", "homeassistant__render_template",
         "config__update_core_config", "config__get_core_config"]


def test_each_tool_of_the_dump_has_one_class_or_is_unclassified():
    assert hass_tools.problems(SPEC, DUMP["tools"]) == []


def test_a_tool_out_of_its_class_fails():
    spec = copy.deepcopy(SPEC)
    spec["classes"]["diagnostics"]["tools"].pop()
    assert hass_tools.problems(spec, DUMP["tools"])


def test_a_new_tool_of_the_server_fails_until_it_is_in_the_class_file():
    tools = DUMP["tools"] + [{"name": "zzz__new_tool", "inputSchema": {}}]
    assert hass_tools.problems(SPEC, sorted(tools, key=lambda t: t["name"]))


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_each_route_has_the_tools_of_the_design(route):
    assert len(hass_tools.route_names(SPEC, route)) == ROUTES[route]


def test_the_infra_route_reads_only_and_is_on_the_household_route():
    infra = hass_tools.route_names(SPEC, "infra-hass")
    assert all(BY_NAME[n]["annotations"]["readOnlyHint"] for n in infra)
    assert set(infra) <= set(hass_tools.route_names(SPEC, "household-hass"))


def test_the_ask_route_shares_only_the_start_of_a_flow_with_the_household_route():
    ask = set(hass_tools.route_names(SPEC, "household-hass-ask"))
    assert ask & set(hass_tools.route_names(SPEC, "household-hass")) == {"config__start_flow"}


def test_no_route_names_an_action_a_template_or_the_core_settings():
    on = {n for r in SPEC["routes"] for n in hass_tools.route_names(SPEC, r)}
    assert not on & set(NEVER)
    assert set(NEVER) <= set(SPEC["classes"]["off"]["tools"])
    assert not on & set(SPEC["unclassified"])


def test_each_guard_is_on_a_tool_of_its_route():
    for route, guards in hass_tools.GUARDS.items():
        names = hass_tools.route_names(SPEC, route)
        for guard in guards:
            tool = guard.split("'")[1]
            assert tool in names, (route, guard)


def test_the_dump_holds_no_name_of_a_to_do_list():
    field = BY_NAME["todo__get_items"]["inputSchema"]["properties"]["todo_list"]
    assert field["enum"] == [hass_tools.PLACEHOLDER]
    assert hass_tools.scrub(DUMP["tools"]) == DUMP["tools"]



@pytest.mark.parametrize("route", sorted(ROUTES))
def test_the_script_prints_the_rule_of_each_route(route):
    out = subprocess.run([sys.executable, "-I", str(TOOLS / "hass_tools.py"), "rule", route],
                         check=True, capture_output=True, text=True).stdout.split()
    assert out == hass_tools.route_names(SPEC, route)


# The infra route (WS2 of effort 0013): the proxy, the gateway and the agent
# name the same six tools.

PROXY_CONFIG = ROOT / "kubernetes/apps/ai/agents/infra/hass-proxy/app/config/config.yaml"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"
INFRA_AGENT = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/openclaw.json"


def test_the_proxy_config_of_infra_is_the_one_the_script_writes():
    assert PROXY_CONFIG.read_text() == hass_tools.proxy_config(SPEC, "infra-hass")


def test_the_gateway_rule_of_infra_names_the_tools_of_the_route():
    text = GATEWAY_CONFIG.read_text()
    route = re.search(r"(?ms)^  - name: infra-hass\n.*?(?=^  - name: |\Z)", text).group(0)
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", route, re.DOTALL)
    assert sorted(re.findall(r'"([^"]+)"', names)) == hass_tools.route_names(SPEC, "infra-hass")
    # The probe key calls system health only.
    assert f'mcp.tool.name == "{hass_tools.PROBE_TOOL}"' in route
    assert "http://hass-proxy.agents-infra.svc.cluster.local:3000/mcp" in route
    assert "backendAuth:" not in route


def test_the_infra_agent_has_the_tools_of_the_route():
    config = json.loads(INFRA_AGENT.read_text())
    server = config["mcp"]["servers"]["hass"]
    assert server["url"] == "http://mcp-gateway.ai.svc.cluster.local:3000/infra-hass/mcp"
    assert sorted(server["toolFilter"]["include"]) == hass_tools.route_names(SPEC, "infra-hass")
    allowed = sorted(t.split("__", 1)[1] for t in config["tools"]["sandbox"]["tools"]["alsoAllow"]
                     if t.startswith("hass__"))
    assert allowed == hass_tools.route_names(SPEC, "infra-hass")
