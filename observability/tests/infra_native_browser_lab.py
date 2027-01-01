"""The helpers and the labs of the native browser tests of infra
(test_infra_native_browser*.py, docs/apps/browserless.md).

Each lab of phase 4 is a test file of its own, so pytest-xdist runs them
at once: --dist loadfile keeps a file on one worker, and in one file they
ran one after the other, 20 of the 23 minutes of the "others" part. This
module holds what they share, and no tests. database_lab is the generator
of the lab database; a file that needs it makes it a module fixture.
"""

import json
import os
import re
import shlex
import subprocess
import time
import uuid
import warnings
from pathlib import Path

import pytest
import yaml
from test_agent_rollout import kustomize
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]


APP = ROOT / "kubernetes/apps/ai/browserless-site2/browser/app"


AGENT = ROOT / "kubernetes/apps/ai/agents/infra/agent"


CONFIG = AGENT / "config/openclaw.json"


PORT_CONFIG = AGENT / "config/openclaw-port.json"


POLICY = AGENT / "config/policy.jsonc"


DEPLOYMENT = AGENT / "app/deployment.yaml"


AGENT_POLICY = AGENT / "app/networkpolicy.yaml"


# The browser of site 2 (docs/apps/browserless.md, "Two sites").
SERVICE = "browserless-site2.ai.svc.cluster.local"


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
                "OPENCLAW_UI_APEX_ORIGIN": "https://ui-apex.example.invalid",
                "OPENCLAW_UI_SANDBOX_ORIGIN": "https://sandbox.example.invalid"})
    env.update(PLACEHOLDER_DSN)
    return env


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


def database_lab():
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


# The manual repair of the runbook ("The gateway does not start after an
# update"): no start of a pod runs it. The doctor works on a copy of the config.
REPAIR = {
    "env": [
        {"name": "OPENCLAW_STATE_DIR", "value": "/home/node/data/state"},
        {"name": "OPENCLAW_CONFIG_PATH", "value": "/tmp/doctor/openclaw.json"},
        {"name": "XDG_CACHE_HOME", "value": "/home/node/data/state/.cache"},
        {"name": "OPENCLAW_NO_AUTO_UPDATE", "value": "1"},
        {"name": "DO_NOT_TRACK", "value": "1"},
        {"name": "OPENCLAW_OFFLINE", "value": "1"},
        {"name": "OPENCLAW_GATEWAY_TOKEN", "value": ""},
    ],
    "command": ["sh", "-c", (
        "mkdir -p /tmp/doctor"
        " && cp /home/node/config/openclaw.json /tmp/doctor/openclaw.json"
        " && cp /home/node/config/identity-scopes.json /tmp/doctor/identity-scopes.json"
        " && cp -R /opt/openclaw/npm-cache /tmp/doctor/npm-cache"
        " && printf 'cache=/tmp/doctor/npm-cache\\noffline=true\\n' > /tmp/doctor/npmrc"
        " && NPM_CONFIG_USERCONFIG=/tmp/doctor/npmrc npm_config_offline=true"
        " exec node /app/openclaw.mjs doctor --fix --non-interactive")],
}


def as_doctor(command: str) -> str:
    """The repair sets no OPENCLAW_CONFIG_READONLY, so the doctor repairs its
    copy of the config.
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
