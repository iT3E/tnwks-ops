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
import time
import urllib.parse
import uuid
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



# Phase 4 on a real PostgreSQL (effort 0017): a throwaway server of the image
# of the cluster (infra/db/app/imagecatalog.yaml, by digest) on an internal
# docker network, with trust auth for that network only, so the DSN holds no
# password. As with the Database CR, the database is owned by a runtime role
# with no superuser, createrole, createdb, replication or bypassrls, and the
# superuser makes the extensions vector, pg_trgm and unaccent. On a private
# state seeded with SQLite stores, the real port step runs with the DSN to the
# lab database; then the steps that read the gateway key after the marker
# (recover-lock, doctor, memory status, policy-check on an empty state) and
# policy-check on the port key. A second, fresh database is the first rollout:
# the rendered policy-check (the port key, R17 point 10 as amended) makes no
# table there, then port ports. Port, recover-lock, doctor and memory status
# on the gateway key after the port, and policy-check on the port key are
# asserted. Policy-check on the gateway key is a diagnostic only (the step of
# the pod reads the port key) and stays an expected failure.
PG_BIN = "export PATH=/usr/lib/postgresql/17/bin:$PATH; "
# UTF8 and the C locale, as CNPG makes its databases: the product refuses a
# database that is not UTF8.
PG_START = (PG_BIN + "initdb -D /tmp/pg -U postgres --auth=trust --encoding=UTF8 --locale=C "
            "> /tmp/initdb.log 2>&1 || { cat /tmp/initdb.log; exit 1; }; "
            "echo 'host all all samenet trust' >> /tmp/pg/pg_hba.conf; "
            "exec postgres -D /tmp/pg -c 'listen_addresses=*' -c unix_socket_directories=/tmp")
ROLE = "openclaw_infra"
DATABASES = {"ported": "openclaw_infra", "first": "openclaw_infra_fresh",
             "crash": "openclaw_infra_crash"}
PORT_OK = "port: result=ok families=state,agent back=ok"
PENDING = "phase 4 on a real database: reported, not decided yet (effort 0017)"
GATEWAY_KEY_ONLY = ("diagnostic: the policy-check of the pod reads the port key (R17 point 10 "
                    "as amended); the gateway key is reported only")
MARKS = ("echo MARKS-BEGIN; ls -a /home/node/data; echo progress:; "
         "cat /home/node/data/.tnwks-database-port; echo; echo ported:; "
         "cat /home/node/data/.tnwks-database-ported; echo; echo MARKS-END; ")


def pg_image() -> str:
    text = (ROOT / "kubernetes/apps/ai/agents/infra/db/app/imagecatalog.yaml").read_text()
    found = re.search(r"image: (\S+@sha256:[0-9a-f]{64})", text)
    assert found, text
    return found[1]


def pg_sql(name: str, sql: str, database: str = "postgres") -> subprocess.CompletedProcess:
    script = (PG_BIN + f"psql -h /tmp -U postgres -d {database} -v ON_ERROR_STOP=1 -Atc "
              + shlex.quote(sql))
    return subprocess.run([docker(), "exec", "--user", "postgres", name, "sh", "-c", script],
                          capture_output=True, text=True, timeout=120, check=False)


