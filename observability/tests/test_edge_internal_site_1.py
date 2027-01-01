"""The address of the internal Gateway that site 1 alone announces."""

import re
from ipaddress import ip_address, ip_network

import edge_routes
from test_edge_internal_gateway import INTERNAL, TUNNELS, addresses, build, spec

SITE_1 = build("internal-site-1")
((ADDRESS, SERVICE),) = addresses(SITE_1).items()


def test_both_sites_run_the_internal_gateway_and_site_1_alone_has_the_address():
    entries = {"flux-system/envoy-gateway-internal", "flux-system/envoy-gateway-internal-site-1"}
    walked = {site: entries & set(edge_routes.classlist.walk(site)) for site in edge_routes.SITES}
    assert walked == {"wsl": entries, "wsl-02": {"flux-system/envoy-gateway-internal"}}


def test_the_address_is_a_new_one_in_the_half_of_site_1():
    half = re.search(r'^\s*"([0-9./]+)"\s*=\s*"wsl-site1"', TUNNELS.read_text(), re.MULTILINE)[1]
    assert ip_address(ADDRESS) in ip_network(half)
    assert ADDRESS not in addresses(INTERNAL)


def test_the_service_differs_from_a_shared_one_in_its_address_only():
    for shared in addresses(INTERNAL).values():
        assert SERVICE["metadata"]["labels"] == shared["metadata"]["labels"]
        assert SERVICE["spec"] | {"loadBalancerIP": None} == shared["spec"] | {"loadBalancerIP": None}


def test_the_probe_differs_from_the_shared_one_in_its_target_only():
    probe, shared = spec(SITE_1, "Probe"), spec(INTERNAL, "Probe")
    assert probe["targets"]["staticConfig"]["static"] == [f"https://{ADDRESS}/"]
    assert probe | {"targets": None} == shared | {"targets": None}
