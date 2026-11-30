"""The network policy of Frigate (production/frigate/app/networkpolicy.yaml).

The static tests read the files. The rule selects the Frigate pod. It
opens port 5000 to the internal ingress, Prometheus and Home Assistant of
the same site and to the kubelet probes. The RTSP and WebRTC ports keep
their access as before. It has no egress part.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/production/frigate/app"
POLICY = APP / "networkpolicy.yaml"
RELEASE = APP / "helmrelease.yaml"
HERE, PEER = "homelab-wsl", "homelab-wsl-02"
OPEN = {("8554", "TCP"), ("8555", "TCP"), ("8555", "UDP")}


def policy() -> dict:
    (doc,) = [d for d in yaml.safe_load_all(POLICY.read_text()) if d]
    assert doc["kind"] == "CiliumNetworkPolicy" and doc["apiVersion"] == "cilium.io/v2"
    return doc


def values() -> dict:
    return yaml.safe_load(RELEASE.read_text())["spec"]["values"]


def admitted(source: dict, port: int = 5000, protocol: str = "TCP") -> bool:
    """Whether one rule admits a source (its labels, with
    io.cilium.k8s.policy.cluster, or {"entity": name}) on a port, on site 1."""
    for rule in policy()["spec"]["ingress"]:
        ports = {(p["port"], p["protocol"]) for tp in rule["toPorts"] for p in tp["ports"]}
        if (str(port), protocol) not in ports:
            continue
        entities = rule.get("fromEntities", [])
        if "all" in entities or source.get("entity") in entities:
            return True
        for selector in rule.get("fromEndpoints", []):
            want = {k: v.replace("${CLUSTER_NAME}", HERE) for k, v in selector["matchLabels"].items()}
            if all(source.get(k) == v for k, v in want.items()):
                return True
    return False


def pod(cluster: str, namespace: str, extra: dict | None = None, **labels: str) -> dict:
    return {"io.cilium.k8s.policy.cluster": cluster, "io.kubernetes.pod.namespace": namespace,
            **{f"app.kubernetes.io/{k}": v for k, v in labels.items()}, **(extra or {})}


INTERNAL = {"name": "ingress-nginx", "instance": "ingress-nginx-internal", "component": "controller"}
PROMETHEUS = {"operator.prometheus.io/name": "kube-prometheus-stack-prometheus"}
CLIENTS = [
    {"entity": "host"},
    pod(HERE, "networking", **INTERNAL, **{"part-of": "ingress-nginx"}),
    pod(HERE, "monitoring", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
    pod(HERE, "home-automation", name="home-assistant", instance="home-assistant", controller="home-assistant"),
]


def test_the_rule_selects_the_frigate_pod():
    # app-template labels its pods with the release name as name and instance.
    release = yaml.safe_load(RELEASE.read_text())
    assert release["metadata"]["name"] == "frigate" and release["spec"]["chart"]["spec"]["chart"] == "app-template"
    assert policy()["spec"]["endpointSelector"]["matchLabels"] == {
        "app.kubernetes.io/name": "frigate", "app.kubernetes.io/instance": "frigate"}
    assert "./networkpolicy.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]


def test_ingress_only_and_the_ports_of_the_service():
    spec = policy()["spec"]
    # No egress: the egress of the pod stays as it is.
    assert set(spec) == {"endpointSelector", "ingress"}
    ports = set()
    for rule in spec["ingress"]:
        assert set(rule) <= {"fromEndpoints", "fromEntities", "toPorts"}
        assert not any("rules" in tp for tp in rule["toPorts"])
        ports |= {(p["port"], p["protocol"]) for tp in rule["toPorts"] for p in tp["ports"]}
    service = {(str(p["port"]), p.get("protocol", "TCP"))
               for s in values()["service"].values() for p in s["ports"].values()}
    assert ports == service == {("5000", "TCP")} | OPEN


def test_the_rtsp_and_webrtc_ports_keep_their_access():
    for rule in policy()["spec"]["ingress"]:
        rule_ports = {(p["port"], p["protocol"]) for tp in rule["toPorts"] for p in tp["ports"]}
        if "all" in rule.get("fromEntities", []):
            assert rule_ports == OPEN
        else:
            assert rule_ports == {("5000", "TCP")}
            assert set(rule.get("fromEntities", [])) <= {"host"}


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


def test_each_client_passes_on_port_5000():
    for source in CLIENTS:
        assert admitted(source), source


def test_rtsp_and_webrtc_keep_their_sources():
    for source in [*CLIENTS, {"entity": "world"}, {"entity": "remote-node"},
                   pod(HERE, "production", name="transcriber", instance="transcriber")]:
        for port, protocol in OPEN:
            assert admitted(source, int(port), protocol), (source, port, protocol)


def test_other_sources_are_dropped_on_port_5000():
    others = [
        {"entity": "world"}, {"entity": "remote-node"}, {"entity": "kube-apiserver"}, {"entity": "cluster"},
        # The public ingress, and the internal ingress of the other site.
        pod(HERE, "networking", name="ingress-nginx", instance="ingress-nginx", component="controller"),
        pod(PEER, "networking", **INTERNAL),
        # Prometheus and Home Assistant of the other site.
        pod(PEER, "monitoring", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
        pod(PEER, "home-automation", name="home-assistant", instance="home-assistant"),
        # Other pods, some with the name of a client in another namespace.
        pod(HERE, "production", name="transcriber", instance="transcriber"),
        pod(HERE, "production", name="home-assistant", instance="home-assistant"),
        pod(HERE, "home-automation", name="mosquitto", instance="mosquitto"),
        pod(HERE, "default", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
    ]
    for source in others:
        assert not admitted(source), source
    for port in (8971, 1984, 80):
        for source in CLIENTS:
            assert not admitted(source, port), (source, port)