@pytest.fixture(scope="module")
def lab_db():
    tool = docker()
    name = f"lab4-pg-{uuid.uuid4().hex[:10]}"
    net = f"{name}-net"
    try:
        made = subprocess.run([tool, "network", "create", "--internal", net],
                              capture_output=True, text=True, timeout=120, check=False)
        assert made.returncode == 0, made.stderr
        started = subprocess.run([tool, "run", "-d", "--quiet", "--name", name, "--network", net,
                                  "--network-alias", "pg", "--user", "postgres",
                                  "--tmpfs", "/tmp:mode=1777", "--entrypoint", "sh",
                                  pg_image(), "-c", PG_START],
                                 capture_output=True, text=True, timeout=600, check=False)
        assert started.returncode == 0, started.stderr
        deadline = time.monotonic() + 120
        while pg_sql(name, "SELECT 1").returncode != 0:
            if time.monotonic() > deadline:
                logs = subprocess.run([tool, "logs", name], capture_output=True, text=True,
                                      timeout=60, check=False)
                pytest.fail((logs.stdout + logs.stderr)[-3000:])
            time.sleep(2)
        statements = [(f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB "
                       "NOREPLICATION NOBYPASSRLS")]
        statements += [f"CREATE DATABASE {db} OWNER {ROLE}" for db in DATABASES.values()]
        for statement in statements:
            done = pg_sql(name, statement)
            assert done.returncode == 0, done.stderr
        for db in DATABASES.values():
            for extension in ("vector", "pg_trgm", "unaccent"):
                done = pg_sql(name, f"CREATE EXTENSION {extension}", db)
                assert done.returncode == 0, done.stderr
        role = pg_sql(name, "SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication, "
                            f"rolbypassrls FROM pg_roles WHERE rolname = '{ROLE}'").stdout.strip()
        version = pg_sql(name, "SELECT current_setting('server_version'), "
                         "pg_encoding_to_char(encoding) FROM pg_database "
                         f"WHERE datname = '{DATABASES['ported']}'").stdout.strip()
        warnings.warn(f"LAB4 pg image={pg_image()} role={role} version={version}", stacklevel=1)
        assert role == "f|f|f|f|f", role
        yield {"name": name, "net": net}
    finally:
        subprocess.run([tool, "rm", "-f", name], capture_output=True, timeout=120, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, timeout=120,
                       check=False)


def in_step(step: dict, command: str, **extra: str) -> str:
    """The command in a subshell with the plain env values of the step."""
    env = {e["name"]: e["value"] for e in step.get("env", []) if "value" in e}
    env.update(extra)
    exports = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
    return f"(export {exports}; {command})"


def stage(name: str, command: str) -> str:
    return f"echo {name}-BEGIN; {command}; echo {name.lower()}-exit=$?; echo {name}-END; "


def raw_check() -> str:
    agents = json.loads(CONFIG.read_text())["agents"]["entries"]
    return "; ".join(f"node /app/openclaw.mjs policy check --agent {a} --json; "
                     f"node /app/openclaw.mjs sandbox explain --agent {a} --json"
                     for a in agents)


def check(key: str, state: str) -> str:
    command = f"sh /policy-check/policy-check.sh; echo script-exit=$?; {raw_check()}"
    return in_step(policy_check_step(), command,
                   OPENCLAW_CONFIG_PATH=KEYS[key], OPENCLAW_STATE_DIR=state)


def rendered_check() -> str:
    """policy-check as the pod runs it: the env of the rendered step, so the
    config path of the patch of the infra app (the port key)."""
    command = f"sh /policy-check/policy-check.sh; echo script-exit=$?; {raw_check()}"
    return in_step(policy_check_step(), command)


# Lab only (effort 0017), never in the pod: in the docker lab the doctor of
# port ends its work (Doctor complete.) but stays alive on its stdio and a
# timer, and the product ends it after 10 s with 143, which port reads as a
# failed doctor. The doctor of the pod exits 0 (its live log ends at Doctor
# complete.). So in the lab port runs the product through this shim (port takes
# its command from OPENCLAW_CLI): it runs the real product, reads that one case
# of the doctor as 0, and passes every other exit through unchanged. What
# keeps the lab doctor alive is one pending timer; no child process survives
# it. The pod never sets OPENCLAW_CLI
# (test_the_rendered_port_step_runs_the_product_itself).
LAB_SHIM = """\
out=$(mktemp /tmp/oc-shim.XXXXXX)
node /app/openclaw.mjs "$@" > "$out" 2>&1
rc=$?
cat "$out"
if [ "$1" = doctor ]; then
  echo "lab-shim: doctor exit=$rc"
fi
if [ "$1" = doctor ] && [ "$rc" -eq 143 ] && grep -qF 'Doctor complete.' "$out" \\
    && grep -qF 'command settled but the process is still alive' "$out" \\
    && ! grep -qF 'Doctor stopped' "$out"; then
  echo "lab-shim: doctor exit 143 after Doctor complete read as 0"
  rc=0
fi
rm -f "$out"
exit "$rc"
"""
LAB_CLI = {"OPENCLAW_CLI": "sh /lab/oc-shim.sh"}
# memory status resolves the key of its remote search before it reads the state;
# a placeholder lets it get that far in the lab.
MEMORY_KEY = {"LITELLM_KEY_INFRA": "lab"}


