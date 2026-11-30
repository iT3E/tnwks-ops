"""Read-only, bounded Kubernetes evidence exporter; never reads Secrets or mutates APIs."""

from __future__ import annotations

import argparse
import datetime as dt
import http.client
import json
import logging
import math
import os
import random
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

logger = logging.getLogger(__name__)


def timestamp(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def quote(value: object) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class Metrics:
    def __init__(self):
        self.lines: list[str] = []

    def add(self, metric_name: str, value: float | None, **labels):
        if value is None or not math.isfinite(float(value)):
            return
        suffix = ",".join(f'{key}="{quote(val)}"' for key, val in sorted(labels.items()))
        self.lines.append(f"{metric_name}{{{suffix}}} {float(value):.12g}")

    def render(self) -> bytes:
        return ("\n".join(self.lines) + "\n").encode()


class Kubernetes:
    def __init__(self, endpoint: str | None = None):
        host = os.environ.get("KUBERNETES_SERVICE_HOST", "kubernetes.default.svc")
        port = os.environ.get("KUBERNETES_SERVICE_PORT_HTTPS", "443")
        self.endpoint = endpoint or f"https://{host}:{port}"
        base = Path("/var/run/secrets/kubernetes.io/serviceaccount")
        self.token_file = base / "token"
        self.context = ssl.create_default_context(cafile=str(base / "ca.crt"))
        self.deadline = math.inf

    def begin(self):
        self.deadline = time.monotonic() + 10

    def get(self, path: str) -> dict:
        request = urllib.request.Request(self.endpoint + path, headers={
            "Authorization": "Bearer " + self.token_file.read_text().strip(),
            "Accept": "application/json",
        })
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("evidence collection deadline exceeded")
        with urllib.request.urlopen(request, timeout=min(3, remaining), context=self.context) as response:
            # Response size is bounded; a scale change must be reviewed rather than silently
            # consume unbounded memory or emit private API response contents into logs.
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError("Kubernetes response exceeds the configured evidence budget")
            return json.loads(raw)


class Collector:
    def __init__(self, api, inventory: dict, cluster: str, clock=time.time):
        self.api, self.inventory, self.cluster, self.clock = api, inventory, cluster, clock
        self.last_success: dict[str, float] = {}
        # Desired replicas per app on this site, from the last workloads pass.
        self.desired: dict[str, int] = {}
        self.lock = threading.Lock()

    def expected_databases(self):
        if "databases" in self.inventory:
            return self.inventory["databases"]
        return [{"name": db, "app": app["name"], "namespace": "databases", "cluster": cluster}
                for app in self.inventory["apps"] for cluster in app["clusters"]
                for db in app.get("databases", [])]

    def ingress_for(self, cluster):
        return [name for name in self.inventory.get("ingress", [])
                if "clusters" not in name or cluster in name["clusters"]]

    def collect(self) -> bytes:
        with self.lock:
            return self._collect()

    def _collect(self) -> bytes:
        metrics = Metrics()
        if hasattr(self.api, "begin"):
            self.api.begin()
        now = self.clock()
        labels = {"observer_cluster": self.cluster, "k8s_cluster": self.cluster}
        metrics.add("homelab_observer_info", 1, **labels)
        for site in self.inventory["sites"]:
            metrics.add("homelab_expected_site_info", 1, k8s_cluster=site["cluster"],
                        site=site["id"], observer_cluster=self.cluster)
        for app in self.inventory["apps"]:
            for cluster in app["clusters"]:
                for workload in app["workloads"]:
                    kind, name = workload.split("/", 1)
                    metrics.add("homelab_expected_workload_info", 1, app=app["name"],
                                namespace=app["namespace"], k8s_cluster=cluster,
                                kind=kind, workload=name, tier=app["tier"],
                                observer_cluster=self.cluster)
                # This exporter cannot certify a database fence or an application restore
                # from a Ready workload. Unsupported evidence is deliberately absent.

        for site in self.inventory["sites"]:
            for name in self.ingress_for(site["cluster"]):
                metrics.add("homelab_expected_ingress_info", 1, k8s_cluster=site["cluster"],
                            name=name["name"], vip=name["vip"], observer_cluster=self.cluster)

        # A recovery point needs data to back up: catalogue apps with PVCs or
        # databases, and every expected database's app. A restore time needs a
        # drill, which covers warm apps' PVCs.
        defaults = self.inventory.get("objectives", {})
        rpo = {}
        for app in self.inventory["apps"]:
            objectives = {**defaults, **app.get("objectives", {})}
            for cluster in app["clusters"]:
                if "rpo" in objectives and (app.get("pvcs") or app.get("databases")):
                    rpo[(app["name"], cluster)] = objectives["rpo"]
                if "rto" in objectives and app.get("pvcs") and app.get("tier") == "warm":
                    metrics.add("homelab_app_recovery_objective_seconds", objectives["rto"], app=app["name"],
                                objective="rto", k8s_cluster=cluster, observer_cluster=self.cluster)
        for database in self.expected_databases():
            if "rpo" in defaults:
                rpo.setdefault((database["app"], database["cluster"]), defaults["rpo"])
        for (name, cluster), seconds in sorted(rpo.items()):
            metrics.add("homelab_app_recovery_objective_seconds", seconds, app=name,
                        objective="rpo", k8s_cluster=cluster, observer_cluster=self.cluster)

        for database in self.inventory.get("other_databases", []):
            labels_ = {key: value for key, value in database.items() if key != "clusters"}
            for site in self.inventory["sites"]:
                if site["cluster"] in database.get("clusters", [site["cluster"]]):
                    metrics.add("homelab_expected_other_database_info", 1, k8s_cluster=site["cluster"],
                                observer_cluster=self.cluster, **labels_)

        # The AI domain: each declared part on each site, run there or absent
        # by design, and the checks, result lines and backups it must have.
        ai = self.inventory.get("ai", {})
        for part in ai.get("parts", []):
            labels_ = {key: part[key] for key in ("trust_domain", "part", "namespace", "kind", "workload")}
            for site in self.inventory["sites"]:
                name = ("homelab_expected_ai_part_info" if site["cluster"] in part["clusters"]
                        else "homelab_absent_ai_part_info")
                metrics.add(name, 1, k8s_cluster=site["cluster"], observer_cluster=self.cluster, **labels_)
        for kind, name, keys in (("schedules", "homelab_ai_schedule_objective_seconds", ("namespace", "cronjob")),
                                 ("results", "homelab_expected_ai_result_info", ("check",)),
                                 ("backups", "homelab_ai_backup_objective_seconds", ("namespace", "policy"))):
            for item in ai.get(kind, []):
                for cluster in item["clusters"]:
                    metrics.add(name, item.get("within", 1), k8s_cluster=cluster, observer_cluster=self.cluster,
                                trust_domain=item["trust_domain"], **{key: item[key] for key in keys})

        for database in self.expected_databases():
            metrics.add("homelab_expected_database_info", 1, app=database["app"],
                        namespace=database["namespace"], db_cluster=database["name"],
                        k8s_cluster=database["cluster"], observer_cluster=self.cluster)

        sections = {
            "workloads": self.workloads,
            "flux": self.flux,
            "overrides": self.overrides,
            "databases": self.databases,
            "services": self.services,
            "recovery": self.recovery,
            "backups": self.backups,
        }
        successes = []
        for name, function in sections.items():
            section = Metrics()
            try:
                function(section, labels)
            except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
                # Do not print the response body, token, resource contents or error URL.
                logger.warning("evidence collection failed: %s", name)
                successes.append(False)
                metrics.add("homelab_collection_success", 0, collector=name, **labels)
            else:
                successes.append(True)
                self.last_success[name] = now
                metrics.lines.extend(section.lines)
                metrics.add("homelab_collection_success", 1, collector=name, **labels)
            metrics.add("homelab_collection_last_success_timestamp_seconds",
                        self.last_success.get(name), collector=name, **labels)
        if all(successes):
            self.last_success["all"] = now
        metrics.add("homelab_observer_last_success_timestamp_seconds",
                    self.last_success.get("all"), **labels)
        return metrics.render()

    def workloads(self, metrics: Metrics, labels: dict):
        self.desired = {}
        by_namespace: dict[str, list] = {}
        for app in self.inventory["apps"]:
            if self.cluster in app["clusters"]:
                by_namespace.setdefault(app["namespace"], []).append(app)
        for namespace, apps in by_namespace.items():
            for kind, plural in [("deployment", "deployments"), ("statefulset", "statefulsets")]:
                response = self.api.get(f"/apis/apps/v1/namespaces/{namespace}/{plural}")
                observed = {obj["metadata"]["name"]: obj for obj in response.get("items", [])}
                for app in apps:
                    for workload in app["workloads"]:
                        expected_kind, name = workload.split("/", 1)
                        if kind != expected_kind:
                            continue
                        scope = dict(labels, namespace=namespace, app=app["name"],
                                     workload=name, kind=kind)
                        obj = observed.get(name)
                        metrics.add("homelab_workload_present", int(obj is not None), **scope)
                        if obj is None:
                            continue
                        # Kubernetes defaults replicas to one, but only for an observed
                        # workload object; a missing object is not an implicit replica.
                        desired = obj.get("spec", {}).get("replicas", 1)
                        ready = obj.get("status", {}).get("readyReplicas", 0)
                        metrics.add("homelab_workload_desired_replicas", desired, **scope)
                        self.desired[app["name"]] = self.desired.get(app["name"], 0) + desired
                        metrics.add("homelab_workload_ready_replicas", ready, **scope)
                        for condition in obj.get("status", {}).get("conditions", []):
                            if condition.get("type") == "Available":
                                metrics.add("homelab_workload_transition_timestamp_seconds",
                                            timestamp(condition.get("lastTransitionTime")), **scope)

    def services(self, metrics: Metrics, labels: dict):
        """Content probes, only for the apps this site runs: a standby has nothing to
        answer, and the rules show it as Standby from its replica count."""
        apps = [app for app in self.inventory["apps"]
                if app.get("probe") and self.desired.get(app["name"], 0) > 0]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda app: content_probe(**app["probe"]), apps))
        for app, (ok, duration) in zip(apps, results):
            scope = dict(labels, app=app["name"], observability_target="service")
            metrics.add("probe_success", int(ok), **scope)
            metrics.add("probe_duration_seconds", duration, **scope)

    def recovery(self, metrics: Metrics, labels: dict):
        """Per warm app, whether this site could take it over: 1 met, 3 not met; a
        prerequisite with no evidence is left out, so the rules keep it Unknown.

        database: every one of its Postgres clusters here is healthy (primary or replica).
        backup: each has a completed base backup here within 30 h, never in the future.
        restore: a completed restore of each required PVC here within 8 days. A
          running app is not a restore drill; apps without copied PVCs need no drill.
          The drill writes a row per PVC into kopiur-system/standby-restore-results
          when a Restore ends, then deletes it; a drill Restore that is still there
          counts too, and the newest one that has ended wins. A restore still
          running is not evidence, so a drill in work leaves the last result; a
          drill that timed out writes a TimedOut row, which is not met.
        fence: a lease naming this site blocks promotion. Otherwise it's met only
          by a fresh attestation from the other site's fence: that it read this
          app's lease within 5 minutes and nothing there can write against it
          (site-lease-fence-status, read through that site's Prometheus). A
          successful fleet fence Job alone proves neither.
        """
        now = self.clock()
        warm = [app for app in self.inventory["apps"] if app.get("tier") == "warm"]
        if not warm:
            return
        clusters = {obj["metadata"]["name"]: obj for obj in
                    self.api.get("/apis/postgresql.cnpg.io/v1/namespaces/databases/clusters").get("items", [])}
        backups: dict[str, float] = {}
        for obj in self.api.get("/apis/postgresql.cnpg.io/v1/namespaces/databases/backups").get("items", []):
            status = obj.get("status", {})
            done = timestamp(status.get("stoppedAt"))
            if status.get("phase") == "completed" and done:
                name = obj.get("spec", {}).get("cluster", {}).get("name")
                backups[name] = max(backups.get(name, 0), done)
        fence_job = next((obj for obj in self.api.get("/apis/batch/v1/namespaces/databases/cronjobs").get("items", [])
                          if obj["metadata"]["name"] == "site-lease-fence"), None)
        fence_ok = timestamp((fence_job or {}).get("status", {}).get("lastSuccessfulTime"))
        holders = {site["cluster"] for site in self.inventory["sites"]} | {"none"}
        found = self.api.get("/api/v1/namespaces/databases/configmaps"
                             "?fieldSelector=metadata.name%3Dsite-lease-fence-status").get("items", [])
        drill_rows = self.api.get("/api/v1/namespaces/kopiur-system/configmaps"
                                  "?fieldSelector=metadata.name%3Dstandby-restore-results").get("items", [])
        drill_rows = (drill_rows[0].get("data") or {}) if drill_rows else {}
        for app in warm:
            try:
                value = json.loads(((found[0].get("data") or {}) if found else {})[app["name"]])
                checked = float(value["checked"])
            except (KeyError, ValueError, TypeError):
                continue
            if value.get("lease") in holders and value.get("result") in FENCE_RESULTS and checked <= now + 60:
                scope = dict(labels, app=app["name"])
                metrics.add("homelab_fence_last_verified_timestamp_seconds", checked, **scope)
                metrics.add("homelab_fence_attestation_info", 1, lease=value["lease"],
                            result=value["result"], **scope)
        peers = [site for site in self.inventory["sites"]
                 if site["cluster"] != self.cluster and site.get("probe_url")]
        attestations = [peer_attestations(site["probe_url"].rsplit("/-/", 1)[0], site["cluster"]) or {}
                        for site in peers]
        for app in warm:
            scope = dict(labels, app=app["name"])

            def state(prerequisite, value, scope=scope):
                metrics.add("homelab_recovery_prerequisite_state", value, prerequisite=prerequisite, **scope)

            dbs = [clusters.get(name) for name in app.get("databases", [])]
            state("database", 1 if dbs and all(
                db and db.get("status", {}).get("phase") == "Cluster in healthy state"
                and db.get("status", {}).get("readyInstances", 0) >= db.get("spec", {}).get("instances", 1)
                for db in dbs) else 3)

            ages = [now - backups[name] for name in app.get("databases", []) if name in backups]
            if app.get("databases") and len(ages) == len(app["databases"]):
                state("backup", 1 if all(0 <= age <= 30 * 3600 for age in ages) else 3)

            if not app.get("pvcs"):
                state("restore", 1)
            else:
                drills = self.api.get(
                    f"/apis/kopiur.home-operations.com/v1alpha1/namespaces/{app['namespace']}/restores"
                    "?labelSelector=app.kubernetes.io%2Fname%3Dstandby-restore").get("items", [])
                # (pvc, created, phase, ready): the rows of the drill, then its
                # Restores that are still there.
                found_drills = []
                for pvc in app["pvcs"]:
                    try:
                        row = json.loads(drill_rows[f"{app['namespace']}.{pvc}"])
                        found_drills.append((pvc, timestamp(row["created"]), row["phase"],
                                             timestamp(row.get("ready"))))
                    except (KeyError, ValueError, TypeError):
                        pass
                for obj in drills:
                    ready = next((x for x in obj.get("status", {}).get("conditions", [])
                                  if x.get("type") == "Ready" and x.get("status") == "True"), {})
                    found_drills.append((obj["metadata"].get("labels", {}).get("tnwks.us/pvc"),
                                         timestamp(obj["metadata"].get("creationTimestamp")),
                                         obj.get("status", {}).get("phase", ""),
                                         timestamp(ready.get("lastTransitionTime"))))
                newest = {}
                for pvc, created, phase, done in found_drills:
                    if (pvc in app["pvcs"] and created and phase in DRILL_ENDED
                            and created > newest.get(pvc, (0, ""))[0]):
                        newest[pvc] = (created, phase, done)
                if len(newest) == len(app["pvcs"]):
                    ok = all(phase in ("Completed", "Succeeded") and 0 <= now - created <= 8 * 86400
                             for created, phase, _ in newest.values())
                    state("restore", 1 if ok else 3)
                    if ok:
                        metrics.add("homelab_restore_last_success_timestamp_seconds",
                                    min(created for created, _, _ in newest.values()), **scope)
                        # The drill's restore time: creation to Ready, the slowest
                        # PVC. Unknown unless every PVC reports when it finished.
                        if all(done and done >= created for created, _, done in newest.values()):
                            metrics.add("homelab_restore_last_duration_seconds",
                                        max(done - created for created, _, done in newest.values()), **scope)

            if fence_ok and 0 <= now - fence_ok:
                metrics.add("homelab_fence_job_last_success_timestamp_seconds", fence_ok, **scope)
            lease = lease_txt(f"{app['name']}.lease.tnwks.local.")
            valid = lease in {site["cluster"] for site in self.inventory["sites"]} | {"none"}
            metrics.add("homelab_lease_authority_reachable", int(valid), **scope)
            if valid:
                metrics.add("homelab_site_lease_blocks_local", int(lease == self.cluster), **scope)
                if lease == self.cluster:
                    state("fence", 3)
                elif peers and all(-60 <= now - peer.get(app["name"], -math.inf) <= 300
                                   for peer in attestations):
                    state("fence", 1)
                # Otherwise no positive fence evidence: the CronJob can succeed even
                # when every DNS lookup failed, and a current TXT answer can't
                # backfill the other site's attestation.

    def backups(self, metrics: Metrics, labels: dict):
        """Which Kopiur policy backs up each app's PVC on this site, and whether a
        running schedule uses it (1) or none does (0: suspended on a standby, or
        never scheduled). The rules join it with Kopiur's last success per policy,
        so an app's backup age is its oldest scheduled PVC, not its freshest.

        A policy that no inventory PVC uses and no running schedule names (e.g.
        unifi-mongo, which only moves a PVC in a site failover) gets a 0 row with
        app="none", so KopiurBackupStale leaves it alone. Never a 1 row: the app
        backup-age and RPO rules count those, and they need a real app."""
        by_namespace: dict[str, list] = {}
        for app in self.inventory["apps"]:
            if app.get("pvcs") and self.cluster in app["clusters"]:
                by_namespace.setdefault(app["namespace"], []).append(app)
        for namespace, apps in by_namespace.items():
            base = f"/apis/kopiur.home-operations.com/v1alpha1/namespaces/{namespace}"
            policies = self.api.get(f"{base}/snapshotpolicies").get("items", [])
            running = {obj.get("spec", {}).get("policyRef", {}).get("name")
                       for obj in self.api.get(f"{base}/snapshotschedules").get("items", [])
                       if not obj.get("spec", {}).get("schedule", {}).get("suspend", False)}
            by_pvc = {}
            for policy in policies:
                for source in policy.get("spec", {}).get("sources", []):
                    if (source.get("pvc") or {}).get("name"):
                        by_pvc[source["pvc"]["name"]] = policy["metadata"]["name"]
            covered = set()
            for app in apps:
                for pvc in app["pvcs"]:
                    policy = by_pvc.get(pvc)
                    covered.add(policy)
                    metrics.add("homelab_app_backup_scheduled", int(policy in running), app=app["name"],
                                namespace=namespace, pvc=pvc, policy=policy or "none", **labels)
            for pvc, policy in by_pvc.items():
                if policy not in covered and policy not in running:
                    metrics.add("homelab_app_backup_scheduled", 0, app="none",
                                namespace=namespace, pvc=pvc, policy=policy, **labels)

    def flux(self, metrics: Metrics, labels: dict):
        for group, version, plural, kind in [
            ("kustomize.toolkit.fluxcd.io", "v1", "kustomizations", "Kustomization"),
            ("helm.toolkit.fluxcd.io", "v2", "helmreleases", "HelmRelease"),
            ("source.toolkit.fluxcd.io", "v1", "gitrepositories", "GitRepository"),
            ("source.toolkit.fluxcd.io", "v1", "ocirepositories", "OCIRepository"),
            ("source.toolkit.fluxcd.io", "v1", "helmrepositories", "HelmRepository"),
        ]:
            response = self.api.get(f"/apis/{group}/{version}/{plural}")
            for obj in response.get("items", []):
                metadata = obj["metadata"]
                scope = dict(labels, namespace=metadata.get("namespace", "default"),
                             resource=metadata["name"], kind=kind)
                metrics.add("homelab_flux_resource_suspended",
                            int(obj.get("spec", {}).get("suspend", False)), **scope)
                # Absence/Unknown condition is not silently mapped to Ready=False;
                # it retains a distinct observed-state code.
                ready = next((x for x in obj.get("status", {}).get("conditions", [])
                              if x.get("type") == "Ready"), {})
                status = ready.get("status", "Unknown")
                if status in ("True", "False"):
                    metrics.add("homelab_flux_resource_ready", int(status == "True"), **scope)
                metrics.add("homelab_flux_resource_state", {"True": 1, "False": 3}.get(status, 0),
                            **scope)
                # Event history, kept as series: each value is when the API says
                # the event happened, so a scrape gap delays a row but doesn't move
                # it, and Prometheus keeps the row after the object moves on.
                metrics.add("homelab_flux_ready_transition_timestamp_seconds",
                            timestamp(ready.get("lastTransitionTime")), ready=status, **scope)
                artifact = obj.get("status", {}).get("artifact") or {}
                # Git and OCI revisions are commits and tags. A HelmRepository's
                # revision is an index digest that changes on any upstream publish.
                if kind in ("GitRepository", "OCIRepository") and artifact.get("revision"):
                    metrics.add("homelab_flux_source_revision_timestamp_seconds",
                                timestamp(artifact.get("lastUpdateTime")),
                                revision=artifact["revision"], **scope)
                history = obj.get("status", {}).get("history") or []
                if kind == "HelmRelease" and history:
                    latest = history[0]
                    metrics.add("homelab_flux_release_deployed_timestamp_seconds",
                                timestamp(latest.get("lastDeployed")),
                                chart=latest.get("chartName", ""),
                                chart_version=latest.get("chartVersion", ""),
                                app_version=latest.get("appVersion", ""),
                                release_status=latest.get("status", ""), **scope)

    def overrides(self, metrics: Metrics, labels: dict):
        # List ConfigMaps rather than fetching the named map: absence is an ordinary
        # result, whereas access/server failures must remain collection failures.
        response = self.api.get("/api/v1/namespaces/flux-system/configmaps?fieldSelector=metadata.name%3Dsite-overrides")
        found = response.get("items", [])
        metrics.add("homelab_site_override_present", int(bool(found)), **labels)
        if found:
            obj = found[0]
            metrics.add("homelab_site_override_created_timestamp_seconds",
                        timestamp(obj["metadata"].get("creationTimestamp")), **labels)
            # Only a bounded count of known placement keys; never raw ConfigMap data.
            known = {app["prefix"] + "_REPLICAS" for app in self.inventory["apps"]}
            metrics.add("homelab_site_override_placement_keys", len(known & obj.get("data", {}).keys()),
                        **labels)

    def databases(self, metrics: Metrics, labels: dict):
        expected = {db["name"] for db in self.expected_databases() if db["cluster"] == self.cluster}
        response = self.api.get("/apis/postgresql.cnpg.io/v1/namespaces/databases/clusters")
        for obj in response.get("items", []):
            name = obj["metadata"]["name"]
            if name not in expected:
                continue
            scope = dict(labels, namespace="databases", db_cluster=name)
            metrics.add("homelab_database_instances", obj.get("spec", {}).get("instances", 1), **scope)
            metrics.add("homelab_database_ready_instances", obj.get("status", {}).get("readyInstances", 0),
                        **scope)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


