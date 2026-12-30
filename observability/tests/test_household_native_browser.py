"""The native browser of the household agent (docs/apps/browserless.md).

The browser plugin of the household Gateway attaches over CDP to the shared
Browserless pod in ai, as infra does (test_infra_native_browser.py), with a
profile of its own whose pages go through the household fetch proxy.

- The coordinator only (owner 2026-12-06): the product has no browser profile
  for one agent, so finance and health deny the tool at each layer, and keep
  their own Playwright servers (fin_browser, health_browser).
- The tool asks an adult as the coordinator's Playwright server does: after
  an answer of finance or health in the session (askTools of the approval
  plugin), not to start a browser session (owner 2026-12-06).
- The profile launches a headed Chrome with no automation flag, a 1920x1080
  window on a 1920x1080 screen and WebGL on SwiftShader, and without the
  stealth of Browserless (its defaults claim Windows on a Linux host), so
  pages see an ordinary Linux Chromium whose signals agree.
- No local browser: the one profile only attaches, to the Browserless
  Service, with the token from the secret, and act:evaluate is off.
- Both adults of the UI get operator.admin (the Browser panel needs it) by
  the include of the owner's Secret, never by deviceAutoApprove. The values
  check stops the start unless the grant names each adult of the UI that is
  set, with operator.admin and nothing else.
- The steps that copy the config (doctor, official plugins, backup) take the
  grant with it.

The labs run the image of the pod and need Docker: without it a test is
skipped, except in CI.
"""

import base64
import json
import os
import re
import subprocess
import urllib.parse
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/playwright-mcp/app"
AGENT = ROOT / "kubernetes/apps/ai/agents/household/agent"
CONFIG_DIR = AGENT / "config"
CONFIG = CONFIG_DIR / "openclaw.json"
POLICY = CONFIG_DIR / "policy.jsonc"
DEPLOYMENT = AGENT / "app/deployment.yaml"
AGENT_POLICY = AGENT / "app/networkpolicy.yaml"
SERVICE = "browserless-site2.ai.svc.cluster.local"
PROXY = "http://fetch-proxy.agents-household.svc.cluster.local:8080"
CLUSTER = "${CLUSTER_NAME}"
ADULT1 = "adult1@example.invalid"
ADULT2 = "adult2@example.invalid"
GRANT = json.dumps({ADULT1: ["operator.admin"], ADULT2: ["operator.admin"]})


def config() -> dict:
    return json.loads(CONFIG.read_text())


def policy() -> dict:
    return json.loads("\n".join(line for line in POLICY.read_text().splitlines()
                                if not line.lstrip().startswith("//")))


def doc(path: Path) -> dict:
    (d,) = [d for d in yaml.safe_load_all(path.read_text()) if d]
    return d


def pod() -> dict:
    (d,) = [d for d in yaml.safe_load_all(DEPLOYMENT.read_text()) if d and d.get("kind") == "Deployment"]
    return d["spec"]["template"]["spec"]


def container(name: str) -> dict:
    spec = pod()
    (c,) = [c for c in spec["initContainers"] + spec["containers"] if c["name"] == name]
    return c


def peers(rule: dict, key: str) -> list[dict]:
    return [e["matchLabels"] for e in rule.get(key, [])]


def test_the_coordinator_alone_has_the_browser():
    c = config()
    scopes = policy()["scopes"]
    entries = c["agents"]["entries"]
    assert "browser" in c["plugins"]["allow"]
    assert "browser" in c["tools"]["sandbox"]["tools"]["alsoAllow"]
    assert "browser" not in c["tools"]["deny"]
    coordinator = entries["coordinator"]["tools"]
    assert "browser" in coordinator["alsoAllow"]
    assert "browser" not in coordinator["deny"]
    assert "browser" in scopes["coordinator"]["tools"]["alsoAllow"]["expected"]
    assert "browser" not in scopes["coordinator"]["tools"]["denyTools"]
    for i in ("finance", "health"):
        assert "browser" not in entries[i]["tools"]["alsoAllow"], i
        assert "browser" in entries[i]["tools"]["deny"], i
        assert "browser" in scopes[i]["tools"]["denyTools"], i
        assert "browser" not in scopes[i]["tools"]["alsoAllow"]["expected"], i
    # Finance and health keep a Playwright server of their own; the
    # coordinator has the native browser only.
    assert {n for n in c["mcp"]["servers"] if n.endswith("_browser")} == {"fin_browser", "health_browser"}
    # A sandboxed session may use the browser of the Gateway; no sandbox
    # browser of its own (OpenShell has none).
    assert c["agents"]["defaults"]["sandbox"]["browser"] == {"enabled": False, "allowHostControl": True}


