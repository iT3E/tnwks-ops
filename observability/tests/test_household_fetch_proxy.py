"""The household fetch proxy (Design Doc of effort 0007 in tnwks-coe, section
4.2.5, control 10): web fetch and the browser of each household agent leave
through one Envoy proxy in agents-household, to port 443 of a public address
only.

- The proxy takes a CONNECT to a host name on port 443 and nothing else,
  drops each address inside after its own DNS lookup, and logs the host only.
- Its network policy lets in the household agent pod, the browser server
  and Browserless (the household profile of the native browser) only, and lets out port 443 of a public address only: the same ranges, a
  second wall.
- The household config sends web fetch to the proxy (useTrustedEnvProxy).
- The browser server (playwright-mcp in ai) gives each MCP session its own
  context (--isolated), sends each page to one proxy, and its network policy
  lets it reach that proxy and no other pod. It is the browser server of
  main until the cutover, which points it at the household proxy.

The household proxy is a copy of the proxy of main (task 6.2 of the plan of
effort 0007). Until it is in git, each check reads the proxy of main, the
one it copies, and the household config. So the checks run
now, and each has planted breaks. The Docker case of the proxy stays in
test_main_fetch_proxy.py, on the same Envoy file.
"""

import copy
import json
import re
from pathlib import Path

import pytest
import yaml
from test_main_fetch_proxy import MUST_BLOCK, REFUSED, TAKEN, cluster_ranges, covered, nets

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
HOUSEHOLD_PROXY = AGENTS / "household/fetch-proxy/app"
BUILT = (HOUSEHOLD_PROXY / "envoy.yaml").exists()
PROXY = HOUSEHOLD_PROXY if BUILT else AGENTS / "main/fetch-proxy/app"
NAMESPACE = "agents-household" if BUILT else "agents-main"
PROXY_URL = f"http://fetch-proxy.{NAMESPACE}.svc.cluster.local:8080"
CONFIG = AGENTS / "household/agent/config/openclaw.json"
BROWSER = ROOT / "kubernetes/apps/ai/playwright-mcp/app"
# The browser server is the one of main until the cutover of effort 0007
# (WS8): it sends each page to the proxy of main, and the cutover points it
# at the household proxy. The browser check reads the proxy it points at now.
BROWSER_NAMESPACE = ("agents-household" if "fetch-proxy.agents-household." in (BROWSER / "helmrelease.yaml").read_text()
                     else "agents-main")
CLUSTER = "${CLUSTER_NAME}"
PEER = "${PEER_CLUSTER_NAME}"


def load() -> dict:
    (policy,) = [d for d in yaml.safe_load_all((PROXY / "networkpolicy.yaml").read_text()) if d]
    (browser,) = [d for d in yaml.safe_load_all((BROWSER / "networkpolicy.yaml").read_text()) if d]
    release = yaml.safe_load((BROWSER / "helmrelease.yaml").read_text())
    return {
        "envoy": yaml.safe_load((PROXY / "envoy.yaml").read_text()),
        "policy": policy,
        "config": json.loads(CONFIG.read_text()),
        "browser_policy": browser,
        "release": release,
    }


def manager(envoy: dict) -> dict:
    (listener,) = envoy["static_resources"]["listeners"]
    (chain,) = listener["filter_chains"]
    (hcm,) = chain["filters"]
    return hcm["typed_config"]


def dns_cache(envoy: dict) -> dict:
    (dfp,) = [f for f in manager(envoy)["http_filters"]
              if f["name"] == "envoy.filters.http.dynamic_forward_proxy"]
    return dfp["typed_config"]["dns_cache_config"]


def filtered(envoy: dict) -> list[str]:
    return [f'{r["address_prefix"]}/{r["prefix_len"]}'
            for r in dns_cache(envoy)["resolved_address_filter"]["ranges"]]


def browser_args(release: dict) -> list[str]:
    (controller,) = release["spec"]["values"]["controllers"].values()
    (container,) = controller["containers"].values()
    return container["args"]


