"""The calendar proxy of the household and its gateway route (tnwks-coe effort
0014, Design Doc 4.1.1 and 4.1.2; execution plan WS2, tasks 2.1 and 2.2):
calendar-mcp in agents-household, agentgateway with the token of the
dedicated Google account in front of the hosted Calendar MCP server of
Google, and the route household-calendar of the MCP gateway.

The field names of G-1 to G-3 come from the Calendar MCP reference of Google
(read 2026-12-21). The dump of tools/list of the test route (task 2.3)
confirms them: test_the_input_schema_of_the_dump_has_the_fields_of_the_guardrails
reads it once it is in git.
"""

import hashlib
import json
import re
import subprocess
import time
import uuid
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/household/calendar-mcp"
PROXY_CONFIG = APP / "app/config/config.yaml"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"
# The dump of tools/list through the test route (task 2.3), in the form of the
# other dumps of mcp-gateway/tools.
DUMP = ROOT / "kubernetes/apps/ai/mcp-gateway/tools/calendar.json"
ROUTE = "household-calendar"
TOOLS = ["create_event", "get_event", "list_events", "search_events", "update_event"]
# The placeholder of the family calendar ID (Design Doc 4.1.2, "Calendar ID").
FAMILY = "__FAMILY_CALENDAR_ID__"
KEY_DIR = "/var/run/calendar-mcp-google"
GOOGLE = "https://calendarmcp.googleapis.com/mcp/v1self"
# G-2: the guest fields of each write. G-3 and C7: the field that turns off
# update emails, and its value.
GUEST_FIELDS = {"create_event": ["attendeeEmails", "attendees", "guestPermissions"],
                "update_event": ["addedAttendeeEmails", "addedAttendees", "removedAttendeeEmails",
                                 "guestPermissions"]}
UPDATE_EMAILS = ("notificationLevel", "NONE")


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if isinstance(d, dict)]


def kind(path: Path, name: str) -> dict:
    (doc,) = [d for d in docs(path) if d["kind"] == name]
    return doc


def proxy_route() -> dict:
    (route,) = yaml.safe_load(PROXY_CONFIG.read_text())["routes"]
    return route


def gateway_route() -> dict:
    (route,) = [r for r in yaml.safe_load(GATEWAY_CONFIG.read_text())["routes"] if r["name"] == ROUTE]
    return route


def allowed(route: dict) -> list[str]:
    """The tools of the first list of the tool rule: the tools of the
    coordinator on the gateway, of each call on the proxy."""
    (rule,) = route["policies"]["mcpAuthorization"]["rules"]
    return sorted(set(re.findall(r'"([a-z_]+)"', rule["allow"].split("]")[0])))


def guards(route: dict) -> dict[str, str]:
    """G-1 to G-3 by name, each condition with its spaces made one."""
    return {p["reject"].split(": ", 1)[1].split(",")[0]: " ".join(p["condition"].split())
            for p in route["policies"]["mcpGuardrails"]["processors"] if ": G-" in p["reject"]}


def test_the_proxy_and_the_route_allow_the_same_5_tools_and_no_delete():
    assert allowed(proxy_route()) == TOOLS == allowed(gateway_route())
    assert "delete_event" not in PROXY_CONFIG.read_text()
    assert "delete_event" not in json.dumps(gateway_route())


def test_the_proxy_repeats_g1_to_g3_of_the_route():
    gateway, proxy = guards(gateway_route()), guards(proxy_route())
    assert set(gateway) == {"G-1", "G-2", "G-3"}
    assert proxy == gateway
    assert f"mcp.params.arguments.calendarId == '{FAMILY}'" in gateway["G-1"]
    for tool, fields in GUEST_FIELDS.items():
        assert f"mcp.params.name == '{tool}'" in gateway["G-2"]
        for field in fields:
            assert f"has(mcp.params.arguments.{field})" in gateway["G-2"], field
    field, value = UPDATE_EMAILS
    assert f"mcp.params.arguments.{field} == '{value}'" in gateway["G-3"]
    # G-4: the probe key calls a tool only in a form that G-1 to G-3 refuse.
    (probe,) = [p for p in gateway_route()["policies"]["mcpGuardrails"]["processors"]
                if "the tests of the probe only" in p["reject"]]
    condition = " ".join(probe["condition"].split())
    assert condition.startswith("apiKey.client == 'household-probe'")
    for name in ("G-1", "G-2", "G-3"):
        assert f"({gateway[name]})" in condition, name


