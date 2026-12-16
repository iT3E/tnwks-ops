"""The psql checks of effort 0017, task 4.3 (issue 3030), as a one-shot Job
(kubernetes/apps/ai/agents/infra/db-check/): the agent has no kubectl exec,
so a Job in agents-infra connects to the -rw service of openclaw-infra-pg as
the runtime role and logs one line for each step.

The static tests hold the form: the image is the one of the cluster, by
digest; the only connection data is the app Secret of the cluster, key by
key, and no superuser Secret; each query is one SELECT in a read-only
session; the Job runs once, with no ttl, no token and no account; and the
two network rules open only TCP 5432 from the check pod to the instances.
The container tests run the script of the Job in its image against a
PostgreSQL of the same image, once as the design wants the database and
once with a superuser runtime role. Without Docker they are skipped, except
in CI, where they fail.
"""

import re
import secrets
import subprocess
from pathlib import Path

import yaml
from test_hand_written_rules import docker

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
CHECK = INFRA / "db-check"
APP_SECRET = "openclaw-infra-pg-app"
LABEL = {"app": "openclaw-infra-db-check"}
INSTANCES = {"cnpg.io/cluster": "openclaw-infra-pg"}
THIS_CLUSTER = {"io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}"}
NO_SANDBOX = [
    {"key": "openshell.ai/managed-by", "operator": "DoesNotExist"},
    {"key": "openshell.ai/boundary-role", "operator": "DoesNotExist"},
]
POSTGRES = [{"ports": [{"port": "5432", "protocol": "TCP"}]}]
STEPS = [
    "session",
    "primary",
    "version",
    "version-text",
    "role",
    "owner",
    "connections",
    "extensions",
    "synchronous",
    "replication",
    "memberships",
    "extension-rights",
    "ssl",
]
WRITES = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|CREATE|ALTER|DROP|GRANT|REVOKE|TRUNCATE|COPY"
    r"|SET|RESET|DO|CALL|LOCK|VACUUM|ANALYZE|REINDEX|CLUSTER|REFRESH|NOTIFY)\b",
    re.IGNORECASE,
)


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def job() -> dict:
    (only,) = docs(CHECK / "app/job.yaml")
    return only


def pod() -> dict:
    return job()["spec"]["template"]["spec"]


def check() -> dict:
    (only,) = pod()["containers"]
    return only


def script() -> str:
    (only,) = check()["args"]
    return only


def env() -> dict[str, dict]:
    return {e["name"]: e for e in check()["env"]}


def queries() -> dict[str, str]:
    """The SQL of each step, in order: run <step> "<sql>"."""
    return dict(re.findall(r'^\s*run ([a-z-]+) "([^"]*)"', script(), re.MULTILINE))


def policies() -> dict[str, dict]:
    return {d["metadata"]["name"]: d["spec"] for d in docs(CHECK / "app/networkpolicy.yaml")}


def secret_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in {"secretKeyRef", "secretRef"}:
                yield value["name"]
            elif key == "secret":
                yield value["secretName"]
            else:
                yield from secret_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from secret_names(value)


def test_the_folder_holds_the_job_and_the_two_network_rules_only():
    """No Role, no RoleBinding, no account and no exec right."""
    app = yaml.safe_load((CHECK / "app/kustomization.yaml").read_text())
    assert app["resources"] == ["./job.yaml", "./networkpolicy.yaml"]
    kinds = [d["kind"] for name in app["resources"] for d in docs(CHECK / "app" / name)]
    assert kinds == ["Job", "CiliumNetworkPolicy", "CiliumNetworkPolicy"]


def test_the_flux_kustomization_follows_the_database():
    (ks,) = docs(CHECK / "ks.yaml")
    spec = ks["spec"]
    assert ks["metadata"] == {"name": "agents-infra-db-check", "namespace": "flux-system"}
    assert spec["targetNamespace"] == "agents-infra"
    assert spec["path"] == "./kubernetes/apps/ai/agents/infra/db-check/app"
    assert spec["dependsOn"] == [{"name": "agents-infra-db"}]
    assert spec["prune"] is True
    assert spec["wait"] is False


def test_the_image_is_the_one_of_the_cluster_by_digest():
    (catalog,) = docs(INFRA / "db/app/imagecatalog.yaml")
    (image,) = catalog["spec"]["images"]
    assert re.fullmatch(r"\S+:17\.\S+@sha256:[0-9a-f]{64}", image["image"])
    assert check()["image"] == image["image"]


