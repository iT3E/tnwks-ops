"""The sign-in gate and the network policy of zwave-js-ui
(home-automation/zwave-js-ui/app).

The static tests read the files. The Ingress has the sign-in gate of
frigate. The rule selects the zwave-js-ui pod. It opens the UI port to the
internal ingress of the same site and to the kubelet probes, and the
websocket port to Home Assistant of the same site. It has no egress part.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/home-automation/zwave-js-ui/app"
POLICY = APP / "networkpolicy.yaml"
RELEASE = APP / "helmrelease.yaml"
FRIGATE = ROOT / "kubernetes/apps/production/frigate/app/helmrelease.yaml"
HERE, PEER = "homelab-wsl", "homelab-wsl-02"
GATE = (
    "nginx.ingress.kubernetes.io/auth-url",
    "nginx.ingress.kubernetes.io/proxy-buffer-size",
    "nginx.ingress.kubernetes.io/proxy-buffers-number",
)


def policy() -> dict:
    (doc,) = [d for d in yaml.safe_load_all(POLICY.read_text()) if d]
    assert doc["kind"] == "CiliumNetworkPolicy" and doc["apiVersion"] == "cilium.io/v2"
    return doc


def values(path: Path = RELEASE) -> dict:
    return yaml.safe_load(path.read_text())["spec"]["values"]


def admitted(source: dict, port: int, protocol: str = "TCP") -> bool:
    """Whether one rule admits a source (its labels, with
    io.cilium.k8s.policy.cluster, or {"entity": name}) on a port, on site 1."""
    for rule in policy()["spec"]["ingress"]:
        ports = {(p["port"], p["protocol"]) for tp in rule["toPorts"] for p in tp["ports"]}
        if (str(port), protocol) not in ports:
            continue
        if source.get("entity") in rule.get("fromEntities", []):
            return True
        for selector in rule.get("fromEndpoints", []):
            want = {
                k: v.replace("${CLUSTER_NAME}", HERE) for k, v in selector["matchLabels"].items()
            }
            if all(source.get(k) == v for k, v in want.items()):
                return True
    return False


def pod(cluster: str, namespace: str, **labels: str) -> dict:
    return {
        "io.cilium.k8s.policy.cluster": cluster,
        "io.kubernetes.pod.namespace": namespace,
        **{f"app.kubernetes.io/{k}": v for k, v in labels.items()},
    }


INTERNAL = {"name": "ingress-nginx", "instance": "ingress-nginx-internal", "component": "controller"}
INGRESS = pod(HERE, "networking", **INTERNAL, **{"part-of": "ingress-nginx"})
HASS = pod(HERE, "home-automation", name="home-assistant", instance="home-assistant")


def test_the_ingress_has_the_gate_of_frigate():
    # The sign-in address has its own check, in test_sign_in_hosts.py.
    ingress = values()["ingress"]["app"]
    frigate = values(FRIGATE)["ingress"]["app"]["annotations"]
    assert ingress["className"] == "nginx-internal"
    assert {k: ingress["annotations"][k] for k in GATE} == {k: frigate[k] for k in GATE}
    # https, where the session cookie is sent.
    assert ingress["tls"] == [{"hosts": [host["host"] for host in ingress["hosts"]]}]


def test_the_rule_selects_the_zwave_js_ui_pod():
    # app-template labels its pods with the release name as name and instance.
    release = yaml.safe_load(RELEASE.read_text())
    assert release["metadata"]["name"] == "zwave-js-ui"
    assert release["spec"]["chart"]["spec"]["chart"] == "app-template"
    assert policy()["spec"]["endpointSelector"]["matchLabels"] == {
        "app.kubernetes.io/name": "zwave-js-ui",
        "app.kubernetes.io/instance": "zwave-js-ui",
    }
    resources = yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    assert "./networkpolicy.yaml" in resources


def test_ingress_only_and_the_ports_of_the_service():
    spec = policy()["spec"]
    # No egress: the egress of the pod stays as it is.
    assert set(spec) == {"endpointSelector", "ingress"}
    ports = set()
    for rule in spec["ingress"]:
        assert set(rule) <= {"fromEndpoints", "fromEntities", "toPorts"}
        assert not any("rules" in tp for tp in rule["toPorts"])
        assert set(rule.get("fromEntities", [])) <= {"host"}
        ports |= {(p["port"], p["protocol"]) for tp in rule["toPorts"] for p in tp["ports"]}
    service = {str(p["port"]) for p in values()["service"]["app"]["ports"].values()}
    assert service == {"8091", "3000"}
    assert ports == {("8091", "TCP"), ("3000", "TCP")}


def test_each_selector_names_this_cluster():
    for rule in policy()["spec"]["ingress"]:
        for selector in rule.get("fromEndpoints", []):
            labels = selector["matchLabels"]
            assert labels["io.cilium.k8s.policy.cluster"] == "${CLUSTER_NAME}"
            assert "io.kubernetes.pod.namespace" in labels and "app.kubernetes.io/name" in labels


def test_the_service_is_not_global():
    """Why no client of the other site is named."""
    for service in values()["service"].values():
        assert "service.cilium.io/global" not in (service.get("annotations") or {})


def test_each_client_passes_on_its_port():
    assert admitted(INGRESS, 8091)
    assert admitted({"entity": "host"}, 8091)
    assert admitted(HASS, 3000)


def test_other_sources_and_ports_are_dropped():
    others = [
        {"entity": "world"},
        {"entity": "remote-node"},
        {"entity": "kube-apiserver"},
        {"entity": "cluster"},
        pod(HERE, "networking", name="ingress-nginx", instance="ingress-nginx", component="controller"),
        pod(PEER, "networking", **INTERNAL),
        pod(PEER, "home-automation", name="home-assistant", instance="home-assistant"),
        pod(HERE, "home-automation", name="mosquitto", instance="mosquitto"),
        pod(HERE, "production", name="home-assistant", instance="home-assistant"),
    ]
    for source in others:
        for port in (8091, 3000):
            assert not admitted(source, port), (source, port)
    # Each client on its own port only.
    assert not admitted(INGRESS, 3000)
    assert not admitted({"entity": "host"}, 3000)
    assert not admitted(HASS, 8091)