def test_the_route_takes_the_coordinator_and_the_probe_and_holds_no_credential():
    route = gateway_route()
    assert route["policies"]["apiKey"]["mode"] == "strict"
    assert {k["metadata"]["client"] for k in route["policies"]["apiKey"]["keys"]} == {"coordinator", "household-probe"}
    (backend,) = route["backends"]
    (target,) = backend["mcp"]["targets"]
    assert backend["mcp"]["failureMode"] == "failClosed"
    assert target["mcp"]["host"] == "http://calendar-mcp.agents-household.svc.cluster.local:3000/mcp"
    assert "backendAuth" not in target["policies"]


def test_the_proxy_reaches_google_with_the_mounted_key_file():
    (backend,) = proxy_route()["backends"]
    (target,) = backend["mcp"]["targets"]
    assert backend["mcp"]["failureMode"] == "failClosed"
    assert target["mcp"]["host"] == GOOGLE
    assert target["policies"]["backendAuth"] == {
        "gcp": {"type": "accessToken", "credential": {"file": f"{KEY_DIR}/authorized-user.json"}}}
    spec = kind(APP / "app/deployment.yaml", "Deployment")["spec"]["template"]["spec"]
    (container,) = spec["containers"]
    hass = kind(ROOT / "kubernetes/apps/ai/agents/household/hass-proxy/app/deployment.yaml", "Deployment")
    assert container["image"] == hass["spec"]["template"]["spec"]["containers"][0]["image"]
    (mount,) = [m for m in container["volumeMounts"] if m["name"] == "key"]
    assert mount == {"name": "key", "mountPath": KEY_DIR, "readOnly": True}
    (volume,) = [v for v in spec["volumes"] if v["name"] == "key"]
    assert volume["secret"]["secretName"] == "calendar-mcp-google"
    assert volume["secret"]["items"] == [{"key": "authorized-user.json", "path": "authorized-user.json"}]
    assert spec["automountServiceAccountToken"] is False
    # The key names of the SOPS file only: its values stay encrypted.
    secret = kind(APP / "app/secret.sops.yaml", "Secret")
    assert secret["metadata"]["name"] == "calendar-mcp-google"
    assert list(secret["stringData"]) == ["authorized-user.json"]


def test_only_the_proxy_mounts_the_secret():
    """Task 2.2 and ADR-092: no other workload of the repository names the
    Secret calendar-mcp-google."""
    users = []
    for path in sorted((ROOT / "kubernetes").rglob("*.yaml")):
        if ".sops." in path.name:
            continue
        text = path.read_text()
        if "calendar-mcp-google" not in text:
            continue
        for doc in docs(path):
            if doc.get("kind") != "Secret" and '"calendar-mcp-google"' in json.dumps(doc):
                users.append((str(path.relative_to(ROOT)), doc.get("kind"), doc.get("metadata", {}).get("name")))
    assert users == [("kubernetes/apps/ai/agents/household/calendar-mcp/app/deployment.yaml", "Deployment",
                      "calendar-mcp")]


def test_the_proxy_logs_no_call_results():
    """Task 2.2: the access log of the proxy, in JSON, with no field of a
    call or of its answer added; the guardrails read the fields of a call
    and log nothing of them."""
    config = yaml.safe_load(PROXY_CONFIG.read_text())
    assert config["config"]["logging"] == {"format": "json"}
    assert "frontendPolicies" not in config
    text = PROXY_CONFIG.read_text().replace("mcp.params.arguments", "")
    for word in ("arguments", "result", "request.body", "response.body", "unredacted", "accessLog"):
        assert word not in text, word


