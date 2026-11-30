"""Weekly standby restore: the peer site's newest kopiur snapshot of each
listed PVC, restored into this site's copy of the PVC, wherever the app is
off here (docs/wsl/multi-site.md, docs/operations/backups.md).

It keeps the standby's PVCs current and is a standing restore drill: a failed
or empty restore fails the Job (KubeJobFailed), and StandbyRestoreDrillStale
fires when there has been no successful run for 8 days.

Skipped for an app that runs on this site (its Deployment or StatefulSet has
replicas) or that has site-overrides here (a switchover is under way). A
StatefulSet's PVC doesn't exist on the standby until its pod has run; an entry
with `create` has the restore create it (as bin/site-failover does), and the
StatefulSet adopts it when it scales up.

When a Restore of a drill ends, or at the deadline, the drill logs its phase,
progress and log tail, writes its row into the ConfigMap
kopiur-system/standby-restore-results (the key <namespace>.<pvc>: the Restore,
its creation time, its phase and the time it became Ready), and then deletes
that Restore and each drill Restore of that PVC that has ended. The
observability collector reads those rows as the drill's evidence. A drill
that is not ok writes a failed row: phase TimedOut at the deadline, and
Failed for a Restore that completed with no snapshot. A drill that fails on
one entry goes on with the next, and the Job fails at the end.
"""
import datetime
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

SA = "/var/run/secrets/kubernetes.io/serviceaccount"
RESTORE_API = "/apis/kopiur.home-operations.com/v1alpha1"
LABEL = "app.kubernetes.io/name=standby-restore"
RESULTS = "/api/v1/namespaces/kopiur-system/configmaps/standby-restore-results"
ENDED = ("Completed", "Succeeded", "Failed", "TimedOut")


def log(msg):
    print(f"{datetime.datetime.now(datetime.timezone.utc):%H:%M:%S} {msg}", flush=True)


def api(method, path, body=None, content_type="application/json"):
    with open(f"{SA}/token") as f:
        token = f.read()
    url = f"https://{os.environ['KUBERNETES_SERVICE_HOST']}:{os.environ['KUBERNETES_SERVICE_PORT']}{path}"
    req = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": content_type, "Accept": "application/json"},
    )
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise RuntimeError(f"{method} {path}: {e.code} {e.read().decode()[:300]}") from e


def result_row(restore, phase):
    """The evidence of a drill Restore: its name, its creation time, the phase
    of the drill, and the time its Ready condition became True (empty if it
    did not)."""
    st = restore.get("status") or {}
    ready = next((c for c in st.get("conditions") or []
                  if c.get("type") == "Ready" and c.get("status") == "True"), {})
    return {"restore": restore["metadata"]["name"], "created": restore["metadata"].get("creationTimestamp", ""),
            "phase": phase, "ready": ready.get("lastTransitionTime", "") if phase != "Failed" else ""}


def record(ns, pvc, restore, phase):
    """Write the row of a Restore into the results ConfigMap (a merge patch of
    one key). An error stops this entry before any delete, so the Restore
    stays as the evidence."""
    st = restore.get("status") or {}
    log(f"{ns}/{pvc}: {restore['metadata']['name']} phase {st.get('phase')} (drill {phase}) progress "
        f"{json.dumps(st.get('progress') or {})} log {(st.get('logTail') or '')[-300:]!r}")
    if api("PATCH", RESULTS, {"data": {f"{ns}.{pvc}": json.dumps(result_row(restore, phase), sort_keys=True)}},
           content_type="application/merge-patch+json") is None:
        raise RuntimeError(f"{RESULTS}: not found")


def remove_ended(ns, pvc, name):
    """Delete the Restore of this drill (its row is written) and each drill
    Restore of the PVC that has ended. kopiur gives a restore target no owner
    reference, so the PVC stays."""
    found = api("GET", f"{RESTORE_API}/namespaces/{ns}/restores?labelSelector={LABEL},tnwks.us/pvc={pvc}") or {}
    for i in found.get("items", []):
        if i["metadata"]["name"] == name or (i.get("status") or {}).get("phase") in ENDED:
            log(f"{ns}/{pvc}: deleting the drill Restore {i['metadata']['name']}")
            api("DELETE", f"{RESTORE_API}/namespaces/{ns}/restores/{i['metadata']['name']}")