def peer(namespace: str, name: str, cluster: str = CLUSTER) -> dict:
    return {"matchLabels": {"io.kubernetes.pod.namespace": namespace, "app.kubernetes.io/name": name,
                            "io.cilium.k8s.policy.cluster": cluster}}


# The checks. Each takes the files of load() and raises AssertionError when
# it does not hold.


def connect_on_443_only(h):
    (host,) = manager(h["envoy"])["route_config"]["virtual_hosts"]
    sent = [r for r in host["routes"] if "route" in r]
    assert len(sent) == 1, "one route goes on: the CONNECT to port 443"
    (route,) = sent
    assert route["match"]["connect_matcher"] == {}
    (header,) = route["match"]["headers"]
    assert header["name"] == ":authority"
    regex = header["string_match"]["safe_regex"]["regex"]
    for authority in TAKEN:
        assert re.fullmatch(regex, authority), authority
    for authority in REFUSED:
        assert not re.fullmatch(regex, authority), authority
    for r in host["routes"]:
        if r is not route:
            assert r["direct_response"] == {"status": 403}


def drops_each_address_inside(h):
    cache = dns_cache(h["envoy"])
    assert cache["dns_lookup_family"] == "V4_ONLY"
    assert not cache["resolved_address_filter"].get("invert_match")
    ranges = nets(filtered(h["envoy"]))
    for r in nets(MUST_BLOCK) + cluster_ranges():
        assert covered(r, ranges), r


def logs_the_host_only(h):
    (log,) = manager(h["envoy"])["access_log"]
    fields = log["typed_config"]["log_format"]["json_format"]
    assert fields["host"] == "%REQ(:AUTHORITY)%"
    assert not any("PATH" in v or "QUERY" in v for v in fields.values()), fields
    assert "admin" not in h["envoy"]


