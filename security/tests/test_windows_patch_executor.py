"""The executor of a Windows patch window (Design Doc 0008, section 4.1 and Appendices C to E).

The executor runs as SYSTEM on the host. These tests run it in PowerShell with fakes for the
Windows Update Agent, the scheduled tasks, the Host Compute Service and the restart, and check
what the window may do: it refuses a request that is not valid, has expired, or names a used
window id; it installs only the updates of the request; it never installs the WSL MSI with another
SHA-256; a dry run stops after the download; the plan and the status install nothing; the restore
refuses while a window holds the lock. The digest of the request is the digest of the plan script.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from pathlib import Path

import ansible_render
import pytest
import yaml
from test_wsl_start_unelevated import PWSH, needs_pwsh

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "infrastructure/ansible/roles/windows_patch"
SCRIPT = ROLE / "files/Invoke-TnwksPatchWindow.ps1"
COMPACT = ROOT / "infrastructure/ansible/roles/windows_wsl_maintenance/files/Compact-WslVhdxSystem.ps1"

UPDATE_A = {"update_id": "0b6c1f2e-1111-4a2b-9c3d-000000000001", "revision": 200, "kb": "KB5070001",
            "classification": "Security Updates", "release_date": "2026-11-10"}
UPDATE_B = {"update_id": "0b6c1f2e-1111-4a2b-9c3d-00000000000b", "revision": 1, "kb": "KB5070002",
            "classification": "Updates", "release_date": "2026-11-10"}
# Offered on the host, in no request.
UPDATE_C = {"update_id": "0b6c1f2e-1111-4a2b-9c3d-00000000000c", "revision": 3, "kb": "KB5070003",
            "classification": "Updates", "release_date": "2026-11-10"}
DRAIN = ["tnwks-wsl-service", "tnwks-wsl-watchdog-account", "tnwks-wsl-keepalive-account",
         "tnwks-udp-relay-syslog-account"]
START_AFTER = ["tnwks-wsl-keepalive-account", "tnwks-udp-relay-syslog-account"]
NOW = datetime(2026, 12, 8, 3, 0, 0)


def digest(updates: list[dict], wsl: dict | None) -> str:
    """The digest as the plan script of the workflow writes it (the contract of task 2.2):
    ASCII lines, each ended by LF, the updates in the order of the list."""
    lines = ["tnwks-windows-patch-plan 1"]
    lines += [f"update {u['update_id']} {u['revision']} {u['kb']}" for u in updates]
    lines.append("wsl none" if wsl is None else f"wsl {wsl['version']} {wsl['msi_sha256']}")
    return hashlib.sha256(("\n".join(lines) + "\n").encode("ascii", "replace")).hexdigest()


def local(moment: datetime) -> str:
    """A local time of the request, with the UTC offset of the host (the tests run with TZ=UTC)."""
    return f"{moment:%Y-%m-%dT%H:%M:%S}+00:00"


def request(updates: list[dict] | None = None, wsl: dict | None = None, start: datetime | None = None, **over) -> dict:
    updates = [UPDATE_A, UPDATE_B] if updates is None else updates
    start = NOW - timedelta(minutes=1) if start is None else start
    req = {"version": 1, "host_key": "site2", "window_id": f"{start:%Y-%m-%d}-123456", "run_id": "123456",
           "approver": "owner", "not_before_local": local(start),
           "start_deadline_local": local(start + timedelta(hours=1)),
           "marker_hard_end_utc": f"{start + timedelta(hours=6):%Y-%m-%dT%H:%M:%SZ}",
           "max_boots": 3, "session": "stop", "dry_run": False, "updates": updates, "wsl": wsl}
    req["plan_digest"] = digest(updates, wsl)
    req.update(over)
    return req


def ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


FAKES = r"""
$global:Calls = New-Object System.Collections.Generic.List[string]
$global:Tasks = @{}
foreach ($t in $global:TaskNames) { $global:Tasks[$t] = @{ Enabled = $true; State = 'Ready' } }
$global:Tasks['tnwks-wsl-stop-account'] = @{ Enabled = $true; State = 'Ready' }
$global:Tasks['tnwks-patch-window'] = @{ Enabled = $true; State = 'Ready' }
$global:Tasks['tnwks-patch-resume'] = @{ Enabled = $true; State = 'Ready' }
$global:Hcs = 1
function Get-ScheduledTask([string]$TaskName, $ErrorAction) {
    if (-not $global:Tasks.ContainsKey($TaskName)) { return $null }
    $t = $global:Tasks[$TaskName]
    [pscustomobject]@{ State = $(if (-not $t.Enabled) { 'Disabled' } else { $t.State }); Settings = [pscustomobject]@{ Enabled = $t.Enabled } }
}
# As Task Scheduler: a name that is not the text of a registered task is no task.
function Get-ScheduledTaskInfo([object]$TaskName) {
    if ($TaskName -isnot [string] -or -not $global:Tasks.ContainsKey($TaskName)) { throw 'The system cannot find the file specified. (0x80070002)' }
    [pscustomobject]@{ LastTaskResult = 0 }
}
function Disable-ScheduledTask([string]$TaskName) { $global:Calls.Add("disable $TaskName"); $global:Tasks[$TaskName].Enabled = $false }
function Enable-ScheduledTask([string]$TaskName) { $global:Calls.Add("enable $TaskName"); $global:Tasks[$TaskName].Enabled = $true }
function Stop-ScheduledTask([string]$TaskName, $ErrorAction) { }
function Start-ScheduledTask([string]$TaskName) {
    $global:Calls.Add("start $TaskName")
    if ($TaskName -eq 'tnwks-wsl-stop-account') { $global:Hcs = 0 }
    if ($TaskName -eq 'tnwks-wsl-keepalive-account') { $global:Tasks[$TaskName].State = 'Running'; $global:Hcs = 1 }
}
function Start-Sleep { }
function Get-TnwksComputeSystem { if ($global:Hcs) { @([pscustomobject]@{ Id = 'vm' }) } else { @() } }
function Get-TnwksNow { $global:Now }
function Get-TnwksUtcNow { $global:Now.ToUniversalTime() }
function Test-TnwksRestartPending { if ($global:Pending.Count) { $global:Pending.Dequeue() } else { $false } }
function Test-TnwksUpdateBusy { $false }
function Test-TnwksUserSession { $global:Session }
function Find-TnwksUpdate([string]$Id, [int64]$Revision) {
    $u = $global:Offered | Where-Object { $_.update_id -eq $Id -and $_.revision -eq $Revision }
    if (-not $u) { return $null }
    [pscustomobject]@{ Identity = [pscustomobject]@{ UpdateID = $u.update_id; RevisionNumber = $u.revision }
        KBArticleIDs = @($u.kb.Substring(2)); Type = 1 }
}
function Invoke-TnwksDownload($Listed) { $global:Calls.Add('download ' + (@($Listed | ForEach-Object { $_.listed.kb }) -join ',')); @($Listed | ForEach-Object { 2 }) }
function Invoke-TnwksInstall($Listed) { $global:Calls.Add('install ' + (@($Listed | ForEach-Object { $_.listed.kb }) -join ',')); @($Listed | ForEach-Object { 2 }) }
function Test-TnwksInstalled($Update) { $true }
function Save-TnwksMsi([string]$Url, [string]$Path) { $global:Calls.Add("save $Url"); Set-Content -LiteralPath $Path -Value 'msi' }
function Get-TnwksSha256([string]$Path) { $global:MsiSha }
function Install-TnwksMsi([string]$Path, [string]$Log) { $global:Calls.Add('msi'); 0 }
function Restart-TnwksHost([string]$Message) { $global:Calls.Add('restart') }
function Clear-TnwksWindowTrigger { $global:Calls.Add('untrigger') }
function Get-TnwksWslVersion { '2.6.1.0' }
function Get-TnwksOsBuild { '26100.1' }
function Get-TnwksMemoryBytes { $global:Memory }
function Get-TnwksBootTime { $global:Now.ToUniversalTime().AddHours(-1) }
function Get-TnwksServiceState([string]$Name) { 'Running' }
function Start-TnwksService([string]$Name) { $global:Calls.Add("service $Name") }
"""


# The service id of the Microsoft Store in the update history (the default of the role).
STORE_SERVICE = "855e8a7c-ecb4-4ca3-b045-1dfa50104289"


def run(tmp_path: Path, mode: str, call: str, req: dict | None = None, setup: str = "",
        offered: list[dict] | None = None, msi_sha: str = "", pending: list[bool] | None = None,
        memory: int = 64, session: bool = False, session_check: bool = True, config: dict | None = None) -> dict:
    """Dot-sources the executor with its config in tmp_path, runs `call`, gives the state."""
    state = tmp_path / "state"
    (state / "windows").mkdir(parents=True, exist_ok=True)
    text = tmp_path / "textfile"
    text.mkdir(exist_ok=True)
    cfg = {"version": 1, "host_key": "site2", "state_dir": str(state), "request_file": str(state / "request.json"),
           "marker_file": str(state / "window.open"), "lock_file": str(state / "window.lock"),
           "offered_file": str(state / "offered.json"), "baseline_file": str(state / "baseline.json"),
           "drain_file": str(tmp_path / "drain.json"), "textfile_dir": str(text),
           "textfile_name": "tnwks_windows_patch.prom", "window_task": "tnwks-patch-window",
           "resume_task": "tnwks-patch-resume", "session_check": session_check, "memory_min_bytes": 48,
           "max_updates": 10, "max_boots": 5, "history_days": 35, "update_work_wait_seconds": 1,
           "restore_wait_seconds": 1, "dry_run_hold_seconds": 180, "wsl_url_prefix": "https://github.com/microsoft/WSL/releases/download/",
           "wsl_binary": str(tmp_path / "wslservice.exe"), "services": ["sshd", "windows_exporter"],
           "store_service_id": STORE_SERVICE, "lock_wait_seconds": 120}
    cfg.update(config or {})
    (tmp_path / "config.json").write_text(json.dumps(cfg))
    (tmp_path / "drain.json").write_text(json.dumps({
        "version": 1, "disable": DRAIN, "start_after": START_AFTER,
        "keepalive_task": "tnwks-wsl-keepalive-account", "stop_task": "tnwks-wsl-stop-account"}))
    if req is not None:
        (state / "request.json").write_text(json.dumps(req))
    offered = [UPDATE_A, UPDATE_B, UPDATE_C] if offered is None else offered
    pend = "; ".join(f"$global:Pending.Enqueue(${str(p).lower()})" for p in (pending or []))
    body = f"""
