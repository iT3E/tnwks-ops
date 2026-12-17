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
BACK_CONFIG = AGENT / "config/openclaw-port-back.json"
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

def config_dir(grant: str = GRANT) -> Path:
    tmp = scratch()
    (tmp / "openclaw.json").write_text(CONFIG.read_text())
    (tmp / "openclaw-port-back.json").write_text(BACK_CONFIG.read_text())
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


# The config of port-back (the way back of infra from phase 4, effort 0017,
# owner ruling R17) names its database by a SecretRef to OPENCLAW_DATABASE_DSN,
# and the product refuses a config whose SecretRef is unresolved. The lab runs with no network, so a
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
    code, out = lab(step, config_dir(), step["command"][2])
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


# recover-lock of infra on the way back from phase 4 (effort 0017): with no
# mark of port on agent-state, the step reads the gateway key, which has no
# database key. On SQLite stores the product refuses the config of port-back
# (PostgreSQL Gateway recovery requires its original anchor), and
# recover-lock.sh fails closed on that refusal, so the step reads the config of
# port-back only while a mark is there (the lab of the way back below). One run
# of the image seeds the stores with the config of git, then runs the step as
# rendered and the direct recover-lock on each key. The data volume is private
# as in the pod: a tmpfs owned by the container user, mode 0700. The lab has no
# network, so the doctor of the seed can not reach npm. The output goes to the
# warnings summary (LAB4), which reaches the log of the job through xdist.
DEBUG = {"OPENCLAW_DEBUG": "1"}
SCRIPTS = ROOT / "kubernetes/apps/ai/agents/shared/scripts"
LOCK = "node /app/openclaw.mjs gateway recover-lock --json"
KEYS = {"back": "/home/node/config/openclaw-port-back.json",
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
    """The config of git (infra on SQLite, no database key), and for the
    forward port of the lab the config of port-back with no family override."""
    seed = scratch()
    (seed / "openclaw.json").write_text(CONFIG.read_text())
    forward = json.loads(BACK_CONFIG.read_text())
    forward["database"].pop("families")
    (seed / "forward.json").write_text(json.dumps(forward))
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


def answer(text: str) -> dict:
    """The JSON answer of recover-lock --json in the output of a lab step."""
    decoder = json.JSONDecoder()
    for at, char in enumerate(text):
        if char != "{":
            continue
        try:
            got, _ = decoder.raw_decode(text, at)
        except ValueError:
            continue
        if isinstance(got, dict) and "present" in got:
            return got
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
             if re.match(r"seed-|back-exit=|gateway-exit=", line)]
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


def test_the_recover_lock_step_of_infra_reads_the_gateway_key_with_no_mark(lock_lab):
    assert "recover-lock config=gateway" in lock_lab["step"], lock_lab["step"]
    assert "step-exit=0" in lock_lab["step"], lock_lab["step"]
    # A reply that succeeds has no ok field: present, holders, confirmation.
    got = reply(lock_lab["gateway"])
    assert "present" in got and "error" not in got, lock_lab["gateway"]


def test_the_product_refuses_the_config_of_port_back_on_sqlite_state(lock_lab):
    # A pin: if an upgrade of the product lifts the refusal, this test says so.
    got = reply(lock_lab["back"])
    assert got.get("ok") is False, lock_lab["back"]
    assert "requires its original anchor" in str(got.get("error")), lock_lab["back"]


# The way back of infra from phase 4 on a real PostgreSQL (effort 0017, owner
# ruling R17): a throwaway server of the image of the cluster
# (infra/db/app/imagecatalog.yaml, by digest) on an internal docker network,
# with trust auth for that network only, so the DSN holds no password. As with
# the Database CR, the database is owned by a runtime role with no superuser,
# createrole, createdb, replication or bypassrls, and the superuser makes the
# extensions vector, pg_trgm and unaccent. On a private state seeded with
# SQLite stores, the lab first does the port of phase 4 with the product
# itself, as the init step port did (forward_port), and writes its marks. Then
# the init steps of the way back run as rendered: recover-lock (on the config
# of port-back), port-back, recover-lock again (on the gateway key), doctor on
# the gateway key, which has no database key, and memory status. A second
# database is a port that stopped after the family state: the progress mark
# with state, and no marker. The output goes to the warnings summary (LAB4
# back), which reaches the log of the job through xdist.
PG_BIN = "export PATH=/usr/lib/postgresql/17/bin:$PATH; "
# UTF8 and the C locale, as CNPG makes its databases: the product refuses a
# database that is not UTF8.
PG_START = (PG_BIN + "initdb -D /tmp/pg -U postgres --auth=trust --encoding=UTF8 --locale=C "
            "> /tmp/initdb.log 2>&1 || { cat /tmp/initdb.log; exit 1; }; "
            "echo 'host all all samenet trust' >> /tmp/pg/pg_hba.conf; "
            "exec postgres -D /tmp/pg -c 'listen_addresses=*' -c unix_socket_directories=/tmp")
