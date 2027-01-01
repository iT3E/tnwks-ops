"""The Control UI of the infra agent, for the owner only (effort 0007 in
tnwks-coe, the owner's answer of 2026-11-30): the form of the Control UI of
main, now the one of the household (test_ui_proxy.py), for agents-infra.

- The Ingress lets in the group admins, as main, and sends the UI to the
  sign-in check (ui-proxy), which asks the same URL with the same group and
  sends on to the gateway Service of agents-infra. The gateway admits one
  user, the owner's sign-in email.
- The sign-in check sets the user header of the gateway from the answer of
  the sign-in server only, and drops each identity header of the client:
  the same nginx template as the household.
- The policy of the agent admits the sign-in check alone to the gateway
  port; the sign-in check lets in the internal ingress controller and
  reaches the sign-in server and that gateway only.
- The origin of the UI in the gateway config is the host of the Ingress.

The lab of the sign-in check (a fake sign-in server and gateway in Docker)
runs on the household template in test_ui_proxy.py; this test holds the
infra template to it, line for line but for the comments.
"""

import json
from pathlib import Path

import yaml
from test_ui_proxy import IDENTITY, docs, one

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/infra/agent/app"
CONFIG = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/openclaw.json"
UI = APP / "ui-proxy"
PROXY = UI / "ui-proxy.yaml"
HOUSEHOLD_UI = ROOT / "kubernetes/apps/ai/agents/household/agent/app/ui-proxy"
NAMESPACE = "agents-infra"
LABEL = "ui-proxy"
AUTH_URL = ("${OAUTH2_PROXY_URL:=http://oauth2-proxy.auth.svc.cluster.local:80}"
            "/oauth2/auth?allowed_groups=admins")


def gateway() -> dict:
    return json.loads(CONFIG.read_text())["gateway"]


def settings() -> dict[str, str]:
    kustomization = yaml.safe_load((UI / "kustomization.yaml").read_text())
    (generator,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "ui-proxy-settings"]
    return dict(literal.split("=", 1) for literal in generator["literals"])


def ui_settings() -> dict[str, str]:
    kustomization = yaml.safe_load((APP / "kustomization.yaml").read_text())
    (generator,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "agent-ui-settings"]
    return dict(literal.split("=", 1) for literal in generator["literals"])


def sandbox() -> dict:
    return json.loads(CONFIG.read_text())["mcp"]["apps"]