def drill(entry, repository):
    ns, pvc, prefix = entry["namespace"], entry["pvc"], entry["prefix"]
    kind, workload = entry.get("workload", f"deployment/{entry.get('deployment')}").split("/", 1)
    dep = api("GET", f"/apis/apps/v1/namespaces/{ns}/{kind}s/{workload}")
    if dep is None:
        log(f"{ns}/{pvc}: no {kind} {workload} here; skipped")
        return True
    if dep["spec"].get("replicas", 1) > 0:
        log(f"{ns}/{pvc}: {workload} runs on this site; skipped")
        return True
    ov = (api("GET", "/api/v1/namespaces/flux-system/configmaps/site-overrides") or {}).get("data") or {}
    if any(k.startswith(prefix + "_") for k in ov):
        log(f"{ns}/{pvc}: site-overrides for {prefix}_* (a switchover); skipped")
        return True
    target = {"pvcRef": {"name": pvc}}
    if api("GET", f"/api/v1/namespaces/{ns}/persistentvolumeclaims/{pvc}") is None:
        if not entry.get("create"):
            log(f"{ns}/{pvc}: PVC missing")
            return False
        c = entry["create"]
        log(f"{ns}/{pvc}: no PVC here yet; the restore creates it ({c['capacity']}, {c['storageClass']})")
        target = {"pvc": {"name": pvc, "capacity": c["capacity"], "storageClassName": c["storageClass"],
                          "accessModes": ["ReadWriteOnce"]}}

    name = f"{pvc}-drill-{datetime.datetime.now(datetime.timezone.utc):%Y%m%d%H%M}"
    log(f"{ns}/{pvc}: Restore {name} from {repository} ({ns}/{ns}-{entry['policy']}, newest)")
    api("POST", f"{RESTORE_API}/namespaces/{ns}/restores", {
        "apiVersion": "kopiur.home-operations.com/v1alpha1",
        "kind": "Restore",
        "metadata": {"name": name, "namespace": ns, "labels": {"app.kubernetes.io/name": "standby-restore", "tnwks.us/pvc": pvc}},
        "spec": {
            "repository": {"kind": "ClusterRepository", "name": repository},
            "source": {"identity": {"hostname": ns, "username": f"{ns}-{entry['policy']}", "sourcePath": f"/pvc/{pvc}"}},
            "target": target,
            "credentialProjection": {"enabled": True},
            "options": {"enableFileDeletion": True},
            "mover": {"securityContext": {"runAsUser": entry["uid"], "runAsGroup": entry["gid"]}},
        },
    })
    deadline = time.time() + 1800
    o = {}
    while time.time() < deadline:
        o = api("GET", f"{RESTORE_API}/namespaces/{ns}/restores/{name}") or o
        st = o.get("status", {})
        phase = st.get("phase")
        if phase in ("Completed", "Succeeded"):
            sid = (st.get("resolved") or {}).get("kopiaSnapshotID")
            log(f"{ns}/{pvc}: restored snapshot {sid} {json.dumps(st.get('progress') or {})} {json.dumps(st.get('timing') or {})}")
            ok = bool(sid)
            # A restore with no snapshot is a failed drill.
            drill_phase = phase if ok else "Failed"
            break
        if phase == "Failed":
            log(f"{ns}/{pvc}: FAILED {json.dumps(st.get('failure') or {})[:300]} {(st.get('logTail') or '')[-300:]}")
            ok, drill_phase = False, "Failed"
            break
        time.sleep(15)
    else:
        # A timed-out drill is a failed drill.
        log(f"{ns}/{pvc}: timed out (phase {o.get('status', {}).get('phase')})")
        ok, drill_phase = False, "TimedOut"

    # Only once this run's row is written: until then, the Restores of the
    # drills before are the evidence.
    if o.get("metadata"):
        record(ns, pvc, o, drill_phase)
        remove_ended(ns, pvc, name)
    return ok


def main():
    repository = os.environ["PEER_REPOSITORY"]
    entries = json.loads(os.environ["ENTRIES"])
    results = []
    for e in entries:
        try:
            results.append(drill(e, repository))
        except Exception as exc:  # the next entry still runs; the Job fails at the end
            log(f"{e.get('namespace')}/{e.get('pvc')}: ERROR {exc}")
            results.append(False)
    if not all(results):
        sys.exit(1)
    log("all standby restores OK")


if __name__ == "__main__":
    main()
