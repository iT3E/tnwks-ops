"""The sign-in server at homelab-wsl-02: a Service with no pod, and the two test
routes that ask it."""

import re
import subprocess

import edge_routes
import pytest
import yaml

AUTH = edge_routes.ROOT / "kubernetes/apps/auth/oauth2-proxy"
EDGE = edge_routes.ROOT / "kubernetes/apps/networking/envoy-gateway"
GLOBAL, SHARED = "service.cilium.io/global", "service.cilium.io/shared"
# The labels that the chart selects, for the release name oauth2-proxy.
SELECTOR = {"app.kubernetes.io/instance": "oauth2-proxy", "app.kubernetes.io/name": "oauth2-proxy"}
SERVICE, ROUTES = "flux-system/oauth2-proxy-site2-service", "flux-system/envoy-gateway-sign-in-tests"
RUNS_PODS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob", "HelmRelease"}


@pytest.fixture(scope="module")
def children():
    return {site: edge_routes.classlist.walk(site) for site in edge_routes.SITES}


def service():
    return yaml.safe_load((AUTH / "site2/app/service.yaml").read_text())


def release():
    return yaml.safe_load((AUTH / "app/helmrelease.yaml").read_text())


def in_auth(child):
    """The objects of a child in the namespace auth."""
    outer = child.doc["spec"].get("targetNamespace")
    for doc in child.build.docs:
        named = doc["metadata"]["name"] if doc["kind"] == "Namespace" else doc["metadata"].get("namespace")
        if (outer or named) == "auth":
            yield doc


def test_the_service_of_site_1_gets_one_annotation():
    assert release()["metadata"]["name"] == "oauth2-proxy"
    assert release()["spec"]["values"]["service"] == {"annotations": {GLOBAL: "true"}}


def test_the_service_of_site_2_has_the_name_and_the_port_of_site_1():
    doc = service()
    assert (doc["metadata"]["namespace"], doc["metadata"]["name"]) == ("auth", "oauth2-proxy")
    # Cluster Mesh joins the ports by name. The chart names its port http.
    assert doc["spec"]["ports"] == [{"name": "http", "port": 80, "targetPort": "http", "protocol": "TCP"}]
    assert doc["metadata"]["annotations"][GLOBAL] == "true"
    assert "type" not in doc["spec"] or doc["spec"]["type"] == "ClusterIP"


def test_site_2_offers_no_endpoint_to_site_1(children):
    assert service()["metadata"]["annotations"][SHARED] == "false"
    assert service()["spec"]["selector"] == SELECTOR
    for key, child in children["wsl-02"].items():
        for doc in in_auth(child):
            assert doc["kind"] not in RUNS_PODS, f"{key}: {doc['kind']} {doc['metadata']['name']} in auth"


def test_site_2_gets_no_secret_of_the_sign_in_server(children):
    kinds = {doc["kind"] for child in children["wsl-02"].values() for doc in in_auth(child)}
    assert kinds <= {"Namespace", "Service", "ReferenceGrant"}
    keys = re.compile(r"OAUTH2_PROXY_(CLIENT|COOKIE)_SECRET|VALKEY_PASSWORD")
    for path in (edge_routes.ROOT / "kubernetes/clusters/wsl-02").rglob("*.yaml"):
        assert not keys.search(path.read_text()), f"{path.name} names a key of the sign-in server"


def test_each_site_lists_its_own_part(children):
    assert {SERVICE, ROUTES} <= set(children["wsl-02"])
    assert not {SERVICE, ROUTES} & set(children["wsl"])
    assert "flux-system/oauth2-proxy" in children["wsl"]
    assert "flux-system/oauth2-proxy" not in children["wsl-02"]
    listed = yaml.safe_load((edge_routes.ROOT / "kubernetes/clusters/wsl-02/apps/kustomization.yaml").read_text())
    assert "../../../apps/auth/namespace.yaml" in listed["resources"]
    depends = {d["name"] for d in children["wsl-02"][ROUTES].doc["spec"]["dependsOn"]}
    assert depends == {"envoy-gateway-internal", SERVICE.split("/")[1]}


# --- the test routes


@pytest.fixture(scope="module")
def built():
    out = subprocess.run([*edge_routes.tool(), "--load-restrictor=LoadRestrictionsNone", str(EDGE / "sign-in-tests")],
                         check=True, capture_output=True, text=True).stdout
    return [doc for doc in yaml.safe_load_all(out) if doc]


def test_the_routes_answer_by_themselves_on_the_test_host(built):
    routes = {d["metadata"]["name"]: d["spec"] for d in built if d["kind"] == "HTTPRoute"}
    assert set(routes) == {"edge-test-right-group", "edge-test-wrong-group"}
    for name, spec in routes.items():
        assert [(p["name"], p["namespace"]) for p in spec["parentRefs"]] == [("internal", "networking")]
        assert spec["hostnames"] == ["edge-test.${SECRET_DOMAIN}"]
        [rule] = spec["rules"]
        assert "backendRefs" not in rule
        assert rule["matches"] == [{"path": {
            "type": "PathPrefix", "value": f"/sign-in-test/{name.removeprefix('edge-test-')}"}}]
        assert [f["extensionRef"]["name"] for f in rule["filters"] if f["type"] == "ExtensionRef"] == [
            "edge-test-signed-in"]


def test_a_check_with_no_answer_refuses(built):
    checks = {d["metadata"]["name"]: d["spec"]["extAuth"] for d in built if d["kind"] == "SecurityPolicy"}
    assert {name: check["http"]["pathOverride"] for name, check in checks.items()} == {
        "edge-test-right-group": "/?allowed_groups=admins",
        "edge-test-wrong-group": "/?allowed_groups=edge-test-nobody"}
    for check in checks.values():
        assert (check["failOpen"], check["statusOnError"]) == (False, 503)
        assert check["headersToExtAuth"] == ["cookie"]
        [server] = check["http"]["backendRefs"]
        port = service()["spec"]["ports"][0]["port"]
        assert (server["namespace"], server["name"], server["port"]) == ("auth", "oauth2-proxy", port)


def test_the_grant_is_for_the_policies_of_networking_alone(built):
    [grant] = [d for d in built if d["kind"] == "ReferenceGrant"]
    assert grant["metadata"]["namespace"] == "auth"
    assert grant["spec"] == {
        "from": [{"group": "gateway.envoyproxy.io", "kind": "SecurityPolicy", "namespace": "networking"}],
        "to": [{"group": "", "kind": "Service", "name": "oauth2-proxy"}]}


def test_no_user_can_have_the_wrong_group():
    group = "edge-test-nobody"
    found = subprocess.run(["git", "grep", "-lF", group, "--", "kubernetes", "infrastructure"],
                           cwd=edge_routes.ROOT, check=True, capture_output=True, text=True).stdout.split()
    assert {str((edge_routes.ROOT / name).relative_to(EDGE)) for name in found} == {
        "rules.yaml", "sign-in-tests/README.md", "sign-in-tests/wrong-group/httproute.yaml"}
