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
    code, out = run_check(base, snapshot, work)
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
