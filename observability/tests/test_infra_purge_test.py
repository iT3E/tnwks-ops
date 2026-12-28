"""The purge test of the store of the infra gateway (tnwks-coe effort 0012,
task 5.3; kubernetes/apps/ai/agents/infra/db/purge-test). It is listed for one
run: the pull request that removes the directory removes this file too.

- The manifests: the images of the live gateway and its cluster, a retention
  of 1d, and no object of the live database.
- The lab, on the same images: the store step, the set-back, the purge of a
  gateway at its start, and the bytes that the data files keep. The barman
  part needs the bucket, so only the Job in the cluster tests it.
"""

import json
import re
import secrets
import subprocess
import time
import warnings

import pytest
import yaml
from infra_native_browser_lab import PG_BIN, PG_START, ROOT, pg_image
from test_agent_rollout import kustomize
from test_hand_written_rules import docker, scratch

INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
APP = INFRA / "db/purge-test/app"
DSN = "postgresql://purge_test@pg:5432/purge_test"


def objects() -> list[dict]:
    return [d for p in ("cluster.yaml", "networkpolicy.yaml", "job.yaml")
            for d in yaml.safe_load_all((APP / p).read_text()) if d]


def one(kind: str, name: str) -> dict:
    (found,) = [d for d in objects() if d["kind"] == kind and d["metadata"]["name"] == name]
    return found


def steps() -> dict[str, dict]:
    pod = one("Job", "purge-test")["spec"]["template"]["spec"]
    return {c["name"]: c for c in pod["initContainers"] + pod["containers"]}


def test_the_order_and_the_images_of_the_live_gateway():
    assert list(steps()) == ["store", "present", "gateway", "absent"]
    agent = yaml.safe_load_all((INFRA / "agent/app/deployment.yaml").read_text())
    (pod,) = [d["spec"]["template"]["spec"] for d in agent if d and d["kind"] == "Deployment"]
    (live,) = [c["image"] for c in pod["containers"] if c["name"] == "agent"]
    assert {steps()[n]["image"] for n in ("store", "gateway")} == {live}
    assert one("Cluster", "purge-test-pg")["spec"]["imageCatalogRef"]["name"] == "openclaw-infra-pg"


def test_the_retention_and_the_folder_are_of_the_test_only():
    spec = one("ObjectStore", "purge-test-pg")["spec"]
    assert spec["retentionPolicy"] == "1d"
    assert spec["configuration"]["destinationPath"].endswith("/cnpg-infra")
    (plugin,) = one("Cluster", "purge-test-pg")["spec"]["plugins"]
    assert plugin["parameters"] == {"barmanObjectName": "purge-test-pg", "serverName": "purge-test-pg"}
    assert 'PREFIX = "cnpg-infra/purge-test-pg/"' in (APP / "check.py").read_text()


def test_it_names_no_part_of_the_live_database():
    text = "\n".join((APP / p).read_text() for p in ("cluster.yaml", "networkpolicy.yaml", "job.yaml", "check.py"))
    # The image catalog only.
    assert re.findall(r"openclaw-infra-pg[a-z-]*", text) == ["openclaw-infra-pg"]
    pod = one("Job", "purge-test")["spec"]["template"]["spec"]
    used = {v["secret"]["secretName"] for v in pod["volumes"] if "secret" in v}
    used |= {e["valueFrom"]["secretKeyRef"]["name"] for c in steps().values() for e in c["env"] if "valueFrom" in e}
    assert used == {"aws-backup-sts-agents-infra", "purge-test-pg-app"}


def test_it_builds_and_the_database_config_is_the_one_of_the_live_gateway():
    built = subprocess.run([*kustomize(), str(APP)], capture_output=True, text=True, check=True).stdout
    assert [d["kind"] for d in yaml.safe_load_all(built) if d].count("Job") == 1
    live = json.loads((INFRA / "agent/config/openclaw.json").read_text())["database"]
    assert json.loads((APP / "openclaw.json").read_text())["database"] == live


def test_the_store_step_waits_for_a_database_that_starts_late():
    text = (APP / "store.sh").read_text()
    start = text.index("node -e '")
    wait = text[start:text.index("\n'\n", start) + 3]
    late = "setTimeout(() => require(`net`).createServer().listen(5432, `127.0.0.1`), 3000)"
    done = subprocess.run(
        [docker(), "run", "--rm", "--quiet", "--network", "none", "-e",
         "OPENCLAW_DATABASE_DSN=postgresql://purge_test@127.0.0.1:5432/db", "--entrypoint", "sh",
         steps()["store"]["image"], "-euc", f"node -e '{late}' &\n{wait}echo waited"],
        capture_output=True, text=True, timeout=600, check=False)
    assert (done.returncode, done.stdout) == (0, "waited\n"), (done.stdout + done.stderr)[-3000:]


