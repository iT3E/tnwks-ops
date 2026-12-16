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
import os
import re
import shlex
import subprocess
import urllib.parse
import warnings
from pathlib import Path

import pytest
import yaml
from test_agent_rollout import kustomize
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/playwright-mcp/app"
AGENT = ROOT / "kubernetes/apps/ai/agents/infra/agent"
CONFIG = AGENT / "config/openclaw.json"
PORT_CONFIG = AGENT / "config/openclaw-port.json"
POLICY = AGENT / "config/policy.jsonc"
DEPLOYMENT = AGENT / "app/deployment.yaml"
AGENT_POLICY = AGENT / "app/networkpolicy.yaml"
SERVICE = "browserless.ai.svc.cluster.local"
PROXY = "http://fetch-proxy.agents-infra.svc.cluster.local:8080"
CLUSTER = "${CLUSTER_NAME}"
USER = "operator@example.invalid"
GRANT = json.dumps({USER: ["operator.admin"]})


def config() -> dict:
    return json.loads(CONFIG.read_text())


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
            "headless": False, "stealth": False,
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
    # The repair step works on a copy of the config: the grant goes with it.
    assert "cp /home/node/config/identity-scopes.json /tmp/doctor/identity-scopes.json" in \
        container("doctor")["command"][2]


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


def test_the_release_needs_the_token_and_sets_no_timer():
    release = doc(APP / "browserless.yaml")
    app = release["spec"]["values"]["controllers"]["browserless"]["containers"]["app"]
    assert app["image"]["repository"] == "ghcr.io/browserless/chromium"
    assert app["envFrom"] == [{"secretRef": {"name": "browserless-secret"}}]
    assert app["env"]["EXTERNAL"] == f"ws://{SERVICE}:3000"
    # 0 is no timer; -1 timed out each job at once (the limiter of v2.65).
    assert app["env"]["TIMEOUT"] == "0"
    # No debug level: it logs the launch env, the token with it.
    assert "-**:debug" in app["env"]["DEBUG"]
    assert "TOKEN" not in app["env"]
    assert app["securityContext"]["runAsNonRoot"] is True


# The labs: the image of the pod on the config of git.

def config_dir(grant: str = GRANT, source: Path = CONFIG) -> Path:
    tmp = scratch()
    (tmp / "openclaw.json").write_text(source.read_text())
    (tmp / "openclaw-port.json").write_text(PORT_CONFIG.read_text())
    (tmp / "policy.jsonc").write_text(POLICY.read_text())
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


# After phase 4 (effort 0017, owner ruling R17) the infra config names its
# database by a SecretRef to OPENCLAW_DATABASE_DSN, and the product refuses a
# config whose SecretRef is unresolved. The lab runs with no network, so a
# fake value is enough: the product resolves it and opens no connection.
PLACEHOLDER_DSN = {"OPENCLAW_DATABASE_DSN": "postgresql://placeholder@127.0.0.1:1/placeholder"}


def lab_env() -> dict[str, str]:
    """A value for each env var that the config names, the user of the UI
    as the grant names it."""
    names = set(re.findall(r"\$\{([A-Z0-9_]+)(?::-[^}]*)?\}", CONFIG.read_text()))
    env = {n: "lab" for n in names}
    env.update({"OPENCLAW_UI_ALLOW_USER": USER, "TELEGRAM_ALLOW_FROM": "123456",
                "OPENCLAW_INGRESS_CIDR": "192.0.2.0/24", "OPENCLAW_UI_ORIGIN": "https://ui.example.invalid",
                "OPENCLAW_UI_SANDBOX_ORIGIN": "https://sandbox.example.invalid"})
    env.update(PLACEHOLDER_DSN)
    return env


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


# The first rollout of phase 4 (effort 0017): recover-lock runs before port.
# On the SQLite stores of before the port the product refuses the gateway key
# (PostgreSQL Gateway recovery requires its original anchor), and
# recover-lock.sh reads that refusal as no lock, so the step of infra reads the
# port key until the marker exists. One run of the image seeds the stores with
# the config of git without its database key, then runs the step as rendered
# and the direct recover-lock on each key. The data volume is private as in the
# pod: a tmpfs owned by the container user, mode 0700. The lab has no network,
# so the doctor of the seed can not reach npm. The output goes to the warnings
# summary (LAB4), which reaches the log of the job through xdist.
DEBUG = {"OPENCLAW_DEBUG": "1"}
SCRIPTS = ROOT / "kubernetes/apps/ai/agents/shared/scripts"
COMPONENT = ROOT / "kubernetes/components/agent-policy-check"
LOCK = "node /app/openclaw.mjs gateway recover-lock --json"
KEYS = {"port": "/home/node/config/openclaw-port.json",
        "gateway": "/home/node/config/openclaw.json"}
SEED = (
    "mkdir -p -m 0700 /home/node/data/state /tmp/seed; "
    "cp /seed/openclaw.json /seed/identity-scopes.json /tmp/seed/; "
    "(unset OPENCLAW_CONFIG_READONLY; "
    "export OPENCLAW_CONFIG_PATH=/tmp/seed/openclaw.json; "
    "node /app/openclaw.mjs doctor --fix --non-interactive; echo seed-doctor-exit=$?; "
    "node /app/openclaw.mjs memory status --agent infra; echo seed-memory-exit=$?); "
    "stat -c 'seed-mode %a %u %n' /home/node/data /home/node/data/state; "
    "echo SEED-STORES; find /home/node/data -name '*.sqlite*' | sort; echo SEED-END; "
)


def seed_dir() -> Path:
    """The config of git without its database key: infra before phase 4."""
    seed = scratch()
    config = json.loads(CONFIG.read_text())
    config.pop("database", None)
    (seed / "openclaw.json").write_text(json.dumps(config))
    (seed / "identity-scopes.json").write_text(GRANT)
    for path in seed.iterdir():
        path.chmod(0o644)
    seed.chmod(0o755)
    return seed


