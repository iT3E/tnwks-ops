"""The read of the window-open marker of a patch window (Design Doc 0008, section 4.1.5, Appendix D).

While a patch window is open, its executor has disabled the tasks of the drain list. No apply may
enable or start one of them again: the host play ends for a host whose marker exists, and fails for
one whose marker is past its hard end. Each role that changes a task of the drain list reads the
marker at each change too (the option hold_marker of tnwks_win_scheduled_task, and its handlers), so
a play that started before the window, or a run of one role, holds as well.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from test_wsl_start_unelevated import needs_pwsh, pwsh

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = ROOT / "infrastructure/ansible"
ROLES = ANSIBLE / "roles"
PLAY = ANSIBLE / "playbooks/windows-host.yml"
MODULE = ANSIBLE / "playbooks/library/tnwks_win_scheduled_task.ps1"
MARKER = "{{ windows_patch_marker_file }}"

# The roles that change a task of the drain list (Appendix D of the Design Doc), and the patch
# role itself.
GUARDED = {"windows_wsl_maintenance", "windows_wsl_move", "windows_lan_bridge", "windows_udp_relay",
           "windows_usb_attach", "windows_patch"}
# The other roles that register a scheduled task, and why no task of theirs is in the drain list.
NOT_DRAINED = {
    "windows_backups": "the status task of the backups: a SYSTEM task that reads a folder and starts no WSL",
    "windows_host_check": "the host check and its relay: SYSTEM tasks that start no WSL",
    "windows_monitoring": "the smartctl exporter task",
    "windows_observability_storage": "the mount task of the monitoring volume, not a start task of the account",
    "windows_wsl_move_rehearsal": "the tasks of the rehearsal account, a stand-in distro",
    "windows_wsl_rehearsal": "the tasks of the rehearsal of the start with no elevation",
}
# The handlers that start a task of the drain list.
HANDLERS = {"windows_lan_bridge": "Run the LAN bridge sync", "windows_udp_relay": "Restart UDP relays"}


def walk(tasks):
    for task in tasks or []:
        yield task
        for key in ("block", "rescue", "always"):
            yield from walk(task.get(key))


def module_calls(path: Path) -> list[dict]:
    return [t for t in walk(yaml.safe_load(path.read_text())) if "tnwks_win_scheduled_task" in t]


def unguarded(paths: list[Path], base: Path = ROLES) -> list[str]:
    """Each call of the module, in these files, that does not read the marker."""
    return [f"{p.relative_to(base)}: {t.get('name')}" for p in paths for t in module_calls(p)
            if t["tnwks_win_scheduled_task"].get("hold_marker") != MARKER]


def role_files(role: str) -> list[Path]:
    return sorted((ROLES / role / "tasks").glob("*.yml"))


def test_each_role_that_changes_a_drained_task_reads_the_marker_at_each_change():
    for role in GUARDED:
        assert module_calls_in(role), f"{role} registers no task: update GUARDED"
    assert unguarded([p for role in sorted(GUARDED) for p in role_files(role)]) == []


def module_calls_in(role: str) -> list[dict]:
    return [t for p in role_files(role) for t in module_calls(p)]


def test_the_check_finds_a_call_that_does_not_read_the_marker(tmp_path):
    # A synthetic role file: one call reads the marker, one does not, and one in a block does not.
    tasks = [
        {"name": "held", "tnwks_win_scheduled_task": {"name": "a", "xml": "x", "hold_marker": MARKER}},
        {"name": "not held", "tnwks_win_scheduled_task": {"name": "b", "xml": "x"}},
        {"name": "a block", "block": [{"name": "in a block", "tnwks_win_scheduled_task": {"name": "c", "state": "absent"}}]},
    ]
    path = tmp_path / "windows_x_test/tasks/main.yml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(tasks))
    assert unguarded([path], tmp_path) == ["windows_x_test/tasks/main.yml: not held",
                                           "windows_x_test/tasks/main.yml: in a block"]


def test_each_role_that_registers_a_task_is_guarded_or_has_no_task_of_the_drain_list():
    users = {p.parent.parent.name for p in ROLES.glob("*/tasks/*.yml") if module_calls(p)}
    assert users == GUARDED | set(NOT_DRAINED), users ^ (GUARDED | set(NOT_DRAINED))
    # The drain list names tasks of the guarded roles only.
    drained = ("tnwks-wsl-service", "wsl_move_new_start_tasks", "watchdog", "keepalive", "lan-bridge", "lan_bridge",
               "udp-relay", "udp_relay", "usb-attach", "usb_attach")
    for role in NOT_DRAINED:
        for t in module_calls_in(role):
            name = json.dumps(t["tnwks_win_scheduled_task"].get("name", ""))
            assert not any(word in name for word in drained), (role, name)


def test_the_handlers_that_start_a_drained_task_read_the_marker_first():
    for role, name in HANDLERS.items():
        handlers = yaml.safe_load((ROLES / role / "handlers/main.yml").read_text())
        handler = next(h for h in handlers if h["name"] == name)
        ps = handler["ansible.windows.win_powershell"]
        assert ps["parameters"]["Marker"] == MARKER
        script = ps["script"]
        guard = "if ($Marker -and (Test-Path -LiteralPath $Marker)) { $Ansible.Changed = $false; return }"
        assert guard in script and script.index(guard) < script.index("Start-ScheduledTask")


def test_the_host_play_ends_for_a_host_with_an_open_window_before_any_role():
    play = next(p for p in yaml.safe_load(PLAY.read_text()) if "pre_tasks" in p and "roles" in p)
    pre = play["pre_tasks"]
    # The first pre task stays the check of the start with no elevation; the marker comes next,
    # before the vEthernet read (it throws while WSL is down) and before any role.
    assert pre[0]["name"] == "The start with no elevation has each role it needs"
    read, past, end = pre[1], pre[2], pre[3]
    assert read["ansible.builtin.include_role"] == {"name": "windows_patch", "tasks_from": "marker.yml"}
    assert past["ansible.builtin.assert"]["that"] == "not (windows_patch_marker.past_end | bool)"
    assert end["ansible.builtin.meta"] == "end_host" and end["when"] == "windows_patch_marker.present | bool"
    for task in (read, past, end):
        assert task["tags"] == ["always"]
    assert pre[4]["name"] == "Read the vEthernet (WSL) address and subnet"
    # The patch role comes before the brake of Windows Update, with its own tag.
    roles = [r["role"] for r in play["roles"]]
    assert roles.index("windows_patch") < roles.index("windows_updates")
    assert next(r for r in play["roles"] if r["role"] == "windows_patch")["tags"] == ["patch"]
    # Each drained role runs after the marker read: a role of the play can not come before it.
    for role in GUARDED - {"windows_patch"}:
        assert role in roles


def test_the_marker_read_changes_nothing_and_runs_with_each_tag():
    tasks = yaml.safe_load((ROLES / "windows_patch/tasks/marker.yml").read_text())
    read = tasks[0]
    assert read["check_mode"] is False and read["tags"] == ["always"]
    script = read["ansible.windows.win_powershell"]["script"]
    assert "$Ansible.Changed = $false" in script
    for word in ("Remove-Item", "Set-Content", "WriteAll", "New-Item", "Out-File"):
        assert word not in script, word
    # A marker that can not be read counts as past its hard end: the host fails, it never hides.
    assert "present = $true; open = $true; past_end = $true; readable = $false" in script


def test_the_marker_path_is_one_value_for_the_play_the_roles_and_the_executor():
    group = yaml.safe_load((ANSIBLE / "inventory/group_vars/windows_hosts.yml").read_text())
    assert group["windows_patch_marker_file"] == "C:\\ProgramData\\tnwks-patch\\state\\window.open"
    defaults = yaml.safe_load((ROLES / "windows_patch/defaults/main.yml").read_text())
    assert "windows_patch_marker_file" not in defaults
    config = yaml.safe_load((ROLES / "windows_patch/vars/main.yml").read_text())["windows_patch_config"]
    assert config["marker_file"] == MARKER


# --- The module: hold_marker -------------------------------------------------------------

def run_hold(marker: str, exists: bool, tmp_path: Path) -> dict:
    text = MODULE.read_text()
    block = text[text.index("function Test-TnwksHeld"):text.index("function ConvertTo-Sid")]
    path = tmp_path / "window.open"
    if exists:
        path.write_text("{}")
    value = str(path) if marker == "path" else marker
    body = f"""