# Fixed endpoints. Any HTTP answer proves the path, so the archive's 403 for an
# anonymous request counts: this is reachability, not bucket or application health.
PATHS = {
    "archive": "https://observability-archive.monitoring.svc.cluster.local/",
    "internet": "http://1.1.1.1/",
}
CA_FILE = "/tls/ca.crt"
# The archive's block index, as the Compactor last synced it from the bucket.
ARCHIVE_INDEX = "http://observability-compactor.monitoring.svc.cluster.local:10902/api/v1/blocks"


def archive_index(url: str = ARCHIVE_INDEX, timeout: float = 5) -> dict[str, dict] | None:
    """Per source cluster: newest archived sample, oldest archived sample, block
    count and bytes, from the Compactor's block list. None if it can't be read.
    Each block carries the external `cluster` label of the Prometheus that made it."""
    try:
        with urllib.request.build_opener(NoRedirect()).open(url, timeout=timeout) as response:
            blocks = json.load(response)["data"]["blocks"]
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        return None
    sites: dict[str, dict] = {}
    for block in blocks:
        cluster = (block.get("thanos") or {}).get("labels", {}).get("cluster")
        if not cluster:
            continue
        site = sites.setdefault(cluster, {"newest": 0.0, "oldest": float("inf"), "blocks": 0, "bytes": 0})
        site["newest"] = max(site["newest"], block["maxTime"] / 1000)
        site["oldest"] = min(site["oldest"], block["minTime"] / 1000)
        site["blocks"] += 1
        site["bytes"] += sum(f.get("size_bytes", 0) for f in block["thanos"].get("files", []))
    return sites


