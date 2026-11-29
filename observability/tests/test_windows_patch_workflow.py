"""The gates of .github/workflows/windows-patch.yaml (Design Doc 0008 of the CoE,
section 4.1.4, Appendix F, and threats 1, 2 and 11 of section 7).

Each mode that changes a host waits for the owner in the environment of that
host, in a job of its own outside the concurrency group. Only the job after
the gate runs on the host in the group of the host runs of ansible-hosts.yaml.
The plan and the check never change a host past the plan file, and never
wait in the group.

The workflow file lands as a step of the owner (the session token can not
push a workflow), so until it is on the branch the tests of the file skip,
and the tests of the inventory still run.
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/windows-patch.yaml"
HOSTS_WORKFLOW = ROOT / ".github/workflows/ansible-hosts.yaml"
INVENTORY = ROOT / "infrastructure/ansible/inventory"
PLAYBOOK = ROOT / "infrastructure/ansible/playbooks/windows-patch.yml"


def workflow():
    if not WORKFLOW.is_file():
        pytest.skip("the workflow file is not on this branch yet (an owner step)")
    return yaml.safe_load(WORKFLOW.read_text())


def on(doc):
    # PyYAML reads the key `on` as True.
    return doc.get("on", doc.get(True))


def jobs():
    return workflow()["jobs"]


def host_keys():
    keys = {}
    for path in sorted((INVENTORY / "group_vars").glob("site_*.yml")):
        key = (yaml.safe_load(path.read_text()) or {}).get("windows_patch_host_key")
        if key:
            keys[key] = path.stem
    return keys


def test_each_host_key_has_one_site_group_and_one_rule_file():
    keys = host_keys()
    assert keys == {"site1": "site_wsl", "site2": "site_wsl02"}
    rules = {path.stem for path in (INVENTORY / "patch-rules").glob("*.yml")}
    assert rules == set(keys)


def test_it_starts_by_hand_only():
    triggers = on(workflow())
    assert set(triggers) == {"workflow_dispatch"}
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["mode"]["options"] == ["check", "arm", "cancel", "restore"]
    assert inputs["mode"]["default"] == "check"
    assert set(inputs["host"]["options"]) == set(host_keys())
    assert workflow()["permissions"] == {}


def test_the_gate_is_the_environment_of_the_host_outside_the_group():
    gate = jobs()["gate"]
    assert gate["environment"] == {"name": "patch-${{ inputs.host }}"}
    assert "concurrency" not in gate
    # A hosted runner: the wait holds no runner of a site.
    assert gate["runs-on"] == "ubuntu-26.04"
    assert set(gate["permissions"]) == {"actions"}
    # It waits for each mode that changes a host.
    assert "inputs.mode != 'check'" in gate["if"]
    assert "needs.plan.result == 'success'" in gate["if"]
    # The approval is the owner's, read from the run.
    run = "\n".join(step.get("run", "") for step in gate["steps"])
    assert "actions/runs/$RUN_ID/approvals" in run
    assert '[ "$approver" = "$OWNER" ]' in run


def test_no_other_job_has_an_environment():
    for name, job in jobs().items():
        if name != "gate":
            assert "environment" not in job, name


def test_each_mode_that_changes_a_host_runs_after_the_gate_in_the_group_of_the_host_runs():
    apply = jobs()["apply"]
    assert "gate" in apply["needs"]
    assert "needs.gate.result == 'success'" in apply["if"]
    for mode in ("arm", "cancel", "restore"):
        assert f"inputs.mode == '{mode}'" in apply["if"]
    assert apply["env"]["MODE"] == "${{ inputs.mode }}"
    hosts = yaml.safe_load(HOSTS_WORKFLOW.read_text())["jobs"]["run"]["concurrency"]
    assert hosts["group"] == "ansible-hosts-${{ matrix.site.name }}"
    assert apply["concurrency"] == {"group": "ansible-hosts-${{ needs.resolve.outputs.site }}",
                                    "cancel-in-progress": False}
    assert apply["runs-on"] == "${{ needs.resolve.outputs.runner }}"


def test_the_plan_and_the_check_wait_for_nobody_and_hold_no_group():
    for name, mode in (("plan", "plan"), ("check", "check")):
        job = jobs()[name]
        assert job["env"]["MODE"] == mode, name
        assert "concurrency" not in job, name
        assert job["needs"] == "resolve", name
    assert jobs()["plan"]["if"] == "inputs.mode == 'arm'"
    assert jobs()["check"]["if"] == "inputs.mode == 'check'"


def test_the_jobs_on_a_host_run_the_same_steps():
    plan, apply, check = (jobs()[name]["steps"] for name in ("plan", "apply", "check"))
    assert plan == apply == check
    (play,) = [step for step in plan if step.get("id") == "play"]
    assert "playbooks/windows-patch.yml" in play["run"]
    assert '--limit "$SITE:&windows_hosts"' in play["run"]
    # The vars are one JSON document; no input lands in a key=value.
    assert '-e "$vars"' in play["run"]
    assert not re.search(r"-e \"windows_patch_\w+=", play["run"])


def test_the_resolve_job_checks_the_environment_before_any_gate():
    resolve = jobs()["resolve"]
    (step,) = [s for s in resolve["steps"] if s.get("name") == "The environment of the host"]
    assert step["if"] == "inputs.mode != 'check'"
    for need in (".can_admins_bypass == false", ".deployment_branch_policy.protected_branches == true",
                 '"required_reviewers"', "[$owner]"):
        assert need in step["run"], need
    run = "\n".join(s.get("run", "") for s in resolve["steps"])
    assert '[ "$REF" = refs/heads/main ]' in run


def test_no_input_is_expanded_in_a_script():
    """Inputs reach a shell as env vars only (zizmor's template-injection)."""
    for name, job in jobs().items():
        for step in job.get("steps", []):
            assert "${{" not in step.get("run", ""), (name, step.get("name"))


def test_the_public_summary_comes_from_the_play_only():
    """The step summary gets summary.md of the play (KB numbers, counts, the
    digest), the host key, the mode and the exit code; the log is encrypted."""
    (report,) = [s for s in jobs()["plan"]["steps"] if s.get("id") == "report"]
    lines = [line for line in report["run"].splitlines() if "GITHUB_STEP_SUMMARY" in line]
    assert lines and all(('summary.md' in line) or ("$MODE" in line and "$HOST" in line) or ("$RC" in line)
                         for line in lines), lines
    assert 'age -r "$LOG_RECIPIENT"' in report["run"]


def test_the_playbook_names_the_modes_of_the_workflow():
    play = yaml.safe_load(PLAYBOOK.read_text())[0]
    (assertion,) = [t for t in play["tasks"] if t["name"] == "One host, a known mode, and a private output directory"]
    assert "windows_patch_mode in ['plan', 'arm', 'cancel', 'restore', 'check']" in assertion["ansible.builtin.assert"]["that"]
    blocks = {t["name"] for t in play["tasks"] if "block" in t}
    assert blocks == {"Plan", "Arm", "Cancel", "Restore", "Check"}


def _tasks(tasks):
    for task in tasks:
        yield task
        for key in ("block", "rescue", "always"):
            yield from _tasks(task.get(key, []))


def test_cancel_and_restore_are_the_entry_points_of_the_role():
    """The cancel and the restore are the role's (tasks_from cancel.yml and
    restore.yml): the play runs no executor over SSH and removes no request
    itself."""
    play = yaml.safe_load(PLAYBOOK.read_text())[0]
    blocks = {t["name"]: t for t in play["tasks"] if "block" in t}
    for name, tasks_from in (("Cancel", "cancel.yml"), ("Restore", "restore.yml")):
        includes = [t["ansible.builtin.include_role"] for t in _tasks(blocks[name]["block"])
                    if "ansible.builtin.include_role" in t]
        assert includes == [{"name": "windows_patch", "tasks_from": tasks_from}], name
    (arm,) = [t["ansible.builtin.include_role"] for t in _tasks(blocks["Arm"]["block"])
              if "ansible.builtin.include_role" in t]
    assert arm == {"name": "windows_patch"}
    text = PLAYBOOK.read_text()
    assert "Invoke-" not in text and "-Mode Restore" not in text
    assert "Remove-Item -LiteralPath $request" not in text


def test_no_play_var_overrides_a_default_of_the_role():
    """Play vars and registered names win over role defaults, so a shared name
    would change the role that the play includes."""
    play = yaml.safe_load(PLAYBOOK.read_text())[0]
    mine = set(play["vars"]) | {t["register"] for t in _tasks(play["tasks"]) if "register" in t}
    assert all(name.startswith("windows_patch_play_") or not name.startswith("windows_patch_")
               or name in {"windows_patch_rules", "windows_patch_rule", "windows_patch_dry_run",
                           "windows_patch_clock", "windows_patch_files", "windows_patch_after_done"}
               for name in mine), sorted(mine)
    defaults = INVENTORY.parent / "roles/windows_patch/defaults/main.yml"
    if defaults.is_file():
        role = set(yaml.safe_load(defaults.read_text()))
        role |= set(yaml.safe_load((defaults.parent.parent / "vars/main.yml").read_text()) or {})
        assert not mine & role, sorted(mine & role)
