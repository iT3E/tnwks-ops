"""The restore test of the workspace share of infra
(kubernetes/apps/ai/agents/infra/workspace-backup/restore-test/;
docs/apps/agent-platform-runbook.md, "The restore test of the infra
workspace share"): a Restore of one snapshot of the policy workspace into a
scratch volume, then a check Job that compares it with the live share.

The static tests hold the form: the Restore writes only the scratch claim,
the check mounts the share read only and has no secret, no token and no
network, the two steps run in order, and the test is listed only with the
name of a real snapshot. The container tests run the script of the check
Job in the agent image, as the pod runs it, on a fake share and a fake
restore. The share is live, so the script compares only the files of the
share whose ctime is at or before the time of the snapshot: a file changed,
added or deleted after it passes, and an old file that is missing or
different in the restore fails, and so do an old folder or link that is
missing, a file sha256sum can not read, and a folder of the share that
the check can not read or search, whatever its age. Below a folder of the
share with a cache directory tag nothing is compared, as kopia skips it. The output never names a file. Without
Docker they are skipped, except in CI, where they fail.
"""

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
TEST = INFRA / "workspace-backup/restore-test"
SNAPSHOT = re.compile(r"workspace-\d{14}")
PLACEHOLDER = "workspace-SET-ME"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def one(path: Path) -> dict:
    (only,) = docs(path)
    return only


def restore() -> dict:
    return one(TEST / "restore/restore.yaml")


def job() -> dict:
    return one(TEST / "check/job.yaml")


def pod() -> dict:
    return job()["spec"]["template"]["spec"]


def check() -> dict:
    (only,) = pod()["containers"]
    return only


def env() -> dict[str, str]:
    return {e["name"]: e["value"] for e in check()["env"]}


def flux() -> dict[str, dict]:
    return {d["metadata"]["name"]: d["spec"] for d in docs(TEST / "ks.yaml")}


def listed() -> bool:
    resources = yaml.safe_load((INFRA / "kustomization.yaml").read_text())["resources"]
    return "./workspace-backup/restore-test/ks.yaml" in resources


def test_the_restore_writes_only_the_scratch_claim():
    spec = restore()["spec"]
    claim = one(TEST / "restore/pvc.yaml")
    assert spec["target"] == {"pvcRef": {"name": claim["metadata"]["name"]}}
    assert claim["metadata"]["name"] not in {"workspace-share", "workspace-share-ro"}
    assert claim["spec"]["storageClassName"] == "${STORAGE_CLASS_DEFAULT}"
    assert claim["spec"]["resources"]["requests"]["storage"] == "2Gi"  # as finance
    assert set(spec["source"]) == {"snapshotRef"}


def test_the_restore_and_the_check_name_the_same_snapshot():
    name = restore()["spec"]["source"]["snapshotRef"]["name"]
    assert env()["SNAPSHOT"] == name
    assert SNAPSHOT.fullmatch(name) or name == PLACEHOLDER, name


def test_the_test_out_of_the_list_holds_the_placeholder_snapshot():
    if not listed():
        assert restore()["spec"]["source"]["snapshotRef"]["name"] == PLACEHOLDER
        assert env()["SNAPSHOT"] == PLACEHOLDER


def test_no_list_is_made_with_a_special_builtin():
    """A failed redirection of ':' ends the shell before '|| fail' runs."""
    assert not re.search(r"^\s*: *>", check()["args"][0], re.MULTILINE)


def test_the_test_is_never_listed_with_the_placeholder_snapshot():
    if listed():
        assert SNAPSHOT.fullmatch(restore()["spec"]["source"]["snapshotRef"]["name"])


def test_the_restore_mover_is_the_mover_of_the_backup():
    (backup,) = [d for d in docs(INFRA / "workspace-backup/app/backup.yaml") if d["kind"] == "SnapshotPolicy"]
    mover = restore()["spec"]["mover"]
    assert mover["securityContext"] == backup["spec"]["mover"]["securityContext"]
    for key, value in backup["spec"]["mover"]["podSecurityContext"].items():
        assert mover["podSecurityContext"][key] == value
    assert restore()["spec"]["credentialProjection"] == {"enabled": True}


def test_the_check_runs_after_the_restore_and_the_restore_after_the_backup():
    spec = flux()
    test = spec["agents-infra-workspace-restore-test"]
    check_ks = spec["agents-infra-workspace-restore-check"]
    assert {"name": "agents-infra-workspace-backup"} in test["dependsOn"]
    assert {"name": "kopiur-agents-infra-repository"} in test["dependsOn"]
    assert test["wait"] is True
    (expr,) = test["healthCheckExprs"]
    assert expr["kind"] == "Restore"
    assert {"name": "agents-infra-workspace-restore-test"} in check_ks["dependsOn"]
    assert {"name": "agents-infra-workspace-share"} in check_ks["dependsOn"]
    assert test["timeout"] == "45m"
    assert restore()["spec"]["failurePolicy"]["activeDeadlineSeconds"] < 45 * 60
    for s in spec.values():
        assert s["prune"] is True
        assert s["targetNamespace"] == "agents-infra"
        assert (ROOT / s["path"]).is_dir()


def test_the_check_runs_once_as_the_owner_of_the_share_with_no_secret_no_token_and_no_network():
    j = job()["spec"]
    p = pod()
    assert j["backoffLimit"] == 0
    assert p["restartPolicy"] == "Never"
    assert p["automountServiceAccountToken"] is False
    assert p["enableServiceLinks"] is False
    assert "serviceAccountName" not in p
    sc = check()["securityContext"]
    assert sc["readOnlyRootFilesystem"] is True
    assert sc["allowPrivilegeEscalation"] is False
    assert p["securityContext"]["runAsUser"] == 10001
    # The root is read only, so sort writes its temporary files to /work.
    assert env()["TMPDIR"] == "/work"
    # The image of the infra agent, the same release and digest.
    (agent,) = re.findall(r"image: &image (\S+)", (INFRA / "agent/app/deployment.yaml").read_text())
    assert check()["image"] == agent


