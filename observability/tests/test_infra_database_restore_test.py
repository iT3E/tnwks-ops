"""The restore test of the database cluster of infra (tnwks-coe effort 0017,
task 5.8): kubernetes/apps/ai/agents/infra/db/restore-test.

The restore cluster replays the archive of openclaw-infra-pg and writes no
backup and no WAL. The check Job copies only the two anchors of the gateway,
read only, reports the tables and rows of the restored cluster, runs memory
index and memory status on it, and prints result=ok or result=failed. The
script cases run check/restore-check.sh with a fake psql and a fake product
(the cases that copy an anchor or read memory status need node, as the image
of the gateway has). The lab runs the anchors and product steps with the real
product on a lab database that the real port step filled, on the harness of
the phase 4 lab (test_infra_native_browser.py).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import warnings
from pathlib import Path

import pytest
import test_infra_native_browser as lab4
import yaml
from test_infra_native_browser import lab_db  # noqa: F401  (the lab database, a fixture)

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
TEST = INFRA / "db/restore-test"
SCRIPT = TEST / "check/restore-check.sh"
LIVE = "openclaw-infra-pg"
RESTORE = "openclaw-infra-pg-restore"
CHECK = "openclaw-infra-pg-restore-check"
STEPS = ["anchors", "report", "product", "verdict"]
# The anchors under a state directory (OpenClaw v2026.12.13,
# src/state/openclaw-state-db.paths.ts and src/state/openclaw-agent-db.paths.ts).
ANCHORS = {"state": "state/openclaw.sqlite",
           "agent": "agents/infra/agent/openclaw-agent.sqlite"}
STATE_SCHEMA = "openclaw_state_0123456789abcdef"
AGENT_SCHEMA = "openclaw_agent_fedcba9876543210"
# A mark in the DSN of the test, to show that no output holds the DSN.
MARK = "dsn-mark-of-the-test"
REFUSALS = re.search(r"^REFUSALS='([^']+)'$", SCRIPT.read_text(), re.MULTILINE)[1]
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def values(node, key: str) -> list:
    """Each value of the key, at any depth."""
    found = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                found.append(v)
            found += values(v, key)
    elif isinstance(node, list):
        for v in node:
            found += values(v, key)
    return found


def flux() -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in docs(TEST / "ks.yaml")}


def restore_cluster() -> dict:
    (cluster,) = docs(TEST / "restore/cluster.yaml")
    return cluster


def policies() -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in docs(TEST / "restore/networkpolicy.yaml")}


def job() -> dict:
    (only,) = docs(TEST / "check/job.yaml")
    return only


def pod() -> dict:
    return job()["spec"]["template"]["spec"]


def steps() -> dict[str, dict]:
    spec = pod()
    return {c["name"]: c for c in spec["initContainers"] + spec["containers"]}


def gateway() -> dict:
    (deployment,) = [d for d in docs(INFRA / "agent/app/deployment.yaml")
                     if d["kind"] == "Deployment"]
    return deployment["spec"]["template"]["spec"]


def gateway_step(name: str) -> dict:
    (step,) = [c for c in gateway()["initContainers"] if c["name"] == name]
    return step


def live() -> dict:
    (ks,) = docs(INFRA / "db/ks.yaml")
    return ks["spec"]["postBuild"]["substitute"]


def live_policy() -> dict:
    (policy,) = docs(INFRA / "db/app/networkpolicy.yaml")
    return policy


def every_doc() -> list[dict]:
    return [d for path in sorted(TEST.rglob("*.yaml")) for d in docs(path)]


def test_the_test_is_listed_once_with_its_two_kustomizations():
    (listing,) = docs(INFRA / "kustomization.yaml")
    assert listing["resources"].count("./db/restore-test/ks.yaml") == 1
    spec = flux()
    assert set(spec) == {"agents-infra-db-restore-test", "agents-infra-db-restore-check"}
    test = spec["agents-infra-db-restore-test"]["spec"]
    check = spec["agents-infra-db-restore-check"]["spec"]
    assert test["path"] == "./kubernetes/apps/ai/agents/infra/db/restore-test/restore"
    assert check["path"] == "./kubernetes/apps/ai/agents/infra/db/restore-test/check"
    assert test["targetNamespace"] == check["targetNamespace"] == "agents-infra"
    assert {"name": "agents-infra-db"} in test["dependsOn"]
    assert {"name": "agents-infra-db-restore-test"} in check["dependsOn"]
    assert test["wait"] is True
    (health,) = test["healthCheckExprs"]
    assert health["kind"] == "Cluster" and "'Ready'" in health["current"]
    # The script is shell with variables of its own: no Flux substitution.
    labels = spec["agents-infra-db-restore-check"]["metadata"]["labels"]
    assert labels == {"substitution.flux.home.arpa/disabled": "true"}


def test_the_restore_reads_the_archive_of_the_live_cluster_and_writes_none():
    cluster = restore_cluster()
    spec = cluster["spec"]
    assert cluster["metadata"]["name"] == RESTORE != LIVE
    # No WAL archiver and no backup: the restore cluster writes nothing to
    # the bucket, and has no serverName of its own.
    assert "plugins" not in spec and "backup" not in spec
    assert {d["kind"] for d in every_doc()} == {
        "Kustomization", "Cluster", "CiliumNetworkPolicy", "Job"}
    assert values(every_doc(), "isWALArchiver") == []
    assert values(every_doc(), "serverName") == [LIVE]
    (source,) = spec["externalClusters"]
    assert spec["bootstrap"] == {"recovery": {"source": source["name"],
                                              "database": live()["CNPG_DATABASE"],
                                              "owner": live()["CNPG_USER"]}}
    # The ObjectStore and the folder of the live cluster (the cnpg-cluster
    # component names its ObjectStore <app>-pg).
    assert source["plugin"] == {
        "name": "barman-cloud.cloudnative-pg.io",
        "parameters": {"barmanObjectName": f"{live()['CNPG_APP']}-pg",
                       "serverName": live()["CNPG_SERVER_NAME"]}}
    assert live()["CNPG_SERVER_NAME"] == LIVE


def test_the_restore_runs_the_image_and_the_connections_of_the_live_cluster():
    spec = restore_cluster()["spec"]
    (kustomization,) = docs(INFRA / "db/app/kustomization.yaml")
    (patch,) = [p for p in kustomization["patches"] if p["target"]["kind"] == "Cluster"]
    (catalog,) = [o for o in yaml.safe_load(patch["patch"]) if o["path"] == "/spec/imageCatalogRef"]
    assert spec["imageCatalogRef"] == catalog["value"]
    # A recovery refuses a max_connections below the one of its source.
    live_max = int(live()["CNPG_MAX_CONNECTIONS"].strip('"'))
    assert int(spec["postgresql"]["parameters"]["max_connections"]) >= live_max
    assert spec["instances"] == 1


def test_nothing_of_the_test_reaches_or_reads_the_live_cluster():
    restore, check = policies()[RESTORE]["spec"], policies()[CHECK]["spec"]
    assert restore["endpointSelector"] == {"matchLabels": {"cnpg.io/cluster": RESTORE}}
    assert check["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": CHECK}}
    assert "ingress" not in check
    for spec in (restore, check):
        clusters = [m.get("cnpg.io/cluster") for m in values(spec, "matchLabels")]
        assert LIVE not in clusters, clusters
    # The check is the one client of the restore cluster, on 5432.
    (client,) = [r for r in restore["ingress"]
                 if r["fromEndpoints"][0]["matchLabels"].get("app.kubernetes.io/name") == CHECK]
    assert values(client, "port") == ["5432"]
    # Out of the check: the restore cluster, and the model gateway by the rule
    # of the agent. The S3 rule of the restore is the one of the live cluster.
    (agent_policy,) = docs(INFRA / "agent/app/networkpolicy.yaml")
    assert len(check["egress"]) == 2
    (litellm,) = [r for r in check["egress"] if "litellm" in json.dumps(r)]
    assert litellm in agent_policy["spec"]["egress"]
    assert ([r for r in restore["egress"] if "toFQDNs" in r]
            == [r for r in live_policy()["spec"]["egress"] if "toFQDNs" in r])
    # The policy of the live cluster admits none of the pods of the test.
    labels = job()["spec"]["template"]["metadata"]["labels"]
    for peer in values(live_policy()["spec"]["ingress"], "matchLabels"):
        own = {k: v for k, v in peer.items() if not k.startswith("io.")}
        assert own and not own.items() <= labels.items(), peer
    # The Secrets of the Job: the restore cluster's, the key of the model
    # gateway, the identity scopes. Never openclaw-infra-pg-app.
    secrets = ({r["name"] for r in values(pod(), "secretKeyRef")}
               | {s["name"] for s in values(pod(), "secret")})
    assert secrets == {f"{RESTORE}-app", "agent-secret", "agent-identity-scopes"}


def test_the_check_mounts_the_claim_of_the_gateway_read_only_on_its_node():
    spec = pod()
    volumes = {v["name"]: v for v in spec["volumes"]}
    assert volumes["live"]["persistentVolumeClaim"] == {"claimName": "agent-state",
                                                        "readOnly": True}
    (state,) = [v for v in gateway()["volumes"] if v["name"] == "state"]
    assert state["persistentVolumeClaim"]["claimName"] == "agent-state"
    claims = [v["persistentVolumeClaim"] for v in volumes.values() if "persistentVolumeClaim" in v]
    assert all(c["readOnly"] is True for c in claims), claims
    assert {c["claimName"] for c in claims} == {"agent-state", "workspace-share-ro", "vault-ro"}
    mounts = [(name, m) for name, c in steps().items() for m in c["volumeMounts"]]
    for name, mount in mounts:
        if mount["name"] in {"live", "workspace", "vault", "config", "check"}:
            assert mount.get("readOnly") is True, (name, mount)
    # Only the anchors step mounts the claim, at /live: the state directory
    # of the gateway is state/ under its mount /home/node/data.
    assert [(n, m["mountPath"]) for n, m in mounts if m["name"] == "live"] == [("anchors", "/live")]
    env = {e["name"]: e["value"] for e in steps()["anchors"]["env"]}
    assert env["LIVE_STATE"] == "/live/state"
    gw = {e["name"]: e.get("value") for e in gateway_step("memory-index")["env"]}
    assert gw["OPENCLAW_STATE_DIR"] == "/home/node/data/state"
    # The volume of the claim is on the node of the gateway; the pod runs
    # there, as the uid of the gateway, and with no fsGroup the kubelet
    # changes no file of the claim.
    assert spec["nodeSelector"] == gateway()["nodeSelector"]
    assert "fsGroup" not in spec["securityContext"]
    assert spec["securityContext"]["runAsUser"] == gateway()["securityContext"]["runAsUser"]


def test_the_product_mounts_private_directories_not_the_roots_of_emptydirs():
    volumes = {v["name"]: v for v in pod()["volumes"]}
    product = {m["mountPath"]: m for m in steps()["product"]["volumeMounts"]}
    anchors = {m["name"]: m["mountPath"] for m in steps()["anchors"]["volumeMounts"]}
    env = {e["name"]: e.get("value") for e in steps()["anchors"]["env"]}
    made = env["PRIVATE_DIRS"].split()
    # /home/node/data and /tmp are each the subPath of an emptyDir, made
    # 0700 by the anchors step, which mounts the root of that volume.
    for path, name, sub in (("/home/node/data", "state", "data"), ("/tmp", "tmp", "product")):
        mount = product[path]
        assert (mount["name"], mount.get("subPath")) == (name, sub), mount
        assert "emptyDir" in volumes[name]
        assert f"{anchors[name]}/{sub}" in made
    assert len(made) == 2
    # Each other emptyDir that the product mounts holds no directory of the
    # product: only /work, the files of the steps.
    roots = [p for p, m in product.items() if "emptyDir" in volumes.get(m["name"], {})
             and "subPath" not in m]
    assert roots == ["/work"]
    # The state directory of the anchors step is the product's.
    state = {e["name"]: e.get("value") for e in steps()["product"]["env"]}["OPENCLAW_STATE_DIR"]
    assert env["OPENCLAW_STATE_DIR"] == anchors["state"] + "/data" + state[len("/home/node/data"):]
    assert state == "/home/node/data/state"


def test_the_pods_of_the_restored_cluster_ship_their_logs_and_no_policy_selects_on_it():
    assert restore_cluster()["spec"]["inheritedMetadata"] == {
        "labels": {"logs.home.arpa/ship": "true"}}
    selected = {name: p["spec"]["endpointSelector"] for name, p in policies().items()}
    assert selected == {RESTORE: {"matchLabels": {"cnpg.io/cluster": RESTORE}},
                        CHECK: {"matchLabels": {"app.kubernetes.io/name": CHECK}}}
    # The label only says to Vector what to ship: no network policy of the
    # repository selects or admits a pod by it.
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        for doc in re.split(r"^---$", path.read_text(errors="replace"), flags=re.MULTILINE):
            if re.search(r"^kind: (Cilium)?(Clusterwide)?NetworkPolicy$", doc, re.MULTILINE):
                assert "logs.home.arpa" not in doc, path


def test_flux_replaces_the_job_and_its_pod_ships_as_a_job_pod():
    assert job()["metadata"]["annotations"] == {"kustomize.toolkit.fluxcd.io/force": "enabled"}
    # Its log goes to Loki through the Vector agent of Job pods; the
    # allowlist of the platform agent never takes a Job pod, so the label of
    # the allowlist on this pod would do nothing.
    platform = ROOT / "kubernetes/apps/monitoring/vector/agent-platform/config/vector.yaml"
    assert "logs.home.arpa/ship=true,!batch.kubernetes.io/job-name" in platform.read_text()
    settings = (ROOT / "kubernetes/clusters/wsl/cluster-settings.yaml").read_text()
    assert 'VECTOR_AGENT_POD_SELECTOR: "batch.kubernetes.io/job-name"' in settings
    assert "logs.home.arpa/ship" not in job()["spec"]["template"]["metadata"]["labels"]


def test_the_steps_run_in_order_on_the_images_of_the_gateway_and_the_cluster():
    spec = pod()
    assert [c["name"] for c in spec["initContainers"]] == STEPS[:3]
    assert [c["name"] for c in spec["containers"]] == STEPS[3:]
    for name, step in steps().items():
        assert step["command"] == ["sh", "/check/restore-check.sh", name]
        assert step["securityContext"]["readOnlyRootFilesystem"] is True
    (catalog,) = docs(INFRA / "db/app/imagecatalog.yaml")
    (pg,) = [i["image"] for i in catalog["spec"]["images"] if i["major"] == 17]
    image = gateway_step("memory-index")["image"]
    assert steps()["anchors"]["image"] == steps()["product"]["image"] == image
    assert steps()["report"]["image"] == steps()["verdict"]["image"] == pg
    assert spec["restartPolicy"] == "Never" and job()["spec"]["backoffLimit"] == 0


def test_the_product_step_has_the_env_of_memory_index_and_the_dsn_of_the_restore():
    ours = {e["name"]: e for e in steps()["product"]["env"]}
    for name, entry in {e["name"]: e for e in gateway_step("memory-index")["env"]}.items():
        if name != "OPENCLAW_DATABASE_DSN":
            assert ours.get(name) == entry, name
    for name in ("report", "product", "verdict"):
        (dsn,) = [e for e in steps()[name]["env"] if e["name"] == "OPENCLAW_DATABASE_DSN"]
        assert dsn["valueFrom"] == {"secretKeyRef": {"name": f"{RESTORE}-app", "key": "uri"}}
    assert "OPENCLAW_DATABASE_DSN" not in {e["name"] for e in steps()["anchors"]["env"]}


def test_the_check_reads_the_config_files_of_the_gateway():
    (kustomization,) = docs(TEST / "check/kustomization.yaml")
    (config,) = [g for g in kustomization["configMapGenerator"]
                 if g["name"] == "restore-check-config"]
    files = dict(f.split("=", 1) for f in config["files"])
    for name, rel in files.items():
        assert (TEST / "check" / rel).resolve() == INFRA / "agent/config" / name
    (agent,) = docs(INFRA / "agent/app/kustomization.yaml")
    (theirs,) = [g for g in agent["configMapGenerator"] if g["name"] == "agent-config"]
    assert "openclaw.json" in files and set(files) <= {f.split("=")[0] for f in theirs["files"]}
    # The gateway key names the DSN that the Job sets to the restore cluster.
    database = json.loads((INFRA / "agent/config/openclaw.json").read_text())["database"]
    assert database["postgres"]["connection"]["id"] == "OPENCLAW_DATABASE_DSN"
    assert set(database["families"]) == {"state", "agent"}


def test_the_script_copies_the_two_anchors_only_and_reads_sql_read_only():
    text = SCRIPT.read_text()
    assert [x.strip() for x in text.splitlines() if re.search(r"\bcp\b", x)] == [
        """if ! mkdir -p "$(dirname "$dst")" || ! cp "$src" "$dst"; then"""]
    assert "STATE_ANCHOR=state/openclaw.sqlite" in text
    assert "AGENT_ANCHOR=agents/$AGENT/agent/openclaw-agent.sqlite" in text
    assert "PGOPTIONS='-c default_transaction_read_only=on'" in text


# The script cases. A fake psql answers from files and logs each query with
# its PGOPTIONS; a fake product answers memory index and memory status.
FAKE_PSQL = """#!/usr/bin/env python3
import os, sys
fake = os.environ["FAKE"]
args = sys.argv[1:]
sql = " ".join(args[args.index("-c") + 1].split())
with open(os.path.join(fake, "psql.log"), "a") as log:
    log.write(os.environ.get("PGOPTIONS", "") + " | " + sql + "\\n")