def test_the_browser_asks_after_an_answer_only():
    host = config()["plugins"]["entries"]["host-approval"]["config"]
    assert host["mode"] == "household"
    assert "browser" in host["askTools"]
    assert "browser" not in host["alwaysAskTools"]


def test_the_one_profile_attaches_to_browserless_through_the_household_proxy():
    b = config()["browser"]
    assert b["enabled"] is True
    assert b["evaluateEnabled"] is False
    assert b["attachOnly"] is True
    assert b["ssrfPolicy"] == {"allowedHostnames": [SERVICE]}
    assert list(b["profiles"]) == [b["defaultProfile"]] == ["household"]
    for name, profile in b["profiles"].items():
        assert profile["attachOnly"] is True, name
        url = urllib.parse.urlsplit(profile["cdpUrl"])
        assert (url.scheme, url.hostname, url.port) == ("ws", SERVICE, 3000), name
        query = urllib.parse.parse_qs(url.query)
        assert query["token"] == ["${BROWSERLESS_TOKEN}"], name
        launch = json.loads(base64.b64decode(query["launch"][0]))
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
    assert auth["trustedProxy"]["allowUsers"] == ["${OPENCLAW_UI_ADULT1}", "${OPENCLAW_UI_ADULT2}"]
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


def test_each_step_that_copies_the_config_takes_the_grant():
    backup = container("backup")["command"][2]
    assert 'cp /home/node/config/openclaw.json /home/node/config/identity-scopes.json "$d/"' in backup
    assert 'OPENCLAW_CONFIG_PATH="$d/openclaw.json" exec sh /scripts/daily-backup.sh' in backup
    plugins = container("official-plugins")["command"][2]
    assert "identity-scopes.json" in plugins
    assert 'OPENCLAW_CONFIG_PATH="$d/openclaw.json" install-official-plugins' in plugins


def test_the_values_check_wants_the_token_and_the_grant():
    script = container("values-check")["command"][2]
    assert "OPENCLAW_UI_ADULT1 BROWSERLESS_TOKEN; do" in script
    assert "key=identity-scopes.json reason=empty" in script
    assert "key=identity-scopes.json reason=form" in script