def lab_shim() -> Path:
    shim = scratch()
    (shim / "oc-shim.sh").write_text(LAB_SHIM)
    (shim / "oc-shim.sh").chmod(0o644)
    shim.chmod(0o755)
    return shim


MANIFEST_PATH = "/home/node/data/state/recovery/database-port/manifest.json"


def manifest(name: str) -> str:
    """The recovery manifest that an interrupted port leaves, if any."""
    return stage(name, f"cat {MANIFEST_PATH}")


def as_port(command: str) -> str:
    """As in the pod: the port container sets no OPENCLAW_CONFIG_READONLY, and
    the product refuses to publish a port while it is set. The lab container
    has the env of recover-lock, which sets it, so a run of port unsets it."""
    return f"unset OPENCLAW_CONFIG_READONLY; {command}"


def as_doctor(command: str) -> str:
    """As in the pod: the doctor container sets no OPENCLAW_CONFIG_READONLY (its
    own env in deployment.yaml), so the doctor repairs its copy of the config.
    The lab container has the env of recover-lock, which sets it."""
    return f"unset OPENCLAW_CONFIG_READONLY; {command}"


# The doctor prints these when it can not use its config, or when it stops.
DOCTOR_REFUSALS = ("Config unavailable", "Unrecognized key", "Config repairs pending",
                   "Doctor blocked")


def port_step() -> str:
    step = container("port")
    return stage("PORT", in_step(step, as_port(shlex.join(step["command"])), **LAB_CLI))


def in_lab(name: str, command: str) -> str:
    result = subprocess.run([docker(), "exec", name, "sh", "-c", command],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            timeout=1800, check=False)
    return result.stdout


def tables(lab: dict, database: str) -> str:
    return pg_sql(lab["name"], "SELECT count(*) FROM pg_tables WHERE schemaname "
                  "NOT IN ('pg_catalog', 'information_schema')", database).stdout.strip()


# The seed mirrors the history of a real pod before phase 4, on a network that
# reaches npm: on each start the pod runs doctor --fix, then the step
# official-plugins (its own command, on the config without its database key in
# place of /home/node/config), then memory status. A seed that has not
# converged after a second start fails the scenarios loudly: without npm, the
# upgrade of the plugin brave stayed unfinished and port stopped in its doctor.
# Only then does the container leave the default network for the internal lab
# network, where the steps run (each in docker exec, then the count of tables).
SEED_FAULTS = ("upgrade is unfinished", "has not converged", "Doctor stopped")


def pg_seed() -> str:
    plugins = container("official-plugins")
    command = [x.replace("/home/node/config/", "/tmp/seed/") for x in plugins["command"]]
    return ("mkdir -p -m 0700 /home/node/data/state /tmp/seed; "
            "cp /seed/openclaw.json /seed/identity-scopes.json /tmp/seed/; "
            "(unset OPENCLAW_CONFIG_READONLY; "
            "export OPENCLAW_CONFIG_PATH=/tmp/seed/openclaw.json; "
            "node /app/openclaw.mjs doctor --fix --non-interactive; echo seed-doctor-exit=$?); "
            f"{in_step(plugins, shlex.join(command))}; echo seed-plugins-exit=$?; "
            "(export OPENCLAW_CONFIG_PATH=/tmp/seed/openclaw.json; "
            "node /app/openclaw.mjs memory status --agent infra; echo seed-memory-exit=$?); "
            # As the step memory-index of the pod, so that the agent family has
            # stores to port (with no network the index may fail; reported).
            "(export OPENCLAW_CONFIG_PATH=/tmp/seed/openclaw.json; timeout -k 10 180 "
            "node /app/openclaw.mjs memory index --agent infra; echo seed-index-exit=$?); "
            "stat -c 'seed-mode %a %u %n' /home/node/data /home/node/data/state; "
            "echo SEED-STORES; find /home/node/data -name '*.sqlite*' | sort; echo SEED-END; ")


