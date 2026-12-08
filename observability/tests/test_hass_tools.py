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


# The household route (WS3 of effort 0013): the proxy, the gateway and the
# coordinator name the same 62 tools, and the proxy and the gateway run the
# same two guardrails.

HOUSEHOLD_PROXY_CONFIG = ROOT / "kubernetes/apps/ai/agents/household/hass-proxy/app/config/config.yaml"
HOUSEHOLD_AGENT = ROOT / "kubernetes/apps/ai/agents/household/agent/config/openclaw.json"
HOUSEHOLD_POLICY = ROOT / "kubernetes/apps/ai/agents/household/agent/config/policy.jsonc"
# The four tools that the household probe may call: the date and time, the
# live context for the exposure count, and the two tools of the guardrails.
HOUSEHOLD_PROBE_TOOLS = ["llm__GetDateTime", "homeassistant__GetLiveContext",
                         "config__update_entity_settings", "config__start_flow"]


def household_route() -> str:
    text = GATEWAY_CONFIG.read_text()
    return re.search(r"(?ms)^  - name: household-hass\n.*?(?=^  - name: |\Z)", text).group(0)


def test_the_proxy_config_of_the_household_is_the_one_the_script_writes():
    assert HOUSEHOLD_PROXY_CONFIG.read_text() == hass_tools.proxy_config(SPEC, "household-hass", "household-hass-ask")


def test_the_household_proxy_lists_its_own_tools_only():
    assert "household-hass" not in hass_tools.LISTS_ALL
    assert 'mcp.methodName == "tools/list"' not in HOUSEHOLD_PROXY_CONFIG.read_text()


def test_the_gateway_rule_of_the_household_names_the_tools_of_the_route():
    route = household_route()
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", route, re.DOTALL)
    assert sorted(re.findall(r'"([^"]+)"', names)) == hass_tools.route_names(SPEC, "household-hass")
    probe = sorted(re.findall(r'mcp\.tool\.name == "([^"]+)"', route))
    assert probe == sorted(HOUSEHOLD_PROBE_TOOLS)
    assert set(probe) <= set(hass_tools.route_names(SPEC, "household-hass"))
    assert "http://hass-proxy.agents-household.svc.cluster.local:3000/mcp" in route
    assert "backendAuth:" not in route


def test_the_gateway_runs_the_guardrails_of_the_household_and_the_probe_guard():
    route = household_route()
    for guard in hass_tools.GUARDS["household-hass"]:
        assert guard in route, guard
    assert route.count("- kind: expression") == len(hass_tools.GUARDS["household-hass"]) + 1
    # The probe's guard: of the two writes, only the forms that G-A and G-B
    # refuse.
    assert "apiKey.client == 'household-probe' &&" in route
    assert "has(mcp.params.arguments.new_entity_id)" in route


def test_the_coordinator_has_the_tools_of_the_household_route():
    config = json.loads(HOUSEHOLD_AGENT.read_text())
    server = config["mcp"]["servers"]["coord_hass"]
    assert server["url"] == "http://mcp-gateway.ai.svc.cluster.local:3000/household-hass/mcp"
    assert server["headers"] == {"Authorization": "Bearer ${MCP_KEY_COORDINATOR}"}
    assert sorted(server["toolFilter"]["include"]) == hass_tools.route_names(SPEC, "household-hass")
    # Only the coordinator: no other agent of the household has the server.
    agents = config["agents"]["entries"]
    assert "coord_hass__*" in agents["coordinator"]["tools"]["alsoAllow"]
    for other in ("finance", "health"):
        assert not any("hass" in t for t in agents[other]["tools"].get("alsoAllow", []))
    assert '"coord_hass__*"' in HOUSEHOLD_POLICY.read_text()


# The ask route (WS4 of effort 0013, Design Doc 4.1.4): the writes that need
# a person. The proxy serves it on a second path, the gateway gives it to the
# coordinator only, and the household approval plugin holds each call of its
# server entry until an adult says yes on a card.

ASK_SERVER = "coord_hass_ask"


def ask_route() -> str:
    text = GATEWAY_CONFIG.read_text()
    return re.search(r"(?ms)^  - name: household-hass-ask\n.*?(?=^  - name: |^  # The infra trust|\Z)", text).group(0)


def test_the_household_proxy_serves_the_ask_route_on_its_own_path():
    text = HOUSEHOLD_PROXY_CONFIG.read_text()
    assert re.findall(r"(?m)^  - name: (\S+)$", text) == ["household-hass", "household-hass-ask"]
    assert re.findall(r"pathPrefix: (\S+)", text) == ["/mcp", "/household-hass-ask/mcp"]
    # render.py of the proxy wants one placeholder of the token for each route.
    assert text.count(hass_tools.TOKEN) == 2
    rules = re.findall(r"mcp\.tool\.name in \[(.*?)\]", text, re.DOTALL)
    assert sorted(re.findall(r'"([^"]+)"', rules[1])) == hass_tools.route_names(SPEC, "household-hass-ask")
    assert "household-hass-ask" not in hass_tools.GUARDS


