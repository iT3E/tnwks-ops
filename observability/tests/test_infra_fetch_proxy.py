"""The fetch proxy of the infra agent (Design Doc of effort 0007 in
tnwks-coe, sections 4.2.5 and 4.2.8, and section 5.4: a proxy for each
domain with web access): web_fetch of infra leaves through one Envoy proxy
in agents-infra, to port 443 of a public address, with its host log in this
trust domain. One site inside is open too, the ski planner, by its name.

- The proxy is the proxy of the household with the names of infra: the
  same Envoy file but for the ski planner, the same pod, and its network
  policy lets in the infra agent pod only, and lets out port 443 of a
  public address and the pod of the ski planner only. The Docker case
  runs the Envoy file.
- The infra agent sends web fetch to it (useTrustedEnvProxy, and the proxy
  env on the gateway container only), and its own network policy reaches
  the proxy and no web site.
- The log of host names stays on the pod.

The checks of the proxy files are the checks of the household proxy
(test_household_fetch_proxy.py), on the files of infra, each with its
planted breaks there.
"""

import copy
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import test_household_fetch_proxy as household
import yaml
from test_main_fetch_proxy import no_proxy

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
INFRA = AGENTS / "infra"
PROXY = INFRA / "fetch-proxy/app"
AGENT = INFRA / "agent/app"
CONFIG = INFRA / "agent/config/openclaw.json"
PROXY_URL = "http://fetch-proxy.agents-infra.svc.cluster.local:8080"
# A preference only: the pod still starts when worker 1 is away.
WORKER_1 = {"nodeAffinity": {"preferredDuringSchedulingIgnoredDuringExecution": [
    {"weight": 100, "preference": {"matchExpressions": [
        {"key": "kubernetes.io/hostname", "operator": "In", "values": ["homelab-wsl-worker-1"]}]}}]}}


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def kind(path: Path, name: str) -> dict:
    (found,) = [d for d in docs(path) if d["kind"] == name]
    return found


def load() -> dict:
    (policy,) = docs(PROXY / "networkpolicy.yaml")
    return {
        "envoy": yaml.safe_load((PROXY / "envoy.yaml").read_text()),
        "policy": policy,
        "config": json.loads(CONFIG.read_text()),
        "agent_policy": kind(AGENT / "networkpolicy.yaml", "CiliumNetworkPolicy"),
    }


