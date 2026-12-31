"""The Mealie server of the household, its gateway route and its checks
(tnwks-coe effort 0021, execution plan WS4): mealie-mcp in agents-household
with the token of the Mealie user agent-household, the route household-mealie
of the MCP gateway, the daily egress check and the rows of the probe.
"""

import importlib.util
import json
import re
import urllib.error
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
HOUSEHOLD = ROOT / "kubernetes/apps/ai/agents/household"
APP = HOUSEHOLD / "mealie-mcp/app"
GATEWAY = ROOT / "kubernetes/apps/ai/mcp-gateway"
PROBE = HOUSEHOLD / "checks/app/mcp-gateway-probe.yaml"
CHECKS = ROOT / "kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py"
MEALIE = "mealie.production.svc.cluster.local"
ROUTE = "household-mealie"
URL = f"http://mcp-gateway.ai.svc.cluster.local:3000/{ROUTE}/mcp"
# The Secrets of the owner: the file, the name and the keys of each.
SECRETS = {"secret.sops.yaml": ("mealie-mcp-token", {"MEALIE_API_TOKEN"}),
           "egress-check.sops.yaml": ("mealie-mcp-egress-check", {"GROUP_SLUG", "HOUSEHOLD_SLUG"})}


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def module(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def values() -> dict:
    (release,) = docs(APP / "helmrelease.yaml")
    return release["spec"]["values"]


def container() -> dict:
    return values()["controllers"]["mealie-mcp"]["containers"]["app"]


def route() -> dict:
    (found,) = [r for r in yaml.safe_load((GATEWAY / "app/config/config.yaml").read_text())["routes"]
                if r["name"] == ROUTE]
    return found


def dump() -> dict:
    return json.loads((GATEWAY / "tools/mealie-mcp.json").read_text())


def test_the_server_has_each_tool_on_and_needs_its_token():
    env = {e["name"]: e for e in container()["env"]}
    assert env["MCP_PRESET"]["value"] == "full"
    assert not {"MCP_GROUPS", "MCP_READ_ONLY"} & set(env)
    assert env["MEALIE_URL"]["value"] == f"http://{MEALIE}:9000"
    # With no token v1.1.0 starts in the per-caller mode and its /health still
    # answers, so the pod must not start without the Secret.
    # A secretKeyRef with no "optional" is required.
    assert env["MEALIE_API_TOKEN"] == {"name": "MEALIE_API_TOKEN", "valueFrom": {"secretKeyRef": {
        "name": "mealie-mcp-token", "key": "MEALIE_API_TOKEN"}}}


def test_the_server_is_not_root_and_writes_to_memory_only():
    v = values()
    assert v["defaultPodOptions"]["automountServiceAccountToken"] is False
    assert v["defaultPodOptions"]["securityContext"]["runAsUser"] == 1000
    assert container()["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                              "capabilities": {"drop": ["ALL"]}}
    assert [(p["type"], p["medium"]) for p in v["persistence"].values()] == [("emptyDir", "Memory")]
    for probe in container()["probes"].values():
        command = probe["spec"]["exec"]["command"]
        assert command[:2] == ["node", "-e"] and "127.0.0.1:3000/health" in command[2]


def test_the_60_tools_are_the_same_in_the_dump_and_the_rule():
    names = [t["name"] for t in dump()["tools"]]
    assert len(names) == 60 and names == sorted(set(names))
    (rule,) = route()["policies"]["mcpAuthorization"]["rules"]
    (listed,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", rule["allow"], re.DOTALL)
    assert re.findall(r'"([^"]+)"', listed) == names
    config = (GATEWAY / "app/config/config.yaml").read_text()
    assert module(GATEWAY / "tools/mealie_tools.py").write(config, names) == config


def test_the_dump_is_of_the_pinned_image():
    image = container()["image"]
    assert dump()["image"] == f"{image['repository']}:{image['tag']}"
    assert re.fullmatch(r"ghcr\.io/it3e/tnwks-mealie-mcp:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", dump()["image"])


def test_the_coordinator_calls_each_tool_and_the_probe_only_the_user():
    policies = route()["policies"]
    assert {k["metadata"]["client"] for k in policies["apiKey"]["keys"]} == {"coordinator", "household-probe"}
    assert {k["metadata"]["route"] for k in policies["apiKey"]["keys"]} == {ROUTE}
    assert policies["apiKey"]["mode"] == "strict"
    rule = re.sub(r"\[.*?\]", "[]", policies["mcpAuthorization"]["rules"][0]["allow"], flags=re.DOTALL)
    assert " ".join(rule.split()) == (
        '(mcp.tool.name in [] && apiKey.client == "coordinator") || ( apiKey.client == "household-probe" && ('
        ' mcp.methodName == "tools/list" || mcp.tool.name == "get_current_user" ) )')
    # The key of the client stops at the gateway, and the gateway has no
    # credential of its own for the server.
    assert "authorization" not in policies["transformations"]["request"]["replace"].lower()
    assert "backendAuth" not in json.dumps(route())
    assert "http://mealie-mcp.agents-household.svc.cluster.local:3000/mcp" in json.dumps(route()["backends"])


def test_the_network_rules_of_the_server_and_of_the_gateway():
    (rule,) = docs(APP / "networkpolicy.yaml")
    (inward,) = rule["spec"]["ingress"]
    (source,) = inward["fromEndpoints"]
    assert source["matchLabels"]["app.kubernetes.io/name"] == "mcp-gateway"
    assert inward["toPorts"] == [{"ports": [{"port": "3000", "protocol": "TCP"}]}]
    mealie, dns = rule["spec"]["egress"]
    # Mealie moves between the two sites, so the rule names both clusters.
    assert [t["matchLabels"] for t in mealie["toEndpoints"]] == [
        {"io.kubernetes.pod.namespace": "production", "app.kubernetes.io/name": "mealie",
         "app.kubernetes.io/instance": "mealie", "io.cilium.k8s.policy.cluster": cluster}
        for cluster in ("${CLUSTER_NAME}", "${PEER_CLUSTER_NAME}")]
    assert mealie["toPorts"] == [{"ports": [{"port": "9000", "protocol": "TCP"}],
                                  "rules": {"http": [{"path": "/api/.*"}]}}]
    assert dns["toPorts"][0]["rules"] == {"dns": [{"matchName": MEALIE}]}

    egress = [e for d in docs(GATEWAY / "app/networkpolicy.yaml") for e in d["spec"].get("egress", [])]
    (server,) = [e for e in egress for t in e.get("toEndpoints", [])
                 if t["matchLabels"].get("app.kubernetes.io/name") == "mealie-mcp"]
    assert server["toPorts"] == [{"ports": [{"port": "3000", "protocol": "TCP"}]}]
    names = [n.get("matchName") for e in egress for p in e.get("toPorts", [])
             for n in p.get("rules", {}).get("dns", [])]
    assert "mealie-mcp.agents-household.svc.cluster.local" in names


def test_each_secret_file_is_listed_once_it_is_there():
    (kustomization,) = docs(APP / "kustomization.yaml")
    listed = {Path(r).name for r in kustomization["resources"] if r.endswith(".sops.yaml")}
    assert listed == {p.name for p in APP.glob("*.sops.yaml")} <= set(SECRETS)
    for name in listed:
        (secret,) = docs(APP / name)
        assert (secret["metadata"]["name"], set(secret["stringData"])) == SECRETS[name]
        assert all(str(v).startswith("ENC[") for v in secret["stringData"].values())


def test_the_egress_check_runs_under_the_rule_of_the_server_with_no_token():
    (job,) = docs(APP / "egress-check.yaml")
    pod = job["spec"]["jobTemplate"]["spec"]["template"]
    assert pod["metadata"]["labels"]["app.kubernetes.io/name"] == "mealie-mcp"
    assert pod["metadata"]["labels"]["agents.home.arpa/dns"] == "own-rule"
    (check,) = pod["spec"]["containers"]
    assert {e["name"]: e["valueFrom"]["secretKeyRef"]["name"] for e in check["env"]} == {
        "GROUP_SLUG": "mealie-mcp-egress-check", "HOUSEHOLD_SLUG": "mealie-mcp-egress-check"}
    assert "mealie-mcp-token" not in (APP / "egress-check.yaml").read_text()


@pytest.fixture
def egress(monkeypatch):
    check = module(APP / "config/egress_check.py")
    monkeypatch.setenv("GROUP_SLUG", "the-group")
    monkeypatch.setenv("HOUSEHOLD_SLUG", "the-household")
    monkeypatch.setattr(check, "reach", lambda host, port: "blocked: TimeoutError")
    monkeypatch.setattr(check, "resolve", lambda name: "refused: -2")
    return check


def mealie(explore="HTTP 404", group=None, page="HTTP 403"):
    def fetch(path):
        if path == "/api/app/about":
            return "HTTP 200", json.dumps({"version": "v3.33.0", "defaultGroupSlug": group}).encode()
        return (explore if path.startswith("/api/explore/") else page), b""
    return fetch


@pytest.mark.parametrize(("change", "result"), [
    ({}, 0),
    ({"explore": "HTTP 200"}, 1),
    ({"explore": "HTTP 401"}, 1),
    ({"explore": "HTTP 500"}, 1),
    ({"group": "the-group"}, 1),
    ({"page": "HTTP 200"}, 1),
])
def test_the_egress_check_passes_only_on_404_from_the_explore_routes(egress, monkeypatch, capsys, change, result):
    monkeypatch.setattr(egress, "fetch", mealie(**change))
    assert egress.main() == result
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 9
    # The slugs can hold a name of the family: no line has one.
    assert "the-group" not in out and "the-household" not in out


@pytest.mark.parametrize("slug", ["", "a b", "a/../b"])
def test_the_egress_check_fails_without_a_slug(egress, monkeypatch, slug):
    monkeypatch.setattr(egress, "fetch", mealie())
    monkeypatch.setenv("GROUP_SLUG", slug)
    assert egress.main() == 1


def test_the_egress_check_reads_the_status_of_mealie(egress, monkeypatch):
    def refuse(url, timeout):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    monkeypatch.setattr(egress.urllib.request, "urlopen", refuse)
    assert egress.fetch("/api/explore/groups/x/recipes") == ("HTTP 404", b"")


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.setenv("OWN_NAMESPACE", "agents-household")
    monkeypatch.setenv("TRUST_DOMAIN_NAMESPACES", "agents-household")
    monkeypatch.setenv("GATEWAY_CONFIG", str(GATEWAY / "app/config/config.yaml"))
    monkeypatch.setenv("MEALIE_HOUSEHOLD_ROUTE", f"{ROUTE}={URL}")
    monkeypatch.setenv("MEALIE_GROUP_SLUG", "the-group")
    monkeypatch.setenv("MEALIE_HOUSEHOLD_SLUG", "the-household")
    return module(CHECKS)


USER = {"username": "agent-household", "admin": True, "group": "The Group", "household": "The Household"}


def gateway(user=USER, extra=(), error=False, reached=False):
    """The gateway with the rule of the route, in front of a server."""
    tools = [{"name": t["name"]} for t in dump()["tools"]] + [{"name": n} for n in extra]

    def request(key, method, params, headers=None, url=""):
        assert url == URL
        if key != "probe":
            return 401, "no key"
        if method == "tools/list":
            return 200, {"result": {"tools": tools}}
        if params["name"] != "get_current_user" and not reached:
            return 400, {"error": {"message": "unknown resource"}}
        return 200, {"result": {"isError": error, "content": [{"type": "text", "text": json.dumps(user)}]}}
    return request


@pytest.mark.parametrize(("change", "fails"), [
    ({}, 0),
    ({"extra": ["new_tool"]}, 1),
    # The token of another user, or of one that is not an admin.
    ({"user": {**USER, "username": "someone"}}, 1),
    ({"user": {**USER, "admin": False}}, 1),
    # A slug of the egress check that is not the one of the user.
    ({"user": {**USER, "group": "Another Group"}}, 1),
    ({"user": {**USER, "household": "Another"}}, 1),
    # A token that Mealie refuses.
    ({"error": True}, 2),
    # A write that gets through the gateway.
    ({"reached": True}, 2),
])
def test_the_probe_of_the_route(probe, monkeypatch, capsys, change, fails):
    monkeypatch.setattr(probe, "mcp_request", gateway(**change))
    probe.mealie_household("mcp-gateway", "probe")
    assert probe.failures == fails
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == f"{ROUTE} result={'failed' if fails else 'ok'}"
    for word in ("the-group", "The Group", "the-household", "The Household", "someone"):
        assert word not in out


def test_the_probe_wants_the_slugs_and_waits_for_its_key(probe, monkeypatch, capsys):
    monkeypatch.setattr(probe, "mcp_request", gateway())
    monkeypatch.setattr(probe, "MEALIE_GROUP_SLUG", "")
    probe.mealie_household("mcp-gateway", "probe")
    assert probe.failures == 1
    probe.mealie_household("mcp-gateway", probe.PENDING)
    assert capsys.readouterr().out.splitlines()[-1] == f"{ROUTE} result=skipped"


def test_the_probe_has_the_route_the_user_and_the_slugs():
    job = docs(PROBE)[0]
    (check,) = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    env = {e["name"]: e for e in check["env"]}
    assert env["MEALIE_HOUSEHOLD_ROUTE"]["value"] == f"{ROUTE}={URL}"
    assert env["MEALIE_USER"]["value"] == "agent-household"
    for name, key in (("MEALIE_GROUP_SLUG", "GROUP_SLUG"), ("MEALIE_HOUSEHOLD_SLUG", "HOUSEHOLD_SLUG")):
        # Optional: the other rows of the probe run without the Secret.
        assert env[name]["valueFrom"]["secretKeyRef"] == {
            "name": "mealie-mcp-egress-check", "key": key, "optional": True}
