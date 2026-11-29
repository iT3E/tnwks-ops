"""03-sops-keys.yml makes the decryption Secrets of Flux from the key files
of a site, checked against git, and never makes a key.

files/sops-key-secrets.py runs here with a stand-in for age-keygen: each
test key file holds a public key line and a stand-in for the private part,
and the stand-in age-keygen -y prints the public key line, as age-keygen
does. No real key is made or read.
"""

import json
import os
import subprocess
import sys

import pytest
import yaml
from test_hand_written_rules import ROOT

sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/lockdown"))
import lockdown

PLAY = ROOT / "infrastructure/ansible/playbooks/03-sops-keys.yml"
HELPER = ROOT / "infrastructure/ansible/playbooks/files/sops-key-secrets.py"
PRIVATE = "THE-PRIVATE-PART-OF-A-TEST-FILE"
STUB = """#!/bin/sh
[ "$1" = "-y" ] || exit 2
sed -n 's/^# public key: //p' "$2"
"""
OTHER = "age1" + "q" * 58


def key_file(path, public, mode=0o600):
    path.write_text(f"# public key: {public}\n{PRIVATE}\n")
    path.chmod(mode)
    return path


def run(tmp_path, site):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "age-keygen"
    stub.write_text(STUB)
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    keys = tmp_path / "age"
    out = subprocess.run([sys.executable, str(HELPER), str(ROOT), site, str(keys)],
                         capture_output=True, text=True, env=env, check=False)
    assert PRIVATE not in out.stdout + out.stderr
    return out


def keys_dir(tmp_path):
    keys = tmp_path / "age"
    keys.mkdir(exist_ok=True)
    return keys


@pytest.mark.parametrize("site", sorted(lockdown.KEYS))
def test_a_keyed_site_gets_the_class_and_the_apps_secret_from_its_files(tmp_path, site):
    keys = keys_dir(tmp_path)
    key_file(keys / f"class-homelab-{site}.txt", lockdown.KEYS[site]["sops-age-class"])
    key_file(keys / f"apps-homelab-{site}.txt", lockdown.KEYS[site]["sops-age-apps"], 0o400)
    out = run(tmp_path, site)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        {"name": "sops-age-class", "file": str(keys / f"class-homelab-{site}.txt")},
        {"name": "sops-age-apps", "file": str(keys / f"apps-homelab-{site}.txt")},
    ]


@pytest.mark.parametrize("case", ["other key", "swapped", "missing", "empty", "mode 644"])
def test_a_key_file_that_is_not_the_one_of_git_is_refused(tmp_path, case):
    site = "wsl"
    keys = keys_dir(tmp_path)
    class_key, apps_key = lockdown.KEYS[site]["sops-age-class"], lockdown.KEYS[site]["sops-age-apps"]
    if case == "swapped":
        class_key, apps_key = apps_key, class_key
    key_file(keys / f"apps-homelab-{site}.txt", apps_key)
    path = keys / f"class-homelab-{site}.txt"
    if case == "other key":
        key_file(path, OTHER)
    elif case == "empty":
        key_file(path, class_key).write_text("")
    elif case == "mode 644":
        key_file(path, class_key, 0o644)
    elif case != "missing":
        key_file(path, class_key)
    out = run(tmp_path, site)
    assert out.returncode == 1
    assert out.stdout == ""
    assert out.stderr.startswith("refused: ")


def personal_key():
    """The first key of the general rule of kubernetes/: the personal key,
    which opens every file of the repository."""
    rules = yaml.safe_load((ROOT / ".sops.yaml").read_text())["creation_rules"]
    general = next(r for r in rules if r["path_regex"] == r"kubernetes/.*\.sops\.ya?ml")
    key = general["age"].split(",")[0].strip()
    assert key not in {k for keys in lockdown.KEYS.values() for k in keys.values()}
    return key


@pytest.mark.parametrize("site", ["ms-01", "new-site"])
def test_a_cluster_with_no_keys_in_git_is_refused(tmp_path, site):
    """MS-01 is not in lockdown.KEYS: no key of git to hold its files to,
    so the play refuses it whatever its key files hold."""
    assert site not in lockdown.KEYS
    keys = keys_dir(tmp_path)
    for name in (f"homelab-{site}.txt", f"class-homelab-{site}.txt", f"apps-homelab-{site}.txt"):
        key_file(keys / name, personal_key())
    out = run(tmp_path, site)
    assert out.returncode == 1
    assert out.stdout == ""
    assert out.stderr.startswith(f"refused: {site} has no Flux keys in git")
    assert "lockdown.KEYS" in out.stderr


@pytest.mark.parametrize("secret", ["sops-age-class", "sops-age-apps"])
def test_the_personal_key_does_not_pass_as_a_flux_key(tmp_path, secret):
    site = "wsl"
    keys = keys_dir(tmp_path)
    for name, prefix in (("sops-age-class", "class-"), ("sops-age-apps", "apps-")):
        key = personal_key() if name == secret else lockdown.KEYS[site][name]
        key_file(keys / f"{prefix}homelab-{site}.txt", key)
    out = run(tmp_path, site)
    assert out.returncode == 1
    assert out.stdout == ""
    assert out.stderr.startswith("refused: the public key of ")


def test_the_play_makes_no_key_and_creates_what_the_check_names():
    """The play never runs age-keygen to make a key (only --version), and
    creates each Secret from the list that the check of git prints."""
    text = PLAY.read_text()
    tasks = yaml.safe_load(text)[0]["tasks"]
    commands = [t.get("ansible.builtin.command", "") + t.get("ansible.builtin.shell", "") for t in tasks]
    for command in commands:
        if "age-keygen" in command:
            assert command.strip() == "age-keygen --version"
    assert "-o " not in " ".join(c for c in commands if "age-keygen" in c)
    check = next(t for t in tasks if "sops-key-secrets.py" in t.get("ansible.builtin.command", ""))
    create = next(t for t in tasks if "create secret generic" in t.get("ansible.builtin.shell", ""))
    assert check["register"] == "sops_secrets"
    assert create["loop"] == "{{ sops_secrets.stdout | from_json }}"
    assert "{{ item.name }}" in create["ansible.builtin.shell"]
    assert "--from-file=age.agekey={{ item.file }}" in create["ansible.builtin.shell"]
