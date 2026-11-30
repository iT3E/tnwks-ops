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
    assert inputs["mode"]["options"] == ["check", "arm", "arm-check", "cancel", "restore"]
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
    # It waits for each mode that changes a host, and for no other mode.
    assert "inputs.mode == 'cancel' || inputs.mode == 'restore'" in gate["if"]
    assert "inputs.mode == 'arm' && needs.plan.result == 'success'" in gate["if"]
    assert "!=" not in gate["if"] and "check" not in gate["if"]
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
    assert apply["concurrency"] == {"group": "ansible-hosts-apply-${{ needs.resolve.outputs.site }}",
                                    "cancel-in-progress": False}
    assert apply["runs-on"] == "${{ needs.resolve.outputs.runner }}"


def hosts_apply_group():
    """The group of an apply job of ansible-hosts.yaml, read from that file:
    its expression for the mode, rendered for mode apply, and the site as
    this workflow names it."""
    group = yaml.safe_load(HOSTS_WORKFLOW.read_text())["jobs"]["run"]["concurrency"]["group"]
    mode = re.compile(r"\$\{\{ needs\.plan\.outputs\.mode == 'apply' && '([a-z]+)' \|\| '[a-z]+' \}\}")
    if not mode.search(group):
        return None
    group = mode.sub(lambda m: m.group(1), group)
    return group.replace("${{ matrix.site.name }}", "${{ needs.resolve.outputs.site }}")


def test_the_group_is_the_apply_group_of_the_host_workflow():
    group = hosts_apply_group()
    if group is None:
        pytest.skip("ansible-hosts.yaml has one group for each site, not one for its applies yet")
    assert jobs()["apply"]["concurrency"]["group"] == group


def test_the_gate_refuses_while_a_hosts_apply_of_the_site_is_queued_or_running():
    gate = jobs()["gate"]
    names = [s["name"] for s in gate["steps"]]
    assert names[-1] == "No hosts apply of the site is queued or running"
    assert names.index("The approver") < names.index(names[-1])
    step = gate["steps"][-1]
    assert step["env"]["SITE"] == "${{ needs.resolve.outputs.site }}"
    for need in ("actions/workflows/ansible-hosts.yaml/runs", 'select(.status != "completed")',
                 '.event == "push" or .event == "workflow_dispatch"', '.name == "plan"',
                 '.name == "apply gate"', '.name == ("apply " + $site)', "exit 1"):
        assert need in step["run"], need
    # The job names that it reads are those of ansible-hosts.yaml.
    hosts = yaml.safe_load(HOSTS_WORKFLOW.read_text())["jobs"]
    assert hosts["plan"].get("name", "plan") == "plan" and hosts["apply-gate"]["name"] == "apply gate"
    assert hosts["run"]["name"] == "${{ needs.plan.outputs.mode }} ${{ matrix.site.name }}"


def test_the_plan_and_the_check_wait_for_nobody_and_hold_no_group():
    for name, mode in (("plan", "plan"), ("check", "check")):
        job = jobs()[name]
        assert job["env"]["MODE"] == mode, name
        assert "concurrency" not in job, name
        assert job["needs"] == "resolve", name
    assert jobs()["plan"]["if"] == "inputs.mode == 'arm'"
    assert jobs()["check"]["if"] == "inputs.mode == 'check'"


def test_the_jobs_on_a_host_run_the_same_steps():
    plan, apply, check, arm_check = (jobs()[name]["steps"] for name in ("plan", "apply", "check", "arm-check"))
    assert plan == apply == check == arm_check
    (play,) = [step for step in plan if step.get("id") == "play"]
    assert "playbooks/windows-patch.yml" in play["run"]
    assert '--limit "$SITE:&windows_hosts"' in play["run"]
    # The vars are one JSON document; no input lands in a key=value.
    assert '-e "$vars"' in play["run"]
    assert not re.search(r"-e \"windows_patch_\w+=", play["run"])