ROLE = "openclaw_infra"
DATABASES = {"back": "openclaw_infra", "partial": "openclaw_infra_partial"}
BACK_OK = "port-back: result=ok families=state,agent"
# The end of a lock step that passed.
LOCK_OK = re.compile(r"^recover-lock result=(none|same-pod|recovered) ", re.MULTILINE)


def marks(name: str) -> str:
    """The marks of port on agent-state: the listing, the progress mark and
    the marker."""
    return (f"echo {name}-BEGIN; ls -a /home/node/data; echo progress:; "
            "cat /home/node/data/.tnwks-database-port; echo; echo ported:; "
            f"cat /home/node/data/.tnwks-database-ported; echo; echo {name}-END; ")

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
                         f"WHERE datname = '{DATABASES['back']}'").stdout.strip()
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


# Lab only (effort 0017), never in the pod: in the docker lab a doctor ends its
# work (Doctor complete.) but stays alive on its stdio and a timer, and the
# product ends it after 10 s with 143. The forward port of the lab runs the
# doctor through this shim: it runs the real product, reads that one case of
# the doctor as 0, and passes every other exit through unchanged. The pod never
# sets OPENCLAW_CLI (test_the_rendered_pod_sets_no_lab_cli).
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


def as_port(command: str) -> str:
    """As in the pod: the port-back container sets no OPENCLAW_CONFIG_READONLY,
    and the product refuses to publish a port while it is set. The lab
    container has the env of recover-lock, which sets it, so a port unsets it."""
    return f"unset OPENCLAW_CONFIG_READONLY; {command}"

def as_doctor(command: str) -> str:
    """As in the pod: the doctor container sets no OPENCLAW_CONFIG_READONLY (its
    own env in deployment.yaml), so the doctor repairs its copy of the config.
    The lab container has the env of recover-lock, which sets it."""
    return f"unset OPENCLAW_CONFIG_READONLY; {command}"

# The doctor prints these when it can not use its config, or when it stops.
DOCTOR_REFUSALS = ("Config unavailable", "Unrecognized key", "Config repairs pending",
                   "Doctor blocked")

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
            "-v", f"{lab_shim()}:/lab:ro"]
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


# The runs of the forward port and of port-back also report the lines of the
# product that carry a message or reason, so the reason of a failure is in the
# warnings summary uncut.
KEY_RUNS = ("FORWARD", "BACK")
KEY_LINE = re.compile(r'port-back: |"message"|error|refus|requires|cannot|recovery|reason',
                      re.IGNORECASE)

def key_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = next((i for i, x in enumerate(lines) if "doctor=ok" in x), len(lines))
    keep = [x for x in lines[:start] if KEY_LINE.search(x)] + lines[start:]
    return [masked(x)[:1000] for x in keep]

# The doctor without its progress lines and box borders: what it found, and
# why it stops (a blocked repair).
DOCTOR_NOISE = re.compile(
    r"^\s*(Doctor: [\w ./()-]*|[\u2502\u251c\u25c7\u250c\u2514\u256e\u256f\u2500\s]*)$")

def doctor_lines(text: str) -> list[str]:
    return [masked(x)[:1000] for x in text.splitlines() if not DOCTOR_NOISE.match(x)]


def report(scenario: str, parts: dict) -> None:
    seed = [x for x in parts["seed"].splitlines() if x.startswith("seed-")]
    warnings.warn(f"LAB4 back {scenario} seed {seed}", stacklevel=1)
    for name, text in parts.items():
        if name == "seed":
            continue
        warnings.warn(f"LAB4 back {scenario} {name}\n{masked(cut(text))}", stacklevel=1)
        if name in KEY_RUNS:
            warnings.warn(f"LAB4 back {scenario} {name} key\n" + "\n".join(key_lines(text)),
                          stacklevel=1)
        if name == "DOCTOR":
            warnings.warn(f"LAB4 back {scenario} DOCTOR doctor\n"
                          + "\n".join(doctor_lines(text)), stacklevel=1)


