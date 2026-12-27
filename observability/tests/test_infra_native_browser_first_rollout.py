"""The first rollout lab of phase 4: the policy check makes no table, and
the port ports (infra_native_browser_lab.py has the helpers).
"""

import pytest
from infra_native_browser_lab import (
    DATABASES,
    MARKS,
    PORT_OK,
    cut,
    database_lab,
    manifest,
    on_lab_db,
    port_step,
    rendered_check,
    report,
    stage,
)


@pytest.fixture(scope="module")
def lab_db():
    yield from database_lab()


@pytest.fixture(scope="module")
def first_rollout(lab_db) -> dict:
    # The first rollout: the rendered policy-check (the port key), then port.
    check_first = stage("CHECKPOLICY", rendered_check())
    steps = [("policy-check", check_first),
             ("port", port_step() + MARKS + manifest("MANIFEST"))]
    parts = on_lab_db(lab_db, DATABASES["first"], steps)
    report("first", parts)
    return parts


def test_the_first_rollout_policy_check_makes_no_table_and_port_ports(first_rollout):
    # R17 point 10 as amended: on a fresh database the rendered policy-check
    # (the port key) makes no table, and port then ports both families.
    check_out, out = first_rollout.get("CHECKPOLICY", ""), first_rollout.get("PORT", "")
    counts = first_rollout.get("tables", "").splitlines()
    assert "script-exit=0" in check_out, cut(check_out)
    assert "after policy-check: 0" in counts, counts
    assert PORT_OK in out, cut(out)
    # OpenClaw 2026.12.21: 151 before it, and agent schema 48 adds the tables
    # trajectory_archive_runs and trajectory_archive_state.
    assert "after port: 154" in counts, counts