def test_both_claims_are_read_only_at_their_root_and_the_lists_stay_in_memory():
    volumes = {v["name"]: v for v in pod()["volumes"]}
    assert volumes["restored"]["persistentVolumeClaim"] == {"claimName": "workspace-restore-test", "readOnly": True}
    assert volumes["live"]["persistentVolumeClaim"] == {"claimName": "workspace-share-ro", "readOnly": True}
    assert volumes["work"]["emptyDir"]["medium"] == "Memory"
    assert not any("secret" in v or "projected" in v for v in volumes.values())
    mounts = {m["name"]: m for m in check()["volumeMounts"]}
    assert mounts["restored"] == {"name": "restored", "mountPath": "/restored", "readOnly": True}
    assert mounts["live"] == {"name": "live", "mountPath": "/live", "readOnly": True}
    assert mounts["work"]["mountPath"] == "/work"
    assert not any("subPath" in m for m in mounts.values())


def test_no_count_of_the_share_is_in_git():
    """The count of the share is read at run time, never written down."""
    for path in TEST.rglob("*.yaml"):
        text = path.read_text()
        assert not re.search(r"\b(files|notes|bytes)=\d", text), path


# The container tests.

NAMES = ["AGENTS.md", "memory/2026-12-14.md", "memory/Draft Plan.md", "skills/s/SKILL.md", "data/blob.bin",
         "-dash.md"]


def make(root: Path) -> None:
    root.mkdir(parents=True)
    for name in NAMES:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"text of {name}\n")
    (root / "attic").mkdir()
    (root / "latest.md").symlink_to("memory/2026-12-14.md")



def run_check(base: Path, snapshot: str, work: str = "/work") -> tuple[int, str]:
    tool = docker()
    for path in (base, base / "restored", base / "live"):
        path.chmod(0o755)
    result = subprocess.run(
        [tool, "run", "--rm", "--quiet", "--network", "none", "--read-only", "--cap-drop", "ALL",
         "--security-opt", "no-new-privileges", "-u", f"{os.getuid()}:{os.getgid()}",
         "-v", f"{base / 'restored'}:/restored:ro", "-v", f"{base / 'live'}:/live:ro",
         "--tmpfs", work, *[a for k, v in env().items() if k != "SNAPSHOT" for a in ("-e", f"{k}={v}")],
         "-e", f"SNAPSHOT={snapshot}",
         "--entrypoint", "sh", check()["image"], "-c", check()["args"][0]],
        capture_output=True, text=True, timeout=300, check=False)
    return result.returncode, result.stdout + result.stderr


def checked(base: Path, snapshot: str, work: str = "/work") -> tuple[int, str]:
    return nameless(*run_check(base, snapshot, work))


def nameless(code: int, out: str) -> tuple[int, str]:
    """The result of a run, whose output names no file."""
    for name in [*NAMES, "Draft Plan", "SKILL", "blob", "memory/", "skills/", "New Note", "text of", "attic", "latest",
                 "drafts", "today", "tools", "filler",
                 "trees", "alpha", "beta", "gamma", "pytest", "ruff", "nodeids", "lastfailed"]:
        assert name not in out, out
    return code, out


def result(out: str) -> dict[str, str]:
    (line,) = [x for x in out.splitlines() if " result=" in x]
    return dict(part.split("=", 1) for part in line.split()[1:])


def reasons(out: str) -> set[str]:
    return set(result(out)["reason"].split(","))


def later() -> str:
    """The name of a snapshot at the next whole second, returned after it:
    each change before is older than the snapshot, each change after newer."""
    at = int(time.time()) + 1
    time.sleep(max(0.0, at - time.time()) + 0.2)
    return time.strftime("workspace-%Y%m%d%H%M%S", time.gmtime(at))


@pytest.fixture
def base():
    """A restore and a share with the same files, all older than the
    snapshot: its time is the next whole second, and the fixture returns
    after it, so each change of a test is newer than the snapshot."""
    path = scratch()
    make(path / "restored")
    make(path / "live")
    yield path, later()
    for p in path.rglob("*"):
        if not p.is_symlink():
            p.chmod(0o755)
    shutil.rmtree(path, ignore_errors=True)


TAG = "Signature: 8a477f597d28d172789f06886806bc55"
# Three tool cache folders in the shape of the run of 2026-12-15, with no
# name of the share: one with 5 files in 3 folders and two with 4 files in
# 2 folders each, the cache folder itself counted. kopia restored the three
# folders empty: 13 files and 4 folders missing.
CACHES = {
    "trees/alpha/.cache": ["CACHEDIR.TAG", "README.md", ".gitignore", "v/cache/one", "v/cache/two"],
    "trees/beta/.cache": ["CACHEDIR.TAG", ".gitignore", "v1/1111", "v1/2222"],
    "notes/gamma/.cache": ["CACHEDIR.TAG", ".gitignore", "v1/3333", "v1/4444"],
}


def caches(base: Path, tag: str) -> None:
    """The cache folders on the share, and as kopia restores them: each
    folder itself, empty."""
    for folder, names in CACHES.items():
        for name in names:
            path = base / "live" / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{tag}\n# a cache directory tag\n" if name == "CACHEDIR.TAG" else f"text of {name}\n")
        (base / "restored" / folder).mkdir(parents=True)


def test_the_same_files_pass_with_counts_only(base):
    path, snapshot = base
    code, out = checked(path, snapshot)
    assert code == 0, out
    assert result(out) == {"result": "ok", "files": "6", "notes": "5", "bytes": str(sum(
        len(f"text of {n}\n") for n in NAMES))}
    assert "workspace-restore-check compare missing=0 changed=0 only-restored=0 missing-dirs=0 missing-links=0 moved=0" in out
    assert "side=live files=6 older=6 newer=0 unreadable=0 closed-dirs=0 hashed=6 dirs=5 links=1 cache-dirs=0 unhashed=0" in out
    assert "unreadable=0 hashed=6 dirs=5 links=1" in out.split("side=restored")[1].splitlines()[0]


