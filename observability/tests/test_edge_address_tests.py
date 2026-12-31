"""The test addresses and the test routes of the internal Gateway: each state of
the test, and that they touch no address, name or app in use."""

import re
import subprocess
from ipaddress import ip_address, ip_network

import edge_routes
import pytest
import yaml

EDGE = edge_routes.ROOT / "kubernetes/apps/networking/envoy-gateway"
TESTS = EDGE / "address-tests"
NGINX = EDGE.parent / "ingress-nginx-internal"
SITES = {"site-1": "wsl", "site-2": "wsl-02"}
STATES = ("old-edge", "new-edge", "handover")
POOL = ip_network("10.10.95.0/24")
OLD = {"app.kubernetes.io/component": "controller", "app.kubernetes.io/instance": "ingress-nginx-internal",
       "app.kubernetes.io/name": "ingress-nginx"}
NEW = {"gateway.envoyproxy.io/owning-gateway-name": "internal",
       "gateway.envoyproxy.io/owning-gateway-namespace": "networking"}
OLD_PORTS, NEW_PORTS = {80: "http", 443: "https"}, {80: 10080, 443: 10443}


def entry(name):
    return yaml.safe_load((EDGE / f"{name}-ks.yaml").read_text())


def build(path, site):
    text = subprocess.run([*edge_routes.tool(), "--load-restrictor=LoadRestrictionsNone", str(path)],
                          check=True, capture_output=True, text=True).stdout
    values = dict(edge_routes.settings(SITES[site]))
    values |= entry(f"address-tests-{site}")["spec"]["postBuild"]["substitute"]
    return [doc for doc in yaml.safe_load_all(edge_routes.substitute(text, values)) if doc]


def services(site, state):
    docs = build(TESTS / site / state, site)
    assert {(d["kind"], d["metadata"]["namespace"]) for d in docs} == {("Service", "networking")}
    return {d["metadata"]["name"].removeprefix("edge-test-"): d for d in docs}


def address(service):
    return service["metadata"].get("annotations", {}).get("lbipam.cilium.io/ips") or service["spec"]["loadBalancerIP"]


def target(service):
    ports = {p["port"]: p["targetPort"] for p in service["spec"]["ports"]}
    for name, selector, want in (("old", OLD, OLD_PORTS), ("new", NEW, NEW_PORTS)):
        if service["spec"]["selector"] == selector and ports == want:
            return name
    raise AssertionError(f"{service['metadata']['name']}: a selector and target ports that do not go together")


def form(service, *without):
    """A Service with no name, no address and no target."""
    spec = {k: v for k, v in service["spec"].items() if k not in ("selector", "ports", "loadBalancerIP", *without)}
    meta = service["metadata"]
    return spec, meta.get("labels", {}), sorted(meta.get("annotations", {}))


@pytest.mark.parametrize("site,state,want", [
    ("site-1", "old-edge", {"shared": "old", "own": "old", "site": "old"}),
    ("site-1", "new-edge", {"shared": "new", "own": "new", "site": "old"}),
    ("site-1", "handover", {"own": "new", "site-next": "new"}),
    ("site-2", "old-edge", {"shared": "old", "site": "old"}),
    ("site-2", "new-edge", {"shared": "new", "site": "old"}),
    ("site-2", "handover", {"shared": "new", "site-next": "new"}),
])
def test_each_state_has_its_services_and_their_target(site, state, want):
    assert {name: target(service) for name, service in services(site, state).items()} == want


@pytest.mark.parametrize("site", SITES)
def test_the_entry_of_a_site_names_one_of_its_states(site):
    spec = entry(f"address-tests-{site}")["spec"]
    assert spec["path"] in {f"./{(TESTS / site / state).relative_to(edge_routes.ROOT)}" for state in STATES}
    assert spec["prune"] is True
    assert {p.name for p in (TESTS / site).iterdir()} == set(STATES)


@pytest.mark.parametrize("site", SITES)
def test_a_service_keeps_its_address_and_its_form_in_each_state(site):
    seen = {}
    for state in STATES:
        for name, service in services(site, state).items():
            assert seen.setdefault(name, (address(service), form(service))) == (address(service), form(service))
    assert seen["site"] == seen["site-next"]


def test_each_service_has_the_form_of_the_one_in_use():
    first = services("site-1", "old-edge")
    in_use = [s for s in yaml.safe_load_all((NGINX / "shared-vip/service.yaml").read_text()) if s]
    own = yaml.safe_load((NGINX / "app-vip/service.yaml").read_text())
    for service in in_use:
        assert form(first["shared"]) == form(service)
        assert first["shared"]["spec"]["selector"] == service["spec"]["selector"]
        assert first["shared"]["spec"]["ports"] == service["spec"]["ports"]
    assert form(first["own"]) == form(own)
    assert first["own"]["spec"]["selector"] == own["spec"]["selector"]
    assert target(first["own"]) == "old"
    release = yaml.safe_load((NGINX / "app/helmrelease.yaml").read_text())["spec"]["values"]["controller"]["service"]
    raw = yaml.safe_load((TESTS / "services/site.yaml").read_text())["spec"]
    assert raw["externalTrafficPolicy"] == release["externalTrafficPolicy"]
    assert release["loadBalancerIP"] == "${INGRESS_INTERNAL_ADDR}"