def seed_problems(seed: str) -> list[str]:
    """What keeps the seed from being the state of a pod that has started."""
    problems = [x for x in seed.splitlines() if any(f in x for f in SEED_FAULTS)]
    settled = "command settled but the process is still alive" in seed
    if not ("seed-doctor-exit=0" in seed or ("seed-doctor-exit=143" in seed and settled)):
        problems.append("the seed doctor did not pass")
    problems += [f"no {m}" for m in ("seed-plugins-exit=0", "seed-memory-exit=0") if m not in seed]
    if not section(seed, "SEED-STORES\n", "SEED-END").strip():
        problems.append("no store")
    return problems


def on_lab_db(lab: dict, database: str, steps: list[tuple[str, str]]) -> dict:
    """The seed on the default network, then the steps on the internal lab
    network only, each followed by the count of tables in the database."""
    tool, lock = docker(), container("recover-lock")
    image = os.environ.get("RESTORE_TEST_IMAGE", lock["image"])
    name = f"{lab['name']}-{database}"
    dsn = f"postgresql://{ROLE}@pg:5432/{database}?sslmode=disable"
    args = [tool, "run", "-d", "--quiet", "--name", name, "--user", "1000:1000",
            "--tmpfs", "/home/node/data:uid=1000,gid=1000,mode=0700",
            "--tmpfs", "/tmp:mode=1777", "-v", f"{seed_dir()}:/seed:ro",
            "-v", f"{config_dir()}:/home/node/config:ro", "-v", f"{SCRIPTS}:/scripts:ro",
            "-v", f"{COMPONENT}:/policy-check:ro", "-v", f"{lab_shim()}:/lab:ro"]
    for e in lock.get("env", []):
        if "value" in e:
            args += ["-e", f"{e['name']}={e['value']}"]
    for k, v in {**lab_env(), **DEBUG, **MEMORY_KEY, "OPENCLAW_DATABASE_DSN": dsn}.items():
        args += ["-e", f"{k}={v}"]
    try:
        # The container idles until each step runs in it with docker exec.
        started = subprocess.run([*args, "--entrypoint", "tail", image, "-f", "/dev/null"],
                                 capture_output=True, text=True, timeout=600, check=False)
        assert started.returncode == 0, started.stderr
        seed = in_lab(name, pg_seed())
        if seed_problems(seed):
            # A pod starts again: the next start finishes what the first left.
            seed += "seed-round=2\n" + in_lab(name, pg_seed())
        problems = seed_problems(seed.split("seed-round=2\n")[-1])
        warnings.warn(f"LAB4 pg {database} seed problems={problems}", stacklevel=1)
        if problems:
            pytest.fail(f"the seed is not the state of a pod that has started: {problems}\n"
                        + cut(seed))
        for move in (["disconnect", "bridge", name], ["connect", lab["net"], name]):
            moved = subprocess.run([tool, "network", *move], capture_output=True, text=True,
                                   timeout=120, check=False)
            assert moved.returncode == 0, moved.stderr
        out, counts = "", [f"after seed: {tables(lab, database)}"]
        for label, command in steps:
            out += in_lab(name, command)
            counts.append(f"after {label}: {tables(lab, database)}")
    finally:
        subprocess.run([tool, "rm", "-f", name], capture_output=True, timeout=120, check=False)
    parts = {"seed": seed, "tables": "\n".join(counts)}
    for stage_name in re.findall(r"^([A-Z]+)-BEGIN$", out, flags=re.MULTILINE):
        # Whole lines only, so that no stage name inside another one matches.
        found = re.search(rf"^{stage_name}-BEGIN\n(.*?)^{stage_name}-END$", out,
                          flags=re.MULTILINE | re.DOTALL)
        parts[stage_name] = found[1] if found else ""
    return parts


def cut(text: str) -> str:
    return text if len(text) <= 5000 else f"{text[:2500]}\n...\n{text[-2500:]}"


def masked(text: str) -> str:
    """The user and password of a URL masked, as recover-lock.sh does."""
    return re.sub(r"([a-z][a-z0-9+.-]*://)[^\s/@]+@", r"\1***@", text, flags=re.IGNORECASE)