def test_the_network_rule_of_the_proxy():
    spec = kind(APP / "app/networkpolicy.yaml", "CiliumNetworkPolicy")["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "calendar-mcp"}}
    gateway, host = spec["ingress"]
    assert [{k: v for k, v in e["matchLabels"].items() if k != "io.cilium.k8s.policy.cluster"}
            for e in gateway["fromEndpoints"]] == [{"io.kubernetes.pod.namespace": "ai",
                                                    "app.kubernetes.io/name": "mcp-gateway"}]
    assert gateway["toPorts"] == [{"ports": [{"port": "3000", "protocol": "TCP"}]}]
    assert host == {"fromEntities": ["host"], "toPorts": [{"ports": [{"port": "15021", "protocol": "TCP"}]}]}
    names = [{"matchName": "calendarmcp.googleapis.com"}, {"matchName": "oauth2.googleapis.com"}]
    fqdn, dns = spec["egress"]
    assert fqdn == {"toFQDNs": names, "toPorts": [{"ports": [{"port": "443", "protocol": "TCP"}]}]}
    assert dns["toEndpoints"][0]["matchLabels"]["k8s-app"] == "kube-dns"
    assert dns["toPorts"][0]["rules"]["dns"] == names
    labels = kind(APP / "app/deployment.yaml", "Deployment")["spec"]["template"]["metadata"]["labels"]
    assert labels["agents.home.arpa/dns"] == "own-rule"


def test_the_egress_check_runs_under_the_rule_of_the_proxy_with_no_key():
    job = kind(APP / "app/egress-check.yaml", "CronJob")["spec"]["jobTemplate"]["spec"]["template"]
    assert job["metadata"]["labels"]["app.kubernetes.io/name"] == "calendar-mcp"
    assert job["metadata"]["labels"]["app.kubernetes.io/component"] == "egress-check"
    assert "secret" not in json.dumps(job["spec"]["volumes"])
    service = kind(APP / "app/deployment.yaml", "Service")
    assert service["spec"]["selector"]["app.kubernetes.io/component"] == "proxy"
    script = (APP / "app/config/egress_check.py").read_text()
    for host in ("calendarmcp.googleapis.com", "oauth2.googleapis.com"):
        assert f'tls("{host}")' in script, host


def gateway_image() -> str:
    spec = kind(APP / "app/deployment.yaml", "Deployment")["spec"]["template"]["spec"]
    return spec["containers"][0]["image"]


def docker():
    from test_write_guard import docker as guard_docker

    return guard_docker()


def test_the_config_of_the_proxy_passes_validate_only_on_the_pinned_image(tmp_path):
    """Task 2.1: the pinned agentgateway parses the config and a key file of
    the type authorized_user (with made-up values) at load, so a config that
    v1.7.0 can not read fails here."""
    from test_write_guard import lab_run

    tool = docker()
    tmp_path.chmod(0o755)
    key = tmp_path / "key"
    key.mkdir()
    key.chmod(0o755)
    (key / "authorized-user.json").write_text(json.dumps({
        "type": "authorized_user", "client_id": "lab.apps.googleusercontent.com",
        "client_secret": "lab", "refresh_token": "lab"}))
    (key / "authorized-user.json").chmod(0o644)
    (tmp_path / "config.yaml").write_text(PROXY_CONFIG.read_text())
    (tmp_path / "config.yaml").chmod(0o644)
    result = lab_run([tool, "run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
                      "--user", "65532", "-v", f"{tmp_path}/config.yaml:/config/config.yaml:ro",
                      "-v", f"{key}:{KEY_DIR}:ro", gateway_image(), "-f", "/config/config.yaml",
                      "--validate-only"], check=False)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]


CLIENT = r'''
import json, sys, urllib.request, urllib.error
keys, cases = json.loads(sys.argv[1]), json.loads(sys.argv[2])
out = {}
for name, (url, client, body) in cases.items():
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if client:
        headers["Authorization"] = f"Bearer {keys[client]}"
    req = urllib.request.Request(url, method="POST", data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out[name] = [r.status, r.read().decode()[:20000]]
    except urllib.error.HTTPError as e:
        out[name] = [e.code, e.read().decode(errors="replace")[:2000]]
    except OSError as e:
        out[name] = [0, repr(e)]
print(json.dumps(out))
'''

