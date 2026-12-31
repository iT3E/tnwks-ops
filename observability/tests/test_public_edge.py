"""The public hosts have one way in: a tunnel rule for each host, to the
public Gateway.

No Ingress of either site has the class of the public controller, and the
tunnel (kubernetes/apps/networking/cloudflared/app/configs/config.yaml) has
exactly one rule for each name in tunnel_public_hosts. The tests with a planted
fault show that each kind of difference fails.
"""

import copy
import re

import edge_routes
import pytest
import yaml
from edge_routes import INGRESS, RELEASE, ROOT, SITES

CONFIG = ROOT / "kubernetes/apps/networking/cloudflared/app/configs/config.yaml"
HOSTS = ROOT / "infrastructure/terraform/environments/prod/cloudflare/main.tf"
DOMAIN = "$" + "{SECRET_DOMAIN}"
# A key that stands for a name that is a variable in git.
STAND_IN = {"unlisted": "$" + "{SECRET_PREFIX}"}
GATEWAY = "https://edge-public.networking.svc.cluster.local:443"
LAST = {"service": "http_status:404"}
# An Ingress that stays only as the source of a path: a route takes it from
# there at build time (kubernetes/apps/production/things-api/app). No tunnel
# rule leads to its controller.
KEPT = {"production/things-api-old-webhook"}


def public_hosts():
    block = re.search(r"tunnel_public_hosts = \[(.*?)\]", HOSTS.read_text(encoding="utf-8"), re.DOTALL)[1]
    keys = re.findall(r'^\s*"([a-z0-9-]+)",', block, re.MULTILINE)
    return [f"{STAND_IN.get(key, key)}.{DOMAIN}" for key in keys]


def tunnel():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["ingress"]


def ingress_faults(docs):
    """Each Ingress that the public controller would serve. One with no class
    counts too: git must name the controller."""
    found = []
    for doc in docs:
        parts = []
        if doc["kind"] == INGRESS:
            parts = [(doc["metadata"]["name"], doc["spec"], doc["metadata"].get("annotations") or {})]
        elif doc["kind"] == RELEASE:
            parts = [(name, part, part.get("annotations") or {})
                     for kind, name, part in edge_routes.helm_routes(doc) if kind == INGRESS]
        for name, part, notes in parts:
            kind = part.get("ingressClassName") or part.get("className") or notes.get("kubernetes.io/ingress.class")
            key = f"{doc['metadata'].get('namespace')}/{name}"
            if kind in (None, "nginx") and key not in KEPT:
                found.append(f"{key}: class {kind}")
    return found


def tunnel_faults(rules, hosts):
    faults = []
    if rules[-1:] != [LAST]:
        faults.append("the last rule is not the 404")
    named = [rule.get("hostname") for rule in rules if rule != LAST]
    for rule in rules:
        host = rule.get("hostname")
        if rule == LAST:
            continue
        if host not in hosts:
            faults.append(f"{host}: a rule for no public host")
        elif rule != {"hostname": host, "service": GATEWAY, "originRequest": {"originServerName": host}}:
            faults.append(f"{host}: another rule than the one of a public host")
    faults += [f"{host}: {named.count(host)} rules" for host in hosts if named.count(host) != 1]
    return faults


@pytest.mark.parametrize("site", SITES)
def test_no_ingress_is_public(site):
    assert ingress_faults(edge_routes.objects(site)) == []


def test_each_public_host_has_its_rule():
    assert len(public_hosts()) > 10
    assert tunnel_faults(tunnel(), public_hosts()) == []


# --- planted faults


def manifest(docs):
    one = next(d for d in docs if d["kind"] == INGRESS)
    one["spec"]["ingressClassName"] = "nginx"


def release(docs):
    (one,) = [d for d in docs if d["kind"] == RELEASE and d["metadata"]["name"] == "jellyfin"]
    routes = one["spec"]["values"]["ingress"]
    routes["app"] = {**routes["internal"], "nameOverride": "app", "className": "nginx"}


def annotation(docs):
    one = next(d for d in docs if d["kind"] == INGRESS)
    del one["spec"]["ingressClassName"]
    one["metadata"].setdefault("annotations", {})["kubernetes.io/ingress.class"] = "nginx"


def no_class(docs):
    del next(d for d in docs if d["kind"] == INGRESS)["spec"]["ingressClassName"]


@pytest.mark.parametrize("site", SITES)
@pytest.mark.parametrize("plant", [manifest, release, annotation, no_class])
def test_a_public_ingress_that_comes_back_fails(site, plant):
    docs = copy.deepcopy(list(edge_routes.objects(site)))
    before = ingress_faults(docs)
    plant(docs)
    assert len(ingress_faults(docs)) == len(before) + 1


def rule(host, **changes):
    return {"hostname": host, "service": GATEWAY, "originRequest": {"originServerName": host}} | changes


OLD = "https://ingress-nginx-controller.networking.svc.cluster.local:443"
FAULTS = {
    "the wildcard comes back": (lambda r: r.insert(-1, rule(f"*.{DOMAIN}", service=OLD)), "a rule for no public host"),
    "the apex comes back": (lambda r: r.insert(0, rule(DOMAIN, service=OLD)), "a rule for no public host"),
    "a host has no rule": (lambda r: r.pop(0), "0 rules"),
    "a host has two rules": (lambda r: r.insert(0, dict(r[0])), "2 rules"),
    "a host goes to the old controller": (lambda r: r[0].update(service=OLD), "another rule"),
    "a rule names another listener": (
        lambda r: r[0].update(originRequest={"originServerName": f"ingress.{DOMAIN}"}), "another rule"),
    "a rule skips the check of the certificate": (
        lambda r: r[0]["originRequest"].update(noTLSVerify=True), "another rule"),
    "the 404 is gone": (lambda r: r.pop(), "the last rule"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_a_planted_fault_of_the_tunnel_fails(fault):
    plant, text = FAULTS[fault]
    rules = [*map(rule, public_hosts()), dict(LAST)]
    assert tunnel_faults(rules, public_hosts()) == []
    plant(rules)
    (found,) = tunnel_faults(rules, public_hosts())
    assert text in found
