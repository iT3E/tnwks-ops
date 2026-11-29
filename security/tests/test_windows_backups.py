"""The host folder of the backups of the distro (roles windows_backups and wsl_backups).

The distro writes the switch config and the copy of the gdrive-sync export to
C:\\ProgramData\\tnwks-backups, and Google Drive for desktop, in the session of the owner's
account, syncs the folder both ways (docs/operations/backups.md). Only SYSTEM, the
Administrators, the owner's account and the account of the distro may read it, since the
switch config holds secrets. The owner's account may change and delete all of it. The
account of the distro makes and changes files in the folder of each backup, and makes no
folder. These tests read the calls of the folder module, the paths
of the scripts, and the values as Ansible renders them for both sites.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path

import ansible_render
import yaml
from test_wsl_start_unelevated import MODULE, needs_pwsh, pwsh
from winacl import ACL_FAKES

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = ROOT / "infrastructure/ansible"
ROLES = ANSIBLE / "roles"
INVENTORY = ANSIBLE / "inventory"
ROLE = ROLES / "windows_backups"
DISTRO = ROLES / "wsl_backups"
DEFAULTS = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
TASKS = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
SYSTEM = "S-1-5-18"
ADMINS = "S-1-5-32-544"
USERS = "S-1-5-32-545"


def call(name: str) -> dict:
    task = next(t for t in TASKS if t["name"] == name)
    return {**task["tnwks_win_dir_acl"], **({"loop": task["loop"]} if "loop" in task else {})}


def windows_path(name: str) -> str:
    """A path of the defaults with each {{ backups_* }} it names put in."""
    value = DEFAULTS[name]
    while (match := re.search(r"\{\{ (backups_\w+) \}\}", value)):
        value = value.replace(match[0], DEFAULTS[match[1]])
    return value


def test_the_owner_changes_the_folder_and_the_folder_of_the_copy_and_the_distro_reads_them():
    for name, path, keep in (
            ("Backups folder", "{{ backups_dir }}", ["{{ backups_aruba_dir }}", "{{ backups_gdrive_dir }}"]),
            ("Folder of the gdrive-sync copy", "{{ backups_gdrive_dir }}", "{{ backups_gdrive_subdir_paths }}")):
        assert call(name) == {"path": path, "readers": "none", "reader": "{{ backups_writers }}",
                              "editor": ["{{ backups_editor }}"], "items": "reset", "keep": keep}, name


def test_the_distro_writes_only_to_the_folder_of_each_backup():
    assert call("Folders that the distro writes the backups to") == {
        "path": "{{ item }}", "readers": "none", "writer": "{{ backups_writers }}",
        "editor": ["{{ backups_editor }}"], "loop": "{{ backups_writer_dirs }}"}
    writers = [t for t in TASKS if "writer" in t.get("tnwks_win_dir_acl", {})]
    assert len(writers) == 1


def test_the_owner_changes_each_folder_of_the_tree_and_no_other():
    """Google Drive for desktop syncs the tree both ways, so the owner's account is an editor of
    each folder with rules of its own, and of no folder outside the tree (the status script)."""
    editors = [t["name"] for t in TASKS if "editor" in t.get("tnwks_win_dir_acl", {})]
    assert editors == ["Backups folder", "Folder of the gdrive-sync copy",
                       "Folders that the distro writes the backups to"]
    assert "editor" not in call("Folder of the status script")


def test_the_folder_is_under_programdata_and_each_folder_below_has_a_call():
    assert DEFAULTS["backups_dir"] == "C:\\ProgramData\\tnwks-backups"
    assert windows_path("backups_aruba_dir") == "C:\\ProgramData\\tnwks-backups\\aruba"
    assert windows_path("backups_gdrive_dir") == "C:\\ProgramData\\tnwks-backups\\nfs-gdrive-sync"
    assert DEFAULTS["backups_gdrive_subdirs"] == ["unifi"]


def test_the_scripts_of_the_distro_write_to_the_folders_of_the_role():
    aruba = (DISTRO / "files/tnwks-aruba-backup.sh").read_text()
    dest = re.search(r'^DEST="\$\{DEST:-([^}]*)\}"$', aruba, re.MULTILINE)[1]
    automount = "/mnt/c/" + windows_path("backups_aruba_dir")[3:].replace("\\", "/")
    assert dest == automount
    sync = (DISTRO / "files/tnwks-gdrive-sync.sh").read_text()
    assert re.search(r"^DRIVE_FOLDER='([^']*)'$", sync, re.MULTILINE)[1] == windows_path("backups_gdrive_dir")


def test_no_backup_mounts_a_personal_drive_or_makes_its_host_folder():
    aruba = (DISTRO / "files/tnwks-aruba-backup.sh").read_text()
    sync = (DISTRO / "files/tnwks-gdrive-sync.sh").read_text()
    for text in (aruba, sync):
        assert "/mnt/g" not in text and "My Drive" not in text and "sudo" not in text
    # The account of the distro may make no folder on the host: no mkdir into it.
    assert "mkdir" not in aruba
    assert re.findall(r"mkdir[^\n]*", sync) == ['mkdir -p "$D/drive" "$D/nfs"']


def test_the_scripts_parse():
    for name in ("tnwks-aruba-backup.sh", "tnwks-gdrive-sync.sh"):
        run = subprocess.run(["bash", "-n", str(DISTRO / "files" / name)], capture_output=True, text=True, check=False)
        assert run.returncode == 0, run.stderr


def test_the_owner_changes_the_tree_by_a_variable_of_its_own():
    assert DEFAULTS["backups_editor"] == "{{ backups_owner_account }}"
    assert "backups_reader" not in DEFAULTS
    site1 = yaml.safe_load((INVENTORY / "host_vars/DESKTOP-HKE05KI/main.yml").read_text())
    assert site1["backups_owner_account"] == "{{ wsl_move_present_account }}"
    guard = TASKS[0]
    assert guard["ansible.builtin.assert"]["that"] == "backups_owner_account | default('') | length > 0"


def test_the_windows_play_makes_the_folder_where_the_distro_has_the_timers():
    play = yaml.safe_load((ANSIBLE / "playbooks/windows-host.yml").read_text())
    hosts = next(p for p in play if p["hosts"] == "windows_hosts")
    role = next(r for r in hosts["roles"] if r["role"] == "windows_backups")
    assert role == {"role": "windows_backups", "when": "backups_enabled | bool", "tags": ["backups"]}
    distro = yaml.safe_load((DISTRO / "defaults/main.yml").read_text())
    assert distro["wsl_backups_timers"] == ["tnwks-gdrive-sync", "tnwks-aruba-backup"]
    site2 = yaml.safe_load((INVENTORY / "host_vars/WSL-02-ubuntu/main.yml").read_text())
    assert site2["wsl_backups_timers"] == []
    site1 = yaml.safe_load((INVENTORY / "host_vars/DESKTOP-HKE05KI-ubuntu/main.yml").read_text())
    assert "wsl_backups_timers" not in site1


@needs_pwsh  # In the job of the pwsh tests, which runs ansible-playbook too.
@ansible_render.no_ansible
def test_the_values_as_ansible_renders_them_on_each_site_and_phase(tmp_path):
    """Site 1 has the timers (the default of wsl_backups) and site 2 none. The owner's
    account changes the tree, the account that owns the distro writes, both accounts while the move
    runs, and the paths of the folders keep their backslashes."""
    windows = yaml.safe_load((INVENTORY / "group_vars/windows_hosts.yml").read_text())
    hosts = {
        "site1-ubuntu": {"wsl_distro_windows_host": "site1"},
        "site1-move-ubuntu": {"wsl_distro_windows_host": "site1-move"},
        "site2-ubuntu": {"wsl_distro_windows_host": "site2", "wsl_backups_timers": []},
    }
    phases = {"site1": ("done", True), "site1-move": ("move", True), "site2": ("off", False)}
    for name, (phase, move) in phases.items():
        hosts[name] = {**DEFAULTS, "backups_owner_account": "owner1", "wsl_move": move, "wsl_move_done": phase == "done",
                       "wsl_move_phase": windows["wsl_move_phase"], "wsl_move_present_account": "adult1",
                       "wsl_move_new_account": "distro1", "ansible_user": "admin1",
                       "windows_desktop_user": ("{{ wsl_move_new_account if wsl_move_phase == 'done' "
                                                "else wsl_move_present_account }}" if move else "adult1")}
    out = ansible_render.render(tmp_path, hosts, list(phases), {
        "enabled": "backups_enabled | bool", "editor": "backups_editor", "writers": "backups_writers",
        "dirs": "backups_writer_dirs", "keep": "backups_gdrive_subdir_paths", "status": "backups_status_folders"},
        groups={"wsl_distros": ["site1-ubuntu", "site1-move-ubuntu", "site2-ubuntu"]})
    dirs = ["C:\\ProgramData\\tnwks-backups\\aruba", "C:\\ProgramData\\tnwks-backups\\nfs-gdrive-sync\\unifi"]
    status = ["aruba", "nfs-gdrive-sync/unifi"]
    assert out["site1"] == {"enabled": True, "editor": "owner1", "writers": ["distro1"], "dirs": dirs, "keep": dirs[1:],
                            "status": status}
    assert out["site1-move"] == {"enabled": True, "editor": "owner1", "writers": ["adult1", "distro1"],
                                 "dirs": dirs, "keep": dirs[1:], "status": status}
    assert out["site2"]["enabled"] is False


READER = "S-1-5-21-7-7-7-1001"
KID = "S-1-5-21-7-7-7-1002"


def run_reader(writers: list[str], readers: list[str], check: bool = False, editors: list[str] | None = None) -> dict:
    """The logic of tnwks_win_dir_acl with readers none, named readers and editors, with the fakes of winacl.py."""
    text = MODULE.read_text()
    logic = text[text.index("# --- BEGIN logic"):text.index("# --- END logic")]
    encoded = base64.b64encode(logic.encode()).decode()
    names = lambda items: "@(" + ", ".join(f"'{i}'" for i in items) + ")"
    body = ACL_FAKES + f"""