def lets_in_the_household_agent_and_the_browser_only(h):
    spec = h["policy"]["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "fetch-proxy"}}
    sources = [r.get("fromEndpoints") or r.get("fromEntities") for r in spec["ingress"]]
    # Browserless of this site, and its copy at site 2 by the name of that
    # cluster (test_browserless_site2.py).
    assert sources == [[peer(NAMESPACE, "agent"), peer("ai", "playwright-mcp"), peer("ai", "browserless"),
                        peer("ai", "browserless-site2", PEER)], ["host"]]
    assert "ingressDeny" not in spec


def lets_out_443_of_a_public_address_only(h):
    spec = h["policy"]["spec"]
    assert len(spec["egress"]) == 1, "one way out"
    (rule,) = spec["egress"]
    assert set(rule) == {"toCIDRSet", "toPorts"}
    assert rule["toPorts"] == [{"ports": [{"port": "443", "protocol": "TCP"}]}]
    (cidr,) = rule["toCIDRSet"]
    assert cidr["cidr"] == "0.0.0.0/0"
    excepted = nets(cidr["except"])
    for r in nets(MUST_BLOCK) + cluster_ranges():
        assert covered(r, excepted), r
    assert sorted(cidr["except"]) == sorted(r for r in filtered(h["envoy"]) if ":" not in r)
    assert "egressDeny" not in spec


# The size limits of web fetch, the only keys beside the two of the proxy:
# they change how much of a page the agent reads, not where the fetch goes.
FETCH_SIZE_KEYS = {"maxChars", "maxCharsCap"}


def web_fetch_goes_to_the_proxy(h):
    fetch = dict(h["config"]["tools"]["web"]["fetch"])
    for key in FETCH_SIZE_KEYS & set(fetch):
        value = fetch.pop(key)
        assert isinstance(value, int) and not isinstance(value, bool) and 100 <= value <= 40000, (key, value)
    assert fetch == {"enabled": True, "useTrustedEnvProxy": True}


def the_browser_sends_each_page_to_the_proxy(h):
    args = browser_args(h["release"])
    assert "--isolated" in args
    url = f"http://fetch-proxy.{BROWSER_NAMESPACE}.svc.cluster.local:8080"
    assert [a for a in args if a.startswith("--proxy-server")] == [f"--proxy-server={url}"]
    egress = h["browser_policy"]["spec"]["egress"]
    proxy_rules = [r for r in egress if r.get("toEndpoints") == [peer(BROWSER_NAMESPACE, "fetch-proxy")]]
    (rule,) = proxy_rules
    assert rule["toPorts"] == [{"ports": [{"port": "8080", "protocol": "TCP"}]}]
    for r in egress:
        assert not {"toCIDR", "toCIDRSet", "toEntities", "toServices", "toFQDNs"} & set(r), r
    names = [d["matchName"] for r in egress for p in r.get("toPorts", []) for d in p.get("rules", {}).get("dns", [])]
    assert names == [f"fetch-proxy.{BROWSER_NAMESPACE}.svc.cluster.local"]
    assert len(egress) == 2


CHECKS = [connect_on_443_only, drops_each_address_inside, logs_the_host_only,
          lets_in_the_household_agent_and_the_browser_only, lets_out_443_of_a_public_address_only,
          web_fetch_goes_to_the_proxy, the_browser_sends_each_page_to_the_proxy]


@pytest.mark.parametrize("check", CHECKS, ids=[c.__name__ for c in CHECKS])
def test_the_check_holds_in_git(check):
    check(load())


def _route(h):
    return next(r for r in manager(h["envoy"])["route_config"]["virtual_hosts"][0]["routes"] if "route" in r)


def _authority(regex):
    def change(h):
        _route(h)["match"]["headers"][0]["string_match"]["safe_regex"]["regex"] = regex
    return change


def _drop_range(prefix):
    def change(h):
        cache = dns_cache(h["envoy"])
        cache["resolved_address_filter"]["ranges"] = [
            r for r in cache["resolved_address_filter"]["ranges"] if r["address_prefix"] != prefix]
    return change


def _log_field(name, value):
    def change(h):
        manager(h["envoy"])["access_log"][0]["typed_config"]["log_format"]["json_format"][name] = value
    return change


def _ingress_from(namespace, name, cluster=CLUSTER):
    def change(h):
        h["policy"]["spec"]["ingress"][0]["fromEndpoints"].append(peer(namespace, name, cluster))
    return change


def _egress_except_drop(cidr):
    def change(h):
        rule = h["policy"]["spec"]["egress"][0]["toCIDRSet"][0]
        rule["except"] = [c for c in rule["except"] if c != cidr]
    return change


def _egress_port(port):
    def change(h):
        h["policy"]["spec"]["egress"][0]["toPorts"] = [{"ports": [{"port": port, "protocol": "TCP"}]}]
    return change


def _fetch(value):
    def change(h):
        h["config"]["tools"]["web"]["fetch"] = value
    return change


def _args(transform):
    def change(h):
        (controller,) = h["release"]["spec"]["values"]["controllers"].values()
        (container,) = controller["containers"].values()
        container["args"] = transform(container["args"])
    return change


def _browser_egress(rule):
    def change(h):
        h["browser_policy"]["spec"]["egress"].append(rule)
    return change


BREAKS = [
    ("a CONNECT to port 80", connect_on_443_only, _authority(r"[a-z0-9.-]+:(443|80)")),
    ("a CONNECT to an address", connect_on_443_only, _authority(r".+:443")),
    ("a plain request sent on", connect_on_443_only,
     lambda h: manager(h["envoy"])["route_config"]["virtual_hosts"][0]["routes"].__setitem__(
         -1, {"match": {"prefix": "/"}, "route": {"cluster": "dynamic_forward_proxy_cluster"}})),
    ("the home network not dropped", drops_each_address_inside, _drop_range("192.168.0.0")),
    ("the link-local range not dropped", drops_each_address_inside, _drop_range("169.254.0.0")),
    ("the filter inverted", drops_each_address_inside,
     lambda h: dns_cache(h["envoy"])["resolved_address_filter"].__setitem__("invert_match", True)),
    ("the path in the log", logs_the_host_only, _log_field("path", "%REQ(:PATH)%")),
    ("an admin port", logs_the_host_only, lambda h: h["envoy"].__setitem__("admin", {"address": {}})),
    ("the coordinator's sandbox lets in", lets_in_the_household_agent_and_the_browser_only,
     _ingress_from(NAMESPACE, "openshell-sandbox")),
    ("a pod of finance lets in", lets_in_the_household_agent_and_the_browser_only,
     _ingress_from("agents-finance", "agent")),
    ("an agent pod of site 2 lets in", lets_in_the_household_agent_and_the_browser_only,
     _ingress_from(NAMESPACE, "agent", PEER)),
    ("the whole cluster lets in", lets_in_the_household_agent_and_the_browser_only,
     lambda h: h["policy"]["spec"]["ingress"].append({"fromEntities": ["cluster"]})),
    ("the home network let out", lets_out_443_of_a_public_address_only, _egress_except_drop("192.168.0.0/16")),
    ("port 22 let out", lets_out_443_of_a_public_address_only, _egress_port("22")),
    ("a second way out", lets_out_443_of_a_public_address_only,
     lambda h: h["policy"]["spec"]["egress"].append({"toEntities": ["world"]})),
    ("web fetch direct", web_fetch_goes_to_the_proxy, _fetch({"enabled": True})),
    ("web fetch over the size of the engine's own file", web_fetch_goes_to_the_proxy,
     _fetch({"enabled": True, "useTrustedEnvProxy": True, "maxCharsCap": 60000})),
    ("web fetch with a private host opened", web_fetch_goes_to_the_proxy,
     _fetch({"enabled": True, "useTrustedEnvProxy": True,
             "ssrfPolicy": {"allowedHostnames": ["finance.internal"]}})),
    ("the browser on one shared context", the_browser_sends_each_page_to_the_proxy,
     _args(lambda a: [x for x in a if x != "--isolated"])),
    ("the browser with no proxy", the_browser_sends_each_page_to_the_proxy,
     _args(lambda a: [x for x in a if not x.startswith("--proxy-server")])),
    ("the browser through another proxy", the_browser_sends_each_page_to_the_proxy,
     _args(lambda a: [x if not x.startswith("--proxy-server") else
                      "--proxy-server=http://fetch-proxy.agents-finance.svc.cluster.local:8080" for x in a])),
    ("the browser reaches the web direct", the_browser_sends_each_page_to_the_proxy,
     _browser_egress({"toEntities": ["world"], "toPorts": [{"ports": [{"port": "443", "protocol": "TCP"}]}]})),
    ("the browser reaches a finance pod", the_browser_sends_each_page_to_the_proxy,
     _browser_egress({"toEndpoints": [peer("agents-finance", "firefly-proxy")],
                      "toPorts": [{"ports": [{"port": "8081", "protocol": "TCP"}]}]})),
]


@pytest.mark.parametrize(("name", "check", "change"), BREAKS, ids=[b[0] for b in BREAKS])
def test_a_planted_break_fails_its_check(name, check, change):
    h = copy.deepcopy(load())
    change(h)
    with pytest.raises(AssertionError):
        check(h)


def test_each_check_has_a_planted_break():
    assert {b[1] for b in BREAKS} == set(CHECKS)


def test_the_stand_in_is_the_proxy_of_main_until_the_household_proxy_is_in_git():
    """Task 6.2 copies the proxy of main into agents-household. Until then
    each check reads the proxy of main; then the household one. The
    browser and its policy point at the household proxy from the cutover."""
    if BUILT:
        main = AGENTS / "main/fetch-proxy/app/envoy.yaml"
        if main.exists():
            assert yaml.safe_load((HOUSEHOLD_PROXY / "envoy.yaml").read_text()) == yaml.safe_load(main.read_text())
    else:
        assert PROXY == AGENTS / "main/fetch-proxy/app"
