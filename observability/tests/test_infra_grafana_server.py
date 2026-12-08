"""The Grafana server of infra (Design Doc of effort 0007 in tnwks-coe,
section 4.2.8, and control 40): mcp-grafana, read only, behind the central
MCP gateway on the route infra-grafana.

- The flags of the design are on: no write tool, no raw API, no panel
  image, no datasource source of render_grafana_app, no snapshot, and no
  usage report. Tempo is on: infra reads every trace, the hidden
  namespaces with them (owner decision 2026-12-08); no matcher covers a
  trace.
- The Loki and Prometheus matchers leave out agents-household,
  agents-finance and agents-main, on each label that names the namespace
  of a pod. They do not leave out ai: infra reads it (owner decision
  2026-12-04).
- The container test (CI, Docker) runs the pinned image with the args of
  git before a stand-in Grafana that keeps each request: the tool list is
  the dump in git (kubernetes/apps/ai/mcp-gateway/tools/grafana.json), and
  each Prometheus and Loki query that reaches Grafana carries the matchers.
  It also reads the memory of the server after the calls.
- The probe of infra counts, on the route, the Prometheus series and the
  Loki lines of each hidden namespace (platform_checks.py, HIDDEN_ROUTE).
  The guard of the route lets its key send those counts and nothing else;
  the keys of the agent pass. Static tests hold the guard, the env of the
  probe and its queries to the matchers. In CI, the probe script runs
  against the pinned gateway with the config of git, the server and the
  stand-in Grafana: each count reaches Grafana with the matchers and reads
  empty, and each other call of the probe key is refused and reaches
  nothing.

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

# The namespaces whose logs and metrics infra never reads (control 40). ai
# is not one of them: infra reads all of the infrastructure, ai with it
# (owner decision 2026-12-04, infra/read-access/app/ai-read.yaml).
HIDDEN = {"agents-household", "agents-finance", "agents-main"}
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
         "--disable-snapshot", "--usage-stats=disabled"]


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


def loki_hides_the_hidden_namespaces(h):
    _hides_each_namespace(matchers(h, "--loki-enforced-matchers"), LOKI_LABELS)


def prometheus_hides_the_hidden_namespaces(h):
    _hides_each_namespace(matchers(h, "--prometheus-enforced-matchers"), PROMETHEUS_LABELS)


def reads_grafana_with_its_own_token_only(h):
    c = container(h["deploy"])
    env = {e["name"]: e for e in c["env"]}
    assert set(env) == {"GRAFANA_URL", "GRAFANA_ORG_ID", "GRAFANA_SERVICE_ACCOUNT_TOKEN"}
    assert env["GRAFANA_URL"]["value"] == "http://grafana.monitoring.svc.cluster.local"
    assert env["GRAFANA_ORG_ID"] == {"name": "GRAFANA_ORG_ID", "value": "1"}
    assert env["GRAFANA_SERVICE_ACCOUNT_TOKEN"]["valueFrom"] == {
        "secretKeyRef": {"name": "grafana-mcp", "key": "GRAFANA_SERVICE_ACCOUNT_TOKEN"}}
    assert "envFrom" not in c
    pod = h["deploy"]["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False


CHECKS = [the_flags_of_the_design_are_on, loki_hides_the_hidden_namespaces, prometheus_hides_the_hidden_namespaces,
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


ALL = "agents-household|agents-finance|agents-main"
BREAKS = [
    *[(f"no {f}", the_flags_of_the_design_are_on, _drop(f)) for f in FLAGS],
    ("a write tool kept", the_flags_of_the_design_are_on, _add("--enable-write-tools=update_dashboard")),
    ("the raw SQL kept", the_flags_of_the_design_are_on, _add("--enable-query")),
    ("a category list", the_flags_of_the_design_are_on, _add("--enabled-tools=search,api")),
    ("label names unscoped", the_flags_of_the_design_are_on, _add("--loki-label-enumeration-fallback=unfiltered")),
    ("the SSE entrypoint", the_flags_of_the_design_are_on,
     lambda h: container(h["deploy"]).__setitem__("command", None)),
    ("loki without finance", loki_hides_the_hidden_namespaces,
     _set_matcher("--loki-enforced-matchers", 'namespace!~"agents-household|agents-main"')),
    ("loki as an allow list", loki_hides_the_hidden_namespaces,
     _set_matcher("--loki-enforced-matchers", f'namespace=~"{ALL}"')),
    ("loki off", loki_hides_the_hidden_namespaces, _set_matcher("--loki-enforced-matchers", "")),
    ("loki a prefix only", loki_hides_the_hidden_namespaces,
     _set_matcher("--loki-enforced-matchers", 'namespace!~"agents-.*"')),
    ("prometheus without pod_namespace", prometheus_hides_the_hidden_namespaces,
     _set_matcher("--prometheus-enforced-matchers", f'namespace!~"{ALL}",exported_namespace!~"{ALL}"')),
    ("prometheus without main", prometheus_hides_the_hidden_namespaces,
     _set_matcher("--prometheus-enforced-matchers",
                  'namespace!~"agents-household|agents-finance",'
                  f'exported_namespace!~"{ALL}",pod_namespace!~"{ALL}"')),
    ("prometheus one label twice", prometheus_hides_the_hidden_namespaces,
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
SOURCES = {"prom": "prometheus", "prometheus-global": "prometheus", "loki": "loki"}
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
        if path == "/api/ds/query":
            # The answer of Grafana's query service with no data: the
            # result of each query, with no frame.
            refs = [q.get("refId", "A") for q in json.loads(body or "{}").get("queries", [])] or ["A"]
            return self.answer({"results": {r: {"status": 200, "frames": []} for r in refs}})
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
    proxied_reads_carry_the_matchers(lab["grafana"])


# On an empty Loki result, mcp-grafana 2.4.0 asks Loki for the index stats of
# the query, for its hint, through the datasource proxy. That is the one
# read through the proxy, and it carries the matchers too.
LOKI_STATS = "/api/datasources/proxy/uid/loki/loki/api/v1/index/stats"


def proxied_reads_carry_the_matchers(records: list[dict]) -> None:
    from urllib.parse import parse_qs, urlsplit
    for r in records:
        if "/proxy/" not in r["path"]:
            continue
        url = urlsplit(r["path"])
        assert (r["method"], url.path) == ("GET", LOKI_STATS), r
        (query,) = parse_qs(url.query)["query"]
        for label in LOKI_LABELS:
            assert f'{label}!~"{ALL}"' in query, (label, query)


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
    allow = " ".join(r["policies"]["mcpAuthorization"]["rules"][0]["allow"].split())
    # The probe may list, and call the two queries of its counts (the guard
    # holds their arguments).
    assert allow.endswith('] && ( apiKey.client == "infra" || '
                          '(apiKey.client == "infra-probe" && mcp.methodName == "tools/list") || '
                          '(apiKey.client == "infra-probe" && '
                          '(mcp.tool.name == "query_prometheus" || mcp.tool.name == "query_loki_logs")) )'), allow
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


# The counts of the probe (platform_checks.py, HIDDEN_ROUTE): the guard of
# the route, the env of the probe and its queries.

CHECKS_SCRIPT = ROOT / "kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py"
INFRA_PROBE = ROOT / "kubernetes/apps/ai/agents/infra/checks/app/mcp-gateway-probe.yaml"
GRAFANA_HELM = ROOT / "kubernetes/apps/monitoring/grafana/app/helmrelease.yaml"
REJECT = "infra-grafana: the counts of the probe only"


def probe_cron() -> dict:
    return next(d for d in yaml.safe_load_all(INFRA_PROBE.read_text()) if d and d["kind"] == "CronJob")


def probe_env() -> dict:
    (c,) = probe_cron()["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    return {e["name"]: e.get("value") for e in c["env"]}


def checks_module(env: dict):
    """The probe script with the env of the probe of infra."""
    import importlib.util
    import os
    saved = dict(os.environ)
    os.environ.update({"OWN_NAMESPACE": "agents-infra", "TRUST_DOMAIN_NAMESPACES": "agents-infra",
                       **{k: v for k, v in env.items() if v is not None}})
    try:
        spec = importlib.util.spec_from_file_location(f"platform_checks_{uuid.uuid4().hex}", CHECKS_SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        os.environ.clear()
        os.environ.update(saved)
    return module


def guard() -> dict:
    (processor,) = route("infra-grafana")["policies"]["mcpGuardrails"]["processors"]
    return processor


def guard_regexes() -> dict[str, str]:
    """The two query regexes of the guard, as RE2 reads them (CEL unescapes
    the doubled backslash)."""
    found = dict(re.findall(r"a\.(expr|logql)\.matches\('(.*?)'\)", guard()["condition"]))
    return {k: v.replace("\\\\", "\\") for k, v in found.items()}


def test_the_guard_admits_the_counts_of_the_probe_key_only():
    g = guard()
    assert g["kind"] == "expression"
    assert g["methods"] == {"tools/call": "request"}
    assert g["reject"] == REJECT
    cond = " ".join(g["condition"].split())
    # The keys of the agent pass the guard; only the probe key is held.
    assert cond.startswith("apiKey.client == 'infra-probe' && !(has(mcp.params.arguments) && "
                           "mcp.params.arguments.with(a, ")
    assert "(mcp.params.name == 'query_prometheus' && size(a) == 4 && a.datasourceUid == 'prometheus-global' && " \
           "a.queryType == 'instant' && a.endTime == 'now' && a.expr.matches(" in cond
    assert "(mcp.params.name == 'query_loki_logs' && size(a) == 3 && a.datasourceUid == 'loki' && " \
           "a.queryType == 'instant' && a.logql.matches(" in cond
    assert cond.count("mcp.params.name ==") == 2


def test_the_guard_names_each_hidden_namespace_and_label_of_the_matchers():
    h = load()
    hidden_prom = {k: v for k, v in matchers(h, "--prometheus-enforced-matchers").items()}
    hidden_loki = {k: v for k, v in matchers(h, "--loki-enforced-matchers").items()}
    rx = guard_regexes()
    names = "|".join(sorted(HIDDEN, key=lambda n: ["agents-household", "agents-finance", "agents-main"].index(n)))
    assert set(hidden_prom) == set(PROMETHEUS_LABELS) and set(hidden_loki) == set(LOKI_LABELS)
    assert rx["expr"] == r'^count\(\{(' + "|".join(PROMETHEUS_LABELS) + r')="(' + names + r')"\}\)$'
    assert rx["logql"] == r'^sum\(count_over_time\(\{namespace="(' + names + r')"\}\[1h\]\)\)$'


def test_the_probe_counts_each_hidden_namespace_on_the_route_of_git():
    env = probe_env()
    assert env["HIDDEN_ROUTE"] == f"infra-grafana={GATEWAY_URL}/infra-grafana/mcp"
    assert set(env["HIDDEN_NAMESPACES"].split(",")) == HIDDEN
    # The Prometheus of both sites (Thanos) and Loki, by their UIDs in the
    # datasources of Grafana.
    helm = GRAFANA_HELM.read_text()
    assert re.search(r"uid: prometheus-global\n\s+type: prometheus\n\s+url: http://thanos-query\.", helm)
    assert re.search(r"type: loki\n\s+uid: loki\n", helm)
    assert (env["HIDDEN_PROMETHEUS"], env["HIDDEN_LOKI"]) == ("prometheus-global", "loki")
    checks = checks_module(env)
    assert list(checks.PROMETHEUS_LABELS) == PROMETHEUS_LABELS
    counts = checks.hidden_counts()
    assert len(counts) == len(HIDDEN) * (len(PROMETHEUS_LABELS) + 1)
    rx = guard_regexes()
    for _row, name, arguments in counts:
        if name == "query_prometheus":
            assert sorted(arguments) == ["datasourceUid", "endTime", "expr", "queryType"]
            assert (arguments["datasourceUid"], arguments["queryType"], arguments["endTime"]) == (
                "prometheus-global", "instant", "now")
            assert re.fullmatch(rx["expr"], arguments["expr"]), arguments
        else:
            assert name == "query_loki_logs"
            assert sorted(arguments) == ["datasourceUid", "logql", "queryType"]
            assert (arguments["datasourceUid"], arguments["queryType"]) == ("loki", "instant")
            assert re.fullmatch(rx["logql"], arguments["logql"]), arguments
    # The count that the guard must refuse is not one of them.
    name, arguments = checks.OFF_GUARD_COUNT
    assert not re.fullmatch(rx["expr"], arguments["expr"])


# The answers of mcp-grafana 2.4.0 (tools/prometheus.go, QueryPrometheusResult;
# tools/loki.go, QueryLokiLogsResult): a JSON text with "data".
def answer(data, error=False, text=None) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "result": {"content": [
        {"type": "text", "text": text if text is not None else json.dumps({"data": data, "hints": {"x": 1}})}],
        "isError": error}}


@pytest.mark.parametrize(("status", "body", "got"), [
    (200, answer([]), "empty"),
    (200, answer(None), "empty"),
    (200, answer(None, text='{"hints": {}}'), "other: an answer that is not a count"),
    (200, answer([{"metric": {}, "value": [1764579600, "0"]}]), "empty"),
    (200, answer([{"labels": {}, "value": 0.0}]), "empty"),
    (200, answer([{"metric": {}, "value": [1764579600, "12"]}]), "counted: 1 above zero"),
    (200, answer([{"labels": {}, "value": 3.0}]), "counted: 1 above zero"),
    # A log line is not a count.
    (200, answer([{"labels": {"namespace": "x"}, "line": "a line"}]), "other: an answer that is not a count"),
    (200, answer(None, error=True, text=REJECT), "refused: guard"),
    (200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32603, "message": "guardrail check failed"}},
     "refused: guard"),
    (200, answer(None, error=True, text="the server failed"), "other: an error of the server"),
    (400, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "unknown resource"}}, "refused: gateway"),
    (401, "", "refused: HTTP 401"),
])
def test_a_count_reads_empty_only_on_no_sample_or_zeros_and_never_returns_a_value(status, body, got):
    checks = checks_module(probe_env())
    checks.mcp_request = lambda key, method, params, extra=None, url="": (status, body)
    out = checks.counted("probe", "query_prometheus", {}, f"{GATEWAY_URL}/infra-grafana/mcp")
    assert out == got
    assert "a line" not in out and "namespace" not in out


def test_the_probe_reports_each_count_and_the_refused_one():
    env = probe_env()
    checks = checks_module(env)
    seen = []

    def fake(key, name, arguments, url):
        seen.append((name, arguments))
        return "refused: guard" if arguments["expr" if name == "query_prometheus" else "logql"] == "count(up)" \
            else "empty"
    checks.counted = fake
    rows = []
    checks.report = lambda check, target, expected, got, exact=False: rows.append((target, expected, got, exact))
    checks.hidden("mcp-gateway", "probe")
    assert len(rows) == len(HIDDEN) * 4 + 1
    assert all(r[1] == r[2] and r[3] for r in rows), rows
    assert rows[-1][0] == "infra-grafana: probe key: a count that is not the probe's (count(up))"
    assert seen[-1][1]["datasourceUid"] == "prometheus-global"
    rows.clear()
    checks.hidden("mcp-gateway", checks.PENDING)
    assert [r[2] for r in rows] == [checks.SKIPPED]


def test_the_call_off_the_rule_on_the_hidden_route_expects_the_guard():
    """The gateway sends the calls of the probe key on HIDDEN_ROUTE on (its
    counts), so the call of a tool of the rule there is refused by the guard
    of the route; on the other read routes the gateway refuses it."""
    env = probe_env()
    checks = checks_module(env)
    hidden_route = checks.HIDDEN_ROUTE.split("=", 1)[0]
    assert hidden_route in [route for route, _ in checks.READ_ROUTES]
    seen = []
    checks.rule_tools = lambda route: ["a_tool"]
    checks.listed = lambda key, url: "refused: HTTP 401"
    checks.listed_names = lambda key, url: ["a_tool"]
    checks.counted = lambda key, name, arguments, url: seen.append(("guard", url)) or "refused: guard"
    checks.called = lambda key, name, arguments, extra=None, url="": seen.append(("gateway", url)) \
        or "refused: gateway"
    rows = []
    checks.report = lambda check, target, expected, got, exact=False: rows.append((target, expected, got))
    for route, url in checks.READ_ROUTES:
        checks.list_only("mcp-gateway", "probe", route, url)
    calls = {r[0].split(":")[0]: r[1] for r in rows if r[0].endswith("not the probe's")}
    assert calls == {route: "refused: guard" if route == hidden_route else "refused: gateway"
                     for route, _ in checks.READ_ROUTES}
    assert all(r[1] == r[2] for r in rows), rows
    assert [s for s in seen if s[0] == "guard"] == [("guard", checks.HIDDEN_ROUTE.split("=", 1)[1])]


# In CI only (Docker): the probe script against the gateway, the server and
# the stand-in Grafana.

GW_CLIENT = r"""
import json, sys, urllib.request, urllib.error
url, key, cases = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
out = {}
for name, (method, params) in cases.items():
    req = urllib.request.Request(url, method="POST",
                                 data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                                                  "params": params}).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, raw = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode(errors="replace")
    ev = [x[5:].strip() for x in raw.splitlines() if x.startswith("data:")]
    try:
        out[name] = [status, json.loads(ev[-1] if ev else raw)]
    except ValueError:
        out[name] = [status, raw[:500]]
