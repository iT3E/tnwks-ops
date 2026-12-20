"""The lock lab of phase 4: recover-lock on a seeded SQLite state
(test_infra_native_browser.py has the rails, infra_native_browser_lab.py
the helpers).
"""

import re
import shlex
import warnings

import pytest
from infra_native_browser_lab import (
    KEYS,
    LOCK,
    container,
    on_seeded_state,
    reply,
    section,
)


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
             if re.match(r"seed-|port-exit=|gateway-exit=", line)]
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


def test_the_recover_lock_step_of_infra_reads_the_port_key_on_sqlite_state(lock_lab):
    assert "recover-lock config=port" in lock_lab["step"], lock_lab["step"]
    assert "step-exit=0" in lock_lab["step"], lock_lab["step"]
    # A reply that succeeds has no ok field: present, holders, confirmation.
    got = reply(lock_lab["port"])
    assert "present" in got and "error" not in got, lock_lab["port"]


def test_the_product_refuses_the_gateway_key_on_sqlite_state(lock_lab):
    # A pin: if an upgrade of the product lifts the refusal, this test says so.
    got = reply(lock_lab["gateway"])
    assert got.get("ok") is False, lock_lab["gateway"]
    assert "requires its original anchor" in str(got.get("error")), lock_lab["gateway"]