def code(path: Path) -> list[str]:
    return [line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")]


# The one difference of the policy: the household admits the public
# controller too, for its public hosts (household/agent/app/ingress-public.yaml).
# Infra has no public host, so its policy admits the internal controller only.
PUBLIC_CONTROLLER = [
    "        - matchLabels:",
    "            io.kubernetes.pod.namespace: networking",
    "            io.cilium.k8s.policy.cluster: ${CLUSTER_NAME}",
    "            app.kubernetes.io/name: ingress-nginx",
    "            app.kubernetes.io/instance: ingress-nginx",
    "            app.kubernetes.io/component: controller",
]


def without(lines: list[str], block: list[str]) -> list[str]:
    for i in range(len(lines) - len(block) + 1):
        if lines[i:i + len(block)] == block:
            return lines[:i] + lines[i + len(block):]
    raise AssertionError("the household policy has no rule for the public controller")


def test_the_ingress_lets_in_the_group_admins_and_sends_the_ui_to_the_proxy():
    ingress = one(APP / "ingress.yaml", "Ingress")
    annotations = ingress["metadata"]["annotations"]
    assert annotations["nginx.ingress.kubernetes.io/auth-url"] == AUTH_URL
    assert annotations["nginx.ingress.kubernetes.io/auth-response-headers"] == "X-Auth-Request-Email"
    assert ingress["spec"]["ingressClassName"] == "nginx-internal"
    rule, apex = ingress["spec"]["rules"]
    # The web app of infra is infra-agents, under the internal domain and under
    # the apex, with the same path.
    assert rule["host"] == "infra-agents.${INTERNAL_DOMAIN}"
    assert apex == {"host": "infra-agents.${SECRET_DOMAIN}", "http": rule["http"]}
    (route,) = rule["http"]["paths"]
    assert route["backend"]["service"] == {"name": LABEL, "port": {"name": "ui"}}
    # The origins of the UI are the hosts of the Ingress, in both configs.
    assert ui_settings()["OPENCLAW_UI_ORIGIN"] == f"https://{rule['host']}"
    assert ui_settings()["OPENCLAW_UI_APEX_ORIGIN"] == f"https://{apex['host']}"
    for name in ("openclaw.json", "openclaw-port.json"):
        config = json.loads((APP.parent / "config" / name).read_text())
        assert config["gateway"]["controlUi"]["allowedOrigins"] == [
            "${OPENCLAW_UI_ORIGIN}", "${OPENCLAW_UI_APEX_ORIGIN}"]
    # The proxy asks the same URL and group, and sends on to the gateway
    # Service of this namespace.
    assert settings() == {"UI_PROXY_AUTH_URL": AUTH_URL,
                          "UI_PROXY_UPSTREAM": f"agent.{NAMESPACE}.svc.cluster.local:{gateway()['port']}",
                          "UI_PROXY_SANDBOX_UPSTREAM":
                              f"agent.{NAMESPACE}.svc.cluster.local:{sandbox()['sandboxPort']}"}
    resources = yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    assert {"./ui-proxy", "./ingress.yaml", "./service.yaml"} <= set(resources)


def test_the_gateway_binds_the_pod_network_behind_the_trusted_proxy():
    g = gateway()
    assert g["bind"] == "lan"
    assert g["auth"]["mode"] == "trusted-proxy"
    assert g["auth"]["trustedProxy"]["userHeader"] == "x-auth-request-email"
    # The owner alone, as main.
    assert g["auth"]["trustedProxy"]["allowUsers"] == ["${OPENCLAW_UI_ALLOW_USER}"]
    service = one(APP / "service.yaml", "Service")
    assert service["metadata"]["name"] == "agent"
    assert service["spec"]["selector"] == {"app.kubernetes.io/name": "agent"}
    assert service["spec"]["ports"] == [{"name": "gateway", "port": g["port"], "targetPort": "gateway"},
                                        {"name": "sandbox", "port": sandbox()["sandboxPort"], "targetPort": "sandbox"}]
    assert service["spec"].get("type", "ClusterIP") == "ClusterIP"


def test_the_proxy_is_the_one_of_the_household_but_for_its_namespace():
    """The template is the household's, line for line; the Deployment,
    Service and policy are the household's with agents-household read as
    agents-infra, less the household's rule for the public controller."""
    assert code(UI / "default.conf.template") == code(HOUSEHOLD_UI / "default.conf.template")
    household = without(code(HOUSEHOLD_UI / "ui-proxy.yaml"), PUBLIC_CONTROLLER)
    assert "".join(code(PROXY)) == "".join(household).replace("agents-household", NAMESPACE)
    template = (UI / "default.conf.template").read_text()
    lines = [line.strip() for line in template.splitlines()]
    for name in IDENTITY:
        value = "$ui_proxy_email" if name.lower() == "x-auth-request-email" else '""'
        assert f"proxy_set_header {name} {value};" in lines, name


def test_only_the_proxy_reaches_the_gateway_port():
    policy = one(APP / "networkpolicy.yaml", "CiliumNetworkPolicy")
    assert policy["spec"]["ingress"] == [{
        "fromEndpoints": [{"matchLabels": {
            "io.kubernetes.pod.namespace": NAMESPACE,
            "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}",
            "app.kubernetes.io/name": LABEL,
        }}],
        "toPorts": [{"ports": [{"port": str(gateway()["port"]), "protocol": "TCP"},
                               {"port": str(sandbox()["sandboxPort"]), "protocol": "TCP"}]}],
    }]
    for path in (ROOT / "kubernetes/apps/ai/agents/infra").rglob("*.yaml"):
        if path.name.endswith(".sops.yaml"):
            continue
        for doc in docs(path):
            if doc.get("kind") not in ("CiliumNetworkPolicy", "NetworkPolicy"):
                continue
            if doc["metadata"]["name"] == "agent" and path == APP / "networkpolicy.yaml":
                continue
            assert str(gateway()["port"]) not in json.dumps(doc.get("spec", {}).get("ingress", [])), path
            assert str(sandbox()["sandboxPort"]) not in json.dumps(doc.get("spec", {}).get("ingress", [])), path


def test_the_proxy_policy_reaches_the_sign_in_server_and_this_gateway_only():
    policy = one(PROXY, "CiliumNetworkPolicy")
    out = {rule["toEndpoints"][0]["matchLabels"]["io.kubernetes.pod.namespace"]:
           [p["port"] for tp in rule["toPorts"] for p in tp["ports"]] for rule in policy["spec"]["egress"]}
    assert out == {"auth": ["4180"], NAMESPACE: ["18789", "18790"], "kube-system": ["53"]}
    dns = policy["spec"]["egress"][2]["toPorts"][0]["rules"]["dns"]
    assert dns == [{"matchName": "oauth2-proxy.auth.svc.cluster.local"},
                   {"matchName": f"agent.{NAMESPACE}.svc.cluster.local"}]
    release = ROOT / "kubernetes/apps/ai/agents/infra/sandbox-gateway/app/helmrelease.yaml"
    assert "allowed_pod_labels" not in release.read_text()


def test_the_pod_checks_the_one_user_and_clears_the_gateway_token():
    """The values check stops the start while OPENCLAW_UI_ALLOW_USER is not
    one email, as main. Each container that runs the gateway or calls it
    has the gateway auth of main: the token is empty, and its value is the
    password of the local clients."""
    (deployment,) = [d for d in docs(APP / "deployment.yaml") if d.get("kind") == "Deployment"]
    spec = deployment["spec"]["template"]["spec"]
    containers = {c["name"]: c for c in spec["initContainers"] + spec["containers"]}
    script = " ".join(containers["values-check"]["command"])
    assert "OPENCLAW_UI_ALLOW_USER" in script
    assert "key=OPENCLAW_UI_ALLOW_USER reason=form" in script
    for name in ("agent", "backup"):
        env = {e["name"]: e for e in containers[name]["env"]}
        assert env["OPENCLAW_GATEWAY_TOKEN"] == {"name": "OPENCLAW_GATEWAY_TOKEN", "value": ""}, name
        assert env["OPENCLAW_GATEWAY_PASSWORD"]["valueFrom"]["secretKeyRef"] == {
            "name": "agent-secret", "key": "OPENCLAW_GATEWAY_TOKEN"}, name
    # Each container that loads the config has the values of the UI.
    for name in ("official-plugins", "memory-index", "agent", "backup"):
        refs = [e.get("configMapRef", {}).get("name") for e in containers[name].get("envFrom", [])]
        assert "agent-ui-settings" in refs, name


def test_the_sandbox_origin_is_its_own_host_behind_the_same_check():
    """The HTML widgets of the dashboard load their frame from a sandbox
    origin other than the one of the UI (mcp.apps.sandboxOrigin, the MCP Apps
    page of OpenClaw): its own Ingress with the same check and group as the
    UI, to the sandbox port of the proxy, and on to the sandbox listener of
    the gateway. MCP Apps stay off: the gateway starts the listener for the
    first widget."""
    # The gateway reads the origin from the UI settings; a container with no
    # such value reads a fallback that OpenClaw takes as a URL and that
    # never resolves.
    assert sandbox() == {"sandboxOrigin": "${OPENCLAW_UI_SANDBOX_ORIGIN:-https://widget-sandbox.invalid}",
                         "sandboxPort": gateway()["port"] + 1}
    (deployment,) = [d for d in docs(APP / "deployment.yaml") if d.get("kind") == "Deployment"]
    (agent,) = [c for c in deployment["spec"]["template"]["spec"]["containers"] if c["name"] == "agent"]
    assert {"configMapRef": {"name": "agent-ui-settings"}} in agent["envFrom"]
    ingress = one(APP / "sandbox-ingress.yaml", "Ingress")
    annotations = ingress["metadata"]["annotations"]
    assert annotations["nginx.ingress.kubernetes.io/auth-url"] == AUTH_URL
    assert ingress["spec"]["ingressClassName"] == "nginx-internal"
    rule, apex = ingress["spec"]["rules"]
    assert rule["host"] == "infra-agents-sandbox.${INTERNAL_DOMAIN}"
    assert apex == {"host": "infra-agents-sandbox.${SECRET_DOMAIN}", "http": rule["http"]}
    (route,) = rule["http"]["paths"]
    assert route["backend"]["service"] == {"name": LABEL, "port": {"name": "sandbox"}}
    origin = ui_settings()["OPENCLAW_UI_SANDBOX_ORIGIN"]
    assert origin == f"https://{rule['host']}"
    assert origin != ui_settings()["OPENCLAW_UI_ORIGIN"]
    assert "./sandbox-ingress.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]


def test_the_lab_ui_allows_the_hosts_of_its_ingress():
    """The gateway of the lab lets in the internal and the apex name of its UI,
    the two hosts of its Ingress, with the same path."""
    lab = ROOT / "kubernetes/apps/ai/agents/lab/agent"
    rule, apex = one(lab / "app/ingress.yaml", "Ingress")["spec"]["rules"]
    assert (rule["host"], apex["host"]) == ("lab-agents.${INTERNAL_DOMAIN}", "lab-agents.${SECRET_DOMAIN}")
    assert apex["http"] == rule["http"]
    (literals,) = [g["literals"] for g in yaml.safe_load((lab / "app/kustomization.yaml").read_text())["configMapGenerator"]
                   if g["name"] == "agent-ui-settings"]
    origins = dict(line.split("=", 1) for line in literals)
    config = json.loads((lab / "config/openclaw.json").read_text())
    allowed = config["gateway"]["controlUi"]["allowedOrigins"]
    assert allowed == ["${OPENCLAW_UI_ORIGIN}", "${OPENCLAW_UI_APEX_ORIGIN}"]
    assert [origins[value[2:-1]] for value in allowed] == [f"https://{rule['host']}", f"https://{apex['host']}"]
