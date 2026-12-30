"""The tools of HA-MCP for the household coordinator, by class.

HA-MCP (homeassistant-ai/ha-mcp) runs as ha-mcp in agents-household with the
token of the Home Assistant admin user agent-household-mcp
(docs/apps/home-assistant.md, "HA-MCP route"). The central MCP gateway gives
it to the coordinator on two routes: household-hamcp, where each call is
free and the guardrails G-C to G-F check the arguments, and
household-hamcp-ask, where the household approval plugin holds each call
until an adult says yes (alwaysAskTools coord_hamcp_ask__*), and G-F checks
the path of ha_delete_file. Each other tool
is off: no route names it, and the server disables it too (DISABLED_TOOLS
of the HelmRelease).

ha-mcp.json
    The tools of the pinned image (image in the file), read from the source
    of its release tag: each @tool of src/ha_mcp, and the tools that the
    server builds itself (SERVER_TOOLS). CI has no Home Assistant to start
    the image against, so the dump comes from the source; the household
    probe compares the tools that the gateway lists with the rule each day.
ha-mcp-classes.json
    Each tool of the dump in one class, and the classes of each route. A
    tool of the dump with no class fails the test, as does a name that is
    not in the dump, a route with the class off, and a tool on both routes.

  python3 hamcp_tools.py dump SRC IMAGE > ha-mcp.json
      SRC is src/ha_mcp of a checkout of the release tag of IMAGE.
  python3 hamcp_tools.py rule ROUTE
      The names of the tools of ROUTE, one a line, as its rule lists them.
  python3 hamcp_tools.py guards ROUTE
      The reject conditions of ROUTE (household-hamcp: G-C, G-D, G-E, G-F;
      household-hamcp-ask: G-F), one a line.
  python3 hamcp_tools.py disabled
      The value of DISABLED_TOOLS: the tools of the class off.
  python3 hamcp_tools.py table
      The classes and the routes of each, as a Markdown table.

Standard library only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DUMP = HERE / "ha-mcp.json"
CLASSES = HERE / "ha-mcp-classes.json"
ROUTE = "household-hamcp"
ASK_ROUTE = "household-hamcp-ask"

# The tools that the server builds itself, with no @tool: the skill guide,
# and the search tool and the three call proxies of ENABLE_TOOL_SEARCH (off
# in the HelmRelease). A call proxy runs any tool by its name in the
# arguments, past the rule of the gateway, so the proxies are off.
SERVER_TOOLS = [
    "ha_call_delete_tool",
    "ha_call_read_tool",
    "ha_call_write_tool",
    "ha_get_skill_guide",
    "ha_search_tools",
]

# G-C, on ha_call_service, the catch-all of the server. It refuses:
# - ws_command, a raw WebSocket command of Home Assistant (users, tokens,
#   backups, the core settings): the rule could not see what it does;
# - a domain or a service that is absent or not lower case: Home Assistant
#   lower-cases both, so an upper-case form would pass the lists below;
# - each domain of REFUSED_DOMAINS;
# - each service of the domain homeassistant but HOMEASSISTANT_SERVICES and
#   reload_<name>: so restart, stop, set_location and check_config are refused.
# The domains of devices, notify, automation, script, scene, input_*, timer
# and counter pass.
REFUSED_DOMAINS = [
    "auth",
    "backup",
    "cloud",
    "hassio",
    "person",
    "pyscript",
    "python_script",
    "recorder",
    "shell_command",
    "update",
]
HOMEASSISTANT_SERVICES = ["toggle", "turn_off", "turn_on", "update_entity"]
NAME = "^[a-z0-9_]+$"
# G-D, on ha_get_logs: the logs of the Supervisor and of the host (source
# supervisor or system_service, or any timeline of sources) are refused; the
# logbook, the system log, the error log, the logger and the fault log pass.
SUPERVISOR_LOG_SOURCES = ["supervisor", "system_service"]

# G-E, on ha_set_entity: a new entity ID, whole or in parts (as G-A on household-hass, it breaks
# the automations and scripts in git that use the old one), and a change of
# what Assist and the voice assistants see, which stays a choice of a person.
SET_ENTITY_REFUSED = [
    "entity_id_parts",
    "expose_new_entities",
    "expose_to",
    "new_entity_id",
]

# G-F, on the file tools: an allow list of the house content (tnwks-coe effort
# 0013, Design Doc 4.5). A read, a write or a delete names a file below a
# folder of HOUSE_FOLDERS or one of HOUSE_FILES; a list names one of these
# folders, a folder below it, or a folder of HOUSE_FILES. Each part of the
# path holds letters, digits, "_", "-" and "." only and is not "." or "..",
# so an absolute path, a double slash, a backslash, a percent sign and a space
# are refused, as is a folder whose name only starts the same (packages2/).
# The other arguments name no path: pattern of ha_list_files filters the names
# of one folder, and yaml_path of ha_read_file is a key in the file.
HOUSE_FOLDERS = [
    "packages",
    "dashboards",
    "www/tnwks-kitchen",
    "www/tnwks-security",
    "custom_components/kitchen_lists",
    "custom_components/pacific_power_credits",
]
HOUSE_FILES = ["lovelace/resources/house.yaml", "lovelace/dashboards/house.yaml"]
_PART = "[.]{0,2}[A-Za-z0-9_-][A-Za-z0-9_.-]*"
_FOLDER = "(?:" + "|".join(HOUSE_FOLDERS) + ")"
HOUSE_FILE = (
    f"^(?:{_FOLDER}(?:/{_PART})+|"
    + "|".join(f.replace(".", "[.]") for f in HOUSE_FILES)
    + ")$"
)
HOUSE_LIST = (
    f"^(?:{_FOLDER}(?:/{_PART})*|"
    + "|".join(f.rsplit("/", 1)[0] for f in HOUSE_FILES)
    + ")/?$"
)

# G-G, on the screenshots of a dashboard: ha_get_dashboard_screenshot, and the
# options of SCREENSHOT_OPTIONS, which use the same browser. The browser has
# the token of an administrator, so it could open each page of Home Assistant.
# A house dashboard passes, also one that the home agent makes later: Home
# Assistant takes a dashboard only with a URL path of lower-case letters,
# digits and at least one hyphen (_validate_url_slug of its component
# lovelace), and no page of its own has such a name but PAGES_WITH_A_HYPHEN
# (a new one is not a dashboard, so HA-MCP refuses it too). INFRA_DASHBOARDS are
# the dashboards of lovelace/dashboards/infra.yaml: test_hamcp_tools.py fails
# when the two differ. dashboard_path, a raw path of the frontend, is
# refused: url_path with view_path names the same dashboards.
INFRA_DASHBOARDS = ["home-monitoring"]
PAGES_WITH_A_HYPHEN = ["developer-tools", "media-browser", "shopping-list", "voice-satellite"]
DASHBOARD = "^[a-z0-9]+(?:-[a-z0-9]+)+$"
VIEW = "^[A-Za-z0-9_-]+$"
SCREENSHOT = "ha_get_dashboard_screenshot"
SCREENSHOT_OPTIONS = {
    "ha_config_get_dashboard": "include_screenshot",
    "ha_config_set_dashboard": "return_screenshot",
}

_A = "mcp.params.arguments"


def _quoted(names: list[str]) -> str:
    return ", ".join(f"'{n}'" for n in names)


def _set(field: str) -> str:
    """A field that the call sends with a value. A client may send each
    optional argument with the default of the schema, null, and has() is true
    for a null field: on 2026-12-09 the coordinator's calls carried
    ws_command: null and new_entity_id: null, and G-C and G-E refused them
    all. A null field counts as absent."""
    return f"(has({_A}.{field}) && {_A}.{field} != null)"


def _no_house_dashboard() -> str:
    return (
        f"(!has({_A}.url_path) || {_A}.url_path == null || !{_A}.url_path.matches('{DASHBOARD}') ||"
        f" {_A}.url_path in [{_quoted(INFRA_DASHBOARDS + PAGES_WITH_A_HYPHEN)}] ||"
        f" ({_set('view_path')} && !{_A}.view_path.matches('{VIEW}')))"
    )


def _outside(regex: str) -> str:
    return f"(!has({_A}.path) || {_A}.path == null || !{_A}.path.matches('{regex}'))"


# The reject conditions of agentgateway on tools/call, in the order of the
# route. An error of a condition (a field of another type) refuses the call.
GUARDS = {
    "G-C": (
        f"mcp.params.name == 'ha_call_service' && ({_set('ws_command')} ||"
        f" !has({_A}.domain) || !has({_A}.service) ||"
        f" !{_A}.domain.matches('{NAME}') || !{_A}.service.matches('{NAME}') ||"
        f" {_A}.domain in [{_quoted(REFUSED_DOMAINS)}] ||"
        f" ({_A}.domain == 'homeassistant' && !({_A}.service in [{_quoted(HOMEASSISTANT_SERVICES)}] ||"
        f" {_A}.service.matches('^reload_[a-z0-9_]+$'))))"
    ),
    "G-D": (
        f"mcp.params.name == 'ha_get_logs' && ({_set('sources')} ||"
        f" (has({_A}.source) && {_A}.source in [{_quoted(SUPERVISOR_LOG_SOURCES)}]))"
    ),
    "G-E": "mcp.params.name == 'ha_set_entity' && ("
    + " || ".join(_set(k) for k in SET_ENTITY_REFUSED)
    + ")",
    "G-F": (
        "(mcp.params.name in ['ha_read_file', 'ha_write_file'] &&"
        f" {_outside(HOUSE_FILE)}) ||"
        f" (mcp.params.name == 'ha_list_files' && {_outside(HOUSE_LIST)})"
    ),
    # An option is on with each value but null and false.
    "G-G": (
        f"(mcp.params.name == '{SCREENSHOT}' &&"
        f" ({_set('dashboard_path')} || {_no_house_dashboard()}))"
        + "".join(
            f" || (mcp.params.name == '{tool}' && {_set(option)} &&"
            f" {_A}.{option} != false && {_no_house_dashboard()})"
            for tool, option in SCREENSHOT_OPTIONS.items()
        )
    ),
}
ASK_GUARDS = {
    "G-F": f"mcp.params.name == 'ha_delete_file' && {_outside(HOUSE_FILE)}",
}
ROUTE_GUARDS = {ROUTE: GUARDS, ASK_ROUTE: ASK_GUARDS}
REJECTS = {
    "G-C": f"{ROUTE}: G-C, a service or a WebSocket command that is off",
    "G-D": f"{ROUTE}: G-D, a log of the Supervisor or the host",
    "G-E": f"{ROUTE}: G-E, a new entity ID or a change of what Assist sees",
    "G-F": f"{ROUTE}: G-F, a path that is not of the house content",
    "G-G": f"{ROUTE}: G-G, a screenshot takes the url_path of a house dashboard only",
}
ASK_REJECTS = {
    "G-F": f"{ASK_ROUTE}: G-F, a path that is not of the house content",
}


def refused_by(name: str, arguments: dict) -> str | None:
    """The guardrail that refuses a call, as GUARDS reads it, or None. The
    tests hold this to a table of calls, and the container test sends the
    same table through the pinned gateway."""
    if name == "ha_call_service":
        domain, service = arguments.get("domain"), arguments.get("service")
        if (
            arguments.get("ws_command") is not None
            or not isinstance(domain, str)
            or not isinstance(service, str)
        ):
            return "G-C"
        if not re.fullmatch(NAME[1:-1], domain) or not re.fullmatch(
            NAME[1:-1], service
        ):
            return "G-C"
        if domain in REFUSED_DOMAINS:
            return "G-C"
        if domain == "homeassistant" and not (
            service in HOMEASSISTANT_SERVICES
            or re.fullmatch("reload_[a-z0-9_]+", service)
        ):
            return "G-C"
    if name == "ha_get_logs" and (
        arguments.get("sources") is not None
        or arguments.get("source") in SUPERVISOR_LOG_SOURCES
    ):
        return "G-D"
    if name == "ha_set_entity" and any(
        arguments.get(k) is not None for k in SET_ENTITY_REFUSED
    ):
        return "G-E"
    if name in ("ha_list_files", "ha_read_file", "ha_write_file", "ha_delete_file"):
        path = arguments.get("path")
        allowed = HOUSE_LIST if name == "ha_list_files" else HOUSE_FILE
        if not isinstance(path, str) or not re.fullmatch(allowed[1:-1], path):
            return "G-F"
    option = SCREENSHOT_OPTIONS.get(name)
    if name == SCREENSHOT or (option and arguments.get(option) not in (None, False)):
        url, view = arguments.get("url_path"), arguments.get("view_path")
        if (
            (name == SCREENSHOT and arguments.get("dashboard_path") is not None)
            or not isinstance(url, str)
            or not re.fullmatch(DASHBOARD[1:-1], url)
            or url in INFRA_DASHBOARDS + PAGES_WITH_A_HYPHEN
            or not (view is None or (isinstance(view, str) and re.fullmatch(VIEW[1:-1], view)))
        ):
            return "G-G"
    return None


def scan(src: Path) -> list[dict]:
    """The tools of src/ha_mcp: the name of each @tool (or of its function
    when the decorator names none), its file and its hint, then SERVER_TOOLS."""
    tools = {}
    for path in sorted(src.rglob("*.py")):
        if "_vendor" in path.parts:
            continue
        text = path.read_text()
        for m in re.finditer(r"^\s*@(?:mcp\.)?tool\(", text, re.MULTILINE):
            seg = text[m.end() : m.end() + 3000]
            d = re.search(r"\n\s*(?:async\s+)?def\s+(\w+)", seg)
            if d is None:
                raise SystemExit(f"{path}: a @tool with no function")
            head = seg[: d.start()]
            n = re.search(r"name\s*=\s*[\"'](\w+)[\"']", head)
            name = n.group(1) if n else d.group(1)
            if name in tools:
                raise SystemExit(f"{name} is twice in the source")
            hint = "read" if "read_only_hints" in head else "write"
            tools[name] = {
                "name": name,
                "file": path.relative_to(src).as_posix(),
                "hint": hint,
            }
    for name in SERVER_TOOLS:
        tools.setdefault(
            name, {"name": name, "file": "(built by the server)", "hint": "server"}
        )
    return sorted(tools.values(), key=lambda t: t["name"])


def dump() -> dict:
    return json.loads(DUMP.read_text())


def classes() -> dict:
    return json.loads(CLASSES.read_text())


def class_of(spec: dict) -> dict[str, str]:
    owner = {}
    for cls, body in spec["classes"].items():
        for name in body["tools"]:
            owner.setdefault(name, cls)
    return owner


def route_names(spec: dict, route: str) -> list[str]:
    if route not in spec["routes"]:
        raise SystemExit(f"no route {route}, want one of {sorted(spec['routes'])}")
    names = set()
    for cls in spec["routes"][route]["classes"]:
        names.update(spec["classes"][cls]["tools"])
    return sorted(names)


def disabled(spec: dict) -> str:
    return ",".join(sorted(spec["classes"]["off"]["tools"]))


def problems(spec: dict, tools: list[dict]) -> list[str]:
    """Where the dump and the classes differ. Empty when they agree."""
    found = []
    names = [t["name"] for t in tools]
    if names != sorted(set(names)):
        found.append("the dump is not sorted by name, or a name is twice in it")
    seen = {}
    for cls, body in spec["classes"].items():
        for name in body["tools"]:
            if name in seen:
                found.append(f"{name} is in the classes {seen[name]} and {cls}")
            seen.setdefault(name, cls)
    for name in sorted(set(names) - set(seen)):
        found.append(f"{name} of the dump has no class")
    for name in sorted(set(seen) - set(names)):
        found.append(f"{name} is not in the dump")
    if "off" not in spec["classes"]:
        found.append("there is no class off")
    on_route = {}
    for route, body in spec["routes"].items():
        for cls in body["classes"]:
            if cls not in spec["classes"]:
                found.append(f"route {route} names no class {cls}")
            elif cls == "off":
                found.append(f"route {route} has the class off")
            elif cls in on_route:
                found.append(
                    f"the class {cls} is on the routes {on_route[cls]} and {route}"
                )
            on_route.setdefault(cls, route)
    for cls in spec["classes"]:
        if cls != "off" and cls not in on_route:
            found.append(f"the class {cls} is on no route")
    return found


def table(spec: dict) -> str:
    routes = list(spec["routes"])
    lines = [
        "| Class | Tools | " + " | ".join(f"\x60{r}\x60" for r in routes) + " |",
        "| --- | --- | " + " | ".join("---" for _ in routes) + " |",
    ]
    for cls, body in spec["classes"].items():
        cells = ["Yes" if cls in spec["routes"][r]["classes"] else "No" for r in routes]
        tools = ", ".join(f"\x60{n}\x60" for n in body["tools"])
        lines.append(f"| {body['title']} | {tools} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main(argv: list[str]) -> None:
    if len(argv) == 3 and argv[0] == "dump":
        out = {"image": argv[2], "tools": scan(Path(argv[1]))}
        print(json.dumps(out, indent=2))
    elif len(argv) == 2 and argv[0] == "rule":
        print("\n".join(route_names(classes(), argv[1])))
    elif len(argv) == 2 and argv[0] == "guards" and argv[1] in ROUTE_GUARDS:
        print("\n".join(ROUTE_GUARDS[argv[1]].values()))
    elif argv == ["disabled"]:
        print(disabled(classes()))
    elif argv == ["table"]:
        print(table(classes()))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