def lets_in_the_infra_agent_only(h):
    spec = h["policy"]["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "fetch-proxy"}}
    sources = [r.get("fromEndpoints") or r.get("fromEntities") for r in spec["ingress"]]
    # The agent pod, and the pages of the Browserless spike
    # (test_infra_native_browser.py), of its copy at site 2 too, by the name
    # of that cluster (test_browserless_site2.py).
    assert sources == [[household.peer("agents-infra", "agent"),
                        household.peer("ai", "browserless-site2", household.PEER)], ["host"]]
    for rule in spec["ingress"]:
        assert rule["toPorts"] == [{"ports": [{"port": "8080", "protocol": "TCP"}]}]
    assert "ingressDeny" not in spec


def the_agent_reaches_the_proxy_and_no_web_site(h):
    egress = h["agent_policy"]["spec"]["egress"]
    proxy = [r for r in egress if r.get("toEndpoints") == [household.peer("agents-infra", "fetch-proxy")]]
    assert len(proxy) == 1, "one rule to the proxy of infra"
    (rule,) = proxy
    assert rule["toPorts"] == [{"ports": [{"port": "8080", "protocol": "TCP"}]}]
    for r in egress:
        assert not {"toCIDR", "toCIDRSet", "toEntities", "toServices"} & set(r), r
    # The Telegram API, the Brave search API (web_search of the gateway) and
    # the Web Push service of the Control UI only.
    names = [f["matchName"] for r in egress for f in r.get("toFQDNs", [])]
    assert names == ["api.telegram.org", "api.search.brave.com", "fcm.googleapis.com", "kms.us-west-2.amazonaws.com"]
    assert not [f for r in egress for f in r.get("toFQDNs", []) if "matchPattern" in f]


# The one site inside (docs/apps/browserless.md): the exact name of the ski
# planner, over plain HTTP, to its pod at site 2.
SKI = "ski.internal.tnwks.us"
# With the port: Chrome turns http with no port into https, which stays refused.
SKI_SITE = f"{SKI}:8080"
SKI_ROUTE = {"match": {"prefix": "/", "headers": [{"name": ":authority", "string_match": {"exact": SKI_SITE}}]},
             "route": {"cluster": "ski-planner"}}
SKI_CLUSTER = {
    "name": "ski-planner", "connect_timeout": "10s", "type": "STRICT_DNS", "dns_lookup_family": "V4_ONLY",
    "load_assignment": {"cluster_name": "ski-planner", "endpoints": [{"lb_endpoints": [{"endpoint": {"address": {
        "socket_address": {"address": "ski-planner.ski-planner.svc.cluster.local", "port_value": 8080}}}}]}]}}
SKI_EGRESS = {"toEndpoints": [household.peer("ski-planner", "ski-planner", household.PEER)],
              "toPorts": [{"ports": [{"port": "8080", "protocol": "TCP"}]}]}


def routes(h) -> list[dict]:
    (host,) = household.manager(h["envoy"])["route_config"]["virtual_hosts"]
    return host["routes"]


def opens_the_ski_planner_and_no_other_site_inside(h):
    assert routes(h).count(SKI_ROUTE) == 1
    # Before the refusal of each plain request, after the two of CONNECT.
    assert routes(h).index(SKI_ROUTE) == len(routes(h)) - 2
    clusters = h["envoy"]["static_resources"]["clusters"]
    assert len(clusters) == 2 and clusters[1] == SKI_CLUSTER
    assert h["policy"]["spec"]["egress"][1:] == [SKI_EGRESS]
    allowed = h["config"]["browser"]["ssrfPolicy"]
    assert allowed == {"allowedHostnames": ["browserless-site2.ai.svc.cluster.local", SKI]}


def without_the_ski_planner(h) -> dict:
    """The rest must meet the checks of the household. Only the exact entries
    above go, so a wider one stays and fails there."""
    h = copy.deepcopy(h)
    for entries, ours in ((routes(h), SKI_ROUTE), (h["envoy"]["static_resources"]["clusters"], SKI_CLUSTER),
                          (h["policy"]["spec"]["egress"], SKI_EGRESS)):
        if ours in entries:
            entries.remove(ours)
    return h


def run(check, h):
    check(h if check is opens_the_ski_planner_and_no_other_site_inside else without_the_ski_planner(h))


# The checks of the household proxy that read the proxy files and the
# config only, and the three of infra.
CHECKS = [household.connect_on_443_only, household.drops_each_address_inside, household.logs_the_host_only,
          household.lets_out_443_of_a_public_address_only, household.web_fetch_goes_to_the_proxy,
          lets_in_the_infra_agent_only, the_agent_reaches_the_proxy_and_no_web_site,
          opens_the_ski_planner_and_no_other_site_inside]


@pytest.mark.parametrize("check", CHECKS, ids=[c.__name__ for c in CHECKS])
def test_the_check_holds_in_git(check):
    run(check, load())


def _ingress_from(namespace, name, cluster=household.CLUSTER):
    def change(h):
        h["policy"]["spec"]["ingress"][0]["fromEndpoints"].append(household.peer(namespace, name, cluster))
    return change


def _agent_egress(rule):
    def change(h):
        h["agent_policy"]["spec"]["egress"].append(rule)
    return change


HOUSEHOLD_CHECKS = set(CHECKS[:5])
BREAKS = [b for b in household.BREAKS if b[1] in HOUSEHOLD_CHECKS] + [
    ("the browser lets in", lets_in_the_infra_agent_only, _ingress_from("ai", "playwright-mcp")),
    ("a household pod lets in", lets_in_the_infra_agent_only, _ingress_from("agents-household", "agent")),
    ("the sandbox of infra lets in", lets_in_the_infra_agent_only, _ingress_from("agents-infra", "openshell-sandbox")),
    ("an agent pod of site 2 lets in", lets_in_the_infra_agent_only,
     _ingress_from("agents-infra", "agent", household.PEER)),
    ("the whole cluster lets in", lets_in_the_infra_agent_only,
     lambda h: h["policy"]["spec"]["ingress"].append({"fromEntities": ["cluster"]})),
    ("the agent reaches the web direct", the_agent_reaches_the_proxy_and_no_web_site,
     _agent_egress({"toEntities": ["world"], "toPorts": [{"ports": [{"port": "443", "protocol": "TCP"}]}]})),
    ("the agent reaches a web site direct", the_agent_reaches_the_proxy_and_no_web_site,
     _agent_egress({"toFQDNs": [{"matchName": "search.brave.com"}],
                    "toPorts": [{"ports": [{"port": "443", "protocol": "TCP"}]}]})),
    ("the agent reaches the household proxy", the_agent_reaches_the_proxy_and_no_web_site,
     lambda h: [r.__setitem__("toEndpoints", [household.peer("agents-household", "fetch-proxy")])
                for r in h["agent_policy"]["spec"]["egress"]
                if r.get("toEndpoints") == [household.peer("agents-infra", "fetch-proxy")]]),
    ("each name inside sent to the ski planner's route", household.connect_on_443_only,
     lambda h: routes(h).__setitem__(-2, {**SKI_ROUTE, "match": {"prefix": "/"}})),
    ("a second site inside", household.connect_on_443_only,
     lambda h: routes(h).insert(2, {"match": {"prefix": "/", "headers": [
         {"name": ":authority", "string_match": {"suffix": ".internal.tnwks.us"}}]},
         "route": {"cluster": "ski-planner"}})),
    ("the whole namespace of the ski planner let out", household.lets_out_443_of_a_public_address_only,
     lambda h: h["policy"]["spec"]["egress"][1]["toEndpoints"][0]["matchLabels"].pop("app.kubernetes.io/name")),
    ("the ski route to another Service", opens_the_ski_planner_and_no_other_site_inside,
     lambda h: h["envoy"]["static_resources"]["clusters"][1]["load_assignment"]["endpoints"][0]["lb_endpoints"][0][
         "endpoint"]["address"]["socket_address"].__setitem__("address", "home-assistant.home.svc.cluster.local")),
    ("a private network for the browser", opens_the_ski_planner_and_no_other_site_inside,
     lambda h: h["config"]["browser"]["ssrfPolicy"].__setitem__("dangerouslyAllowPrivateNetwork", True)),
    ("another host for the browser", opens_the_ski_planner_and_no_other_site_inside,
     lambda h: h["config"]["browser"]["ssrfPolicy"]["allowedHostnames"].append("ha.internal.tnwks.us")),
]


@pytest.mark.parametrize(("name", "check", "change"), BREAKS, ids=[b[0] for b in BREAKS])
def test_a_planted_break_fails_its_check(name, check, change):
    h = copy.deepcopy(load())
    change(h)
    with pytest.raises(AssertionError):
        run(check, h)


def test_each_check_has_a_planted_break():
    assert {b[1] for b in BREAKS} == set(CHECKS)


def test_the_proxy_is_the_proxy_of_the_household_with_the_names_of_infra():
    """The Envoy file (but the ski planner), the pod and the Service are those
    of the household proxy; the Docker case below runs
    the Envoy file."""
    other = AGENTS / "household/fetch-proxy"
    assert without_the_ski_planner(load())["envoy"] == yaml.safe_load((other / "app/envoy.yaml").read_text())
    ours = docs(PROXY / "deployment.yaml")
    pod = next(d for d in ours if d["kind"] == "Deployment")["spec"]["template"]["spec"]
    # The one difference: worker 1 if it can, for the memory of worker 2.
    assert pod.pop("affinity") == WORKER_1
    assert ours == docs(other / "app/deployment.yaml")
    assert yaml.safe_load((PROXY / "kustomization.yaml").read_text()) == \
        yaml.safe_load((other / "app/kustomization.yaml").read_text())
    (ks,) = docs(INFRA / "fetch-proxy/ks.yaml")
    (theirs,) = docs(other / "ks.yaml")
    assert json.loads(json.dumps(ks).replace("infra", "household")) == theirs
    assert "./fetch-proxy/ks.yaml" in yaml.safe_load((INFRA / "kustomization.yaml").read_text())["resources"]
    service = kind(PROXY / "deployment.yaml", "Service")
    assert f'http://{service["metadata"]["name"]}.agents-infra.svc.cluster.local:{service["spec"]["ports"][0]["port"]}' \
        == PROXY_URL


def test_the_log_of_host_names_stays_on_the_pod():
    """As the proxies of main and the household (the owner's decision of
    2026-11-19): no log label on the pod or the namespace. The rules of the
    two log agents are checked in test_main_fetch_proxy.py."""
    deploy = kind(PROXY / "deployment.yaml", "Deployment")
    labels = deploy["spec"]["template"]["metadata"]["labels"]
    assert not any(k.startswith(("logs.home.arpa/", "openshell.ai/")) for k in labels)
    namespace = kind(INFRA / "namespace.yaml", "Namespace")
    assert not any(k.startswith("logs.home.arpa/") for k in namespace["metadata"].get("labels", {}))


def proxy_env() -> dict[str, str]:
    k = yaml.safe_load((AGENT / "kustomization.yaml").read_text())
    (generated,) = [g for g in k["configMapGenerator"] if g["name"] == "agent-fetch-proxy"]
    return dict(line.split("=", 1) for line in generated["literals"])


def test_the_gateway_sends_web_fetch_to_the_proxy_and_each_other_call_direct():
    env = proxy_env()
    assert set(env) == {"HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"}
    assert env["HTTPS_PROXY"] == env["HTTP_PROXY"] == PROXY_URL
    entries = env["NO_PROXY"].split(",")
    assert "*" not in entries and all(e.strip() == e and e for e in entries)
    config = CONFIG.read_text()
    hosts = {urlsplit(u).hostname for u in re.findall(r'"(https?://[^"]+)"', config)}
    assert {"litellm-app.ai.svc.cluster.local", "openshell.agents-infra.svc.cluster.local",
            "alloy.monitoring.svc.cluster.local", "mcp-gateway.ai.svc.cluster.local"} <= hosts
    # Web Push goes direct from the gateway process, which does not use
    # HTTPS_PROXY for it (the agent network policy), so it needs no entry. KMS
    # neither: only the sops process of the seal plugin calls it, and the
    # plugin gives that process no proxy variable.
    hosts |= {f["matchName"] for r in load()["agent_policy"]["spec"]["egress"] for f in r.get("toFQDNs", [])} - {
        "fcm.googleapis.com", "kms.us-west-2.amazonaws.com"}
    hosts |= {"localhost", "127.0.0.1", urlsplit(PROXY_URL).hostname}
    for host in hosts:
        assert no_proxy(host, entries), host
    for host in ("example.com", "telegram.org", "search.brave.com", "evil-api.telegram.org.example.com"):
        assert not no_proxy(host, entries), host


def test_only_the_gateway_container_gets_the_proxy_env():
    pod = kind(AGENT / "deployment.yaml", "Deployment")["spec"]["template"]["spec"]
    users = [c["name"] for c in pod["initContainers"] + pod["containers"]
             if {"configMapRef": {"name": "agent-fetch-proxy"}} in c.get("envFrom", [])]
    assert users == ["agent"]
    assert "PROXY" not in json.dumps([c.get("env", []) for c in pod["initContainers"] + pod["containers"]])


def test_web_fetch_is_in_the_sandbox_sessions_too():
    c = json.loads(CONFIG.read_text())
    assert "web_fetch" in c["tools"]["sandbox"]["tools"]["alsoAllow"]


def test_the_ski_planner_has_the_same_global_service_on_both_sites_and_lets_the_proxy_in():
    app = ROOT / "kubernetes/apps/ski-planner"
    (here,), (there,) = docs(app / "app/service.yaml"), docs(app / "service-site1/app/service.yaml")
    assert here == there
    assert here["metadata"]["annotations"] == {"service.cilium.io/global": "true"}
    (policy,) = [d["spec"] for d in docs(app / "networkpolicy.yaml")
                 if d["metadata"]["name"] == "ski-planner-infra-browser"]
    assert policy == {
        "endpointSelector": {"matchLabels": {"app.kubernetes.io/name": "ski-planner"}},
        "ingress": [{"fromEndpoints": [household.peer("agents-infra", "fetch-proxy", household.PEER)],
                     "toPorts": [{"ports": [{"port": "8080", "protocol": "TCP"}]}]}]}


# The app in the lab: an Envoy that answers each request with "ski".
APP = {"static_resources": {"listeners": [{
    "name": "app", "address": {"socket_address": {"address": "0.0.0.0", "port_value": 8080}},
    "filter_chains": [{"filters": [{"name": "envoy.filters.network.http_connection_manager", "typed_config": {
        "@type": "type.googleapis.com/envoy.extensions.filters.network."
                 "http_connection_manager.v3.HttpConnectionManager",
        "stat_prefix": "app",
        "route_config": {"virtual_hosts": [{"name": "any", "domains": ["*"], "routes": [
            {"match": {"prefix": "/"}, "direct_response": {"status": 200, "body": {"inline_string": "ski"}}}]}]},
        "http_filters": [{"name": "envoy.filters.http.router", "typed_config": {
            "@type": "type.googleapis.com/envoy.extensions.filters.http.router.v3.Router"}}]}}]}]}]}}


def get(name: str) -> str:
    return f"GET http://{name}/ HTTP/1.1\r\nHost: {name}\r\nConnection: close\r\n\r\n"


def connect(target: str) -> str:
    return f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n"


def docker(*args: str) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=300, check=False)
    assert result.returncode == 0, result.stderr[-3000:]
    return result.stdout.strip()


