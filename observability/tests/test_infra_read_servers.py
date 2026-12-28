"""The infra agent and its read servers (Design Doc of effort 0007 in
tnwks-coe, sections 4.1.2, 4.1.5 and 4.2.5).

- Web fetch is the one web tool of infra (section 4.2.8, ADR-049): on, and
  only through the fetch proxy of agents-infra (useTrustedEnvProxy; the
  proxy itself is test_infra_fetch_proxy.py). Web search is on through the
  Brave plugin with the search key of main (O29, owner 2026-12-05). No
  message: the config denies it. The native browser tool is on, with no
  prompt (owner 2026-12-06: the agent drives it on its own;
  test_infra_native_browser.py holds its rails), but no browser MCP server:
  the config denies each kind and names none.
- Each MCP server of infra is on an `infra-*` route with the infra key, and
  no client of the household is on an `infra-*` route (control 1 from the
  other side: test_household_agent.py).
- The read accounts of the cluster and Flux servers, at each site, have no
  binding in agents-finance (OQ-023): it holds the finance data. ai, left
  out at first for the log of the MCP gateway, and agents-household, left
  out at first for the household data, are read in full from 2026-12-04
  (owner decisions; ai-read.yaml, household-read.yaml,
  test_infra_servers.py).

Until the infra agent is in git (kubernetes/apps/ai/agents/infra/, from the
infra workstream), the tool list comes from the fixture in infra-fixture/
(the infra row of section 4.1.2: the 64 read and host tools of main today),
and the read bindings from agents-main, where they are today and from where
they move. Each check has planted breaks.
"""

import copy
import fnmatch
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
INFRA = AGENTS / "infra"
REAL_CONFIG = INFRA / "agent/config/openclaw.json"
CONFIG = REAL_CONFIG if REAL_CONFIG.exists() else Path(__file__).resolve().parent / "infra-fixture/openclaw.json"
HOME = INFRA if (INFRA / "read-access/app/rbac.yaml").exists() else AGENTS / "main"
READ_ACCESS = [HOME / "read-access/app/rbac.yaml", HOME / "site2/read-access/app/rbac.yaml"]
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"
GATEWAY_URL = "http://mcp-gateway.ai.svc.cluster.local:3000"

# The namespaces where no read account of infra has a binding.
NO_READ = {"agents-finance"}
# The web tools that infra does not have (section 4.2.8), and a name of
# each kind of browser tool, of a browser server of any name. Web fetch is on, through the proxy (FETCH), and may
# return up to 36,000 characters of page when the agent asks for them
# (maxCharsCap, WS8 of effort 0007; the default stays 20,000). The tool
# sends the page as JSON with its metadata, which adds a few percent, so the
# whole result stays under the 40,000 limit of the result cap
# (allToolsMaxChars) and the 50,000 at which the model engine behind the
# model gateway saves a tool result to a file of its own.
WEB = ["message"]
# The native browser tool of the Gateway (Browserless, docs/apps/browserless.md).
NATIVE_BROWSER = "browser"
# Web search: on, through the Brave plugin (O29, owner 2026-12-05).
SEARCH = {"enabled": True, "provider": "brave"}
FETCH = {"enabled": True, "useTrustedEnvProxy": True, "maxCharsCap": 36000}
BROWSER_TOOLS = ["browser__browser_navigate", "coord_browser__browser_navigate", "household_browser__browser_click"]
# The household clients of the MCP gateway (section 4.1.1).
HOUSEHOLD_CLIENTS = {"coordinator", "household-finance", "health"}


def load() -> dict:
    return {
        "config": json.loads(CONFIG.read_text()),
        "rbac": [[d for d in yaml.safe_load_all(p.read_text()) if d] for p in READ_ACCESS],
        "gateway": yaml.safe_load(GATEWAY_CONFIG.read_text()),
    }


def allowed(c: dict) -> list[str]:
    tools = c["tools"]
    names = list(tools.get("alsoAllow", [])) + list(tools.get("allow", []))
    names += tools.get("sandbox", {}).get("tools", {}).get("alsoAllow", [])
    for e in c["agents"]["entries"].values():
        names += e.get("tools", {}).get("alsoAllow", []) + e.get("tools", {}).get("allow", [])
    return names


