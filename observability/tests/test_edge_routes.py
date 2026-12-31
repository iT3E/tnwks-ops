"""Each route of both sites has the access rule of the list
(kubernetes/apps/networking/envoy-gateway/rules.yaml, and its README.md).

edge_routes.py reads the routes from git. The tests with a planted fault show
that each kind of difference fails.
"""

import copy

import edge_routes
import pytest
from edge_routes import RULES, SITES, Unread

# The Ingress objects of site 2 of the class of the public controller, which
# runs on site 1 only: no controller serves them, so they are no routes. The
# list can only get shorter.
UNSERVED = {
    "wsl": set(),
    "wsl-02": {
        "home-automation/home-assistant-app",
        "home-automation/home-assistant-mcp-refused",
        "production/jellyfin-app",
        "production/mealie",
        "production/ombi",
        "production/ombi-f",
        "production/ombi-redirect",
        "production/wizarr",
        "selfhosted/plausible",
        "selfhosted/plausible-tracking",
    },
}


def listed(site):
    return edge_routes.rows(RULES.read_text(encoding="utf-8"))[site]


def check(site, docs, rows=None):
    found = edge_routes.read(docs, edge_routes.sign_in_servers(site))
    return edge_routes.faults(found, listed(site) if rows is None else rows)


def test_the_list_has_both_sites():
    assert set(edge_routes.rows(RULES.read_text(encoding="utf-8"))) == set(SITES)


@pytest.mark.parametrize("site", SITES)
def test_each_route_has_the_rule_of_the_list(site):
    assert check(site, edge_routes.objects(site)) == []


@pytest.mark.parametrize("site", SITES)
def test_each_other_ingress_is_a_known_one(site):
    found = set(edge_routes.read(edge_routes.objects(site), edge_routes.sign_in_servers(site)).unserved)
    assert found <= UNSERVED[site]
    # These two go together.
    if "home-automation/home-assistant-app" in found:
        assert "home-automation/home-assistant-mcp-refused" in found


@pytest.mark.parametrize("site", SITES)
def test_flux_does_not_apply_the_list(site):
    name = RULES.relative_to(edge_routes.ROOT).as_posix()
    assert [c.key for c in edge_routes.classlist.walk(site).values() if name in c.build.files] == []


# --- planted faults, in the routes of today


def planted(site, kind, name, change):
    """The objects of a site, with a change of one of them."""
    docs = copy.deepcopy(list(edge_routes.objects(site)))
    (one,) = [d for d in docs if d["kind"] == kind and edge_routes.key(d) == name]
    change(one)
    return docs


def note(doc, **notes):
    """Set or remove (None) annotations of the old edge."""
    for name, value in notes.items():
        name = edge_routes.NGINX + name.replace("_", "-")
        doc["annotations"].pop(name, None)
        if value is not None:
            doc["annotations"][name] = value


GRAFANA = ("wsl", "HelmRelease", "monitoring/grafana")
WAZUH = ("wsl-02", "Ingress", "security/wazuh-dashboard")
HASS = ("wsl", "HelmRelease", "home-automation/home-assistant")
NO_CHECK = {"auth_url": None, "auth_signin": None}


