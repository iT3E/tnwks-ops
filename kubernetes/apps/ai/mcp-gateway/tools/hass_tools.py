"""The tool list of the MCP server of Home Assistant, its classes, and the
tool rule of each route to it (docs/apps/mcp-gateway.md, "Home Assistant";
Design Doc of effort 0013, sections 4.1.2, 4.1.3 and 4.1.7).

Home Assistant has no image that CI could run for its tools: they appear only
when the integration is on, and depend on what is exposed to Assist. So the
dump in git is the tools/list of the live server, given by the owner, and the
infra probe compares the live list with it each day.

home-assistant.json
    tools/list of the pinned image (image in the file), after the scrub below.
home-assistant-classes.json
    Each tool of the dump in one class, and the classes (and single tools) of
    each route. A tool in "unclassified" is in no class: no route names it,
    so it is off until a pull request gives it a class. A tool of the dump
    that is in neither fails the test, as does a name that is not in the dump.

The scrub (decision D2 of the Execution Plan): the ops repository is public,
and a schema can hold names from the house. The enum of todo_list of
todo__get_items lists the names of the to do lists, so it becomes one fixed
placeholder. The probe scrubs the live list the same way before its compare,
so a new to do list changes nothing in git.

  python3 hass_tools.py scrub RAW IMAGE > home-assistant.json
      The raw answer of tools/list (JSON-RPC, or its text/event-stream form),
      sorted by name and scrubbed, with the image it came from.
  python3 hass_tools.py rule ROUTE
      The names of the tools of ROUTE, one a line, as its rule lists them.
  python3 hass_tools.py guards ROUTE
      The reject conditions of ROUTE (guardrails G-A and G-B), one a line.
  python3 hass_tools.py table
      The classes and the routes of each, as a Markdown table.

Standard library only.
"""

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DUMP = HERE / "home-assistant.json"
CLASSES = HERE / "home-assistant-classes.json"

PLACEHOLDER = "<name of a to do list>"
# (tool, property): the enum of the property becomes [PLACEHOLDER].
SCRUB = [("todo__get_items", "todo_list")]

# The guardrails of 4.1.3: each is a reject condition of agentgateway on
# tools/call. The central gateway and the household proxy run the same ones.
GUARDS = {
    "household-hass": [
        # G-A: a new entity_id breaks the automations and scripts in git
        # that use the old one.
        "mcp.params.name == 'config__update_entity_settings'"
        " && has(mcp.params.arguments.new_entity_id)",
        # G-B: a config flow (the default) adds an integration entry, and a
        # reconfigure flow changes its connection or authentication.
        "mcp.params.name == 'config__start_flow'"
        " && !(has(mcp.params.arguments.flow_type)"
        " && mcp.params.arguments.flow_type in ['options', 'subentry'])",
    ],
}


def scrub(tools: list[dict]) -> list[dict]:
    tools = copy.deepcopy(tools)
    for tool in tools:
        for name, prop in SCRUB:
            if tool["name"] != name:
                continue
            field = tool.get("inputSchema", {}).get("properties", {}).get(prop)
            if field is not None and "enum" in field:
                field["enum"] = [PLACEHOLDER]
    return sorted(tools, key=lambda t: t["name"])


def raw_tools(text: str) -> list[dict]:
    events = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    return json.loads(events[-1] if events else text)["result"]["tools"]


def dump() -> dict:
    with open(DUMP) as f:
        return json.load(f)


def classes() -> dict:
    with open(CLASSES) as f:
        return json.load(f)


def class_of(spec: dict) -> dict[str, str]:
    owner: dict[str, str] = {}
    for cls, body in spec["classes"].items():
        for name in body["tools"]:
            if name in owner:
                raise SystemExit(f"{name} is in {owner[name]} and in {cls}")
            owner[name] = cls
    return owner


def route_names(spec: dict, route: str) -> list[str]:
    if route not in spec["routes"]:
        raise SystemExit(f"no route {route}, want one of {sorted(spec['routes'])}")
    body = spec["routes"][route]
    names = set(body.get("tools", []))
    for cls in body["classes"]:
        names.update(spec["classes"][cls]["tools"])
    return sorted(names)


def problems(spec: dict, tools: list[dict]) -> list[str]:
    """Where the dump and the classes differ. Empty when they agree."""
    found = []
    names = [t["name"] for t in tools]
    if len(names) != len(set(names)):
        found.append("a tool name is twice in the dump")
    owner = class_of(spec)
    unclassified = set(spec.get("unclassified", []))
    for name in sorted(set(names)):
        if name not in owner and name not in unclassified:
            found.append(f"{name} of the dump has no class and is not in unclassified")
        if name in owner and name in unclassified:
            found.append(f"{name} has a class and is in unclassified")
    for name in sorted((set(owner) | unclassified) - set(names)):
        found.append(f"{name} is not in the dump")
    for route, body in spec["routes"].items():
        for cls in body["classes"]:
            if cls not in spec["classes"]:
                found.append(f"route {route} names no class {cls}")
            elif cls == "off":
                found.append(f"route {route} has the class off")
        for name in body.get("tools", []):
            if name not in owner:
                found.append(f"route {route} names {name}, which has no class")
            elif owner[name] == "off":
                found.append(f"route {route} names {name} of the class off")
    if scrub(tools) != tools:
        found.append("the dump is not scrubbed and sorted (hass_tools.py scrub)")
    return found


def table(spec: dict) -> str:
    routes = list(spec["routes"])
    lines = ["| Class | Tools | " + " | ".join(f"`{r}`" for r in routes) + " |",
             "| --- | --- | " + " | ".join("---" for _ in routes) + " |"]
    for cls, body in spec["classes"].items():
        cells = ["Yes" if cls in spec["routes"][r]["classes"] else "No" for r in routes]
        tools = ", ".join(f"`{n}`" for n in body["tools"])
        lines.append(f"| {body['title']} | {tools} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "scrub":
        with open(sys.argv[2]) as f:
            tools = scrub(raw_tools(f.read()))
        json.dump({"image": sys.argv[3], "tools": tools}, sys.stdout, indent=1,
                  sort_keys=True, ensure_ascii=False)
        sys.stdout.write("\n")
    elif command == "rule":
        print("\n".join(route_names(classes(), sys.argv[2])))
    elif command == "guards":
        route_names(classes(), sys.argv[2])
        print("\n".join(GUARDS.get(sys.argv[2], [])))
    elif command == "table":
        print(table(classes()))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