def test_the_gateway_gives_the_ask_route_to_the_coordinator_only():
    route = ask_route()
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", route, re.DOTALL)
    assert sorted(re.findall(r'"([^"]+)"', names)) == hass_tools.route_names(SPEC, "household-hass-ask")
    assert re.findall(r"client: ([a-z-]+), route: household-hass-ask", route) == ["coordinator"]
    assert '] && apiKey.client == "coordinator"' in route
    assert "mcpGuardrails" not in route
    assert "http://hass-proxy.agents-household.svc.cluster.local:3000/household-hass-ask/mcp" in route
    assert "backendAuth:" not in route


def test_the_coordinator_has_the_tools_of_the_ask_route():
    config = json.loads(HOUSEHOLD_AGENT.read_text())
    server = config["mcp"]["servers"][ASK_SERVER]
    assert server["url"] == "http://mcp-gateway.ai.svc.cluster.local:3000/household-hass-ask/mcp"
    assert server["headers"] == {"Authorization": "Bearer ${MCP_KEY_COORDINATOR}"}
    assert sorted(server["toolFilter"]["include"]) == hass_tools.route_names(SPEC, "household-hass-ask")
    agents = config["agents"]["entries"]
    assert "coord_hass_ask__*" in agents["coordinator"]["tools"]["alsoAllow"]
    for other in ("finance", "health"):
        assert not any("hass" in t for t in agents[other]["tools"].get("alsoAllow", []))
    assert '"coord_hass_ask__*"' in HOUSEHOLD_POLICY.read_text()


def plugin_matches(patterns: list[str], name: str) -> bool:
    """matchesTool of the approval plugin (tnwks-agent-image,
    plugins/host-approval/household.js): an exact name, a prefix pattern
    server__* or a suffix pattern *__tool, never the bare affix."""
    for p in patterns:
        if p == name:
            return True
        if p.endswith("*") and name.startswith(p[:-1]) and len(name) > len(p) - 1:
            return True
        if p.startswith("*") and name.endswith(p[1:]) and len(name) > len(p) - 1:
            return True
    return False


def unheld(always_ask: list[str]) -> list[str]:
    """The tools of the ask route that the list of tools that always ask does
    not hold, by the names that the agent calls (<server>__<tool>)."""
    return [n for n in hass_tools.route_names(SPEC, "household-hass-ask")
            if not plugin_matches(always_ask, f"{ASK_SERVER}__{n}")]


def household_always_ask() -> list[str]:
    config = json.loads(HOUSEHOLD_AGENT.read_text())
    return config["plugins"]["entries"]["host-approval"]["config"]["alwaysAskTools"]


def test_the_approval_list_holds_each_tool_of_the_ask_route():
    """Decision D1 of the Execution Plan: one pattern for the prefix of the
    server entry, so a tool that a later pull request adds to the route is
    held too."""
    always_ask = household_always_ask()
    assert "coord_hass_ask__*" in always_ask
    assert unheld(always_ask) == []
    # The tools of household-hass ask no one: no pattern of the list holds
    # them (coord_hass__* would hold the device control).
    assert not [n for n in hass_tools.route_names(SPEC, "household-hass")
                if plugin_matches(always_ask, f"coord_hass__{n}")]


@pytest.mark.parametrize("left_out", hass_tools.route_names(SPEC, "household-hass-ask"))
def test_the_list_check_finds_a_tool_of_the_ask_route_left_out(left_out):
    """The check fails on a list of exact names that leaves out one tool."""
    names = [f"{ASK_SERVER}__{n}" for n in hass_tools.route_names(SPEC, "household-hass-ask") if n != left_out]
    other = [p for p in household_always_ask() if p != "coord_hass_ask__*"]
    assert unheld(other + names) == [left_out]


PLATFORM_CHECKS = ROOT / "kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py"


def probe_guard() -> str:
    route = household_route()
    start = route.index("apiKey.client == 'household-probe' &&")
    return route[start:route.index('reject: "household-hass: the tests of the probe only"', start)]


def test_the_probe_guard_holds_only_the_tools_of_the_household_route():
    """The probe guard runs before the tool rule. If it held a tool that is
    not on the route, the probe row of that tool would see the refusal of the
    guard where it wants the refusal of the gateway (the first household
    probe failed on this), and the rule would go untested."""
    (names,) = re.findall(r"mcp\.params\.name in \[(.*?)\]", probe_guard(), re.DOTALL)[:1]
    assert sorted(re.findall(r"'([^']+)'", names)) == hass_tools.route_names(SPEC, "household-hass")
    (refused,) = re.findall(r"HASS_HOUSEHOLD_REFUSED = \[(.*?)\]", PLATFORM_CHECKS.read_text(), re.DOTALL)
    refused = re.findall(r'"([^"]+)"', refused)
    assert len(refused) == 10
    assert not set(refused) & set(hass_tools.route_names(SPEC, "household-hass"))
