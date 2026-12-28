"""The invariants of the agent gateways (effort 0017, Design Doc section 4.1.4).

The workspace of an agent becomes an NFS share that its sandbox writes, and
the gateway can follow a link at MEMORY.md (R5 of the owner). These checks hold the
containment of section 4.1.4 in git, for each gateway Deployment
(kubernetes/apps/ai/agents/<agent>/agent/app/deployment.yaml), so each later
change of a gateway passes them:

- the gateway container has a read only root file system, no privilege
  escalation, and drops ALL capabilities;
- each mount of the gateway is read only, except the agent-state claim, /tmp,
  /home/node/.config and a share of its own trust domain;
- each share that a gateway mounts is a claim of its own trust domain
  (<agent>/workspace-share/app), bound to a volume of that app, and the pod
  has no NFS volume of its own;
- the Deployment keeps the strategy Recreate;
- the guards of the noexec row that git holds: the gateway runs as uid 1000
  (each file on a share belongs to 10001), the official-plugins step runs
  before it, and the internal hooks are not on;
- each share with a read only claim has a nightly link check CronJob, with
  the share mounted read only;
- the config of infra and of the household names no dreaming: OpenClaw
  2026.12.21 retired it.

The script tests run the scripts: archive-state.sh skips the share and the
copies of Doctor and keeps its count of archives, and
daily-backup.sh and the link check do not follow a link or block on a FIFO.
"""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SCRIPTS = AGENTS / "shared/scripts"
GATEWAYS = sorted(p.parents[2].name for p in AGENTS.glob("*/agent/app/deployment.yaml"))
# The gateways with a backup container (the daily backup and the instruction
# check): all but the lab, which keeps nothing (docs/apps/agent-platform.md,
# "The lab"; test_agent_backup_includes.py holds that it has none).
BACKED_UP = [g for g in GATEWAYS if g != "lab"]
SHARE_APPS = sorted(p.parents[2].name for p in AGENTS.glob("*/workspace-share/app/claims.yaml"))
# The mounts that the gateway writes, besides the agent-state claim and its share.
WRITABLE = {"/tmp", "/home/node/.config"}


def documents(path):
    if not path.is_file():
        return []
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc]


def deployment(agent):
    for doc in documents(AGENTS / agent / "agent/app/deployment.yaml"):
        if doc["kind"] == "Deployment":
            return doc
    raise AssertionError(f"no Deployment for {agent}")


def gateway(agent):
    spec = deployment(agent)["spec"]["template"]["spec"]
    (container,) = [c for c in spec["containers"] if c["name"] == "agent"]
    return spec, container


def config(agent):
    return json.loads((AGENTS / agent / "agent/config/openclaw.json").read_text())


def shares(agent):
    """The claims of the shares of a trust domain with their volume, and its volumes."""
    app = AGENTS / agent / "workspace-share/app"
    claims = {
        doc["metadata"]["name"]: doc["spec"].get("volumeName")
        for doc in documents(app / "claims.yaml")
        if doc["kind"] == "PersistentVolumeClaim"
    }
    volumes = {
        doc["metadata"]["name"]
        for doc in documents(app / "volumes.yaml")
        if doc["kind"] == "PersistentVolume"
    }
    return claims, volumes


def target_namespace(path):
    (ks,) = [doc for doc in documents(path) if doc["kind"] == "Kustomization"]
    return ks["spec"]["targetNamespace"]


def test_the_gateways():
    # If this changes, the parametrized tests below cover the new set.
    assert {"infra", "household"} <= set(GATEWAYS), GATEWAYS


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_gateway_container_is_locked_down(agent):
    _, container = gateway(agent)
    context = container.get("securityContext") or {}
    assert context.get("readOnlyRootFilesystem") is True, agent
    assert context.get("allowPrivilegeEscalation") is False, agent
    assert "ALL" in (context.get("capabilities") or {}).get("drop", []), agent


