"""No script that Ansible runs over its connection to a Windows host uses the Windows Update Agent API.

The connection is a remote (network) logon. The Windows Update Agent refuses such a logon: in it,
`New-Object -ComObject Microsoft.Update.SystemInfo` fails with access denied (0x80070005), so an
arm that read a pending restart that way failed on the host. ansible.windows.win_updates runs its
calls through a scheduled task for the same reason. A Microsoft.Update.* object is allowed only in a
script that runs as SYSTEM: a scheduled task's script (roles/*/files, started by Task Scheduler) or a
task with become as SYSTEM.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = ROOT / "infrastructure/ansible"
WUA = re.compile(r"Microsoft\.Update\.\w+", re.IGNORECASE)
MODULES = ("ansible.windows.win_powershell", "ansible.windows.win_shell", "ansible.windows.win_command",
           "win_powershell", "win_shell", "win_command")
FILE_LOOKUP = re.compile(r"lookup\(\s*'(?:ansible\.builtin\.)?file'\s*,\s*'([^']+)'\s*\)")


def as_system(task: dict, inherited: bool) -> bool:
    become = task.get("become", None)
    user = task.get("become_user")
    v = task.get("vars") or {}
    become = v.get("ansible_become", become)
    user = v.get("ansible_become_user", user)
    if become is None and user is None:
        return inherited
    return bool(become) and str(user).upper() in ("SYSTEM", "NT AUTHORITY\\SYSTEM")


def texts(task: dict, role_dir: Path | None) -> list[str]:
    out = []
    for module in MODULES:
        args = task.get(module)
        if args is None:
            continue
        if isinstance(args, str):
            out.append(args)
            continue
        for key in ("script", "cmd", "_raw_params"):
            text = str(args.get(key) or "")
            out.append(text)
            for name in FILE_LOOKUP.findall(text):
                if role_dir is not None and (role_dir / "files" / name).exists():
                    out.append((role_dir / "files" / name).read_text())
    return out


def walk(tasks, role_dir, inherited=False, where=""):
    for t in tasks or []:
        if not isinstance(t, dict):
            continue
        system = as_system(t, inherited)
        for text in texts(t, role_dir):
            yield f"{where}: {t.get('name', '?')}", text, system
        for key in ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks", "handlers"):
            yield from walk(t.get(key), role_dir, system, where)


def connection_scripts():
    for path in sorted((ANSIBLE / "playbooks").glob("*.yml")):
        yield from walk(yaml.safe_load(path.read_text()), None, False, str(path.relative_to(ROOT)))
    for path in sorted((ANSIBLE / "roles").glob("*/*/*.yml")):
        if path.parent.name not in ("tasks", "handlers"):
            continue
        yield from walk(yaml.safe_load(path.read_text()), path.parents[1], False, str(path.relative_to(ROOT)))


def over_the_connection_with_wua(scripts) -> list[str]:
    return [name for name, text, system in scripts if not system and WUA.search(text)]


def test_no_script_over_the_connection_creates_a_windows_update_agent_object():
    assert over_the_connection_with_wua(connection_scripts()) == []


def test_the_scan_finds_the_old_restart_check_and_allows_system():
    old = [{"name": "Check the host", "ansible.windows.win_powershell": {
        "script": "if ((New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired) { throw 'x' }"}}]
    assert over_the_connection_with_wua(walk(old, None)) == [": Check the host"]
    system = [{"name": "As SYSTEM", "vars": {"ansible_become": True, "ansible_become_user": "SYSTEM"},
               "ansible.windows.win_powershell": {"script": "(New-Object -ComObject Microsoft.Update.AutoUpdate)"}}]
    assert over_the_connection_with_wua(walk(system, None)) == []
    in_block = [{"name": "b", "block": old}]
    assert over_the_connection_with_wua(walk(in_block, None)) == [": Check the host"]


def test_the_scan_reads_the_plays_and_roles_it_must():
    names = [name for name, _, _ in connection_scripts()]
    assert any("playbooks/windows-patch.yml: Check the host" in n for n in names)
    assert any("roles/windows_updates/tasks/main.yml" in n for n in names)
