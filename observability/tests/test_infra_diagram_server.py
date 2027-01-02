"""The diagram server of infra (docs/apps/diagram-server.md): the coe-diagram
exporter of tnwks-coe as an MCP server (iT3E/tnwks-diagram-mcp), behind the
central MCP gateway on the route infra-diagram, with the key of the infra
agent and the probe key of infra. New in infra: main has no such server, so
test_mcp_gateway.py skips it in its comparison with the routes of main, as
it does the Grafana route.
"""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SERVER = AGENTS / "infra/diagram-server"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"
OPENCLAW = AGENTS / "infra/agent/config/openclaw.json"
HOST = "http://diagram-server.agents-infra.svc.cluster.local:8080/mcp"
TOOLS = ["kit", "render"]


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def kind(path: Path, name: str) -> dict:
    (d,) = [d for d in docs(path) if d["kind"] == name]
    return d


def test_flux_applies_the_folder_in_the_namespace_of_infra():
    (ks,) = docs(SERVER / "ks.yaml")
    assert ks["metadata"] == {"name": "agents-infra-diagram-server", "namespace": "flux-system"}
    assert ks["spec"]["targetNamespace"] == "agents-infra"
    assert ks["spec"]["path"] == "./kubernetes/apps/ai/agents/infra/diagram-server/app"
    assert ks["spec"]["prune"] is True and ks["spec"]["wait"] is True
    assert "dependsOn" not in ks["spec"]
    resources = yaml.safe_load((AGENTS / "infra/kustomization.yaml").read_text())["resources"]
    assert "./diagram-server/ks.yaml" in resources
    assert yaml.safe_load((SERVER / "app/kustomization.yaml").read_text())["resources"] == [
        "./deployment.yaml", "./networkpolicy.yaml"]


def test_the_pod_is_restricted_holds_no_token_and_writes_only_its_scratch():
    deployment = kind(SERVER / "app/deployment.yaml", "Deployment")
    pod = deployment["spec"]["template"]
    assert pod["metadata"]["labels"] == {"app.kubernetes.io/name": "diagram-server", "agents.home.arpa/dns": "none"}
    spec = pod["spec"]
    assert spec["automountServiceAccountToken"] is False and spec["enableServiceLinks"] is False
    assert spec["securityContext"]["runAsNonRoot"] is True
    assert spec["securityContext"]["runAsUser"] == spec["securityContext"]["runAsGroup"] == 1000
    assert spec["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
    (c,) = spec["containers"]
    assert "initContainers" not in spec
    assert re.fullmatch(r"ghcr\.io/it3e/tnwks-diagram-mcp:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", c["image"])
    assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]}}
    assert "env" not in c and "envFrom" not in c
    assert c["resources"]["limits"] == {"memory": "1Gi"}
    assert c["resources"]["requests"]["memory"] == "768Mi"
    assert sorted((m["name"], m["mountPath"]) for m in c["volumeMounts"]) == [("shm", "/dev/shm"), ("tmp", "/tmp")]
    volumes = {v["name"]: v for v in spec["volumes"]}
    assert set(volumes) == {"tmp", "shm"}
    assert set(volumes["tmp"]) == {"name", "emptyDir"} and "medium" not in volumes["tmp"]["emptyDir"]
    assert volumes["shm"]["emptyDir"]["medium"] == "Memory"
    service = kind(SERVER / "app/deployment.yaml", "Service")
    assert service["spec"]["selector"] == {"app.kubernetes.io/name": "diagram-server"}
    assert [p["port"] for p in service["spec"]["ports"]] == [8080]


def test_only_the_gateway_and_the_kubelet_reach_it_and_it_reaches_nothing():
    policy = kind(SERVER / "app/networkpolicy.yaml", "CiliumNetworkPolicy")["spec"]
    assert policy["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "diagram-server"}}
    assert "egress" not in policy and "egressDeny" not in policy
    gateway, host = policy["ingress"]
    assert gateway["fromEndpoints"] == [{"matchLabels": {
        "io.kubernetes.pod.namespace": "ai", "app.kubernetes.io/name": "mcp-gateway",
        "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}"}}]
    assert host["fromEntities"] == ["host"]
    for rule in (gateway, host):
        assert rule["toPorts"] == [{"ports": [{"port": "8080", "protocol": "TCP"}]}]


def test_the_route_takes_the_key_of_infra_and_its_probe_and_names_the_two_tools():
    routes = {r["name"]: r for r in yaml.safe_load(GATEWAY_CONFIG.read_text())["routes"]}
    route = routes["infra-diagram"]
    keys = route["policies"]["apiKey"]["keys"]
    assert [k["metadata"] for k in keys] == [{"client": "infra", "route": "infra-diagram"},
                                             {"client": "infra-probe", "route": "infra-diagram"}]
    # The hash of the infra agent on its read routes, and of its probe.
    cluster = {k["metadata"]["client"]: k["keyHash"] for k in routes["infra-cluster"]["policies"]["apiKey"]["keys"]}
    assert {k["metadata"]["client"]: k["keyHash"] for k in keys} == cluster
    (rule,) = route["policies"]["mcpAuthorization"]["rules"]
    assert re.findall(r'"([^"]+)"', rule["allow"].split("]")[0]) == TOOLS
    assert route["policies"]["timeout"] == {"requestTimeout": "180s"}
    # The key of the client stays at the gateway.
    assert route["policies"]["transformations"] == routes["infra-github-read"]["policies"]["transformations"]
    (backend,) = route["backends"]
    assert backend["mcp"]["failureMode"] == "failClosed"
    (target,) = backend["mcp"]["targets"]
    assert target["mcp"]["host"] == HOST
    assert target["policies"] == {"http": {"requestTimeout": "180s"}}
    assert "backendAuth" not in json.dumps(route)


def test_the_agent_calls_the_two_tools_on_its_route_with_its_key_and_no_card():
    config = json.loads(OPENCLAW.read_text())
    server = config["mcp"]["servers"]["diagram"]
    assert server["url"] == "http://mcp-gateway.ai.svc.cluster.local:3000/infra-diagram/mcp"
    assert server["headers"] == {"Authorization": "Bearer ${MCP_KEY_INFRA}"}
    assert sorted(server["toolFilter"]["include"]) == TOOLS
    (entry,) = config["agents"]["entries"].values()
    for allow in (entry["tools"]["alsoAllow"], config["tools"]["sandbox"]["tools"]["alsoAllow"]):
        assert sorted(t for t in allow if t.startswith("diagram__")) == [f"diagram__{t}" for t in TOOLS]
    # Reads: no card of the approver.
    prompt = config["plugins"]["entries"]["host-approval"]["config"].get("promptTools", [])
    assert not [t for t in prompt if t.startswith("diagram__")]
