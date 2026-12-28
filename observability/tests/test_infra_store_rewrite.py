"""The rewrite of the store table of the infra gateway (effort 0012 of
tnwks-coe; kubernetes/apps/ai/agents/infra/db/store-rewrite).

- The manifests: the image of the cluster, one Secret, the way to the database
  only, and a time before the base backup.
- The lab, on that image: the bytes of a deleted row are in the data files
  before the job and not after it, the other rows stay, and each way to fail
  gives one line and a bad exit.
"""

import re
import secrets
import subprocess
import time

import pytest
import yaml
from infra_native_browser_lab import PG_BIN, PG_START, ROOT, pg_image
from test_agent_rollout import kustomize
from test_hand_written_rules import docker, scratch

INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
APP = INFRA / "db/store-rewrite/app"
SITE = "$" + "{CLUSTER_NAME}"
ROLE = "openclaw_infra"
TABLE = "gateway_state.secret_store_entries"


def cron() -> dict:
    (found,) = [d for d in yaml.safe_load_all((APP / "cronjob.yaml").read_text()) if d]
    return found["spec"]


def pod() -> dict:
    return cron()["jobTemplate"]["spec"]["template"]["spec"]


def container() -> dict:
    (found,) = pod()["containers"]
    return found


# ---- the manifests ----


def test_it_uses_the_image_of_the_cluster():
    assert container()["image"] == pg_image()


def test_it_reads_one_secret_by_name_and_has_no_token():
    refs = [e["valueFrom"]["secretKeyRef"] for e in container()["env"] if "valueFrom" in e]
    assert {r["name"] for r in refs} == {"openclaw-infra-pg-app"}
    assert sorted(r["key"] for r in refs) == ["dbname", "host", "password", "port", "username"]
    assert pod()["automountServiceAccountToken"] is False
    assert "serviceAccountName" not in pod()
    assert [v["name"] for v in pod()["volumes"]] == ["scripts"]


