"""Standing host workflows reach agents only through inventory opt-ins."""
import importlib.util
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import ansible_render
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = ROOT / "infrastructure/ansible"
GROUPS = ROOT / "kubernetes/apps/security/wazuh/agent-groups"
AGENT_ROLES = {"windows_wazuh_agent", "wsl_wazuh_agent"}
STANDING = {
    "windows-host.yml": ("windows_hosts", "windows_wazuh_agent", "windows_wazuh_rollout_name"),
    "wsl-distro.yml": ("wsl_distros", "wsl_wazuh_agent", "wsl_wazuh_rollout_name"),
}
OPT_INS = {
    "inventory/host_vars/DESKTOP-HKE05KI/main.yml": {"windows_wazuh_rollout_name": "windows-site1"},
    "inventory/host_vars/DESKTOP-HKE05KI-ubuntu/main.yml": {"wsl_wazuh_rollout_name": "wsl-site1"},
    "inventory/host_vars/WSL-02/main.yml": {"windows_wazuh_rollout_name": "windows-site2"},
    "inventory/host_vars/WSL-02-ubuntu/main.yml": {"wsl_wazuh_rollout_name": "wsl-site2"},
}


def test_hosts_workflow_reaches_only_approved_endpoints():
    workflow = (ROOT / ".github/workflows/ansible-hosts.yaml").read_text()
    assert all(f"playbooks/{play}" in workflow for play in STANDING)
    assert "wazuh-agents.yml" not in workflow
    for path in [*ANSIBLE.glob("playbooks/*.yml"), *ANSIBLE.glob("roles/**/*.yml")]:
        if path.name in {"wazuh-agents.yml", *STANDING} or AGENT_ROLES.intersection(path.parts):
            continue
        text = path.read_text()
        assert "wazuh-agents.yml" not in text, path
        assert all(role not in text for role in AGENT_ROLES), path
    for playbook, (group, role, flag) in STANDING.items():
        text = (ANSIBLE / "playbooks" / playbook).read_text()
        assert text.count(role) == 1
        assert all(other not in text for other in AGENT_ROLES - {role})
        assert "wazuh-agents.yml" not in text
        (play,) = [play for play in yaml.safe_load(text) if play["hosts"] == group]
        (agent,) = [entry for entry in play["roles"] if entry["role"] == role]
        assert agent["when"] == f"{flag} is defined"
        assert agent["vars"] == {
            "wazuh_rollout_host": "{{ inventory_hostname }}",
            "wazuh_agent_name": "{{ " + flag + " }}",
        }
        assert "wazuh_agent_single_host_guard" not in text
        assert guard(role) == GUARD

    opt_ins = {}
    flags = {flag for _, _, flag in STANDING.values()}
    for path in ANSIBLE.glob("inventory/**/*.yml"):
        if not path.name.endswith(".sops.yml"):
            variables = yaml.safe_load(path.read_text()) or {}
            enabled = {flag: variables[flag] for flag in flags if flag in variables}
            if enabled:
                opt_ins[path.relative_to(ANSIBLE).as_posix()] = enabled
    assert opt_ins == OPT_INS
    plays = yaml.safe_load((ANSIBLE / "playbooks/wazuh-agents.yml").read_text())
    assert plays[0]["any_errors_fatal"]
    assert {role for play in plays for role in play.get("roles", [])} == AGENT_ROLES
    # The enrollment playbook holds each play of a role to its one host.
    assert all(play["vars"] == {"wazuh_agent_single_host_guard": True} for play in plays if "roles" in play)


def test_both_endpoint_groups_disable_response_and_file_content_collection():
    for group in ("windows-host", "wsl-distro"):
        config = ElementTree.parse(GROUPS / group / "agent.conf")
        assert config.findtext("active-response/disabled") == "yes"
        assert config.find(".//*[@report_changes='yes']") is None
        assert config.find(".//command") is None


def role_tasks(role, name):
    return yaml.safe_load((ANSIBLE / "roles" / role / "tasks" / name).read_text())


GUARD = ("not (wazuh_agent_single_host_guard | default(false) | bool)"
         " or ansible_play_hosts_all == [inventory_hostname]")
# The refusal of an existing agent with no current package record, and the module of
# the removal, on each role.
REFUSAL = {
    "windows_wazuh_agent": ("Refuse an existing Windows agent without the current package record",
                            "ansible.windows.win_package"),
    "wsl_wazuh_agent": ("Refuse an existing WSL agent without the current package record",
                        "ansible.builtin.apt"),
}