def fields(text: str) -> str:
    """The recovery manifest field by field, each cut to 400 characters."""
    body = "\n".join(x for x in text.splitlines() if not re.match(r"[a-z]+-exit=", x))
    try:
        data = json.loads(body)
    except ValueError:
        return masked(cut(text))
    if not isinstance(data, dict):
        return masked(json.dumps(data))[:2000]
    return "\n".join(f"{k}: {masked(json.dumps(v))[:400]}" for k, v in data.items())


# The runs of port (and the doctors around a resume) also report, uncut, the
# lines of port after its doctor and the lines of the product that carry a
# message or reason, so the reason of a failed port is never cut away.
PORT_RUNS = ("PORT", "AGAIN", "PORTRESUME", "RESUMEDOCTOR", "DOCTOR")
KEY_LINE = re.compile(r'port: |"message"|error|refus|requires|cannot|recovery|manifest|reason',
                      re.IGNORECASE)


def key_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = next((i for i, x in enumerate(lines) if "doctor=ok" in x), len(lines))
    keep = [x for x in lines[:start] if KEY_LINE.search(x)] + lines[start:]
    return [masked(x)[:1000] for x in keep]


def flat(value, path: str = "") -> dict:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out.update(flat(v, f"{path}.{k}" if path else k))
        return out
    return {path: value}


def compare_diff(text: str) -> str:
    """The two sides of the compare of port (database-port.sh logs them on a
    difference), the agent family of the copy, and the paths that differ."""
    sides = {}
    for line in text.splitlines():
        for side in ("copy", "gateway"):
            head = f"port: compare {side}="
            if line.startswith(head):
                try:
                    sides[side] = json.loads(line[len(head):])
                except ValueError:
                    sides[side] = {"unreadable": line[len(head):]}
    if len(sides) < 2:
        return "no compare lines"
    a, b = flat(sides["copy"] or {}), flat(sides["gateway"] or {})
    paths = sorted(set(a) | set(b))
    diff = [f"{p}: copy={json.dumps(a.get(p))} gateway={json.dumps(b.get(p))}"
            for p in paths if a.get(p) != b.get(p)]
    agent = ((sides["copy"] or {}).get("families") or {}).get("agent")
    return masked("\n".join([f"copy families.agent={json.dumps(agent)}", *diff]))


# The doctor without its progress lines and box borders: what it found, and
# why it stops (a blocked repair).
DOCTOR_NOISE = re.compile(
    r"^\s*(Doctor: [\w ./()-]*|[\u2502\u251c\u25c7\u250c\u2514\u256e\u256f\u2500\s]*)$")


def doctor_lines(text: str) -> list[str]:
    return [masked(x)[:1000] for x in text.splitlines() if not DOCTOR_NOISE.match(x)]


def report(scenario: str, parts: dict) -> None:
    marks = [x for x in parts["seed"].splitlines() if x.startswith("seed-")]
    warnings.warn(f"LAB4 pg {scenario} seed {marks}", stacklevel=1)
    for name, text in parts.items():
        if name == "seed":
            continue
        if name.startswith("MANIFEST"):
            warnings.warn(f"LAB4 pg {scenario} {name}\n{fields(text)}", stacklevel=1)
            continue
        warnings.warn(f"LAB4 pg {scenario} {name}\n{masked(cut(text))}", stacklevel=1)
        if name in PORT_RUNS:
            warnings.warn(f"LAB4 pg {scenario} {name} key\n" + "\n".join(key_lines(text)),
                          stacklevel=1)
        if name in ("PORT", "AGAIN"):
            warnings.warn(f"LAB4 pg {scenario} {name} compare\n{compare_diff(text)}",
                          stacklevel=1)
        if name in ("DOCTOR", "RESUMEDOCTOR"):
            warnings.warn(f"LAB4 pg {scenario} {name} doctor\n" + "\n".join(doctor_lines(text)),
                          stacklevel=1)