def test_it_runs_with_the_restricted_settings():
    assert pod()["securityContext"]["runAsNonRoot"] is True
    assert pod()["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
    assert container()["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                              "capabilities": {"drop": ["ALL"]}}


def test_it_reaches_the_database_only():
    (policy,) = [d for d in yaml.safe_load_all((APP / "networkpolicy.yaml").read_text()) if d]
    labels = cron()["jobTemplate"]["spec"]["template"]["metadata"]["labels"]
    assert policy["spec"] == {
        "endpointSelector": {"matchLabels": labels},
        "egress": [{"toEndpoints": [{"matchLabels": {"cnpg.io/cluster": "openclaw-infra-pg",
                                                     "io.cilium.k8s.policy.cluster": SITE}}],
                    "toPorts": [{"ports": [{"port": "5432", "protocol": "TCP"}]}]}]}


def test_it_runs_once_a_day_before_the_base_backup():
    text = (ROOT / "kubernetes/components/cnpg-cluster/scheduledbackup.yaml").read_text()
    _, minute, hour, *days = re.search(r"CNPG_BACKUP_SCHEDULE:=([^}]+)}", text)[1].split()
    assert "CNPG_BACKUP_SCHEDULE" not in (INFRA / "db/ks.yaml").read_text()
    ours = cron()["schedule"].split()
    assert ours[2:] == days == ["*", "*", "*"]
    assert cron()["timeZone"] == "Etc/UTC"
    start = (int(ours[1]) * 60 + int(ours[0])) * 60
    end = start + cron()["startingDeadlineSeconds"] + cron()["jobTemplate"]["spec"]["activeDeadlineSeconds"]
    assert end <= (int(hour) * 60 + int(minute)) * 60


def test_the_waits_are_short():
    env = {e["name"]: e.get("value") for e in container()["env"]}
    assert (env["LOCK_TIMEOUT"], env["STATEMENT_TIMEOUT"]) == ("2s", "20s")


def test_it_builds():
    built = subprocess.run([*kustomize(), str(APP)], capture_output=True, text=True, check=True).stdout
    kinds = sorted(d["kind"] for d in yaml.safe_load_all(built) if d)
    assert kinds == ["CiliumNetworkPolicy", "ConfigMap", "CronJob"]


# ---- the lab ----


class Lab:
    def __init__(self, tool: str, net: str, pg: str, files):
        self.tool, self.net, self.pg, self.files = tool, net, pg, files

    def call(self, *args: str, ok: bool = True) -> str:
        done = subprocess.run([self.tool, *args], capture_output=True, text=True, timeout=300, check=False)
        assert not ok or done.returncode == 0, (done.stdout + done.stderr)[-4000:]
        return done.stdout.strip()

    def sql(self, statement: str, database: str = ROLE, user: str = "postgres", ok: bool = True) -> str:
        return self.call("exec", self.pg, "sh", "-c", PG_BIN + f"psql -h /tmp -U {user} -d {database} "
                         f'-v ON_ERROR_STOP=1 -qAtc "{statement}"', ok=ok)

    def until(self, statement: str, answer: str, database: str = ROLE) -> None:
        """Asks again until the answer comes. Each question is a docker exec, so it is no busy loop."""
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if self.sql(statement, database, ok=False) == answer:
                return
        raise AssertionError(f"no answer {answer!r} to {statement}")

    def add(self, name: str, marker: str) -> None:
        """A row whose value is in the TOAST table, with the marker in it."""
        self.sql(f"INSERT INTO {TABLE} VALUES ('{name}', '{marker}' || repeat('x', 9000))", user=ROLE)

    def hits(self, marker: str) -> int:
        self.sql("CHECKPOINT")
        return int(self.call("exec", self.pg, "sh", "-c",
                             f"find /tmp/pg/base -type f -exec cat {{}} + | grep -aoF {marker} | wc -l"))

    def job(self, database: str = ROLE) -> tuple[int, str]:
        """The container of the CronJob, as its manifest has it."""
        given = {"host": "pg", "port": "5432", "dbname": database, "username": ROLE}
        env = {}
        for e in container()["env"]:
            # The server of the lab asks for no password and has no certificate.
            env[e["name"]] = (given.get(e["valueFrom"]["secretKeyRef"]["key"], "") if "valueFrom" in e
                              else "disable" if e["name"] == "PGSSLMODE" else e["value"])
        user = pod()["securityContext"]
        done = subprocess.run(
            [self.tool, "run", "--rm", "--quiet", "--network", self.net, "--read-only", "--cap-drop", "ALL",
             "--user", f"{user['runAsUser']}:{user['runAsGroup']}", "-v", f"{self.files}:/store-rewrite:ro",
             *[x for k, v in env.items() for x in ("-e", f"{k}={v}")],
             "--entrypoint", container()["command"][0], container()["image"], *container()["command"][1:]],
            capture_output=True, text=True, timeout=120, check=False)
        assert done.stderr == ""
        return done.returncode, done.stdout

    def hold(self, first: str, then: str) -> None:
        """Another session that stays in its transaction after two statements."""
        self.call("exec", "-d", self.pg, "sh", "-c", PG_BIN + f"psql -h /tmp -U postgres -d {ROLE} "
                  f"-c '{first}' -c '{then}' -c 'SELECT pg_sleep(100)'")
        self.until("SELECT count(*) FROM pg_stat_activity WHERE wait_event = 'PgSleep'", "1")

    def release(self) -> None:
        self.sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE wait_event = 'PgSleep'")
        self.until("SELECT count(*) FROM pg_stat_activity WHERE wait_event = 'PgSleep'", "0")


@pytest.fixture(scope="module")
def lab():
    tool, tag = docker(), secrets.token_hex(4)
    net, pg = f"rewrite-net-{tag}", f"rewrite-pg-{tag}"
    files = scratch()
    for name in ("rewrite.sh", "rewrite.sql"):
        (files / name).write_text((APP / name).read_text())
        (files / name).chmod(0o644)
    files.chmod(0o755)
    it = Lab(tool, net, pg, files)
    try:
        it.call("network", "create", "--internal", net)
        it.call("run", "-d", "--quiet", "--name", pg, "--network", net, "--network-alias", "pg", "--user", "postgres",
                "--tmpfs", "/tmp:mode=1777", "--entrypoint", "sh", pg_image(), "-c", PG_START)
        it.until("SELECT 'up'", "up", "postgres")
        it.sql(f"CREATE ROLE {ROLE} LOGIN", "postgres")
        it.sql(f"CREATE DATABASE {ROLE} OWNER {ROLE}", "postgres")
        it.sql("CREATE SCHEMA gateway_state", user=ROLE)
        it.sql(f"CREATE TABLE {TABLE} (name text PRIMARY KEY, value text)", user=ROLE)
        # Out of line and not compressed, so a search finds the bytes.
        it.sql(f"ALTER TABLE {TABLE} ALTER COLUMN value SET STORAGE EXTERNAL", user=ROLE)
        yield it
    finally:
        it.call("rm", "-f", pg, ok=False)
        it.call("network", "rm", net, ok=False)


def test_the_lab_bytes_of_a_deleted_row_leave_the_data_files(lab):
    gone, kept = f"gone-{secrets.token_hex(8)}", f"kept-{secrets.token_hex(8)}"
    lab.add("GONE", gone)
    lab.add("KEPT", kept)
    lab.sql(f"DELETE FROM {TABLE} WHERE name = 'GONE'", user=ROLE)
    assert lab.hits(gone) > 0
    assert lab.job() == (0, "store-rewrite result=ok tables=1\n")
    assert lab.hits(gone) == 0
    assert lab.hits(kept) > 0
    assert lab.sql(f"SELECT name, length(value) FROM {TABLE}") == f"KEPT|{9000 + len(kept)}"


def test_the_lab_table_in_use_stops_the_job_after_the_lock_timeout(lab):
    lab.hold("BEGIN", f"LOCK TABLE {TABLE} IN ACCESS SHARE MODE")
    try:
        start = time.monotonic()
        assert lab.job() == (1, "store-rewrite result=failed reason=lock-timeout\n")
        assert time.monotonic() - start < 15
        # The table answers another session again.
        assert lab.sql(f"SELECT count(*) >= 0 FROM {TABLE}", user=ROLE) == "t"
    finally:
        lab.release()
    assert lab.job() == (0, "store-rewrite result=ok tables=1\n")


def test_the_lab_row_that_an_older_transaction_needs_is_not_a_good_result(lab):
    old = f"old-{secrets.token_hex(8)}"
    lab.add("OLD", old)
    lab.hold("BEGIN ISOLATION LEVEL REPEATABLE READ", "SELECT 1")
    try:
        lab.sql(f"DELETE FROM {TABLE} WHERE name = 'OLD'", user=ROLE)
        assert lab.job() == (1, "store-rewrite result=failed reason=dead-rows\n")
        assert lab.hits(old) > 0
    finally:
        lab.release()
    assert lab.job() == (0, "store-rewrite result=ok tables=1\n")
    assert lab.hits(old) == 0


def test_the_lab_with_no_table_or_no_database_is_not_a_good_result(lab):
    assert lab.job("postgres") == (1, "store-rewrite result=failed reason=no-table\n")
    assert lab.job("not-there") == (1, "store-rewrite result=failed reason=psql-exit-2\n")