def on_seeded_state(step: dict, command: str) -> str:
    image = os.environ.get("RESTORE_TEST_IMAGE", step["image"])
    args = [docker(), "run", "--rm", "--quiet", "--network", "none", "--user", "1000:1000",
            "--tmpfs", "/home/node/data:uid=1000,gid=1000,mode=0700",
            "--tmpfs", "/tmp:mode=1777", "-v", f"{seed_dir()}:/seed:ro",
            "-v", f"{config_dir()}:/home/node/config", "-v", f"{SCRIPTS}:/scripts:ro"]
    for e in step.get("env", []):
        if "value" in e:
            args += ["-e", f"{e['name']}={e['value']}"]
    for k, v in {**lab_env(), **DEBUG}.items():
        args += ["-e", f"{k}={v}"]
    result = subprocess.run([*args, "--entrypoint", "sh", image, "-c", SEED + command],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            timeout=900, check=False)
    return result.stdout


def section(out: str, start: str, end: str) -> str:
    return out.split(start, 1)[-1].split(end, 1)[0]


def reply(text: str) -> dict:
    try:
        return json.loads(text)
    except ValueError:
        return {"unreadable": text}


@pytest.fixture(scope="module")
def lock_lab() -> dict:
    step = container("recover-lock")
    command = (f"echo STEP-BEGIN; {shlex.join(step['command'])}; echo step-exit=$?; "
               "echo STEP-END; ")
    for key, path in KEYS.items():
        command += (f"OPENCLAW_CONFIG_PATH={path} {LOCK} > /tmp/{key}.json; "
                    f"echo {key}-exit=$?; echo {key.upper()}-BEGIN; cat /tmp/{key}.json; "
                    f"echo; echo {key.upper()}-END; ")
    out = on_seeded_state(step, command)
    seed = out.split("SEED-STORES", 1)[0]
    lab = {"seed": seed, "step": section(out, "STEP-BEGIN\n", "STEP-END"),
           "stores": [line for line in section(out, "SEED-STORES\n", "SEED-END").splitlines()
                      if line]}
    for key in KEYS:
        lab[key] = section(out, f"{key.upper()}-BEGIN\n", f"{key.upper()}-END").strip()
    for store in lab["stores"]:
        warnings.warn(f"LAB4 recover-lock seed store {store}", stacklevel=1)
    marks = [line for line in out.splitlines()
             if re.match(r"seed-|port-exit=|gateway-exit=", line)]
    warnings.warn("LAB4 recover-lock marks\n" + "\n".join(marks), stacklevel=1)
    doctor = [line for line in seed.splitlines()
              if re.search(r"Doctor|Failing check|refus|EAI_AGAIN|Reason", line)]
    warnings.warn(f"LAB4 recover-lock seed doctor stores={len(lab['stores'])}\n"
                  + "\n".join(doctor[:200]), stacklevel=1)
    warnings.warn(f"LAB4 recover-lock step\n{lab['step']}", stacklevel=1)
    for key in KEYS:
        warnings.warn(f"LAB4 recover-lock raw {key} key\n{lab[key]}", stacklevel=1)
    return lab


def test_the_seed_leaves_sqlite_stores_and_its_doctor_passes(lock_lab):
    seed = lock_lab["seed"]
    assert lock_lab["stores"], seed[-4000:]
    # The product ends a doctor whose command settled but whose process stays
    # alive (open handles) after 10 s, with 143: its work is done then.
    settled = "command settled but the process is still alive" in seed
    passed = "seed-doctor-exit=0" in seed or ("seed-doctor-exit=143" in seed and settled)
    assert passed, seed[-4000:]
    assert "Doctor stopped" not in seed, seed[-4000:]


def test_the_recover_lock_step_of_infra_reads_the_port_key_on_sqlite_state(lock_lab):
    assert "recover-lock config=port" in lock_lab["step"], lock_lab["step"]
    assert "step-exit=0" in lock_lab["step"], lock_lab["step"]
    # A reply that succeeds has no ok field: present, holders, confirmation.
    got = reply(lock_lab["port"])
    assert "present" in got and "error" not in got, lock_lab["port"]


def test_the_product_refuses_the_gateway_key_on_sqlite_state(lock_lab):
    # A pin: if an upgrade of the product lifts the refusal, this test says so.
    got = reply(lock_lab["gateway"])
    assert got.get("ok") is False, lock_lab["gateway"]
    assert "requires its original anchor" in str(got.get("error")), lock_lab["gateway"]


# policy-check (the Component, owner ruling R17 point 10) is the second init
# step of infra: before port, on the gateway key, with the DSN and an empty
# state in /tmp/state. A diagnostic: the lab runs the step as rendered, then the
# commands of its script directly, and reports what the product says (LAB4
# policy-check). The DSN is the placeholder, and the lab has no network.
def policy_check_step() -> dict:
    out = subprocess.run([*kustomize(), "--load-restrictor", "LoadRestrictionsNone",
                          str(AGENT / "app")],
                         capture_output=True, text=True, timeout=120, check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    (deployment,) = [d for d in yaml.safe_load_all(out.stdout)
                     if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    pod = deployment["spec"]["template"]["spec"]
    (step,) = [c for c in pod["initContainers"] if c["name"] == "policy-check"]
    return step


@pytest.mark.xfail(strict=False, reason="diagnostic: the config of policy-check on the phase 4 "
                   "key awaits a ruling (R17 point 10); the lab has no network")
def test_policy_check_on_the_phase_4_key_with_an_empty_state():
    step = policy_check_step()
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