$ErrorActionPreference = 'Stop'
$global:TaskNames = @({", ".join(ps_quote(t) for t in DRAIN)})
$global:Offered = '{json.dumps(offered)}' | ConvertFrom-Json
$global:MsiSha = {ps_quote(msi_sha)}
$global:Memory = [int64]{memory}
$global:Session = ${str(session).lower()}
$global:Pending = New-Object System.Collections.Generic.Queue[bool]
{pend}
$global:Now = [datetime]::ParseExact('{NOW:%Y-%m-%dT%H:%M:%S}', "yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
$env:TNWKS_PATCH_LIBRARY = '1'
. {ps_quote(str(SCRIPT))} -Mode {mode} -Config {ps_quote(str(tmp_path / 'config.json'))}
{FAKES}
{setup}
$outcome = {call}
# (PowerShell names are case-insensitive: not $tasks, which is $global:Tasks here.)
$enabledNow = @{{}}; foreach ($k in $global:Tasks.Keys) {{ $enabledNow[$k] = $global:Tasks[$k].Enabled }}
[Console]::Out.Write((ConvertTo-Json -Depth 6 -Compress @{{ outcome = "$outcome"; calls = @($global:Calls); tasks = $enabledNow }}))
"""
    encoded = base64.b64encode(body.encode("utf-16le")).decode()
    assert PWSH, "CI has pwsh on its runners"
    result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], check=False,
                            capture_output=True, text=True, timeout=120, env={**os.environ, "TZ": "UTC"})
    assert result.returncode == 0, result.stderr + result.stdout[-2000:]
    doc = json.loads(result.stdout.strip().splitlines()[-1])
    doc["marker"] = (state / "window.open").exists()
    windows = sorted(p.name for p in (state / "windows").iterdir())
    doc["windows"] = windows
    doc["state"] = None
    if windows:
        path = state / "windows" / windows[-1] / "state.json"
        doc["state"] = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else None
    last = state / "last-result.json"
    doc["last"] = json.loads(last.read_text(encoding="utf-8-sig")) if last.exists() else None
    prom = text / "tnwks_windows_patch.prom"
    doc["textfile"] = prom.read_text() if prom.exists() else ""
    return doc


CHANGES = ("download", "install", "disable", "enable", "start", "msi", "restart", "save")


def changes(calls: list[str]) -> list[str]:
    return [c for c in calls if c.split(" ")[0] in CHANGES]


# --- The digest --------------------------------------------------------------------------

VECTOR = [{"update_id": "00000001-0000-4000-8000-000000000001", "revision": 200, "kb": "KB5000001"},
          {"update_id": "00000002-0000-4000-8000-000000000002", "revision": 1, "kb": "KB5000002"}]


@needs_pwsh
def test_the_digest_of_the_executor_is_the_digest_of_the_plan_script(tmp_path):
    # The test vector of the plan script (test_digest_vector of task 2.2).
    setup = f"$u = '{json.dumps(VECTOR)}' | ConvertFrom-Json; $w = $null"
    doc = run(tmp_path, "status", "Get-TnwksPlanDigest $u $w", setup=setup)
    assert doc["outcome"] == "2e3ef727a40a5349ab45ba4b8cf9a38cc1750486ff02e9e82487d5831a239c83"
    assert digest(VECTOR, None) == doc["outcome"]
    # The order of the list counts (no sort), and the WSL line.
    wsl = {"version": "3.0.5", "url": "https://github.com/microsoft/WSL/releases/download/3.0.5/wsl.3.0.5.0.x64.msi",
           "msi_sha256": "a" * 64}
    for case_updates, case_wsl in ((VECTOR[::-1], None), (VECTOR, wsl), ([], wsl), ([UPDATE_B, UPDATE_A, UPDATE_C], wsl)):
        setup = f"$u = '{json.dumps(case_updates)}' | ConvertFrom-Json; $w = '{json.dumps(case_wsl)}' | ConvertFrom-Json"
        doc = run(tmp_path, "status", "Get-TnwksPlanDigest $u $w", setup=setup)
        assert doc["outcome"] == digest(case_updates, case_wsl)
    assert digest(VECTOR[::-1], None) != digest(VECTOR, None)


# --- The window: what it refuses ---------------------------------------------------------

@needs_pwsh
def test_a_request_whose_list_changed_after_the_approval_stops_before_any_change(tmp_path):
    req = request()
    req["updates"] = [UPDATE_A, UPDATE_B, UPDATE_C]
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", req)
    assert doc["outcome"] == "aborted"
    assert doc["last"]["reason"] == "the digest is not the digest of the list"
    assert changes(doc["calls"]) == [] and not doc["marker"]
    assert all(doc["tasks"].values())


@needs_pwsh
@pytest.mark.parametrize(("over", "reason"), [
    ({"host_key": "site1"}, "the request is for another host"),
    ({"version": 2}, "the request has version 2, not 1"),
    ({"run_id": "999"}, "the window id does not end with the run id"),
    ({"max_boots": 6}, "max_boots is not 1 to 5"),
    ({"dry_run": "no"}, "dry_run is not true or false"),
    ({"approver": " "}, "the request names no approver"),
])
def test_a_request_that_breaks_a_rule_stops_before_any_change(tmp_path, over, reason):
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(**over))
    assert doc["outcome"] == "aborted" and doc["last"]["reason"] == reason
    assert changes(doc["calls"]) == [] and not doc["marker"]


FAULT = "Get-TnwksRequestFault (Read-TnwksRequestFile) (Get-TnwksNow) (Get-TnwksUtcNow)"
START = NOW - timedelta(minutes=1)


def at(minutes: int) -> str:
    return local(START + timedelta(minutes=minutes))


def with_update(**change) -> dict:
    return {"updates": [{**UPDATE_A, **change}]}


def many(n: int) -> list[dict]:
    return [{**UPDATE_A, "update_id": f"0b6c1f2e-1111-4a2b-9c3d-{i:012x}"} for i in range(n)]


# The limits table of contracts-B2.md (version 2), row by row: the plan script applies the same.
LIMITS = [
    # KB: ^KB[0-9]{6,8}$
    ("kb 6 digits", with_update(kb="KB123456"), ""),
    ("kb 8 digits", with_update(kb="KB12345678"), ""),
    ("kb 5 digits", with_update(kb="KB12345"), "a KB is not KB and its number"),
    ("kb 9 digits", with_update(kb="KB123456789"), "a KB is not KB and its number"),
    ("kb lowercase", with_update(kb="kb5070001"), "a KB is not KB and its number"),
    ("kb other digits", with_update(kb="KB٥٠٧٠٠١"), "a KB is not KB and its number"),
    # Revision: 1 to 2147483647.
    ("revision 1", with_update(revision=1), ""),
    ("revision max", with_update(revision=2147483647), ""),
    ("revision 0", with_update(revision=0), "a revision is not a whole number from 1 to 2147483647"),
    ("revision above max", with_update(revision=2147483648), "a revision is not a whole number from 1 to 2147483647"),
    # Classification: required.
    ("classification null", with_update(classification=None), "an update has no classification"),
    ("classification empty", with_update(classification=" "), "an update has no classification"),
    # Release date: required, YYYY-MM-DD.
    ("release date null", with_update(release_date=None), "a release date is not YYYY-MM-DD"),
    # Cap of updates: 10, also with a config that allows more.
    ("10 updates", {"updates": many(10)}, ""),
    ("11 updates", {"updates": many(11)}, "the request lists more than 10 updates"),
    # Empty: refused, a dry run too; a WSL change alone is a list.
    ("empty", {"updates": []}, "the request lists nothing to install"),
    ("empty dry run", {"updates": [], "dry_run": True}, ""),
    ("wsl alone", {"updates": [], "wsl": {"version": "2.6.2", "msi_sha256": "b" * 64,
                                            "url": "https://github.com/microsoft/WSL/releases/download/2.6.2/x.msi"}}, ""),
    ("dry run with a list", {"dry_run": True}, ""),
    # Deadline: exactly 1 hour after the start.
    ("deadline 59 min", {"start_deadline_local": at(59)}, "the start deadline is not one hour after the start"),
    ("deadline 61 min", {"start_deadline_local": at(61)}, "the start deadline is not one hour after the start"),
    # Hard end: exactly 6 hours after the start.
    ("hard end 5h59", {"marker_hard_end_utc": f"{START + timedelta(minutes=359):%Y-%m-%dT%H:%M:%SZ}"},
     "the hard end of the marker is not 6 hours after the start"),
    ("hard end 6h01", {"marker_hard_end_utc": f"{START + timedelta(minutes=361):%Y-%m-%dT%H:%M:%SZ}"},
     "the hard end of the marker is not 6 hours after the start"),
    # Boots: 5 (the cap of the config; fewer is stricter).
    ("boots 5", {"max_boots": 5}, ""),
    ("boots 6", {"max_boots": 6}, "max_boots is not 1 to 5"),
    ("boots 0", {"max_boots": 0}, "max_boots is not 1 to 5"),
]


@needs_pwsh
@pytest.mark.parametrize(("change", "reason"), [pytest.param(c, r, id=i) for i, c, r in LIMITS])
def test_the_executor_applies_each_limit_of_the_request(tmp_path, change, reason):
    change = dict(change)
    req = request(updates=change.pop("updates", None), wsl=change.pop("wsl", None), **change)
    doc = run(tmp_path, "window", FAULT, req, config={"max_updates": 50})
    assert doc["outcome"] == reason


# --- The plan script's request, end to end ------------------------------------------------
# The plan script of the workflow (task 2.2) builds the request; the executor reads it. Skipped until
# the script and the rule files are on the branch (they come with the arm of the workflow).

PLAN_SCRIPT = ROOT / "infrastructure/ansible/scripts/windows-patch-plan.py"
RULE_SITE2 = ROOT / "infrastructure/ansible/inventory/patch-rules/site2.yml"
needs_plan_script = pytest.mark.skipif(not (PLAN_SCRIPT.exists() and RULE_SITE2.exists()),
                                       reason="the plan script and the rule files are not on this branch yet")


def plan_script(folder: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    result = subprocess.run([sys.executable, "-I", str(PLAN_SCRIPT), *args], cwd=folder, env=env,
                            capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stderr


def planned_request(folder: Path, wsl_installed: str, dry_run: bool, offer=(UPDATE_A, UPDATE_B),
                    plan_dry_run: bool | None = None) -> dict:
    """The request of the plan script for UPDATE_A and UPDATE_B, at the start time of the tests."""
    folder.mkdir(parents=True)
    offered = {"version": 1, "searched_at_utc": f"{NOW - timedelta(hours=9):%Y-%m-%dT%H:%M:%SZ}",
               "local_date": f"{NOW - timedelta(hours=9):%Y-%m-%d}", "error": None, "reboot_pending": False,
               "wsl_installed_version": wsl_installed,
               "updates": [{**u, "title": "Made-up title", "release_date": "2026-12-01", "browse_only": False,
                            "classification": "Security Updates"} for u in offer]}
    (folder / "offered.json").write_text(json.dumps(offered))
    (folder / "blocked.json").write_text("[]")
    (folder / "others.json").write_text("[]")
    date = f"{START:%Y-%m-%d}"
    plan_script(folder, "plan", "--rule", str(RULE_SITE2), "--offered", "offered.json", "--blocked", "blocked.json",
                "--host-key", "site2", "--window-date", date, "--window-start-utc", f"{START:%Y-%m-%dT%H:%M:%SZ}",
                "--plan-out", "plan.json", "--summary-out", "plan.md", "--digest-out", "digest",
                "--dry-run", "true" if (dry_run if plan_dry_run is None else plan_dry_run) else "false")
    plan_script(folder, "request", "--plan", "plan.json", "--digest", (folder / "digest").read_text().strip(),
                "--host-key", "site2", "--window-date", date, "--now-local", local(NOW - timedelta(hours=8)),
                "--not-before-local", local(START), "--deadline-local", at(60), "--others", "others.json",
                "--run-id", "123456", "--approver", "owner", "--session", "stop",
                "--dry-run", "true" if dry_run else "false", "--out", "request.json", "--summary-out", "armed.md")
    return json.loads((folder / "request.json").read_text())


@needs_pwsh
@needs_plan_script
@pytest.mark.parametrize(("wsl_installed", "dry_run", "outcome"), [
    ("3.0.5.0", False, "restarting"), ("3.0.3.0", False, "restarting"), ("3.0.5.0", True, "dry-run")])
def test_the_request_of_the_plan_script_passes_the_executor(tmp_path, wsl_installed, dry_run, outcome):
    req = planned_request(tmp_path / "plan", wsl_installed, dry_run)
    assert [u["kb"] for u in req["updates"]] == ["KB5070001", "KB5070002"]
    rule = yaml.safe_load(RULE_SITE2.read_text())
    sha = rule["wsl"]["msi_sha256"]
    assert (req["wsl"] is None) == wsl_installed.startswith(rule["wsl"]["version"] + ".")
    # Site 2 has no session check, so the request has no session.
    doc = run(tmp_path / "fault", "window", FAULT, req, session_check=False)
    assert doc["outcome"] == ""
    doc = run(tmp_path / "window", "window", "Invoke-TnwksWindow", req, session_check=False, msi_sha=sha)
    assert doc["outcome"] == outcome, doc["last"]
    assert changes(doc["calls"])[:1] == ["download KB5070001,KB5070002"]
    assert ("msi" in doc["calls"]) == (req["wsl"] is not None and not dry_run)


# The fakes of each step that a dry run with an empty list never takes: each one fails the run.
NEVER = "\n".join(f"function {name} {{ throw '{name} was called' }}" for name in (
    "Find-TnwksUpdate", "Get-TnwksListedUpdates", "Invoke-TnwksDownload", "Invoke-TnwksInstall", "Save-TnwksMsi",
    "Install-TnwksMsi", "Invoke-TnwksDrain", "Restart-TnwksHost", "Disable-ScheduledTask", "Stop-ScheduledTask"))
# The hold: whether the marker is there and the textfile shows the open window while the window sleeps.
HOLD = r"""
function Start-Sleep([int]$Seconds) {
    $prom = Join-Path $cfg.textfile_dir $cfg.textfile_name
    $open = (Test-Path -LiteralPath $prom) -and ((Get-Content -LiteralPath $prom -Raw) -match '(?m)^tnwks_windows_patch_window_open 1$')
    $global:Calls.Add("sleep $Seconds marker $(Test-Path -LiteralPath $cfg.marker_file) open $open")
}
"""


@needs_pwsh
def test_a_dry_run_with_an_empty_list_opens_and_closes_the_window_and_changes_nothing_else(tmp_path):
    req = request(updates=[], dry_run=True)
    assert req["plan_digest"] == hashlib.sha256(b"tnwks-windows-patch-plan 1\nwsl none\n").hexdigest()
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", req, setup=NEVER + "\n" + HOLD)
    assert doc["outcome"] == "dry-run", doc["last"]
    assert doc["last"]["state"] == "dry-run" and doc["last"]["reason"] == "a dry run with an empty list installs nothing"
    assert doc["last"]["dry_run"] is True and doc["last"]["updates_approved"] == 0 and doc["last"]["boots"] == 0
    # The marker was open for the hold, and the textfile showed it; it is closed; the request and the
    # trigger are cleared.
    assert "sleep 180 marker True open True" in doc["calls"] and not doc["marker"]
    assert "untrigger" in doc["calls"] and not (tmp_path / "state/request.json").exists()
    assert changes(doc["calls"]) == [] and all(doc["tasks"].values())
    assert 'tnwks_windows_patch_state{state="dry-run"} 1' in doc["textfile"]
    assert "tnwks_windows_patch_window_open 0" in doc["textfile"]
    # A real request with an empty list is still refused, before the marker.
    doc = run(tmp_path / "real", "window", "Invoke-TnwksWindow", request(updates=[]), setup=NEVER)
    assert doc["outcome"] == "aborted" and doc["last"]["reason"] == "the request lists nothing to install"
    assert not doc["marker"] and "untrigger" not in doc["calls"]


@needs_pwsh
def test_the_clear_of_a_dry_run_comes_after_the_marker_and_the_result_and_never_strands_them(tmp_path):
    req = request(updates=[], dry_run=True)
    # The clear sees no marker and the result written, and then throws.
    setup = NEVER + "\n" + HOLD + r"""
function Clear-TnwksRequest {
    $global:Calls.Add("clear marker $(Test-Path -LiteralPath $cfg.marker_file) result $(Test-Path -LiteralPath (Join-Path $cfg.state_dir 'last-result.json'))")
    throw 'the clear failed'
}
"""
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", req, setup=setup)
    assert doc["outcome"] == "dry-run" and doc["last"]["state"] == "dry-run" and not doc["marker"]
    assert "clear marker False result True" in doc["calls"]
    # A refused update of the task is logged: the request still goes, and the run ends dry-run.
    setup = NEVER + "\n" + "function Clear-TnwksWindowTrigger { throw 'refused' }"
    doc = run(tmp_path / "refused", "window", "Invoke-TnwksWindow", req, setup=setup)
    assert doc["outcome"] == "dry-run" and not doc["marker"]
    assert not (tmp_path / "refused/state/request.json").exists()
    log = next((tmp_path / "refused/state/windows").iterdir()) / "window.log"
    assert "the trigger of the window task is not cleared: refused" in log.read_text(encoding="utf-8-sig")


@needs_pwsh
@needs_plan_script
def test_the_plan_script_arms_an_empty_list_for_a_dry_run_only_and_the_executor_runs_it(tmp_path):
    req = planned_request(tmp_path / "plan", "3.0.5.0", True, offer=())
    assert req["updates"] == [] and req["wsl"] is None and req["dry_run"] is True
    assert "empty list" in (tmp_path / "plan/plan.md").read_text() and "empty list" in (tmp_path / "plan/armed.md").read_text()
    doc = run(tmp_path / "window", "window", "Invoke-TnwksWindow", req, session_check=False, setup=NEVER)
    assert doc["outcome"] == "dry-run", doc["last"]
    # The plan of a dry run, then a real request of it: `request` refuses it.
    with pytest.raises(AssertionError, match="nothing to arm"):
        planned_request(tmp_path / "real", "3.0.5.0", False, offer=(), plan_dry_run=True)


@needs_pwsh
def test_more_than_ten_updates_or_a_driver_never_install(tmp_path):
    many = [{**UPDATE_A, "update_id": f"0b6c1f2e-1111-4a2b-9c3d-{i:012x}"} for i in range(11)]
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(updates=many))
    assert doc["outcome"] == "aborted" and doc["last"]["reason"] == "the request lists more than 10 updates"
    assert changes(doc["calls"]) == []
    # A listed update that Windows gives as a driver stops at the download, before the drain.
    setup = "function Find-TnwksUpdate([string]$Id, [int64]$Revision) { [pscustomobject]@{ Identity = [pscustomobject]@{ UpdateID = $Id; RevisionNumber = $Revision }; KBArticleIDs = @('5070001', '5070002'); Type = 2 } }"
    doc = run(tmp_path / "driver", "window", "Invoke-TnwksWindow", request(), setup=setup)
    assert doc["outcome"] == "aborted" and "is not a software update" in doc["last"]["reason"]
    assert changes(doc["calls"]) == [] and not doc["marker"]


@needs_pwsh
def test_an_expired_request_stops_with_no_change(tmp_path):
    start = NOW - timedelta(hours=2)
    req = request(start=start)
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", req)
    assert doc["outcome"] == "expired" and doc["last"]["state"] == "expired"
    assert changes(doc["calls"]) == [] and not doc["marker"]
    assert 'tnwks_windows_patch_state{state="expired"} 1' in doc["textfile"]


@needs_pwsh
def test_a_used_window_id_and_an_open_marker_are_refused_and_keep_the_earlier_record(tmp_path):
    req = request()
    used = tmp_path / "state/windows" / req["window_id"]
    used.mkdir(parents=True)
    (used / "state.json").write_text('{"state": "done"}')
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", req)
    assert doc["outcome"] == "refused" and changes(doc["calls"]) == []
    assert doc["state"] == {"state": "done"} and doc["last"] is None
    # Another window's marker: refused, and no window folder.
    other = tmp_path / "other"
    (other / "state").mkdir(parents=True)
    (other / "state/window.open").write_text('{"version": 1, "window_id": "2026-12-01-1", "hard_end_utc": "2026-12-08T09:00:00Z"}')
    doc = run(other, "window", "Invoke-TnwksWindow", request())
    assert doc["outcome"] == "refused" and doc["windows"] == [] and changes(doc["calls"]) == []


@needs_pwsh
def test_a_session_on_site_1_stops_the_window_unless_the_request_says_end(tmp_path):
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(), session=True)
    assert doc["outcome"] == "aborted" and "user session" in doc["last"]["reason"]
    assert changes(doc["calls"]) == []
    doc = run(tmp_path / "end", "window", "Invoke-TnwksWindow", request(session="end"), session=True)
    assert doc["outcome"] == "restarting"
    # A host with no session check (site 2) takes session null, and only null.
    doc = run(tmp_path / "s2", "window", "Invoke-TnwksWindow", request(session=None), session=True, session_check=False)
    assert doc["outcome"] == "restarting"
    doc = run(tmp_path / "s2stop", "window", "Invoke-TnwksWindow", request(), session_check=False)
    assert doc["outcome"] == "aborted" and doc["last"]["reason"] == "session is set for a host with no session check"
    # A local time with another offset than the host is refused. The host runs Windows PowerShell 5.1,
    # whose ConvertFrom-Json keeps the time as text; PowerShell 7 here makes a DateTime of it, so the
    # test sets the text itself.
    other = request()["not_before_local"].replace("+00:00", "-08:00")
    setup = f"$r = Read-TnwksRequestFile; $r.not_before_local = '{other}'"
    doc = run(tmp_path / "offset", "window", "Get-TnwksRequestFault $r (Get-TnwksNow) (Get-TnwksUtcNow)", request(), setup=setup)
    assert doc["outcome"] == "a local time of the request has another offset than the host"


@needs_pwsh
def test_a_pending_restart_stops_the_window_before_the_marker(tmp_path):
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(), pending=[True])
    assert doc["outcome"] == "aborted" and doc["last"]["reason"] == "a restart is pending"
    assert changes(doc["calls"]) == [] and not doc["marker"]


# --- The window: what it does ------------------------------------------------------------

@needs_pwsh
def test_the_window_installs_only_the_listed_updates_then_drains_and_restarts(tmp_path):
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request())
    assert doc["outcome"] == "restarting"
    # UPDATE_C is offered on the host and not in the request: never downloaded, never installed.
    assert changes(doc["calls"]) == [
        "download KB5070001,KB5070002", "install KB5070001,KB5070002",
        *[f"disable {t}" for t in DRAIN], "start tnwks-wsl-stop-account", "restart"]
    assert doc["marker"] and doc["state"]["state"] == "restarting" and doc["state"]["boots"] == 1
    assert doc["state"]["drained"] == DRAIN
    assert not any(doc["tasks"][t] for t in DRAIN)
    assert "tnwks_windows_patch_window_open 1" in doc["textfile"]


@needs_pwsh
def test_the_resume_restarts_while_windows_needs_it_then_verifies_and_restores(tmp_path):
    run(tmp_path, "window", "Invoke-TnwksWindow", request())
    # The drained state after the boot.
    setup = "foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }; $global:Hcs = 0"
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(), setup=setup, pending=[True])
    assert doc["outcome"] == "restarting" and doc["state"]["boots"] == 2 and doc["marker"]
    assert changes(doc["calls"]) == ["restart"]
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(), setup=setup)
    assert doc["outcome"] == "done", doc["last"]
    assert changes(doc["calls"]) == [*[f"enable {t}" for t in DRAIN], *[f"start {t}" for t in START_AFTER]]
    assert not doc["marker"]
    assert doc["last"]["state"] == "done" and doc["last"]["updates_installed"] == 2 and doc["last"]["boots"] == 2
    assert doc["last"]["approved_update_ids"] == [UPDATE_A["update_id"], UPDATE_B["update_id"]]
    assert doc["last"]["updates_approved"] == 2 and doc["last"]["updates_skipped"] == 0
    assert doc["last"]["dry_run"] is False and doc["last"]["run_id"] == "123456" and doc["last"]["approver"] == "owner"
    # The soak of the other host reads the installed list of the last window that ended done.
    done = json.loads((tmp_path / "state/last-done.json").read_text())
    assert done == {"version": 1, "window_id": doc["last"]["window_id"], "state": "done", "ended_utc": doc["last"]["ended_utc"],
                    "installed": [{k: u[k] for k in ("update_id", "revision", "kb")} for u in (UPDATE_A, UPDATE_B)]}
    assert 'tnwks_windows_patch_state{state="done"} 1' in doc["textfile"]
    assert "tnwks_windows_patch_window_open 0" in doc["textfile"]
    # A resume with no marker does nothing.
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(), setup=setup)
    assert doc["outcome"] == "no-action" and changes(doc["calls"]) == []


@needs_pwsh
def test_the_cap_of_boots_ends_the_window_failed_and_restores(tmp_path):
    run(tmp_path, "window", "Invoke-TnwksWindow", request(max_boots=1))
    setup = "foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }; $global:Hcs = 0"
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(max_boots=1), setup=setup, pending=[True])
    assert doc["outcome"] == "failed" and "cap of boots" in doc["last"]["reason"]
    assert "restart" not in doc["calls"] and not doc["marker"]
    assert all(doc["tasks"][t] for t in DRAIN)


@needs_pwsh
def test_a_boot_with_less_memory_restarts_once_more(tmp_path):
    run(tmp_path, "window", "Invoke-TnwksWindow", request())
    setup = "foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }; $global:Hcs = 0"
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(), setup=setup, memory=32)
    assert doc["outcome"] == "restarting" and doc["state"]["memory_restart"] is True
    # Once only: a second boot with less memory ends failed, restored.
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(), setup=setup, memory=32)
    assert doc["outcome"] == "failed" and "less memory" in doc["last"]["reason"] and not doc["marker"]


@needs_pwsh
def test_a_dry_run_stops_after_the_download(tmp_path):
    # The marker stays for the hold, so two scrapes see the open window.
    setup = "function Start-Sleep([int]$Seconds) { $global:Calls.Add(\"sleep $Seconds marker $(Test-Path -LiteralPath $cfg.marker_file)\") }"
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(dry_run=True), setup=setup)
    assert doc["outcome"] == "dry-run" and doc["last"]["state"] == "dry-run"
    assert changes(doc["calls"]) == ["download KB5070001,KB5070002"] and not doc["marker"]
    assert "sleep 180 marker True" in doc["calls"]


# --- The hard end of the marker -------------------------------------------------------------
# The host play fails a host past the hard end and the runbook says to restore: from then on the
# window drains nothing and restarts nothing.

LATE = "$global:Now = $global:Now.AddHours(7)"


@needs_pwsh
@pytest.mark.parametrize(("late_in", "where"), [("Invoke-TnwksDownload", "install"), ("Invoke-TnwksInstall", "drain")])
def test_the_window_past_the_hard_end_installs_or_drains_nothing_and_never_restarts(tmp_path, late_in, where):
    setup = (f"function {late_in}($Listed) {{ $global:Calls.Add('{late_in}'); {LATE}; @($Listed | ForEach-Object {{ 2 }}) }}")
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(), setup=setup)
    assert doc["outcome"] == "failed" and doc["last"]["reason"] == f"the hard end of the marker passed before the {where}"
    assert "restart" not in doc["calls"] and not any(c.split(" ")[0] in ("disable", "msi") for c in doc["calls"])
    assert all(doc["tasks"][t] for t in DRAIN) and not doc["marker"]
    if where == "install":
        assert "Invoke-TnwksInstall" not in doc["calls"] and "install" not in " ".join(doc["calls"])


@needs_pwsh
def test_the_resume_past_the_hard_end_never_restarts_and_restores(tmp_path):
    run(tmp_path, "window", "Invoke-TnwksWindow", request())
    # The hard end passes while the resume waits for the update work.
    setup = ("foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }; $global:Hcs = 0\n"
             f"function Test-TnwksUpdateBusy {{ {LATE}; $false }}")
    doc = run(tmp_path, "resume", "Invoke-TnwksResume", request(), setup=setup, pending=[True])
    assert doc["outcome"] == "failed" and doc["last"]["reason"] == "the hard end of the marker passed before the restart"
    assert "restart" not in doc["calls"] and doc["state"]["boots"] == 1
    assert all(doc["tasks"][t] for t in DRAIN) and not doc["marker"]


WSL = {"version": "2.6.2", "url": "https://github.com/microsoft/WSL/releases/download/2.6.2/wsl.2.6.2.0.x64.msi",
       "msi_sha256": "b" * 64}


@needs_pwsh
def test_the_wsl_msi_installs_only_with_the_sha256_of_the_request(tmp_path):
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(wsl=WSL), msi_sha="c" * 64)
    assert doc["outcome"] == "aborted" and "another SHA-256" in doc["last"]["reason"]
    assert "msi" not in doc["calls"] and not any(c.startswith("install") for c in doc["calls"])
    assert not any(c.startswith("disable") for c in doc["calls"]) and not doc["marker"]
    doc = run(tmp_path / "ok", "window", "Invoke-TnwksWindow", request(wsl=WSL), msi_sha="b" * 64)
    assert doc["outcome"] == "restarting"
    calls = changes(doc["calls"])
    assert calls.index("start tnwks-wsl-stop-account") < calls.index("msi") < calls.index("restart")
    # A WSL MSI from another place is no valid request.
    other = {**WSL, "url": "https://example.invalid/wsl.msi"}
    doc = run(tmp_path / "url", "window", "Invoke-TnwksWindow", request(wsl=other), msi_sha="b" * 64)
    assert doc["outcome"] == "aborted" and changes(doc["calls"]) == []


OLD_TEXTFILE = "# TYPE tnwks_windows_patch_window_open gauge\ntnwks_windows_patch_window_open 0\n"


@needs_pwsh
@pytest.mark.parametrize(("before", "now", "aborts"), [
    # The textfile showed another version, or none: WSL changed outside a window.
    ("3.0.5.0", "'2.6.1.0'", True),
    ("none", "'2.6.1.0'", True),
    ("2.6.1.0", "$null", True),
    # The same version: no change.
    ("2.6.1.0", "'2.6.1.0'", False),
    # No last version (no textfile, or one from before the series): no change.
    (None, "'2.6.1.0'", False),
    ("old", "'2.6.1.0'", False),
    # A read of WSL that fails is no change.
    ("3.0.5.0", "throw 'access denied'", False),
])
def test_the_precheck_stops_a_window_when_wsl_changed_since_the_last_textfile(tmp_path, before, now, aborts):
    """The first write of a window shows the version of now. Before it, the precheck compares it
    with the version of the textfile: a change and a request with no WSL stop the window before
    its marker, and the textfile shows the change with no window open."""
    prom = tmp_path / "textfile/tnwks_windows_patch.prom"
    prom.parent.mkdir(parents=True)
    if before == "old":
        prom.write_text(OLD_TEXTFILE)
    elif before is not None:
        prom.write_text(OLD_TEXTFILE + f'tnwks_windows_patch_wsl_version_info{{version="{before}"}} 1\n')
    setup = f"function Get-TnwksWslVersion {{ {now} }}"
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(dry_run=True), setup=setup)
    if aborts:
        assert doc["outcome"] == "aborted" and doc["last"]["reason"] == "WSL changed outside a window"
        assert changes(doc["calls"]) == [] and not doc["marker"] and doc["state"]["state"] == "aborted"
        assert "tnwks_windows_patch_window_open 0" in doc["textfile"]
        version = "none" if now == "$null" else "2.6.1.0"
        assert f'tnwks_windows_patch_wsl_version_info{{version="{version}"}} 1' in doc["textfile"]
    else:
        assert doc["outcome"] == "dry-run", doc["last"]


@needs_pwsh
def test_a_request_with_a_wsl_change_is_not_stopped_by_a_change_of_wsl(tmp_path):
    prom = tmp_path / "textfile/tnwks_windows_patch.prom"
    prom.parent.mkdir(parents=True)
    prom.write_text(OLD_TEXTFILE + 'tnwks_windows_patch_wsl_version_info{version="3.0.5.0"} 1\n')
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(wsl=WSL, dry_run=True), msi_sha="b" * 64)
    assert doc["outcome"] == "dry-run", doc["last"]


@needs_pwsh
def test_the_last_version_of_wsl_is_read_back_from_its_escaped_label(tmp_path):
    prom = tmp_path / "textfile/tnwks_windows_patch.prom"
    prom.parent.mkdir(parents=True)
    prom.write_text(OLD_TEXTFILE + 'tnwks_windows_patch_wsl_version_info{version="a\\"b\\\\c\\nd"} 1\n')
    doc = run(tmp_path, "status", "Read-TnwksTextfileWsl")
    assert doc["outcome"] == 'a"b\\c\nd'


@needs_pwsh
def test_a_failed_install_restores_with_no_restart(tmp_path):
    setup = "function Invoke-TnwksInstall($Listed) { $global:Calls.Add('install x'); @(2, 5) }"
    doc = run(tmp_path, "window", "Invoke-TnwksWindow", request(), setup=setup)
    assert doc["outcome"] == "failed" and doc["last"]["updates_failed"] == 1
    assert not (tmp_path / "state/last-done.json").exists()
    assert "restart" not in doc["calls"] and not any(c.startswith("disable") for c in doc["calls"])
    assert not doc["marker"]


# --- The restore, the plan and the status --------------------------------------------------

@needs_pwsh
def test_the_restore_refuses_while_a_window_holds_the_lock_or_its_task_runs(tmp_path):
    marker = tmp_path / "state/window.open"
    marker.parent.mkdir(parents=True)
    marker.write_text('{"version": 1, "window_id": "2026-12-08-1", "hard_end_utc": "2026-12-08T09:00:00Z"}')
    setup = (f"$held = [IO.File]::Open({ps_quote(str(tmp_path / 'state/window.lock'))}, 'OpenOrCreate', 'ReadWrite', 'None')\n"
             "foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }")
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode", setup=setup)
    assert doc["outcome"] == "refused" and changes(doc["calls"]) == [] and doc["marker"]
    setup = "$global:Tasks['tnwks-patch-resume'].State = 'Running'"
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode", setup=setup)
    assert doc["outcome"] == "refused" and changes(doc["calls"]) == [] and doc["marker"]
    # Free: a marker with no window folder enables the whole drain list and starts the keepalive.
    setup = "foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }; $global:Hcs = 0"
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode", setup=setup)
    assert doc["outcome"] == "done" and not doc["marker"]
    assert changes(doc["calls"]) == [*[f"enable {t}" for t in DRAIN], *[f"start {t}" for t in START_AFTER]]


def hold_lock(tmp_path: Path) -> str:
    return f"$global:Held = [IO.File]::Open({ps_quote(str(tmp_path / 'state/window.lock'))}, 'OpenOrCreate', 'ReadWrite', 'None')\n"


@needs_pwsh
def test_the_status_takes_no_lock_while_a_window_is_open(tmp_path):
    """The window and its resume need the lock; the status leaves it to them while the marker
    exists, and writes nothing."""
    marker = tmp_path / "state/window.open"
    marker.parent.mkdir(parents=True)
    marker.write_text('{"version": 1, "window_id": "2026-12-08-1", "hard_end_utc": "2026-12-08T09:00:00Z"}')
    # A lock taken, or a read of the history, would show.
    setup = ("function Enter-TnwksLock { $global:Calls.Add('lock'); $true }\n"
             "function Get-TnwksHistory { throw 'the status read the history' }")
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", setup=setup)
    assert doc["outcome"] == "no-action" and doc["calls"] == [] and doc["textfile"] == ""
    assert not (tmp_path / "state/status.json").exists()


@needs_pwsh
@pytest.mark.parametrize("who", ["the window", "the resume"])
def test_the_window_and_the_resume_wait_for_a_lock_held_for_a_moment(tmp_path, who):
    """The status may hold the lock for a moment: the window and the resume try again every 2
    seconds, and go on once it is free."""
    (tmp_path / "state").mkdir()
    setup = hold_lock(tmp_path) + r"""
function Start-Sleep([int]$Seconds) {
    $global:Calls.Add("sleep $Seconds")
    if ($global:Calls.Count -ge 3) { $global:Held.Dispose() }
}
"""
    doc = run(tmp_path, "window", f"Enter-TnwksLockWait '{who}'", setup=setup)
    assert doc["outcome"] == "True" and doc["calls"] == ["sleep 2", "sleep 2", "sleep 2"]
    log = (tmp_path / "state/executor.log").read_text(encoding="utf-8-sig")
    assert f"{who} waits for the lock: 0 of 120 seconds" in log and f"{who} waits for the lock: 4 of 120 seconds" in log


@needs_pwsh
def test_the_window_and_the_resume_refuse_after_the_bound_of_the_wait(tmp_path):
    (tmp_path / "state").mkdir()
    setup = hold_lock(tmp_path) + "function Start-Sleep([int]$Seconds) { $global:Calls.Add(\"sleep $Seconds\") }"
    doc = run(tmp_path, "window", "Enter-TnwksLockWait 'the window'", setup=setup, config={"lock_wait_seconds": 6})
    assert doc["outcome"] == "False" and doc["calls"] == ["sleep 2", "sleep 2", "sleep 2"]
    # With no bound in the config, no wait.
    doc = run(tmp_path, "window", "Enter-TnwksLockWait 'the window'", setup=setup, config={"lock_wait_seconds": None})
    assert doc["outcome"] == "False" and doc["calls"] == []


def test_the_window_and_the_resume_take_the_lock_with_the_wait():
    main = SCRIPT.read_text().split("# --- Main ---", 1)[1]
    assert "(Enter-TnwksLockWait 'the window')" in main and "(Enter-TnwksLockWait 'the resume')" in main
    assert "Enter-TnwksLock)" not in main
    assert DEFAULTS["windows_patch_lock_wait_seconds"] == 120
    assert VARS["windows_patch_config"]["lock_wait_seconds"] == "{{ windows_patch_lock_wait_seconds | int }}"


@needs_pwsh
def test_the_restore_waits_between_the_boots_of_a_window(tmp_path):
    run(tmp_path, "window", "Invoke-TnwksWindow", request())
    drained = "foreach ($t in $global:TaskNames) { $global:Tasks[$t].Enabled = $false }; $global:Hcs = 0\n"
    # Just after the restart: the host still runs, and nothing holds the lock or runs.
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode", setup=drained)
    assert doc["outcome"] == "refused" and changes(doc["calls"]) == [] and doc["marker"]
    # 20 minutes on, the host booted 5 minutes ago and its resume did not start yet.
    later = drained + ("$global:Now = $global:Now.AddMinutes(20)\n"
                       "function Get-TnwksBootTime { $global:Now.ToUniversalTime().AddMinutes(-5) }")
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode", setup=later)
    assert doc["outcome"] == "refused" and changes(doc["calls"]) == [] and doc["marker"]
    # The boot was 10 minutes ago or more, with no resume: the restore goes on.
    later = drained + ("$global:Now = $global:Now.AddMinutes(30)\n"
                       "function Get-TnwksBootTime { $global:Now.ToUniversalTime().AddMinutes(-15) }")
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode", setup=later)
    assert doc["outcome"] == "done" and not doc["marker"] and doc["last"]["state"] == "failed"
    assert changes(doc["calls"]) == [*[f"enable {t}" for t in DRAIN], *[f"start {t}" for t in START_AFTER]]


@needs_pwsh
def test_the_restore_with_no_marker_changes_nothing(tmp_path):
    doc = run(tmp_path, "restore", "Invoke-TnwksRestoreMode")
    assert doc["outcome"] == "no-action" and changes(doc["calls"]) == []


PLAN_SETUP = r"""
function New-Coll($items) {
    $c = [pscustomobject]@{ Items = @($items) }
    $c | Add-Member -MemberType ScriptProperty -Name Count -Value { $this.Items.Count } -Force
    $c | Add-Member -MemberType ScriptMethod -Name Item -Value { param($i) $this.Items[$i] }
    $c
}
function Get-TnwksUpdateSession {
    $s = [pscustomobject]@{}
    $s | Add-Member -MemberType ScriptMethod -Name CreateUpdateSearcher -Value {
        $r = [pscustomobject]@{}
        $r | Add-Member -MemberType ScriptMethod -Name Search -Value {
            param($q) $global:Calls.Add("search $q")
            $u = [pscustomobject]@{ Identity = [pscustomobject]@{ UpdateID = '0B6C1F2E-1111-4A2B-9C3D-000000000001'; RevisionNumber = 200 }
                KBArticleIDs = @('5070001'); Title = 'x'; Categories = (New-Coll @([pscustomobject]@{ Name = 'Security Updates'; Type = 'UpdateClassification' }))
                LastDeploymentChangeTime = [datetime]'2026-11-10'; BrowseOnly = $false; IsHidden = $false; IsDownloaded = $false; Type = 1 }
            [pscustomobject]@{ Updates = (New-Coll @($u)) }
        }
        $r
    }
    $s
}
"""


@needs_pwsh
def test_the_plan_searches_and_writes_the_offered_list_and_nothing_else(tmp_path):
    doc = run(tmp_path, "plan", "Invoke-TnwksPlan", setup=PLAN_SETUP)
    assert doc["outcome"] == "done" and changes(doc["calls"]) == []
    assert doc["calls"] == ["search IsInstalled=0 and IsHidden=0 and Type='Software'"]
    raw = (tmp_path / "state/offered.json").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    offered = json.loads(raw)
    assert set(offered) == {"version", "searched_at_utc", "local_date", "error", "reboot_pending",
                            "wsl_installed_version", "updates"}
    assert offered["version"] == 1 and offered["error"] is None and offered["local_date"] == f"{NOW:%Y-%m-%d}"
    assert offered["searched_at_utc"] == f"{NOW:%Y-%m-%dT%H:%M:%S}Z" and offered["wsl_installed_version"] == "2.6.1.0"
    assert offered["updates"] == [{"update_id": UPDATE_A["update_id"], "revision": 200, "kb": "KB5070001", "title": "x",
                                   "classification": "Security Updates", "release_date": "2026-11-10",
                                   "browse_only": False}]
    # While a window is open, the plan searches nothing and says why.
    (tmp_path / "state/window.open").write_text("{}")
    doc = run(tmp_path, "plan", "Invoke-TnwksPlan", setup=PLAN_SETUP)
    assert doc["outcome"] == "refused" and doc["calls"] == []
    offered = json.loads((tmp_path / "state/offered.json").read_text())
    assert offered["error"] == "a patch window is open" and offered["updates"] == []


@needs_pwsh
def test_the_status_counts_only_installs_in_no_approved_list_and_not_defender(tmp_path):
    state = tmp_path / "state"
    (state / "windows/2026-12-01-1").mkdir(parents=True)
    (state / "windows/2026-12-01-1/request.json").write_text(json.dumps(request(window_id="2026-12-01-1")))
    (state / "windows/2026-12-01-1/state.json").write_text('{"version": 1, "install_started_utc": "2026-12-01T03:05:00Z"}')
    # A request that aborted before its install approves nothing: its update installed out of a window counts.
    unapproved = {**UPDATE_C, "update_id": "ffffffff-0000-0000-0000-000000000002"}
    (state / "windows/2026-11-30-1").mkdir(parents=True)
    (state / "windows/2026-11-30-1/request.json").write_text(json.dumps(request(window_id="2026-11-30-1", updates=[unapproved])))
    (state / "windows/2026-11-30-1/state.json").write_text('{"version": 1, "state": "aborted", "install_started_utc": null}')
    (state / "baseline.json").write_text('{"version": 1, "since_utc": "2026-11-20T00:00:00Z"}')
    setup = r"""
function Get-TnwksHistory {
    $d = $global:Now.ToUniversalTime()
    @([pscustomobject]@{ update_id = '0b6c1f2e-1111-4a2b-9c3d-000000000001'; title = 'a'; date_utc = $d; operation = 1; result = 2; categories = @() },
      [pscustomobject]@{ update_id = 'ffffffff-0000-0000-0000-000000000001'; title = 'Security Intelligence Update (KB2267602)'; date_utc = $d; operation = 1; result = 2; categories = @('Definition Updates') },
      [pscustomobject]@{ update_id = 'ffffffff-0000-0000-0000-000000000002'; title = 'unapproved'; date_utc = $d; operation = 1; result = 2; categories = @() },
      [pscustomobject]@{ update_id = 'ffffffff-0000-0000-0000-000000000003'; title = 'failed'; date_utc = $d; operation = 1; result = 4; categories = @() },
      [pscustomobject]@{ update_id = 'ffffffff-0000-0000-0000-000000000004'; title = 'before the baseline'; date_utc = $d.AddDays(-30); operation = 1; result = 2; categories = @() })
}
"""
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", setup=setup)
    assert doc["outcome"] == "done" and changes(doc["calls"]) == []
    assert "tnwks_windows_patch_unapproved_installs 1" in doc["textfile"]
    # The textfile names the unapproved install by its title, and nothing else: no update id, and
    # no title of an approved or a Defender install.
    assert 'tnwks_windows_patch_unapproved_install_info{title="unapproved"} 1' in doc["textfile"]
    assert "KB" not in doc["textfile"] and "0b6c1f2e" not in doc["textfile"] and "ffffffff" not in doc["textfile"]
    status = json.loads((state / "status.json").read_text(encoding="utf-8-sig"))
    assert status["unapproved_installs"] == 1 and status["unapproved_titles"] == ["unapproved"]
    # A staged request that waits for its window: armed.
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", request(), setup=setup)
    assert 'tnwks_windows_patch_state{state="armed"} 1' in doc["textfile"] and doc["windows"] == ["2026-11-30-1", "2026-12-01-1"]


@needs_pwsh
def test_the_status_keeps_the_first_ten_distinct_titles_and_counts_each_install(tmp_path):
    """The count holds every unapproved install. status.json and the textfile name the first 10
    distinct titles, newest first, each 120 characters at most, with no control character, and
    the textfile escapes them as label values. A null entry of the history, a null category list
    and a request with a null list of updates count nothing and break nothing."""
    state = tmp_path / "state"
    (state / "windows/2026-12-01-1").mkdir(parents=True)
    (state / "windows/2026-12-01-1/request.json").write_text(json.dumps(request(window_id="2026-12-01-1", updates=None) | {"updates": None}))
    (state / "windows/2026-12-01-1/state.json").write_text('{"version": 1, "install_started_utc": "2026-12-01T03:05:00Z"}')
    (state / "baseline.json").write_text('{"version": 1, "since_utc": "2026-11-20T00:00:00Z"}')
    setup = r"""
function Get-TnwksHistory {
    $d = $global:Now.ToUniversalTime()
    $out = @()
    $out += [pscustomobject]@{ update_id = 'aaaaaaaa-0000-0000-0000-000000000000'; title = "9NAAAAAAAAAA-Quote`"and\back`nslash"; date_utc = $d; operation = 1; result = 2; categories = $null }
    $out += [pscustomobject]@{ update_id = 'aaaaaaaa-0000-0000-0000-000000000001'; title = ('L' * 200); date_utc = $d; operation = 1; result = 2; categories = @() }
    # The same title again (the Store installs one package for each architecture): counted, named once.
    $out += [pscustomobject]@{ update_id = 'aaaaaaaa-0000-0000-0000-000000000002'; title = ('L' * 200); date_utc = $d; operation = 1; result = 3; categories = $null }
    $out += $null
    $out += [pscustomobject]@{ update_id = 'ffffffff-0000-0000-0000-000000000001'; title = 'Security Intelligence Update (KB2267602)'; date_utc = $d; operation = 1; result = 2; categories = $null }
    for ($i = 1; $i -le 12; $i++) {
        $out += [pscustomobject]@{ update_id = ('bbbbbbbb-0000-0000-0000-{0:d12}' -f $i); title = "  title $i  "; date_utc = $d.AddMinutes(-$i); operation = 1; result = 2; categories = @() }
    }
    $out
}
"""
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", setup=setup)
    assert doc["outcome"] == "done" and changes(doc["calls"]) == []
    status = json.loads((state / "status.json").read_text(encoding="utf-8-sig"))
    # 3 + 12 installs: the null entry and the Defender client count nothing.
    assert status["unapproved_installs"] == 15
    titles = ['9NAAAAAAAAAA-Quote"and\\back slash', "L" * 120] + [f"title {i}" for i in range(1, 9)]
    assert status["unapproved_titles"] == titles
    assert "tnwks_windows_patch_unapproved_installs 15" in doc["textfile"]
    info = [line for line in doc["textfile"].splitlines() if line.startswith("tnwks_windows_patch_unapproved_install_info{")]
    assert info[0] == 'tnwks_windows_patch_unapproved_install_info{title="9NAAAAAAAAAA-Quote\\"and\\\\back slash"} 1'
    assert info[1] == f'tnwks_windows_patch_unapproved_install_info{{title="{"L" * 120}"}} 1'
    assert info[2:] == [f'tnwks_windows_patch_unapproved_install_info{{title="title {i}"}} 1' for i in range(1, 9)]
    assert doc["textfile"].count("# TYPE tnwks_windows_patch_unapproved_install_info gauge") == 1
    # A count of 0 writes no title and no info series.
    (state / "baseline.json").write_text('{"version": 1, "since_utc": "2026-12-09T00:00:00Z"}')
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", setup=setup)
    status = json.loads((state / "status.json").read_text(encoding="utf-8-sig"))
    assert status["unapproved_installs"] == 0 and status["unapproved_titles"] == []
    assert "tnwks_windows_patch_unapproved_install_info" not in doc["textfile"]


@needs_pwsh
def test_the_status_counts_the_store_installs_apart_by_their_service_id(tmp_path):
    """An entry of the history whose service id is the Store's (in any case, with or without
    braces) is a Store install: counted and named apart. An entry with no service id ($null, as
    Windows Update leaves it empty, or no such property) and one of another service count as
    unapproved. A null entry counts nothing."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "baseline.json").write_text('{"version": 1, "since_utc": "2026-11-20T00:00:00Z"}')
    setup = r"""
function Get-TnwksHistory {
    $d = $global:Now.ToUniversalTime()
    $out = @()
    $out += [pscustomobject]@{ update_id = 'cccccccc-0000-0000-0000-000000000001'; title = 'no service'; date_utc = $d; operation = 1; result = 2; categories = @(); service_id = $null }
    $out += [pscustomobject]@{ update_id = 'cccccccc-0000-0000-0000-000000000002'; title = 'empty service'; date_utc = $d; operation = 1; result = 2; categories = @(); service_id = '' }
    $out += [pscustomobject]@{ update_id = 'cccccccc-0000-0000-0000-000000000003'; title = 'no such property'; date_utc = $d; operation = 1; result = 2; categories = @() }
    $out += [pscustomobject]@{ update_id = 'cccccccc-0000-0000-0000-000000000004'; title = 'other service'; date_utc = $d; operation = 1; result = 2; categories = @(); service_id = '8b24b027-1dee-babb-9a95-3517dfb9c552' }
    $out += $null
    $out += [pscustomobject]@{ update_id = 'dddddddd-0000-0000-0000-000000000001'; title = '9NSTORE00001-App'; date_utc = $d; operation = 1; result = 2; categories = @(); service_id = '855e8a7c-ecb4-4ca3-b045-1dfa50104289' }
    $out += [pscustomobject]@{ update_id = 'dddddddd-0000-0000-0000-000000000002'; title = '9NSTORE00002-Framework'; date_utc = $d; operation = 1; result = 3; categories = $null; service_id = '{855E8A7C-ECB4-4CA3-B045-1DFA50104289}' }
    # A Store install that failed is no install.
    $out += [pscustomobject]@{ update_id = 'dddddddd-0000-0000-0000-000000000003'; title = '9NSTORE00003-Failed'; date_utc = $d; operation = 1; result = 4; categories = @(); service_id = '855e8a7c-ecb4-4ca3-b045-1dfa50104289' }
    $out
}
"""
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", setup=setup)
    assert doc["outcome"] == "done" and changes(doc["calls"]) == []
    status = json.loads((state / "status.json").read_text(encoding="utf-8-sig"))
    assert status["unapproved_installs"] == 4
    assert status["unapproved_titles"] == ["no service", "empty service", "no such property", "other service"]
    assert status["store_installs"] == 2 and status["store_titles"] == ["9NSTORE00001-App", "9NSTORE00002-Framework"]
    lines = doc["textfile"].splitlines()
    assert "tnwks_windows_patch_unapproved_installs 4" in lines and "tnwks_windows_patch_store_installs 2" in lines
    assert [line for line in lines if line.startswith("tnwks_windows_patch_store_install_info{")] == [
        'tnwks_windows_patch_store_install_info{title="9NSTORE00001-App"} 1',
        'tnwks_windows_patch_store_install_info{title="9NSTORE00002-Framework"} 1']
    assert not any(line.startswith("tnwks_windows_patch_unapproved_install_info{") and "9NSTORE" in line for line in lines)
    # With no Store service id in the config, every install counts as unapproved.
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", setup=setup, config={"store_service_id": ""})
    status = json.loads((state / "status.json").read_text(encoding="utf-8-sig"))
    assert status["unapproved_installs"] == 6 and status["store_installs"] == 0 and status["store_titles"] == []
    assert "tnwks_windows_patch_store_installs 0" in doc["textfile"].splitlines()
    assert "tnwks_windows_patch_store_install_info" not in doc["textfile"]


@needs_pwsh
def test_a_status_json_from_before_the_store_count_writes_zero_store_installs(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "status.json").write_text('{"version": 1, "unapproved_installs": 3, "unapproved_titles": ["a"]}')
    doc = run(tmp_path, "status", "Write-TnwksTextfile")
    lines = doc["textfile"].splitlines()
    assert "tnwks_windows_patch_unapproved_installs 3" in lines and "tnwks_windows_patch_store_installs 0" in lines
    assert 'tnwks_windows_patch_unapproved_install_info{title="a"} 1' in lines
    assert "tnwks_windows_patch_store_install_info" not in doc["textfile"]
    # And with no status.json at all.
    (state / "status.json").unlink()
    lines = run(tmp_path, "status", "Write-TnwksTextfile")["textfile"].splitlines()
    assert "tnwks_windows_patch_unapproved_installs 0" in lines and "tnwks_windows_patch_store_installs 0" in lines


def real_function(name: str) -> str:
    """The text of one function of the executor, to put back over a fake of FAKES."""
    text = SCRIPT.read_text()
    start = text.index(f"function {name} ")
    return text[start:text.index("\nfunction ", start) + 1]


@needs_pwsh
@pytest.mark.parametrize(("fake", "series"), [
    ("function Get-TnwksWslVersion { '3.0.5.0' }", 'tnwks_windows_patch_wsl_version_info{version="3.0.5.0"} 1'),
    ("function Get-TnwksWslVersion { ' 3.0.5.0 ' }", 'tnwks_windows_patch_wsl_version_info{version="3.0.5.0"} 1'),
    # No version in the file: none.
    ("function Get-TnwksWslVersion { $null }", 'tnwks_windows_patch_wsl_version_info{version="none"} 1'),
    ("function Get-TnwksWslVersion { '' }", 'tnwks_windows_patch_wsl_version_info{version="none"} 1'),
    # The real read with no WSL service file: none.
    ("real", 'tnwks_windows_patch_wsl_version_info{version="none"} 1'),
    # A read that fails writes no series, and the textfile still is written.
    ("function Get-TnwksWslVersion { throw 'access denied' }", None),
])
def test_the_textfile_has_the_version_of_wsl(tmp_path, fake, series):
    setup = real_function("Get-TnwksWslVersion") if fake == "real" else fake
    assert not (tmp_path / "wslservice.exe").exists()
    doc = run(tmp_path, "status", "Write-TnwksTextfile", setup=setup)
    info = [line for line in doc["textfile"].splitlines() if line.startswith("tnwks_windows_patch_wsl_version_info")]
    assert info == ([series] if series else [])
    assert "tnwks_windows_patch_unapproved_installs 0" in doc["textfile"]


def test_the_store_service_id_is_a_value_of_the_role_config():
    """The service id of the Store is one value: the default of the role, which the config of the
    executor carries. The executor holds no service id of its own."""
    assert DEFAULTS["windows_patch_store_service_id"] == STORE_SERVICE
    assert VARS["windows_patch_config"]["store_service_id"] == "{{ windows_patch_store_service_id }}"
    assert STORE_SERVICE not in SCRIPT.read_text().lower()
    assert "$cfg.store_service_id" in SCRIPT.read_text()


@needs_pwsh
def test_the_status_marks_a_request_that_expired_with_no_start(tmp_path):
    start = NOW - timedelta(hours=2)
    req = request(start=start)
    (tmp_path / "state").mkdir()
    (tmp_path / "state/baseline.json").write_text('{"version": 1, "since_utc": "2026-11-20T00:00:00Z"}')
    doc = run(tmp_path, "status", "Invoke-TnwksStatus", req, setup="function Get-TnwksHistory { @() }")
    assert doc["last"]["state"] == "expired" and changes(doc["calls"]) == []


# --- The text of the executor -------------------------------------------------------------

def test_the_read_of_the_compute_systems_is_the_compactions_word_for_word():
    text = COMPACT.read_text()
    copy = text[text.index("$TnwksHcsSource = @'"):text.index("# --- END compute systems")]
    assert copy.strip() in SCRIPT.read_text()


def test_the_executor_never_starts_wsl_or_a_process_in_the_distro():
    text = SCRIPT.read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    code = code[code.index("[CmdletBinding()]"):]
    for word in ("wsl.exe", "& wsl", "Start-Process wsl", "-FilePath wsl", "--exec", "--distribution"):
        assert word not in code, word
    assert not re.search(r"(?im)^\s*wsl\b", code)
    # WSL stops only through the stop task of the account that owns the distro, and starts only
    # through the start tasks of the drain list (the keepalive).
    assert "Start-ScheduledTask -TaskName $drain.stop_task" in code
    # Updates install only through the listed collection, after the checks of the request.
    window = code[code.index("function Invoke-TnwksWindow {"):code.index("function Read-TnwksWindowOfMarker {")]
    assert window.index("Get-TnwksRequestFault") < window.index("Get-TnwksListedUpdates") < window.index("Invoke-TnwksInstall $listed")
    assert code.count("CreateUpdateInstaller()") == 1 and code.count("Invoke-TnwksInstall ") == 1


def test_the_textfile_has_each_series_of_appendix_e():
    text = SCRIPT.read_text()
    for name in ("tnwks_windows_patch_window_open", "tnwks_windows_patch_state", "tnwks_windows_patch_last_end_timestamp_seconds",
                 "tnwks_windows_patch_last_done_timestamp_seconds", "tnwks_windows_patch_updates_", "tnwks_windows_patch_boots",
                 "tnwks_windows_patch_outage_seconds", "tnwks_windows_patch_unapproved_installs"):
        assert f"'{name}" in text or f'"{name}' in text, name


# --- The role: the tasks that it registers --------------------------------------------------

DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
VARS = yaml.safe_load((ROLE / "vars/main.yml").read_text())


TASK_NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
# The order of the elements of Settings in the export of a registered task (read on the hosts).
SETTINGS_ORDER = ["DisallowStartIfOnBatteries", "StopIfGoingOnBatteries", "Enabled", "ExecutionTimeLimit",
                  "MultipleInstancesPolicy", "StartWhenAvailable", "IdleSettings", "UseUnifiedSchedulingEngine"]


@ansible_render.no_ansible
def test_the_window_task_is_disabled_with_no_trigger_until_a_valid_request(tmp_path):
    template = str(ROLE / "templates/patch-task.xml.j2")
    values = {**DEFAULTS, **VARS}
    expressions = {
        f"{item}_{valid}": f"lookup('ansible.builtin.template', {template!r}, template_vars={{'item': {item!r}, "
                           f"'windows_patch_request': {{'valid': {valid}, 'not_before_local': '2026-12-08T02:59:00', "
                           f"'start_deadline_local': '2026-12-08T03:29:00'}}}})"
        for item in ("window", "resume", "plan", "status", "restore") for valid in (True, False)}
    out = ansible_render.render(tmp_path, {"h": values}, ["h"], expressions)["h"]
    off = out["window_False"]
    assert "<Enabled>false</Enabled>" in off and "<Triggers />" in off and "TimeTrigger" not in off
    on = out["window_True"]
    assert "<Enabled>" not in on and "<StartBoundary>2026-12-08T02:59:00</StartBoundary>" in on
    assert "<EndBoundary>2026-12-08T03:29:00</EndBoundary>" in on and "<ExecutionTimeLimit>PT6H</ExecutionTimeLimit>" in on
    for item in ("resume", "plan", "status", "restore"):
        # A request changes only the window task.
        assert out[f"{item}_True"] == out[f"{item}_False"]
        assert "<Enabled>false</Enabled>" not in out[f"{item}_True"]
    assert "<BootTrigger>" in out["resume_True"] and "<Triggers />" in out["plan_True"] and "<Triggers />" in out["restore_True"]
    # The status task: 15 minutes after each boot, and each hour from its start, with no end, so a
    # change of WSL shows in the textfile within the hour. The elements are in the order that
    # Task Scheduler writes back.
    triggers = ET.fromstring(out["status_True"].split("?>", 1)[-1]).find(f"{{{TASK_NS}}}Triggers")
    assert [t.tag.split("}")[1] for t in triggers] == ["BootTrigger", "TimeTrigger"]
    assert triggers[0].findtext(f"{{{TASK_NS}}}Delay") == "PT15M"
    timed = triggers[1]
    assert [c.tag.split("}")[1] for c in timed] == ["StartBoundary", "Repetition"]
    assert timed.findtext(f"{{{TASK_NS}}}StartBoundary") == "2026-12-01T07:15:00"
    repetition = timed.find(f"{{{TASK_NS}}}Repetition")
    assert [c.tag.split("}")[1] for c in repetition] == ["Interval"]
    assert repetition.findtext(f"{{{TASK_NS}}}Interval") == "PT1H"
    # A missed hourly run is not caught up: the next one comes within the hour.
    assert "StartWhenAvailable" not in out["status_True"]
    for text in out.values():
        assert "<UserId>S-1-5-18</UserId>" in text and "-Mode " in text
        assert "C:\\ProgramData\\tnwks-patch\\Invoke-TnwksPatchWindow.ps1" in text
    # The module compares the text of the task with the text that Task Scheduler writes back
    # (Export-ScheduledTask), so each element of Settings is in the place that Task Scheduler gives it:
    # in another place, each check would report a change.
    for key, text in out.items():
        settings = ET.fromstring(text.split("?>", 1)[-1]).find(f"{{{TASK_NS}}}Settings")
        names = [child.tag.split("}")[1] for child in settings]
        assert names == [n for n in SETTINGS_ORDER if n in names], key
        assert set(names) <= set(SETTINGS_ORDER), key


def test_the_role_holds_while_a_window_is_open_and_checks_the_executors_hash():
    tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    assert tasks[0]["ansible.builtin.include_tasks"] == "marker.yml"
    block = tasks[1]
    assert block["when"] == "not windows_patch_marker.present"
    names = [next(k for k in t if "." in k or k.startswith("tnwks_")) for t in block["block"]]
    register = next(t for t in block["block"] if "tnwks_win_scheduled_task" in t)
    assert register["tnwks_win_scheduled_task"]["hold_marker"] == "{{ windows_patch_marker_file }}"
    assert register["loop"] == ["window", "resume", "plan", "status", "restore"]
    assert names[-1] == "ansible.builtin.assert" and "windows_patch_script_sha256" in block["block"][-1]["ansible.builtin.assert"]["that"]
    # Each read of the role changes nothing, in check mode too.
    for t in block["block"]:
        if t.get("check_mode") is False:
            assert "$Ansible.Changed = $false" in t["ansible.windows.win_powershell"]["script"]
            assert "ShouldProcess" not in t["ansible.windows.win_powershell"]["script"]


def test_the_folder_of_the_executor_lets_only_system_and_the_administrators_read_it():
    block = yaml.safe_load((ROLE / "tasks/main.yml").read_text())[1]["block"]
    calls = [t["tnwks_win_dir_acl"] for t in block if "tnwks_win_dir_acl" in t]
    assert calls == [{"path": "{{ windows_patch_dir }}", "readers": "none", "items": "reset"}]
    # Each file of the executor, its state and its windows is below it.
    for name, value in DEFAULTS.items():
        if name.endswith(("_file", "_dir")) and name not in ("windows_patch_dir", "windows_patch_textfile_dir"):
            assert value.startswith(("{{ windows_patch_dir }}\\", "{{ windows_patch_state_dir }}\\")), name


def test_the_role_runs_nothing_as_system_through_become():
    # The executor runs as SYSTEM only through its scheduled tasks; no task of the role uses runas.
    for path in sorted((ROLE / "tasks").glob("*.yml")):
        text = path.read_text()
        assert "become" not in text and "runas" not in text, path.name


# --- Windows PowerShell 5.1 ---------------------------------------------------------------
# The tasks run the executor in Windows PowerShell 5.1 (powershell.exe), and win_powershell runs the
# scripts of the role there too. The tests run PowerShell 7, so a syntax, a parameter or an API of
# PowerShell 7 or .NET Core alone would pass here and fail on the host.

PS7_SCAN = r"""
param([string]$Dir)
$found = New-Object System.Collections.Generic.List[string]
$params = @('Parallel', 'AsHashtable', 'DateKind', 'AsByteStream', 'SkipCertificateCheck', 'NoProxy', 'AsArray', 'EscapeHandling')
foreach ($file in @(Get-ChildItem -LiteralPath $Dir -File)) {
    $text = [IO.File]::ReadAllText($file.FullName)
    $tokens = $null; $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseInput($text, [ref]$tokens, [ref]$errors)
    foreach ($e in @($errors)) { $found.Add("parse: $($e.Message)") }
    $nodes = $ast.FindAll({ $true }, $true)
    foreach ($n in $nodes) {
        $kind = $n.GetType().Name
        if ($kind -in @('TernaryExpressionAst', 'PipelineChainAst')) { $found.Add($kind) }
        if ($kind -eq 'BinaryExpressionAst' -and "$($n.Operator)" -eq 'QuestionQuestion') { $found.Add('??') }
        if ($kind -eq 'AssignmentStatementAst' -and "$($n.Operator)" -eq 'QuestionQuestionEquals') { $found.Add('??=') }
        if ($kind -in @('MemberExpressionAst', 'InvokeMemberExpressionAst', 'IndexExpressionAst') -and $n.NullConditional) { $found.Add('?.') }
        if ($kind -eq 'CommandParameterAst' -and $n.ParameterName -in $params) { $found.Add("-$($n.ParameterName)") }
        if ($kind -eq 'NamedBlockAst' -and "$($n.BlockKind)" -eq 'Clean') { $found.Add('clean block') }
    }
}
[Console]::Out.Write((ConvertTo-Json -Compress @($found)))
"""
# APIs of .NET Core or PowerShell 7 that .NET Framework 4.x and 5.1 do not have.
PS7_APIS = ("::HashData(", "UnixEpoch", "::GetRelativePath(", "[Math]::Clamp(", "utf8NoBOM", "$PSStyle", "Get-Error",
            "Join-String", "Test-Json", "ConvertTo-CliXml", "[Text.Encoding]::Latin1", "Split-Path -Extension",
            "Get-Content -AsByteStream", "[System.Text.Json", "Remove-Alias", "ForEach-Object -Parallel")


PATCH_PLAY = ROOT / "infrastructure/ansible/playbooks/windows-patch.yml"


def win_powershell_scripts(tasks) -> list[tuple[str, str]]:
    """The scripts of the win_powershell tasks in a list of tasks or plays, blocks included."""
    out = []
    for t in tasks or []:
        script = (t.get("ansible.windows.win_powershell") or {}).get("script")
        if script:
            out.append((t["name"], script))
        for key in ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks"):
            out += win_powershell_scripts(t.get(key))
    return out


def ps_texts() -> dict[str, str]:
    """Each PowerShell text that runs on the host for windows_patch: the executor, the scripts of the
    role's win_powershell tasks and of the patch play, and the module that registers its tasks."""
    out = {"executor": SCRIPT.read_text(), "module": (ROOT / "infrastructure/ansible/playbooks/library/tnwks_win_scheduled_task.ps1").read_text()}
    for path in [*sorted((ROLE / "tasks").glob("*.yml")), PATCH_PLAY]:
        for name, script in win_powershell_scripts(yaml.safe_load(path.read_text())):
            out[f"{path.name}: {name}"] = script
    return out


def scan_ps7(texts: list[str], where: Path, scan: str = PS7_SCAN) -> list[str]:
    where.mkdir(parents=True)
    for i, text in enumerate(texts):
        (where / f"{i}.ps1").write_text(text)
    body = f"$s = {{ {scan} }}\n& $s -Dir {ps_quote(str(where))}"
    result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-EncodedCommand",
                             base64.b64encode(body.encode("utf-16le")).decode()],
                            check=False, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1] or "[]")


@needs_pwsh
def test_the_powershell_of_the_host_has_no_syntax_of_powershell_7(tmp_path):
    for i, (name, text) in enumerate(ps_texts().items()):
        assert scan_ps7([text], tmp_path / f"host{i}") == [], name
    # The scan finds each one.
    samples = ["$a = $b ? 1 : 2", "$a = $b ?? 1", "$a ??= 1", "${a}?.Name", "Get-Item x && Get-Item y",
               "1..2 | ForEach-Object -Parallel { $_ }", "'{}' | ConvertFrom-Json -AsHashtable",
               "function f { clean { } }"]
    for i, sample in enumerate(samples):
        assert scan_ps7([sample], tmp_path / f"sample{i}") != [], sample


# --- The scripts that start a task of the role and wait for its end ------------------------
# The plan search of the patch play, the plan read of the role, and its restore. Task Scheduler as a
# fake that knows only the text of a registered task name, as the real one: an object in place of the
# name fails with "The system cannot find the file specified".

TASK_FAKES = r"""
$global:Registered = @{}
function Test-Registered([object]$TaskName) {
    if ($TaskName -isnot [string] -or -not $global:Registered.ContainsKey($TaskName)) { throw 'The system cannot find the file specified. (0x80070002)' }
}
function Get-ScheduledTask([object]$TaskName, $ErrorAction) {
    Test-Registered $TaskName
    [pscustomobject]@{ TaskName = $TaskName; State = $global:Registered[$TaskName].State; Triggers = @() }
}
function Get-ScheduledTaskInfo([object]$TaskName) {
    Test-Registered $TaskName
    $t = $global:Registered[$TaskName]
    [pscustomobject]@{ LastRunTime = $t.LastRunTime; LastTaskResult = $t.LastTaskResult }
}
function Start-ScheduledTask([object]$TaskName) {
    Test-Registered $TaskName
    $global:Registered[$TaskName].LastRunTime = (Get-Date).AddSeconds(1)
    $global:Started.Add($TaskName)
}
function Start-Sleep { }
$global:Started = New-Object System.Collections.Generic.List[string]
"""


def run_wait_script(tmp_path: Path, script: str, params: dict, task: str) -> dict:
    body = f"""
$ErrorActionPreference = 'Stop'
{TASK_FAKES}
$global:Registered[{ps_quote(task)}] = @{{ State = 'Ready'; LastRunTime = [datetime]'2026-01-01'; LastTaskResult = 0 }}
$Ansible = [pscustomobject]@{{ Changed = $true }}
$params = @{{ {"; ".join(f"{k} = {ps_quote(str(v))}" for k, v in params.items())} }}
$out = @(& ([scriptblock]::Create({ps_quote(script)})) @params)
[Console]::Out.Write((ConvertTo-Json -Depth 4 -Compress @{{ started = @($global:Started); out = $out.Count }}))
"""
    result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-EncodedCommand",
                             base64.b64encode(body.encode("utf-16le")).decode()],
                            check=False, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr + result.stdout[-2000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


def script_of(path: Path, name: str) -> str:
    return dict(win_powershell_scripts(yaml.safe_load(path.read_text())))[name]


@needs_pwsh
@pytest.mark.parametrize(("path", "name", "task"), [
    (PATCH_PLAY, "Search the offered updates as SYSTEM", "tnwks-patch-plan"),
    (ROLE / "tasks/plan.yml", "Start the plan task and read the offered list", "tnwks-patch-plan"),
    (ROLE / "tasks/restore.yml", "Start the restore task and wait for its end", "tnwks-patch-restore"),
])
def test_the_scripts_that_start_a_task_wait_for_it_by_its_name(tmp_path, path, name, task):
    offered = tmp_path / "offered.json"
    offered.write_text(json.dumps({"version": 1, "searched_at_utc": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
                                   "error": None, "updates": []}))
    params = {"Task": task, "WaitSeconds": 60}
    params.update({"Log": str(tmp_path / "executor.log")} if "restore" in name else {"Offered": str(offered)})
    doc = run_wait_script(tmp_path, script_of(path, name), params, task)
    assert doc["started"] == [task]


def all_tasks(tasks) -> list[dict]:
    out = []
    for t in tasks or []:
        out.append(t)
        for key in ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks"):
            out += all_tasks(t.get(key))
    return out


def test_a_delegated_task_of_the_patch_play_that_may_skip_names_a_host_when_its_fact_is_not_set():
    # Ansible templates delegate_to before it reads `when`: a skipped task whose host is a fact set
    # under the same condition fails with "is undefined" (the plan of a host with no soak).
    for t in all_tasks(yaml.safe_load(PATCH_PLAY.read_text())):
        target = str(t.get("delegate_to", ""))
        if "{{" in target and "when" in t and target != "{{ item }}":
            assert "default(" in target, t["name"]


# PowerShell names of variables ignore case: `$task = Get-ScheduledTask -TaskName $Task` overwrites the
# parameter $Task with the task object, and the next `-TaskName $Task` names no task. In each scope (the
# script, or one function), the scan reports a name spelled in two cases, and in a script with a
# param() block, an assignment to one of its parameters.
CASE_SCAN = r"""
param([string]$Dir)
$found = New-Object System.Collections.Generic.List[string]
$automatic = @('true', 'false', 'null', '_', 'psitem', 'args', 'input', 'this', 'matches', 'error', 'lastexitcode',
    'pscmdlet', 'psboundparameters', 'psscriptroot', 'pscommandpath', 'host', 'home', 'pid', 'ansible')
function Get-Name($v) {
    $path = $v.VariablePath
    if (-not $path.IsUnqualified -and -not $path.IsLocal) { return $null }
    $name = $path.UserPath -replace '^(?i)local:', ''
    if ($automatic -contains $name.ToLowerInvariant()) { return $null }
    $name
}
function Get-Scope($node) {
    # The nearest function, or the script.
    $p = $node.Parent
    while ($p -and $p -isnot [System.Management.Automation.Language.FunctionDefinitionAst]) { $p = $p.Parent }
    if ($p) { $p.Extent.StartOffset } else { -1 }
}
foreach ($file in @(Get-ChildItem -LiteralPath $Dir -File)) {
    $tokens = $null; $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
    $spellings = @{}
    foreach ($v in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.VariableExpressionAst] }, $true)) {
        $name = Get-Name $v
        if (-not $name) { continue }
        $key = "$(Get-Scope $v) $($name.ToLowerInvariant())"
        if (-not $spellings.ContainsKey($key)) { $spellings[$key] = New-Object System.Collections.Generic.HashSet[string] }
        [void]$spellings[$key].Add($name)
    }
    foreach ($k in $spellings.Keys) {
        if ($spellings[$k].Count -gt 1) { $found.Add("two cases: $(@($spellings[$k]) -join ' ')") }
    }
    $params = @()
    if ($ast.ParamBlock) { $params = @($ast.ParamBlock.Parameters | ForEach-Object { $_.Name.VariablePath.UserPath.ToLowerInvariant() }) }
    foreach ($a in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] }, $true)) {
        if ((Get-Scope $a) -ne -1) { continue }
        $left = $a.Left
        while ($left -is [System.Management.Automation.Language.ConvertExpressionAst]) { $left = $left.Child }
        if ($left -is [System.Management.Automation.Language.VariableExpressionAst]) {
            $name = Get-Name $left
            if ($name -and $params -contains $name.ToLowerInvariant()) { $found.Add("assigns the parameter: $name") }
        }
    }
}
[Console]::Out.Write((ConvertTo-Json -Compress @($found)))
"""


@needs_pwsh
def test_no_script_of_the_host_overwrites_a_parameter_or_spells_a_name_in_two_cases(tmp_path):
    for i, (name, text) in enumerate(ps_texts().items()):
        if name == "module":
            continue  # Only the hold of the module is new.
        assert scan_ps7([text], tmp_path / f"host{i}", CASE_SCAN) == [], name
    # The scan finds the bug of the plan search, and each case of it.
    samples = [
        ("param([string]$Task)\n$before = (Get-ScheduledTaskInfo -TaskName $Task).LastRunTime\n"
         "$task = Get-ScheduledTask -TaskName $Task\n$info = Get-ScheduledTaskInfo -TaskName $Task"),
        "param([string]$Task)\n$Task = 'x'",
        "param([string]$Task)\n[string]$TASK = 'x'",
        "function f([string]$Name) { $name = 'x'; $Name }",
        "$Value = 1; $value",
    ]
    for i, sample in enumerate(samples):
        assert scan_ps7([sample], tmp_path / f"sample{i}", CASE_SCAN) != [], sample
    # And not one name in two functions, or the same spelling.
    fine = ["function f([string]$Name) { $Name } function g { $name = 1; $name }", "param([string]$Task)\n$t = $Task"]
    for i, sample in enumerate(fine):
        assert scan_ps7([sample], tmp_path / f"fine{i}", CASE_SCAN) == [], sample


def test_the_powershell_of_the_host_uses_no_api_of_powershell_7_or_net_core():
    for name, text in ps_texts().items():
        if name == "module":
            continue  # Only the hold of the module is new; its other parts run on the hosts today.
        for api in PS7_APIS:
            assert api not in text, (name, api)
        # Windows PowerShell 5.1 reads a file with no BOM in the ANSI code page; PowerShell 7 in UTF-8.
        for line in text.splitlines():
            if "Get-Content" in line:
                assert "-Encoding UTF8" in line, (name, line)


# --- Counts of a list that can be $null ----------------------------------------------------
# @($x).Count is 1 when $x is $null, in Windows PowerShell 5.1 and in PowerShell 7: a task with
# no trigger has Triggers $null, and @($task.Triggers).Count read 1 trigger there. A count takes
# the items that are not $null (@($x | Where-Object { $null -ne $_ }).Count) or checks $null first.

# Each @(...).Count whose inside can not be $null, with the reason.
NULL_SAFE_COUNTS = {
    "Get-TnwksComputeSystem": "the function writes @($systems | Where-Object { $null -ne $_ }): no $null item",
    "$acl.GetAccessRules($true, $false, $sid)": "GetAccessRules gives a collection, never $null",
}


def array_counts(text: str) -> list[str]:
    """The inside of each @(...).Count in a PowerShell text."""
    out = []
    start = text.find("@(")
    while start != -1:
        depth, i = 0, start + 1
        while i < len(text):
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            if depth == 0:
                break
            i += 1
        if text.startswith(".Count", i + 1):
            out.append(text[start + 2:i])
        start = text.find("@(", start + 2)
    return out


def test_no_count_of_a_list_that_can_be_null():
    texts = dict(ps_texts())
    texts["dir acl module"] = (ROOT / "infrastructure/ansible/playbooks/library/tnwks_win_dir_acl.ps1").read_text()
    found = 0
    for name, text in texts.items():
        for inside in array_counts(text):
            found += 1
            if "Where-Object" in inside:
                continue
            assert inside in NULL_SAFE_COUNTS, (name, f"@({inside}).Count is 1 when {inside} is $null")
    assert found > 10
    # The scan finds the bug of the cancel's trigger read, and leaves a filtered count.
    assert array_counts("if ($registered -and @($registered.Triggers).Count) { throw 'x' }") == ["$registered.Triggers"]
    assert array_counts("@($x | Where-Object { $null -ne $_ }).Count; @(f (g)).Count -gt 0; @(h)") == [
        "$x | Where-Object { $null -ne $_ }", "f (g)"]


@needs_pwsh
@pytest.mark.parametrize(("triggers", "throws"), [
    ("$null", False),
    ("@()", False),
    ("@([pscustomobject]@{ StartBoundary = '2026-12-10T03:00:00' })", True),
    ("missing", False),
])
def test_the_cancel_reads_no_trigger_on_a_task_with_none(triggers, throws):
    """The cancel's read of the window task: Get-ScheduledTask gives Triggers $null for a
    task with no trigger. That is no trigger; one trigger fails the read."""
    script = script_of(PATCH_PLAY, "Read that the window task has no trigger")
    task = "$null" if triggers == "missing" else (
        f"[pscustomobject]@{{ TaskName = 'tnwks-patch-window'; State = 'Disabled'; Triggers = {triggers} }}")
    body = f"""
$ErrorActionPreference = 'Stop'
function Get-ScheduledTask([object]$TaskName, [object]$ErrorAction) {{ {task} }}
$Ansible = [pscustomobject]@{{ Changed = $true }}
$failed = $false
try {{ & ([scriptblock]::Create({ps_quote(script)})) -Task 'tnwks-patch-window' | Out-Null }} catch {{ $failed = $_.Exception.Message }}
[Console]::Out.Write((ConvertTo-Json -Compress @{{ failed = $failed; changed = $Ansible.Changed }}))
"""
    result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-EncodedCommand",
                             base64.b64encode(body.encode("utf-16le")).decode()],
                            check=False, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr + result.stdout[-2000:]
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert out["changed"] is False
    if throws:
        assert out["failed"] == "the window task still has a trigger"
    else:
        assert out["failed"] is False
