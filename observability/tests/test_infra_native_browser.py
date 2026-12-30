"""The native browser of the infra agent (docs/apps/browserless.md).

The browser plugin of the Gateway attaches over CDP to a Browserless pod in
`ai`, for the Browser panel of the Control UI (live view, Take control).
The panel needs an operator.admin connection (the product sets that scope
on browser.request), so the one user of the UI gets operator.admin by
gateway.auth.identityScopes: a grant of the connection only, never of the
device, and each use is in the security audit log. The rails of the
Playwright server (docs/apps/playwright-mcp.md) hold:

- The agent drives the browser with its own `browser` tool, with no prompt
  (owner 2026-12-06), and the owner watches and takes over in the panel.
  The browser servers of MCP stay denied.
- No local browser: every profile only attaches, to the Browserless
  Service, with the token from the secret, and act:evaluate is off.
- Each page of that browser goes through the fetch proxy of infra (the
  launch args), and the network policy is the wall: in from the agent pods
  of infra and household only, out to the fetch proxies of those two trust
  domains only (the household side: test_household_native_browser.py).
- The launch is the household one with the proxy of infra: a headed Chrome
  with no automation flag, no stealth, a 1920x1080 window, en-US and WebGL
  on SwiftShader, so a bot wall such as Cloudflare's lets the pages through
  (owner 2026-12-07).
- deviceAutoApprove never grants admin; only the include of the owner's
  Secret does, and the values check stops the start unless it names the
  one user of the UI with operator.admin and nothing else.

The labs run the image of the pod: the official plugins step with the
include, `openclaw config validate` on the config of git, and the check
of the grant. They need Docker: without it a test is skipped, except in CI.
"""

import base64
import json
import re
import subprocess
import urllib.parse
import warnings

import pytest
import yaml
from infra_native_browser_lab import (
    AGENT,
    AGENT_POLICY,
    APP,
    CLUSTER,
    COMPONENT,
    CONFIG,
    DEBUG,
    GRANT,
    KEYS,
    PLACEHOLDER_DSN,
    POLICY,
    PORT_CONFIG,
    PROXY,
    SERVICE,
    USER,
    config,
    config_dir,
    container,
    doc,
    env_names,
    lab,
    lab_env,
    peers,
    pod,
    policy_check_step,
    rendered_agent,
)
from test_hand_written_rules import docker


def test_the_agent_drives_the_browser():
    c = config()
    policy = json.loads("\n".join(line for line in POLICY.read_text().splitlines()
                                  if not line.lstrip().startswith("//")))
    scope = policy["scopes"]["infra"]["tools"]
    entry = c["agents"]["entries"]["infra"]["tools"]
    assert "browser" in c["plugins"]["allow"]
    for allow in (c["tools"]["sandbox"]["tools"]["alsoAllow"], entry["alsoAllow"], scope["alsoAllow"]["expected"]):
        assert "browser" in allow
    for deny in (c["tools"]["deny"], entry["deny"], scope["denyTools"]):
        assert "browser" not in deny
        # The Playwright routes of MCP stay out.
        assert {"browser__*", "*_browser__*"} <= set(deny)
    # A sandboxed session may use the browser of the Gateway (the cluster
    # profile); no sandbox browser of its own (OpenShell has none).
    assert c["agents"]["defaults"]["sandbox"]["browser"] == {"enabled": False, "allowHostControl": True}
    # No prompt: host-approval names no browser tool.
    host = c["plugins"]["entries"]["host-approval"]["config"]
    assert not [t for t in host.get("promptTools", []) if "browser" in t]


def test_each_profile_attaches_to_browserless_only():
    b = config()["browser"]
    assert b["enabled"] is True
    assert b["evaluateEnabled"] is False
    assert b["attachOnly"] is True
    # The product checks a remote CDP host with the page policy, and the
    # Service resolves to a private address: only that one host is allowed.
    # No private network for a page.
    assert b["ssrfPolicy"] == {"allowedHostnames": [SERVICE]}
    assert b["defaultProfile"] in b["profiles"]
    for name, p in b["profiles"].items():
        assert set(p) == {"cdpUrl", "attachOnly"}, name
        assert p["attachOnly"] is True, name
        url = urllib.parse.urlsplit(p["cdpUrl"])
        assert (url.scheme, url.hostname, url.port) == ("ws", SERVICE, 3000), name
        query = dict(q.split("=", 1) for q in url.query.split("&"))
        assert query["token"] == "${BROWSERLESS_TOKEN}", name
        launch = json.loads(base64.b64decode(query["launch"]))
        assert launch == {
            "headless": False, "stealth": False, "defaultViewport": None,
            "ignoreDefaultArgs": ["--enable-automation"],
            "args": [f"--proxy-server={PROXY}", "--disable-blink-features=AutomationControlled",
                     "--window-size=1920,1080", "--lang=en-US",
                     "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
        }, name


def test_admin_comes_from_the_include_of_the_owner_only():
    auth = config()["gateway"]["auth"]
    assert auth["identityScopes"] == {"$include": "./identity-scopes.json"}
    scopes = auth["trustedProxy"]["deviceAutoApprove"]["scopes"]
    assert scopes == ["operator.read", "operator.write", "operator.questions"]
    resources = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())["resources"]
    assert "./secret-identity-scopes.sops.yaml" in resources
    (volume,) = [v for v in pod()["volumes"] if v["name"] == "config"]
    assert volume["projected"]["sources"] == [
        {"configMap": {"name": "agent-config"}},
        {"secret": {"name": "agent-identity-scopes",
                    "items": [{"key": "identity-scopes.json", "path": "identity-scopes.json"}]}},
    ]


