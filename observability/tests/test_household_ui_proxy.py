"""The Control UI of the household agents (Design Doc of effort 0007 in
tnwks-coe, section 4.3.1): the form of the Control UI of main, for
agents-household and the group household.

- The Ingress lets in the group household only, not admins, and sends the
  UI to the sign-in check (ui-proxy), which asks the same URL with the same
  group and sends on to the gateway Service of agents-household.
- The sign-in check sets the user header of the gateway from the answer of
  the sign-in server only, and drops each identity header of the client:
  the nginx template that main had.
- The policy of the agent admits the sign-in check alone to the gateway
  port; the sign-in check lets in the internal and the public ingress
  controllers and reaches the sign-in server and that gateway only.
- The origins of the UI in the gateway config are the hosts of the internal
  and the public Ingress.
- The public Ingresses (the UI and the widget sandbox, through the
  cloudflared tunnel) have the same check and group as the internal ones,
  with the same sign-in page, and a DNS key in the cloudflare root. The
  internal Ingresses have the public hosts too, for the home network.

The pieces of the sign-in check, and its lab (a fake sign-in server and
gateway in Docker), are in test_ui_proxy.py, on the household proxy.
"""

import json
from pathlib import Path

import yaml
from test_ui_proxy import docs, one

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/household/agent/app"
CONFIG = ROOT / "kubernetes/apps/ai/agents/household/agent/config/openclaw.json"
UI = APP / "ui-proxy"
PROXY = UI / "ui-proxy.yaml"
NAMESPACE = "agents-household"
LABEL = "ui-proxy"
AUTH_URL = ("${OAUTH2_PROXY_URL:=http://oauth2-proxy.auth.svc.cluster.local:80}"
            "/oauth2/auth?allowed_groups=household")
PUBLIC_SIGNIN = "https://oauth2.${SECRET_DOMAIN}/oauth2/start?rd=$scheme://$host$escaped_request_uri"
CLOUDFLARE = ROOT / "infrastructure/terraform/environments/prod/cloudflare/main.tf"


def gateway() -> dict:
    return json.loads(CONFIG.read_text())["gateway"]


def settings() -> dict[str, str]:
    kustomization = yaml.safe_load((UI / "kustomization.yaml").read_text())
    (generator,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "ui-proxy-settings"]
    return dict(literal.split("=", 1) for literal in generator["literals"])


def sandbox() -> dict:
    return json.loads(CONFIG.read_text())["mcp"]["apps"]


def ui_settings() -> dict[str, str]:
    kustomization = yaml.safe_load((APP / "kustomization.yaml").read_text())
    (generator,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "agent-ui-settings"]
    return dict(literal.split("=", 1) for literal in generator["literals"])


def test_the_ingress_lets_in_the_group_household_and_sends_the_ui_to_the_proxy():
    ingress = one(APP / "ingress.yaml", "Ingress")
    annotations = ingress["metadata"]["annotations"]
    assert annotations["nginx.ingress.kubernetes.io/auth-url"] == AUTH_URL
    assert annotations["nginx.ingress.kubernetes.io/auth-response-headers"] == "X-Auth-Request-Email"
    assert ingress["spec"]["ingressClassName"] == "nginx-internal"
    # The web app of the household is agents.<internal domain>, and on the
    # home network the public host too, with the same paths.
    rule, apex = ingress["spec"]["rules"]
    assert rule["host"] == "agents.${INTERNAL_DOMAIN}"
    assert apex == {**rule, "host": "agents.${SECRET_DOMAIN}"}
    assert ingress["spec"]["tls"] == [{"hosts": [rule["host"], apex["host"]]}]
    # One sign-in page for both hosts.
    assert annotations["nginx.ingress.kubernetes.io/auth-signin"] == PUBLIC_SIGNIN
    (route,) = rule["http"]["paths"]
    assert route["backend"]["service"] == {"name": LABEL, "port": {"name": "ui"}}
    # The origin of the UI is the host of the Ingress.
    assert ui_settings()["OPENCLAW_UI_ORIGIN"] == f"https://{rule['host']}"
    assert gateway()["controlUi"]["allowedOrigins"] == ["${OPENCLAW_UI_ORIGIN}", "${OPENCLAW_UI_PUBLIC_ORIGIN}"]
    # The proxy asks the same URL and group, and sends on to the gateway
    # Service of this namespace.
    assert settings() == {"UI_PROXY_AUTH_URL": AUTH_URL,
                          "UI_PROXY_UPSTREAM": f"agent.{NAMESPACE}.svc.cluster.local:{gateway()['port']}",
                          # The sandbox route of the dashboard widgets, the form of
                          # infra (test_infra_ui_proxy.py).
                          "UI_PROXY_SANDBOX_UPSTREAM":
                              f"agent.{NAMESPACE}.svc.cluster.local:{gateway()['port'] + 1}"}
    resources = yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    assert {"./ui-proxy", "./ingress.yaml", "./service.yaml"} <= set(resources)


