"""The Grafana server of infra (Design Doc of effort 0007 in tnwks-coe,
section 4.2.8, and control 40): mcp-grafana, read only, behind the central
MCP gateway on the route infra-grafana.

- The flags of the design are on: no write tool, no raw API, no panel
  image, no datasource source of render_grafana_app, no snapshot, no Tempo,
  and no usage report.
- The Loki and Prometheus matchers leave out agents-household,
  agents-finance, agents-main and ai, on each label that names the
  namespace of a pod.
- The container test (CI, Docker) runs the pinned image with the args of
  git before a stand-in Grafana that keeps each request: the tool list is
  the dump in git (kubernetes/apps/ai/mcp-gateway/tools/grafana.json), and
  each Prometheus and Loki query that reaches Grafana carries the matchers.
  It also reads the memory of the server after the calls.

Each static check has planted breaks.
"""

import copy
import json
import re
import subprocess
import time
import uuid
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, run, scratch

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "kubernetes/apps/ai/agents/infra/grafana-mcp"
DUMP = ROOT / "kubernetes/apps/ai/mcp-gateway/tools/grafana.json"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"
AGENT_CONFIG = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/openclaw.json"
GATEWAY_URL = "http://mcp-gateway.ai.svc.cluster.local:3000"
PYTHON = "docker.io/library/python:3.13-alpine"

# The namespaces whose logs and metrics infra never reads (control 40), as
# the read bindings of infra leave them out.
HIDDEN = {"agents-household", "agents-finance", "agents-main", "ai"}
# The labels that carry the namespace of a pod: on Loki the one label of
# the log agent, on Prometheus also those of the exporters.
LOKI_LABELS = ["namespace"]
PROMETHEUS_LABELS = ["namespace", "exported_namespace", "pod_namespace"]
# The flags of section 4.2.8, and the usage report off.
# The tools of the dump that infra does not get: those the enforced
# matchers do not cover, those of apps that this Grafana does not run, the
# docs (the internet), and user_info.
LEFT_OUT = {"analyze_loki_labels", "suggest_loki_alloy_label_config", "list_prometheus_metric_metadata",
            "get_alert_group", "list_alert_groups", "get_current_oncall_users", "get_oncall_shift",
            "list_oncall_schedules", "list_oncall_teams", "list_oncall_users", "get_incident", "list_incidents",
            "list_incident_custom_fields", "get_assertions", "list_pyroscope_label_names",
            "list_pyroscope_label_values", "list_pyroscope_profile_types", "query_pyroscope",
            "list_provisioning_repositories", "validate_provisioning_file", "get_plugin",
            "search_plugin_information", "get_doc", "search_docs", "user_info"}
FLAGS = ["--disable-write", "--disable-api", "--disable-rendering", "--disable-dsquery",
         "--disable-snapshot", "--disable-tempo", "--usage-stats=disabled"]


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def container(deploy: dict) -> dict:
    (c,) = deploy["spec"]["template"]["spec"]["containers"]
    return c


def load() -> dict:
    (deploy,) = [d for d in docs(SERVER / "app/deployment.yaml") if d["kind"] == "Deployment"]
    return {"deploy": deploy}


def args(h) -> list[str]:
    return container(h["deploy"])["args"]


def matchers(h, flag: str) -> dict[str, str]:
    """The matchers of one enforced flag, as label: (op, regex)."""
    (value,) = [a.split("=", 1)[1] for a in args(h) if a.startswith(flag + "=")]
    found = {}
    for m in re.finditer(r'\s*([a-z_]+)\s*(=~|!~|!=|=)\s*"((?:[^"\\]|\\.)*)"\s*(,|$)', value):
        assert m.group(1) not in found, m.group(1)
        found[m.group(1)] = (m.group(2), m.group(3))
    assert ",".join(f'{k}{op}"{v}"' for k, (op, v) in found.items()) == value.replace(" ", ""), value
    return found


def the_flags_of_the_design_are_on(h):
    a = args(h)
    for flag in FLAGS:
        assert flag in a, flag
    # No flag that brings back a tool that writes or goes around the
    # matchers.
    for bad in ("--enable-write-tools", "--enable-query", "--enabled-tools", "--loki-label-enumeration-fallback",
                "--include-args-in-spans"):
        assert not [x for x in a if x.startswith(bad)], bad
    assert container(h["deploy"])["command"] == ["/app/mcp-grafana"]
    assert "--transport=streamable-http" in a