def test_a_file_the_share_changed_after_the_snapshot_passes(base):
    path, snapshot = base
    (path / "live/memory/2026-12-14.md").write_text("a later note\n")
    code, out = checked(path, snapshot)
    assert code == 0, out
    assert "side=live files=6 older=5 newer=1" in out
    assert "missing=0 changed=0 only-restored=1" in out


def test_a_file_added_to_the_share_after_the_snapshot_passes(base):
    path, snapshot = base
    (path / "live/memory/New Note.md").write_text("new\n")
    code, out = checked(path, snapshot)
    assert code == 0, out
    assert "side=live files=7 older=6 newer=1" in out


def test_a_file_deleted_from_the_share_after_the_snapshot_passes(base):
    path, snapshot = base
    (path / "live/data/blob.bin").unlink()
    code, out = checked(path, snapshot)
    assert code == 0, out
    assert "missing=0 changed=0 only-restored=1" in out


def test_an_old_file_missing_from_the_restore_fails(base):
    path, snapshot = base
    (path / "restored/skills/s/SKILL.md").unlink()
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"content"}
    assert "missing=1 changed=0" in out


def test_an_old_file_with_other_words_in_the_restore_fails(base):
    path, snapshot = base
    restored = path / "restored/AGENTS.md"
    restored.write_text(restored.read_text().upper())
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"content"}
    assert "missing=1 changed=0 only-restored=1" in out


def test_a_restored_file_that_cannot_be_read_fails(base):
    path, snapshot = base
    (path / "restored/data/blob.bin").chmod(0)
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"unreadable", "hash", "content"}
    assert "unreadable=1 hashed=5" in out


def test_an_empty_restore_fails(base):
    path, snapshot = base
    shutil.rmtree(path / "restored")
    (path / "restored").mkdir()
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"empty", "no-notes", "content", "dirs", "links"}


def test_an_old_live_file_sha256sum_cannot_read_fails(base):
    path, _snapshot = base
    (path / "live/data/blob.bin").chmod(0)
    code, out = checked(path, later())
    assert code == 1
    assert reasons(out) == {"live-unreadable", "hash"}
    assert "older=6 newer=0 unreadable=1 closed-dirs=0 hashed=5" in out
    assert "cache-dirs=0 unhashed=1" in out


@pytest.mark.parametrize("mode", [0o000, 0o111, 0o444])
def test_a_live_folder_the_check_cannot_read_or_search_fails_at_any_age(base, mode):
    """The restore lacks the folder, and the share hides it: without the
    count of closed folders this passed. The chmod makes the folder newer
    than the snapshot, so the count has no ctime cut."""
    path, snapshot = base
    shutil.rmtree(path / "restored/memory")
    (path / "live/memory").chmod(mode)
    try:
        code, out = checked(path, snapshot)
    finally:
        (path / "live/memory").chmod(0o755)
    assert code == 1
    # r--: find lists the names but can not stat them, so it takes them for
    # old files, and sha256sum can not read them (hash) as well.
    assert "live-unreadable" in reasons(out)
    assert reasons(out) <= {"live-unreadable", "hash"}
    assert "closed-dirs=1" in out


def test_an_old_link_missing_from_the_restore_fails(base):
    path, snapshot = base
    (path / "restored/latest.md").unlink()
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"links"}
    assert "missing-dirs=0 missing-links=1 moved=0" in out


def test_an_old_link_with_another_target_in_the_restore_fails(base):
    path, snapshot = base
    link = path / "restored/latest.md"
    link.unlink()
    link.symlink_to("AGENTS.md")
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"links"}


def test_an_old_empty_folder_missing_from_the_restore_fails(base):
    path, snapshot = base
    (path / "restored/attic").rmdir()
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"dirs"}
    assert "missing-dirs=1 missing-links=0 moved=0" in out


def test_a_folder_and_a_link_added_to_the_share_after_the_snapshot_pass(base):
    path, snapshot = base
    (path / "live/drafts").mkdir()
    (path / "live/today.md").symlink_to("AGENTS.md")
    code, out = checked(path, snapshot)
    assert code == 0, out


def test_a_missing_file_under_folders_older_than_the_snapshot_has_no_share_changed(base):
    """Another folder of the share changed after the snapshot, but not the
    folders of the missing file: a fault of the restore, not of the share."""
    path, snapshot = base
    (path / "live/memory/New Note.md").write_text("new\n")
    (path / "restored/skills/s/SKILL.md").unlink()
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"content"}
    assert "missing=1 changed=0 only-restored=0 missing-dirs=0 missing-links=0 moved=0" in out


def test_a_folder_renamed_after_the_snapshot_adds_share_changed(base):
    path, snapshot = base
    (path / "live/skills").rename(path / "live/tools")
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"content", "dirs", "share-changed"}
    assert "missing=1 changed=0 only-restored=1 missing-dirs=1 missing-links=0 moved=2" in out


def test_a_full_work_volume_fails_with_its_own_reason(base):
    path, _snapshot = base
    for side in ("restored", "live"):
        many = path / side / "data/many"
        many.mkdir()
        for i in range(100):
            (many / f"{i:04d}-filler-of-the-lists-longer-than-one-page.bin").write_text("x\n")
    code, out = checked(path, later(), work="/work:size=4k")
    assert code == 1
    assert result(out) == {"result": "failed", "reason": "work-full"}


