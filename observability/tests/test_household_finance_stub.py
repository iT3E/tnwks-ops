"""The stub finance server of the household test entry (effort 0007 in
tnwks-coe, phase 4): the finance side of the build tests runs against
synthetic answers, never against the real finance app or vault.

- The key of the finance agent of the household (client household-finance)
  opens no route whose target is the real finance app or the finance vault
  server, under any client name, until the move of finance (WS7). Planted
  breaks put it back.
- The stub route takes that key only, and lets through the fifteen write
  tools of the route finance by the same names. The stub lists exactly
  those, with the schemas of the pinned tool dump of the finance app.
- The test entry calls the stub route: fin_firefly points at it, fin_vault
  is gone, and the values check finds the key hash on the stub route.
- The server itself, in process: each answer, and a log line that names the
  tool only.
"""

import copy
import http.client
import importlib.util
import io
import json
import re
import threading
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "kubernetes/apps/ai/mcp-gateway"
CONFIG = GATEWAY / "app/config/config.yaml"
DUMP = GATEWAY / "tools/firefly.json"
STUB = ROOT / "kubernetes/apps/ai/agents/household/finance-stub/app"
AGENT = ROOT / "kubernetes/apps/ai/agents/household/agent"
CHECKS = ROOT / "kubernetes/apps/ai/agents/checks/app/cronjobs.yaml"
ROUTE = "household-finance-stub"
CLIENT = "household-finance"
# The real finance servers: the MCP server of the finance app and the vault
# server of finance (both in agents-finance).
REAL = ("firefly-mcp.agents-finance.", "vault-server.agents-finance.")


def gateway() -> dict:
    return yaml.safe_load(CONFIG.read_text())


def route(cfg: dict, name: str) -> dict:
    (r,) = [r for r in cfg["routes"] if r["name"] == name]
    return r


def targets(r: dict) -> list[str]:
    return [t["mcp"]["host"] for b in r["backends"] for t in b["mcp"]["targets"]]


def rule_names(r: dict) -> list[str]:
    allow = r["policies"]["mcpAuthorization"]["rules"][0]["allow"]
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", allow, re.DOTALL)
    return re.findall(r'"([^"]+)"', names)


def write_tools(cfg: dict) -> list[str]:
    return [n for n in rule_names(route(cfg, "finance")) if n.startswith(("create_", "update_"))]


def no_real_route(cfg: dict) -> None:
    """The hash of the stub key, under any client name, is on no route whose
    target is a real finance server; and the client household-finance is in
    no rule of such a route."""
    (key,) = route(cfg, ROUTE)["policies"]["apiKey"]["keys"]
    for r in cfg["routes"]:
        if not any(host.startswith(f"http://{real}") for host in targets(r) for real in REAL):
            continue
        hashes = [k["keyHash"] for k in r["policies"]["apiKey"]["keys"]]
        clients = [k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]]
        assert key["keyHash"] not in hashes, r["name"]
        assert CLIENT not in clients, r["name"]
        allow = " ".join(x["allow"] for x in r["policies"]["mcpAuthorization"]["rules"])
        assert f'"{CLIENT}"' not in allow, r["name"]


def test_the_household_finance_key_opens_no_real_finance_route():
    no_real_route(gateway())


def _key_on(name: str, client: str = CLIENT):
    def change(cfg):
        key = copy.deepcopy(route(cfg, ROUTE)["policies"]["apiKey"]["keys"][0])
        key["metadata"] = {"client": client, "route": name}
        route(cfg, name)["policies"]["apiKey"]["keys"].append(key)
    return change


def _new_route_to_the_app(cfg):
    r = copy.deepcopy(route(cfg, ROUTE))
    r["name"] = "another-name"
    r["backends"][0]["mcp"]["targets"][0]["mcp"]["host"] = "http://firefly-mcp.agents-finance.svc.cluster.local:3000/mcp"
    cfg["routes"].append(r)


def _client_in_rule(cfg):
    rule = route(cfg, "finance-vault")["policies"]["mcpAuthorization"]["rules"][0]
    rule["allow"] = rule["allow"].replace('apiKey.client == "finance" ||',
                                          'apiKey.client == "finance" || apiKey.client == "household-finance" ||')


@pytest.mark.parametrize("change", [_key_on("finance"), _key_on("finance-vault"),
                                    _key_on("finance", client="some-other-name"),
                                    _new_route_to_the_app, _client_in_rule],
                         ids=["the key on finance", "the key on finance-vault", "the hash under another client",
                              "a new route to the app", "the client in the rule of the vault"])
def test_a_planted_real_route_fails(change):
    cfg = gateway()
    change(cfg)
    with pytest.raises(AssertionError):
        no_real_route(cfg)