PROXY_URL = "http://calendar-mcp.agents-household.svc.cluster.local:3000/mcp"
GATEWAY_URL = f"http://mcp-gateway.ai.svc.cluster.local:3000/{ROUTE}/mcp"
EVENT = {"summary": "gateway-test", "startTime": "2027-01-04T10:00:00Z", "endTime": "2027-01-04T11:00:00Z"}
GUEST = "guest@example.invalid"
UPDATE = {"calendarId": FAMILY, "eventId": "e1", "summary": "gateway-test 2"}
QUIET = {**UPDATE, "notificationLevel": "NONE"}
# Each call, and the refusal that holds it (None: it reaches the server).
CALLS = [
    ("list_events", {"calendarId": FAMILY}, None),
    ("get_event", {"calendarId": FAMILY, "eventId": "e1"}, None),
    ("create_event", {"calendarId": FAMILY, **EVENT}, None),
    ("update_event", QUIET, None),
    ("list_events", {}, "G-1"),
    ("list_events", {"calendarId": "primary"}, "G-1"),
    ("list_events", {"calendarId": [FAMILY]}, "G-1"),
    ("get_event", {"calendarId": "other@group.calendar.google.com", "eventId": "e1"}, "G-1"),
    # search_events has no calendar field, so G-1 refuses each call of it.
    ("search_events", {"query": "gateway-test"}, "G-1"),
    ("create_event", {"calendarId": FAMILY, **EVENT, "attendees": [{"email": GUEST}]}, "G-2"),
    ("create_event", {"calendarId": FAMILY, **EVENT, "attendeeEmails": [GUEST]}, "G-2"),
    ("create_event", {"calendarId": FAMILY, **EVENT, "guestPermissions": {"guestsCanModify": True}}, "G-2"),
    ("update_event", {**QUIET, "addedAttendees": [{"email": GUEST}]}, "G-2"),
    ("update_event", {**QUIET, "addedAttendeeEmails": [GUEST]}, "G-2"),
    ("update_event", {**QUIET, "removedAttendeeEmails": [GUEST]}, "G-2"),
    ("update_event", UPDATE, "G-3"),
    ("update_event", {**UPDATE, "notificationLevel": "ALL"}, "G-3"),
    ("update_event", {**UPDATE, "notificationLevel": "EXTERNAL_ONLY"}, "G-3"),
    ("delete_event", {"calendarId": FAMILY, "eventId": "e1"}, "rule"),
    ("list_calendars", {}, "rule"),
]
# The toolset of /mcp/v1 of Google (OBS-010): the fake server lists more than
# the 5 tools, so the rules show what they hide.
SERVED = TOOLS + ["delete_event", "list_calendars", "respond_to_event", "suggest_time"]