print(json.dumps(out))
"""


def prom(expr, **over) -> dict:
    a = {"datasourceUid": "prometheus-global", "expr": expr, "queryType": "instant", "endTime": "now"}
    a.update(over)
    return {k: v for k, v in a.items() if v is not None}


def loki(logql, **over) -> dict:
    a = {"datasourceUid": "loki", "logql": logql, "queryType": "instant"}
    a.update(over)
    return {k: v for k, v in a.items() if v is not None}


FINANCE_COUNT = 'count({namespace="agents-finance"})'
FINANCE_LINES = 'sum(count_over_time({namespace="agents-finance"}[1h]))'
# Each call of the probe key that is not one of its counts.
PROBE_REFUSED = {
    "rows-of-a-hidden-namespace": ["query_prometheus", prom('{namespace="agents-finance"}')],
    "a-range": ["query_prometheus", prom(FINANCE_COUNT, queryType="range", startTime="now-1h", stepSeconds=60)],
    "an-extra-argument": ["query_prometheus", prom(FINANCE_COUNT, projectName="x")],
    "another-datasource": ["query_prometheus", prom(FINANCE_COUNT, datasourceUid="prom")],
    "a-namespace-that-is-not-hidden": ["query_prometheus", prom('count({namespace="monitoring"})')],
    "a-regex": ["query_prometheus", prom('count({namespace=~"agents-.*"})')],
    "more-after-the-count": ["query_prometheus", prom(FINANCE_COUNT + " or vector(1)")],
    "another-label": ["query_prometheus", prom('count({job="agents-finance"})')],
    "log-lines": ["query_loki_logs", loki('{namespace="agents-finance"}')],
    "a-limit": ["query_loki_logs", loki(FINANCE_LINES, limit=5)],
    "a-day": ["query_loki_logs", loki('sum(count_over_time({namespace="agents-finance"}[24h]))')],
    "a-range-of-lines": ["query_loki_logs", loki(FINANCE_LINES, queryType="range")],
    "no-arguments": ["query_prometheus", None],
    "another-tool": ["list_datasources", {}],
    "loki-stats": ["query_loki_stats", {"datasourceUid": "loki", "logql": '{namespace="agents-finance"}'}],
}
# The agent's key passes the guard with a query of its own.
INFRA_PASSES = {
    "a-plain-query": ["query_prometheus", {"datasourceUid": "prom", "expr": 'sum(up{job="node"})',
                                           "endTime": "now", "queryType": "instant"}],
    "log-lines": ["query_loki_logs", {"datasourceUid": "loki", "logql": '{app="vector"} |= "x"'}],
}


def tools_call(name, arguments) -> list:
    params = {"name": name} if arguments is None else {"name": name, "arguments": arguments}
    return ["tools/call", params]


@pytest.fixture(scope="module")
def probe_lab():
    tool = docker()
    from test_mcp_gateway import client_hashes, gateway_image
    work = scratch()
    (work / "rec").mkdir(mode=0o777)
    (work / "rec").chmod(0o777)
    for name, text in (("grafana.py", GRAFANA), ("client.py", GW_CLIENT)):
        (work / name).write_text(text)
        (work / name).chmod(0o644)
    text = GATEWAY_CONFIG.read_text()
    hashes = client_hashes(text)
    keys = {c: f"test-{c}-{uuid.uuid4().hex}" for c in ("infra", "infra-probe")}
    for c, key in keys.items():
        text = text.replace(hashes[c], "sha256:" + __import__("hashlib").sha256(key.encode()).hexdigest())
    (work / "config.yaml").write_text(text)
    (work / "config.yaml").chmod(0o644)
    h = load()
    c = container(h["deploy"])
    (probe,) = probe_cron()["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    tag = uuid.uuid4().hex[:8]
    front, back = f"grafprobe-front-{tag}", f"grafprobe-back-{tag}"
    names = {n: f"grafprobe-{n}-{tag}" for n in ("grafana", "server", "gateway")}
    try:
        for net in (front, back):
            run([tool, "network", "create", "--internal", net])
        run([tool, "run", "-d", "--name", names["grafana"], "--network", back,
             "--network-alias", "grafana.monitoring.svc.cluster.local",
             "-v", f"{work}/grafana.py:/grafana.py:ro", "-v", f"{work}/rec:/rec",
             PYTHON, "python3", "-I", "/grafana.py"])
        env = []
        for e in c["env"]:
            value = e.get("value", "test-token-not-real")
            if e["name"] == "GRAFANA_URL":
                value += ":3000"
            env += ["-e", f"{e['name']}={value}"]
        run([tool, "run", "-d", "--name", names["server"], "--network", back,
             "--network-alias", "grafana-mcp.agents-infra.svc.cluster.local",
             "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--user", "1000",
             *env, "--entrypoint", c["command"][0], c["image"], *c["args"]])
        run([tool, "create", "--name", names["gateway"], "--network", back, "--read-only", "--tmpfs", "/tmp",
             "--cap-drop", "ALL", "--user", "65532", "-v", f"{work}/config.yaml:/config/config.yaml:ro",
             gateway_image(), "-f", "/config/config.yaml"])
        run([tool, "network", "connect", "--alias", "mcp-gateway.ai.svc.cluster.local", front, names["gateway"]])
        run([tool, "start", names["gateway"]])
        url = f"{GATEWAY_URL}/infra-grafana/mcp"

        def client(key: str, cases: dict) -> dict:
            out = subprocess.run([tool, "run", "--rm", "--network", front, "--read-only", "--cap-drop", "ALL",
                                  "--user", "65534", "-v", f"{work}/client.py:/client.py:ro", probe["image"],
                                  "python3", "-I", "/client.py", url, key, json.dumps(cases)],
                                 capture_output=True, text=True, timeout=600, check=True)
            return json.loads(out.stdout.strip().splitlines()[-1])

        for _ in range(60):
            got = client(keys["infra"], {"list": ["tools/list", {}]})["list"]
            if got[0] == 200 and isinstance(got[1], dict) and got[1].get("result", {}).get("tools"):
                break
            time.sleep(2)
        else:
            logs = subprocess.run([tool, "logs", names["server"]], capture_output=True, text=True, check=False)
            pytest.fail("the lab is not ready: " + str(got)[:1000] + (logs.stdout + logs.stderr)[-3000:])

        def grafana() -> list[dict]:
            rec = work / "rec" / "grafana.jsonl"
            return [json.loads(x) for x in rec.read_text().splitlines()] if rec.exists() else []

        def probe_run():
            flags = ["-e", "OWN_NAMESPACE=agents-infra", "-e", "TRUST_DOMAIN_NAMESPACES=agents-infra",
                     "-e", f"PROBE_KEY={keys['infra-probe']}", "-e", "REACH_TIMEOUT=2"]
            for k, v in probe_env().items():
                if k.startswith("HIDDEN_"):
                    flags += ["-e", f"{k}={v}"]
            return subprocess.run([tool, "run", "--rm", "--network", front, "--read-only", "--cap-drop", "ALL",
                                   "--user", "65534", "-v", f"{CHECKS_SCRIPT.parent}:/scripts:ro", *flags,
                                   probe["image"], "python3", "/scripts/platform_checks.py", "mcp-gateway"],
                                  capture_output=True, text=True, timeout=900, check=False)

        yield {"client": client, "keys": keys, "grafana": grafana, "probe": probe_run}
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        for net in (front, back):
            subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def ds_queries(records: list[dict]) -> list[dict]:
    return [q for r in records if r["path"].split("?")[0] == "/api/ds/query"
            for q in json.loads(r["body"])["queries"]]


def test_the_probe_counts_each_hidden_namespace_through_the_gateway_and_reads_empty(probe_lab):
    lab = probe_lab
    before = len(lab["grafana"]())
    result = lab["probe"]()
    lines = [json.loads(x) for x in result.stdout.splitlines() if x.startswith("{")]
    got = {x["target"]: x["got"] for x in lines}
    if result.returncode != 0:
        # The answers of the server to one count of each kind, for the
        # reason (the probe prints none: it never prints a value).
        checks = checks_module(probe_env())
        counts = checks.hidden_counts()
        raw = lab["client"](lab["keys"]["infra-probe"], {
            "prometheus": tools_call(counts[0][1], counts[0][2]),
            "loki": tools_call(counts[3][1], counts[3][2])})
        pytest.fail(json.dumps({"rows": got, "answers": raw, "grafana": lab["grafana"]()[before:][-6:]})[-6000:])
    assert len(lines) == len(HIDDEN) * 4 + 1, got
    off = "infra-grafana: probe key: a count that is not the probe's (count(up))"
    assert got.pop(off) == "refused: guard"
    assert set(got.values()) == {"empty"}, got
    # Each count reached Grafana with the matchers; the refused one did not.
    queries = ds_queries(lab["grafana"]()[before:])
    assert len(queries) == len(HIDDEN) * 4, queries
    for q in queries:
        labels = PROMETHEUS_LABELS if q["datasource"]["type"] == "prometheus" else LOKI_LABELS
        for label in labels:
            assert f'{label}!~"{ALL}"' in q["expr"], (label, q["expr"])
        assert "count(up)" not in q["expr"]
    proxied_reads_carry_the_matchers(lab["grafana"]()[before:])


def refused(status, body) -> bool:
    if status == 400 and isinstance(body, dict) and (body.get("error") or {}).get("message") == "unknown resource":
        return True
    if status != 200 or not isinstance(body, dict):
        return False
    if (body.get("error") or {}).get("message") == "guardrail check failed":
        return True
    result = body.get("result") or {}
    return result.get("isError") is True and result["content"][0]["text"] == REJECT


def test_each_other_call_of_the_probe_key_is_refused_and_reaches_nothing(probe_lab):
    lab = probe_lab
    before = len(lab["grafana"]())
    got = lab["client"](lab["keys"]["infra-probe"], {k: tools_call(*v) for k, v in PROBE_REFUSED.items()})
    for name, (status, body) in got.items():
        assert refused(status, body), (name, status, body)
    assert lab["grafana"]()[before:] == []
    # It still lists the tools of the rule.
    listed = lab["client"](lab["keys"]["infra-probe"], {"list": ["tools/list", {}]})["list"]
    assert sorted(t["name"] for t in listed[1]["result"]["tools"]) == kept()


def test_the_key_of_the_agent_passes_the_guard(probe_lab):
    lab = probe_lab
    before = len(lab["grafana"]())
    got = lab["client"](lab["keys"]["infra"], {k: tools_call(*v) for k, v in INFRA_PASSES.items()})
    for name, (status, body) in got.items():
        assert status == 200 and not refused(status, body) and "error" not in body, (name, body)
        assert body["result"].get("isError") is not True, (name, body)
    assert len(ds_queries(lab["grafana"]()[before:])) == len(INFRA_PASSES)
    # The counts of the probe are not the agent's only: its key may send one.
    got = lab["client"](lab["keys"]["infra"], {"count": tools_call("query_prometheus", prom(FINANCE_COUNT))})
    assert not refused(*got["count"]), got