. ([scriptblock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}'))))
$script:Have = New-TestAcl $true '{ADMINS}' @()
$thrown = $null; $changed = $null
try {{ $changed = Invoke-TnwksDirAcl -Path 'C:\\ProgramData\\x' -Writer {names(writers)} -Check ${str(check).lower()} -Readers 'none' -Reader {names(readers)} -Editor {names(editors or [])} }}
catch {{ $thrown = $_.Exception.Message }}
$sets = @($script:Calls | Where-Object {{ $_ -is [hashtable] }} | ForEach-Object {{ @{{ rules = @(Get-TestKeys $_.Acl.Rules) }} }})
[Console]::Out.Write((ConvertTo-Json -Depth 5 -Compress @{{ changed = $changed; thrown = $thrown; sets = $sets }}))
"""
    return json.loads(pwsh(body).stdout.splitlines()[-1])


ALL = "ContainerInherit, ObjectInherit"
BASE = [f"{SYSTEM}|FullControl|{ALL}|None", f"{ADMINS}|FullControl|{ALL}|None"]


@needs_pwsh
def test_a_named_reader_reads_the_folder_and_all_below_it_and_users_do_not():
    # The fakes translate kid1 to ...-1002 and each other name to ...-1001.
    out = run_reader([], ["adult1"])
    assert out["thrown"] is None and out["changed"] is True
    assert sorted(out["sets"][0]["rules"]) == sorted(BASE + [f"{READER}|ReadAndExecute, Synchronize|{ALL}|None"])
    assert not any(rule.startswith(USERS) for rule in out["sets"][0]["rules"])


@needs_pwsh
def test_a_reader_that_writes_gets_only_the_rules_of_a_writer():
    out = run_reader(["kid1"], ["adult1", "kid1"])
    assert sorted(out["sets"][0]["rules"]) == sorted(BASE + [
        f"{READER}|ReadAndExecute, Synchronize|{ALL}|None",
        f"{KID}|WriteData, ReadAndExecute, Synchronize|None|None",
        f"{KID}|Modify, Synchronize|ObjectInherit|InheritOnly"])


@needs_pwsh
def test_an_editor_changes_the_folder_and_all_below_it_and_a_writer_keeps_its_rules():
    out = run_reader(["kid1"], ["kid1"], editors=["adult1"])
    assert out["thrown"] is None and out["changed"] is True
    assert sorted(out["sets"][0]["rules"]) == sorted(BASE + [
        f"{READER}|Modify, Synchronize|{ALL}|None",
        f"{KID}|WriteData, ReadAndExecute, Synchronize|None|None",
        f"{KID}|Modify, Synchronize|ObjectInherit|InheritOnly"])
    assert not any(rule.startswith(USERS) for rule in out["sets"][0]["rules"])


@needs_pwsh
def test_an_editor_that_reads_or_writes_too_gets_only_the_rule_of_an_editor():
    # While the move runs, the owner's account owns the distro too, so it is a writer and an editor.
    out = run_reader(["adult1", "kid1"], ["adult1", "kid1"], editors=["adult1", "adult1", ""])
    assert sorted(out["sets"][0]["rules"]) == sorted(BASE + [
        f"{READER}|Modify, Synchronize|{ALL}|None",
        f"{KID}|WriteData, ReadAndExecute, Synchronize|None|None",
        f"{KID}|Modify, Synchronize|ObjectInherit|InheritOnly"])


@needs_pwsh
def test_an_editor_that_does_not_exist_yet_is_a_change_in_a_check_run_and_fails_an_apply():
    checked = run_reader([], [], check=True, editors=["missing-editor"])
    assert checked["changed"] is True and checked["thrown"] is None and checked["sets"] == []
    applied = run_reader([], [], editors=["missing-editor"])
    assert applied["thrown"] and "could not be translated" in applied["thrown"] and applied["sets"] == []


@needs_pwsh
def test_a_reader_that_does_not_exist_yet_is_a_change_in_a_check_run_and_fails_an_apply():
    checked = run_reader([], ["missing-reader"], check=True)
    assert checked["changed"] is True and checked["thrown"] is None and checked["sets"] == []
    applied = run_reader([], ["missing-reader"])
    assert applied["thrown"] and "could not be translated" in applied["thrown"] and applied["sets"] == []


# --- The status of the backups ------------------------------------------------

STATUS_SCRIPT = ROLE / "files/Write-TnwksBackupStatus.ps1"
METRIC = "tnwks_backup_last_success_timestamp_seconds"


def test_each_backup_writes_its_last_success_after_a_good_run_only():
    aruba = (DISTRO / "files/tnwks-aruba-backup.sh").read_text()
    sync = (DISTRO / "files/tnwks-gdrive-sync.sh").read_text()
    # The last line of each script, after each step that can fail.
    assert aruba.rstrip().splitlines()[-1] == 'date +%s >"$DEST/.last-success"'
    assert sync.rstrip().splitlines()[-2:] == ['  date +%s >"$dir/.last-success"', "done"]
    assert sync.index("exit 1\nfi") < sync.index('date +%s >"$dir/.last-success"')
    # The marker is never copied from the export, nor counted by the rotation.
    assert sync.count("! -name .last-success") == 2


def test_the_status_task_runs_the_script_as_system_with_the_folders_of_the_role():
    text = (ROLE / "templates/backup-status.xml.j2").read_text()
    assert "<UserId>S-1-5-18</UserId>" in text and "wsl.exe" not in text
    arguments = re.search(r"<Arguments>(.*)</Arguments>", text)[1]
    assert '-File "{{ backups_status_dir | e }}\\{{ backups_status_script | e }}"' in arguments
    assert "-Folders \"{{ backups_status_folders | join(';') | e }}\"" in arguments
    assert DEFAULTS["backups_textfile_dir"] == "C:\\Program Files\\windows_exporter\\textfile_inputs"
    task = next(t for t in TASKS if t["name"] == "Status task (SYSTEM, each hour and at boot)")
    assert task["tnwks_win_scheduled_task"]["name"] == "{{ backups_status_task }}"


def run_status(tmp_path: Path, setup: str, folders: str = "aruba;nfs-gdrive-sync/unifi", now: int = 2_000_000_000):
    root = tmp_path / "tnwks-backups"
    textfile = tmp_path / "textfile"
    for folder in ("aruba", "nfs-gdrive-sync/unifi"):
        (root / folder).mkdir(parents=True)
    textfile.mkdir()
    # A step of the setup that fails stops the test (a dot file is hidden to Get-Item without -Force).
    body = "$ErrorActionPreference = 'Stop'\n" + setup.replace("ROOT", str(root)) + f"""
$thrown = $null
try {{ & '{STATUS_SCRIPT}' -Root '{root}' -Folders '{folders}' -TextfileDir '{textfile}' -FileName 'status.prom' -Now {now} }}
catch {{ $thrown = $_.Exception.Message }}
[Console]::Out.Write("thrown: $thrown")
"""
    run = pwsh(body)
    assert run.returncode == 0, run.stderr
    out = textfile / "status.prom"
    return run.stdout.splitlines()[-1], (out.read_text() if out.exists() else None), list(textfile.iterdir())


@needs_pwsh
def test_the_status_gives_the_time_of_each_last_success_and_0_for_none(tmp_path):
    from textfile import parse, value
    thrown, text, files = run_status(tmp_path, """
Set-Content -LiteralPath 'ROOT/aruba/.last-success' -Value '1'
(Get-Item -LiteralPath 'ROOT/aruba/.last-success' -Force).LastWriteTimeUtc = [DateTimeOffset]::FromUnixTimeSeconds(1900000000).UtcDateTime
""")
    assert thrown == "thrown: " and [f.name for f in files] == ["status.prom"]
    families = parse(text)
    assert value(families, METRIC, backup="aruba") == 1900000000
    assert value(families, METRIC, backup="nfs-gdrive-sync/unifi") == 0
    assert len(families[METRIC]["samples"]) == 2


@needs_pwsh
def test_a_time_after_now_counts_as_now_and_a_link_as_none(tmp_path):
    from textfile import parse, value
    _, text, _ = run_status(tmp_path, """
Set-Content -LiteralPath 'ROOT/aruba/.last-success' -Value '1'
(Get-Item -LiteralPath 'ROOT/aruba/.last-success' -Force).LastWriteTimeUtc = [DateTimeOffset]::FromUnixTimeSeconds(2100000000).UtcDateTime
Set-Content -LiteralPath 'ROOT/elsewhere' -Value '1'
New-Item -ItemType SymbolicLink -Path 'ROOT/nfs-gdrive-sync/unifi/.last-success' -Target 'ROOT/elsewhere' | Out-Null
""")
    families = parse(text)
    assert value(families, METRIC, backup="aruba") == 2_000_000_000
    assert value(families, METRIC, backup="nfs-gdrive-sync/unifi") == 0


@needs_pwsh
def test_a_folder_name_that_is_not_plain_writes_no_file(tmp_path):
    thrown, text, files = run_status(tmp_path, "", folders='aruba;x"} 1')
    assert "Not a folder name" in thrown and text is None and files == []