$script:Reads = 0
function Get-ScheduledTask {{ $script:Reads++ }}
$module = [pscustomobject]@{{ Params = @{{ hold_marker = '{value}' }}; Result = @{{ changed = $true }}; Warnings = @() }}
$module | Add-Member -MemberType ScriptMethod -Name Warn -Value {{ param($m) $this.Warnings += $m }}
$module | Add-Member -MemberType ScriptMethod -Name ExitJson -Value {{ throw 'exit' }}
$path = '\\'; $name = 'tnwks-wsl-keepalive-account'
$exited = $false
try {{
{block}
    Get-ScheduledTask | Out-Null
}} catch {{ if ("$_" -match '"exit"$') {{ $exited = $true }} else {{ throw }} }}
[Console]::Out.Write((ConvertTo-Json -Compress @{{ exited = $exited; reads = $script:Reads; held = [bool]$module.Result.held
    changed = $module.Result.changed; warnings = @($module.Warnings) }}))
"""
    run = pwsh(body)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.splitlines()[-1])


@needs_pwsh
def test_the_module_changes_nothing_while_the_marker_exists(tmp_path):
    held = run_hold("path", True, tmp_path)
    assert held["exited"] and held["held"] and held["changed"] is False and held["reads"] == 0
    assert held["warnings"] == ["a patch window is open: \\tnwks-wsl-keepalive-account is left as the window set it"]
    # No marker, or no option: the module goes on as before.
    for marker, exists in (("path", False), ("", False)):
        free = run_hold(marker, exists, tmp_path / marker if marker else tmp_path)
        assert not free["exited"] and not free["held"] and free["reads"] == 1


def test_the_hold_comes_before_any_read_or_change_of_the_task():
    text = MODULE.read_text()
    assert "hold_marker = @{ type = 'str' }" in text
    code = text[text.index("$module = [Ansible.Basic.AnsibleModule]::Create"):]
    hold = code.index("if (Test-TnwksHeld $module.Params.hold_marker) {")
    for word in ("Get-ScheduledTask", "Register-ScheduledTask", "Unregister-ScheduledTask", "Start-ScheduledTask"):
        assert hold < code.index(word), word


# --- The WSL guard of windows_wsl_move (the last part of task 2.5) --------------------------

RULES = ANSIBLE / "inventory/patch-rules"
# The form of a rule file (Appendix B; the plan script of the workflow owns it).
SAMPLE_RULE = """
version: 1
host_key: site2
classes: [Security Updates, Critical Updates, Update Rollups, Updates]
excluded_classes: [Drivers, Upgrades, Feature Packs, Definition Updates]
skip_optional: true
min_age_days: 2
soak: null
max_updates: 10
extra: []
wsl:
  version: 3.0.5
  msi_sha256: 2313efc5873e3f8552f42e77f950fabd913c0289078fa89d2100f3421a525eaa
  previous: 3.0.3
  previous_msi_sha256: ae977286974255bd26bf925f00f40f5692c6b2084155cbc0563c09aea091f211