# The backup of the day on the ported lab database (effort 0017, finding a of
# task 5.8): the command of the backup container as the pod has it, with one
# day of daily-backup.sh (--backup-day) in place of its loop, which waits on
# the gateway. Then the restore step of the runbook (--anchor-restore) out of
# that archive, and the schema of each live anchor and of each one that came
# out (--anchor-engine).
LIVE_ANCHORS = ("state/openclaw.sqlite", "agents/infra/agent/openclaw-agent.sqlite")
PORT_MARKS = (".tnwks-database-ported", ".tnwks-database-port")


def backup_day_step() -> str:
    step = container("backup")
    script = step["command"][2]
    loop = "exec sh /scripts/daily-backup.sh"
    assert script.count(loop) == 1, script
    script = script.replace(loop, "sh /scripts/daily-backup.sh --backup-day")
    # The pod has archives/ from its start archive; the lab state has none.
    return stage("BACKUP", "mkdir -p -m 0700 /home/node/data/archives; "
                 + in_step(step, "sh -c " + shlex.quote(script)))


def anchors_out() -> str:
    tool = "sh /scripts/daily-backup.sh"
    run = ("a=$(ls /home/node/data/archives/daily/openclaw-backup-*.tar.gz | tail -n 1); "
           "ls /home/node/data/archives/daily; "
           f'{tool} --anchor-restore "$a" /tmp/anchors-lab; echo restore-exit=$?; ')
    for rel in LIVE_ANCHORS:
        run += (f"echo live {rel} $({tool} --anchor-engine /home/node/data/state/{rel}); "
                f"echo out {rel} $({tool} --anchor-engine /tmp/anchors-lab/{rel}); ")
    for mark in PORT_MARKS:
        run += f"cmp /home/node/data/{mark} /tmp/anchors-lab/marks/{mark} && echo mark {mark} same; "
    return stage("ANCHORS", in_step(container("backup"), run))


@pytest.fixture(scope="module")
def ported(lab_db) -> dict:
    lock, doctor = container("recover-lock"), container("doctor")
    memory = "node /app/openclaw.mjs memory status --agent infra"
    steps = [("port", port_step() + MARKS + manifest("MANIFEST")),
             ("the steps on the gateway key",
              stage("LOCK", in_step(lock, shlex.join(lock["command"])))
              + stage("RAW", in_step(lock, LOCK))
              + stage("DOCTOR", in_step(doctor, as_doctor(shlex.join(doctor["command"]))))
              + stage("MEMORY", in_step(lock, memory))
              + stage("CHECKGATEWAY", check("gateway", "/tmp/state"))
              + stage("CHECKPORT", check("port", "/tmp/state-port"))),
             ("the backup of the day", backup_day_step() + anchors_out())]
    parts = on_lab_db(lab_db, DATABASES["ported"], steps)
    report("ported", parts)
    return parts


@pytest.fixture(scope="module")
def first_rollout(lab_db) -> dict:
    # The first rollout: the rendered policy-check (the port key), then port.
    check_first = stage("CHECKPOLICY", rendered_check())
    steps = [("policy-check", check_first),
             ("port", port_step() + MARKS + manifest("MANIFEST"))]
    parts = on_lab_db(lab_db, DATABASES["first"], steps)
    report("first", parts)
    return parts


def test_port_moves_state_and_agent_to_the_lab_database_and_writes_the_marks(ported):
    out = ported.get("PORT", "")
    assert PORT_OK in out, cut(out)
    marks = ported.get("MARKS", "")
    assert {"state", "agent"} <= set(section(marks, "progress:\n", "ported:").split()), marks
    assert "ported state agent back=ok" in section(marks, "ported:\n", "\n\n"), marks


def test_recover_lock_reads_the_gateway_key_after_the_port(ported):
    lock, raw = ported.get("LOCK", ""), ported.get("RAW", "")
    assert "recover-lock config=gateway" in lock and "lock-exit=0" in lock, lock
    assert "recover-lock result=none" in lock, lock
    assert "raw-exit=0" in raw and '"present"' in raw and '"error"' not in raw, cut(raw)