def test_the_cache_folders_of_the_run_of_2026_12_15_pass_with_the_rule_of_kopia(base):
    path, _snapshot = base
    caches(path, TAG)
    code, out = checked(path, later())
    assert code == 0, out
    assert "missing=0 changed=0 only-restored=0 missing-dirs=0 missing-links=0 moved=0" in out
    assert "cache-dirs=3 unhashed=0" in out


@pytest.mark.parametrize("tag", [TAG.replace("8a47", "8a48"), TAG[:-1], "# " + TAG, TAG.lower()],
                         ids=["other-digits", "short", "not-first", "lower-case"])
def test_a_cache_tag_without_the_signature_is_compared_and_fails_as_the_run_did(base, tag):
    """Without the rule, the numbers of the run of 2026-12-15."""
    path, _snapshot = base
    caches(path, tag)
    code, out = checked(path, later())
    assert code == 1
    assert reasons(out) == {"content", "dirs"}
    assert "missing=13 changed=0 only-restored=0 missing-dirs=4 missing-links=0 moved=0" in out
    assert "cache-dirs=0" in out


def test_a_cache_tag_written_after_the_snapshot_hides_no_fault_of_the_restore(base):
    """An old note missing from the restore, and a tag written into its
    folder on the share after the snapshot: kopia skipped nothing there."""
    path, snapshot = base
    (path / "restored/memory/2026-12-14.md").unlink()
    (path / "live/memory/CACHEDIR.TAG").write_text(f"{TAG}\n")
    code, out = checked(path, snapshot)
    assert code == 1
    assert "content" in reasons(out)
    assert "missing=1 changed=0" in out
    assert "cache-dirs=0" in out


def test_a_cache_tag_rewritten_after_the_snapshot_no_longer_counts(base):
    """A tag older than the snapshot, written again in place after it: its
    ctime is newer, so the check compares that folder, whose old files kopia
    skipped. It fails with content and dirs, without share-changed (the
    folder itself did not change), and cache-dirs is one below the expected
    count."""
    path, _snapshot = base
    caches(path, TAG)
    snapshot = later()
    tag = path / "live/trees/beta/.cache/CACHEDIR.TAG"
    tag.write_text(tag.read_text())
    code, out = checked(path, snapshot)
    assert code == 1
    assert reasons(out) == {"content", "dirs"}
    assert "missing=3 changed=0 only-restored=0 missing-dirs=1 missing-links=0 moved=0" in out
    assert "cache-dirs=2 unhashed=0" in out


def test_the_same_tag_older_than_the_snapshot_skips_the_folder(base):
    """kopia skipped the folder and restored it empty."""
    path, _snapshot = base
    (path / "live/memory/CACHEDIR.TAG").write_text(f"{TAG}\n")
    for note in (path / "restored/memory").iterdir():
        note.unlink()
    code, out = checked(path, later())
    assert code == 0, out
    assert "cache-dirs=1" in out


def test_a_cache_tag_at_the_root_of_the_share_is_no_cache_folder(base):
    """kopia would keep nothing of the share: the check compares it all, and
    the empty restore fails."""
    path, _snapshot = base
    (path / "live/CACHEDIR.TAG").write_text(f"{TAG}\n")
    shutil.rmtree(path / "restored")
    (path / "restored").mkdir()
    code, out = checked(path, later())
    assert code == 1
    assert {"empty", "content"} <= reasons(out)
    assert "cache-dirs=0" in out


def test_a_cache_tag_that_is_a_link_is_no_cache_folder(base):
    """kopia v0.23.1 takes the tag with Lstat: a link to a good tag is no
    regular file, so kopia backs the folder up, and the check compares it."""
    path, _snapshot = base
    caches(path, TAG)
    for side in ("live", "restored"):
        (path / side / "tag.txt").write_text(f"{TAG}\n")
    tag = path / "live/trees/alpha/.cache/CACHEDIR.TAG"
    tag.unlink()
    tag.symlink_to("../../../tag.txt")
    code, out = checked(path, later())
    assert code == 1
    assert reasons(out) == {"content", "dirs", "links"}
    assert "missing=4 changed=0 only-restored=0 missing-dirs=2 missing-links=1 moved=0" in out
    assert "cache-dirs=2" in out


def test_a_cache_folder_missing_itself_from_the_restore_fails(base):
    """kopia keeps the folder: only its inside is skipped."""
    path, _snapshot = base
    caches(path, TAG)
    (path / "restored/trees/beta/.cache").rmdir()
    code, out = checked(path, later())
    assert code == 1
    assert reasons(out) == {"dirs"}
    assert "missing-dirs=1 missing-links=0 moved=0" in out
    assert "cache-dirs=3" in out


def test_a_work_volume_with_no_room_for_the_first_list_fails_with_its_own_reason(base):
    """The first write to /work is the list of the moved entries. With ':'
    the shell ended there, with no result line."""
    path, snapshot = base
    code, out = checked(path, snapshot, work="/work:nr_inodes=1")
    assert code == 1
    assert result(out) == {"result": "failed", "reason": "work-full"}
    assert " side=" not in out


def test_a_snapshot_older_than_each_file_proves_nothing(base):
    path, _snapshot = base
    code, out = checked(path, "workspace-20200101000000")
    assert code == 1
    assert reasons(out) == {"nothing-to-compare"}


@pytest.mark.parametrize("snapshot", ["workspace-SET-ME", "workspace-2026121410250", "workspace-20261399102500",
                                      "20261214102500", ""])
def test_a_wrong_snapshot_name_stops_first(base, snapshot):
    path, _snapshot = base
    code, out = checked(path, snapshot)
    assert code == 1
    assert out.strip() == "workspace-restore-check result=failed reason=snapshot-name"


# The restore test of the household notes (task 6.5 of effort 0017;
# household/workspace-backup/restore-test/): the same test for the coordinator,
# finance and health, with one script for all.