def test_the_gateway_binds_the_pod_network_behind_the_trusted_proxy():
    g = gateway()
    assert g["bind"] == "lan"
    assert g["auth"]["mode"] == "trusted-proxy"
    assert g["auth"]["trustedProxy"]["userHeader"] == "x-auth-request-email"
    assert g["auth"]["trustedProxy"]["allowUsers"] == ["${OPENCLAW_UI_ADULT1}", "${OPENCLAW_UI_ADULT2}"]
    service = one(APP / "service.yaml", "Service")
    assert service["metadata"]["name"] == "agent"
    assert service["spec"]["selector"] == {"app.kubernetes.io/name": "agent"}
    assert service["spec"]["ports"] == [{"name": "gateway", "port": g["port"], "targetPort": "gateway"},
                                        {"name": "sandbox", "port": sandbox()["sandboxPort"], "targetPort": "sandbox"}]
    assert service["spec"].get("type", "ClusterIP") == "ClusterIP"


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
    for path in (ROOT / "kubernetes/apps/ai/agents/household").rglob("*.yaml"):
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
    release = ROOT / "kubernetes/apps/ai/agents/household/sandbox-gateway/app/helmrelease.yaml"
    assert "allowed_pod_labels" not in release.read_text()


def test_the_sandbox_origin_is_its_own_host_behind_the_same_check():
    """The HTML widgets of the dashboard load their frame from a sandbox
    origin other than the one of the UI (mcp.apps.sandboxOrigin): its own
    Ingress with the same check and group as the UI, to the sandbox port of
    the proxy, and on to the sandbox listener of the gateway. MCP Apps stay
    off. A container with no UI settings reads a fallback that OpenClaw takes
    as a URL and that never resolves."""
    assert sandbox() == {"sandboxOrigin": "${OPENCLAW_UI_SANDBOX_ORIGIN:-https://widget-sandbox.invalid}",
                         "sandboxPort": gateway()["port"] + 1}
    (deployment,) = [d for d in docs(APP / "deployment.yaml") if d.get("kind") == "Deployment"]
    (agent,) = [c for c in deployment["spec"]["template"]["spec"]["containers"] if c["name"] == "agent"]
    assert {"configMapRef": {"name": "agent-ui-settings"}} in agent["envFrom"]
    ingress = one(APP / "sandbox-ingress.yaml", "Ingress")
    assert ingress["metadata"]["annotations"]["nginx.ingress.kubernetes.io/auth-url"] == AUTH_URL
    assert ingress["spec"]["ingressClassName"] == "nginx-internal"
    assert ingress["metadata"]["annotations"]["nginx.ingress.kubernetes.io/auth-signin"] == PUBLIC_SIGNIN
    rule, apex = ingress["spec"]["rules"]
    assert rule["host"] == "agents-sandbox.${INTERNAL_DOMAIN}"
    assert apex == {**rule, "host": "agents-sandbox.${SECRET_DOMAIN}"}
    assert ingress["spec"]["tls"] == [{"hosts": [rule["host"], apex["host"]]}]
    (route,) = rule["http"]["paths"]
    assert route["backend"]["service"] == {"name": LABEL, "port": {"name": "sandbox"}}
    assert "./sandbox-ingress.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    # OpenClaw takes one sandbox origin: the public host, which a browser
    # on and off the home network reaches, for both UI hosts.
    public = one(APP / "sandbox-ingress-public.yaml", "Ingress")
    assert public["metadata"]["annotations"] == {
        "nginx.ingress.kubernetes.io/auth-url": AUTH_URL, "nginx.ingress.kubernetes.io/auth-signin": PUBLIC_SIGNIN}
    assert public["spec"]["ingressClassName"] == "nginx"
    (public_rule,) = public["spec"]["rules"]
    assert public_rule["host"] == "agents-sandbox.${SECRET_DOMAIN}"
    (public_route,) = public_rule["http"]["paths"]
    assert public_route["backend"]["service"] == {"name": LABEL, "port": {"name": "sandbox"}}
    origin = ui_settings()["OPENCLAW_UI_SANDBOX_ORIGIN"]
    assert origin == f"https://{public_rule['host']}"
    assert origin not in (ui_settings()["OPENCLAW_UI_ORIGIN"], ui_settings()["OPENCLAW_UI_PUBLIC_ORIGIN"])
    assert "./sandbox-ingress-public.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    assert '"agents-sandbox",' in CLOUDFLARE.read_text()


def test_the_public_ingress_has_the_check_of_the_internal_one():
    """The public host of the UI, on the public controller behind the
    cloudflared tunnel: the same check, group, sign-in page, user header and
    timeouts as the internal Ingress. Its origin is in the gateway config and
    its DNS key in the cloudflare root."""
    internal = one(APP / "ingress.yaml", "Ingress")
    public = one(APP / "ingress-public.yaml", "Ingress")
    annotations = public["metadata"]["annotations"]
    assert annotations["nginx.ingress.kubernetes.io/auth-signin"] == PUBLIC_SIGNIN
    assert annotations == internal["metadata"]["annotations"]
    assert public["spec"]["ingressClassName"] == "nginx"
    (rule,) = public["spec"]["rules"]
    assert rule["host"] == "agents.${SECRET_DOMAIN}"
    (route,) = rule["http"]["paths"]
    assert route["backend"]["service"] == {"name": LABEL, "port": {"name": "ui"}}
    assert ui_settings()["OPENCLAW_UI_PUBLIC_ORIGIN"] == f"https://{rule['host']}"
    assert "./ingress-public.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    assert '"agents",' in CLOUDFLARE.read_text()