@pytest.fixture(scope="module")
def purge_lab():
    tool, tag = docker(), secrets.token_hex(4)
    net, pg, gateway = f"purge-net-{tag}", f"purge-pg-{tag}", f"purge-gw-{tag}"
    files = scratch()
    for path in APP.iterdir():
        (files / path.name).write_text(path.read_text())
        (files / path.name).chmod(0o644)
    files.chmod(0o755)

    def call(*args: str, ok: bool = True) -> str:
        done = subprocess.run([tool, *args], capture_output=True, text=True, timeout=600, check=False)
        assert not ok or done.returncode == 0, (done.stdout + done.stderr)[-4000:]
        return done.stdout + (done.stderr if done.returncode else "")

    def sql(statement: str, database: str = "postgres", ok: bool = True) -> str:
        return call("exec", pg, "sh", "-c",
                    PG_BIN + f'psql -h /tmp -U postgres -d {database} -v ON_ERROR_STOP=1 -Atc "{statement}"', ok=ok)

    def env(step: str) -> list[str]:
        values = {e["name"]: e.get("value", DSN) for e in steps()[step]["env"]}
        return [x for k, v in values.items() for x in ("-e", f"{k}={v}")]

    def check(code: str) -> str:
        return call("run", "--rm", "--quiet", "--network", net, "--user", "1000:1000", "--read-only",
                    "-v", f"{files}:/purge-test:ro", *env("present"), "-e", "PYTHONPATH=/purge-test",
                    "--entrypoint", "/venv/bin/python", steps()["present"]["image"], "-c",
                    "import check; " + code).strip()

    def data_file_hits() -> int:
        sql("CHECKPOINT")
        marker = {e["name"]: e.get("value") for e in steps()["store"]["env"]}["MARKER"]
        return int(call("exec", pg, "sh", "-c",
                        f"find /tmp/pg/base -type f -exec cat {{}} + | grep -aoF {marker} | wc -l").strip())

    out = {}
    try:
        call("network", "create", "--internal", net)
        call("run", "-d", "--quiet", "--name", pg, "--network", net, "--network-alias", "pg", "--user", "postgres",
             "--tmpfs", "/tmp:mode=1777", "--entrypoint", "sh", pg_image(), "-c", PG_START)
        for _ in range(60):
            if sql("SELECT 'up'", ok=False).strip() == "up":
                break
            time.sleep(2)
        sql("CREATE ROLE purge_test LOGIN")
        sql("CREATE DATABASE purge_test OWNER purge_test")
        for statement in one("Cluster", "purge-test-pg")["spec"]["bootstrap"]["initdb"]["postInitApplicationSQL"]:
            sql(statement, "purge_test")
        # One container for the two product steps, as they share the volumes.
        call("run", "-d", "--quiet", "--name", gateway, "--network", net, "--user", "1000:1000", "--read-only",
             "--tmpfs", "/work:mode=1777", "--tmpfs", "/tmp:mode=1777", "-v", f"{files}:/purge-test:ro",
             *env("store"), "--entrypoint", "sleep", steps()["store"]["image"], "900")
        out["store"] = call("exec", gateway, *steps()["store"]["command"])
        out["search"] = check(
            "import gzip, zstandard; body = b'x' * (1 << 20) + check.MARKER + b'y'; "
            "print(*[check.count(check.unpacked(b)) for b in "
            "(body, gzip.compress(body), zstandard.ZstdCompressor().compress(body))])")
        out["deleted"] = check("print(check.rows())")
        out["set_back"] = check("print(check.set_back())")
        out["before"] = data_file_hits()
        shell, flag, script = steps()["gateway"]["command"]
        call("exec", "-d", gateway, shell, flag, f"({script}) > /tmp/gateway.log 2>&1")
        for _ in range(100):
            out["rows"] = check("print(check.rows())")
            if out["rows"] == "0":
                break
            time.sleep(3)
        out["log"] = call("exec", gateway, "tail", "-n", "40", "/tmp/gateway.log", ok=False)
        out["purged"] = data_file_hits()
        check("check.rewrite()")
        out["rewritten"] = data_file_hits()
        out["kept"] = check("print(check.run('SELECT name FROM ' + check.store_table())[1])")
        warnings.warn("PURGE-LAB " + json.dumps({k: v for k, v in out.items() if k not in ("store", "log")}),
                      stacklevel=1)
        yield out
    finally:
        call("rm", "-f", pg, gateway, ok=False)
        call("network", "rm", net, ok=False)


def test_the_store_hides_the_deleted_entry_and_keeps_its_row(purge_lab):
    assert "store: result=ok" in purge_lab["store"], purge_lab["store"][-3000:]
    assert (purge_lab["deleted"], purge_lab["set_back"]) == ("1", "1")


def test_the_search_reads_plain_gzip_and_zstd(purge_lab):
    assert purge_lab["search"] == "1 1 1"
    assert purge_lab["before"] > 0


def test_a_gateway_purges_the_row_at_its_start(purge_lab):
    assert purge_lab["rows"] == "0", purge_lab["log"]
    assert purge_lab["kept"] == "[('PURGE_TEST_KEPT',)]"


def test_the_rewrite_leaves_no_byte_in_the_data_files(purge_lab):
    assert purge_lab["rewritten"] == 0