def denied(c: dict, tool: str) -> bool:
    patterns = list(c["tools"].get("deny", []))
    for e in c["agents"]["entries"].values():
        patterns += e.get("tools", {}).get("deny", [])
    return any(fnmatch.fnmatchcase(tool, p) for p in patterns)


def web_fetch_through_the_proxy_only(h):
    c = h["config"]
    assert "web_fetch" in allowed(c) and not denied(c, "web_fetch")
    assert "web_search" in allowed(c) and not denied(c, "web_search")
    assert NATIVE_BROWSER in allowed(c) and not denied(c, NATIVE_BROWSER)
    for name in allowed(c):
        assert name not in WEB and (name == NATIVE_BROWSER or "browser" not in name), name
        for tool in WEB + BROWSER_TOOLS:
            # A glob of the list that takes in a web tool.
            assert not fnmatch.fnmatchcase(tool, name), (name, tool)
    for tool in WEB + BROWSER_TOOLS:
        assert denied(c, tool), tool
    web = c["tools"].get("web", {})
    assert web.get("fetch") == FETCH
    assert web.get("search") == SEARCH
    for name, server in c["mcp"]["servers"].items():
        assert "browser" not in name and "browser" not in server["url"], name
    assert "playwright" not in json.dumps(c)


def infra_routes_only(h):
    c = h["config"]
    assert c["mcp"]["servers"]
    for name, server in c["mcp"]["servers"].items():
        m = re.fullmatch(re.escape(GATEWAY_URL) + r"/(infra-[a-z0-9-]+)/mcp", server["url"])
        assert m, (name, server["url"])
        assert server["headers"] == {"Authorization": "Bearer ${MCP_KEY_INFRA}"}, name
    plugin = c["plugins"]["entries"]["host-approval"]["config"]
    assert plugin["mcpUrl"] == f"{GATEWAY_URL}/infra-host/mcp"
    for r in h["gateway"]["routes"]:
        if r["name"].startswith("infra-"):
            clients = {k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]}
            assert not clients & (HOUSEHOLD_CLIENTS | {"finance", "no-tools"}), r["name"]


def read_bindings_leave_out_finance(h):
    for docs in h["rbac"]:
        readers = set()
        for d in docs:
            if d["kind"] in ("RoleBinding", "ClusterRoleBinding"):
                readers |= {(s["namespace"], s["name"]) for s in d["subjects"]}
        assert readers
        for d in docs:
            if d["kind"] == "RoleBinding":
                assert d["metadata"]["namespace"] not in NO_READ, d["metadata"]["namespace"]
            if d["kind"] == "ClusterRoleBinding":
                # The one cluster-wide grant: the names of the namespaces.
                assert d["roleRef"]["name"].endswith(("read-namespaces", "read-namespaces-site2")), d["roleRef"]
            if d["kind"] == "ClusterRole":
                assert d["rules"] == [{"apiGroups": [""], "resources": ["namespaces"],
                                       "verbs": ["get", "list", "watch"]}], d["metadata"]["name"]


CHECKS = [web_fetch_through_the_proxy_only, infra_routes_only, read_bindings_leave_out_finance]


@pytest.mark.parametrize("check", CHECKS, ids=[c.__name__ for c in CHECKS])
def test_the_check_holds_in_git(check):
    check(load())


def _allow(tool):
    def change(h):
        h["config"]["tools"]["sandbox"]["tools"]["alsoAllow"].append(tool)
        h["config"]["agents"]["entries"]["infra"]["tools"]["alsoAllow"].append(tool)
    return change


def _undeny(tool):
    def change(h):
        h["config"]["tools"]["deny"] = [t for t in h["config"]["tools"]["deny"] if t != tool]
        entry = h["config"]["agents"]["entries"]["infra"]["tools"]
        entry["deny"] = [t for t in entry.get("deny", []) if t != tool]
    return change


def _web(kind, value):
    def change(h):
        h["config"]["tools"]["web"][kind] = {"enabled": value}
    return change


def _server(name, url, key="MCP_KEY_INFRA"):
    def change(h):
        h["config"]["mcp"]["servers"][name] = {"url": url, "transport": "streamable-http",
                                               "headers": {"Authorization": "Bearer ${" + key + "}"}}
    return change