HOUSEHOLD = ROOT / "kubernetes/apps/ai/agents/household"
NOTES = HOUSEHOLD / "workspace-backup/restore-test"
AGENTS = ("coordinator", "finance", "health")
# What the household script changes in the script of infra, and nothing else.
SCRIPT_EDITS = [
    ('cd "$L"\n',
     'cd "$L"\n# The share is a soft NFS mount: a drop of some seconds gives errors, and a\n# list is then short. Each find of the share that fails leaves the file lost,\n# also inside a pipe, which hides its exit code. An entry that is gone, deleted\n# during the run, is no failure. In a variable for the shells of xargs too.\nSHARE=\'\ngone() {\n  case "$(stat -c x "$1" 2>&1 > /dev/null)" in\n    *": No such file or directory" | *": Not a directory") ;;\n    *) return 1 ;;\n  esac\n}\nfind() {\n  from=$1; shift\n  command find "$from" -ignore_readdir_race "$@" || gone "$from" || : > "$W/lost"\n}\'\nexport W SHARE\neval "$SHARE"\n'),
    ('    s=$1; shift\n',
     '    eval "$SHARE"; s=$1; shift\n'),
    ('      if [ "$(head -c 43 "$t" 2>/dev/null)" = "$s" ]; then stat -c %i "${t%/*}" 2>/dev/null; fi\n',
     '      { h=$(head -c 43 "$t") && { [ "$h" != "$s" ] || stat -c %i "${t%/*}"; }; } \\\n        || gone "$t" || : > "$W/lost"\n'),
    ('  if [ -f "$L/$p" ] && [ -z "$(find "$L/$p" -prune -newerct "@$at" 2>/dev/null)" ]; then\n',
     '  if [ -n "$(find "$L/$p" -prune -type f ! -newerct "@$at")" ]; then\n'),
    ('  at=$1; shift\n',
     '  eval "$SHARE"; at=$1; shift\n'),
    ('set -eu\n',
     'set -eu\n# Bytes, not characters: a file name can be no valid UTF-8.\nexport LC_ALL=C\n'),
    ('if [ -n "$bad" ]; then\n',
     '# A share that dropped out, even for a moment, proves nothing: a find of it\n# failed (lost), the last one here included, or a file still older than the\n# snapshot has no hash (unhashed). Only a path closed for uid 10001 explains\n# both (live-unreadable), and it must still be closed now.\nfind . > /dev/null\nif [ $((lu + lc)) -gt 0 ]; then\n  still=$(N \\( -type d \\( ! -readable -o ! -executable \\) -o -type f ! -newerct "@$at" ! -readable \\))\n  [ "$still" -gt 0 ] || fail share-lost\nelif [ -e "$W/lost" ] || [ "$uh" -gt 0 ]; then\n  fail share-lost\nfi\nif [ -n "$bad" ]; then\n'),
    ('W=/work\n',
     'W=/work\n# No message of a command: one could name a file. The exit code and the\n# lines of this script tell the result.\nexec 2>/dev/null\n'),
    ('[ "$lo" -gt 0 ] || bad=',
     '# A pass compares at least one file: a file that changed during the run is\n# not compared.\n[ "$lo" -gt 0 ] && [ $((lh - changed)) -gt 0 ] || bad='),
    ('reason=$1"; exit 1; }',
     'reason=$1 agent=$AGENT"; exit 11; }'),
    ('d=${SNAPSHOT#workspace-}\n',
     'd=${SNAPSHOT#workspace-"$AGENT"-}\n'),
    ('[ "$missing" -eq 0 ] || bad=',
     'other=$bad\n[ "$missing" -eq 0 ] || bad='),
    ('  [ "$moved" -eq 0 ] || bad="$bad share-changed"\n',
     '  code=10\n  if [ "$moved" -gt 0 ]; then\n    bad="$bad share-changed"\n    [ -n "$other" ] || [ "$moved" -ne $((missing + md + ml)) ] || code=12\n  fi\n'),
    ("tr ' ' ',') files=",
     "tr ' ' ',') agent=$AGENT files="),
    ('bytes=$rb"\n  exit 1\n',
     'bytes=$rb"\n  exit "$code"\n'),
    ('echo "workspace-restore-check result=ok files=',
     '# A pass says something: at least half of the restored files, and one note,\n# are the same on the share. Not .openclaw: OpenClaw writes its copy of the\n# skills there again and again. Each step writes a file of its own, with no\n# pipe, so a full memory volume is never a pass and never few-compared. grep\n# ends with 1 when it selects no line, and with 2 on an error.\nown() { grep -v \'^[^ ]*  \\./\\.openclaw/\' "$1" || [ $? -eq 1 ]; }\ncomm -12 "$W/live.sums" "$W/restored.sums" > "$W/both" || fail work-full\nown "$W/both" > "$W/same" || fail work-full\nown "$W/restored.sums" > "$W/all" || fail work-full\nsame=$(wc -l < "$W/same")\nif [ "$same" -eq 0 ] || [ $((2 * same)) -lt "$(wc -l < "$W/all")" ] || ! grep -q \'\\.md$\' "$W/same"; then\n  echo "workspace-restore-check result=failed reason=few-compared agent=$AGENT files=$rf notes=$rn bytes=$rb"\n  exit 13\nfi\necho "workspace-restore-check result=ok agent=$AGENT files='),
]


def notes(agent: str) -> tuple[dict, dict, dict]:
    claim, restored = docs(NOTES / f"restore/{agent}.yaml")
    return claim, restored, one(NOTES / f"check/{agent}.yaml")


def notes_names(agent: str) -> set[str]:
    _claim, restored, job = notes(agent)
    (container,) = job["spec"]["template"]["spec"]["containers"]
    return {restored["spec"]["source"]["snapshotRef"]["name"],
            *(e["value"] for e in container["env"] if e["name"] == "SNAPSHOT")}


def notes_listed() -> bool:
    return "./workspace-backup/restore-test/ks.yaml" in one(HOUSEHOLD / "kustomization.yaml")["resources"]


