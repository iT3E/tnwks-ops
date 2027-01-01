"""The tunnel config: a host with a rule of its own is on the public Gateway.

cloudflared takes the first rule that matches a host, so a rule of one host
comes before the wildcard rule. Its originServerName is that host: the Gateway
picks the listener by this name, and cloudflared checks the certificate against
it. The listeners and the routes are the ones that Flux applies
(edge_routes.py). A message names the first label of a host, and no value.
"""

import copy
import re

import edge_routes
import pytest
import yaml

SITE = "wsl"  # The one site with the tunnel.
CONFIG = edge_routes.ROOT / "kubernetes/apps/networking/cloudflared/app/configs/config.yaml"
PUBLIC_HOSTS = edge_routes.ROOT / "infrastructure/terraform/environments/prod/cloudflare/main.tf"
SERVICE = "https://edge-public.networking.svc.cluster.local:443"
GATEWAY = ("networking", "public")
SPACE = "kubernetes.io/metadata.name"


def matches(pattern: str, host: str) -> bool:
    """matchHost of cloudflared. A rule with no host matches each one."""
    return pattern in ("", "*", host) or (pattern.startswith("*.") and host.endswith(pattern[1:]))


def own_hosts(config: dict, domain: str) -> list[str]:
    hosts = [rule.get("hostname", "") for rule in config["ingress"]]
    return [h for h in hosts if h and h != domain and not h.startswith("*")]


def listeners(objects) -> dict[str, dict]:
    return {listener["hostname"]: listener for d in objects
            if d["kind"] == "Gateway" and (d["metadata"].get("namespace"), d["metadata"]["name"]) == GATEWAY
            for listener in d["spec"]["listeners"]}


def route_spaces(objects, hosts: set[str]) -> set[str]:
    """The namespaces with a route of one of these names on the public Gateway."""
    return {d["metadata"]["namespace"] for d in objects
            if d["kind"] == "HTTPRoute" and hosts & set(d["spec"].get("hostnames") or [])
            and any((p.get("namespace"), p["name"]) == GATEWAY for p in d["spec"].get("parentRefs") or [])}


def faults(config: dict, objects, public: set[str], domain: str, whole: str = "") -> set[str]:
    """`whole` is the domain in a folder where Flux replaces no variable."""
    rules, found = config["ingress"], set()
    if "noTLSVerify" in yaml.safe_dump(config):
        found.add("noTLSVerify")
    for host in own_hosts(config, domain):
        name = host.split(".")[0]
        rule = next(r for r in rules if r.get("hostname") == host)
        if next(r for r in rules if matches(r.get("hostname", ""), host)) is not rule:
            found.add(f"{name}: a rule before it takes the host")
        if sum(r.get("hostname") == host for r in rules) > 1:
            found.add(f"{name}: two rules")
        if set(rule) - {"hostname", "service", "originRequest"}:
            found.add(f"{name}: a key that this test does not read")
        if rule.get("service") != SERVICE:
            found.add(f"{name}: not the Service of the public Gateway")
        if rule.get("originRequest") != {"originServerName": host}:
            found.add(f"{name}: originRequest is not the server name of the host alone")
        if host.removesuffix(f".{domain}") not in public:
            found.add(f"{name}: no public DNS name")
        listener = listeners(objects).get(host)
        if not listener or (listener["protocol"], listener["port"]) != ("HTTPS", 443):
            found.add(f"{name}: no HTTPS listener")
        elif listener["allowedRoutes"]["namespaces"]["selector"]["matchLabels"][SPACE] \
                not in route_spaces(objects, {host, f"{host.removesuffix(domain)}{whole or domain}"}):
            found.add(f"{name}: no route that its listener admits")
    return found