@pytest.mark.parametrize("where,change,fault", [
    (GRAFANA, lambda d: note(d["spec"]["values"]["ingress"], **NO_CHECK),
     "monitoring/grafana: the list says signed-in, and git says open"),
    (GRAFANA, lambda d: d["spec"]["values"]["ingress"].update(enabled=False), "monitoring/grafana: a row, and no route"),
    (GRAFANA, lambda d: d["spec"]["values"].update(fullnameOverride="other"), "monitoring/other: a route, and no row"),
    (GRAFANA, lambda d: note(d["spec"]["values"]["ingress"], auth_url="http://other.auth.svc.cluster.local/oauth2/auth"),
     "Ingress monitoring/grafana: auth-url of another server"),
    (GRAFANA, lambda d: note(d["spec"]["values"]["ingress"], satisfy="any"), "Ingress monitoring/grafana: ['satisfy']"),
    (GRAFANA, lambda d: d["spec"]["chart"]["spec"].update(chart="other"),
     "HelmRelease grafana: chart other, a route at ingress"),
    (WAZUH, lambda d: note(d["metadata"], **NO_CHECK),
     "security/wazuh-dashboard: the list says group wazuh-readers, and git says open"),
    (WAZUH, lambda d: note(d["metadata"], auth_url="http://oauth2-proxy.auth.svc.cluster.local/oauth2/auth"),
     "security/wazuh-dashboard: the list says group wazuh-readers, and git says signed-in"),
    (WAZUH, lambda d: note(d["metadata"], auth_url="http://oauth2-proxy.auth.svc.cluster.local/oauth2/auth?allowed_groups=other"),
     "security/wazuh-dashboard: the list says group wazuh-readers, and git says group other"),
    (HASS, lambda d: note(d["spec"]["values"]["ingress"]["mcp-refused-internal"], denylist_source_range=None),
     "home-automation/home-assistant-mcp-refused-internal: the list says closed, and git says open"),
    (HASS, lambda d: d["spec"]["values"]["ingress"].pop("mcp-refused-internal"),
     "home-automation/home-assistant-mcp-refused-internal: a row, and no route"),
    (HASS, lambda d: d["spec"]["values"]["ingress"].update(new={"className": "nginx", "hosts": []}),
     "home-automation/home-assistant-new: a route, and no row"),
])
def test_a_changed_route_fails(where, change, fault):
    assert fault in check(where[0], planted(*where, change))


@pytest.mark.parametrize("site", SITES)
def test_a_changed_list_fails(site):
    docs, rows = edge_routes.objects(site), listed(site)
    route = next(iter(rows))
    less = {k: v for k, v in rows.items() if k != route}
    assert check(site, docs, less) == [f"{route}: a route, and no row"]
    assert check(site, docs, rows | {"other/new": "open"}) == ["other/new: a row, and no route"]
    (fault,) = check(site, docs, rows | {route: "closed"})
    assert fault.startswith(f"{route}: the list says closed, and git says ")


@pytest.mark.parametrize("text", [
    "wsl: {a: {b: open, b: closed}}", "wsl: {a: {b: open}, a: {c: open}}", "wsl: {a: {b: public}}",
    "wsl: {a: {b: group}}", "wsl: {a: {b: {rule: open}}}",
])
def test_a_list_with_a_second_row_or_another_rule_fails(text):
    with pytest.raises(Unread):
        edge_routes.rows(text)


def test_the_patches_of_the_parent_are_the_ones_that_count(monkeypatch):
    patch = {"target": {"kind": "HelmRelease"}, "patch": "- {op: remove, path: /spec/values/ingress}"}
    monkeypatch.setattr(edge_routes, "parent_patches", lambda site: {"grafana": [patch]})
    docs = edge_routes.objects.__wrapped__("wsl")
    assert "monitoring/grafana: a row, and no route" in check("wsl", docs)


def test_an_ingress_of_a_class_that_nobody_serves_is_no_route():
    docs = planted(*GRAFANA, lambda d: d["spec"]["values"]["ingress"].update(ingressClassName="other"))
    found = edge_routes.read(docs, edge_routes.sign_in_servers("wsl"))
    assert set(found.unserved) == {"monitoring/grafana"}
    assert "monitoring/grafana" not in found.routes


# --- the routes of the Gateway API: made up here, until the first one is in git

ROWS = {"app/open": "open", "app/closed": "closed", "app/any": "signed-in", "app/team": "group admins",
        "networking/test": "refused"}
OPEN = {"authorization": {"defaultAction": "Allow"}}
DENY = {"authorization": {"defaultAction": "Deny"}}


def session(path="/", server="oauth2-proxy", **more):
    http = {"backendRefs": [{"name": server, "namespace": "auth", "port": 80}], "pathOverride": path}
    return {"extAuth": {"http": http, "headersToExtAuth": ["cookie"], "failOpen": False, **more}}