def guard(role):
    """The one condition of the first assert of the role that reads the hosts of the play."""
    (task,) = [t for t in role_tasks(role, "main.yml") if "ansible.builtin.assert" in t
               and t["name"].startswith("Require approval")]
    (condition,) = [c for c in task["ansible.builtin.assert"]["that"] if "ansible_play_hosts_all" in c]
    return condition


@ansible_render.no_ansible
def test_the_one_host_guard_holds_only_the_enrollment_playbook(tmp_path):
    """A standing play (no guard) passes on each host of a group of two; the
    enrollment playbook (the guard) fails on each of two and passes on one."""
    hosts = {"host-a": {}, "host-b": {}}
    for role in AGENT_ROLES:
        expression = {"pass": guard(role)}
        both = ansible_render.render(tmp_path, hosts, ["host-a", "host-b"], expression)
        assert both == {"host-a": {"pass": True}, "host-b": {"pass": True}}, role
        held = ansible_render.render(tmp_path, hosts, ["host-a", "host-b"], expression,
                                     {"wazuh_agent_single_host_guard": True})
        assert held == {"host-a": {"pass": False}, "host-b": {"pass": False}}, role
        one = ansible_render.render(tmp_path, hosts, ["host-a"], expression,
                                    {"wazuh_agent_single_host_guard": True})
        assert one == {"host-a": {"pass": True}}, role


@ansible_render.no_ansible
def test_a_removal_skips_the_refusal_of_a_missing_package_record(tmp_path):
    """An agent with no current package record: an install or a check refuses it,
    and a removal (wazuh_agent_state=absent) runs past that check to the removal."""
    found = {
        "windows_wazuh_agent": {"windows_wazuh_service": {"exists": True},
                                "windows_wazuh_package_record": {"stat": {"exists": False}}},
        "wsl_wazuh_agent": {"wsl_wazuh_package": {"rc": 0, "stdout": "install ok installed"}},
    }
    for role, (name, module) in REFUSAL.items():
        main = role_tasks(role, "main.yml")
        (refusal,) = [t for t in main if t.get("name") == name]
        (removal,) = [t for t in main if t.get(module, {}).get("state") == "absent"]
        assert main.index(refusal) < main.index(removal)
        expression = {"refuses": " and ".join(f"({c})" for c in refusal["when"])}
        hosts = {"present": {**found[role], "wazuh_agent_state": "present"},
                 "absent": {**found[role], "wazuh_agent_state": "absent"},
                 "unset": found[role]}
        out = ansible_render.render(tmp_path, hosts, list(hosts), expression)
        assert out == {"present": {"refuses": True}, "absent": {"refuses": False},
                       "unset": {"refuses": True}}, role


# After the removal: the read of each role, and the states it may leave.
REMOVED = {
    "windows_wazuh_agent": ("ansible.windows.win_service_info", "windows_wazuh_service_removed", {
        "gone": ({"exists": False}, True),
        "another build": ({"exists": True}, False),
    }),
    "wsl_wazuh_agent": ("ansible.builtin.command", "wsl_wazuh_package_removed", {
        "purged": ({"rc": 1, "stdout": ""}, True),
        "config files": ({"rc": 0, "stdout": "deinstall ok config-files"}, True),
        "installed": ({"rc": 0, "stdout": "install ok installed"}, False),
    }),
}


@ansible_render.no_ansible
def test_a_removal_fails_when_the_agent_stays(tmp_path):
    """win_package reports success for a product code that is not installed, and apt
    removes any version: each role reads the host after the removal, and fails
    when the service (Windows) or the package (WSL) stays. A check run reads nothing."""
    for role, (module, register, states) in REMOVED.items():
        main = role_tasks(role, "main.yml")
        (_, module_name) = REFUSAL[role]
        (removal,) = [t for t in main if t.get(module_name, {}).get("state") == "absent"]
        after = main[main.index(removal) + 1:main.index(removal) + 3]
        read, check = after
        assert module in read and read["register"] == register
        assert "ansible.builtin.assert" in check
        for task in after:
            assert task["when"] == "wazuh_agent_state | default('present') == 'absent' and not ansible_check_mode"
        that = check["ansible.builtin.assert"]["that"]
        hosts = {name.replace(" ", "-"): {register: value} for name, (value, _) in states.items()}
        out = ansible_render.render(tmp_path, hosts, list(hosts), {"passes": that})
        assert out == {name.replace(" ", "-"): {"passes": passes} for name, (_, passes) in states.items()}, role


