"""The anchors of the database in the daily backup (effort 0017, finding a of
task 5.8).

On PostgreSQL the state keeps one small SQLite file for each store, its
anchor (state/openclaw.sqlite, agents/<agent>/agent/openclaw-agent.sqlite),
which names the schema of the store. The restore test of task 5.8 passed with
the live anchors; a real restore takes them from the daily archive. On a
gateway that sets PORTED, daily-backup.sh checks after each archive that it
holds each store of the state, an anchor of PostgreSQL with a schema once the
mark PORTED is there, and copies the marks of the port beside it. A fake node
stands in for the product: it writes an archive in the layout of the product
(<root>/payload/posix/<absolute path>, OpenClaw 2026.12.14) and reads the
engine of a store file as the node:sqlite code of the script does. The lab of
phase 4 (test_infra_native_browser_port.py) runs the real backup and the real
node:sqlite on the ported lab database.
"""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SCRIPT = AGENTS / "shared/scripts/daily-backup.sh"
RUNBOOK = ROOT / "docs/apps/agent-platform-runbook.md"

STATE = "state/openclaw.sqlite"
AGENT = "agents/infra/agent/openclaw-agent.sqlite"
# The store of an agent that is not in the config (BACKUP_AGENTS).
OLD = "agents/old/agent/openclaw-agent.sqlite"
SCHEMAS = {STATE: "openclaw_state_0123abcd", AGENT: "openclaw_agent_4567ef01"}
PORTED_TEXT = "2026-12-17T05:20:00Z ported state agent back=ok\n"
PROGRESS_TEXT = "state\nagent\n"

FAKE_NODE = """#!/usr/bin/env python3
import os, shutil, sqlite3, sys
args = sys.argv[1:]
if args[:1] == ["-e"]:
    line = "engine=unreadable"
    try:
        db = sqlite3.connect(args[2])
        table = db.execute("SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?",
                           ("table", "openclaw_engine_anchor")).fetchone()
        if not table:
            line = "engine=sqlite"
        else:
            rows = db.execute("SELECT engine, schema FROM openclaw_engine_anchor").fetchall()
            line = (f"engine={rows[0][0]} schema={rows[0][1]}" if len(rows) == 1
                    else f"engine=unknown rows={len(rows)}")
        db.close()
    except Exception:
        pass
    print(line)
    sys.exit(0)
if "backup" in args and "--output" in args:
    with open(os.environ["FAKE_CALLS"], "a") as calls:
        calls.write("create\\n")
    shutil.copyfile(os.environ["FAKE_ARCHIVE"], args[args.index("--output") + 1])
    sys.exit(0)
sys.exit(9)
"""


def anchor(path: Path, schema: str) -> None:
    # As the port writes it (src/infra/database-engine/port-command.worker.ts).
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE openclaw_engine_anchor (store_id TEXT NOT NULL, engine TEXT "
               "NOT NULL CHECK (engine = 'postgres'), schema TEXT NOT NULL)")
    db.execute("INSERT INTO openclaw_engine_anchor VALUES ('store', 'postgres', ?)", (schema,))
    db.commit()
    db.close()