def test_the_stub_route_lets_through_the_write_tools_of_finance_for_the_one_key():
    cfg = gateway()
    r = route(cfg, ROUTE)
    assert r["matches"] == [{"path": {"pathPrefix": f"/{ROUTE}/"}}]
    (key,) = r["policies"]["apiKey"]["keys"]
    assert key["metadata"] == {"client": CLIENT, "route": ROUTE}
    assert len(write_tools(cfg)) == 15
    assert rule_names(r) == write_tools(cfg)
    (rule,) = r["policies"]["mcpAuthorization"]["rules"]
    assert rule["allow"].rstrip().endswith(f'] && apiKey.client == "{CLIENT}"')
    assert targets(r) == ["http://finance-stub.agents-household.svc.cluster.local:8080/mcp"]
    (backend,) = r["backends"]
    assert backend["mcp"]["prefixMode"] == "conditional" and backend["mcp"]["failureMode"] == "failClosed"
    assert "backendAuth" not in json.dumps(r)


def stub_container() -> dict:
    (deployment,) = [d for d in yaml.safe_load_all((STUB / "deployment.yaml").read_text())
                     if d and d["kind"] == "Deployment"]
    (container,) = deployment["spec"]["template"]["spec"]["containers"]
    return container


def test_the_stub_lists_the_tools_of_the_route_on_the_image_of_the_checks():
    container = stub_container()
    env = {e["name"]: e["value"] for e in container["env"]}
    assert env["WRITE_TOOLS"].split() == rule_names(route(gateway(), ROUTE))
    images = set(re.findall(r"image: (?:&\w+ )?(docker\.io/library/python:\S+)", CHECKS.read_text()))
    assert images == {container["image"]}
    kustomization = yaml.safe_load((STUB / "kustomization.yaml").read_text())
    (generator,) = kustomization["configMapGenerator"]
    assert generator["files"] == ["server.py=./server.py", "firefly.json=../../../../mcp-gateway/tools/firefly.json"]
    assert (STUB / "../../../../mcp-gateway/tools/firefly.json").resolve() == DUMP.resolve()


def test_the_test_entry_calls_the_stub_route_only():
    cfg = json.loads((AGENT / "config/openclaw.json").read_text())
    servers = cfg["mcp"]["servers"]
    assert servers["fin_firefly"]["url"] == f"http://mcp-gateway.ai.svc.cluster.local:3000/{ROUTE}/mcp"
    for name, server in servers.items():
        assert "/finance/" not in server["url"] and "/finance-vault/" not in server["url"], name
    deployment = (AGENT / "app/deployment.yaml").read_text()
    assert f"check_hash MCP_KEY_FINANCE 'metadata: {{client: {CLIENT}, route: {ROUTE}}}'" in deployment


# The server, in process.

def load_server():
    spec = importlib.util.spec_from_file_location("finance_stub", STUB / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def server():
    module = load_server()
    names = rule_names(route(gateway(), ROUTE))
    tools = module.load_tools(str(DUMP), names)
    httpd = module.ThreadingHTTPServer(("127.0.0.1", 0), module.handler(tools))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", names, module
    httpd.shutdown()


def post(url: str, body) -> tuple[int, dict | None]:
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    request = urllib.request.Request(url + "/mcp", data=data, method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(request, timeout=5) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, None


def test_the_server_lists_the_tools_with_the_schemas_of_the_dump(server):
    url, names, _ = server
    status, body = post(url, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                              "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "t", "version": "1"}}})
    assert status == 200 and body["result"]["protocolVersion"] == "2025-06-18"
    assert post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}) == (202, None)
    status, body = post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    listed = body["result"]["tools"]
    assert [t["name"] for t in listed] == names
    dump = {t["name"]: t for t in json.loads(DUMP.read_text())["tools"]}
    for t in listed:
        assert t["inputSchema"] == dump[t["name"]]["inputSchema"]


def test_a_call_answers_synthetic_and_logs_the_tool_name_only(server):
    url, _, _ = server
    out = io.StringIO()
    with redirect_stdout(out):
        status, body = post(url, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                  "params": {"name": "create_tag", "arguments": {"tag": "a-secret-word"}}})
    assert status == 200 and body["result"]["isError"] is False
    assert "Nothing was written" in body["result"]["content"][0]["text"]
    assert out.getvalue() == "finance-stub call tool=create_tag\n"
    status, body = post(url, {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                              "params": {"name": "get_accounts", "arguments": {}}})
    assert body["error"]["code"] == -32602


def test_the_server_refuses_what_it_does_not_serve(server):
    url, _, _ = server
    assert post(url, b"{not json")[0] == 400
    assert post(url, {"jsonrpc": "2.0", "id": 5, "method": "resources/list"})[1]["error"]["code"] == -32601
    # A body over the limit is refused on its length, before a read.
    host, port = url.removeprefix("http://").split(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=5)
    connection.putrequest("POST", "/mcp")
    connection.putheader("Content-Type", "application/json")
    connection.putheader("Content-Length", str(2 * 1024 * 1024))
    connection.endheaders()
    assert connection.getresponse().status == 413
    connection.close()
    for path, want in (("/mcp", 405), ("/healthz", 200), ("/other", 404)):
        try:
            with urllib.request.urlopen(url + path, timeout=5) as r:
                assert r.status == want, path
        except urllib.error.HTTPError as e:
            assert e.code == want, path


def test_a_name_that_is_not_in_the_dump_stops_the_server():
    module = load_server()
    with pytest.raises(SystemExit):
        module.load_tools(str(DUMP), ["create_tag", "drop_everything"])