def made(kind, name, **spec):
    space, _, name = name.rpartition("/")
    return {"kind": kind, "metadata": {"namespace": space, "name": name}, "spec": spec}


def policy(name, spec, kind="HTTPRoute", target=None, **ref):
    refs = [{"group": "gateway.networking.k8s.io", "kind": kind, "name": target or name.split("/")[1], **ref}]
    return made("SecurityPolicy", name, targetRefs=refs, **spec)


def gateway_objects():
    edge = {"parentRefs": [{"name": "edge", "namespace": "networking"}]}
    return {
        "gateway": made("Gateway", "networking/edge"), "refusal": policy("networking/edge", DENY, "Gateway"),
        **{f"route {name}": made("HTTPRoute", name, **edge) for name in ROWS},
        "policy open": policy("app/open", OPEN), "policy closed": policy("app/closed", DENY),
        "policy any": policy("app/any", session()),
        "policy team": policy("app/team", session("/?allowed_groups=admins")),
    }


def test_the_rules_of_the_gateway_api_are_read():
    assert check("wsl", gateway_objects().values(), ROWS) == []


@pytest.mark.parametrize("change,fault", [
    ({"route app/new": made("HTTPRoute", "app/new"), "policy new": policy("app/new", OPEN)},
     "app/new: a route, and no row"),
    ({"route app/open": None, "policy open": None}, "app/open: a row, and no route"),
    ({"policy any": policy("app/any", OPEN)}, "app/any: the list says signed-in, and git says open"),
    ({"policy team": policy("app/team", session())}, "app/team: the list says group admins, and git says signed-in"),
    ({"policy any": None}, "app/any: the list says signed-in, and git says refused"),
    ({"policy two": policy("app/two", session(), target="any")}, "HTTPRoute app/any: 2 policies, and one is permitted"),
    ({"policy two": policy("app/two", OPEN, target="any")}, "HTTPRoute app/any: 2 policies, and one is permitted"),
    ({"policy any": policy("app/any", session(), target="ayn")},
     "SecurityPolicy app/any: its target HTTPRoute ayn does not exist"),
    ({"policy any": policy("other/any", session())}, "SecurityPolicy other/any: its target HTTPRoute any does not exist"),
    ({"policy any": policy("app/any", session(), sectionName="one")},
     "SecurityPolicy app/any: targets that are not whole objects by name"),
    ({"policy any": policy("app/any", session(failOpen=True))},
     "SecurityPolicy app/any: a check that lets each request in when it fails"),
    ({"policy any": policy("app/any", session("/oauth2/auth"))}, "SecurityPolicy app/any: the path of the check"),
    ({"policy any": policy("app/any", session(server="other"))}, "SecurityPolicy app/any: a check of another server"),
    ({"policy any": policy("app/any", session() | {"mergeType": "StrategicMerge"})},
     "SecurityPolicy app/any: a form of a rule that is not one of the four"),
    ({"refusal": None}, "Gateway networking/edge: it needs one policy, and that one refuses each request"),
    ({"refusal": policy("networking/edge", OPEN, "Gateway")},
     "Gateway networking/edge: it needs one policy, and that one refuses each request"),
    ({"policy open": None}, "HTTPRoute app/open, networking/test: more than one route of a Gateway with no policy"),
    ({"other": made("TCPRoute", "app/tcp")}, "TCPRoute app/tcp: a kind of route that this test does not read"),
    ({"old": made("Ingress", "app/any", ingressClassName="nginx"),
      "controller": made("HelmRelease", "networking/ingress-nginx", chart={"spec": {"chart": "ingress-nginx"}},
                         values={"controller": {"ingressClassResource": {}}})},
     "app/any: the list says signed-in, and git says open, signed-in"),
])
def test_a_fault_in_the_gateway_api_fails(change, fault):
    docs = gateway_objects() | change
    assert fault in check("wsl", [d for d in docs.values() if d], ROWS)