def _gateway_key(route, client):
    def change(h):
        target = next((r for r in h["gateway"]["routes"] if r["name"] == route), None)
        if target is None:
            target = copy.deepcopy(h["gateway"]["routes"][0])
            target["name"] = route
            h["gateway"]["routes"].append(target)
        target["policies"]["apiKey"]["keys"].append({"keyHash": "sha256:" + "0" * 64, "metadata": {"client": client}})
    return change


def _binding(namespace, site=0):
    def change(h):
        docs = h["rbac"][site]
        template = copy.deepcopy(next(d for d in docs if d["kind"] == "RoleBinding"))
        template["metadata"]["namespace"] = namespace
        docs.append(template)
    return change


def _cluster_view(site=0):
    def change(h):
        docs = h["rbac"][site]
        template = copy.deepcopy(next(d for d in docs if d["kind"] == "ClusterRoleBinding"))
        template["roleRef"]["name"] = "view"
        docs.append(template)
    return change


BREAKS = [
    ("web search denied", web_fetch_through_the_proxy_only,
     lambda h: h["config"]["tools"]["deny"].append("web_search")),
    ("message allowed", web_fetch_through_the_proxy_only, _allow("message")),
    ("a browser glob allowed", web_fetch_through_the_proxy_only, _allow("browser__*")),
    ("a glob that takes in every tool", web_fetch_through_the_proxy_only, _allow("*")),
    ("web search off", web_fetch_through_the_proxy_only, _web("search", False)),
    ("message not denied", web_fetch_through_the_proxy_only, _undeny("message")),
    ("web fetch direct", web_fetch_through_the_proxy_only, _web("fetch", True)),
    ("web fetch denied", web_fetch_through_the_proxy_only,
     lambda h: h["config"]["tools"]["deny"].append("web_fetch")),
    ("web search with no provider", web_fetch_through_the_proxy_only, _web("search", True)),
    ("a browser server", web_fetch_through_the_proxy_only, _server("browser", f"{GATEWAY_URL}/infra-browser/mcp")),
    ("a server on a main route", infra_routes_only, _server("vault", f"{GATEWAY_URL}/main-vault/mcp")),
    ("a server on a household route", infra_routes_only,
     _server("coord_vault", f"{GATEWAY_URL}/coordinator-vault/mcp")),
    ("a server with another key", infra_routes_only,
     _server("cluster", f"{GATEWAY_URL}/infra-cluster/mcp", key="MCP_KEY_COORDINATOR")),
    ("the host plugin on the main route", infra_routes_only,
     lambda h: h["config"]["plugins"]["entries"]["host-approval"]["config"].__setitem__(
         "mcpUrl", f"{GATEWAY_URL}/main-host/mcp")),
    ("the coordinator client on an infra route", infra_routes_only, _gateway_key("infra-cluster", "coordinator")),
    ("the finance client on an infra route", infra_routes_only, _gateway_key("infra-github", "household-finance")),
    ("a read binding in agents-finance", read_bindings_leave_out_finance, _binding("agents-finance")),
    ("view across the cluster", read_bindings_leave_out_finance, _cluster_view()),
    ("view across the cluster at site 2", read_bindings_leave_out_finance, _cluster_view(site=1)),
]


@pytest.mark.parametrize(("name", "check", "change"), BREAKS, ids=[b[0] for b in BREAKS])
def test_a_planted_break_fails_its_check(name, check, change):
    h = copy.deepcopy(load())
    change(h)
    with pytest.raises(AssertionError):
        check(h)


def test_each_check_has_a_planted_break():
    assert {b[1] for b in BREAKS} == set(CHECKS)


