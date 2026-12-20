"""The crash lab of phase 4: a stop between the families, then recover-lock
and the resume of the port (infra_native_browser_lab.py has the helpers).
"""

import shlex

import pytest
from infra_native_browser_lab import (
    DATABASES,
    KEYS,
    LAB_CLI,
    LOCK,
    MANIFEST_PATH,
    MARKS,
    PENDING,
    PORT_OK,
    as_doctor,
    as_port,
    container,
    cut,
    database_lab,
    in_step,
    manifest,
    on_lab_db,
    report,
    section,
    stage,
)


@pytest.fixture(scope="module")
def lab_db():
    yield from database_lab()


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
