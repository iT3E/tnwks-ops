"""The network policy of Frigate (production/frigate/app/networkpolicy.yaml).

The static tests read the files. The rule selects the Frigate pod. It
opens port 5000 to the internal ingress, Prometheus and Home Assistant of
the same site and to the kubelet probes. It opens port 8554 to the
transcriber and Home Assistant of the same site, and to the LAN bridge
(its source address, or a node of the cluster) for the transcriber of
site 2. WebRTC keeps its access as before. It has no egress part.
"""

import ipaddress
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/production/frigate/app"
POLICY = APP / "networkpolicy.yaml"
RELEASE = APP / "helmrelease.yaml"
SETTINGS = ROOT / "kubernetes/clusters/wsl/cluster-settings.yaml"
TRANSCRIBER = ROOT / "kubernetes/apps/production/transcriber/app/helmrelease.yaml"
HERE, PEER = "homelab-wsl", "homelab-wsl-02"
API = ("5000", "TCP")
RTSP = ("8554", "TCP")
WEBRTC = {("8555", "TCP"), ("8555", "UDP")}


def policy() -> dict:
    (doc,) = [d for d in yaml.safe_load_all(POLICY.read_text()) if d]
    assert doc["kind"] == "CiliumNetworkPolicy" and doc["apiVersion"] == "cilium.io/v2"
    return doc


def values(path: Path = RELEASE) -> dict:
    return yaml.safe_load(path.read_text())["spec"]["values"]


def settings(path: Path = SETTINGS) -> dict:
    return yaml.safe_load(path.read_text())["data"]


def substitute(text: str) -> str:
    """The variables of site 1 that the rule uses."""
    return text.replace("${CLUSTER_NAME}", HERE).replace(
        "${LAN_BRIDGE_SOURCE_ADDR}", settings()["LAN_BRIDGE_SOURCE_ADDR"]
    )


def ports_of(rule: dict) -> set:
    return {(p["port"], p["protocol"]) for tp in rule["toPorts"] for p in tp["ports"]}


def admitted(source: dict, port: int = 5000, protocol: str = "TCP") -> bool:
    """Whether one rule admits a source (its labels, with
    io.cilium.k8s.policy.cluster, or {"entity": name}, or {"ip": address})
    on a port, on site 1."""
    for rule in policy()["spec"]["ingress"]:
        if (str(port), protocol) not in ports_of(rule):
            continue
        entities = rule.get("fromEntities", [])
        if "all" in entities or source.get("entity") in entities:
            return True
        if "ip" in source and any(
            ipaddress.ip_address(source["ip"]) in ipaddress.ip_network(substitute(c))
            for c in rule.get("fromCIDR", [])
        ):
            return True
        for selector in rule.get("fromEndpoints", []):
            want = {k: substitute(v) for k, v in selector["matchLabels"].items()}
            if all(source.get(k) == v for k, v in want.items()):
                return True
    return False


def pod(cluster: str, namespace: str, extra: dict | None = None, **labels: str) -> dict:
    return {
        "io.cilium.k8s.policy.cluster": cluster,
        "io.kubernetes.pod.namespace": namespace,
        **{f"app.kubernetes.io/{k}": v for k, v in labels.items()},
        **(extra or {}),
    }


