"""The internal Gateway: what it shares with the public one, and its addresses."""

import re
import subprocess
from ipaddress import ip_address, ip_network

import edge_routes
import pytest
import yaml

EDGE = edge_routes.ROOT / "kubernetes/apps/networking/envoy-gateway"
TUNNELS = edge_routes.ROOT / "infrastructure/terraform/environments/prod/mikrotik/site-tunnels.tf"
PROXIES = {"gateway.envoyproxy.io/owning-gateway-name": "internal",
           "gateway.envoyproxy.io/owning-gateway-namespace": "networking"}
# Envoy Gateway adds 10000 to a port under 1024.
PORTS = {80: 10080, 443: 10443}


def build(folder: str) -> dict[tuple[str, str], dict]:
    out = subprocess.run([*edge_routes.tool(), "--load-restrictor=LoadRestrictionsNone", str(EDGE / folder)],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    return {(d["kind"], d["metadata"]["name"]): d for d in yaml.safe_load_all(out) if d}


INTERNAL, PUBLIC = build("internal"), build("public")
POLICIES = ("SecurityPolicy", "ClientTrafficPolicy", "BackendTrafficPolicy")


def spec(objects: dict, kind: str) -> dict:
    (found,) = [d["spec"] for (k, _), d in objects.items() if k == kind]
    return found


def addresses(objects: dict) -> dict[str, dict]:
    return {d["spec"]["loadBalancerIP"]: d for (k, _), d in objects.items() if k == "Service"}


def test_the_two_gateways_share_no_object():
    """Both run in one namespace of site 1."""
    assert not set(INTERNAL) & set(PUBLIC)
    assert {d["metadata"]["namespace"] for d in INTERNAL.values()} == {"networking"}


def test_each_reference_names_the_internal_gateway():
    text = yaml.safe_dump_all(INTERNAL.values())
    assert "edge-public" not in text and "edge-test-public" not in text
    for kind in POLICIES[1:]:
        assert spec(INTERNAL, kind)["targetRefs"][0]["name"] == "internal"
    assert [r["name"] for r in INTERNAL["SecurityPolicy", "internal"]["spec"]["targetRefs"]] == ["internal"]
    for (kind, name), d in INTERNAL.items():
        if kind == "HTTPRoute":
            assert [p["name"] for p in d["spec"]["parentRefs"]] == ["internal"], name
    assert INTERNAL["Gateway", "internal"]["spec"]["infrastructure"]["parametersRef"]["name"] == "internal"


def test_the_gateway_refuses_a_route_with_no_policy():
    assert INTERNAL["SecurityPolicy", "internal"]["spec"]["authorization"] == {"defaultAction": "Deny"}


def test_the_client_settings_differ_in_two_points_only():
    internal, public = spec(INTERNAL, "ClientTrafficPolicy"), spec(PUBLIC, "ClientTrafficPolicy")
    # No proxy is in front, so no forwarded address is trusted.
    assert "clientIPDetection" not in internal
    public.pop("clientIPDetection")
    added = internal["headers"]["lateResponseHeaders"]["set"].pop()
    assert added == {"name": "X-Homelab-Site", "value": "${CLUSTER_NAME}"}
    for found in (internal, public):
        found.pop("targetRefs")
    assert internal == public


def test_the_listeners_have_no_host_name():
    """Two HTTPS listeners on one certificate turn HTTP/2 off."""
    listeners = INTERNAL["Gateway", "internal"]["spec"]["listeners"]
    assert [(x["protocol"], x["port"], x.get("hostname")) for x in listeners] == [
        ("HTTP", 80, None), ("HTTPS", 443, None)]


def test_each_address_leads_to_the_proxies():
    for address, service in addresses(INTERNAL).items():
        assert service["metadata"]["labels"] == {"tnwks.us/shared-vip": "true"}, address
        assert service["spec"]["selector"] == PROXIES, address
        assert {p["port"]: p["targetPort"] for p in service["spec"]["ports"]} == PORTS, address


def test_each_half_of_the_pool_has_one_shared_address():
    halves = [ip_network(h) for h in re.findall(r'^\s*"([0-9./]+)"\s*=\s*"wsl-site[12]"', TUNNELS.read_text(),
                                                re.MULTILINE)]
    assert len(halves) == 2
    assert [sum(ip_address(a) in h for a in addresses(INTERNAL)) for h in halves] == [1, 1]


@pytest.mark.parametrize("address", addresses(INTERNAL))
def test_no_other_service_asks_for_the_address(address):
    found = subprocess.run(["git", "grep", "-lE", rf"{re.escape(address)}\b", "--", "kubernetes"],
                           cwd=edge_routes.ROOT, capture_output=True, text=True, check=True).stdout.split()
    services = [f for f in found if re.search(rf"(loadBalancerIP|lbipam.cilium.io/ips|_LB_ADDR|VIP_IP): \"?{address}\"?$",
                                              (edge_routes.ROOT / f).read_text(), re.MULTILINE)]
    assert len(services) == 1, services


def test_the_probe_asks_the_service_and_each_address():
    probe = INTERNAL["Probe", "edge-refusal-internal"]["spec"]
    assert probe["module"] == PUBLIC["Probe", "edge-refusal-public"]["spec"]["module"]
    service = spec(INTERNAL, "EnvoyProxy")["provider"]["kubernetes"]["envoyService"]
    assert service == {"name": "edge-internal", "type": "ClusterIP"}
    assert set(probe["targets"]["staticConfig"]["static"]) == {
        "https://edge-internal.networking.svc.cluster.local/", *(f"https://{a}/" for a in addresses(INTERNAL))}
    # The module asks for the host of this route.
    hosts = [o["HTTPRoute", f"edge-test-{n}"]["spec"]["hostnames"] for o, n in ((INTERNAL, "internal"), (PUBLIC, "public"))]
    assert hosts[0] == hosts[1]