if os.path.exists(os.path.join(fake, "psql-fails")):
    sys.stderr.write("psql: error: connection to server at r failed\\n")
    sys.exit(2)
def out(name):
    path = os.path.join(fake, name)
    sys.stdout.write(open(path).read() if os.path.exists(path) else "")
if "pg_class" in sql:
    out("tables")
elif "memory_index_sources" in sql:
    out("sources")
elif "pg_namespace" in sql:
    out("schemas")
"""
FAKE_PRODUCT = """#!/usr/bin/env python3
import os, sys
fake = os.environ["FAKE"]
a = sys.argv[1:]
with open(os.path.join(fake, "product.log"), "a") as log:
    log.write(" ".join(a) + "\\n")
def read(name, default=""):
    path = os.path.join(fake, name)
    return open(path).read() if os.path.exists(path) else default
if a[:2] == ["memory", "index"]:
    if os.path.exists(os.path.join(fake, "keep-in-sqlite")):
        # A product that keeps the store in the SQLite file of the anchor.
        import sqlite3
        anchor = os.path.join(os.environ["OPENCLAW_STATE_DIR"], "agents", "infra", "agent",
                              "openclaw-agent.sqlite")
        db = sqlite3.connect(anchor)
        db.execute("CREATE TABLE memory_index_sources (path TEXT, source TEXT)")
        db.commit()
        db.close()
    extra = read("new-schema")
    if extra:
        with open(os.path.join(fake, "schemas"), "a") as f:
            f.write(extra)
    sys.stdout.write(read("index.out", "indexed\\n"))
    sys.exit(int(read("index.exit", "0")))
