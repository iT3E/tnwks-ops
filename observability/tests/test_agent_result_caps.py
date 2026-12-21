"""The result caps of the approval plugin for infra and finance (workstream
WS8 of effort 0007 in tnwks-coe).

`resultCaps` of plugins.entries.host-approval sets, for each agent, a limit
in characters and the tools whose long text results the plugin cuts to
their start and end with one note, and a larger limit for each other tool
(tnwks-agent-image, plugins/host-approval, cap.js). The tests check:

- the image of each container of the gateway reads the key: an older
  parser refuses it, and with it each call that the plugin owns;
- each capped agent is an agent of the gateway, at the limit of the design;
- each capped tool is a tool that agent has, and a read: never a tool whose
  result the agent writes back whole (a file or an issue body), never a
  write, and never the answers of another agent.
"""

import fnmatch
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
TOOLS = ROOT / "kubernetes/apps/ai/mcp-gateway/tools"

# The agent image whose approval plugin reads resultCaps (the first release
# after tnwks-agent-image v0.9.0).
RESULT_CAPS_SINCE = (0, 10, 0)
AGENT_IMAGE = re.compile(r"^ghcr\.io/it3e/tnwks-agent-image:(\d+)\.(\d+)\.(\d+)@sha256:[0-9a-f]{64}$")
# The limit of the design: the size from which the product's own pruning
# trims an old result (soft trim over 4,000 characters).
MAX_CHARS = 4000
# The limit on each other tool (allToolsMaxChars): under the 50,000
# characters at which the model engine behind the model gateway saves a tool
# result to a file of its own (Claude Agent SDK 0.3.332), a file the agent
# can not read, with room for the wrapper of the result.
ALL_TOOLS_MAX_CHARS = 40000
ENGINE_SPILL_CHARS = 50000
# Tools the caps never take: a whole file or issue body that the agent can
# write back, a diff with no range, and the answers of another agent.
NEVER = {
    "github__get_file_contents",
    "github__issue_read",
    "github__pull_request_read",
    "sessions_send",
    "sessions_history",
    "dispatch_action",
    "tool_call",
}
WRITE = re.compile(r"(^|__)(create|update|delete|patch|push|merge|add|label_write|issue_write|sub_issue_write|reconcile|resume|suspend)")
# The servers of each prefix, for the pinned tool dumps.
SERVER_OF = {
    "cluster": "cluster",
    "cluster2": "cluster",
    "flux": "flux",
    "flux2": "flux",
    "github": "github",
    "grafana": "grafana",
    "fin_firefly": "firefly",
}

GATEWAYS = {
    "infra": {"config": AGENTS / "infra/agent/config/openclaw.json",
              "deployment": AGENTS / "infra/agent/app/deployment.yaml", "agents": {"infra"}},
    "household": {"config": AGENTS / "household/agent/config/openclaw.json",
                  "deployment": AGENTS / "household/agent/app/deployment.yaml",
                  "agents": {"coordinator", "finance", "health"}},
}
# The agents with the larger limit only, and no list of their own (the
# owner's yes of 2026-12-01 through the lead).
ALL_TOOLS_ONLY = {"coordinator", "health"}


def config(gateway: str) -> dict:
    return json.loads(GATEWAYS[gateway]["config"].read_text())


def caps(c: dict) -> dict:
    return c["plugins"]["entries"]["host-approval"]["config"].get("resultCaps", {})


def deployment(gateway: str) -> dict:
    (d,) = [d for d in yaml.safe_load_all(GATEWAYS[gateway]["deployment"].read_text())
            if d and d["kind"] == "Deployment"]
    return d


def image_versions(d: dict) -> set[tuple[int, int, int]]:
    spec = d["spec"]["template"]["spec"]
    versions = set()
    for c in spec.get("initContainers", []) + spec["containers"]:
        if c["name"] == "calendar-guidance":
            # The calendar guidance of the household runs Python, no OpenClaw
            # (test_household_agent.py, OTHER_IMAGES).
            continue
        m = AGENT_IMAGE.match(c["image"])
        assert m, c["name"]
        versions.add(tuple(int(x) for x in m.groups()))
    return versions


def check_image(c: dict, d: dict) -> None:
    if caps(c):
        assert min(image_versions(d)) >= RESULT_CAPS_SINCE


def pinned_tools() -> dict[str, set[str]]:
    out = {}
    for server in set(SERVER_OF.values()):
        d = json.loads((TOOLS / f"{server}.json").read_text())
        out[server] = {t["name"] for t in (d if isinstance(d, list) else d.get("tools", d))}
    return out


def allowed(c: dict, agent: str) -> list[str]:
    return list(c["agents"]["entries"][agent].get("tools", {}).get("alsoAllow", []))


@pytest.mark.parametrize("gateway", GATEWAYS)
def test_the_caps_run_on_an_image_that_reads_them(gateway):
    check_image(config(gateway), deployment(gateway))


def test_an_older_image_with_caps_fails():
    d = deployment("infra")
    old = "ghcr.io/it3e/tnwks-agent-image:0.9.0@sha256:" + "0" * 64
    d["spec"]["template"]["spec"]["initContainers"][0]["image"] = old
    c = config("infra")
    assert caps(c)
    with pytest.raises(AssertionError):
        check_image(c, d)


@pytest.mark.parametrize("gateway", GATEWAYS)
def test_the_capped_agents_and_their_limit(gateway):
    c = config(gateway)
    assert set(caps(c)) == GATEWAYS[gateway]["agents"]
    for agent, entry in caps(c).items():
        assert agent in c["agents"]["entries"], agent
        assert entry["allToolsMaxChars"] == ALL_TOOLS_MAX_CHARS
        assert ENGINE_SPILL_CHARS - entry["allToolsMaxChars"] >= 10000
        if agent in ALL_TOOLS_ONLY:
            assert set(entry) == {"allToolsMaxChars"}
            continue
        assert set(entry) == {"maxChars", "tools", "allToolsMaxChars"}
        assert entry["maxChars"] == MAX_CHARS <= entry["allToolsMaxChars"]
        assert entry["tools"] and len(set(entry["tools"])) == len(entry["tools"])


@pytest.mark.parametrize("gateway", GATEWAYS)
def test_each_capped_tool_is_a_read_of_that_agent(gateway):
    c = config(gateway)
    pinned = pinned_tools()
    for agent, entry in caps(c).items():
        allow = allowed(c, agent)
        for tool in entry.get("tools", []):
            assert tool not in NEVER, tool
            assert not WRITE.search(tool), tool
            assert any(fnmatch.fnmatchcase(tool, a) for a in allow), (agent, tool)
            if "__" in tool:
                prefix, name = tool.split("__", 1)
                assert name in pinned[SERVER_OF[prefix]], tool


def test_web_fetch_is_only_under_the_larger_limit():
    """web_fetch has no offset: its own maxChars and maxCharsCap set how
    much of a page the agent reads (tools.web.fetch), so the 4,000 list
    never takes it."""
    for gateway in GATEWAYS:
        for entry in caps(config(gateway)).values():
            assert "web_fetch" not in entry.get("tools", [])