def test_doctor_reads_the_gateway_key_after_the_port(ported):
    # The rendered doctor step on the gateway key, on the lab database after
    # the port, with the env of the pod (as_doctor).
    doctor = ported.get("DOCTOR", "")
    assert [r for r in DOCTOR_REFUSALS if r in doctor] == [], cut(doctor)
    assert "Doctor complete." in doctor and "Doctor stopped" not in doctor, cut(doctor)
    # 143 counts only when the doctor finished: it settled (the lab artifact).
    settled = "command settled but the process is still alive" in doctor
    assert "doctor-exit=0" in doctor or ("doctor-exit=143" in doctor and settled), cut(doctor)


def test_memory_status_reads_the_gateway_key_after_the_port(ported):
    memory = ported.get("MEMORY", "")
    assert "memory-exit=0" in memory, cut(memory)


@pytest.mark.xfail(strict=False, reason=GATEWAY_KEY_ONLY)
def test_policy_check_on_the_gateway_key_with_an_empty_state_after_the_port(ported):
    out = ported.get("CHECKGATEWAY", "")
    assert "script-exit=0" in out, cut(out)


def test_policy_check_on_the_port_key_after_the_port(ported):
    out = ported.get("CHECKPORT", "")
    assert "script-exit=0" in out, cut(out)


def test_the_first_rollout_policy_check_makes_no_table_and_port_ports(first_rollout):
    # R17 point 10 as amended: on a fresh database the rendered policy-check
    # (the port key) makes no table, and port then ports both families.
    check_out, out = first_rollout.get("CHECKPOLICY", ""), first_rollout.get("PORT", "")
    counts = first_rollout.get("tables", "").splitlines()
    assert "script-exit=0" in check_out, cut(check_out)
    assert "after policy-check: 0" in counts, counts
    assert PORT_OK in out, cut(out)
    assert "after port: 151" in counts, counts



# A stop between the families (the review of 3118): port ported state and
# wrote it in the progress mark, then the pod stopped before agent and before
# the marker. At the next start, recover-lock runs with the port key (the
# connection, no family override) while state is on PostgreSQL already. The lab
# makes that state with the real port step on state alone (it then stops on the
# compare of the database key, before the marker) and removes any marker; then
# the rendered recover-lock step and its raw reply on the port key, and a normal
# port that resumes, both asserted (LAB4 pg crash). The resume of an interrupted
# port (test_port_resume_finishes_an_interrupted_port) stays an expected failure.
@pytest.fixture(scope="module")
def crash(lab_db) -> dict:
    port, lock = container("port"), container("recover-lock")
    run = as_port(shlex.join(port["command"]))
    doctor = container("doctor")
    resume = as_port(f"sh /lab/oc-shim.sh database port --resume {MANIFEST_PATH}")
    steps = [("port of state", stage("PORT", in_step(port, run, FAMILIES="state", **LAB_CLI))
              + "rm -f /home/node/data/.tnwks-database-ported; " + MARKS + manifest("MANIFEST")),
             ("recover-lock", stage("LOCK", in_step(lock, shlex.join(lock["command"])))
              + stage("RAW", in_step(lock, LOCK, OPENCLAW_CONFIG_PATH=KEYS["port"]))),
             ("port --resume", stage("PORTRESUME", in_step(port, resume))
              + manifest("MANIFESTRESUMED")
              + stage("RESUMEDOCTOR", in_step(doctor, as_doctor(shlex.join(doctor["command"]))))),
             ("port again", stage("AGAIN", in_step(port, run, **LAB_CLI))
              + manifest("MANIFESTAGAIN")
              + stage("AFTER", "cat /home/node/data/.tnwks-database-port; "
                      "cat /home/node/data/.tnwks-database-ported"))]
    parts = on_lab_db(lab_db, DATABASES["crash"], steps)
    report("crash", parts)
    return parts


def test_recover_lock_on_the_port_key_after_a_stop_between_the_families(crash):
    marks, lock, raw = crash.get("MARKS", ""), crash.get("LOCK", ""), crash.get("RAW", "")
    assert section(marks, "progress:\n", "ported:").split() == ["state"], marks
    assert "recover-lock config=port" in lock and "lock-exit=0" in lock, lock
    assert "recover-lock result=none" in lock, lock
    assert "raw-exit=0" in raw and '"present"' in raw and '"error"' not in raw, cut(raw)


def test_port_resumes_after_a_stop_between_the_families(crash):
    out = crash.get("AGAIN", "")
    assert PORT_OK in out, cut(out)


