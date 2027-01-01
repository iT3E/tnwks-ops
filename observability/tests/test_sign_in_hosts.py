"""The sign-in address of the apps on the internal controller.

An app with a name under the apex sends a client with no session to the sign-in
server at its entry host under the apex. Each address returns the client to the
host and the path that it asked for."""

import pytest
from test_ai_inventory import walk
from test_internal_dns_records import CLASS, ROOT, SITES, substitute

SIGNIN = "nginx.ingress.kubernetes.io/auth-signin"
RETURN = "/oauth2/start?rd=$scheme://$host$escaped_request_uri"
APEX = substitute("${SECRET_DOMAIN}")
INTERNAL = substitute("${INTERNAL_DOMAIN}")


def chart_ingresses(node):
    """The hosts and the annotations of each ingress of the class in chart values."""
    if isinstance(node, dict):
        if CLASS in (node.get("className"), node.get("ingressClassName")) and isinstance(node.get("hosts"), list):
            hosts = [host["host"] if isinstance(host, dict) else host for host in node["hosts"]]
            yield hosts, node.get("annotations") or {}
        for value in node.values():
            yield from chart_ingresses(value)
    elif isinstance(node, list):
        for value in node:
            yield from chart_ingresses(value)


def sign_ins(site: str) -> list[tuple[list[str], str]]:
    """The hosts and the sign-in address of each internal Ingress that has one."""
    found = []
    for _, doc in walk(ROOT / "kubernetes/clusters" / site / "apps"):
        if doc.get("kind") == "Ingress" and doc["spec"].get("ingressClassName") == CLASS:
            pairs = [([rule["host"] for rule in doc["spec"]["rules"]], doc["metadata"].get("annotations") or {})]
        elif doc.get("kind") == "HelmRelease":
            pairs = chart_ingresses(doc["spec"].get("values") or {})
        else:
            continue
        found += [
            ([substitute(host, site, keep_unknown=True) for host in hosts],
             substitute(annotations[SIGNIN], site, keep_unknown=True))
            for hosts, annotations in pairs if SIGNIN in annotations
        ]
    return found


def under_the_apex(host: str) -> bool:
    return host.endswith(f".{APEX}") and not host.endswith(f".{INTERNAL}")


def wrong(pairs: list[tuple[list[str], str]]) -> list[str]:
    """The Ingresses with a sign-in address that is not the one of their hosts."""
    apex, internal = (f"https://oauth2.{domain}{RETURN}" for domain in (APEX, INTERNAL))
    return [
        f"{', '.join(hosts)}: {address}" for hosts, address in pairs
        if address != apex and (address != internal or any(map(under_the_apex, hosts)))
    ]


@pytest.mark.parametrize("site", sorted(SITES.values()))
def test_each_sign_in_address_is_the_one_of_the_hosts(site):
    pairs = sign_ins(site)
    assert f"grafana.{INTERNAL}" in {host for hosts, _ in pairs for host in hosts}
    assert wrong(pairs) == []


@pytest.mark.parametrize("hosts, address, refused", [
    (["a." + INTERNAL], f"https://oauth2.{INTERNAL}{RETURN}", False),
    (["a." + INTERNAL], f"https://oauth2.{APEX}{RETURN}", False),
    (["a." + INTERNAL, "a." + APEX], f"https://oauth2.{APEX}{RETURN}", False),
    (["a." + INTERNAL, "a." + APEX], f"https://oauth2.{INTERNAL}{RETURN}", True),
    (["a." + INTERNAL, "a." + APEX], f"https://oauth2.{APEX}/oauth2/start?rd=https://a.{INTERNAL}/", True),
    (["a." + INTERNAL], f"https://other.{APEX}{RETURN}", True),
])
def test_a_wrong_sign_in_address_is_found(hosts, address, refused):
    assert bool(wrong([(hosts, address)])) is refused