def test_the_resolve_job_checks_the_environment_before_any_gate():
    resolve = jobs()["resolve"]
    (step,) = [s for s in resolve["steps"] if s.get("name") == "The environment of the host"]
    assert step["if"] == "inputs.mode == 'arm' || inputs.mode == 'cancel' || inputs.mode == 'restore'"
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
    assert "windows_patch_mode in ['plan', 'arm', 'arm-check', 'cancel', 'restore', 'check']" in assertion["ansible.builtin.assert"]["that"]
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


def test_a_re_run_of_a_job_after_the_gate_needs_a_new_approval():
    """"Re-run failed jobs" keeps a gate job that passed. The job after it
    checks that the approval is of its own attempt."""
    assert jobs()["gate"]["outputs"]["attempt"] == "${{ github.run_attempt }}"
    assert jobs()["apply"]["env"]["APPROVED_ATTEMPT"] == "${{ needs.gate.outputs.attempt }}"
    first = jobs()["apply"]["steps"][0]
    assert first["name"] == "The approval is of this attempt"
    assert first["env"] == {"ATTEMPT": "${{ github.run_attempt }}"}
    for mode in ("arm", "cancel", "restore"):
        assert f"env.MODE == '{mode}'" in first["if"]
    assert '[ "$APPROVED_ATTEMPT" != "$ATTEMPT" ]' in first["run"] and "exit 1" in first["run"]


def test_the_sops_and_age_pins_are_those_of_the_host_workflow():
    hosts = yaml.safe_load(HOSTS_WORKFLOW.read_text())["jobs"]["run"]["env"]
    mine = workflow()["env"]
    for name in ("SOPS_VERSION", "SOPS_SHA256", "AGE_VERSION", "AGE_SHA256"):
        assert mine[name] == hosts[name], name


def test_a_failed_arm_removes_its_request():
    """Once the request of the arm is in place, a failure runs the cancel of
    the role (the request and the trigger go), and only then."""
    play = yaml.safe_load(PLAYBOOK.read_text())[0]
    (arm,) = [t for t in play["tasks"] if t.get("name") == "Arm"]
    assert arm["timeout"] <= 600
    names = [t["name"] for t in arm["block"]]
    staged = names.index("The request of this arm is in place")
    assert names[staged - 1] == "Put the request in place"
    assert arm["block"][staged]["ansible.builtin.set_fact"] == {"windows_patch_play_staged": True}
    cancel = arm["rescue"][0]
    assert cancel["ansible.builtin.include_role"] == {"name": "windows_patch", "tasks_from": "cancel.yml"}
    assert cancel["when"] == "windows_patch_mode == 'arm' and windows_patch_play_staged | default(false)"
    assert "ansible.builtin.fail" in arm["rescue"][-1]
    # The public summary says armed only after the trigger is read back.
    assert names[-2:] == ["Read the trigger back", "Summary of the arm"]


def test_the_arm_reads_the_other_hosts_before_it_writes_the_request():
    play = yaml.safe_load(PLAYBOOK.read_text())[0]
    (arm,) = [t for t in play["tasks"] if t.get("name") == "Arm"]
    names = [t["name"] for t in arm["block"]]
    assert names.index("The other hosts") < names.index("Check the plan, and write the request")
    other = arm["block"][names.index("The other hosts")]
    assert other["delegate_to"] == "{{ item }}" and other["loop"] == "{{ windows_patch_play_others }}"
    argv = arm["block"][names.index("Check the plan, and write the request")]["ansible.builtin.command"]["argv"]
    assert argv[argv.index("--others") + 1] == "{{ windows_patch_out }}/others.json"
    assert "--allow-empty" not in PLAYBOOK.read_text()


def report_step(job):
    return next(s for s in jobs()[job]["steps"] if s.get("id") == "report")


