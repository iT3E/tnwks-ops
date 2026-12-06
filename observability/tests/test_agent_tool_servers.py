"""Each MCP tool that an agent config allows has its server (effort 0007).

A name `<server>__<tool>` in an allow list of an agent (tools.alsoAllow,
tools.sandbox.tools.alsoAllow and the alsoAllow of each agent entry) is a
tool of the MCP server `<server>`. That server must exist for the agent:
an entry of mcp.servers, or the host server, which the host approval
plugin declares and gives its address and key alone (plugins/host-approval
of tnwks-agent-image: the plugin manifest names the server `host`, and its
connection resolver gives the address only in a turn of the approver). So
an allow list never names a tool that no server gives, and the host server
is never an entry of mcp.servers: the plugin refuses each tool call when an
entry points at its route.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = sorted((ROOT / "kubernetes/apps/ai/agents").glob("*/agent/config/openclaw.json"))
# The server that the host approval plugin declares (MCP_SERVER_NAME).
HOST_SERVER = "host"
# The server is the part before the first "__": the tools of Home Assistant
# have a "__" of their own (hass__system_log__get_logs, effort 0013).
PREFIX = re.compile(r"^([a-z][a-z0-9_]*?)__")
# A server that an allow list names before it exists, by design. None now:
# the vault of finance in the household agent came with step 9 of the
# finance move. The test fails when such a server comes, so its entry goes
# from here with it.
PENDING: dict[str, set[str]] = {}


def allow_lists(config: dict) -> list[list[str]]:
    tools = config.get("tools", {})
    lists = [tools.get("alsoAllow", []), tools.get("sandbox", {}).get("tools", {}).get("alsoAllow", [])]
    entries = config.get("agents", {}).get("entries", {})
    for entry in entries.values() if isinstance(entries, dict) else entries:
        lists.append(entry.get("tools", {}).get("alsoAllow", []))
    return lists


def host_approval(config: dict) -> dict | None:
    """The config of the plugin when it gives the host server (not the
    household mode, which gives none)."""
    entry = config.get("plugins", {}).get("entries", {}).get("host-approval", {})
    plugin = entry.get("config") if entry.get("enabled") else None
    return plugin if plugin and plugin.get("mode") != "household" else None


def name_of(config: Path) -> str:
    return config.parents[2].name


def test_the_walk_finds_the_agents():
    assert {"finance", "household", "infra", "main"} <= {name_of(c) for c in CONFIGS}


@pytest.mark.parametrize("config", CONFIGS, ids=name_of)
def test_each_allowed_tool_has_its_server(config):
    c = json.loads(config.read_text())
    servers = set(c.get("mcp", {}).get("servers", {}))
    plugin = host_approval(c)
    if plugin is not None and plugin.get("serverPrefixes") == [f"{HOST_SERVER}__"]:
        servers.add(HOST_SERVER)
    named = {m[1] for names in allow_lists(c) for name in names if (m := PREFIX.match(name))}
    pending = PENDING.get(name_of(config), set())
    assert named - pending <= servers, f"{config}: no server for {sorted(named - pending - servers)}"
    assert not pending & servers, f"{config}: {sorted(pending & servers)} exists now: take it off PENDING"


@pytest.mark.parametrize("config", CONFIGS, ids=name_of)
def test_the_host_server_is_the_plugin_one_only(config):
    c = json.loads(config.read_text())
    servers = c.get("mcp", {}).get("servers", {})
    assert HOST_SERVER not in servers
    plugin = host_approval(c)
    if plugin is None:
        return
    route = urlsplit(plugin["mcpUrl"]).path.split("/")[1]
    assert route.endswith("-host"), plugin["mcpUrl"]
    for name, entry in servers.items():
        assert urlsplit(entry["url"]).path.split("/")[1] != route, f"{config}: mcp.servers.{name}"


def test_the_infra_agent_allows_the_host_and_github_tools():
    """The case of SPK-08: infra allows the six read tools and the five
    writes of the host route (test_infra_host_writes.py) and the tools of the code host, and the servers exist for it: the reads
    on infra-github-read, the writes on infra-github and infra-github-ask
    (Design Doc of effort 0007, section 4.2.8), and edit_file on
    infra-github-edit (docs/apps/github-edit.md)."""
    (config,) = [c for c in CONFIGS if name_of(c) == "infra"]
    c = json.loads(config.read_text())
    (allowed,) = {tuple(names) for names in allow_lists(c) if names} - {()}
    hosts = {n for n in allowed if n.startswith("host__")}
    assert hosts == {"host__list-connections", "host__list-sessions", "host__read-command",
                     "host__read-session-output", "host__sftp-download", "host__sftp-list",
                     "host__run-command", "host__open-session", "host__close-session",
                     "host__signal-process", "host__sftp-upload"}
    for name, route in (("github", "infra-github-read"), ("github_write", "infra-github"),
                        ("github_ask", "infra-github-ask"), ("github_edit", "infra-github-edit")):
        github = c["mcp"]["servers"][name]
        assert {f"{name}__{t}" for t in github["toolFilter"]["include"]} == \
            {n for n in allowed if n.startswith(f"{name}__")}
        assert urlsplit(github["url"]).path == f"/{route}/mcp"
    assert urlsplit(host_approval(c)["mcpUrl"]).path == "/infra-host/mcp"