def path_probe(url: str, timeout: float = 3) -> tuple[bool, float]:
    start = time.monotonic()
    handlers = [NoRedirect()]
    if url.startswith("https://"):
        handlers.append(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=CA_FILE)))
    try:
        urllib.request.build_opener(*handlers).open(url, timeout=timeout).close()
        ok = True
    except urllib.error.HTTPError:
        ok = True
    except (OSError, urllib.error.URLError):
        ok = False
    return ok, time.monotonic() - start


def lease_txt(name: str, timeout: float = 2.0) -> str | None:
    """First TXT string of an absolute name from the pod's resolver, or None (no
    answer, an error, or no record). Same lookup as the fence and the app gates."""
    try:
        with open("/etc/resolv.conf") as f:
            server = next(line.split()[1] for line in f if line.startswith("nameserver"))
        qid = random.randint(0, 0xFFFF)
        query = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
        for label in name.rstrip(".").split("."):
            query += bytes([len(label)]) + label.encode()
        query += b"\x00" + struct.pack(">HH", 16, 1)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(query, (server, 53))
            resp, _ = s.recvfrom(4096)
        rid, flags, qd, an, _, _ = struct.unpack(">HHHHHH", resp[:12])
        if rid != qid or flags & 0x000F:
            return None
        off = 12
        for _ in range(qd):
            while resp[off]:
                off += resp[off] + 1
            off += 5
        for _ in range(an):
            if resp[off] & 0xC0 == 0xC0:
                off += 2
            else:
                while resp[off]:
                    off += resp[off] + 1
                off += 1
            rtype, _, _, rdlen = struct.unpack(">HHIH", resp[off:off + 10])
            off += 10
            if rtype == 16 and rdlen:
                return resp[off + 1:off + 1 + resp[off]].decode()
            off += rdlen
    except (OSError, StopIteration, IndexError, struct.error, UnicodeDecodeError):
        return None
    return None