def forward_port(families: tuple[str, ...], marker: bool) -> str:
    """The port of phase 4 as the init step port did it, with the product: on
    a copy of the config of port-back with no family override, doctor --fix,
    then for each family the port to PostgreSQL and, once it passed, the
    family in the progress mark; the marker last, when asked. The way back
    starts from there."""
    command = ("mkdir -p -m 0700 /tmp/forward; "
               "cp /seed/forward.json /tmp/forward/openclaw.json; "
               "cp /seed/identity-scopes.json /tmp/forward/; "
               "(unset OPENCLAW_CONFIG_READONLY; "
               "export OPENCLAW_CONFIG_PATH=/tmp/forward/openclaw.json; "
               "sh /lab/oc-shim.sh doctor --fix --non-interactive; "
               "echo forward-doctor-exit=$?; "
               f"for f in {' '.join(families)}; do "
               "sh /lab/oc-shim.sh database port --family $f --to postgres; rc=$?; "
               "echo forward-$f-exit=$rc; "
               "[ $rc -ne 0 ] || echo $f >> /home/node/data/.tnwks-database-port; done)")
    if marker:
        command += "; echo 'lab: ported state agent' > /home/node/data/.tnwks-database-ported"
    # No trailing semicolon: stage() adds one, and \"; ;\" is a syntax error of sh.
    return command


def back_step() -> str:
    """The rendered step port-back, with no OPENCLAW_CONFIG_READONLY as in the
    pod (as_port)."""
    step = container("port-back")
    return stage("BACK", in_step(step, as_port(shlex.join(step["command"]))))


def way_back_steps() -> str:
    """The init steps of the way back as rendered, in their order, then
    memory status on the gateway key."""
    lock, doctor = container("recover-lock"), container("doctor")
    run_lock = shlex.join(lock["command"])
    return (stage("LOCK", in_step(lock, run_lock))
            + back_step() + marks("BACKMARKS")
            + stage("LOCKAFTER", in_step(lock, run_lock))
            + stage("DOCTOR", in_step(doctor, as_doctor(shlex.join(doctor["command"]))))
            + stage("MEMORY", in_step(lock, "node /app/openclaw.mjs memory status --agent infra")))


def raw_lock(name: str, key: str) -> str:
    """What the product says on a key before the steps, with the marks there."""
    return stage(name, in_step(container("recover-lock"), LOCK, OPENCLAW_CONFIG_PATH=KEYS[key]))


def back_plan() -> list[tuple[str, str]]:
    """The lab steps of the way back of both families."""
    return [("forward port", stage("FORWARD", forward_port(("state", "agent"), True))
             + marks("MARKS")),
            ("the way back", raw_lock("RAWGATEWAY", "gateway") + raw_lock("RAWBACK", "back")
             + way_back_steps())]


def partial_plan() -> list[tuple[str, str]]:
    """The lab steps of the way back of a port that stopped after state."""
    return [("forward port of state", stage("FORWARD", forward_port(("state",), False))
             + marks("MARKS")),
            ("the way back", raw_lock("RAWBACK", "back") + way_back_steps())]


def test_each_step_of_the_lab_is_valid_sh():
    # A syntax error makes sh run nothing of a step, and the lab then sees no
    # output of it at all (the first CI run of this lab: \"; ;\").
    commands = [pg_seed(), *(c for _, c in back_plan()), *(c for _, c in partial_plan())]
    for command in commands:
        done = subprocess.run(["sh", "-n", "-c", command], capture_output=True, text=True,
                              timeout=60, check=False)
        assert done.returncode == 0, (done.stderr, command[:400])


@pytest.fixture(scope="module")
def way_back(lab_db) -> dict:
    parts = on_lab_db(lab_db, DATABASES["back"], back_plan())
    report("back", parts)
    return parts


@pytest.fixture(scope="module")
def partial(lab_db) -> dict:
    parts = on_lab_db(lab_db, DATABASES["partial"], partial_plan())
    report("partial", parts)
    return parts


def progress(parts: dict) -> list[str]:
    return section(parts.get("MARKS", ""), "progress:\n", "ported:").split()


def listing(parts: dict, name: str) -> str:
    return parts.get(name, "").split("progress:", 1)[0]


def assert_doctor_completes(doctor: str) -> None:
    assert [r for r in DOCTOR_REFUSALS if r in doctor] == [], cut(doctor)
    assert "Doctor complete." in doctor and "Doctor stopped" not in doctor, cut(doctor)
    # 143 counts only when the doctor finished: it settled (the lab artifact).
    settled = "command settled but the process is still alive" in doctor
    assert "doctor-exit=0" in doctor or ("doctor-exit=143" in doctor and settled), cut(doctor)


def test_the_forward_port_of_the_lab_ports_both_families_and_writes_the_marks(way_back):
    out = way_back.get("FORWARD", "")
    assert "forward-state-exit=0" in out and "forward-agent-exit=0" in out, cut(out)
    assert progress(way_back) == ["state", "agent"], way_back.get("MARKS")
    assert ".tnwks-database-ported" in listing(way_back, "MARKS"), way_back.get("MARKS")


