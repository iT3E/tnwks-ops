"""The standby restore drill (kubernetes/apps/kopiur-system/standby-restore):
when a Restore of the drill ends, it writes its row into the results
ConfigMap, and only then deletes each drill Restore of that PVC that has
ended. The API here is a fake: nothing reaches a cluster.
"""

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/kopiur-system/standby-restore/app"
RESTORES = "/apis/kopiur.home-operations.com/v1alpha1/namespaces/production/restores"
ENTRY = {"namespace": "production", "pvc": "data", "prefix": "APP", "deployment": "app", "policy": "app",
         "uid": 1000, "gid": 1000}


def load():
    spec = importlib.util.spec_from_file_location("restore_drill", APP / "scripts/restore_drill.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Api:
    """Answers the drill's calls and records them. `phases` is what each GET of
    the new Restore returns, in turn; `left` are the drill Restores of the PVC
    that the list returns, beside the new one."""

    def __init__(self, phases, left=(), results=True):
        self.phases, self.left, self.results, self.calls = list(phases), list(left), results, []
        self.name = None

    def restore(self, name, phase):
        return {"metadata": {"name": name, "creationTimestamp": "2033-05-18T03:00:00Z"},
                "status": {"phase": phase, "progress": {"files": 3}, "logTail": "done",
                           "resolved": {"kopiaSnapshotID": "k1"},
                           "conditions": [{"type": "Ready", "status": "True",
                                           "lastTransitionTime": "2033-05-18T03:05:00Z"}]
                           if phase == "Completed" else []}}

    def __call__(self, method, path, body=None, content_type="application/json"):
        self.calls.append((method, path, body, content_type))
        if method == "GET" and "/deployments/" in path:
            return {"spec": {"replicas": 0}}
        if method == "GET" and path.endswith("/site-overrides"):
            return {"data": {}}
        if method == "GET" and "/persistentvolumeclaims/" in path:
            return {"metadata": {"name": "data"}}
        if method == "POST" and path == RESTORES:
            self.name = body["metadata"]["name"]
            return body
        if method == "GET" and path == f"{RESTORES}/{self.name}":
            return self.restore(self.name, self.phases.pop(0) if len(self.phases) > 1 else self.phases[0])
        if method == "GET" and path.startswith(f"{RESTORES}?labelSelector="):
            return {"items": [self.restore(self.name, self.phases[-1])] + [self.restore(n, p) for n, p in self.left]}
        if method == "PATCH":
            return {} if self.results else None
        if method == "DELETE":
            return {}
        raise AssertionError((method, path))

    def of(self, method):
        return [c for c in self.calls if c[0] == method]


@pytest.fixture
def drill(monkeypatch):
    module = load()
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    return module


def test_an_ended_drill_writes_its_row_and_then_removes_the_ended_restores(drill, monkeypatch):
    api = Api(["Restoring", "Completed"], left=[("data-drill-old", "Completed"), ("data-drill-stuck", "Restoring")])
    monkeypatch.setattr(drill, "api", api)
    assert drill.drill(ENTRY, "peer") is True
    (patch,) = api.of("PATCH")
    assert patch[1] == drill.RESULTS and patch[3] == "application/merge-patch+json"
    row = json.loads(patch[2]["data"]["production.data"])
    assert row == {"restore": api.name, "created": "2033-05-18T03:00:00Z", "phase": "Completed",
                   "ready": "2033-05-18T03:05:00Z"}
    deleted = [c[1].rsplit("/", 1)[1] for c in api.of("DELETE")]
    assert deleted == [api.name, "data-drill-old"]
    # The row comes before any delete.
    assert api.calls.index(patch) < api.calls.index(api.of("DELETE")[0])


def test_a_failed_drill_writes_a_failed_row(drill, monkeypatch):
    api = Api(["Failed"])
    monkeypatch.setattr(drill, "api", api)
    assert drill.drill(ENTRY, "peer") is False
    row = json.loads(api.of("PATCH")[0][2]["data"]["production.data"])
    assert row["phase"] == "Failed" and row["ready"] == ""
    assert [c[1].rsplit("/", 1)[1] for c in api.of("DELETE")] == [api.name]


def test_a_drill_still_running_at_the_deadline_writes_and_deletes_nothing(drill, monkeypatch):
    api = Api(["Restoring"], left=[("data-drill-old", "Completed")])
    monkeypatch.setattr(drill, "api", api)
    clock = iter(range(0, 10_000_000, 1000))
    monkeypatch.setattr(drill.time, "time", lambda: next(clock))
    assert drill.drill(ENTRY, "peer") is False
    assert api.of("PATCH") == [] and api.of("DELETE") == []


def test_no_restore_goes_when_the_row_can_not_be_written(drill, monkeypatch):
    api = Api(["Completed"], results=False)
    monkeypatch.setattr(drill, "api", api)
    with pytest.raises(RuntimeError, match="standby-restore-results"):
        drill.drill(ENTRY, "peer")
    assert api.of("DELETE") == []


def docs(path):
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def test_the_results_configmap_and_the_roles_on_it():
    (cm,) = docs(APP / "results.yaml")
    assert (cm["kind"], cm["metadata"]["namespace"], cm["metadata"]["name"]) == (
        "ConfigMap", "kopiur-system", "standby-restore-results")
    assert cm["metadata"]["annotations"]["kustomize.toolkit.fluxcd.io/ssa"] == "IfNotPresent"
    assert load().RESULTS == "/api/v1/namespaces/kopiur-system/configmaps/standby-restore-results"
    assert "./results.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    # The drill: get and patch on that one ConfigMap.
    rbac = {(d["kind"], d["metadata"].get("namespace"), d["metadata"]["name"]): d for d in docs(APP / "rbac.yaml")}
    role = rbac[("Role", "kopiur-system", "standby-restore-results")]
    assert role["rules"] == [{"apiGroups": [""], "resources": ["configmaps"],
                              "resourceNames": ["standby-restore-results"], "verbs": ["get", "patch"]}]
    binding = rbac[("RoleBinding", "kopiur-system", "standby-restore-results")]
    assert binding["subjects"] == [{"kind": "ServiceAccount", "name": "standby-restore", "namespace": "kopiur-system"}]
    # It deletes its own Restores.
    cluster = rbac[("ClusterRole", None, "standby-restore")]
    assert any(r["resources"] == ["restores"] and "delete" in r["verbs"] for r in cluster["rules"])
    # The collector: list of that one ConfigMap.
    evidence = {(d["kind"], d["metadata"].get("namespace"), d["metadata"]["name"]): d for d in
                docs(ROOT / "kubernetes/apps/monitoring/observability-evidence/app/rbac.yaml")}
    role = evidence[("Role", "kopiur-system", "observability-standby-restore-results")]
    assert role["rules"] == [{"apiGroups": [""], "resources": ["configmaps"],
                              "resourceNames": ["standby-restore-results"], "verbs": ["list"]}]
    binding = evidence[("RoleBinding", "kopiur-system", "observability-standby-restore-results")]
    assert binding["subjects"] == [{"kind": "ServiceAccount", "name": "observability-evidence", "namespace": "monitoring"}]