def test_each_host_with_a_rule_of_its_own_is_on_the_public_gateway():
    values = edge_routes.settings(SITE)
    config = yaml.safe_load(edge_routes.substitute(CONFIG.read_text(encoding="utf-8"), values))
    block = re.search(r"tunnel_public_hosts = \[(.*?)\]", PUBLIC_HOSTS.read_text(encoding="utf-8"), re.DOTALL)[1]
    public = set(re.findall(r'^\s*"([a-z0-9-]+)",', block, re.MULTILINE))
    assert public
    # The key that stands for a name that is a variable in git.
    public = {"$" + "{SECRET_PREFIX}" if key == "unlisted" else key for key in public}
    whole = values["INTERNAL_DOMAIN"].removeprefix("internal.")
    assert faults(config, edge_routes.objects(SITE), public, values["SECRET_DOMAIN"], whole) == set()


# --- planted faults

HOST = "app.example.test"
OLD = {"service": "https://old.example.test:443", "originRequest": {"originServerName": "ingress.example.test"}}
GOOD = {
    "config": {"ingress": [
        {"hostname": "example.test", **OLD},
        {"hostname": HOST, "service": SERVICE, "originRequest": {"originServerName": HOST}},
        {"hostname": "*.example.test", **OLD},
        {"service": "http_status:404"},
    ]},
    "objects": [
        {"kind": "Gateway", "metadata": {"namespace": "networking", "name": "public"}, "spec": {"listeners": [
            {"name": "app", "hostname": HOST, "protocol": "HTTPS", "port": 443,
             "allowedRoutes": {"namespaces": {"selector": {"matchLabels": {SPACE: "apps"}}}}}]}},
        {"kind": "HTTPRoute", "metadata": {"namespace": "apps", "name": "app"}, "spec": {
            "hostnames": [HOST], "parentRefs": [{"namespace": "networking", "name": "public"}]}},
    ],
    "public": {"app"},
}


def last(d):
    d["config"]["ingress"].insert(2, d["config"]["ingress"].pop(1))


def twice(d):
    d["config"]["ingress"].insert(2, copy.deepcopy(d["config"]["ingress"][1]))


def own(d):
    return d["config"]["ingress"][1]


def spec(d, n):
    return d["objects"][n]["spec"]


PLANTED = {
    "after the wildcard": (last, "app: a rule before it takes the host"),
    "two rules": (twice, "app: two rules"),
    "a path": (lambda d: own(d).update(path="/a"), "app: a key that this test does not read"),
    "the old Service": (lambda d: own(d).update(service=OLD["service"]),
                        "app: not the Service of the public Gateway"),
    "another server name": (lambda d: own(d).update(originRequest=OLD["originRequest"]),
                            "app: originRequest is not the server name of the host alone"),
    "no server name": (lambda d: own(d).pop("originRequest"),
                       "app: originRequest is not the server name of the host alone"),
    "no check of the certificate": (lambda d: d["config"].update(originRequest={"noTLSVerify": True}),
                                    "noTLSVerify"),
    "no DNS name": (lambda d: d["public"].clear(), "app: no public DNS name"),
    "no listener": (lambda d: spec(d, 0).update(listeners=[]), "app: no HTTPS listener"),
    "a listener of another host": (lambda d: spec(d, 0)["listeners"][0].update(hostname="*.example.test"),
                                   "app: no HTTPS listener"),
    "no route": (lambda d: d["objects"].pop(1), "app: no route that its listener admits"),
    "a route of another namespace": (lambda d: d["objects"][1]["metadata"].update(namespace="other"),
                                     "app: no route that its listener admits"),
    "a route of another Gateway": (lambda d: spec(d, 1)["parentRefs"][0].update(name="internal"),
                                   "app: no route that its listener admits"),
}


def test_a_good_rule_has_no_fault():
    assert faults(**copy.deepcopy(GOOD), domain="example.test") == set()


@pytest.mark.parametrize(("plant", "fault"), PLANTED.values(), ids=PLANTED)
def test_a_planted_fault_is_found(plant, fault):
    made_up = copy.deepcopy(GOOD)
    plant(made_up)
    assert faults(**made_up, domain="example.test") == {fault}


def test_a_route_with_the_whole_name_counts():
    d = copy.deepcopy(GOOD)
    spec(d, 1).update(hostnames=["app.whole.test"])
    assert faults(**d, domain="example.test", whole="whole.test") == set()
    assert faults(**d, domain="example.test") == {"app: no route that its listener admits"}