def test_recover_lock_reads_the_config_of_port_back_while_the_marks_are_there(way_back):
    lock = way_back.get("LOCK", "")
    assert "recover-lock config=port-back" in lock, cut(lock)
    assert "port-back: config families=state,agent" in lock.splitlines(), cut(lock)
    assert LOCK_OK.search(lock) and "lock-exit=0" in lock, cut(lock)


def test_the_gateway_key_silently_reports_no_lock_while_the_marks_are_there(way_back):
    # Why the recover-lock wrapper must stay (deployment.yaml): on the gateway
    # key, with the marks there, the product reads the old SQLite stores that
    # the forward port left behind and answers that there is no lock, with no
    # error and exit 0. A lock that a killed pod left on the database would go
    # unreported, so while a mark is there recover-lock reads port-back's config.
    raw = way_back.get("RAWGATEWAY", "")
    got = answer(raw)
    assert got.get("present") is False and got.get("holders") == [], cut(raw)
    assert "error" not in got, cut(raw)
    assert "rawgateway-exit=0" in raw, cut(raw)


def test_port_back_ports_both_families_back_and_removes_the_marks(way_back):
    out = way_back.get("BACK", "")
    assert "back-exit=0" in out and BACK_OK in out.splitlines(), cut(out)
    for family in ("state", "agent"):
        assert f"port-back: family={family} to=sqlite result=ok" in out, cut(out)
    assert ".tnwks-database-port" not in listing(way_back, "BACKMARKS"), way_back["BACKMARKS"]


def test_recover_lock_reads_the_gateway_key_after_the_way_back(way_back):
    lock = way_back.get("LOCKAFTER", "")
    assert "recover-lock config=gateway" in lock, cut(lock)
    assert LOCK_OK.search(lock) and "lockafter-exit=0" in lock, cut(lock)


def test_doctor_completes_on_sqlite_with_the_gateway_key_after_the_way_back(way_back):
    assert "database" not in json.loads(CONFIG.read_text())
    assert_doctor_completes(way_back.get("DOCTOR", ""))


def test_memory_status_reads_the_gateway_key_after_the_way_back(way_back):
    memory = way_back.get("MEMORY", "")
    assert "memory-exit=0" in memory, cut(memory)


def test_a_port_that_stopped_after_state_goes_back_with_state_only(partial):
    out = partial.get("FORWARD", "")
    assert "forward-state-exit=0" in out, cut(out)
    assert progress(partial) == ["state"], partial.get("MARKS")
    assert ".tnwks-database-ported" not in listing(partial, "MARKS"), partial.get("MARKS")
    lock = partial.get("LOCK", "")
    assert "recover-lock config=port-back" in lock, cut(lock)
    assert "port-back: config families=state" in lock.splitlines(), cut(lock)
    assert LOCK_OK.search(lock) and "lock-exit=0" in lock, cut(lock)
    back = partial.get("BACK", "")
    assert "back-exit=0" in back, cut(back)
    assert "port-back: result=ok families=state" in back.splitlines(), cut(back)
    assert ".tnwks-database-port" not in listing(partial, "BACKMARKS"), partial["BACKMARKS"]
    after = partial.get("LOCKAFTER", "")
    assert "recover-lock config=gateway" in after and LOCK_OK.search(after), cut(after)


def test_doctor_completes_after_the_way_back_of_state_only(partial):
    assert_doctor_completes(partial.get("DOCTOR", ""))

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


def test_the_rendered_pod_sets_no_lab_cli():
    # The shim of the lab (OPENCLAW_CLI) is a lab artifact: nothing the pod
    # renders sets it, so port-back in the pod runs the product itself.
    spec, maps = rendered_agent()
    for c in [*spec.get("initContainers", []), *spec["containers"]]:
        assert "OPENCLAW_CLI" not in env_names(c, maps), c["name"]


def test_the_rendered_port_back_step_has_no_read_only_config():
    # The product refuses to publish a port while OPENCLAW_CONFIG_READONLY is
    # set (as_port). The Secret agent-secret of envFrom has no such key either.
    spec, maps = rendered_agent()
    (step,) = [c for c in spec["initContainers"] if c["name"] == "port-back"]
    assert "OPENCLAW_CONFIG_READONLY" not in env_names(step, maps), step.get("env")

def test_the_rendered_doctor_step_has_no_read_only_config():
    # as_doctor unsets OPENCLAW_CONFIG_READONLY in the lab, as the pod has it.
    spec, maps = rendered_agent()
    (doctor,) = [c for c in spec["initContainers"] if c["name"] == "doctor"]
    assert "OPENCLAW_CONFIG_READONLY" not in env_names(doctor, maps), doctor.get("env")