"""


def guard_holds(rule: dict, key: str) -> bool:
    """The assert of windows_wsl_move on the rule file, as Python."""
    three = re.compile(r"^\d+\.\d+\.\d+$")
    return (rule.get("version") == 1 and rule.get("host_key") == key
            and bool(three.match(str(rule["wsl"]["version"]))) and bool(three.match(str(rule["wsl"]["previous"]))))


def test_the_guard_reads_the_version_and_the_previous_version_of_the_rule_file():
    tasks = yaml.safe_load((ROLES / "windows_wsl_move/tasks/main.yml").read_text())
    check = next(t for t in tasks if t.get("name") == "The patch rule names this host, its WSL version and the one before it")
    assert check["ansible.builtin.assert"]["that"] == [
        "wsl_move_patch_rule.version == 1",
        "wsl_move_patch_rule.host_key == windows_patch_host_key",
        "wsl_move_patch_rule.wsl.version | string is match('^\\d+\\.\\d+\\.\\d+$')",
        "wsl_move_patch_rule.wsl.previous | string is match('^\\d+\\.\\d+\\.\\d+$')",
    ]
    rule = yaml.safe_load(SAMPLE_RULE)
    assert guard_holds(rule, "site2") and not guard_holds(rule, "site1")
    assert not guard_holds({**rule, "wsl": {**rule["wsl"], "previous": "3.0"}}, "site2")
    assert not guard_holds({**rule, "version": 2}, "site2")


def test_each_rule_file_in_the_inventory_passes_the_guard_of_its_host():
    # The rule files come with the plan script of the workflow; once they are there, each one holds.
    for path in sorted(RULES.glob("*.yml")) if RULES.is_dir() else []:
        assert guard_holds(yaml.safe_load(path.read_text()), path.stem), path.name


def test_the_key_of_the_host_is_set_in_one_place_only():
    # The group vars of its site (with the workflow), never the host vars.
    for path in sorted((ANSIBLE / "inventory/host_vars").glob("*/*.yml")):
        if "sops" in path.name:
            continue
        assert "windows_patch_host_key" not in (yaml.safe_load(path.read_text()) or {}), path