def test_the_values_check_names_a_key_of_the_gateway_for_each_agent():
    """values-check finds each hash by its metadata line in the config of the
    gateway. A line that is not there stops the start of the pod, so a pull
    request that takes a key off a route must fail here first."""
    script = container("values-check")["command"][2]
    checks = dict(re.findall(r"check_hash (MCP_KEY_[A-Z]+) '([^']+)'", script))
    assert set(checks) == {"MCP_KEY_COORDINATOR", "MCP_KEY_FINANCE", "MCP_KEY_HEALTH"}
    lines = (ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml").read_text().splitlines()
    for key, metadata in checks.items():
        (i,) = [i for i, line in enumerate(lines) if metadata in line]
        assert re.search(r'keyHash: "sha256:[0-9a-f]{64}"', lines[i - 1]), key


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


def test_browserless_holds_a_browser_for_each_trust_domain():
    release = doc(APP / "browserless.yaml")
    app = release["spec"]["values"]["controllers"]["browserless"]["containers"]["app"]
    assert app["env"]["CONCURRENT"] == "4"


def test_browserless_gives_a_headed_browser_a_full_screen_and_no_shared_profile():
    values = doc(APP / "browserless.yaml")["spec"]["values"]
    controller = values["controllers"]["browserless"]
    script = controller["containers"]["app"]["command"][2]
    # The screen of the headed browser: start.sh starts none with DISPLAY set.
    assert "Xvfb :99 -noreset -screen 0 1920x1080x24" in script
    assert "export DISPLAY=:99" in script
    assert script.rstrip().endswith("exec ./scripts/start.sh")
    # No profile dir that two launches share: Browserless starts a Chrome
    # for each connection, and a second Chrome on a profile in use exits at
    # once ("Opening in existing browser session"), so each launch failed
    # while one Chrome held it (2026-12-06).
    assert "profiles" not in values["persistence"]
    assert "/profiles" not in script
    for name, profile in config()["browser"]["profiles"].items():
        launch = json.loads(base64.b64decode(urllib.parse.parse_qs(urllib.parse.urlsplit(profile["cdpUrl"]).query)["launch"][0]))
        assert "userDataDir" not in launch, name
        assert not [a for a in launch.get("args", []) if a.startswith("--user-data-dir")], name


# The labs: the image of the pod on the config of git.

def config_dir(grant: str = GRANT) -> Path:
    tmp = scratch()
    for path in CONFIG_DIR.iterdir():
        if path.is_file():
            (tmp / path.name).write_text(path.read_text())
    # The config without its database key, the household before phase 6
    # (effort 0017): these labs have no database cluster. The port labs of
    # infra run one (infra_native_browser_lab.py).
    config = json.loads((CONFIG_DIR / "openclaw.json").read_text())
    config.pop("database", None)
    (tmp / "openclaw.json").write_text(json.dumps(config, indent=2))
    (tmp / "identity-scopes.json").write_text(grant)
    for path in tmp.iterdir():
        path.chmod(0o644)
    tmp.chmod(0o755)
    return tmp


def lab(step: dict, tmp: Path, command: str, extra: dict[str, str] | None = None):
    image = os.environ.get("RESTORE_TEST_IMAGE", step["image"])
    args = [docker(), "run", "--rm", "--quiet", "--network", "none", "--user", "1000:1000",
            "-v", f"{tmp}:/home/node/config:ro",
            "--tmpfs", "/home/node/data:uid=1000,gid=1000,mode=0700", "--tmpfs", "/tmp:mode=1777"]
    for e in step.get("env", []):
        if "value" in e:
            args += ["-e", f"{e['name']}={e['value']}"]
    for k, v in (extra or {}).items():
        args += ["-e", f"{k}={v}"]
    result = subprocess.run([*args, "--entrypoint", "sh", image, "-c", command],
                            capture_output=True, text=True, timeout=600, check=False)
    return result.returncode, result.stdout + result.stderr


def lab_env() -> dict[str, str]:
    """A value for each env var that the config names, the adults of the UI
    as the grant names them."""
    names = set(re.findall(r"\$\{([A-Z0-9_]+)(?::-[^}]*)?\}", CONFIG.read_text()))
    env = {n: "lab" for n in names}
    env.update({"OPENCLAW_UI_ADULT1": ADULT1, "OPENCLAW_UI_ADULT2": ADULT2,
                "TELEGRAM_ADULT1": "123456", "TELEGRAM_ADULT2": "234567",
                "OPENCLAW_INGRESS_CIDR": "192.0.2.0/24", "OPENCLAW_UI_ORIGIN": "https://ui.example.invalid",
                "OPENCLAW_UI_PUBLIC_ORIGIN": "https://ui-public.example.invalid",
                "OPENCLAW_UI_SANDBOX_ORIGIN": "https://sandbox.example.invalid"})
    return env


def test_the_official_plugins_step_reads_the_config_with_the_grant():
    step = container("official-plugins")
    code, out = lab(step, config_dir(), step["command"][2])
    assert code == 0, out[-4000:]
    assert "Failed to read include file" not in out


@pytest.mark.parametrize(("grant", "ok"), [
    (GRANT, True),
    (json.dumps({ADULT1: ["operator.no-such-scope"], ADULT2: ["operator.admin"]}), False),
])
def test_the_product_validates_the_config_with_the_grant(grant, ok):
    step = container("official-plugins")
    code, out = lab(step, config_dir(grant), "node /app/openclaw.mjs config validate", lab_env())
    assert (code == 0) == ok, out[-4000:]
    assert "Failed to read include file" not in out


ADMIN = ["operator.admin"]


@pytest.mark.parametrize(("grant", "adult2", "ok"), [
    (GRANT, ADULT2, True),
    (json.dumps({ADULT1.upper(): ADMIN, ADULT2.upper(): ADMIN}), ADULT2, True),
    (json.dumps({ADULT1: ADMIN}), ADULT2, False),
    (json.dumps({ADULT1: ADMIN, ADULT2: ADMIN, "other@example.invalid": ADMIN}), ADULT2, False),
    (json.dumps({ADULT1: ADMIN, ADULT2: ["operator.admin", "operator.pairing"]}), ADULT2, False),
    # The second adult not set yet: the grant names the first one only.
    (json.dumps({ADULT1: ADMIN}), "pending", True),
    (GRANT, "pending", False),
    (json.dumps([ADULT1, ADULT2]), ADULT2, False),
    ("not json", ADULT2, False),
])
def test_the_values_check_takes_the_adults_of_the_ui_with_admin_only(grant, adult2, ok):
    script = container("values-check")["command"][2]
    (check,) = re.findall(r"if ! (node -e '.*?' \"\$s\") 2> /dev/null; then", script, re.DOTALL)
    command = "s=/home/node/config/identity-scopes.json; " + check + " 2> /dev/null && echo ok || echo refused"
    env = {"OPENCLAW_UI_ADULT1": ADULT1, "OPENCLAW_UI_ADULT2": adult2}
    code, out = lab(container("values-check"), config_dir(grant), command, env)
    assert code == 0, out[-2000:]
    assert out.strip().splitlines()[-1] == ("ok" if ok else "refused"), out[-2000:]
    assert "example.invalid" not in out