@pytest.mark.parametrize("agent", AGENTS)
def test_the_notes_test_is_listed_only_with_the_name_of_a_snapshot_of_its_agent(agent):
    (name,) = notes_names(agent)
    # The cleanup takes the line out first and sets the placeholder back in a
    # later change, so a test that is not listed can still hold a real name.
    real = re.fullmatch(rf"workspace-{agent}-\d{{14}}", name)
    assert real or (not notes_listed() and name == f"workspace-{agent}-SET-ME"), name


@pytest.mark.parametrize("agent", AGENTS)
def test_the_notes_restore_writes_only_its_scratch_claim_as_the_mover_of_the_backup(agent):
    claim, restored, _job = notes(agent)
    spec = restored["spec"]
    assert claim["metadata"]["name"] == f"workspace-{agent}-restore-test"
    assert claim["spec"]["storageClassName"] == "$" + "{STORAGE_CLASS_DEFAULT}"
    assert spec["target"] == {"pvcRef": {"name": claim["metadata"]["name"]}}
    assert set(spec["source"]) == {"snapshotRef"}
    assert spec["credentialProjection"] == {"enabled": True}
    (backup,) = [d for d in docs(HOUSEHOLD / "workspace-backup/app/backup.yaml")
                 if d["kind"] == "SnapshotPolicy" and d["metadata"]["name"] == f"workspace-{agent}"]
    mover = backup["spec"]["mover"]
    assert spec["mover"]["securityContext"] == mover["securityContext"]
    assert spec["mover"]["podSecurityContext"] == {**mover["podSecurityContext"], "fsGroup": 10001}


@pytest.mark.parametrize("agent", AGENTS)
def test_the_notes_check_reads_its_two_claims_and_leaves_its_verdict_in_the_job(agent):
    _claim, _restored, job = notes(agent)
    spec = job["spec"]
    template = spec["template"]
    p = template["spec"]
    (container,) = p["containers"]
    assert job["metadata"]["name"] == template["metadata"]["labels"]["app.kubernetes.io/name"] \
        == f"workspace-{agent}-restore-check"
    # The exit code goes into the condition of the Job, which nothing deletes.
    assert spec["podFailurePolicy"] == {"rules": [{"action": "FailJob", "onExitCodes": {
        "containerName": container["name"], "operator": "NotIn", "values": [0]}}]}
    assert spec["backoffLimit"] == 0 and p["restartPolicy"] == "Never"
    assert "ttlSecondsAfterFinished" not in spec
    # No network, no token, no secret, uid 10001.
    assert template["metadata"]["labels"]["agents.home.arpa/dns"] == "none"
    assert p["automountServiceAccountToken"] is False and "serviceAccountName" not in p
    assert "initContainers" not in p and "envFrom" not in container
    assert p["securityContext"]["runAsUser"] == 10001
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    volumes = {v["name"]: v for v in p["volumes"]}
    assert set(volumes) == {"restored", "live", "script", "work"}
    assert volumes["restored"]["persistentVolumeClaim"] == {
        "claimName": f"workspace-{agent}-restore-test", "readOnly": True}
    assert volumes["live"]["persistentVolumeClaim"] == {
        "claimName": f"workspace-share-{agent}-ro", "readOnly": True}
    assert volumes["script"]["configMap"] == {"name": "workspace-restore-check"}
    assert volumes["work"]["emptyDir"]["medium"] == "Memory"
    for mount in container["volumeMounts"]:
        assert "subPath" not in mount
        assert mount.get("readOnly") is True or mount["name"] == "work"
    values = {e["name"]: e.get("value") for e in container["env"]}
    assert values["AGENT"] == agent and values["TMPDIR"] == "/work"
    (image,) = re.findall(r"image: &image (\S+)", (HOUSEHOLD / "agent/app/deployment.yaml").read_text())
    assert container["image"] == image


def test_the_notes_checks_run_after_all_restores():
    spec = {d["metadata"]["name"]: d["spec"] for d in docs(NOTES / "ks.yaml")}
    first = spec["agents-household-workspace-restore-test"]
    second = spec["agents-household-workspace-restore-check"]
    assert {d["name"] for d in first["dependsOn"]} == {
        "kopiur-agents-household-repository", "agents-household-workspace-backup"}
    assert {d["name"] for d in second["dependsOn"]} == {
        "agents-household-workspace-restore-test", "agents-household-workspace-share"}
    assert first["wait"] is True and second["wait"] is False
    (expr,) = first["healthCheckExprs"]
    assert expr["kind"] == "Restore"
    for name, folder in ((first, "restore"), (second, "check")):
        assert name["prune"] is True and name["targetNamespace"] == "agents-household"
        assert ROOT / name["path"] == NOTES / folder
        assert one(NOTES / folder / "kustomization.yaml")["resources"] == [f"./{agent}.yaml" for agent in AGENTS]


def test_the_notes_script_is_the_script_of_infra_with_the_agent_and_the_exit_codes():
    want = check()["args"][0]
    for old, new in SCRIPT_EDITS:
        assert want.count(old) == 1, old
        want = want.replace(old, new)
    head, body = (NOTES / "check/check.sh").read_text().split("set -eu\n", 1)
    assert all(line.startswith("#") for line in head.splitlines())
    assert "set -eu\n" + body == want


def run_notes(base: Path, agent: str, snapshot: str, *extra: str, live: str = "ro") -> tuple[int, str]:
    tool = docker()
    for path in (base, base / "restored", base / "live"):
        path.chmod(0o755)
    (container,) = notes(agent)[2]["spec"]["template"]["spec"]["containers"]
    done = subprocess.run(
        [tool, "run", "--rm", "--quiet", "--network", "none", "--read-only", "--cap-drop", "ALL",
         "--security-opt", "no-new-privileges", "-u", f"{os.getuid()}:{os.getgid()}",
         "-v", f"{base / 'restored'}:/restored:ro", "-v", f"{base / 'live'}:/live:{live}",
         "-v", f"{NOTES / 'check/check.sh'}:/scripts/check.sh:ro", "--tmpfs", "/work",
         "-e", f"AGENT={agent}", "-e", "TMPDIR=/work", "-e", f"SNAPSHOT={snapshot}",
         *extra, "--entrypoint", container["command"][0], container["image"], *container["command"][1:]],
        capture_output=True, text=True, timeout=300, check=False)
    assert done.stderr == ""
    return nameless(done.returncode, done.stdout)