def test_the_infra_list_is_the_64_read_and_host_tools_of_main_the_grafana_reads_and_the_writes():
    """The infra row of section 4.1.2: the read and host tools of main
    today, the 33 reads of the Grafana server (section 4.2.8,
    test_infra_grafana_server.py), search_code of the GitHub server (WS8),
    memory_search, memory_get, exec and web_fetch (section 4.2.8), by their
    exact names; the 15 GitHub writes
    of section 4.2.8, on the write route and on the route that asks
    (github_write, github_ask); edit_file of the edit server (github_edit,
    docs/apps/github-edit.md); the four Flux writes at each site
    (test_infra_flux_writes.py);
    render and kit of the diagram server
    (test_infra_diagram_server.py); and the six read tools of the Home
    Assistant server of infra (effort 0013, test_hass_tools.py)."""
    c = load()["config"]
    (entry,) = c["agents"]["entries"].values()
    tools = [t for t in entry["tools"]["alsoAllow"] if "__" in t]
    # + 5: the host writes of infra, each behind a card (test_infra_host_writes.py).
    assert len(tools) == len(set(tools)) == 64 + 33 + 2 * 15 + 1 + 2 * 4 + 1 + 2 + 5 + 6
    # The one GitHub read of infra that main does not have (WS8).
    assert "github__search_code" in tools
    assert {t.split("__")[0] for t in tools} == {"cluster", "flux", "cluster2", "flux2", "terraform", "github",
                                                 "github_write", "github_ask", "github_edit", "host", "grafana",
                                                 "diagram", "hass"}
    assert [t for t in tools if t.startswith("github_edit__")] == ["github_edit__edit_file"]
    assert sorted(t.split("__")[1] for t in tools if t.startswith("diagram__")) == ["kit", "render"]
    assert sorted(t.split("__", 1)[1] for t in tools if t.startswith("hass__")) == [
        "config__get_config_entries", "config__search_integrations", "repairs__get_issues",
        "system_health__get_system_info", "system_log__get_entries", "system_log__get_logs"]
    writes = sorted(t.split("__")[1] for t in tools if t.startswith("github_write__"))
    assert writes == sorted(t.split("__")[1] for t in tools if t.startswith("github_ask__"))
    flux = sorted(t.split("__")[1] for t in tools if t.startswith("flux__") and not t.startswith("flux__get_")
                  and t.split("__")[1] not in ("read_flux_doc", "search_flux_docs", "trace_kubernetes_resource"))
    assert flux == ["patch_kubernetes_resource", "reconcile_flux_resource", "resume_flux_reconciliation",
                    "suspend_flux_reconciliation"]
    assert flux == sorted(t.split("__")[1] for t in tools if t.startswith("flux2__") and not t.startswith(
        "flux2__get_") and t.split("__")[1] not in ("read_flux_doc", "search_flux_docs", "trace_kubernetes_resource"))
    assert not any("*" in t for t in tools)
    # automations: the job tool, each call behind a card of the approver
    # (promptTools of host-approval), for a one-off repair of a stuck job.
    # pause: the wait of the pause plugin (agent image 0.14.0), in the
    # gateway with no sandbox lease, for the waits of a poll.
    # seal: the tool of the seal plugin (docs/apps/seal.md), which encrypts a
    # value into the files of a target of seal-targets.yaml.
    # ask_user to show_widget: core tools that the default sandbox allowlist leaves
    # out (structured questions, the progress card, new sessions, task
    # suggestions, agent and skill lookups, PDF reading, chat widgets). The conversations_*
    # sends stay out: they would get around the message deny. canvas: the
    # policy family of show_widget, which the default sandbox deny of canvas
    # takes in. web_search: the Brave plugin (O29). host_call: the host
    # server for a turn of the web UI (agent image 0.16.0), which the hook of
    # host-approval decides as the host__ call it names. browser: the native
    # browser tool (test_infra_native_browser.py), which the default sandbox
    # deny takes in.
    # sessions: the session tool, which the default sandbox allowlist leaves
    # out, for the label, icon and color of a session (patch). The owner run
    # gets its other actions too (archive, stop, reset, delete); the tool
    # refuses reset and delete of the session it runs in.
    # secrets: the masked prompt for a value that the seal then encrypts. The
    # agent gets the name of the store entry only.
    assert [t for t in entry["tools"]["alsoAllow"] if "__" not in t] == [
        "memory_search", "memory_get", "exec", "web_fetch", "automations", "pause",
        "seal", "secrets", "ask_user", "progress_card", "sessions_create", "sessions", "suggest_task",
        "dismiss_task",
        "agents_list", "agents_wait", "skills_search", "skill_library", "skill_workshop", "pdf",
        "show_widget", "canvas", "web_search", "host_call", "browser"]