def test_the_connection_data_is_the_app_secret_key_by_key():
    refs = {n: e["valueFrom"]["secretKeyRef"] for n, e in env().items() if "valueFrom" in e}
    assert refs == {
        "PGUSER": {"name": APP_SECRET, "key": "username"},
        "PGPASSWORD": {"name": APP_SECRET, "key": "password"},
        "PGDATABASE": {"name": APP_SECRET, "key": "dbname"},
    }
    assert env()["PGHOST"]["value"] == "openclaw-infra-pg-rw"
    assert env()["PGPORT"]["value"] == "5432"
    assert "envFrom" not in check()


def test_no_other_secret_and_no_superuser_secret():
    names = set(secret_names(job()))
    assert names == {APP_SECRET}
    assert not any(name.endswith("-superuser") for name in names)
    volumes = pod()["volumes"]
    assert [v["name"] for v in volumes] == ["tmp"]
    assert volumes[0]["emptyDir"]["medium"] == "Memory"


def test_each_step_is_one_select_in_a_read_only_session():
    assert env()["PGOPTIONS"]["value"] == "-c default_transaction_read_only=on"
    s = script()
    # psql runs once, in run(): no psqlrc, stop at the first error.
    assert s.count("psql ") == 1
    assert "psql -X " in s
    assert "-v ON_ERROR_STOP=1" in s
    found = queries()
    assert list(found) == STEPS
    assert len(re.findall(r"^\s*run ", s, re.MULTILINE)) == len(STEPS)
    for step, sql in found.items():
        assert sql.startswith("SELECT "), step
        bare = re.sub(r"'[^']*'", "''", sql)
        assert ";" not in bare, step
        assert "\\" not in sql, step
        assert not WRITES.search(bare), step
    # The session step checks that the session is read only.
    assert "current_setting('transaction_read_only') = 'on'" in found["session"]


def test_the_steps_check_the_rows_of_the_design():
    q = queries()
    for flag in ("rolsuper", "rolcreaterole", "rolcreatedb", "rolreplication", "rolbypassrls"):
        assert re.search(rf"\bNOT {flag}\b", q["role"]), flag
    assert "rolconnlimit = 40" in q["role"]
    assert "rolname = 'openclaw_infra'" in q["role"]
    assert "pg_get_userbyid(datdba) = 'openclaw_infra'" in q["owner"]
    assert "current_setting('max_connections') = '100'" in q["connections"]
    assert "extname IN ('vector', 'pg_trgm', 'unaccent')) = 3" in q["extensions"]
    assert "NOT pg_is_in_recovery()" in q["primary"]
    assert "10000 = 17" in q["version"]
    assert "LIKE 'ANY 1 (%'" in q["synchronous"]
    for step in ("version-text", "replication", "memberships", "extension-rights", "ssl"):
        assert q[step].startswith("SELECT true,"), step


def test_the_log_is_greppable_and_never_holds_the_connection_data():
    s = script()
    assert 'echo "DBCHECK step=$1 result=ok ' in s
    assert 'echo "DBCHECK result=PASS"' in s
    assert 'echo "DBCHECK result=FAIL failed=$fails"' in s
    assert "PGPASSWORD" not in s
    assert "set -x" not in s
    assert "uri" not in s


def test_the_job_runs_once_with_no_ttl_no_token_and_no_root():
    meta, spec = job()["metadata"], job()["spec"]
    assert spec["backoffLimit"] == 0
    assert 0 < spec["activeDeadlineSeconds"] <= 300
    # Flux makes a deleted Job again and runs it again.
    assert "ttlSecondsAfterFinished" not in spec
    # Flux substitutes nothing in the shell of the Job.
    assert meta["annotations"] == {"kustomize.toolkit.fluxcd.io/substitute": "disabled"}
    assert "${" not in script()
    assert spec["template"]["metadata"]["labels"] == LABEL
    p = pod()
    assert p["restartPolicy"] == "Never"
    assert p["automountServiceAccountToken"] is False
    assert p["enableServiceLinks"] is False
    assert "serviceAccountName" not in p
    assert "serviceAccount" not in p
    assert p["securityContext"]["runAsNonRoot"] is True
    assert p["securityContext"]["runAsUser"] != 0
    assert check()["securityContext"] == {
        "allowPrivilegeEscalation": False,
        "readOnlyRootFilesystem": True,
        "capabilities": {"drop": ["ALL"]},
    }