def wait_for_start(container: str) -> None:
    """Follow the log until Envoy starts its workers, at most a minute."""
    log = subprocess.Popen(["docker", "logs", "-f", container],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    limit = threading.Timer(60, log.kill)
    limit.start()
    seen = []
    try:
        for line in log.stdout:
            seen.append(line)
            if "starting workers" in line:
                return
        pytest.fail("Envoy did not start: " + "".join(seen)[-3000:])
    finally:
        limit.cancel()
        log.kill()
        log.wait()


def ask(port: int, request: str) -> str:
    """The status, and "ski" when the app answered. Empty with no answer."""
    answer = b""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=15) as s:
            s.sendall(request.encode())
            while b"\r\n\r\n" not in answer or answer.startswith(b"HTTP/1.1 200"):
                part = s.recv(4096)
                if not part:
                    break
                answer += part
    except OSError:
        return ""
    head, _, body = answer.decode().partition("\r\n\r\n")
    return " ".join([*head.split(" ")[1:2], *(["ski"] if "ski" in body else [])])


def test_the_real_proxy_opens_the_ski_planner_and_refuses_the_rest_inside(tmp_path):
    if not shutil.which("docker"):
        if os.environ.get("CI"):
            pytest.fail("Docker is needed to run the proxy")
        pytest.skip("docker not installed")
    deployment = next(d for d in docs(PROXY / "deployment.yaml") if d["kind"] == "Deployment")
    image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
    # The user of the image is not the user of the test.
    tmp_path.chmod(0o755)
    for name, text in (("app", json.dumps(APP)), ("proxy", (PROXY / "envoy.yaml").read_text())):
        (tmp_path / f"{name}.yaml").write_text(text)
        (tmp_path / f"{name}.yaml").chmod(0o644)

    def envoy(name, *options):
        started.append(docker("run", "-d", "--network", lab, *options, "-v",
                              f"{tmp_path}/{name}.yaml:/lab/envoy.yaml:ro", image, "-c", "/lab/envoy.yaml"))
        wait_for_start(started[-1])
        return started[-1]

    lab = f"ski-lab-{uuid.uuid4().hex[:8]}"
    started = []
    docker("network", "create", lab)
    try:
        # The app also has names that must stay closed, so a refusal is one
        # of the proxy and not of a name that does not exist.
        envoy("app", "--network-alias", "ski-planner.ski-planner.svc.cluster.local",
              "--network-alias", SKI, "--network-alias", "ha.internal.tnwks.us")
        proxy = envoy("proxy", "-p", "127.0.0.1::8080")
        port = int(docker("port", proxy, "8080/tcp").splitlines()[0].rsplit(":", 1)[1])
        # The workers may need a moment more than their log line.
        assert any(ask(port, get(SKI_SITE)) == "200 ski" for _ in range(50))
        for name in ("ha.internal.tnwks.us", "ha.internal.tnwks.us:8080", SKI, f"{SKI}:80", f"x.{SKI_SITE}",
                     f"{SKI}.example.com:8080", "192.168.1.1", "192.168.1.1:8080",
                     "ski-planner.ski-planner.svc.cluster.local:8080"):
            assert ask(port, get(name)) == "403", name
        assert ask(port, connect("ha.internal.tnwks.us:443")) == "503"
        assert ask(port, connect(f"{SKI}:443")) == "503"
        assert ask(port, connect(f"{SKI}:8080")) == "403"
    finally:
        for container in started:
            subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=False)
        subprocess.run(["docker", "network", "rm", lab], capture_output=True, check=False)