@pytest.mark.parametrize("offer", ["empty", "one update"])
def test_a_dry_run_plan_with_an_empty_list_passes_the_gate_as_a_list_does(tmp_path, offer):
    """The plan job hands the digest to the gate the same way for an empty
    dry run as for a list: no step reads the size of the list."""
    import json
    import subprocess
    import sys

    for name, job in jobs().items():
        for where in [job.get("if", ""), *(s.get("if", "") for s in job.get("steps", []))]:
            assert "updates" not in str(where) and "count" not in str(where).lower(), name
    out = tmp_path / "windows-patch"
    out.mkdir()
    updates = [] if offer == "empty" else [
        {"update_id": "00000001-0000-4000-8000-000000000001", "revision": 200, "kb": "KB5000001", "title": "Made-up",
         "classification": "Security Updates", "release_date": "2026-12-01", "browse_only": False}]
    (out / "offered.json").write_text(json.dumps({
        "version": 1, "searched_at_utc": "2026-12-09T18:04:11Z", "local_date": "2026-12-09", "error": None,
        "reboot_pending": False, "wsl_installed_version": "3.0.5.0", "updates": updates}))
    (out / "blocked.json").write_text("[]")
    script = ROOT / "infrastructure/ansible/scripts/windows-patch-plan.py"
    plan = subprocess.run([sys.executable, "-I", str(script), "plan", "--rule", str(INVENTORY / "patch-rules/site2.yml"),
                           "--offered", str(out / "offered.json"), "--blocked", str(out / "blocked.json"),
                           "--host-key", "site2", "--window-date", "2026-12-10", "--window-start-utc",
                           "2026-12-10T11:00:00Z", "--plan-out", str(out / "plan.json"), "--summary-out",
                           str(out / "summary.md"), "--digest-out", str(out / "digest"), "--dry-run", "true"],
                          capture_output=True, text=True, check=False, timeout=60)
    assert plan.returncode == 0, plan.stderr
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "age").write_text("#!/bin/sh\nexit 0\n")
    (stub / "age").chmod(0o755)
    output, summary = tmp_path / "output", tmp_path / "summary"
    (tmp_path / "windows-patch.log").write_text("")
    env = {"PATH": f"{stub}:/usr/bin:/bin", "RC": "0", "MODE": "plan", "HOST": "site2", "RUNNER_TEMP": str(tmp_path),
           "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary), "LOG_RECIPIENT": "age1test"}
    result = subprocess.run(["bash", "-e", "-c", report_step("plan")["run"]], env=env, capture_output=True, text=True,
                            check=False, timeout=60)
    assert result.returncode == 0, result.stderr
    digest = (out / "digest").read_text().strip()
    assert output.read_text() == f"digest={digest}\n"
    assert "The run failed" not in summary.read_text()


# --- The arm check ---------------------------------------------------------------------------

# What a read step of the arm may be: a check on the controller, a read on a
# host, or a write to the private output directory on the controller.
READ_MODULES = {"ansible.builtin.assert", "ansible.windows.win_powershell", "ansible.builtin.fetch"}
CONTROLLER_MODULES = {"ansible.builtin.copy", "ansible.builtin.command"}
# Commands that change a Windows host: a file, the registry, a service or a task.
WRITES = re.compile(r"\b(Move-Item|Remove-Item|Copy-Item|New-Item|Set-Item|Set-Content|Add-Content|Out-File|"
                    r"Rename-Item|Set-ItemProperty|New-ItemProperty|Remove-ItemProperty|Clear-Item|"
                    r"Register-ScheduledTask|Set-ScheduledTask|Start-ScheduledTask|Stop-ScheduledTask|"
                    r"Enable-ScheduledTask|Disable-ScheduledTask|Unregister-ScheduledTask|Start-Process|"
                    r"Restart-Computer|Stop-Service|Start-Service|Set-Service|WriteAllText|WriteAllBytes|"
                    r"\.RegisterTaskDefinition|\.Delete\(|\$Ansible\.Changed\s*=\s*\$true)", re.IGNORECASE)


def module(task):
    (name,) = [key for key in task if "." in key and key.split(".")[0] in ("ansible", "community")]
    return name


def arm_block():
    play = yaml.safe_load(PLAYBOOK.read_text())[0]
    (arm,) = [t for t in play["tasks"] if t.get("name") == "Arm"]
    return arm


def test_the_arm_check_ends_before_the_first_write_to_a_host():
    """The arm check runs the Arm block up to the request on the controller,
    and ends the host before "Stage the request under a temporary name". Each
    task before the stop is read-only on every host: no win_copy, no role (the
    trigger or the cancel), no command that changes a file, the registry, a
    service or a scheduled task."""
    arm = arm_block()
    assert arm["when"] == "windows_patch_mode in ['arm', 'arm-check']"
    block = arm["block"]
    names = [t["name"] for t in block]
    stop = names.index("The arm check stages nothing")
    assert block[stop] == {"name": "The arm check stages nothing", "ansible.builtin.meta": "end_host",
                           "when": "windows_patch_mode == 'arm-check'"}
    assert names[stop + 1] == "Stage the request under a temporary name"
    assert module(block[stop + 1]) == "ansible.windows.win_copy"
    for task in block[:stop]:
        assert "block" not in task and "include" not in str(list(task)), task["name"]
        kind = module(task)
        if kind in CONTROLLER_MODULES:
            assert task.get("delegate_to") == "localhost", task["name"]
            if kind == "ansible.builtin.copy":
                assert task["ansible.builtin.copy"]["dest"].startswith("{{ windows_patch_out }}/"), task["name"]
            continue
        assert kind in READ_MODULES, (task["name"], kind)
        if kind == "ansible.windows.win_powershell":
            script = task[kind]["script"]
            assert "$Ansible.Changed = $false" in script, task["name"]
            assert not WRITES.search(script), (task["name"], WRITES.search(script).group(0))
        if kind == "ansible.builtin.fetch":
            assert task[kind]["dest"].startswith("{{ windows_patch_out }}/"), task["name"]
    # The tasks of the arm check itself, and only of the arm check.
    for name in ("Summary of the arm check", "The arm check stages nothing"):
        assert block[names.index(name)]["when"] == "windows_patch_mode == 'arm-check'"
    # Every task from the stop on writes to a host or depends on one that
    # did; none of them runs in an arm check, since the host has ended.
    assert "windows_patch_play_staged" in str(block[names.index("The request of this arm is in place")])
    # A failed arm check staged nothing: the rescue never runs the cancel of the role.
    cancel = arm["rescue"][0]
    assert cancel["ansible.builtin.include_role"]["tasks_from"] == "cancel.yml"
    assert cancel["when"].startswith("windows_patch_mode == 'arm' and ")
    assert all("include_role" not in str(list(t)) for t in arm["rescue"][1:])


def test_the_arm_check_summary_says_nothing_was_staged():
    names = [t["name"] for t in arm_block()["block"]]
    summary = arm_block()["block"][names.index("Summary of the arm check")]["ansible.builtin.copy"]
    assert "arm check: passed, nothing staged" in summary["content"]
    assert summary["dest"] == "{{ windows_patch_out }}/summary.md"
    failed = next(t for t in arm_block()["rescue"] if t["name"] == "Summary of the failed arm")
    assert "'arm check' if windows_patch_mode == 'arm-check'" in failed["ansible.builtin.copy"]["content"]


def hosts_check_group():
    group = yaml.safe_load(HOSTS_WORKFLOW.read_text())["jobs"]["run"]["concurrency"]["group"]
    mode = re.compile(r"\$\{\{ needs\.plan\.outputs\.mode == 'apply' && '[a-z]+' \|\| '([a-z]+)' \}\}")
    assert mode.search(group), group
    group = mode.sub(lambda m: m.group(1), group)
    return group.replace("${{ matrix.site.name }}", "${{ needs.resolve.outputs.site }}")


def test_the_arm_check_job_waits_for_nobody_in_the_check_group():
    """No environment and no gate: the arm check stages nothing. It runs in
    the check group of ansible-hosts.yaml, never the apply group."""
    job = jobs()["arm-check"]
    assert "environment" not in job
    assert job["needs"] == "resolve"
    assert job["if"] == "inputs.mode == 'arm-check'"
    assert job["env"]["MODE"] == "arm-check"
    assert job["runs-on"] == "${{ needs.resolve.outputs.runner }}"
    assert job["concurrency"] == {"group": "ansible-hosts-check-${{ needs.resolve.outputs.site }}",
                                  "cancel-in-progress": False}
    assert job["concurrency"]["group"] == hosts_check_group()
    assert "apply" not in job["concurrency"]["group"]
    assert set(job["permissions"]) == {"contents"} and job["permissions"]["contents"] == "read"
    for name, other in jobs().items():
        if "arm-check" in str(other.get("if", "")):
            assert name == "arm-check", name
    assert "arm-check" not in jobs()["gate"]["if"] and "arm-check" not in jobs()["apply"]["if"]
    assert "arm-check" not in jobs()["plan"]["if"]


def play_step():
    (step,) = [s for s in jobs()["arm-check"]["steps"] if s.get("id") == "play"]
    return step


@pytest.mark.parametrize("plan_rc", [0, 2])
def test_the_arm_check_runs_the_plan_then_the_arm_reads_with_its_digest(tmp_path, plan_rc):
    """The play step runs mode plan, then mode arm-check with the digest of
    that plan, the run id of the run and the actor as the approver. A plan
    that fails ends the step before the arm check."""
    import json
    import subprocess

    stub = tmp_path / "bin"
    stub.mkdir()
    calls = tmp_path / "calls"
    # A stand-in for uv: records the vars, and the plan writes its digest.
    (stub / "uv").write_text(f"""#!/bin/bash
while [ "$#" -gt 0 ]; do
  if [ "$1" = -e ]; then vars="$2"; shift; fi
  shift
done
printf '%s\\n' "$vars" >> {calls}
if [ "$(jq -r .windows_patch_mode <<< "$vars")" = plan ]; then
  printf '%064d\\n' 7 > "$(jq -r .windows_patch_out <<< "$vars")/digest"
  exit {plan_rc}
fi
exit 0
""")
    (stub / "uv").chmod(0o755)
    output = tmp_path / "output"
    env = {"PATH": f"{stub}:/usr/bin:/bin", "MODE": "arm-check", "HOST": "site2", "SITE": "site_wsl02",
           "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output), "DATE": "2026-12-01", "DRY_RUN": "true",
           "SESSION": "stop", "GITHUB_RUN_ID": "12345678901", "GITHUB_ACTOR": "owner-login",
           "DIGEST": "", "APPROVER": ""}
    result = subprocess.run(["bash", "-e", "-c", play_step()["run"]], env=env, capture_output=True, text=True,
                            check=False, timeout=60)
    assert result.returncode == 0, result.stderr
    assert output.read_text() == f"rc={plan_rc}\n"
    runs = [json.loads(line) for line in calls.read_text().splitlines()]
    out = str(tmp_path / "windows-patch")
    plan = {"windows_patch_mode": "plan", "windows_patch_key": "site2", "windows_patch_out": out,
            "windows_patch_date": "2026-12-01", "windows_patch_dry_run": True}
    assert runs[0] == plan
    if plan_rc:
        assert len(runs) == 1
        return
    assert runs[1:] == [{**plan, "windows_patch_mode": "arm-check", "windows_patch_digest": "7".zfill(64),
                         "windows_patch_run_id": "12345678901", "windows_patch_approver": "owner-login",
                         "windows_patch_session": "stop"}]