def own_store(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE memory_index_sources (path TEXT)")
    db.commit()
    db.close()


def make(tmp_path: Path, archived=(STATE, AGENT), kind: str = "anchor", marks: bool = True,
         ported: bool = True, agents: str = "infra", leftover: bool = False) -> tuple[dict, Path]:
    """A state with live anchors, the marks of the port, the archive that the fake
    product writes, and the env of the backup container of infra."""
    data = tmp_path / "data"
    state = data / "state"
    for rel in (STATE, AGENT):
        anchor(state / rel, SCHEMAS[rel])
    if leftover:
        own_store(state / OLD)
    if marks:
        (data / ".tnwks-database-ported").write_text(PORTED_TEXT)
        (data / ".tnwks-database-port").write_text(PROGRESS_TEXT)
    workspace = state / "workspace-infra"
    workspace.mkdir()
    (workspace / "AGENTS.md").write_text("lab\n")
    src = tmp_path / "src"
    root = "2026-12-20T02-00-00.000Z-openclaw-backup"
    fixture = tmp_path / "fixture.tar.gz"
    with tarfile.open(fixture, "w:gz") as tar:
        (src / "manifest.json").parent.mkdir(parents=True)
        (src / "manifest.json").write_text("{}\n")
        tar.add(src / "manifest.json", arcname=f"{root}/manifest.json")
        for rel in archived:
            f = src / rel
            if rel == OLD:
                own_store(f)
            elif kind == "anchor" or rel == STATE:
                anchor(f, SCHEMAS[rel])
            elif kind == "sqlite":
                own_store(f)
            else:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"not a database")
            payload = f"{root}/payload/posix{state}/{rel}"
            tar.add(f, arcname=payload)
            # The export of the store beside it is not a store of the state.
            tar.add(f, arcname=f"{payload}.postgres/anchor.sqlite")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    node = bin_dir / "node"
    node.write_text(FAKE_NODE)
    node.chmod(0o755)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "OPENCLAW_STATE_DIR": str(state),
           "BACKUP_ARCHIVES": str(tmp_path / "archives"), "TMPDIR": str(scratch),
           "FAKE_ARCHIVE": str(fixture), "FAKE_CALLS": str(tmp_path / "calls"),
           "BACKUP_NO_WORKSPACE": "1",
           "INSTRUCTION_WORKSPACES": str(workspace)}
    if ported:
        env |= {"BACKUP_AGENTS": agents, "PORTED": str(data / ".tnwks-database-ported"),
                "PROGRESS": str(data / ".tnwks-database-port")}
    return env, tmp_path / "archives/daily"


def run(*args, env, timeout=60):
    return subprocess.run(["sh", str(SCRIPT), *args], env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=timeout, check=False)


def today_archive(daily: Path) -> list[Path]:
    return sorted(daily.glob("openclaw-backup-????-??-??.tar.gz"))


def unchecked(daily: Path) -> list[str]:
    return sorted(p.name for p in daily.glob("openclaw-backup-????-??-??.unchecked.tar.gz"))