def test_the_values_check_wants_the_token_and_the_grant():
    script = container("values-check")["command"][2]
    assert "BRAVE_API_KEY BROWSERLESS_TOKEN; do" in script
    assert "key=identity-scopes.json reason=empty" in script
    assert "key=identity-scopes.json reason=form" in script


def test_the_wall_lets_in_the_two_agents_only_and_out_to_their_fetch_proxies_only():
    spec = doc(APP / "browserless-networkpolicy.yaml")["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "browserless"}}
    ingress = spec["ingress"]
    assert [peers(r, "fromEndpoints") or r["fromEntities"] for r in ingress] == [
        [{"io.kubernetes.pod.namespace": "agents-infra", "app.kubernetes.io/name": "agent",
          "io.cilium.k8s.policy.cluster": CLUSTER},
         {"io.kubernetes.pod.namespace": "agents-household", "app.kubernetes.io/name": "agent",
          "io.cilium.k8s.policy.cluster": CLUSTER}],
        ["host"],
    ]
    for r in ingress:
        assert r["toPorts"] == [{"ports": [{"port": "3000", "protocol": "TCP"}]}]
    egress = spec["egress"]
    assert [peers(r, "toEndpoints") for r in egress] == [
        [{"io.kubernetes.pod.namespace": "agents-infra", "app.kubernetes.io/name": "fetch-proxy",
          "io.cilium.k8s.policy.cluster": CLUSTER},
         {"io.kubernetes.pod.namespace": "agents-household", "app.kubernetes.io/name": "fetch-proxy",
          "io.cilium.k8s.policy.cluster": CLUSTER}],
        [{"io.kubernetes.pod.namespace": "kube-system", "k8s-app": "kube-dns",
          "io.cilium.k8s.policy.cluster": CLUSTER}],
    ]
    assert egress[1]["toPorts"][0]["rules"] == {"dns": [{"matchName": "fetch-proxy.agents-infra.svc.cluster.local"},
                                                        {"matchName": "fetch-proxy.agents-household.svc.cluster.local"}]}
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


def test_the_agent_reaches_the_browser_of_site_2_on_its_port_only():
    """Beside the rule above, and by the name of the other cluster
    (docs/apps/browserless.md, "The move to site 2")."""
    egress = doc(AGENT_POLICY)["spec"]["egress"]
    rules = [r for r in egress if any(p.get("app.kubernetes.io/name") == "browserless-site2"
                                      for p in peers(r, "toEndpoints"))]
    assert rules == [{
        "toEndpoints": [{"matchLabels": {"io.kubernetes.pod.namespace": "ai",
                                         "app.kubernetes.io/name": "browserless-site2",
                                         "io.cilium.k8s.policy.cluster": "${PEER_CLUSTER_NAME}"}}],
        "toPorts": [{"ports": [{"port": "3000", "protocol": "TCP"}]}],
    }]


def test_the_release_needs_the_token_and_sets_no_timer():
    release = doc(APP / "browserless.yaml")
    app = release["spec"]["values"]["controllers"]["browserless"]["containers"]["app"]
    assert app["image"]["repository"] == "ghcr.io/browserless/chromium"
    assert app["envFrom"] == [{"secretRef": {"name": "browserless-secret"}}]
    # The browser of site 1, which household still uses.
    assert app["env"]["EXTERNAL"] == "ws://browserless.ai.svc.cluster.local:3000"
    # 0 is no timer; -1 timed out each job at once (the limiter of v2.65).
    assert app["env"]["TIMEOUT"] == "0"
    # The time zone of the home address that the sites see, not UTC.
    assert app["env"]["TZ"] == "$" + "{TIMEZONE}"
    # No debug level: it logs the launch env, the token with it.
    assert "-**:debug" in app["env"]["DEBUG"]
    assert "TOKEN" not in app["env"]
    assert app["securityContext"]["runAsNonRoot"] is True


# The labs: the image of the pod on the config of git.


def test_the_official_plugins_step_reads_the_config_with_the_grant():
    step = container("official-plugins")
    # The port key of infra: the connection and no family override. Once state
    # is on postgres, the product opens the PostgreSQL connection in
    # install-official-plugins (CI log at c83fce88: ECONNREFUSED 127.0.0.1:1),
    # and the lab has no network. The owner checks 2 and 3 of the rollout cover
    # the real connection; test_agent_database_port.py pins the step after port
    # and with the DSN. The CLI debug flag prints the reason of a failed command.
    code, out = lab(step, config_dir(source=PORT_CONFIG), step["command"][2],
                    {**PLACEHOLDER_DSN, **DEBUG})
    assert code == 0, out[-4000:]
    assert "Failed to read include file" not in out


@pytest.mark.parametrize(("grant", "ok"), [
    (GRANT, True),
    (json.dumps({USER: ["operator.no-such-scope"]}), False),
])
def test_the_product_validates_the_config_with_the_grant(grant, ok):
    step = container("official-plugins")
    code, out = lab(step, config_dir(grant), "node /app/openclaw.mjs config validate", lab_env())
    assert (code == 0) == ok, out[-4000:]
    assert "Failed to read include file" not in out


@pytest.mark.parametrize(("grant", "ok"), [
    (GRANT, True),
    (json.dumps({USER.upper(): ["operator.admin"]}), True),
    (json.dumps({"other@example.invalid": ["operator.admin"]}), False),
    (json.dumps({USER: ["operator.admin"], "other@example.invalid": ["operator.admin"]}), False),
    (json.dumps({USER: ["operator.admin", "operator.pairing"]}), False),
    (json.dumps([USER]), False),
    ("not json", False),
])
def test_the_values_check_takes_only_the_one_user_with_admin(grant, ok):
    script = container("values-check")["command"][2]
    (check,) = re.findall(r"if ! (node -e '.*?' \"\$s\") 2> /dev/null; then", script, re.DOTALL)
    command = "s=/home/node/config/identity-scopes.json; " + check + " 2> /dev/null && echo ok || echo refused"
    code, out = lab(container("values-check"), config_dir(grant), command, {"OPENCLAW_UI_ALLOW_USER": USER})
    assert code == 0, out[-2000:]
    assert out.strip().splitlines()[-1] == ("ok" if ok else "refused"), out[-2000:]
    assert "example.invalid" not in out


def test_policy_check_on_the_phase_4_key_with_an_empty_state():
    # R17 point 10 as amended at 17:30 UTC: the rendered step reads the port
    # key (the connection, no family override), so with no network it passes.
    step = policy_check_step()
    paths = [e["value"] for e in step["env"] if e["name"] == "OPENCLAW_CONFIG_PATH"]
    assert paths == [KEYS["port"]]
    agents = list(json.loads(CONFIG.read_text())["agents"]["entries"])
    command = "sh /policy-check/policy-check.sh; echo step-exit=$?; "
    for agent in agents:
        command += (f"echo RAW-BEGIN {agent}; "
                    f"node /app/openclaw.mjs policy check --agent {agent} --json; "
                    "echo policy-exit=$?; "
                    f"node /app/openclaw.mjs sandbox explain --agent {agent} --json; "
                    "echo explain-exit=$?; ")
    command += "echo RAW-BEGIN state; stat -c 'state-mode %a %u %n' /tmp/state; ls -a /tmp/state"
    args = [docker(), "run", "--rm", "--quiet", "--network", "none", "--read-only",
            "--user", "1000:1000", "-v", f"{config_dir()}:/home/node/config:ro",
            "-v", f"{COMPONENT}:/policy-check:ro", "--tmpfs", "/tmp:mode=1777"]
    for e in step["env"]:
        if "value" in e:
            args += ["-e", f"{e['name']}={e['value']}"]
    for k, v in {**lab_env(), **DEBUG}.items():
        args += ["-e", f"{k}={v}"]
    result = subprocess.run([*args, "--entrypoint", "sh", step["image"], "-c", command],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            timeout=900, check=False)
    parts = result.stdout.split("RAW-BEGIN ")
    names = sorted(e["name"] for e in step["env"])
    warnings.warn(f"LAB4 policy-check step env={names}\n{parts[0]}", stacklevel=1)
    for part in parts[1:]:
        warnings.warn(f"LAB4 policy-check raw {part[:6000]}", stacklevel=1)
    assert "step-exit=0" in parts[0], result.stdout[-3000:]


def test_the_rendered_port_step_runs_the_product_itself():
    # The shim of the lab (OPENCLAW_CLI) is a lab artifact: nothing the pod
    # renders sets it, so port in the pod fails on any exit of its doctor.
    spec, maps = rendered_agent()
    for c in [*spec.get("initContainers", []), *spec["containers"]]:
        assert "OPENCLAW_CLI" not in env_names(c, maps), c["name"]


def test_the_rendered_port_step_has_no_read_only_config():
    # The product refuses to publish a port while OPENCLAW_CONFIG_READONLY is
    # set ("observed OPENCLAW_CONFIG_READONLY", the lab of phase 4). The Secret
    # agent-secret of envFrom has no such key either (its key names in git).
    spec, maps = rendered_agent()
    (port,) = [c for c in spec["initContainers"] if c["name"] == "port"]
    assert "OPENCLAW_CONFIG_READONLY" not in env_names(port, maps), port.get("env")