def test_both_agent_templates_leave_an_endpoint_for_rc2_token_enrollment():
    for role in AGENT_ROLES:
        template = ANSIBLE / "roles" / role / "templates/ossec.conf.j2"
        config = ElementTree.parse(template)
        assert config.findtext("agent/manager/endpoint") == "MANAGER_IP"


def test_windows_role_uses_the_rc2_service_and_can_remove_the_exact_package():
    main = role_tasks("windows_wazuh_agent", "main.yml")
    present = role_tasks("windows_wazuh_agent", "present.yml")
    assert next(t["ansible.windows.win_service_info"]["name"] for t in main
                if "ansible.windows.win_service_info" in t) == "WazuhSvc"
    assert next(t["ansible.windows.win_service"]["name"] for t in present
                if "ansible.windows.win_service" in t) == "WazuhSvc"
    (removal,) = [t for t in main if "ansible.windows.win_package" in t]
    assert removal["ansible.windows.win_package"] == {
        "product_id": "{2DADA9B4-C6FF-4B30-82B4-1E0154289EA2}",
        "provider": "msi",
        "state": "absent",
    }
    assert "'absent'" in removal["when"] and "'present'" in main[-1]["when"]
    assert main[-1]["ansible.builtin.include_tasks"] == "present.yml"
    assert "ansible.windows.win_powershell" in present[-2]
    (enrollment,) = [t for t in present if "block" in t]
    assert "not ansible_check_mode" in enrollment["when"]
    (token_copy,) = [t for t in enrollment["block"] if t.get("no_log") and "ansible.windows.win_copy" in t]
    assert token_copy["diff"] is False


def test_wsl_role_verifies_configuration_before_starting(tmp_path):
    main = role_tasks("wsl_wazuh_agent", "main.yml")
    present = role_tasks("wsl_wazuh_agent", "present.yml")
    assert any(t.get("ansible.builtin.apt") == {"name": "wazuh-agent", "state": "absent"} for t in main)
    assert "ansible.builtin.setup" in main[0]
    (enrollment,) = [t for t in present if "block" in t]
    assert "not ansible_check_mode" in enrollment["when"]
    (token_copy,) = [t for t in enrollment["block"] if t.get("no_log") and "ansible.builtin.copy" in t]
    assert token_copy["diff"] is False
    assert token_copy["ansible.builtin.copy"]["mode"] == "0600"
    verification = present[-2]["ansible.builtin.command"]["argv"][-1]
    script = verification.replace('Path("/var/ossec/etc")', f"Path({str(tmp_path)!r})")
    assert script != verification
    assert present[-1]["ansible.builtin.systemd_service"]["state"] == "started"
    config = tmp_path / "ossec.conf"
    options = tmp_path / "local_internal_options.conf"
    disabled = (
        "<ossec_config><agent><manager><endpoint>manager.test:1517</endpoint></manager></agent>"
        "<active-response><disabled>yes</disabled></active-response></ossec_config>"
    )
    safe = "logcollector.remote_commands=0\nwazuh_command.remote_commands=0\nsca.remote_commands=0\n"
    for xml, flags, expected in [
        (disabled, safe, 0),
        (disabled.replace("manager.test:1517", "MANAGER_IP"), safe, 1),
        (disabled.replace("<endpoint>manager.test:1517</endpoint>", ""), safe, 1),
        (disabled.replace("yes", "no"), safe, 1),
        (disabled, safe.replace("remote_commands=0", "remote_commands=1", 1), 1),
        (disabled, safe + "sca.remote_commands=0\n", 1),
        (disabled, "", 1),
    ]:
        config.write_text(xml)
        options.write_text(flags)
        result = subprocess.run([sys.executable, "-c", script], check=False, capture_output=True)
        assert result.returncode == expected, result.stderr


