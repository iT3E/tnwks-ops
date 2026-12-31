"""Each site reaches the sign-in server by the name of its Service.

No site sets OAUTH2_PROXY_URL, so each sign-in check asks the default,
oauth2-proxy.auth.svc.cluster.local. homelab-wsl runs the server, and
homelab-wsl-02 has the global Service of the same name.
"""

from pathlib import Path

import edge_routes
import pytest
import yaml

LAB = Path(__file__).resolve().parents[2] / "kubernetes/apps/ai/agents/lab/agent/app/networkpolicy.yaml"
# The Flux entry of each site that brings the Service auth/oauth2-proxy.
ENTRY = {"wsl": "flux-system/oauth2-proxy", "wsl-02": "flux-system/oauth2-proxy-site2-service"}


@pytest.mark.parametrize("site", edge_routes.SITES)
def test_each_site_has_the_service_and_no_other_address(site):
    assert ENTRY[site] in edge_routes.classlist.walk(site)
    assert "OAUTH2_PROXY_URL" not in edge_routes.settings(site)
    assert edge_routes.sign_in_servers(site) == {edge_routes.SIGN_IN}


def test_the_lab_may_reach_the_server_at_the_other_site():
    (policy,) = [d for d in yaml.safe_load_all(LAB.read_text(encoding="utf-8")) if d and d["metadata"]["name"] == "agent"]
    egress = policy["spec"]["egress"]
    (rule,) = [r for r in egress if any(e["matchLabels"].get("app.kubernetes.io/name") == "oauth2-proxy"
                                        for e in r.get("toEndpoints", []))]
    assert rule == {
        "toEndpoints": [{"matchLabels": {
            "io.kubernetes.pod.namespace": "auth", "app.kubernetes.io/name": "oauth2-proxy",
            "app.kubernetes.io/instance": "oauth2-proxy", "io.cilium.k8s.policy.cluster": "${PEER_CLUSTER_NAME}"}}],
        "toPorts": [{"ports": [{"port": "4180", "protocol": "TCP"}]}]}
    names = [n.get("matchName") for r in egress for p in r.get("toPorts", []) for n in p.get("rules", {}).get("dns", [])]
    assert edge_routes.SIGN_IN[1] in names
