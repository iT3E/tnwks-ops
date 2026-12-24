"""The tools of the Mealie server for the household coordinator
(docs/apps/mcp-gateway.md, "Mealie of the household").

mealie-mcp runs in agents-household with the token of the Mealie user
agent-household. The route household-mealie of the central MCP gateway gives
the coordinator each tool of the dump by name (tnwks-coe effort 0021, Design
Doc 4.1.1). A tool of a new release stays off until a pull request adds it.

mealie-mcp.json
    The tools of the pinned image (image in the file), from tools.json of
    iT3E/tnwks-mealie-mcp at the release tag of the image. The CI of that
    repo starts the image and fails when tools/list is not that list. The
    household probe compares what the server lists with the rule each day.

  python3 mealie_tools.py dump TOOLS_JSON IMAGE > mealie-mcp.json
      TOOLS_JSON is tools.json of a checkout of the release tag of IMAGE.
  python3 mealie_tools.py rule
      The names of the tools, one a line, as the rule lists them.
  python3 mealie_tools.py write CONFIG
      Puts those names into the list of the rule in CONFIG (the gateway's
      config.yaml).

observability/tests/test_mealie_mcp.py fails when the dump, the rule and the
image differ. Standard library only.
"""

import json
import re
import sys
from pathlib import Path

DUMP = Path(__file__).resolve().parent / "mealie-mcp.json"
ROUTE = "household-mealie"
# The list of the rule, the only one in the route.
RULE_LIST = re.compile(r"(mcp\.tool\.name in \[)(.*?)(\])", re.DOTALL)
ROUTE_TEXT = re.compile(rf"(?ms)^  - name: {ROUTE}\n.*?(?=^  - name: |\Z)")


def dump(names: list[str], image: str) -> dict:
    if len(set(names)) != len(names):
        raise SystemExit("a tool is twice in the list")
    return {"image": image, "tools": [{"name": n} for n in sorted(names)]}


def tools() -> list[str]:
    return [t["name"] for t in json.loads(DUMP.read_text())["tools"]]


def write(config_text: str, names: list[str]) -> str:
    route = ROUTE_TEXT.search(config_text)
    if route is None or len(RULE_LIST.findall(route.group(0))) != 1:
        raise SystemExit(f"want one route {ROUTE} with one tool list in the config")
    lines = ",".join(f'\n                "{n}"' for n in names) + "\n              "
    written = RULE_LIST.sub(lambda m: m.group(1) + lines + m.group(3), route.group(0))
    return config_text[:route.start()] + written + config_text[route.end():]


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "dump" and len(sys.argv) == 4:
        json.dump(dump(json.loads(Path(sys.argv[2]).read_text()), sys.argv[3]), sys.stdout, indent=1)
        sys.stdout.write("\n")
    elif command == "rule":
        print("\n".join(tools()))
    elif command == "write" and len(sys.argv) == 3:
        config = Path(sys.argv[2])
        config.write_text(write(config.read_text(), tools()))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