def _mqtt_string(value: str) -> bytes:
    data = value.encode()
    return len(data).to_bytes(2, "big") + data


def _mqtt_packet(kind: int, body: bytes) -> bytes:
    length, encoded = len(body), b""
    while True:
        byte, length = length % 128, length // 128
        encoded += bytes([byte | (0x80 if length else 0)])
        if not length:
            return bytes([kind]) + encoded + body


def _mqtt_read(sock) -> tuple[int, bytes]:
    head = sock.recv(1)
    if not head:
        raise OSError("closed")
    length, shift = 0, 0
    while True:
        byte = sock.recv(1)[0]
        length += (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            break
    body = b""
    while len(body) < length:
        chunk = sock.recv(length - len(body))
        if not chunk:
            raise OSError("closed")
        body += chunk
    return head[0], body


def mqtt_probe(host: str, username: str, password: str, port: int = 1883,
               timeout: float = 3) -> tuple[bool, int | None, float]:
    """Log in (MQTT 3.1.1) and read the retained $SYS client count. Returns whether
    the broker accepted the login, the count if it arrived in time, and the duration.
    Reads only $SYS; never subscribes to application topics."""
    start = time.monotonic()
    clients = None
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(_mqtt_packet(0x10, _mqtt_string("MQTT") + bytes([4, 0xC2]) + (10).to_bytes(2, "big")
                                      + _mqtt_string("observability-evidence-" + os.environ.get("CLUSTER_NAME", "x"))
                                      + _mqtt_string(username) + _mqtt_string(password)))
            kind, body = _mqtt_read(sock)
            if kind != 0x20 or len(body) < 2 or body[1] != 0:
                return False, None, time.monotonic() - start
            topic = "$SYS/broker/clients/connected"
            sock.sendall(_mqtt_packet(0x82, (1).to_bytes(2, "big") + _mqtt_string(topic) + b"\x00"))
            deadline = start + timeout
            while clients is None and time.monotonic() < deadline:
                kind, body = _mqtt_read(sock)
                if kind & 0xF0 == 0x30:
                    size = int.from_bytes(body[:2], "big")
                    if body[2:2 + size].decode() == topic:
                        clients = int(body[2 + size:].decode().strip())
            sock.sendall(b"\xe0\x00")
    except (OSError, ValueError, IndexError):
        return clients is not None, clients, time.monotonic() - start
    return True, clients, time.monotonic() - start


SITE_HEADER = "X-Homelab-Site"


def ingress_probe(host: str, vip: str, timeout: float = 3, port: int = 443,
                  context: ssl.SSLContext | None = None, resolve=None) -> dict:
    """One name, the way a client uses it: the router's DNS answer (A only: the
    router answers AAAA with NXDOMAIN, which musl reads as no such name), TLS
    verified against the system CAs, and a GET / that the ingress must route:
    any answer but its default backend's 404 or a 5xx (no upstream). An app's
    own 400 or a sign-in's 302/401 still proves the path. Returns whether it passed,
    whether DNS gave the expected VIP, the HTTP status, the certificate's expiry
    and the site the ingress says served it. Never reads the body."""
    start = time.monotonic()
    result = {"ok": False, "dns": False, "status": None, "expiry": None, "served_by": None}
    try:
        if resolve is None:
            addresses = sorted({info[4][0] for info in socket.getaddrinfo(
                host, port, socket.AF_INET, socket.SOCK_STREAM)})
        else:
            addresses = sorted(resolve(host))
        result["dns"] = addresses == [vip]
        context = context or ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        with (
            socket.create_connection((addresses[0], port), timeout=timeout) as raw,
            context.wrap_socket(raw, server_hostname=host) as tls,
        ):
            result["expiry"] = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
            connection = http.client.HTTPConnection(host, timeout=timeout)
            connection.sock = tls
            connection.request("GET", "/", headers={"User-Agent": "observability-evidence"})
            response = connection.getresponse()
            result["status"] = response.status
            result["served_by"] = response.getheader(SITE_HEADER)
            response.close()
        result["ok"] = result["dns"] and result["status"] < 500 and result["status"] != 404
    except (OSError, ValueError, IndexError, KeyError, http.client.HTTPException):
        pass
    result["duration"] = time.monotonic() - start
    return result


FENCE_RESULTS = {"clear", "absent", "replica", "fenced", "fencing"}
# The phases of a drill that has ended; a Restore still running is no
# evidence either way. TimedOut is the drill's own row at its deadline: a
# timed-out drill is a failed drill.
DRILL_ENDED = {"Completed", "Succeeded", "Failed", "TimedOut"}


def peer_attestations(base: str, peer: str, timeout: float = 3) -> dict[str, float] | None:
    """The other site's fence attestations, per app (when each was checked), from
    its own Prometheus over the mesh; None if they can't be read."""
    expr = ('max by (app) (homelab_fence_last_verified_timestamp_seconds'
            f'{{k8s_cluster="{peer}",observer_cluster="{peer}"}})')
    try:
        with urllib.request.build_opener(NoRedirect()).open(
                base + "/api/v1/query?" + urllib.parse.urlencode({"query": expr}), timeout=timeout) as response:
            return {row["metric"]["app"]: float(row["value"][1]) for row in json.load(response)["data"]["result"]}
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        return None


def content_probe(url: str, expect: str | list[str], timeout: float = 3) -> tuple[bool, float]:
    """2xx and every expected string in the first 64 KiB. Fixed inventory URLs only."""
    wanted = [expect] if isinstance(expect, str) else expect
    start = time.monotonic()
    context = None
    if url.startswith("https://"):
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(url, timeout=timeout, context=context) as response:
            body = response.read(65536).decode("utf-8", "replace")
            ok = 200 <= response.status < 300 and all(item in body for item in wanted)
    except (OSError, urllib.error.URLError, ValueError):
        ok = False
    return ok, time.monotonic() - start


def peer_probe(url: str, timeout: float = 3) -> tuple[bool, float]:
    start = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            # Fixed inventory endpoints only. No user-provided target or arbitrary
            # body extraction; this measures a transport/health endpoint, not app UX.
            ok = 200 <= response.status < 300
    except (OSError, urllib.error.URLError):
        ok = False
    return ok, time.monotonic() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", default="/config/inventory.json")
    parser.add_argument("--cluster", default=os.environ.get("CLUSTER_NAME"))
    parser.add_argument("--port", type=int, default=9876)
    args = parser.parse_args()
    inventory = json.loads(Path(args.inventory).read_text())
    if args.cluster not in {site["cluster"] for site in inventory["sites"]}:
        parser.error("cluster must be an entry in the declared inventory")
    collector = Collector(Kubernetes(), inventory, args.cluster)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/healthz":
                body = b"ok\n"
            elif self.path == "/metrics":
                body = collector.collect()
                peers = Metrics()
                for site in inventory["sites"]:
                    if site["cluster"] == args.cluster:
                        continue
                    ok, duration = peer_probe(site["probe_url"])
                    labels = {"observer_cluster": args.cluster, "k8s_cluster": site["cluster"]}
                    peers.add("homelab_peer_probe_success", int(ok), **labels)
                    peers.add("homelab_peer_probe_duration_seconds", duration, **labels)
                if os.environ.get("MQTT_PASSWORD"):
                    ok, clients, duration = mqtt_probe(os.environ.get("MQTT_HOST", "mosquitto"),
                                                       os.environ.get("MQTT_USERNAME", ""),
                                                       os.environ["MQTT_PASSWORD"])
                    labels = {"observer_cluster": args.cluster, "k8s_cluster": args.cluster,
                              "observability_target": "mqtt"}
                    peers.add("probe_success", int(ok), **labels)
                    peers.add("probe_duration_seconds", duration, **labels)
                    if clients is not None:
                        peers.add("homelab_mqtt_clients_connected", clients,
                                  observer_cluster=args.cluster, k8s_cluster=args.cluster)
                index = archive_index()
                if index is not None:
                    for cluster, site in sorted(index.items()):
                        scope = {"observer_cluster": args.cluster, "k8s_cluster": cluster}
                        peers.add("homelab_archive_newest_sample_timestamp_seconds", site["newest"], **scope)
                        peers.add("homelab_archive_oldest_sample_timestamp_seconds", site["oldest"], **scope)
                        peers.add("homelab_archive_blocks", site["blocks"], **scope)
                        peers.add("homelab_archive_bytes", site["bytes"], **scope)
                names = collector.ingress_for(args.cluster)
                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(lambda n: ingress_probe(n["host"], n["vip"]), names))
                for name, result in zip(names, results):
                    scope = {"observer_cluster": args.cluster, "k8s_cluster": args.cluster, "name": name["name"]}
                    peers.add("probe_success", int(result["ok"]), observability_target="ingress", **scope)
                    peers.add("probe_duration_seconds", result["duration"], observability_target="ingress", **scope)
                    peers.add("homelab_ingress_dns_match", int(result["dns"]), **scope)
                    peers.add("homelab_ingress_http_status", result["status"], **scope)
                    peers.add("homelab_ingress_cert_expiry_timestamp_seconds", result["expiry"], **scope)
                    if result["served_by"]:
                        peers.add("homelab_ingress_served_by_info", 1, served_cluster=result["served_by"], **scope)
                for target, url in PATHS.items():
                    ok, duration = path_probe(url)
                    labels = {"observer_cluster": args.cluster, "k8s_cluster": args.cluster,
                              "observability_target": target}
                    peers.add("probe_success", int(ok), **labels)
                    peers.add("probe_duration_seconds", duration, **labels)
                body += peers.render()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