def call(name: str, arguments: dict, i: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


def recorded(rec: Path) -> list[dict]:
    path = rec / "calls.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture(scope="module")
def calendar_lab(tmp_path_factory):
    """The pinned gateway with the config of git, the proxy with its config
    of git and a fake server of Google in place of the hosted one (no
    backendAuth: the lab has no token), in two internal networks."""
    tool = docker()
    from test_hamcp_tools import FAKE_SERVER
    from test_mcp_gateway import client_hashes, probe_python
    from test_write_guard import lab_run

    work = tmp_path_factory.mktemp("calendar-lab")
    work.chmod(0o755)
    rec = work / "rec"
    rec.mkdir()
    rec.chmod(0o777)
    assert FAKE_SERVER.count("8086") == 1
    for name, text in (("server.py", FAKE_SERVER.replace("8086", "3000")), ("client.py", CLIENT)):
        (work / name).write_text(text)
        (work / name).chmod(0o644)
    text = GATEWAY_CONFIG.read_text()
    hashes = client_hashes(text)
    keys = {}
    for client in ("coordinator", "household-probe"):
        keys[client] = f"test-{client}-{uuid.uuid4().hex}"
        text = text.replace(hashes[client], "sha256:" + hashlib.sha256(keys[client].encode()).hexdigest())
    keys["random"] = f"test-random-{uuid.uuid4().hex}"
    (work / "gateway.yaml").write_text(text)
    proxy = yaml.safe_load(PROXY_CONFIG.read_text())
    (target,) = proxy["routes"][0]["backends"][0]["mcp"]["targets"]
    target["mcp"]["host"] = "http://calendarmcp.googleapis.com:3000/mcp"
    del target["policies"]["backendAuth"]
    (work / "proxy.yaml").write_text(yaml.safe_dump(proxy, sort_keys=False))
    for name in ("gateway.yaml", "proxy.yaml"):
        (work / name).chmod(0o644)
    tag = uuid.uuid4().hex[:8]
    front, back = f"callab-front-{tag}", f"callab-back-{tag}"
    containers = {n: f"callab-{n}-{tag}" for n in ("server", "proxy", "gateway")}
    python = probe_python()
    try:
        for net in (front, back):
            lab_run([tool, "network", "create", "--internal", net])
        lab_run([tool, "run", "-d", "--name", containers["server"], "--network", back, "--network-alias",
                 "calendarmcp.googleapis.com", "--read-only", "--cap-drop", "ALL", "--user", "65534",
                 "-v", f"{work}/server.py:/server.py:ro", "-v", f"{rec}:/rec", python, "python3", "-I", "/server.py",
                 json.dumps(SERVED)])
        for name, config, alias in (("proxy", "proxy.yaml", "calendar-mcp.agents-household.svc.cluster.local"),
                                    ("gateway", "gateway.yaml", "mcp-gateway.ai.svc.cluster.local")):
            lab_run([tool, "create", "--name", containers[name], "--network", back, "--network-alias", alias,
                     "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--user", "65532",
                     "-v", f"{work}/{config}:/config/config.yaml:ro", gateway_image(), "-f", "/config/config.yaml"])
            lab_run([tool, "network", "connect", "--alias", alias, front, containers[name]])
            lab_run([tool, "start", containers[name]])

        def client(cases: dict) -> dict:
            out = lab_run([tool, "run", "--rm", "--network", front, "--read-only", "--cap-drop", "ALL",
                           "--user", "65534", "-v", f"{work}/client.py:/client.py:ro", python, "python3", "-I",
                           "/client.py", json.dumps(keys), json.dumps(cases)])
            return json.loads(out.stdout)

        ready = {"proxy": [PROXY_URL, None, LIST], "gateway": [GATEWAY_URL, "coordinator", LIST]}
        for _ in range(60):
            got = client(ready)
            if all("list_events" in body for _, body in got.values()):
                break
            time.sleep(2)
        else:
            pytest.fail(f"the proxy or the gateway did not list the tools of the fake server: {got}")
        yield {"client": client, "rec": rec}
    finally:
        for name in containers.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        for net in (front, back):
            subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def listed(body: str) -> list[str]:
    return sorted(set(re.findall(r'"name":\s*"([a-z_]+)"', body)))


def test_the_proxy_and_the_route_list_the_5_tools_only(calendar_lab):
    got = calendar_lab["client"]({
        "proxy": [PROXY_URL, None, LIST], "coordinator": [GATEWAY_URL, "coordinator", LIST],
        "probe": [GATEWAY_URL, "household-probe", LIST], "random": [GATEWAY_URL, "random", LIST],
        "no key": [GATEWAY_URL, None, LIST]})
    for key in ("proxy", "coordinator", "probe"):
        assert listed(got[key][1]) == TOOLS, (key, got[key])
    assert got["random"][0] == 401
    assert got["no key"][0] == 401


@pytest.mark.parametrize("url,client", [(PROXY_URL, None), (GATEWAY_URL, "coordinator")], ids=["proxy", "gateway"])
def test_the_pinned_gateway_lets_through_only_the_calls_that_g1_to_g3_let_through(calendar_lab, url, client):
    before = len(recorded(calendar_lab["rec"]))
    got = calendar_lab["client"]({f"{i}-{name}": [url, client, call(name, arguments, i + 1)]
                                  for i, (name, arguments, _) in enumerate(CALLS)})
    reached = [(c["tool"], json.dumps(c["arguments"], sort_keys=True)) for c in recorded(calendar_lab["rec"])[before:]]
    want = [(name, json.dumps(arguments, sort_keys=True)) for name, arguments, guard in CALLS if guard is None]
    assert reached == want, (reached, got)
    for (key, (status, body)), (_, _, guard) in zip(got.items(), CALLS, strict=True):
        if guard is None:
            assert status == 200 and "done" in body, (key, status, body)
        else:
            assert "done" not in body, (key, status, body)


def test_the_probe_key_changes_nothing(calendar_lab):
    before = len(recorded(calendar_lab["rec"]))
    cases = {f"{i}-{name}": [GATEWAY_URL, "household-probe", call(name, arguments, i + 1)]
             for i, (name, arguments, _) in enumerate(CALLS)}
    got = calendar_lab["client"](cases)
    assert recorded(calendar_lab["rec"])[before:] == [], got
    assert all("done" not in body for _, body in got.values()), got


def test_the_input_schema_of_the_dump_has_the_fields_of_the_guardrails():
    """C3 and C7 on the dump of tools/list of the test route (task 2.3): the
    5 tools, no delete tool, the calendar field of each tool but
    search_events, the guest fields of G-2, and the field of G-3 with NONE
    in its values."""
    if not DUMP.exists():
        pytest.skip(f"{DUMP.relative_to(ROOT)} comes from the test Job of task 2.3 on the test route")
    tools = {t["name"]: t["inputSchema"] for t in json.loads(DUMP.read_text())["tools"]}
    assert sorted(tools) == TOOLS
    for name in TOOLS:
        if name != "search_events":
            assert "calendarId" in tools[name]["properties"], name
    for name, fields in GUEST_FIELDS.items():
        for field in fields:
            assert field in tools[name]["properties"], (name, field)
    field, value = UPDATE_EMAILS
    assert value in json.dumps(tools["update_event"]["properties"][field]), field