def test_the_check_pod_reaches_only_the_instances_on_5432():
    spec = policies()["openclaw-infra-db-check"]
    assert set(spec) == {"endpointSelector", "egress"}
    assert spec["endpointSelector"] == {"matchLabels": LABEL, "matchExpressions": NO_SANDBOX}
    assert spec["egress"] == [
        {"toEndpoints": [{"matchLabels": {**INSTANCES, **THIS_CLUSTER}}], "toPorts": POSTGRES}
    ]


def test_the_instances_let_in_only_the_check_pod_on_5432():
    spec = policies()["openclaw-infra-pg-db-check"]
    assert set(spec) == {"endpointSelector", "ingress"}
    assert spec["endpointSelector"] == {"matchLabels": INSTANCES}
    assert spec["ingress"] == [
        {
            "fromEndpoints": [
                {"matchLabels": {**LABEL, **THIS_CLUSTER}, "matchExpressions": NO_SANDBOX}
            ],
            "toPorts": POSTGRES,
        }
    ]


# A server of the image, in the container of the check: the role, the
# database and the extensions as the cluster makes them, and one synchronous
# standby name. The setup connects as postgres, with no read-only option and
# with local commits, since no standby answers; the check keeps the default.
SETUP = """set -e
PATH="$PATH:$(echo /usr/lib/postgresql/*/bin)"
initdb --no-sync -D /tmp/db -U postgres -A trust >/dev/null
echo "synchronous_standby_names = 'ANY 1 (standby)'" >> /tmp/db/postgresql.conf
pg_ctl -D /tmp/db -o "-c listen_addresses=127.0.0.1 -k /tmp" -l /tmp/db.log -w start >/dev/null
s() { PGOPTIONS="-c synchronous_commit=local" PGUSER=postgres psql -X -q -v ON_ERROR_STOP=1 "$@"; }
s -d postgres -c "CREATE ROLE openclaw_infra LOGIN CONNECTION LIMIT 40 PASSWORD '$PGPASSWORD' $ROLE_EXTRA"
s -d postgres -c "CREATE DATABASE openclaw_infra OWNER openclaw_infra"
s -d openclaw_infra -c "CREATE EXTENSION vector" -c "CREATE EXTENSION pg_trgm" -c "CREATE EXTENSION unaccent"
"""


def run_check(role_extra: str) -> tuple[subprocess.CompletedProcess, str]:
    password = secrets.token_hex(12)
    values = {n: e["value"] for n, e in env().items() if "value" in e}
    # The server of the test is local, with no TLS.
    values |= {"PGHOST": "127.0.0.1", "PGSSLMODE": "disable"}
    values |= {"PGUSER": "openclaw_infra", "PGDATABASE": "openclaw_infra", "PGPASSWORD": password}
    values |= {"SETUP": SETUP, "JOB": script(), "ROLE_EXTRA": role_extra}
    args = [docker(), "run", "--rm", "--network", "none", "--read-only"]
    args += ["--tmpfs", "/tmp:rw,size=512m", "--user", "26:26", "--entrypoint", "sh"]
    for name, value in values.items():
        args += ["-e", f"{name}={value}"]
    args += [check()["image"], "-c", 'sh -ec "$SETUP" && exec sh -c "$JOB"']
    result = subprocess.run(args, capture_output=True, text=True, timeout=600, check=False)
    return result, password


def lines(result: subprocess.CompletedProcess) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.startswith("DBCHECK ")]


def test_the_script_passes_on_a_database_of_the_design():
    result, password = run_check("")
    out = lines(result)
    assert result.returncode == 0, result.stdout + result.stderr[-4000:]
    assert out[-1] == "DBCHECK result=PASS"
    steps = [re.match(r"DBCHECK step=(\S+) result=(ok|fail)( |$)", line) for line in out[:-1]]
    assert all(steps), out
    assert [m.group(1) for m in steps] == STEPS
    assert all(m.group(2) == "ok" for m in steps), out
    assert (
        "DBCHECK step=session result=ok user=openclaw_infra database=openclaw_infra read_only=on"
        in out
    )
    assert "DBCHECK step=connections result=ok max_connections=100" in out
    assert password not in result.stdout


def test_the_script_fails_on_a_superuser_runtime_role():
    result, password = run_check("SUPERUSER")
    out = lines(result)
    assert result.returncode == 1, result.stdout + result.stderr[-4000:]
    assert out[-1] == "DBCHECK result=FAIL failed=1"
    assert any(line.startswith("DBCHECK step=role result=fail rolsuper=true ") for line in out), out
    assert password not in result.stdout
