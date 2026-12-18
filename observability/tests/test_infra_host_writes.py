"""The host writes of infra (the owner's decision of 2026-12-05).

The infra agent may run five write tools of its host server, each only after
the owner allows its card: the infra-host route of the gateway lets in
run-command, open-session, close-session, signal-process and sftp-upload
beside the six reads, and main-host keeps the six reads
(test_main_host_server.py). privileged-command (sudo), reload-config and the
two tools that move a file of the server pod stay refused at the gateway.

The card is the one of the host approval plugin: only the plugin holds the
key of the route (MCP_HOST_KEY), and it asks the owner before each host call
that is not a listed read-command. So these tests pin that no write gets a
path with no card: no server entry of the config reaches the host route or
names the key, and each list of the agent names the same host tools as the
route.
"""

import json
import re
from pathlib import Path

from host_tool_lists import NEVER, READS, WRITES
from test_mcp_gateway import HOST_WRITES, route

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/openclaw.json"
POLICY = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/policy.jsonc"


def names(name: str) -> list[str]:
    (rule,) = route(name)["policies"]["mcpAuthorization"]["rules"]
    return re.findall(r'"([a-z-]+)"', rule["allow"].split("]")[0])


def test_the_infra_host_route_lets_in_the_reads_and_the_five_writes_of_the_plugin_key():
    (rule,) = route("infra-host")["policies"]["mcpAuthorization"]["rules"]
    assert " ".join(rule["allow"].split()).endswith('] && apiKey.client == "infra-host"')
    tools = names("infra-host")
    assert sorted(tools) == sorted(READS + HOST_WRITES)
    assert set(HOST_WRITES) < set(WRITES)
    assert "privileged-command" not in tools
    assert not set(tools) & set(NEVER)


def test_main_host_keeps_the_six_reads():
    assert names("main-host") == READS


def test_each_list_of_infra_names_the_tools_of_the_route():
    want = {f"host__{t}" for t in names("infra-host")}
    c = json.loads(INFRA.read_text())
    lists = [c["tools"]["sandbox"]["tools"]["alsoAllow"]]
    lists += [e["tools"]["alsoAllow"] for e in c["agents"]["entries"].values()]
    for allowed in lists:
        assert {n for n in allowed if n.startswith("host__")} == want
    assert set(re.findall(r'"(host__[a-z-]+)"', POLICY.read_text())) == want


def test_only_the_plugin_reaches_the_host_route():
    c = json.loads(INFRA.read_text())
    plugin = c["plugins"]["entries"]["host-approval"]
    assert plugin["enabled"] is True
    assert plugin["config"]["serverPrefixes"] == ["host__"]
    assert plugin["config"]["mcpUrl"].endswith("/infra-host/mcp")
    assert plugin["config"]["mcpKeyEnv"] == "MCP_HOST_KEY"
    assert json.dumps(c).count("MCP_HOST_KEY") == 1
    for name, server in c.get("mcp", {}).get("servers", {}).items():
        assert "infra-host" not in json.dumps(server), name
        assert not name.startswith("host"), name


def test_the_reads_of_infra_with_no_card_are_the_six_reads_and_no_write():
    config = json.loads(INFRA.read_text())["plugins"]["entries"]["host-approval"]["config"]
    assert sorted(config["readTools"]) == sorted(READS)
    assert not set(config["readTools"]) & (set(WRITES) | set(NEVER))
    assert config["readProfile"] == "agent"


def test_a_watcher_reaches_github_reads_only():
    config = json.loads(INFRA.read_text())["plugins"]["entries"]["host-approval"]["config"]
    tools = config["watcherTools"]
    assert tools and all(t.startswith("github__") for t in tools)
    assert not [t for t in tools if t.startswith(tuple(config["serverPrefixes"]))]
    assert not set(tools) & set(config["promptTools"])
    assert not [t for t in tools if re.search(r"(create|update|merge|write|delete|trigger|add)", t)]


def test_the_watcher_tools_of_the_port_key_are_the_same():
    port = json.loads((INFRA.parent / "openclaw-port.json").read_text())["plugins"]["entries"]["host-approval"]["config"]
    config = json.loads(INFRA.read_text())["plugins"]["entries"]["host-approval"]["config"]
    assert port["watcherTools"] == config["watcherTools"]
    assert not [t for t in config["watcherTools"] if t.startswith(("github_write__", "github_edit__", "github_ask__"))]