@pytest.mark.parametrize("agent", GATEWAYS)
def test_each_mount_of_the_gateway_is_read_only_but_state_tmp_config_and_its_share(agent):
    spec, container = gateway(agent)
    volumes = {volume["name"]: volume for volume in spec["volumes"]}
    claims, _ = shares(agent)
    writable = []
    for mount in container.get("volumeMounts", []):
        if mount.get("readOnly") is True:
            continue
        claim = volumes[mount["name"]].get("persistentVolumeClaim", {}).get("claimName")
        if claim == "agent-state" or mount["mountPath"] in WRITABLE:
            continue
        if claim in claims and not claim.endswith("-ro"):
            continue
        writable.append(mount["mountPath"])
    assert not writable, (agent, writable)


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_gateway_mounts_only_the_shares_of_its_trust_domain(agent):
    spec, _ = gateway(agent)
    claims, volumes = shares(agent)
    for volume in spec["volumes"]:
        assert "nfs" not in volume, (agent, volume["name"])
        claim = volume.get("persistentVolumeClaim", {}).get("claimName", "")
        if claim.startswith("workspace-share"):
            assert claim in claims, (agent, claim)
            assert claims[claim] in volumes, (agent, claim, claims[claim])
    if claims:
        own = target_namespace(AGENTS / agent / "agent/ks.yaml")
        assert target_namespace(AGENTS / agent / "workspace-share/ks.yaml") == own, agent


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_gateway_deployment_keeps_the_strategy_recreate(agent):
    # The old pod ends before the new one starts: two gateways never write one
    # state or one share.
    assert deployment(agent)["spec"].get("strategy") == {"type": "Recreate"}, agent


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_guards_of_the_noexec_row(agent):
    spec, container = gateway(agent)
    pod = spec.get("securityContext") or {}
    uid = (container.get("securityContext") or {}).get("runAsUser", pod.get("runAsUser"))
    # Plugin discovery refuses a plugin that is not bundled when its owner uid
    # is not the uid of the process or 0, and each file of a share is 10001's.
    assert uid == 1000 and pod.get("runAsNonRoot") is True, agent
    assert "official-plugins" in [c["name"] for c in spec.get("initContainers", [])], agent
    hooks = config(agent).get("hooks") or {}
    assert (hooks.get("internal") or {}).get("enabled") is not True, agent


def read_only_claims(agent):
    claims, _ = shares(agent)
    return sorted(claim for claim in claims if claim.endswith("-ro"))


def test_infra_has_a_read_only_claim_of_its_share():
    assert read_only_claims("infra") == ["workspace-share-ro"]


@pytest.mark.parametrize("agent", [a for a in SHARE_APPS if read_only_claims(a)])
def test_each_read_only_share_has_a_nightly_link_check(agent):
    app = AGENTS / agent / "workspace-share/app"
    crons = [doc for path in sorted(app.glob("*.yaml")) for doc in documents(path)]
    checked = set()
    for cron in [doc for doc in crons if doc["kind"] == "CronJob"]:
        spec = cron["spec"]
        pod = spec["jobTemplate"]["spec"]["template"]["spec"]
        volumes = {volume["name"]: volume for volume in pod["volumes"]}
        (container,) = pod["containers"]
        assert container["command"] == ["sh", "/scripts/workspace-link-check.sh"], agent
        assert spec["schedule"] == "50 2 * * *", (agent, spec["schedule"])
        assert spec["timeZone"] == "America/Los_Angeles", agent
        context = container["securityContext"]
        assert context["readOnlyRootFilesystem"] is True, agent
        assert context["allowPrivilegeEscalation"] is False, agent
        for mount in container["volumeMounts"]:
            claim = volumes[mount["name"]].get("persistentVolumeClaim")
            if claim:
                assert mount.get("readOnly") is True and claim.get("readOnly") is True, agent
                checked.add(claim["claimName"])
    assert checked == set(read_only_claims(agent)), (agent, checked)