def prepare_enrollment():
    spec = importlib.util.spec_from_file_location("prepare_enrollment", GROUPS / "prepare-enrollment.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(directory, *argv):
    subprocess.run(["git", "-C", str(directory), *argv], check=True, capture_output=True)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A clone of a stand-in origin whose main holds the agent groups, as the
    operator's checkout holds them: (origin, the groups directory of the clone)."""
    for key, value in {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
                       "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}.items():
        monkeypatch.setenv(key, value)
    origin = tmp_path / "origin"
    git(tmp_path, "init", "-q", "-b", "main", str(origin))
    groups = origin / "groups"
    (groups / "windows-host").mkdir(parents=True)
    (groups / "windows-host" / "agent.conf").write_text("<agent_config/>\n")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "groups")
    git(tmp_path, "clone", "-q", str(origin), str(tmp_path / "clone"))
    return origin, tmp_path / "clone" / "groups"


def test_enrollment_publishes_group_files_only_from_origin_main(checkout):
    origin, groups = checkout
    module = prepare_enrollment()
    module.require_main_checkout(groups)

    conf = groups / "windows-host" / "agent.conf"
    conf.write_text("<agent_config><changed/></agent_config>\n")
    with pytest.raises(SystemExit, match="changes that are not on origin/main"):
        module.require_main_checkout(groups)
    git(groups, "checkout", "-q", "--", ".")

    (groups / "windows-host" / "extra.conf").write_text("x\n")
    with pytest.raises(SystemExit, match="changes that are not on origin/main"):
        module.require_main_checkout(groups)
    (groups / "windows-host" / "extra.conf").unlink()

    conf.write_text("<agent_config><local/></agent_config>\n")
    git(groups, "commit", "-q", "-am", "a local commit")
    with pytest.raises(SystemExit, match="is not origin/main"):
        module.require_main_checkout(groups)
    git(groups, "reset", "-q", "--hard", "origin/main")
    module.require_main_checkout(groups)

    # A merge to main after the clone: the checkout is behind, and the fetch sees it.
    (origin / "groups" / "windows-host" / "agent.conf").write_text("<agent_config><merged/></agent_config>\n")
    git(origin, "commit", "-q", "-am", "a merge")
    with pytest.raises(SystemExit, match="is not origin/main"):
        module.require_main_checkout(groups)


def test_enrollment_checks_the_checkout_before_the_password_and_the_token_file(tmp_path, monkeypatch):
    module = prepare_enrollment()

    def refuse(directory):
        assert directory == GROUPS
        raise SystemExit("refused")

    monkeypatch.setattr(module, "require_main_checkout", refuse)
    monkeypatch.setattr(module.getpass, "getpass", lambda prompt: pytest.fail("asked for the password"))
    token = tmp_path / "token"
    monkeypatch.setattr(sys, "argv", ["prepare-enrollment.py", "--ca", str(tmp_path / "ca.pem"), "--user", "u",
                                      "--group", "windows-host", "--manager-name", "manager.test",
                                      "--token-file", str(token)])
    with pytest.raises(SystemExit, match="refused"):
        module.main()
    assert not token.exists()


@pytest.mark.parametrize("role", sorted(AGENT_ROLES))
def test_a_new_enrollment_is_explicit_and_always_starts_the_agent_again(role):
    tasks = ANSIBLE / "roles" / role / "tasks"
    names = [task.get("ansible.builtin.include_tasks") for task in yaml.safe_load((tasks / "main.yml").read_text())]
    assert names.index("reenroll.yml") < names.index("present.yml")
    (entry,) = [
        task
        for task in yaml.safe_load((tasks / "main.yml").read_text())
        if task.get("ansible.builtin.include_tasks") == "reenroll.yml"
    ]
    assert "wazuh_agent_reenroll | default(false) | bool" in entry["when"]
    _, require, enroll = yaml.safe_load((tasks / "reenroll.yml").read_text())
    conditions = require["ansible.builtin.assert"]["that"]
    assert "wazuh_agent_single_host_guard | default(false) | bool" in conditions
    assert "wazuh_agent_token_file | default('') | length > 0" in conditions
    assert enroll["when"] == "not ansible_check_mode"

    def service(task):
        return next((task[key]["state"] for key in task if key.endswith(("systemd_service", "win_service"))), None)

    def argv(task):
        return next((task[key]["argv"] for key in task if key.endswith("command")), [])

    states = [service(task) for task in enroll["block"]]
    commands = [argv(task) for task in enroll["block"]]
    (forced,) = [index for index, command in enumerate(commands) if "--force-enroll" in command]
    assert states.index("stopped") < forced
    assert enroll["block"][forced]["no_log"]
    assert service(enroll["always"][-1]) == "started"
    assert "--force-enroll" not in (tasks / "present.yml").read_text()
    # No inventory file and no standing play turns it on.
    for path in [*ANSIBLE.glob("inventory/**/*.yml"), *(ANSIBLE / "playbooks" / play for play in STANDING)]:
        assert "wazuh_agent_reenroll" not in path.read_text(), path