# A diagnostic of the review: an interrupted port leaves a recovery manifest,
# and each doctor refuses until database port --resume (or --rollback) runs on
# it. The lab runs --resume with the manifest of the failed port (through the
# shim, with the env of the port step), then the doctor step of the pod.
@pytest.mark.xfail(strict=False, reason=PENDING)
def test_port_resume_finishes_an_interrupted_port(crash):
    out, doctor = crash.get("PORTRESUME", ""), crash.get("RESUMEDOCTOR", "")
    assert "portresume-exit=0" in out, cut(out)
    settled = ("command settled but the process is still alive" in doctor
               and "Doctor blocked" not in doctor)
    passed = "resumedoctor-exit=0" in doctor or ("resumedoctor-exit=143" in doctor and settled)
    assert passed, cut(doctor)



def rendered_agent() -> tuple[dict, dict]:
    """The pod spec of the rendered Deployment and the data of its ConfigMaps."""
    out = subprocess.run([*kustomize(), "--load-restrictor=LoadRestrictionsNone",
                          str(AGENT / "app")],
                         capture_output=True, text=True, timeout=120, check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    docs = [d for d in yaml.safe_load_all(out.stdout) if d]
    (deployment,) = [d for d in docs
                     if d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    maps = {d["metadata"]["name"]: d.get("data") or {} for d in docs if d["kind"] == "ConfigMap"}
    return deployment["spec"]["template"]["spec"], maps


def env_names(container: dict, maps: dict) -> set[str]:
    """The env names of a container, from env and from envFrom ConfigMaps."""
    names = {e["name"] for e in container.get("env", [])}
    for source in container.get("envFrom", []):
        names |= set(maps.get((source.get("configMapRef") or {}).get("name"), {}))
    return names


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


def test_the_rendered_doctor_step_has_no_read_only_config():
    # as_doctor unsets OPENCLAW_CONFIG_READONLY in the lab, as the pod has it.
    spec, maps = rendered_agent()
    (doctor,) = [c for c in spec["initContainers"] if c["name"] == "doctor"]
    assert "OPENCLAW_CONFIG_READONLY" not in env_names(doctor, maps), doctor.get("env")


def test_the_backup_of_the_day_holds_the_anchors_of_the_port(ported):
    # Finding a of task 5.8: the restore test passed with the live anchors.
    # The archive of the day must hold an anchor of PostgreSQL, with its
    # schema, for each store, and the marks go beside it.
    out = ported.get("BACKUP", "")
    assert "backup-exit=0" in out, cut(out)
    for rel, family in zip(LIVE_ANCHORS, ("state", "agent")):
        line = (rf"^daily-backup anchor={re.escape(rel)} bytes=\d+ "
                rf"engine=postgres schema=openclaw_{family}_\w+$")
        assert re.search(line, out, flags=re.MULTILINE), cut(out)
    stores = re.search(r"^daily-backup anchors result=ok stores=(\d+) ported=yes$", out,
                       flags=re.MULTILINE)
    assert stores and int(stores[1]) >= 2, cut(out)
    marks = (r"^daily-backup marks=\.tnwks-database-ported,\.tnwks-database-port "
             r"file=openclaw-backup-\d{4}-\d\d-\d\d\.marks\.tar$")
    assert re.search(marks, out, flags=re.MULTILINE), cut(out)
    assert re.search(r"^daily-backup result=ok day=", out, flags=re.MULTILINE), cut(out)


def test_the_restore_step_gives_back_the_anchors_of_the_live_schemas(ported):
    out = ported.get("ANCHORS", "")
    assert "restore-exit=0" in out and "anchor-restore result=ok" in out, cut(out)
    for rel in LIVE_ANCHORS:
        live = re.search(rf"^live {re.escape(rel)} (engine=postgres schema=\S+)$", out,
                         flags=re.MULTILINE)
        back = re.search(rf"^out {re.escape(rel)} (.*)$", out, flags=re.MULTILINE)
        assert live and back and back[1] == live[1], cut(out)
    for mark in PORT_MARKS:
        assert f"mark {mark} same" in out, cut(out)