INTERNAL = {"name": "ingress-nginx", "instance": "ingress-nginx-internal", "component": "controller"}
PROMETHEUS = {"operator.prometheus.io/name": "kube-prometheus-stack-prometheus"}
HASS = pod(
    HERE, "home-automation", name="home-assistant", instance="home-assistant", component="home-assistant"
)
TRANSCRIBER_POD = pod(
    HERE, "production", name="transcriber", instance="transcriber", component="transcriber"
)
API_CLIENTS = [
    {"entity": "host"},
    pod(HERE, "networking", **INTERNAL, **{"part-of": "ingress-nginx"}),
    pod(HERE, "monitoring", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
    HASS,
]
RTSP_CLIENTS = [
    TRANSCRIBER_POD,
    HASS,
    # The LAN bridge: its own address, or a node when the pod runs on
    # another node than the address of the LoadBalancer.
    {"ip": settings()["LAN_BRIDGE_SOURCE_ADDR"]},
    {"entity": "remote-node"},
    {"entity": "kube-apiserver"},
]


def test_the_rule_selects_the_frigate_pod():
    # app-template labels its pods with the release name as name and instance.
    release = yaml.safe_load(RELEASE.read_text())
    assert release["metadata"]["name"] == "frigate"
    assert release["spec"]["chart"]["spec"]["chart"] == "app-template"
    assert policy()["spec"]["endpointSelector"]["matchLabels"] == {
        "app.kubernetes.io/name": "frigate",
        "app.kubernetes.io/instance": "frigate",
    }
    resources = yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    assert "./networkpolicy.yaml" in resources


def test_ingress_only_and_the_ports_of_the_service():
    spec = policy()["spec"]
    # No egress: the egress of the pod stays as it is.
    assert set(spec) == {"endpointSelector", "ingress"}
    ports = set()
    for rule in spec["ingress"]:
        assert set(rule) <= {"fromEndpoints", "fromEntities", "fromCIDR", "toPorts"}
        assert not any("rules" in tp for tp in rule["toPorts"])
        ports |= ports_of(rule)
    service = {
        (str(p["port"]), p.get("protocol", "TCP"))
        for s in values()["service"].values()
        for p in s["ports"].values()
    }
    assert ports == service == {API, RTSP} | WEBRTC


def test_only_webrtc_is_open_to_each_source():
    for rule in policy()["spec"]["ingress"]:
        entities = set(rule.get("fromEntities", []))
        if "all" in entities:
            assert ports_of(rule) == WEBRTC and entities == {"all"}
        else:
            assert not ports_of(rule) & WEBRTC
            assert entities <= {"host", "remote-node", "kube-apiserver"}
            if entities & {"remote-node", "kube-apiserver"}:
                assert ports_of(rule) == {RTSP}
        assert set(rule.get("fromCIDR", [])) <= {"${LAN_BRIDGE_SOURCE_ADDR}/32"}
        if rule.get("fromCIDR"):
            assert ports_of(rule) == {RTSP}


def test_each_selector_names_this_cluster():
    for rule in policy()["spec"]["ingress"]:
        for selector in rule.get("fromEndpoints", []):
            labels = selector["matchLabels"]
            assert labels["io.cilium.k8s.policy.cluster"] == "${CLUSTER_NAME}"
            assert "io.kubernetes.pod.namespace" in labels and "app.kubernetes.io/name" in labels


def test_the_service_is_not_global():
    """Why no pod of the other site is named."""
    for service in values()["service"].values():
        assert "service.cilium.io/global" not in (service.get("annotations") or {})


def test_the_bridge_source_and_the_rtsp_clients_in_git():
    """The bridge dials from the gateway of the node network, as the host
    server of main does. The transcriber of site 1 uses the Service by
    default, and the one of site 2 the LAN bridge."""
    assert settings()["LAN_BRIDGE_SOURCE_ADDR"] == settings()["HOST_MCP_DISTRO_ADDR"]
    env = values(TRANSCRIBER)["controllers"]["transcriber"]["containers"]["app"]["env"]
    assert env["RTSP_BASE_URL"].endswith(":=rtsp://frigate-app.production.svc.cluster.local:8554}")
    assert "FRIGATE_RTSP_URL" not in settings()
    peer = settings(ROOT / "kubernetes/clusters/wsl-02/cluster-settings.yaml")
    assert peer["FRIGATE_RTSP_URL"].endswith(":8554")


def test_each_client_passes_on_its_ports():
    for source in API_CLIENTS:
        assert admitted(source), source
    for source in RTSP_CLIENTS:
        assert admitted(source, 8554), source
    for source in [*API_CLIENTS, *RTSP_CLIENTS, {"entity": "world"}, {"ip": "192.0.2.20"}]:
        for port, protocol in WEBRTC:
            assert admitted(source, int(port), protocol), (source, port, protocol)


def test_other_sources_are_dropped_on_8554():
    others = [
        {"entity": "world"},
        {"entity": "cluster"},
        {"ip": "192.0.2.20"},
        {"ip": "192.0.2.21"},
        pod(HERE, "networking", **INTERNAL),
        pod(HERE, "monitoring", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
        pod(PEER, "production", name="transcriber", instance="transcriber", component="transcriber"),
        pod(PEER, "home-automation", name="home-assistant", instance="home-assistant"),
        pod(HERE, "production", name="transcriber", instance="transcriber", component="web"),
        pod(HERE, "production", name="mealie", instance="mealie"),
        pod(HERE, "home-automation", name="mosquitto", instance="mosquitto"),
    ]
    for source in others:
        assert not admitted(source, 8554), source


def test_other_sources_are_dropped_on_port_5000():
    others = [
        {"entity": "world"},
        {"entity": "remote-node"},
        {"entity": "kube-apiserver"},
        {"entity": "cluster"},
        {"ip": settings()["LAN_BRIDGE_SOURCE_ADDR"]},
        # The public ingress, and the internal ingress of the other site.
        pod(HERE, "networking", name="ingress-nginx", instance="ingress-nginx", component="controller"),
        pod(PEER, "networking", **INTERNAL),
        # Prometheus and Home Assistant of the other site.
        pod(PEER, "monitoring", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
        pod(PEER, "home-automation", name="home-assistant", instance="home-assistant"),
        # Other pods, some with the name of a client in another namespace.
        TRANSCRIBER_POD,
        pod(HERE, "production", name="home-assistant", instance="home-assistant"),
        pod(HERE, "home-automation", name="mosquitto", instance="mosquitto"),
        pod(HERE, "default", PROMETHEUS, name="prometheus", instance="kube-prometheus-stack-prometheus"),
    ]
    for source in others:
        assert not admitted(source), source
    for port in (8971, 1984, 80):
        for source in [*API_CLIENTS, *RTSP_CLIENTS]:
            assert not admitted(source, port), (source, port)
