"""The port lab of phase 4: the port of state and agent to the lab
database, the steps after it, and the backup and restore of its anchors
(infra_native_browser_lab.py has the helpers).
"""

import re
import shlex

import pytest
from infra_native_browser_lab import (
    DATABASES,
    DOCTOR_REFUSALS,
    GATEWAY_KEY_ONLY,
    LIVE_ANCHORS,
    LOCK,
    MARKS,
    PORT_MARKS,
    PORT_OK,
    anchors_out,
    as_doctor,
    backup_day_step,
    check,
    container,
    cut,
    database_lab,
    in_step,
    manifest,
    on_lab_db,
    port_step,
    report,
    section,
    stage,
)


@pytest.fixture(scope="module")
def lab_db():
    yield from database_lab()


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