def of(agent: str, snapshot: str) -> str:
    return snapshot.replace("workspace-", f"workspace-{agent}-")


@pytest.mark.parametrize("agent", AGENTS)
def test_the_notes_pass_when_only_later_changes_differ(base, agent):
    path, snapshot = base
    (path / "live/AGENTS.md").write_text("other words\n")
    (path / "live/New Note.md").write_text("text of a new note\n")
    (path / "live/data/blob.bin").unlink()
    code, out = run_notes(path, agent, of(agent, snapshot))
    assert code == 0, out
    assert result(out)["result"] == "ok" and result(out)["agent"] == agent
    assert "newer=2" in out and "only-restored=2" in out


def test_an_old_note_missing_from_the_restore_ends_with_10(base):
    path, snapshot = base
    (path / "restored/memory/Draft Plan.md").unlink()
    code, out = run_notes(path, "finance", of("finance", snapshot))
    assert code == 10, out
    assert reasons(out) == {"content"}


def test_only_a_folder_renamed_after_the_snapshot_ends_with_12(base):
    path, snapshot = base
    (path / "live/skills").rename(path / "live/tools")
    code, out = run_notes(path, "coordinator", of("coordinator", snapshot))
    assert code == 12, out
    assert reasons(out) == {"content", "dirs", "share-changed"}


def test_a_renamed_folder_does_not_hide_a_fault_of_the_restore(base):
    path, snapshot = base
    (path / "live/skills").rename(path / "live/tools")
    (path / "restored/AGENTS.md").unlink()
    code, out = run_notes(path, "coordinator", of("coordinator", snapshot))
    assert code == 10, out
    assert "share-changed" in reasons(out)


@pytest.mark.parametrize("name", ["workspace-coordinator-SET-ME", "workspace-finance-20261228103300",
                                  "workspace-20261228103300"])
def test_a_name_that_is_no_snapshot_of_the_agent_ends_with_11(base, name):
    path, _snapshot = base
    code, out = run_notes(path, "coordinator", name)
    assert code == 11, out
    assert reasons(out) == {"snapshot-name"}


@pytest.mark.parametrize("agent", ["finance", "health"])
def test_an_empty_restore_of_the_notes_is_no_pass(base, agent):
    path, snapshot = base
    shutil.rmtree(path / "restored")
    (path / "restored").mkdir()
    code, out = run_notes(path, agent, of(agent, snapshot))
    assert code == 10, out
    assert {"empty", "no-notes"} <= reasons(out)


def test_a_share_with_no_file_older_than_the_snapshot_is_no_pass(base):
    path, _snapshot = base
    code, out = run_notes(path, "finance", "workspace-finance-20200101000000")
    assert code == 10, out
    assert reasons(out) == {"nothing-to-compare"}


@pytest.mark.parametrize("closed", ["live/memory", "live/data/blob.bin", "restored/memory"])
def test_a_note_the_check_cannot_read_fails_and_names_nothing(base, closed):
    path, _snapshot = base
    (path / closed).chmod(0)
    # The snapshot is newer than the chmod, which moves the ctime.
    code, out = run_notes(path, "coordinator", of("coordinator", later()))
    assert code == 10, out
    assert reasons(out) & {"unreadable", "live-unreadable"}


# sha256sum for a share that drops out: after STOP files the root of the share
# is closed, so each later read of it fails, as on a lost mount.
LOST = """#!/bin/sh
[ "$PWD" = /live ] || exec /usr/bin/sha256sum "$@"
shift
n=0
for f; do
  [ "$n" -lt "$STOP" ] || chmod 0 /live
  /usr/bin/sha256sum -- "$f"
  n=$((n + 1))
done
chmod 0 /live
"""


@pytest.mark.parametrize("stop", [3, len(NAMES)], ids=["halfway", "after-the-hash"])
def test_a_share_lost_during_the_check_ends_with_11(base, stop):
    path, snapshot = base
    # A fault of the restore that the lost share would hide.
    (path / "restored/attic").rmdir()
    stub = path / "stub"
    stub.mkdir()
    (stub / "sha256sum").write_text(LOST)
    (stub / "sha256sum").chmod(0o755)
    code, out = run_notes(path, "coordinator", of("coordinator", snapshot), "-v", f"{stub}:/stub:ro",
                          "-e", "PATH=/stub:/usr/local/bin:/usr/bin:/bin", "-e", f"STOP={stop}", live="rw")
    assert code == 11, out
    assert reasons(out) == {"share-lost"}
    assert f"hashed={stop} dirs=0 links=0" in out


def test_a_name_that_is_not_utf_8_passes(base):
    path, _snapshot = base
    for side in ("restored", "live"):
        (path / side / os.fsdecode(b"caf\xe9.md")).write_text("text\n")
    code, out = run_notes(path, "finance", of("finance", later()), "-e", "LC_ALL=C.UTF-8")
    assert code == 0, out
    assert "older=7" in out and "unhashed=0" in out


# A drop of the share for one call of a tool, and then it is back.
DROP_LIST = """#!/bin/sh
case "$PWD $*" in "/live "*"$DROP"*) ;; *) exec /usr/bin/find "$@" ;; esac
chmod 0 /live
/usr/bin/find "$@"
code=$?
chmod 755 /live
exit "$code"
"""
DROP_HASH = """#!/bin/sh
[ "$PWD" = /live ] || exec /usr/bin/sha256sum "$@"
shift
for f; do
  [ "$f" != "$DROP" ] || chmod 0 /live
  /usr/bin/sha256sum -- "$f"
  chmod 755 /live
done
"""