def _hides_each_namespace(found: dict, labels: list[str]):
    assert set(found) == set(labels), found
    for label in labels:
        op, regex = found[label]
        assert op == "!~", (label, op)
        assert set(regex.split("|")) == HIDDEN, (label, regex)


def loki_hides_the_four_namespaces(h):
    _hides_each_namespace(matchers(h, "--loki-enforced-matchers"), LOKI_LABELS)


def prometheus_hides_the_four_namespaces(h):
    _hides_each_namespace(matchers(h, "--prometheus-enforced-matchers"), PROMETHEUS_LABELS)


def reads_grafana_with_its_own_token_only(h):
    c = container(h["deploy"])
    env = {e["name"]: e for e in c["env"]}
    assert set(env) == {"GRAFANA_URL", "GRAFANA_SERVICE_ACCOUNT_TOKEN"}
    assert env["GRAFANA_URL"]["value"] == "http://grafana.monitoring.svc.cluster.local"
    assert env["GRAFANA_SERVICE_ACCOUNT_TOKEN"]["valueFrom"] == {
        "secretKeyRef": {"name": "grafana-mcp", "key": "GRAFANA_SERVICE_ACCOUNT_TOKEN"}}
    assert "envFrom" not in c
    pod = h["deploy"]["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False


CHECKS = [the_flags_of_the_design_are_on, loki_hides_the_four_namespaces, prometheus_hides_the_four_namespaces,
          reads_grafana_with_its_own_token_only]


@pytest.mark.parametrize("check", CHECKS, ids=[c.__name__ for c in CHECKS])
def test_the_check_holds_in_git(check):
    check(load())


def _drop(flag):
    def change(h):
        args(h).remove(flag)
    return change


def _add(flag):
    def change(h):
        args(h).append(flag)
    return change


def _set_matcher(flag, value):
    def change(h):
        a = args(h)
        (i,) = [n for n, x in enumerate(a) if x.startswith(flag + "=")]
        a[i] = f"{flag}={value}"
    return change


def _env(name, value):
    def change(h):
        container(h["deploy"])["env"].append({"name": name, "value": value})
    return change


ALL = "agents-household|agents-finance|agents-main|ai"
BREAKS = [
    *[(f"no {f}", the_flags_of_the_design_are_on, _drop(f)) for f in FLAGS],
    ("a write tool kept", the_flags_of_the_design_are_on, _add("--enable-write-tools=update_dashboard")),
    ("the raw SQL kept", the_flags_of_the_design_are_on, _add("--enable-query")),
    ("a category list", the_flags_of_the_design_are_on, _add("--enabled-tools=search,api")),
    ("label names unscoped", the_flags_of_the_design_are_on, _add("--loki-label-enumeration-fallback=unfiltered")),
    ("the SSE entrypoint", the_flags_of_the_design_are_on,
     lambda h: container(h["deploy"]).__setitem__("command", None)),
    ("loki without finance", loki_hides_the_four_namespaces,
     _set_matcher("--loki-enforced-matchers", 'namespace!~"agents-household|agents-main|ai"')),
    ("loki as an allow list", loki_hides_the_four_namespaces,
     _set_matcher("--loki-enforced-matchers", f'namespace=~"{ALL}"')),
    ("loki off", loki_hides_the_four_namespaces, _set_matcher("--loki-enforced-matchers", "")),
    ("loki a prefix only", loki_hides_the_four_namespaces,
     _set_matcher("--loki-enforced-matchers", 'namespace!~"agents-.*|ai"')),
    ("prometheus without pod_namespace", prometheus_hides_the_four_namespaces,
     _set_matcher("--prometheus-enforced-matchers", f'namespace!~"{ALL}",exported_namespace!~"{ALL}"')),
    ("prometheus without ai", prometheus_hides_the_four_namespaces,
     _set_matcher("--prometheus-enforced-matchers",
                  'namespace!~"agents-household|agents-finance|agents-main",'
                  f'exported_namespace!~"{ALL}",pod_namespace!~"{ALL}"')),
    ("prometheus one label twice", prometheus_hides_the_four_namespaces,
     _set_matcher("--prometheus-enforced-matchers",
                  f'namespace!~"{ALL}",namespace!~"x",exported_namespace!~"{ALL}",pod_namespace!~"{ALL}"')),
    ("a second credential", reads_grafana_with_its_own_token_only, _env("GRAFANA_PASSWORD", "x")),
    ("another Grafana", reads_grafana_with_its_own_token_only,
     lambda h: container(h["deploy"])["env"].__setitem__(0, {"name": "GRAFANA_URL", "value": "http://grafana.example"})),
    ("a token of the API server", reads_grafana_with_its_own_token_only,
     lambda h: h["deploy"]["spec"]["template"]["spec"].__setitem__("automountServiceAccountToken", True)),
]


@pytest.mark.parametrize(("name", "check", "change"), BREAKS, ids=[b[0] for b in BREAKS])
def test_a_planted_break_fails_its_check(name, check, change):
    h = copy.deepcopy(load())
    change(h)
    with pytest.raises((AssertionError, ValueError)):
        check(h)


def test_each_check_has_a_planted_break():
    assert {b[1] for b in BREAKS} == set(CHECKS)


# The container test

# A stand-in Grafana: it keeps each request (method, path with its query,
# body) and answers as a Grafana with one Prometheus and one Loki
# datasource and no data.
GRAFANA = r'''
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
SOURCES = {"prom": "prometheus", "loki": "loki"}
class H(BaseHTTPRequestHandler):
    def answer(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def handle_one(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode(errors="replace") if n else ""
        with open("/rec/grafana.jsonl", "a") as f:
            f.write(json.dumps({"method": self.command, "path": self.path, "body": body}) + "\n")
        path = self.path.split("?")[0]
        for uid, kind in SOURCES.items():
            if path in ("/api/datasources/uid/" + uid, "/api/datasources/uid/" + uid + "/"):
                return self.answer({"id": 1, "uid": uid, "name": uid, "type": kind, "access": "proxy",
                                    "url": "http://" + uid, "jsonData": {}})
        if path == "/api/datasources":
            return self.answer([{"id": i, "uid": u, "name": u, "type": k} for i, (u, k) in enumerate(SOURCES.items())])
        if "/loki/" in path:
            return self.answer({"status": "success", "data": {"resultType": "streams", "result": []}})
        return self.answer({"status": "success", "data": {"resultType": "vector", "result": []}})
    do_GET = do_POST = handle_one
    def log_message(self, *a):
        pass
ThreadingHTTPServer(("0.0.0.0", 3000), H).serve_forever()
'''

# A client of the server: the tool list, then the calls.
CLIENT = r'''
import json, sys, urllib.request, urllib.error
url, calls = sys.argv[1], json.loads(sys.argv[2])
session = {}
def post(method, params, id=1):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "Host": "grafana-mcp.agents-infra.svc.cluster.local", **session}
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if id is not None:
        body["id"] = id
    r = urllib.request.Request(url, method="POST", headers=h, data=json.dumps(body).encode())
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            status, raw = resp.status, resp.read().decode()
            if resp.headers.get("Mcp-Session-Id"):
                session["Mcp-Session-Id"] = resp.headers["Mcp-Session-Id"]
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode(errors="replace")
    ev = [l[5:].strip() for l in raw.splitlines() if l.startswith("data:")]
    try:
        return status, json.loads(ev[-1] if ev else raw)
    except ValueError:
        return status, raw[:300]
post("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"}})
post("notifications/initialized", {}, id=None)
out = {}
status, body = post("tools/list", {})
out["tools"] = body["result"]["tools"] if status == 200 and isinstance(body, dict) and "result" in body else [status, body]
for name, a in calls:
    status, body = post("tools/call", {"name": name, "arguments": a})
    out[name] = [status, body]
print(json.dumps(out))
'''

# The calls whose queries must reach Grafana with the matchers: a plain
# query, and one that asks for a hidden namespace.
CALLS = [
    ["query_prometheus", {"datasourceUid": "prom", "expr": 'sum(up{job="node"})', "endTime": "now",
                          "queryType": "instant"}],
    ["query_prometheus", {"datasourceUid": "prom", "expr": 'up{namespace="agents-household"}', "endTime": "now",
                          "queryType": "instant"}],
    ["query_loki_logs", {"datasourceUid": "loki", "logql": '{app="vector"} |= "x"'}],
    ["query_loki_logs", {"datasourceUid": "loki", "logql": '{namespace="agents-finance"}'}],
]


@pytest.fixture(scope="module")
def lab():
    tool = docker()
    work = scratch()
    (work / "rec").mkdir(mode=0o777)
    (work / "rec").chmod(0o777)
    (work / "grafana.py").write_text(GRAFANA)
    (work / "grafana.py").chmod(0o644)
    h = load()
    c = container(h["deploy"])
    tag = uuid.uuid4().hex[:8]
    net = f"grafmcp-net-{tag}"
    names = {"grafana": f"grafmcp-grafana-{tag}", "server": f"grafmcp-server-{tag}"}
    try:
        run([tool, "network", "create", "--internal", net])
        run([tool, "run", "-d", "--name", names["grafana"], "--network", net,
             "--network-alias", "grafana.monitoring.svc.cluster.local",
             "-v", f"{work}/grafana.py:/grafana.py:ro", "-v", f"{work}/rec:/rec",
             PYTHON, "python3", "-I", "/grafana.py"])
        env = []
        for e in c["env"]:
            value = e.get("value", "test-token-not-real")
            if e["name"] == "GRAFANA_URL":
                value += ":3000"
            env += ["-e", f"{e['name']}={value}"]
        run([tool, "run", "-d", "--name", names["server"], "--network", net,
             "--network-alias", "grafana-mcp.agents-infra.svc.cluster.local",
             "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--user", "1000",
             "--memory", c["resources"]["limits"]["memory"].replace("Mi", "m"),
             *env, "--entrypoint", c["command"][0], c["image"],
             *c["args"]])
        lab = {"tool": tool, "work": work, "net": net, "names": names}
        for _ in range(60):
            r = subprocess.run([tool, "run", "--rm", "--network", net, PYTHON, "python3", "-I", "-c",
                                ("import urllib.request; urllib.request.urlopen("
                                "'http://grafana-mcp.agents-infra.svc.cluster.local:8081/healthz', timeout=3)")],
                               capture_output=True, text=True, check=False)
            if r.returncode == 0:
                break
            time.sleep(1)
        else:
            logs = subprocess.run([tool, "logs", names["server"]], capture_output=True, text=True, check=False)
            pytest.fail("the server is not ready: " + (logs.stdout + logs.stderr)[-4000:])
        out = run([tool, "run", "--rm", "--network", net, PYTHON, "python3", "-I", "-c", CLIENT,
                   "http://grafana-mcp.agents-infra.svc.cluster.local:8080/mcp", json.dumps(CALLS)])
        lab["out"] = json.loads(out.strip().splitlines()[-1])
        stats = run([tool, "stats", "--no-stream", "--format", "{{.MemUsage}}", names["server"]])
        lab["memory"] = stats.strip()
        logs = subprocess.run([tool, "logs", names["server"]], capture_output=True, text=True, check=False)
        lab["logs"] = logs.stdout + logs.stderr
        rec = work / "rec" / "grafana.jsonl"
        lab["grafana"] = [json.loads(x) for x in rec.read_text().splitlines()] if rec.exists() else []
        yield lab
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def test_the_tool_list_is_the_dump_of_git(lab):
    tools = lab["out"]["tools"]
    assert isinstance(tools, list) and tools and isinstance(tools[0], dict), tools
    got = {"image": container(load()["deploy"])["image"], "args": container(load()["deploy"])["args"],
           "tools": sorted(tools, key=lambda t: t["name"])}
    if not DUMP.exists():
        pytest.fail("no dump in git; the dump of the pinned image is:\n" + json.dumps(got, indent=1, sort_keys=True))
    assert json.loads(DUMP.read_text()) == got


def test_each_query_reaches_grafana_with_the_matchers(lab):
    """Each query of CALLS reaches Grafana (/api/ds/query) with each matcher
    of its kind, the one that asks for a hidden namespace too."""
    print("memory of the server after the calls:", lab["memory"])
    queries = [q for r in lab["grafana"] if r["path"].split("?")[0] == "/api/ds/query"
               for q in json.loads(r["body"])["queries"]]
    assert [q["datasource"]["type"] for q in queries] == ["prometheus", "prometheus", "loki", "loki"], (
        lab["grafana"], lab["logs"][-3000:])
    for q in queries:
        labels = PROMETHEUS_LABELS if q["datasource"]["type"] == "prometheus" else LOKI_LABELS
        for label in labels:
            assert f'{label}!~"{ALL}"' in q["expr"], (label, q["expr"])
    # No other path that could carry a query: the datasource proxy is off.
    assert not [r for r in lab["grafana"] if "/proxy/" in r["path"]], lab["grafana"]


def test_the_server_logs_no_bypass_warning(lab):
    assert "enforcement can be bypassed" not in lab["logs"], lab["logs"][-3000:]
    assert lab["logs"]


# The route and the agent config, against the dump of git.

def dump() -> dict:
    return json.loads(DUMP.read_text())


def route(name: str) -> dict:
    (r,) = [r for r in yaml.safe_load(GATEWAY_CONFIG.read_text())["routes"] if r["name"] == name]
    return r


def rule_tools(r: dict) -> list[str]:
    (rule,) = r["policies"]["mcpAuthorization"]["rules"]
    m = re.search(r"mcp\.tool\.name in \[(.*?)\]", rule["allow"], re.DOTALL)
    return [n.strip().strip('"') for n in m.group(1).split(",") if n.strip()]


def kept() -> list[str]:
    return sorted({t["name"] for t in dump()["tools"]} - LEFT_OUT)


def test_the_dump_is_of_the_pod_of_git_and_lists_reads_only():
    c = container(load()["deploy"])
    d = dump()
    assert (d["image"], d["args"]) == (c["image"], c["args"])
    for t in d["tools"]:
        assert t["annotations"]["readOnlyHint"] is True and t["annotations"].get("destructiveHint") is not True, t["name"]
    assert LEFT_OUT <= {t["name"] for t in d["tools"]}


def test_the_route_names_the_kept_tools_and_takes_the_keys_of_infra_only():
    r = route("infra-grafana")
    assert rule_tools(r) == kept()
    allow = r["policies"]["mcpAuthorization"]["rules"][0]["allow"]
    assert 'apiKey.client == "infra" ||' in allow
    assert '(apiKey.client == "infra-probe" && mcp.methodName == "tools/list")' in allow
    keys = r["policies"]["apiKey"]
    assert keys["mode"] == "strict"
    # The keys of infra and of its probe, as on the other read routes.
    theirs = route("infra-terraform")["policies"]["apiKey"]["keys"]
    assert [k["keyHash"] for k in keys["keys"]] == [k["keyHash"] for k in theirs]
    assert [k["metadata"] for k in keys["keys"]] == [
        {"client": "infra", "route": "infra-grafana"}, {"client": "infra-probe", "route": "infra-grafana"}]
    assert r["policies"]["transformations"] == route("infra-terraform")["policies"]["transformations"]
    (backend,) = r["backends"]
    assert backend["mcp"]["failureMode"] == "failClosed"
    (target,) = backend["mcp"]["targets"]
    assert target["mcp"]["host"] == "http://grafana-mcp.agents-infra.svc.cluster.local:8080/mcp"
    assert "backendAuth" not in json.dumps(r)


def test_the_server_answers_the_host_that_the_gateway_sends():
    """The gateway sends the host name of its target without the port
    (docs/apps/playwright-mcp.md), and the server matches the whole Host, so
    its one allowed Host is that name."""
    from urllib.parse import urlparse
    (target,) = route("infra-grafana")["backends"][0]["mcp"]["targets"]
    allowed = [a.split("=", 1)[1] for a in container(load()["deploy"])["args"]
               if a.startswith("--allowed-hosts=")]
    assert allowed == [urlparse(target["mcp"]["host"]).hostname]


def test_the_infra_agent_asks_for_the_kept_tools_only():
    c = json.loads(AGENT_CONFIG.read_text())
    server = c["mcp"]["servers"]["grafana"]
    assert server["url"] == f"{GATEWAY_URL}/infra-grafana/mcp"
    assert server["headers"] == {"Authorization": "Bearer ${MCP_KEY_INFRA}"}
    assert server["toolFilter"] == {"include": kept()}
    want = [f"grafana__{n}" for n in kept()]
    for names in (c["tools"]["sandbox"]["tools"]["alsoAllow"], c["agents"]["entries"]["infra"]["tools"]["alsoAllow"]):
        assert [n for n in names if n.startswith("grafana")] == want