def test_the_backup_of_the_day_checks_and_logs_the_anchors_and_keeps_the_marks(tmp_path):
    env, daily = make(tmp_path)
    result = run("--backup-day", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    for rel in (STATE, AGENT):
        size = (tmp_path / "src" / rel).stat().st_size
        assert (f"daily-backup anchor={rel} bytes={size} engine=postgres "
                f"schema={SCHEMAS[rel]}") in lines, result.stdout
    assert "daily-backup anchors result=ok stores=2 ported=yes" in lines, result.stdout
    (archive,) = today_archive(daily)
    marks = archive.with_name(archive.name.replace(".tar.gz", ".marks.tar"))
    assert (f"daily-backup marks=.tnwks-database-ported,.tnwks-database-port "
            f"file={marks.name}") in lines, result.stdout
    ok = [i for i, x in enumerate(lines) if x.startswith("daily-backup result=ok day=")]
    check = lines.index("daily-backup anchors result=ok stores=2 ported=yes")
    assert ok and ok[0] > check, result.stdout
    with tarfile.open(marks) as tar:
        assert sorted(tar.getnames()) == [".tnwks-database-port", ".tnwks-database-ported"]
        assert tar.extractfile(".tnwks-database-ported").read().decode() == PORTED_TEXT
        assert tar.extractfile(".tnwks-database-port").read().decode() == PROGRESS_TEXT
    assert "instruction-check result=first files=1" in lines, result.stdout
    # The check leaves nothing in the scratch, and no side file in the state.
    assert list((tmp_path / "scratch").iterdir()) == []
    assert sorted(p.name for p in (tmp_path / "data/state/state").iterdir()) == ["openclaw.sqlite"]


def test_a_missing_anchor_fails_the_day_and_keeps_the_archive_unchecked(tmp_path):
    env, daily = make(tmp_path, archived=(STATE,))
    result = run("--backup-day", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    out = result.stdout
    assert f"daily-backup anchor={AGENT} result=missing" in out, out
    assert f"daily-backup anchors result=failed reason=missing-{AGENT}" in out, out
    (kept,) = unchecked(daily)
    assert re.search(rf"^daily-backup result=failed day=\S+ reason=anchors kept={re.escape(kept)}$",
                     out, re.MULTILINE), out
    assert "daily-backup result=ok" not in out, out
    assert sorted(p.name for p in daily.iterdir()) == [kept]
    # The list of the instruction files still runs on that day.
    assert "instruction-check result=first files=1" in out, out


@pytest.mark.parametrize(("kind", "engine"), [("sqlite", "engine=sqlite"),
                                              ("garbage", "engine=unreadable")])
def test_after_the_port_a_store_that_is_not_an_anchor_fails_the_day(tmp_path, kind, engine):
    # A restore of such an archive brings back a SQLite store, not the
    # anchor of the database: the silent fallback of the review of 3156.
    env, daily = make(tmp_path, kind=kind)
    result = run("--backup-day", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    out = result.stdout
    assert re.search(rf"^daily-backup anchor={re.escape(AGENT)} bytes=\d+ {engine}$", out,
                     re.MULTILINE), out
    assert f"daily-backup anchors result=failed reason=not-postgres-{AGENT}" in out, out
    assert sorted(p.name for p in daily.iterdir()) == unchecked(daily) and len(unchecked(daily)) == 1


def test_before_the_port_the_check_only_finds_each_store(tmp_path):
    # PORTED set, the mark not there yet (or after the way back): the stores
    # are SQLite stores of any size, so the check reads only the list.
    env, daily = make(tmp_path, marks=False)
    result = run("--backup-day", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert f"daily-backup anchor={STATE} in-archive=yes" in lines, result.stdout
    assert f"daily-backup anchor={AGENT} in-archive=yes" in lines, result.stdout
    assert "daily-backup anchors result=ok stores=2 ported=no" in lines, result.stdout
    assert "daily-backup marks=none" in lines, result.stdout
    assert [p.name for p in daily.iterdir()] == [today_archive(daily)[0].name]


def test_without_ported_the_day_is_as_before(tmp_path):
    # A gateway that does not set PORTED: no check, no marks.
    env, daily = make(tmp_path, archived=(STATE,), ported=False)
    result = run("--backup-day", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "anchor" not in result.stdout and "marks" not in result.stdout, result.stdout
    assert re.search(r"^daily-backup result=ok day=", result.stdout, re.MULTILINE)
    assert [p.name for p in daily.iterdir()] == [today_archive(daily)[0].name]


def test_the_marks_go_with_their_archive(tmp_path):
    env, daily = make(tmp_path)
    daily.mkdir(parents=True)
    for day in ("2026-01-01", "2026-01-02"):
        (daily / f"openclaw-backup-{day}.tar.gz").write_text("old\n")
        (daily / f"openclaw-backup-{day}.marks.tar").write_text("old\n")
    # An unchecked archive does not count with the checked ones.
    (daily / "openclaw-backup-2026-01-02.unchecked.tar.gz").write_text("old\n")
    result = run("--backup-day", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "daily-backup removed=openclaw-backup-2026-01-01.tar.gz" in result.stdout
    names = sorted(p.name for p in daily.iterdir())
    assert "openclaw-backup-2026-01-01.marks.tar" not in names, names
    assert "openclaw-backup-2026-01-02.marks.tar" in names, names
    assert "openclaw-backup-2026-01-02.unchecked.tar.gz" in names, names
    assert len(names) == 5, names


def test_the_restore_step_takes_the_anchors_and_the_marks_out(tmp_path):
    env, daily = make(tmp_path)
    assert run("--backup-day", env=env).returncode == 0
    (archive,) = today_archive(daily)
    live = {rel: (tmp_path / "data/state" / rel).read_bytes() for rel in (STATE, AGENT)}
    target = tmp_path / "data/anchors-lab"
    result = run("--anchor-restore", str(archive), str(target), env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    for rel in (STATE, AGENT):
        assert (target / rel).read_bytes() == (tmp_path / "src" / rel).read_bytes()
        assert any(x.startswith(f"anchor-restore anchor={rel} ")
                   and x.endswith(f"engine=postgres schema={SCHEMAS[rel]}") for x in lines), lines
    assert (target / "marks/.tnwks-database-ported").read_text() == PORTED_TEXT
    assert (target / "marks/.tnwks-database-port").read_text() == PROGRESS_TEXT
    assert "anchor-restore marks=.tnwks-database-port,.tnwks-database-ported" in lines, lines
    assert lines[-1] == f"anchor-restore result=ok dir={target}", lines
    assert sorted(p.name for p in target.iterdir()) == ["agents", "marks", "state"]
    # It never writes the state.
    assert {rel: (tmp_path / "data/state" / rel).read_bytes() for rel in live} == live
    # A second run into the same directory changes nothing.
    again = run("--anchor-restore", str(archive), str(target), env=env)
    assert again.returncode == 1
    assert "anchor-restore result=failed reason=target" in again.stdout


def test_the_restore_step_fails_on_an_archive_without_stores(tmp_path):
    env, _ = make(tmp_path, archived=())
    empty = tmp_path / "empty.tar.gz"
    shutil.copyfile(env["FAKE_ARCHIVE"], empty)
    result = run("--anchor-restore", str(empty), str(tmp_path / "out"), env=env)
    assert result.returncode == 1
    assert "anchor-restore result=failed reason=no-store" in result.stdout


def test_the_engine_of_a_live_anchor_is_read_from_a_copy(tmp_path):
    env, _ = make(tmp_path)
    live = tmp_path / "data/state" / AGENT
    result = run("--anchor-engine", str(live), env=env)
    assert result.stdout == f"engine=postgres schema={SCHEMAS[AGENT]}\n", result
    assert sorted(p.name for p in live.parent.iterdir()) == [live.name]


def node_with_sqlite() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    probe = subprocess.run([node, "-e", "require('node:sqlite')"], capture_output=True,
                           timeout=30, check=False)
    return probe.returncode == 0


@pytest.mark.skipif(not node_with_sqlite(), reason="no node with node:sqlite here; the lab of "
                    "phase 4 runs it in the agent image")
def test_the_node_code_of_the_script_reads_an_anchor_and_a_store(tmp_path):
    env = {"PATH": os.environ["PATH"], "TMPDIR": str(tmp_path)}
    anchor(tmp_path / "a/openclaw.sqlite", "openclaw_state_0123abcd")
    own_store(tmp_path / "b/openclaw.sqlite")
    (tmp_path / "c").mkdir()
    (tmp_path / "c/openclaw.sqlite").write_bytes(b"not a database")
    assert run("--anchor-engine", str(tmp_path / "a/openclaw.sqlite"), env=env).stdout == (
        "engine=postgres schema=openclaw_state_0123abcd\n")
    assert run("--anchor-engine", str(tmp_path / "b/openclaw.sqlite"),
               env=env).stdout == "engine=sqlite\n"
    assert run("--anchor-engine", str(tmp_path / "c/openclaw.sqlite"),
               env=env).stdout == "engine=unreadable\n"


def backup_container(agent: str) -> dict | None:
    for doc in yaml.safe_load_all((AGENTS / agent / "agent/app/deployment.yaml").read_text()):
        if doc and doc.get("kind") == "Deployment":
            spec = doc["spec"]["template"]["spec"]
            for c in spec["containers"]:
                if c["name"] == "backup":
                    return {"backup": c, "pod": spec}
    return None


def gateways() -> list[str]:
    return sorted(p.parents[2].name for p in AGENTS.glob("*/agent/app/deployment.yaml")
                  if backup_container(p.parents[2].name))


def test_infra_checks_the_anchors_with_the_marks_of_its_port_step():
    found = backup_container("infra")
    port = next(c for c in found["pod"]["initContainers"] if c["name"] == "port")
    marks = {e["name"]: e["value"] for e in port["env"] if e["name"] in ("PORTED", "PROGRESS")}
    assert marks == {"PORTED": "/home/node/data/.tnwks-database-ported",
                     "PROGRESS": "/home/node/data/.tnwks-database-port"}
    last = found["backup"]["command"][2].strip().splitlines()[-1]
    assert (f"BACKUP_AGENTS=infra PORTED={marks['PORTED']} PROGRESS={marks['PROGRESS']} "
            "BACKUP_NO_WORKSPACE=1") in last
    # The stores that the check needs are those of the agents of the config,
    # the agents whose stores the product archives (listAgentIds,
    # src/commands/backup-shared.ts:574 at OpenClaw 2026.12.14).
    config = json.loads((AGENTS / "infra/agent/config/openclaw.json").read_text())
    agents = re.search(r"BACKUP_AGENTS=('[^']*'|\S+)", last)[1].strip("'").split()
    assert agents == sorted(config["agents"]["entries"]), agents
    env = {e["name"]: e.get("value") for e in found["backup"]["env"]}
    assert env["OPENCLAW_STATE_DIR"] == "/home/node/data/state"


def test_a_gateway_sets_the_marks_only_with_a_port_step():
    # infra since phase 4, household since phase 6
    # (test_household_database_port.py pins its line).
    assert {"infra", "household"} <= set(gateways()), gateways()
    for agent in gateways():
        found = backup_container(agent)
        ported = any(c["name"] == "port" for c in found["pod"]["initContainers"])
        command = " ".join(found["backup"]["command"])
        assert ("PORTED=" in command) == ported, agent
        assert ("BACKUP_AGENTS=" in command) == ported, agent
        assert not {"PORTED", "PROGRESS"} & {e["name"] for e in found["backup"].get("env", [])}, agent


def test_the_runbook_has_the_lines_and_the_restore_step():
    text = RUNBOOK.read_text()
    assert "daily-backup anchors result=ok stores=2 ported=yes" in text
    assert "--anchor-restore" in text and "--anchor-engine" in text
    assert "### The anchors of the database in the daily backup (effort 0017)" in text


def test_the_start_after_a_failed_check_does_not_make_the_day_again(tmp_path):
    # Review of 3196 (S1): the export of the database is as large as the
    # database, so a check that fails each time must not make the backup again
    # at each start of the container.
    env, daily = make(tmp_path, archived=(STATE,))
    calls = tmp_path / "calls"
    first = run("--backup-day", env=env)
    assert first.returncode == 1, first.stdout + first.stderr
    assert calls.read_text() == "create\n"
    (kept,) = unchecked(daily)
    day = kept.removeprefix("openclaw-backup-").removesuffix(".unchecked.tar.gz")
    again = run("--backup-day", env=env)
    assert again.returncode == 0, again.stdout + again.stderr
    assert calls.read_text() == "create\n"
    assert again.stdout == f"daily-backup result=skipped day={day} reason=unchecked file={kept}\n"
    assert unchecked(daily) == [kept]


def test_the_last_two_unchecked_archives_stay_and_no_checked_one_goes(tmp_path):
    env, daily = make(tmp_path, archived=(STATE,))
    daily.mkdir(parents=True)
    for day in ("2026-01-01", "2026-01-02"):
        (daily / f"openclaw-backup-{day}.unchecked.tar.gz").write_text("old\n")
    (daily / "openclaw-backup-2026-01-03.tar.gz").write_text("good\n")
    result = run("--backup-day", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "daily-backup removed=openclaw-backup-2026-01-01.unchecked.tar.gz" in result.stdout
    names = unchecked(daily)
    assert len(names) == 2 and names[0] == "openclaw-backup-2026-01-02.unchecked.tar.gz", names
    assert (daily / "openclaw-backup-2026-01-03.tar.gz").read_text() == "good\n"


def test_an_agent_store_that_left_the_config_is_a_line_not_a_failure(tmp_path):
    # Review of 3196 (S1b): the product archives the stores of the agents of
    # the config only, so a store of another agent on the volume is not in the
    # archive.
    env, _ = make(tmp_path, leftover=True)
    result = run("--backup-day", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert f"daily-backup anchor={OLD} result=leftover" in lines, lines
    assert "daily-backup anchors result=ok stores=2 ported=yes" in lines, lines


def test_a_store_of_another_agent_in_the_archive_is_logged_not_checked(tmp_path):
    env, _ = make(tmp_path, archived=(STATE, AGENT, OLD))
    result = run("--backup-day", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(rf"^daily-backup anchor={re.escape(OLD)} bytes=\d+ engine=sqlite extra=yes$",
                     result.stdout, re.MULTILINE), result.stdout
    assert "daily-backup anchors result=ok stores=2 ported=yes" in result.stdout


@pytest.mark.parametrize(("agents", "reason"), [("", "no-agents"), ("../x", "bad-agent")])
def test_the_check_needs_a_list_of_agents(tmp_path, agents, reason):
    env, daily = make(tmp_path, agents=agents)
    result = run("--backup-day", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"daily-backup anchors result=failed reason={reason}" in result.stdout
    assert len(unchecked(daily)) == 1