def run(script, *args, env, timeout=60):
    return subprocess.run(
        ["sh", str(SCRIPTS / script), *args],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def test_the_archive_skips_the_share_and_the_cache(tmp_path):
    state = tmp_path / "state"
    (state / ".cache").mkdir(parents=True)
    (state / "workspace-x").mkdir()
    (state / "a.json").write_text("{}")
    (state / ".cache/c").write_text("c")
    (state / "workspace-x/MEMORY.md").write_text("m")
    dest = tmp_path / "dest"
    env = {
        "ARCHIVE_STATE_DIR": str(state),
        "ARCHIVE_DEST": str(dest),
        "ARCHIVE_SKIP": "workspace-x",
    }
    result = run("archive-state.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    (archive,) = dest.glob("openclaw-state-*.tar.gz")
    listing = subprocess.run(
        ["tar", "-tzf", str(archive)], capture_output=True, text=True, check=True
    )
    names = listing.stdout.split()
    assert "./a.json" in names, names
    assert not [n for n in names if n.startswith(("./workspace-x", "./.cache"))], names


def test_the_archive_refuses_a_skip_out_of_the_state(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    dest = tmp_path / "dest"
    env = {"ARCHIVE_STATE_DIR": str(state), "ARCHIVE_DEST": str(dest), "ARCHIVE_SKIP": "../x"}
    result = run("archive-state.sh", env=env)
    assert result.returncode != 0
    assert not list(dest.glob("openclaw-state-*.tar.gz"))


def test_the_archive_stays_on_the_file_system_of_the_state():
    # The share is an NFS mount under the state directory.
    assert "--one-file-system" in (SCRIPTS / "archive-state.sh").read_text()


def test_the_archive_leaves_out_the_copies_of_doctor(tmp_path):
    # Doctor keeps a copy of a database before it migrates it: a file, and on
    # PostgreSQL a directory.
    state = tmp_path / "state"
    agent = state / "agents/x/agent"
    (agent / "db.sqlite.pre-startup-migration-b.postgres.bak").mkdir(parents=True)
    (agent / "db.sqlite").write_text("d")
    (agent / "db.sqlite.pre-startup-migration-a.bak").write_text("a")
    (agent / "db.sqlite.pre-startup-migration-b.postgres.bak/database.sqlite").write_text("b")
    dest = tmp_path / "dest"
    env = {"ARCHIVE_STATE_DIR": str(state), "ARCHIVE_DEST": str(dest), "ARCHIVE_SKIP": ""}
    result = run("archive-state.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    (archive,) = dest.glob("openclaw-state-*.tar.gz")
    listing = subprocess.run(
        ["tar", "-tzf", str(archive)], capture_output=True, text=True, check=True
    )
    names = listing.stdout.split()
    assert "./agents/x/agent/db.sqlite" in names, names
    assert not [n for n in names if "pre-startup-migration" in n], names


def test_the_archive_leaves_out_the_copies_of_the_port(tmp_path):
    # The port of the databases keeps the SQLite files from before it.
    state = tmp_path / "state"
    port = state / "recovery/database-port/p"
    port.mkdir(parents=True)
    (port / "openclaw-agent.sqlite").write_text("p")
    (state / "recovery/other").mkdir()
    (state / "recovery/other/r.json").write_text("{}")
    dest = tmp_path / "dest"
    env = {"ARCHIVE_STATE_DIR": str(state), "ARCHIVE_DEST": str(dest), "ARCHIVE_SKIP": ""}
    result = run("archive-state.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    (archive,) = dest.glob("openclaw-state-*.tar.gz")
    listing = subprocess.run(
        ["tar", "-tzf", str(archive)], capture_output=True, text=True, check=True
    )
    names = listing.stdout.split()
    assert "./recovery/other/r.json" in names, names
    assert not [n for n in names if n.startswith("./recovery/database-port")], names


OLD_ARCHIVES = [
    "openclaw-state-2025.1.1-20250101T000000Z.tar.gz",
    "openclaw-state-2025.1.1-20250102T000000Z.tar.gz",
    "openclaw-state-2025.2.1-20250201T000000Z.tar.gz",
    "openclaw-state-2025.2.1-20250202T000000Z.tar.gz",
    "openclaw-state-2025.3.1-20250301T000000Z.tar.gz",
    "openclaw-state-2025.3.1-20250302T000000Z.tar.gz",
    "openclaw-state-2025.3.1-20250303T000000Z.tar.gz",
]


def test_the_archive_keeps_the_newest_the_first_of_each_release_and_the_pins(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "a.json").write_text("{}")
    dest = tmp_path / "dest"
    dest.mkdir()
    for old in OLD_ARCHIVES:
        (dest / old).write_text("x")
        (dest / f"{old}.sha256").write_text("x")
    a, b, c, d, e, f, g = OLD_ARCHIVES
    (dest / f"{b}.keep").write_text("")
    env = {
        "ARCHIVE_STATE_DIR": str(state),
        "ARCHIVE_DEST": str(dest),
        "ARCHIVE_SKIP": "",
        "ARCHIVE_KEEP_LAST": "2",
        "ARCHIVE_KEEP_RELEASES": "2",
    }
    result = run("archive-state.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    archives = {p.name for p in dest.glob("openclaw-state-*.tar.gz")}
    (new,) = archives - set(OLD_ARCHIVES)
    # The newest two (g and the new one), the first archive of each of the two
    # newest releases (e, and the new one, of a release of its own), and the
    # pin (b).
    assert archives == {b, e, g, new}, archives
    checksums = {p.name for p in dest.glob("*.sha256")}
    assert checksums == {f"{n}.sha256" for n in archives}, checksums
    assert (dest / f"{b}.keep").exists()
    for gone in (a, c, d, f):
        assert f"archive-state removed={gone}" in result.stdout, result.stdout


@pytest.mark.parametrize(
    "variable, value",
    [("ARCHIVE_KEEP_LAST", "0"), ("ARCHIVE_KEEP_LAST", "x"), ("ARCHIVE_KEEP_RELEASES", "-1")],
)
def test_the_archive_refuses_a_count_that_is_not_a_number(tmp_path, variable, value):
    state = tmp_path / "state"
    state.mkdir()
    dest = tmp_path / "dest"
    env = {"ARCHIVE_STATE_DIR": str(state), "ARCHIVE_DEST": str(dest), variable: value}
    result = run("archive-state.sh", env=env)
    assert result.returncode != 0
    assert not list(dest.glob("openclaw-state-*.tar.gz"))


def test_the_instruction_list_hashes_only_regular_files_that_are_not_links(tmp_path):
    workspace = tmp_path / "workspace"
    (workspace / "skills/a").mkdir(parents=True)
    outside = tmp_path / "outside"
    (outside / "dir").mkdir(parents=True)
    (outside / "x.md").write_text("x")
    (outside / "dir/y.md").write_text("y")
    (workspace / "AGENTS.md").write_text("a")
    (workspace / "SOUL.md").symlink_to(outside / "x.md")
    os.mkfifo(workspace / "USER.md")
    (workspace / "skills/a/SKILL.md").write_text("s")
    (workspace / "skills/a/link.md").symlink_to(outside / "x.md")
    os.mkfifo(workspace / "skills/a/pipe")
    (workspace / "skills/b").symlink_to(outside / "dir")
    env = {"INSTRUCTION_WORKSPACES": str(workspace), "HASH_TIMEOUT": "5"}
    result = run("daily-backup.sh", "--instruction-list", env=env, timeout=30)
    assert result.returncode == 0, result.stderr
    # The hash, two spaces, then the name of the workspace and the file.
    names = sorted(line[66:] for line in result.stdout.splitlines())
    assert names == ["workspace/AGENTS.md", "workspace/skills/a/SKILL.md"], result.stdout


def test_the_instruction_list_hashes_each_workspace_under_its_name(tmp_path):
    for name in ("workspace-a", "workspace-b"):
        (tmp_path / name / "skills/s").mkdir(parents=True)
        (tmp_path / name / "AGENTS.md").write_text(name)
        (tmp_path / name / "skills/s/SKILL.md").write_text(name)
    value = f"{tmp_path / 'workspace-a'} {tmp_path / 'workspace-b'}/"
    env = {"INSTRUCTION_WORKSPACES": value, "HASH_TIMEOUT": "5"}
    result = run("daily-backup.sh", "--instruction-list", env=env, timeout=30)
    assert result.returncode == 0, result.stderr
    names = sorted(line[66:] for line in result.stdout.splitlines())
    assert names == ["workspace-a/AGENTS.md", "workspace-a/skills/s/SKILL.md",
                     "workspace-b/AGENTS.md", "workspace-b/skills/s/SKILL.md"], result.stdout
    hashes = {line[66:]: line[:64] for line in result.stdout.splitlines()}
    assert hashes["workspace-a/AGENTS.md"] == hashlib.sha256(b"workspace-a").hexdigest()


@pytest.mark.parametrize("workspaces", ["", "MISSING", "GOOD MISSING"])
def test_the_instruction_list_fails_loudly_with_no_workspace(tmp_path, workspaces):
    (tmp_path / "good").mkdir()
    value = workspaces.replace("GOOD", str(tmp_path / "good")).replace("MISSING", str(tmp_path / "missing"))
    env = {"INSTRUCTION_WORKSPACES": value, "HASH_TIMEOUT": "5"}
    result = run("daily-backup.sh", "--instruction-list", env=env, timeout=30)
    assert result.returncode != 0
    assert "instruction-check missing=" in result.stderr, result.stderr
    assert result.stdout == ""


def _config_workspaces(agent):
    config = json.loads((AGENTS / agent / "agent/config/openclaw.json").read_text())
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "workspace" and isinstance(value, str):
                    found.add(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(config["agents"])
    return found


@pytest.mark.parametrize("agent", BACKED_UP)
def test_the_instruction_check_hashes_the_workspace_of_each_agent(agent):
    # With a path that is not the workspace of an agent, the check hashed
    # nothing (files=0) and its alert could not fire.
    pod = deployment(agent)["spec"]["template"]["spec"]
    (backup,) = [c for c in pod["containers"] if c["name"] == "backup"]
    last = backup["command"][2].splitlines()[-1]
    match = re.search(r"INSTRUCTION_WORKSPACES='([^']*)'", last)
    assert match, last
    expected = _config_workspaces(agent)
    assert expected
    assert set(match.group(1).split()) == expected


def test_each_hash_of_the_instruction_check_has_a_time_limit():
    text = (SCRIPTS / "daily-backup.sh").read_text()
    assert re.search(r'timeout "\$HASH_TIMEOUT" sha256sum', text)
    assert re.search(r'timeout "\$HASH_TIMEOUT" find skills', text)


def share_with(tmp_path, link=None):
    share = tmp_path / "share"
    (share / "memory").mkdir(parents=True)
    (share / "MEMORY.md").write_text("m")
    (share / "memory/2026-12-10.md").write_text("d")
    os.mkfifo(share / "AGENTS.md")
    if link:
        target = tmp_path / "target"
        target.write_text("t")
        path = share / link
        if path.is_dir():
            for child in path.iterdir():
                child.unlink()
            path.rmdir()
        elif path.exists():
            path.unlink()
        path.symlink_to(target)
    return share


def link_check(share):
    env = {"LINK_CHECK_SHARE": str(share), "LINK_CHECK_NAME": "infra", "LINK_CHECK_TIMEOUT": "10"}
    return run("workspace-link-check.sh", env=env, timeout=30)


@pytest.mark.parametrize("link", ["MEMORY.md", "DREAMS.md", "memory", "memory/2026-12-10.md"])
def test_the_link_check_reports_a_link(tmp_path, link):
    result = link_check(share_with(tmp_path, link))
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"workspace-link-check share=infra status=link path={link}\n" in result.stdout


def test_the_link_check_passes_a_share_with_no_link(tmp_path):
    result = link_check(share_with(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "workspace-link-check share=infra status=ok\n"


def test_the_link_check_fails_without_the_share(tmp_path):
    result = link_check(tmp_path / "none")
    assert result.returncode == 2
    assert "status=failed reason=no-share" in result.stdout


def backup_create(tmp_path, value):
    # A fake node records the arguments of the backup command of the day.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args = tmp_path / "args"
    node = bin_dir / "node"
    node.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "' + str(args) + '"\n')
    node.chmod(0o755)
    out = tmp_path / "out.tar.gz"
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "BACKUP_NO_WORKSPACE": value}
    result = run("daily-backup.sh", "--backup-create", str(out), env=env)
    recorded = args.read_text().splitlines() if args.exists() else None
    command = ["/app/openclaw.mjs", "backup", "create", "--verify", "--output", str(out)]
    return result, recorded, command


def test_the_daily_backup_keeps_the_workspaces_by_default(tmp_path):
    result, recorded, command = backup_create(tmp_path, "")
    assert result.returncode == 0, result.stderr
    assert recorded == command


def test_the_daily_backup_drops_the_workspaces_when_they_are_shares(tmp_path):
    # At OpenClaw v2026.12.1 the flag drops the workspace of every agent of the
    # gateway (src/commands/backup-shared.ts), so a gateway sets it only when
    # all of its workspaces are shares: infra and household.
    result, recorded, command = backup_create(tmp_path, "1")
    assert result.returncode == 0, result.stderr
    assert recorded == [*command, "--no-include-workspace"]


def test_the_daily_backup_refuses_another_value(tmp_path):
    result, recorded, _ = backup_create(tmp_path, "yes")
    assert result.returncode == 2
    assert recorded is None


# The gateways whose backup of the day drops the workspaces, and the value:
# infra since task 5.11 of effort 0017, after its restore test (task 5.10), and
# household since its switch, which moved its three workspaces in one step. The
# phase that moves the last workspace of another gateway to a share adds it
# here.
NO_WORKSPACE = {"household": "1", "infra": "1"}


def backup_no_workspace(agent) -> dict[str, str]:
    """Each setting of BACKUP_NO_WORKSPACE in the pod, by container: in its env,
    or as an assignment in its command (as ARCHIVE_SKIP of archive)."""
    pod = deployment(agent)["spec"]["template"]["spec"]
    found = {}
    for container in pod.get("initContainers", []) + pod["containers"]:
        for e in container.get("env", []):
            if e["name"] == "BACKUP_NO_WORKSPACE":
                found[container["name"]] = e.get("value")
        words = " ".join(container.get("command", []) + container.get("args", [])).split()
        for word in words:
            if word.startswith("BACKUP_NO_WORKSPACE="):
                found[container["name"]] = word.split("=", 1)[1]
    return found


@pytest.mark.parametrize("agent", GATEWAYS)
def test_only_a_gateway_on_shares_drops_the_workspaces_of_its_backup(agent):
    expected = {"backup": NO_WORKSPACE[agent]} if agent in NO_WORKSPACE else {}
    assert backup_no_workspace(agent) == expected
    if agent in NO_WORKSPACE:
        pod = deployment(agent)["spec"]["template"]["spec"]
        (backup,) = [c for c in pod["containers"] if c["name"] == "backup"]
        script = backup["command"][2]
        line = (
            'BACKUP_NO_WORKSPACE=1 OPENCLAW_CONFIG_PATH="$d/openclaw.json"'
            " exec sh /scripts/daily-backup.sh"
        )
        assert line in script.splitlines()[-1]


@pytest.mark.parametrize("agent", sorted(NO_WORKSPACE))
def test_each_workspace_of_a_gateway_that_drops_them_is_a_share_with_its_snapshot(agent):
    # The flag drops the workspace of every agent of the gateway
    # (daily-backup.sh), so each one must be on the share, which has a backup
    # of its own.
    config = json.loads((AGENTS / agent / "agent/config/openclaw.json").read_text())
    agents = config["agents"]
    assert "workspace" not in agents.get("defaults", {})
    workspaces = {entry["workspace"] for entry in agents["entries"].values()}
    assert workspaces
    pod = deployment(agent)["spec"]["template"]["spec"]
    (backup,) = [c for c in pod["containers"] if c["name"] == "backup"]
    claims = {v["name"]: v["persistentVolumeClaim"]["claimName"] for v in pod["volumes"] if "persistentVolumeClaim" in v}
    share = {m["mountPath"]: claims[m["name"]] for m in backup["volumeMounts"]
             if claims.get(m["name"], "").startswith("workspace-share")}
    assert workspaces == set(share), (workspaces, share)
    # One share for each workspace, each with a snapshot policy of its own:
    # workspace-share and workspace, or workspace-share-<agent> and
    # workspace-<agent>.
    assert len(set(share.values())) == len(workspaces)
    policies = {d["metadata"]["name"]: d["spec"]["sources"]
                for d in documents(AGENTS / agent / "workspace-backup/app/backup.yaml") if d["kind"] == "SnapshotPolicy"}
    assert set(policies) == {claim.replace("workspace-share", "workspace") for claim in share.values()}
    for path, claim in share.items():
        assert claim == "workspace-share" or path.endswith(claim.removeprefix("workspace-share")), (path, claim)
        assert {"pvc": {"name": claim}} in policies[claim.replace("workspace-share", "workspace")], claim
    listed = yaml.safe_load((AGENTS / agent / "kustomization.yaml").read_text())["resources"]
    assert "./workspace-backup/ks.yaml" in listed


@pytest.mark.parametrize("agent", ["infra", "household"])
def test_the_config_names_no_dreaming(agent):
    for name in ("openclaw.json", "openclaw-port.json"):
        text = (AGENTS / agent / "agent/config" / name).read_text()
        assert "dreaming" not in text.lower(), name