if a[:2] == ["memory", "status"]:
    sys.stderr.write(read("status.stderr"))
    sys.stdout.write(read("status.json"))
    sys.exit(int(read("status.exit", "0")))
sys.exit(9)
"""


def make_anchor(path: Path, schema: str, engine: str = "postgres") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE openclaw_engine_anchor (store_id TEXT, engine TEXT, schema TEXT)")
    db.execute("INSERT INTO openclaw_engine_anchor VALUES ('id', ?, ?)", (engine, schema))
    db.commit()
    db.close()


def tree(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class Rig:
    def __init__(self, tmp: Path):
        self.fake, self.work = tmp / "fake", tmp / "work"
        self.live, self.state = tmp / "live/state", tmp / "check/state"
        bin_dir = tmp / "bin"
        for d in (self.fake, self.work, self.live, self.state, bin_dir):
            d.mkdir(parents=True)
        for name, text in (("psql", FAKE_PSQL), ("openclaw", FAKE_PRODUCT)):
            (bin_dir / name).write_text(text)
            (bin_dir / name).chmod(0o755)
        make_anchor(self.live / ANCHORS["state"], STATE_SCHEMA)
        make_anchor(self.live / ANCHORS["agent"], AGENT_SCHEMA)
        # The rest of the state of a gateway, never copied.
        (self.live / "state/openclaw.sqlite-wal").write_bytes(b"wal")
        (self.live / "agents/infra/agent/openclaw-agent.sqlite-shm").write_bytes(b"shm")
        (self.live / "agents/infra/sessions").mkdir(parents=True)
        (self.live / "agents/infra/sessions/s.jsonl").write_text("{}\n")
        (self.live / ".tnwks-database-ported").write_text("ported\n")
        self.write("schemas", f"{STATE_SCHEMA}\n{AGENT_SCHEMA}\n")
        self.write("tables", f"{STATE_SCHEMA} kv 3\n{STATE_SCHEMA} sessions 2\n"
                             f"{AGENT_SCHEMA} memory_index_sources 4\n")
        self.write("sources", "4\n")
        self.status()
        self.env = dict(os.environ, FAKE=str(self.fake), WORK=str(self.work),
                        LIVE_STATE=str(self.live), OPENCLAW_STATE_DIR=str(self.state),
                        AGENT="infra", PSQL=str(bin_dir / "psql"),
                        OC=str(bin_dir / "openclaw"),
                        OPENCLAW_DATABASE_DSN="postgresql://r/d?application_name=" + MARK)

    def write(self, name: str, text: str) -> None:
        (self.fake / name).write_text(text)

    def status(self, files=4, db_path=None, **extra) -> None:
        entry = {"agentId": "infra",
                 "status": {"files": files, "chunks": 9,
                            "dbPath": str(db_path or self.state / ANCHORS["agent"]),
                            "sourceCounts": [{"source": "memory", "files": files, "chunks": 9}]},
                 **extra}
        self.write("status.json", json.dumps([entry]))

    def run(self, mode: str) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", str(SCRIPT), mode], env=self.env, capture_output=True,
                              text=True, timeout=120, check=False)

    def all(self) -> dict[str, subprocess.CompletedProcess]:
        return {mode: self.run(mode) for mode in STEPS}

    def for_verdict(self) -> None:
        """The files of the three steps before verdict, of a good restore."""
        files = {"anchors": f"state {STATE_SCHEMA}\nagent {AGENT_SCHEMA}\n",
                 "schemas-before": f"{STATE_SCHEMA}\n{AGENT_SCHEMA}\n",
                 "tables": (self.fake / "tables").read_text(),
                 "index.exit": "0\n", "status.exit": "0\n", "index.out": "indexed\n",
                 "status.json": "[]", "status.err": "",
                 "status.flat": (f"files=4\nchunks=9\ndbPath={self.state / ANCHORS['agent']}\n"
                                 "indexError=\nsources=memory\n"),
                 "anchor-tables": "state openclaw_engine_anchor\nagent openclaw_engine_anchor\n",
                 "sources-before": "4\n"}
        for name, text in files.items():
            (self.work / name).write_text(text)


def last(done: subprocess.CompletedProcess) -> str:
    return done.stdout.strip().splitlines()[-1]


def reasons(done: subprocess.CompletedProcess) -> set[str]:
    found = re.search(r"^restore-check result=failed reason=(\S+)$", done.stdout, re.MULTILINE)
    assert found, done.stdout + done.stderr
    return set(found[1].split(","))


@needs_node
def test_a_restore_that_matches_its_anchors_passes(tmp_path):
    rig = Rig(tmp_path)
    before = tree(rig.live)
    out = rig.all()
    for mode in STEPS[:3]:
        assert out[mode].returncode == 0, out[mode].stderr
    assert out["verdict"].returncode == 0, out["verdict"].stdout + out["verdict"].stderr
    assert last(out["verdict"]) == "restore-check result=ok"
    # The two anchors only, copied; the claim unchanged.
    assert sorted(tree(rig.state)) == sorted(ANCHORS.values())
    assert tree(rig.live) == before
    anchors = out["anchors"].stdout
    assert (f"restore-check anchor family=state result=copied path={ANCHORS['state']} "
            in anchors) and "live-wal-bytes=3 " in anchors and f"schema={STATE_SCHEMA}" in anchors
    assert f"schema={AGENT_SCHEMA}" in anchors
    report = out["report"].stdout.splitlines()
    assert f"restore-check table schema={STATE_SCHEMA} name=kv rows=3" in report
    assert f"restore-check schema name={STATE_SCHEMA} tables=2 rows=5" in report
    assert "restore-check memory index-sources-before=4" in report
    for family in ANCHORS:
        assert (f"restore-check anchor-tables family={family} tables=openclaw_engine_anchor"
                in out["product"].stdout)
    assert (f"restore-check memory files=4 chunks=9 store={rig.state / ANCHORS['agent']} "
            f"schema={AGENT_SCHEMA} sources=memory index-sources-before=4 index-sources=4"
            ) in out["verdict"].stdout
    assert (rig.fake / "product.log").read_text().splitlines() == [
        "memory index --agent infra", "memory status --agent infra --json"]
    # Each query read only; the DSN in no output.
    log = (rig.fake / "psql.log").read_text().splitlines()
    assert log and all(x.startswith("-c default_transaction_read_only=on | ") for x in log)
    # The verdict counts the rows as memory status counts its files.
    assert [x for x in log if x.endswith(".memory_index_sources WHERE source IN ('memory')")]
    assert not [m for m, d in out.items() if MARK in d.stdout + d.stderr]


@needs_node
def test_a_missing_anchor_skips_the_product_and_fails(tmp_path):
    rig = Rig(tmp_path)
    (rig.live / ANCHORS["agent"]).unlink()
    out = rig.all()
    assert "restore-check anchor family=agent result=missing" in out["anchors"].stdout
    assert "restore-check product result=skipped reason=anchors" in out["product"].stdout
    assert not (rig.fake / "product.log").exists()
    assert out["verdict"].returncode == 1
    assert {"anchor-agent", "memory-index", "memory-status"} <= reasons(out["verdict"])


@needs_node
def test_a_linked_anchor_is_not_followed(tmp_path):
    rig = Rig(tmp_path)
    elsewhere = tmp_path / "elsewhere.sqlite"
    make_anchor(elsewhere, STATE_SCHEMA)
    (rig.live / ANCHORS["state"]).unlink()
    (rig.live / ANCHORS["state"]).symlink_to(elsewhere)
    out = rig.all()
    assert "restore-check anchor family=state result=missing" in out["anchors"].stdout
    assert not (rig.state / ANCHORS["state"]).exists()
    assert "anchor-state" in reasons(out["verdict"])


@needs_node
def test_an_anchor_with_no_postgres_identity_fails(tmp_path):
    rig = Rig(tmp_path)
    (rig.live / ANCHORS["state"]).unlink()
    make_anchor(rig.live / ANCHORS["state"], STATE_SCHEMA, engine="sqlite")
    out = rig.all()
    assert "restore-check anchor family=state result=no-identity" in out["anchors"].stdout
    assert "anchor-state" in reasons(out["verdict"])


@needs_node
def test_a_store_made_new_by_the_product_fails(tmp_path):
    rig = Rig(tmp_path)
    rig.write("new-schema", "openclaw_agent_aaaaaaaaaaaaaaaa\n")
    out = rig.all()
    assert "restore-check new-schema openclaw_agent_aaaaaaaaaaaaaaaa" in out["verdict"].stdout
    assert reasons(out["verdict"]) == {"new-namespace"}


@needs_node
def test_a_refused_anchor_fails(tmp_path):
    rig = Rig(tmp_path)
    rig.write("index.out", "Missing PostgreSQL anchor; restore the matching PostgreSQL "
                           "schema and anchor.\n")
    rig.write("index.exit", "1")
    out = rig.all()
    assert reasons(out["verdict"]) == {"memory-index", "anchor-refused"}


@needs_node
def test_a_store_kept_in_sqlite_that_the_product_refuses_fails(tmp_path):
    rig = Rig(tmp_path)
    rig.write("index.out", "memory index failed (infra): SQLite worker stopped before its "
                           "result was received: Existing SQLite agent data cannot switch "
                           "engines; stop the Gateway and use openclaw database port.\n")
    rig.write("index.exit", "1")
    out = rig.all()
    assert reasons(out["verdict"]) == {"memory-index", "anchor-refused"}


# Lines of a credential, made at run time: no such literal in this file.
LEAK = "labvalue0123"


def credential_lines() -> list[str]:
    return [f"call failed with the key {'s' + 'k-'}{LEAK}",
            f"{'Author' + 'ization'}: {'Bea' + 'rer'} {LEAK}",
            f"{'pass' + 'word'}={LEAK}",
            f"{'to' + 'ken'}: {LEAK}",
            f'{{"{"api" + "Key"}": "{LEAK}"}}']


@needs_node
def test_the_product_prints_why_memory_status_failed(tmp_path):
    rig = Rig(tmp_path)
    rig.write("status.json", "[]")
    rig.write("status.exit", "1")
    noise = ("[openclaw] log directory unavailable; records dropped (file=openclaw.log): "
             'Directory "/home/node/data" is writable by group or others')
    rig.write("status.stderr", "\n".join(["[secrets] memory status: degraded", noise,
                                          *credential_lines(),
                                          "memory status failed (infra): the reason"]) + "\n")
    out = rig.all()
    product = out["product"].stdout.splitlines()
    assert [x for x in product if "status-err" in x] == [
        "restore-check product status-err: [secrets] memory status: degraded",
        "restore-check product status-err: memory status failed (infra): the reason",
        "restore-check product status-err-dropped=5 reason=credential"]
    assert "restore-check product status-json: []" in product
    assert "log directory unavailable" not in out["product"].stdout
    assert not [m for m, d in out.items() if LEAK in d.stdout + d.stderr]
    assert "memory-status" in reasons(out["verdict"])


@needs_node
def test_the_product_prints_why_memory_index_failed(tmp_path):
    rig = Rig(tmp_path)
    rig.write("index.out", "\n".join([f"line {i}" for i in range(40)] + credential_lines()
                                     + ["memory index failed (infra): the reason"]) + "\n")
    rig.write("index.exit", "1")
    out = rig.all()
    product = out["product"].stdout.splitlines()
    shown = [x for x in product if x.startswith("restore-check product index-err: ")]
    # The last 30 lines, less the 5 of a credential.
    reason = "restore-check product index-err: memory index failed (infra): the reason"
    assert shown == [f"restore-check product index-err: line {i}" for i in range(16, 40)] + [reason]
    assert "restore-check product index-err-dropped=5 reason=credential" in product
    assert not [m for m, d in out.items() if LEAK in d.stdout + d.stderr]


@needs_node
def test_the_product_drops_the_values_of_the_secrets_of_its_env(tmp_path):
    rig = Rig(tmp_path)
    # Made at run time. The key has no sk- prefix: only its value drops it.
    key = "lab" + "keyvalue" + "4242xyz"
    word = "lab/pw" + "0123"
    written = word.replace("/", "%2F")
    rig.env.update(LITELLM_KEY_INFRA=key,
                   OPENCLAW_DATABASE_DSN=f"postgresql://r:{written}@h/d?application_name={MARK}")
    rig.write("status.json", "[]")
    rig.write("status.exit", "1")
    rig.write("status.stderr", "\n".join([
        f"the key is {key}", f'{{"detail": "{key}"}}', f"connect with {written} failed",
        f'{{"error": "no login for {word}"}}',
        "memory status failed (infra): the reason"]) + "\n")
    rig.write("index.out", f"indexed\nwarn {key}\n")
    out = rig.all()
    product = out["product"].stdout.splitlines()
    assert [x for x in product if "status-err" in x] == [
        "restore-check product status-err: memory status failed (infra): the reason",
        "restore-check product status-err-dropped=4 reason=credential"]
    assert "indexed" in product
    assert "restore-check product index-dropped=1 reason=credential" in product
    for value in (key, written, word):
        assert not [m for m, d in out.items() if value in d.stdout + d.stderr], value


@needs_node
def test_the_product_drops_quoted_and_spaced_credential_keys(tmp_path):
    rig = Rig(tmp_path)
    rig.write("status.json", "[]")
    rig.write("status.exit", "1")
    quoted = [f'{{"{"pass" + "word"}": "{LEAK}"}}', f'"{"to" + "ken"}":"{LEAK}"',
              f"'{'sec' + 'ret'}': '{LEAK}'", f"Received {'API' + ' Key'} = {LEAK}",
              f"{'api' + '-key'}: {LEAK}", f'{{"{"k" + "ey"}": "{LEAK}"}}',
              f"{'cred' + 'ential'}={LEAK}"]
    kept = ["the tokens: 3", "monkey: fine", "keyboard ok"]
    rig.write("status.stderr", "\n".join(quoted + kept) + "\n")
    out = rig.all()
    product = out["product"].stdout.splitlines()
    assert [x for x in product if "status-err" in x] == (
        [f"restore-check product status-err: {x}" for x in kept]
        + ["restore-check product status-err-dropped=7 reason=credential"])
    assert not [m for m, d in out.items() if LEAK in d.stdout + d.stderr]


@needs_node
def test_the_product_prints_the_head_of_a_status_that_does_not_parse(tmp_path):
    rig = Rig(tmp_path)
    rig.write("status.json", "".join(f"not json {i}\n" for i in range(25)))
    out = rig.all()
    shown = [x for x in out["product"].stdout.splitlines()
             if x.startswith("restore-check product status-json: ")]
    assert shown == [f"restore-check product status-json: not json {i}" for i in range(20)]


@needs_node
def test_a_good_product_step_prints_no_error(tmp_path):
    rig = Rig(tmp_path)
    out = rig.all()
    product = out["product"].stdout
    assert "indexed" in product.splitlines()
    assert not re.search(r"-err|status-json", product), product
    # The count of each shown file is always printed, here 0.
    counts = re.findall(r"^restore-check product (\S+)-dropped=(.*)$", product, re.MULTILINE)
    assert counts == [("index", "0"), ("status-flat", "0")], product
    assert re.search(r"^restore-check product dir-modes tmp=\S+ data=\S+$", product,
                     re.MULTILINE), product
    assert last(out["verdict"]) == "restore-check result=ok"


@needs_node
def test_the_product_keeps_the_path_of_a_config_issue(tmp_path):
    rig = Rig(tmp_path)
    rig.write("status.json", "[]")
    rig.write("status.exit", "1")
    open_dir = ('- <root>: read failed at /home/node/config/openclaw.json: Error: Directory '
                '"/home/node/data" is writable by group or others and has no sticky bit.')
    rig.write("status.stderr", "\n".join([
        "[openclaw] Reason: Invalid config at /home/node/config/openclaw.json:", open_dir,
        f"- models.providers.litellm.{'api' + 'Key'}: Invalid input: expected string",
        f"- agents.list[0].{'pass' + 'word'}: {LEAK}",
        f"- {'s' + 'k-'}{LEAK}: x",
        "- plugins.entries.memory-core.config: Unrecognized key: \"x\""]) + "\n")
    out = rig.all()
    shown = [x for x in out["product"].stdout.splitlines() if "status-err" in x]
    head = "restore-check product status-err: "
    assert shown == [head + x for x in (
        "[openclaw] Reason: Invalid config at /home/node/config/openclaw.json:",
        open_dir,
        f"- models.providers.litellm.{'api' + 'Key'}: (detail dropped)",
        f"- agents.list[0].{'pass' + 'word'}: (detail dropped)",
        '- plugins.entries.memory-core.config: Unrecognized key: "x"')] + [
        "restore-check product status-err-dropped=3 reason=credential"]
    assert not [m for m, d in out.items() if LEAK in d.stdout + d.stderr]


@needs_node
def test_the_anchors_step_makes_the_private_directories(tmp_path):
    rig = Rig(tmp_path)
    made = [tmp_path / "volumes/state/data", tmp_path / "volumes/tmp/product"]
    rig.env["PRIVATE_DIRS"] = " ".join(str(p) for p in made)
    (tmp_path / "volumes/tmp").mkdir(parents=True)
    (tmp_path / "volumes/tmp").chmod(0o777)
    out = rig.run("anchors")
    assert out.returncode == 0, out.stderr
    for path in made:
        assert path.is_dir() and (path.stat().st_mode & 0o7777) == 0o700, path
        assert f"restore-check private-dir path={path} mode=700" in out.stdout.splitlines()


@needs_node
def test_memory_status_of_another_store_or_of_nothing_fails(tmp_path):
    rig = Rig(tmp_path)
    rig.status(files=0, db_path=tmp_path / "elsewhere/openclaw-agent.sqlite")
    out = rig.all()
    assert reasons(out["verdict"]) == {"indexed-none", "store-path", "status-db-mismatch"}


@needs_node
def test_a_store_kept_in_the_copied_anchor_fails(tmp_path):
    # The silent fallback to SQLite: memory status names the same path, the
    # rows of the backup are on the cluster, but the anchor holds the store.
    rig = Rig(tmp_path)
    rig.write("keep-in-sqlite", "")
    out = rig.all()
    product = out["product"].stdout
    assert ("restore-check anchor-tables family=agent "
            "tables=memory_index_sources,openclaw_engine_anchor") in product, product
    assert "restore-check anchor-tables family=state tables=openclaw_engine_anchor" in product
    assert reasons(out["verdict"]) == {"anchor-not-bare-agent"}


# The verdict alone, on the files of the steps before it (no node).
@pytest.mark.parametrize(("change", "expected"), [
    ({}, set()),
    ({"status.flat": "files=0\nchunks=0\ndbPath=STATE\nindexError=\n"},
     {"indexed-none", "status-db-mismatch"}),
    ({"status.flat": "files=4\nchunks=9\ndbPath=/elsewhere.sqlite\nindexError=\n"},
     {"store-path"}),
    ({"status.flat": "files=4\nchunks=9\ndbPath=STATE\nindexError=no provider\n"},
     {"index-error"}),
    ({"index.exit": "1\n"}, {"memory-index"}),
    ({"status.exit": "124\n"}, {"memory-status"}),
    ({"tables": f"{STATE_SCHEMA} kv 3\n"}, {"no-tables-agent"}),
    # Not there before, there after: also a new schema.
    ({"schemas-before": f"{AGENT_SCHEMA}\n"}, {"no-schema-state", "new-namespace"}),
    ({"anchors": f"state {STATE_SCHEMA}\nagent -\n"}, {"anchor-agent", "index-not-on-database"}),
    ({"report-failed": ""}, {"no-schema-state", "no-schema-agent"}),
    ({"status.err": "Invalid engine anchor: expected exactly one identity.\n"},
     {"anchor-refused"}),
    # A copied anchor that holds more than its identity: a store in SQLite.
    ({"anchor-tables": "state openclaw_engine_anchor\n"
                       "agent memory_index_sources,openclaw_engine_anchor\n"},
     {"anchor-not-bare-agent"}),
    ({"anchor-tables": "state unreadable\nagent openclaw_engine_anchor\n"},
     {"anchor-not-bare-state"}),
    ({"anchor-tables": ""}, {"anchor-not-bare-state", "anchor-not-bare-agent"}),
])
def test_the_verdict(tmp_path, change, expected):
    rig = Rig(tmp_path)
    rig.for_verdict()
    for name, text in change.items():
        text = text.replace("dbPath=STATE", f"dbPath={rig.state / ANCHORS['agent']}")
        (rig.work / name).write_text(text)
    done = rig.run("verdict")
    if expected:
        assert done.returncode == 1
        assert reasons(done) == expected
    else:
        assert done.returncode == 0, done.stdout + done.stderr
        assert last(done) == "restore-check result=ok"


@pytest.mark.parametrize(("fake", "text", "expected"), [
    ("psql-fails", "", {"sql", "index-not-on-database"}),
    ("sources", "0\n", {"index-not-on-database"}),
    # Memory status counts 4 files, the schema of the anchor holds 3 rows.
    ("sources", "3\n", {"status-db-mismatch"}),
])
def test_the_verdict_needs_the_index_on_the_restored_cluster(tmp_path, fake, text, expected):
    rig = Rig(tmp_path)
    rig.for_verdict()
    rig.write(fake, text)
    done = rig.run("verdict")
    assert done.returncode == 1 and reasons(done) == expected
    assert MARK not in done.stdout + done.stderr


# The lab (the harness of the phase 4 lab). The real port step fills a lab
# database from a seeded state, and one memory note goes in the workspace of
# infra. Then the four steps of restore-check.sh run as in the Job: anchors
# and product in the container of the gateway image, with the real product,
# on a new state directory that holds only the anchors copied from the
# ported state; report and verdict in the container of the database image,
# with its psql. The files of $WORK go from one container to the other
# between the steps. The lab network has no model gateway: memory index gets
# its embeddings from a stub on the address of the container, which a copy
# of the config names. A second round puts a memory table in the copied
# agent anchor, a SQLite store that holds memory: its verdict must fail.
LAB_LIVE = "/home/node/data/state"
LAB_CONFIG = "/tmp/lab-config/openclaw.json"
LAB_NOTE = f"{LAB_LIVE}/workspace-infra/memory/restore-lab.md"
# Each round: the prefix of its stages, its $WORK and its state directory.
LAB_ROUNDS = [("", "/tmp/work", "/tmp/check/state"),
              ("SQLITE", "/tmp/work-sqlite", "/tmp/check-sqlite/state")]
LAB_STATE = LAB_ROUNDS[0][2]
# The key of the model gateway in the product step of the lab (the stub takes
# any): long enough that the drop of its value drops no other line.
LAB_KEY = "lab-restore-" + "check-0123456789abcdef"
EMBED_STUB = """const fs = require("node:fs");
const http = require("node:http");
const DIM = 64;
function vector(text) {
  const v = new Float32Array(DIM);
  for (let i = 0; i < text.length; i += 1) v[i % DIM] += (text.charCodeAt(i) % 97) / 97;
  v[0] += 1;
  const norm = Math.hypot(...v) || 1;
  return v.map((x) => x / norm);
}
http.createServer((req, res) => {
  let body = "";
  req.on("data", (chunk) => { body += chunk; });
  req.on("end", () => {
    fs.appendFileSync("/tmp/embed-stub.hits", req.method + " " + req.url + "\\n");
    let ask = {};
    try { ask = JSON.parse(body || "{}"); } catch { ask = {}; }
    if (req.method !== "POST" || !req.url.endsWith("/embeddings")) {
      res.writeHead(404, { "content-type": "application/json" });
      res.end(JSON.stringify({ error: { message: "lab stub: embeddings only" } }));
      return;
    }
    const input = Array.isArray(ask.input) ? ask.input : [ask.input];
    const data = input.map((text, index) => {
      const v = vector(typeof text === "string" ? text : JSON.stringify(text));
      const embedding = ask.encoding_format === "base64"
        ? Buffer.from(v.buffer).toString("base64") : Array.from(v);
      return { object: "embedding", index, embedding };
    });
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ object: "list", data, model: ask.model || "lab",
                             usage: { prompt_tokens: 1, total_tokens: 1 } }));
  });
}).listen(18080, "0.0.0.0", () => fs.writeFileSync("/tmp/embed-stub.ready", "ready\\n"));
"""
LAB_ADDRESS = ("node -e 'const all = Object.values(require(\"node:os\").networkInterfaces())"
               ".flat(); const one = all.find((i) => i.family === \"IPv4\" && !i.internal); "
               "process.stdout.write(one ? one.address : \"127.0.0.1\")'")
LAB_EDIT = ("node -e 'const fs = require(\"node:fs\"); const [path, url] = process.argv.slice(1); "
            "const c = JSON.parse(fs.readFileSync(path, \"utf8\")); "
            "c.memory.search.remote.baseUrl = url; "
            "fs.writeFileSync(path, JSON.stringify(c, null, 2))'")
STUB_START = ("rm -f /tmp/embed-stub.ready /tmp/embed-stub.hits; "
              "node /tmp/embed-stub.js < /dev/null >> /tmp/embed-stub.log 2>&1 & stub=$!; i=0; "
              "while [ ! -f /tmp/embed-stub.ready ] && [ $i -lt 100 ]; do sleep 0.1; "
              "i=$((i + 1)); done; ")
STUB_STOP = ("kill $stub; echo lab-stub-requests:; sort /tmp/embed-stub.hits 2> /dev/null "
             "| uniq -c; tail -5 /tmp/embed-stub.log")
POISON = ("node -e 'const { DatabaseSync } = require(\"node:sqlite\"); "
          "const db = new DatabaseSync(process.argv[1]); "
          "db.exec(\"CREATE TABLE memory_index_sources (path TEXT PRIMARY KEY, source TEXT)\"); "
          "db.prepare(\"INSERT INTO memory_index_sources VALUES (?, ?)\")"
          ".run(\"memory/restore-lab.md\", \"memory\"); db.close()' ")


# The layout of the check Job before PRIVATE_DIRS: the state directory, and
# the cache root of the env of memory-index under it, in a directory that is
# 0777 with no sticky bit, as the root of an emptyDir. The copied state of
# the round on the database, the same config; memory index, then status.
OPEN_ROOT = "/tmp/lab-open"
OPEN_DIR = (f"rm -rf {OPEN_ROOT}; mkdir -p {OPEN_ROOT} && chmod 0777 {OPEN_ROOT} "
            f"&& cp -R {LAB_ROUNDS[0][2]} {OPEN_ROOT}/state; "
            f"export OPENCLAW_STATE_DIR={OPEN_ROOT}/state XDG_CACHE_HOME={OPEN_ROOT}/state/.cache "
            f"OPENCLAW_CONFIG_PATH={LAB_CONFIG} LITELLM_KEY_INFRA={LAB_KEY}; "
            f"echo open-mode=$(stat -c %a {OPEN_ROOT}); "
            f"node /app/openclaw.mjs memory index --agent infra > {OPEN_ROOT}/index.out 2>&1; "
            "echo open-index-exit=$?; "
            f"node /app/openclaw.mjs memory status --agent infra --json > {OPEN_ROOT}/status.json "
            f"2> {OPEN_ROOT}/status.err; echo open-status-exit=$?; "
            f"echo open-index-out:; tail -8 {OPEN_ROOT}/index.out; "
            f"echo open-status-err:; tail -12 {OPEN_ROOT}/status.err; "
            f"echo open-status-json:; head -12 {OPEN_ROOT}/status.json")


def lab_mode(mode: str, work: str, state: str, **extra: str) -> str:
    env = {"WORK": work, "LIVE_STATE": LAB_LIVE, "OPENCLAW_STATE_DIR": state,
           "XDG_CACHE_HOME": f"{state}/.cache", **extra}
    exports = " ".join(f"{k}={v}" for k, v in env.items())
    return f"(export {exports}; mkdir -p {work} {state}; sh /tmp/restore-check.sh {mode})"


def lab_setup() -> str:
    """The script and the stub in the container, the note, the config copy."""
    put = (f"cat > /tmp/restore-check.sh <<'RESTORE_CHECK_EOF'\n{SCRIPT.read_text()}"
           "RESTORE_CHECK_EOF\n"
           f"cat > /tmp/embed-stub.js <<'EMBED_STUB_EOF'\n{EMBED_STUB}EMBED_STUB_EOF\n")
    config = LAB_CONFIG.rsplit("/", 1)[0]
    return put + lab4.stage("SETUP", (
        f"mkdir -p {LAB_LIVE}/workspace-infra/memory; "
        f"printf '# The restore lab\\n\\nThe restore test of the database indexes this "
        f"note.\\n' > {LAB_NOTE}; "
        f"ip=$({LAB_ADDRESS}); echo lab-stub-address=$ip; "
        f"mkdir -p {config}; cp -R /home/node/config/. {config}/; "
        f"{LAB_EDIT} {LAB_CONFIG} \"http://$ip:18080/v1\"; echo lab-config-exit=$?"))


def carry(source: str, target: str, work: str) -> str:
    """The files of $WORK from one container of the lab to the other."""
    tool = lab4.docker()
    listed = subprocess.run([tool, "exec", source, "ls", "-A", work], capture_output=True,
                            text=True, timeout=120, check=False)
    subprocess.run([tool, "exec", target, "mkdir", "-p", work], capture_output=True,
                   timeout=120, check=False)
    moved = []
    for name in listed.stdout.split():
        data = subprocess.run([tool, "exec", source, "cat", f"{work}/{name}"],
                              capture_output=True, timeout=120, check=False).stdout
        done = subprocess.run([tool, "exec", "-i", target, "sh", "-c", f"cat > {work}/{name}"],
                              input=data, capture_output=True, timeout=120, check=False)
        moved.append(f"{name}={done.returncode}")
    return f"{source} to {target}: {' '.join(moved)}\n"


def in_pg(lab: dict, mode: str, work: str, state: str, database: str) -> str:
    """A step of restore-check.sh in the container of the database image, as
    the steps report and verdict of the Job: its psql, the default path."""
    env = {"WORK": work, "OPENCLAW_STATE_DIR": state, "AGENT": "infra", "HOME": "/tmp",
           "OPENCLAW_DATABASE_DSN": f"postgresql://{lab4.ROLE}@/{database}?host=/tmp"}
    args = [lab4.docker(), "exec", "-i"]
    for k, v in env.items():
        args += ["-e", f"{k}={v}"]
    done = subprocess.run([*args, lab["name"], "sh", "-s", mode], input=SCRIPT.read_text(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          timeout=600, check=False)
    return done.stdout + f"{mode}-exit={done.returncode}\n"


def lab_rounds(lab: dict, database: str, side: dict):
    """The steps for on_lab_db; the steps of the database image run between
    them, while the container of the gateway image idles."""
    agent = f"{lab['name']}-{database}"  # the name on_lab_db gives its container
    memory = lab4.container("memory-index")
    yield ("port", lab4.port_step())
    yield ("the lab setup", lab_setup())
    for prefix, work, state in LAB_ROUNDS:
        label = prefix.lower() or "postgres"
        poison = (lab4.stage(prefix + "POISON", POISON + f"{state}/{ANCHORS['agent']}")
                  if prefix else "")
        yield (f"the anchors ({label})",
               lab4.stage(prefix + "ANCHORS", lab_mode("anchors", work, state)) + poison
               + lab4.stage(prefix + "COPIED", f"find {state} -type f | sort"))
        side[prefix + "CARRY"] = carry(agent, lab["name"], work)
        side[prefix + "REPORT"] = in_pg(lab, "report", work, state, database)
        side[prefix + "CARRY"] += carry(lab["name"], agent, work)
        product = lab_mode("product", work, state, OPENCLAW_CONFIG_PATH=LAB_CONFIG,
                           LITELLM_KEY_INFRA=LAB_KEY)
        yield (f"the product ({label})",
               STUB_START + lab4.stage(prefix + "PRODUCT", lab4.in_step(memory, product))
               + (lab4.stage("OPENDIR", lab4.in_step(memory, OPEN_DIR)) if not prefix else "")
               + lab4.stage(prefix + "STUB", STUB_STOP)
               + lab4.stage(prefix + "FLAT", f"cat {work}/anchors {work}/status.flat"))
        side[prefix + "CARRY"] += carry(agent, lab["name"], work)
        side[prefix + "VERDICT"] = in_pg(lab, "verdict", work, state, database)


@pytest.fixture(scope="module")
def restore_lab(request) -> dict:
    lab = request.getfixturevalue("lab_db")
    database = lab4.DATABASES["ported"]
    side: dict[str, str] = {}
    parts = lab4.on_lab_db(lab, database, lab_rounds(lab, database, side))
    parts.update(side)
    parts["SCHEMAS"] = lab4.pg_sql(lab["name"], "SELECT nspname FROM pg_namespace WHERE "
                                   "nspname LIKE 'openclaw%' ORDER BY 1", database).stdout
    for name, text in parts.items():
        if name != "seed":
            warnings.warn(f"LAB58 {name}\n{lab4.masked(lab4.cut(text))}", stacklevel=1)
    return parts


def lab_anchors(parts: dict) -> dict[str, str]:
    return dict(re.findall(r"^(state|agent) (\S+)$", parts.get("FLAT", ""), re.MULTILINE))


def lab_reasons(text: str) -> set[str]:
    found = re.search(r"^restore-check result=failed reason=(\S+)$", text, re.MULTILINE)
    return set(found[1].split(",")) if found else set()


def test_the_lab_copies_the_two_anchors_of_the_ported_state(restore_lab):
    out = restore_lab.get("ANCHORS", "")
    for family, rel in ANCHORS.items():
        assert f"restore-check anchor family={family} result=copied path={rel} " in out, out
    copied = [x for x in restore_lab.get("COPIED", "").splitlines() if x.startswith("/")]
    assert copied == sorted(f"{LAB_STATE}/{rel}" for rel in ANCHORS.values()), copied


def test_the_lab_finds_the_store_of_each_anchor_and_no_new_store(restore_lab):
    schemas = restore_lab.get("SCHEMAS", "").split()
    anchors = lab_anchors(restore_lab)
    assert set(anchors) == {"state", "agent"}, restore_lab.get("FLAT")
    for schema in anchors.values():
        kind = schema.rsplit("_", 1)[0]
        assert [s for s in schemas if s.rsplit("_", 1)[0] == kind] == [schema], schemas


def test_the_lab_product_opens_the_stores_of_the_copied_anchors(restore_lab):
    out = restore_lab.get("PRODUCT", "")
    assert not re.search(REFUSALS, out), lab4.cut(out)
    assert "memory-status-exit=0" in out, lab4.cut(out)
    flat = dict(re.findall(r"^(\w+)=(.*)$", restore_lab.get("FLAT", ""), re.MULTILINE))
    assert flat.get("dbPath") == f"{LAB_STATE}/{ANCHORS['agent']}", flat


def test_the_lab_restore_check_passes_on_the_database(restore_lab):
    verdict, product = restore_lab.get("VERDICT", ""), restore_lab.get("PRODUCT", "")
    context = "\n".join([lab4.cut(verdict), lab4.cut(product), restore_lab.get("STUB", "")])
    assert "restore-check result=ok" in verdict.splitlines(), context
    memory = re.search(r"^restore-check memory files=(\d+) .* index-sources=(\d+)$", verdict,
                       re.MULTILINE)
    assert memory and int(memory[1]) >= 1 and memory[1] == memory[2], context
    for family in ANCHORS:
        assert (f"restore-check anchor-tables family={family} tables=openclaw_engine_anchor"
                in product), context
    assert "restore-check memory index-sources-before=" in restore_lab.get("REPORT", "")
    assert not [name for name, text in restore_lab.items() if LAB_KEY in text]


def test_the_lab_fails_a_copied_anchor_that_holds_a_memory_store(restore_lab):
    verdict = restore_lab.get("SQLITEVERDICT", "")
    assert "anchor-not-bare-agent" in lab_reasons(verdict), lab4.cut(verdict)
    assert "verdict-exit=1" in verdict, lab4.cut(verdict)
    # The product refuses the anchor (open.ts: cannot switch engines), and
    # the product step prints why.
    assert "anchor-refused" in lab_reasons(verdict), lab4.cut(verdict)
    product = restore_lab.get("SQLITEPRODUCT", "")
    assert re.search(r"^restore-check product index-err: .*cannot switch engines", product,
                     re.MULTILINE), lab4.cut(product)


def test_the_lab_memory_status_refuses_an_open_parent_of_its_state(restore_lab):
    # The failure of the live run of 2026-12-19, on the image of the gateway:
    # the same config passes on the private layout (above) and fails here.
    out = restore_lab.get("OPENDIR", "")
    assert "open-mode=777" in out.splitlines(), lab4.cut(out)
    assert "open-status-exit=0" not in out.splitlines(), lab4.cut(out)
    assert f'Directory "{OPEN_ROOT}" is writable by group or others and has no sticky bit' in out, (
        lab4.cut(out))
    assert LAB_KEY not in out
