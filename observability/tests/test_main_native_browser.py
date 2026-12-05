"""The native browser spike of the main agent (docs/apps/browserless.md).

The browser plugin of the Gateway attaches over CDP to a Browserless pod in
`ai`, for the Browser panel of the Control UI (live view, Take control).
The rails of the Playwright server (docs/apps/playwright-mcp.md) hold:

- The agent's own `browser` tool is denied: in the spike only the owner
  drives the browser, from the panel.
- No local browser: every profile only attaches, to the Browserless
  Service, with the token from the secret, and act:evaluate is off.
- Each page of that browser goes through the fetch proxy of main (the
  launch args), and the network policy is the wall: in from the agent pod
  of main only, out to the fetch proxy only.
"""

import base64
import json
import urllib.parse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/playwright-mcp/app"
CONFIG = ROOT / "kubernetes/apps/ai/agents/main/agent/config/openclaw.json"
AGENT_POLICY = ROOT / "kubernetes/apps/ai/agents/main/agent/app/networkpolicy.yaml"
DEPLOYMENT = ROOT / "kubernetes/apps/ai/agents/main/agent/app/deployment.yaml"
SERVICE = "browserless.ai.svc.cluster.local"
PROXY = "http://fetch-proxy.agents-main.svc.cluster.local:8080"
CLUSTER = "${CLUSTER_NAME}"


def config() -> dict:
    return json.loads(CONFIG.read_text())


def doc(path: Path) -> dict:
    (d,) = [d for d in yaml.safe_load_all(path.read_text()) if d]
    return d


def peers(rule: dict, key: str) -> list[dict]:
    return [e["matchLabels"] for e in rule.get(key, [])]


def test_the_agent_tool_is_denied():
    c = config()
    assert "browser" in c["plugins"]["allow"]
    assert "browser" in c["tools"]["deny"]
    assert "browser" not in c["tools"]["sandbox"]["tools"]["alsoAllow"]


def test_each_profile_attaches_to_browserless_only():
    b = config()["browser"]
    assert b["enabled"] is True
    assert b["evaluateEnabled"] is False
    assert b["attachOnly"] is True
    assert "ssrfPolicy" not in b, "the default: no private network"
    assert b["defaultProfile"] in b["profiles"]
    for name, p in b["profiles"].items():
        assert set(p) == {"cdpUrl", "attachOnly"}, name
        assert p["attachOnly"] is True, name
        url = urllib.parse.urlsplit(p["cdpUrl"])
        assert (url.scheme, url.hostname, url.port) == ("ws", SERVICE, 3000), name
        query = dict(q.split("=", 1) for q in url.query.split("&"))
        assert query["token"] == "${BROWSERLESS_TOKEN}", name
        launch = json.loads(base64.b64decode(query["launch"]))
        assert launch == {"args": [f"--proxy-server={PROXY}"]}, name


def test_the_values_check_wants_the_token():
    assert "BROWSERLESS_TOKEN; do" in DEPLOYMENT.read_text()


def test_the_wall_lets_in_main_only_and_out_to_the_fetch_proxy_only():
    spec = doc(APP / "browserless-networkpolicy.yaml")["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "browserless"}}
    ingress = spec["ingress"]
    assert [peers(r, "fromEndpoints") or r["fromEntities"] for r in ingress] == [
        [{"io.kubernetes.pod.namespace": "agents-main", "app.kubernetes.io/name": "agent",
          "io.cilium.k8s.policy.cluster": CLUSTER}],
        ["host"],
    ]
    for r in ingress:
        assert r["toPorts"] == [{"ports": [{"port": "3000", "protocol": "TCP"}]}]
    egress = spec["egress"]
    assert [peers(r, "toEndpoints") for r in egress] == [
        [{"io.kubernetes.pod.namespace": "agents-main", "app.kubernetes.io/name": "fetch-proxy",
          "io.cilium.k8s.policy.cluster": CLUSTER}],
        [{"io.kubernetes.pod.namespace": "kube-system", "k8s-app": "kube-dns",
          "io.cilium.k8s.policy.cluster": CLUSTER}],
    ]
    assert egress[1]["toPorts"][0]["rules"] == {"dns": [{"matchName": "fetch-proxy.agents-main.svc.cluster.local"}]}
    for r in egress:
        assert not {"toCIDR", "toCIDRSet", "toEntities", "toFQDNs", "toServices"} & set(r), r


def test_the_agent_reaches_browserless_on_its_port_only():
    egress = doc(AGENT_POLICY)["spec"]["egress"]
    rules = [r for r in egress if any(p.get("app.kubernetes.io/name") == "browserless"
                                      for p in peers(r, "toEndpoints"))]
    assert rules == [{
        "toEndpoints": [{"matchLabels": {"io.kubernetes.pod.namespace": "ai",
                                         "app.kubernetes.io/name": "browserless",
                                         "io.cilium.k8s.policy.cluster": CLUSTER}}],
        "toPorts": [{"ports": [{"port": "3000", "protocol": "TCP"}]}],
    }]


def test_the_release_needs_the_token_and_sets_no_timer():
    release = doc(APP / "browserless.yaml")
    app = release["spec"]["values"]["controllers"]["browserless"]["containers"]["app"]
    assert app["image"]["repository"] == "ghcr.io/browserless/chromium"
    assert app["envFrom"] == [{"secretRef": {"name": "browserless-secret"}}]
    assert app["env"]["EXTERNAL"] == f"ws://{SERVICE}:3000"
    assert app["env"]["TIMEOUT"] == "-1"
    assert "TOKEN" not in app["env"]
    assert app["securityContext"]["runAsNonRoot"] is True
    assert "./browserless-secret.sops.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
