"""The stub finance server of the household test entry (effort 0007 in
tnwks-coe, phase 4): the finance side of the build tests runs against
synthetic answers, never against the real finance app or vault.

- From step 9 of the move of finance (WS7), the key of the finance agent
  of the household (client household-finance) opens the routes finance and
  finance-vault, and no other route whose target is the real finance app or
  the finance vault server, under any client name. Planted breaks add one.
- The stub route takes that key only, and lets through the fifteen write
  tools of the route finance by the same names. The stub lists exactly
  those, with the schemas of the pinned tool dump of the finance app.
- The finance entry calls the real routes from step 9: fin_firefly and
  fin_vault, with the tool filters of the finance agent of agents-finance,
  and the values check finds the key hash on the route finance-vault. The
  stub and its route go at step 13.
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


# The real routes of the finance agent of the household, from step 9 of the
# move of finance.
OWN_REAL = {"finance", "finance-vault"}


def real_routes_of_the_key(cfg: dict) -> None:
    """The hash of the household finance key is on the routes finance and
    finance-vault, under the client household-finance, and named in their
    rules; and on no other route whose target is a real finance server,
    under any client name."""
    (key,) = route(cfg, ROUTE)["policies"]["apiKey"]["keys"]
    for r in cfg["routes"]:
        if not any(host.startswith(f"http://{real}") for host in targets(r) for real in REAL):
            continue
        keys = [k for k in r["policies"]["apiKey"]["keys"] if k["keyHash"] == key["keyHash"]]
        allow = " ".join(x["allow"] for x in r["policies"]["mcpAuthorization"]["rules"])
        if r["name"] in OWN_REAL:
            assert [k["metadata"] for k in keys] == [{"client": CLIENT, "route": r["name"]}], r["name"]
            assert f'apiKey.client == "{CLIENT}"' in allow, r["name"]
        else:
            assert not keys, r["name"]
            assert CLIENT not in [k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]], r["name"]
            assert f'"{CLIENT}"' not in allow, r["name"]


def test_the_household_finance_key_opens_the_two_real_finance_routes_only():
    real_routes_of_the_key(gateway())


def _hash_under_another_client(cfg):
    for k in route(cfg, "finance")["policies"]["apiKey"]["keys"]:
        if k["metadata"].get("client") == CLIENT:
            k["metadata"] = {"client": "some-other-name", "route": "finance"}


def _new_route_to_the_app(cfg):
    r = copy.deepcopy(route(cfg, "finance"))
    r["name"] = "another-name"
    cfg["routes"].append(r)


def _client_out_of_the_rule(cfg):
    rule = route(cfg, "finance-vault")["policies"]["mcpAuthorization"]["rules"][0]
    rule["allow"] = rule["allow"].replace(f'apiKey.client == "{CLIENT}" ||', "")


@pytest.mark.parametrize("change", [_hash_under_another_client, _new_route_to_the_app, _client_out_of_the_rule],
                         ids=["the hash under another client", "a new route to the app",
                              "the client out of the rule of the vault"])
def test_a_planted_real_route_fails(change):
    cfg = gateway()
    change(cfg)
    with pytest.raises(AssertionError):
        real_routes_of_the_key(cfg)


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


def test_the_finance_entry_calls_the_real_routes():
    cfg = json.loads((AGENT / "config/openclaw.json").read_text())
    old = json.loads((AGENT / "../../finance/agent/config/openclaw.json").read_text())
    servers = cfg["mcp"]["servers"]
    base = "http://mcp-gateway.ai.svc.cluster.local:3000"
    assert servers["fin_firefly"]["url"] == f"{base}/finance/mcp"
    assert servers["fin_vault"]["url"] == f"{base}/finance-vault/mcp"
    assert servers["fin_firefly"]["toolFilter"] == old["mcp"]["servers"]["firefly"]["toolFilter"]
    assert servers["fin_vault"]["toolFilter"] == old["mcp"]["servers"]["vault"]["toolFilter"]
    for name in ("fin_firefly", "fin_vault"):
        assert servers[name]["headers"] == {"Authorization": "Bearer ${MCP_KEY_FINANCE}"}, name
    for name, server in servers.items():
        assert f"/{ROUTE}/" not in server["url"], name
    deployment = (AGENT / "app/deployment.yaml").read_text()
    assert f"check_hash MCP_KEY_FINANCE 'metadata: {{client: {CLIENT}, route: finance-vault}}'" in deployment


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