def test_the_new_target_is_the_one_of_the_internal_gateway():
    for service in yaml.safe_load_all((EDGE / "internal/shared-vip.yaml").read_text()):
        if service:
            assert target(service) == "new"
            assert form(service) == form(services("site-1", "new-edge")["shared"])


def test_no_test_address_is_in_use():
    one, two = services("site-1", "old-edge"), services("site-2", "old-edge")
    assert address(one["shared"]) == address(two["shared"])
    assert ip_address(address(one["shared"])) in ip_network("10.10.95.0/25")
    assert {ip_address(address(one[n])) in POOL for n in ("shared", "own")} == {True}
    for site, found in (("wsl", one), ("wsl-02", two)):
        values = edge_routes.settings(site)
        first, last = (ip_address(values[f"CILIUM_LB_POOL_{end}"]) for end in ("START", "STOP"))
        assert first <= ip_address(address(found["site"])) <= last
    mine = {address(s) for found in (one, two) for s in found.values()}
    assert len(mine) == 4
    pattern = re.compile(r"(?<![\d.])(?:" + "|".join(map(re.escape, sorted(mine))) + r")(?![\d.])")
    listed = subprocess.run(["git", "ls-files", "-z", "kubernetes", "infrastructure", "observability"],
                            cwd=edge_routes.ROOT, check=True, capture_output=True, text=True).stdout.split("\0")
    for name in filter(None, listed):
        path = edge_routes.ROOT / name
        if path.is_relative_to(TESTS) or path.name.startswith("address-tests-") or not path.is_file():
            continue
        assert not pattern.search(path.read_text(errors="ignore")), f"{name} names a test address"


def test_the_routes_answer_by_themselves_on_the_test_host():
    docs = build(EDGE / "sign-in-tests", "site-2")
    routes = {d["metadata"]["name"]: d for d in docs if d["kind"] == "HTTPRoute"}
    assert set(routes) == {"edge-test-right-group", "edge-test-wrong-group"}
    for name, route in routes.items():
        spec = route["spec"]
        assert [(p["name"], p["namespace"]) for p in spec["parentRefs"]] == [("internal", "networking")]
        assert [h.split(".")[0] for h in spec["hostnames"]] == ["edge-test"]
        [rule] = spec["rules"]
        assert "backendRefs" not in rule
        assert rule["matches"] == [{"path": {
            "type": "PathPrefix", "value": f"/sign-in-test/{name.removeprefix('edge-test-')}"}}]
        assert [f["extensionRef"]["name"] for f in rule["filters"] if f["type"] == "ExtensionRef"] == [
            "edge-test-signed-in"]
    assert [d["metadata"]["name"] for d in docs if d["kind"] == "HTTPRouteFilter"] == ["edge-test-signed-in"]


def test_no_user_can_have_the_wrong_group():
    group = yaml.safe_load((EDGE / "sign-in-tests/wrong-group/httproute.yaml").read_text())[
        "metadata"]["annotations"]["edge.home.arpa/group"]
    found = subprocess.run(["git", "grep", "-lF", group, "--", "kubernetes", "infrastructure"],
                           cwd=edge_routes.ROOT, check=True, capture_output=True, text=True).stdout.split()
    assert {str((edge_routes.ROOT / f).relative_to(EDGE)) for f in found} == {
        "rules.yaml", "sign-in-tests/wrong-group/httproute.yaml"}


@pytest.mark.parametrize("cluster", edge_routes.SITES)
def test_each_site_lists_its_own_part(cluster):
    names = set(edge_routes.classlist.walk(cluster))
    mine = {n for n in names if re.search(r"/envoy-gateway-(address|sign-in)-tests", n)}
    assert mine == {
        "wsl": {"flux-system/envoy-gateway-address-tests-site-1"},
        "wsl-02": {"flux-system/envoy-gateway-address-tests-site-2", "flux-system/envoy-gateway-sign-in-tests"},
    }[cluster]


def test_site_2_has_the_shared_service_of_the_sign_in_server():
    """The two routes ask auth/oauth2-proxy, which runs on homelab-wsl. So
    homelab-wsl-02 needs that Service too, shared between the sites."""
    [service] = [d for child in edge_routes.classlist.walk("wsl-02").values() for d in child.build.docs
                 if d["kind"] == "Service" and d["metadata"].get("namespace") == "auth"
                 and d["metadata"]["name"] == "oauth2-proxy"]
    assert service["metadata"]["annotations"]["service.cilium.io/global"] == "true"
