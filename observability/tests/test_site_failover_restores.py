"""bin/site-failover removes each kopiur Restore that it makes once the
Restore has completed, and keeps a failed one (docs/operations/backups.md,
"A PVC (kopiur)").

The sites here are fakes: no kubectl runs.
"""

import importlib.util
import inspect
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin/site-failover"
RESTORE = "restore.kopiur.home-operations.com"
SNAPSHOT = "snapshot.kopiur.home-operations.com"


def load():
    loader = SourceFileLoader("site_failover", str(SCRIPT))
    spec = importlib.util.spec_from_loader("site_failover", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Site:
    """A site that answers get from a table and records each kubectl call."""

    def __init__(self, name, objects):
        self.name = name
        self.objects = objects
        self.calls = []

    def kubectl(self, *args, **kw):
        self.calls.append(args)

    def get(self, kind, name, ns, check=True):
        if kind == "persistentvolumeclaim":
            return None
        return self.objects[kind]


APP = {"namespace": "production", "prefix": "APP"}
PVC = {"name": "app-config", "policy": "app", "uid": 1000, "gid": 1000}


def sites(restore_phase):
    old = Site("old", {SNAPSHOT: {"status": {"phase": "Succeeded", "snapshot": {
        "identity": {"hostname": "production", "username": "production-app", "sourcePath": "/pvc/app-config"},
        "kopiaSnapshotID": "k1"}}}})
    new = Site("new", {RESTORE: {"status": {"phase": restore_phase, "progress": {"files": 3}}}})
    return old, new


def test_a_completed_restore_of_a_switchover_is_removed():
    failover = load()
    old, new = sites("Completed")
    failover.copy_pvc(old, new, APP, PVC, "20261129")
    rst = "app-config-switchover-20261129"
    assert new.calls[0][:2] == ("create", "-f")
    assert new.calls[-1] == ("delete", RESTORE, rst, "-n", "production", "--wait=false")
    assert len(new.calls) == 2


def test_a_failed_restore_of_a_switchover_stays():
    failover = load()
    old, new = sites("Failed")
    new.objects[RESTORE]["status"]["failure"] = {"reason": "x"}
    with pytest.raises(RuntimeError, match="failed"):
        failover.copy_pvc(old, new, APP, PVC, "20261129")
    assert [c for c in new.calls if c[0] == "delete"] == []


def test_the_promote_removes_each_restore_after_it_completes():
    source = inspect.getsource(load().promote)
    wait = source.index('o = wait(f"Restore {rst}", restored)')
    remove = source.index('remove_restore(new, app["namespace"], rst)')
    assert wait < remove