@pytest.mark.parametrize("tool,text,drop", [
    ("find", DROP_LIST, "-type d ! -path . "),
    ("find", DROP_LIST, "-type l "),
    ("sha256sum", DROP_HASH, "./data/blob.bin"),
], ids=["folders", "links", "hash"])
def test_a_short_drop_of_the_share_ends_with_11(base, tool, text, drop):
    path, snapshot = base
    # Faults of the restore that the drop would hide.
    (path / "restored/attic").rmdir()
    (path / "restored/latest.md").unlink()
    (path / "restored/data/blob.bin").write_text("other words\n")
    stub = path / "stub"
    stub.mkdir()
    (stub / tool).write_text(text)
    (stub / tool).chmod(0o755)
    code, out = run_notes(path, "finance", of("finance", snapshot), "-v", f"{stub}:/stub:ro",
                          "-e", "PATH=/stub:/usr/local/bin:/usr/bin:/bin", "-e", f"DROP={drop}", live="rw")
    assert code == 11, out
    assert reasons(out) == {"share-lost"}


def test_a_file_changed_and_a_file_deleted_during_the_check_pass(base):
    path, snapshot = base
    stub = path / "stub"
    stub.mkdir()
    (stub / "sha256sum").write_text("""#!/bin/sh
/usr/bin/sha256sum "$@"
[ "$PWD" = /live ] || exit 0
echo new >> AGENTS.md
rm data/blob.bin
""")
    (stub / "sha256sum").chmod(0o755)
    for name in ("AGENTS.md", "data/blob.bin"):
        (path / "restored" / name).write_text("other words\n")
    code, out = run_notes(path, "finance", of("finance", snapshot), "-v", f"{stub}:/stub:ro",
                          "-e", "PATH=/stub:/usr/local/bin:/usr/bin:/bin", live="rw")
    assert code == 0, out
    assert "missing=0 changed=2" in out


def busy(path: Path, extra: list[str], keep: list[str]) -> str:
    """The extra files on both sides, then a snapshot, then a change of each
    file of the share that is not in keep. The restore of a changed file is
    bad: the check does not compare it."""
    for side in ("restored", "live"):
        for name in extra:
            file = path / side / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"text of {name}\\n")
    snapshot = later()
    for name in {*NAMES, *extra} - {*keep}:
        (path / "live" / name).write_text("new words\\n")
        (path / "restored" / name).write_text("bad\\n")
    return snapshot


FILLERS = [f"filler/{i}.md" for i in range(20)]
SKILLS = [f".openclaw/skills/{i}/SKILL.md" for i in range(20)]
BLOBS = [f"filler/{i}.bin" for i in range(20)]


@pytest.mark.parametrize("extra,keep", [
    (FILLERS, ["AGENTS.md"]),
    (SKILLS, SKILLS),
    (BLOBS, [*BLOBS, "data/blob.bin"]),
], ids=["one-of-many", "only-openclaw", "no-note"])
def test_a_check_that_compared_too_little_ends_with_13(base, extra, keep):
    path, _snapshot = base
    snapshot = busy(path, extra, keep)
    code, out = run_notes(path, "health", of("health", snapshot))
    assert code == 13, out
    assert reasons(out) == {"few-compared"}


def test_a_normal_day_of_edits_passes(base):
    path, _snapshot = base
    snapshot = busy(path, [*FILLERS, *SKILLS], [*FILLERS, *NAMES[2:]])
    (path / "live/New Note.md").write_text("text of a new note\\n")
    (path / "live/data/blob.bin").unlink()
    code, out = run_notes(path, "health", of("health", snapshot))
    assert code == 0, out
    assert result(out)["result"] == "ok"


@pytest.mark.parametrize("kind,want", [("fault", 10), ("lost", 11), ("renamed", 12)])
def test_a_fault_a_lost_share_and_a_rename_come_before_too_little_compared(base, kind, want):
    path, _snapshot = base
    snapshot = busy(path, FILLERS, ["AGENTS.md", "skills/s/SKILL.md"])
    stub = path / "stub"
    stub.mkdir()
    if kind == "fault":
        (path / "restored/skills/s/SKILL.md").write_text("bad\\n")
    if kind == "lost":
        (stub / "sha256sum").write_text(DROP_HASH)
        (stub / "sha256sum").chmod(0o755)
    if kind == "renamed":
        (path / "live/skills").rename(path / "live/tools")
    code, out = run_notes(path, "finance", of("finance", snapshot), "-v", f"{stub}:/stub:ro",
                          "-e", "PATH=/stub:/usr/local/bin:/usr/bin:/bin", "-e", "DROP=./AGENTS.md", live="rw")
    assert code == want, out


@pytest.mark.parametrize("full", ["both", "same", "all"])
def test_a_full_work_volume_at_the_last_lists_ends_with_11(base, full):
    path, snapshot = base
    stub = path / "stub"
    stub.mkdir()
    # The list goes to /dev/full: each write to it finds no space.
    (stub / "comm").write_text("""#!/bin/sh
[ "$1" = -12 ] || exec /usr/bin/comm "$@"
[ "$FULL" != both ] || exec /usr/bin/comm "$@" > /dev/full
ln -s /dev/full "/work/$FULL"
exec /usr/bin/comm "$@"
""")
    (stub / "comm").chmod(0o755)
    code, out = run_notes(path, "health", of("health", snapshot), "-v", f"{stub}:/stub:ro",
                          "-e", "PATH=/stub:/usr/local/bin:/usr/bin:/bin", "-e", f"FULL={full}")
    assert code == 11, out
    assert reasons(out) == {"work-full"}
