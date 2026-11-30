import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collector import Collector, Metrics, timestamp
from dashboards import CLUSTERS, NO_EVENTS, catalogue, generated, resource
from inventory import inventory
from kiosk_proxy import sanitize

EMPTY_IS_NORMAL = {"Override creation age", "Needs attention",
                   "Current firing alerts", "Firing now", "Pending now",
                   "PVCs without a backup schedule",
                   # Worst-first lists on the diagnose boards: nobody on them is the good case.
                   "Weak signal clients", "Low satisfaction clients", "Top downloaders now",
                   "Top uploaders now", "Now: device, app and destination", "Top WAN devices now",
                   # Lists of what fails, is late or is accepted on the security board.
                   "Failing safeguards by system", "Late sources", "Failing checks",
                   "Accepted findings by system",
                   # No model call through the bridge is no token, not missing evidence.
                   "Model tokens by trust domain", "Model tokens in the range",
                   # The AI board's alerts of the platform that fire now.
                   "AI alerts firing"}


def test_sdk_generates_isolated_household_and_operator_resources():
    boards = catalogue()
    operator = [b for b in boards if not b.kiosk]
    assert len({b.uid for b in operator}) == len(operator)
    house = next(b for b in boards if b.kiosk)
    assert house.uid == "home"  # Stable embedded URL on a separate Grafana instance.
    for board in boards:
        obj = resource(board)
        assert obj["apiVersion"] == "dashboard.grafana.app/v2"
        assert obj["spec"]["editable"] is False
        assert obj["spec"]["timeSettings"]["autoRefresh"] == "1m"
        assert obj["spec"]["layout"]["kind"] == "TabsLayout"
        elements = obj["spec"]["elements"]
        assert len({p["spec"]["id"] for p in elements.values()}) == len(elements)
        for panel in elements.values():
            spec = panel["spec"]
            assert spec["description"]
            if spec["vizConfig"]["group"] != "text":
                # Nothing to list is the normal state for these, not missing evidence.
                no_value = spec["vizConfig"]["spec"]["fieldConfig"]["defaults"]["noValue"]
                if spec["title"] not in EMPTY_IS_NORMAL and no_value != NO_EVENTS:
                    assert "Unknown" in no_value
        variables = obj["spec"]["variables"]
        if board.kiosk:
            assert not variables
            assert not obj["spec"]["links"]
        else:
            variable = next(v["spec"] for v in variables if v["spec"]["name"] == "cluster")
            assert variable["query"] == ",".join(CLUSTERS)
            assert variable["includeAll"]


def test_generation_is_deterministic_and_configmap_payloads_are_bounded():
    a, b = generated(), generated()
    assert a == b
    for path, text in a.items():
        if path.suffix == ".json" and "dashboards" in path.parts:
            assert len(text.encode()) < 500_000
    queries = json.loads(next(v for p, v in a.items() if p.name == "panel-queries.json"))
    for query in queries:
        assert query["expr"]
        assert " or vector(0)" not in query["expr"] or query["title"] == "Reporting sites"


def test_inventory_comes_from_the_existing_failover_catalogue():
    inv = inventory()
    assert {site["cluster"] for site in inv["sites"]} == set(CLUSTERS)
    names = {app["name"] for app in inv["apps"]}
    assert {"home-assistant", "firefly", "media", "unifi"} <= names
    firefly = next(app for app in inv["apps"] if app["name"] == "firefly")
    assert firefly["databases"] == ["firefly-pg", "finance-sync-pg"]
    assert firefly["fencing_required"]
    transcriber = next(app for app in inv["apps"] if app["name"] == "transcriber")
    assert "deployment/transcriber-frontend" in transcriber["workloads"]
    dbs = {(db["cluster"], db["name"]) for db in inv["databases"]}
    assert ("homelab-wsl", "litellm-pg") in dbs
    assert ("homelab-wsl-02", "litellm-pg") not in dbs
    assert all(name != "postgres" for _, name in dbs)  # Retired in v2.0.0.


class FakeApi:
    fail = False
    workload_present = True

    def get(self, path):
        if self.fail:
            raise OSError("private API detail must not appear in metrics")
        if "configmaps?" in path:
            return {"items": [{"metadata": {"creationTimestamp": "2026-11-06T00:00:00Z"},
                               "data": {"TEST_REPLICAS": "0", "PRIVATE_TOKEN": "redacted"}}]}
        if "deployments" in path and self.workload_present:
            return {"items": [{"metadata": {"name": "test"}, "spec": {"replicas": 0},
                               "status": {"readyReplicas": 0}}]}
        if "kustomizations" in path:
            return {"items": [{"metadata": {"name": "test", "namespace": "flux-system"},
                               "status": {"conditions": [{"type": "Ready", "status": "Unknown"}]}}]}
        return {"items": []}


@pytest.fixture
def small_inventory():
    return {"sites": [{"id": "one", "cluster": "one"}, {"id": "two", "cluster": "two"}],
            "apps": [{"name": "test", "namespace": "apps", "prefix": "TEST", "tier": "warm",
                      "clusters": ["one", "two"], "workloads": ["deployment/test"],
                      "databases": ["test-pg"]}]}


def test_missing_workload_retains_expected_rows_and_standby_is_zero_replicas(small_inventory):
    api = FakeApi()
    c = Collector(api, small_inventory, "one", clock=lambda: 1000)
    initial = c.collect().decode()
    assert 'k8s_cluster="two"' in initial
    assert 'homelab_workload_desired_replicas' in initial
    assert "PRIVATE_TOKEN" not in initial
    assert "redacted" not in initial
    assert "homelab_fence_last_verified" not in initial  # Ready API objects are not fence proof.
    api.workload_present = False
    missing = c.collect().decode()
    assert "homelab_expected_workload_info" in missing
    assert "homelab_workload_desired_replicas" not in missing
    assert "homelab_workload_present" in missing


def test_content_probe_only_where_the_app_runs(small_inventory, monkeypatch):
    import collector
    calls = []
    monkeypatch.setattr(collector, "content_probe", lambda url, expect: (calls.append(url), (True, 0.1))[1])
    small_inventory["apps"][0]["probe"] = {"url": "http://test.apps.svc:80/health", "expect": "ok"}
    api = FakeApi()
    standby = Collector(api, small_inventory, "one", clock=lambda: 1000).collect().decode()
    assert calls == [] and 'observability_target="service"' not in standby  # replicas 0 here
    running = Collector(api, small_inventory, "one", clock=lambda: 1000)
    running.workloads = lambda metrics, labels: running.desired.update(test=1)
    out = running.collect().decode()
    assert calls == ["http://test.apps.svc:80/health"]
    assert 'probe_success{app="test",k8s_cluster="one",observability_target="service",observer_cluster="one"} 1' in out


def test_ingress_expectations_use_the_declared_site_scope(small_inventory):
    small_inventory["ingress"] = [
        {"name": "shared", "vip": "192.0.2.1"},
        {"name": "local", "vip": "192.0.2.1", "clusters": ["two"]},
    ]
    collector = Collector(FakeApi(), small_inventory, "one", clock=lambda: 1000)
    assert [item["name"] for item in collector.ingress_for("one")] == ["shared"]
    assert [item["name"] for item in collector.ingress_for("two")] == ["shared", "local"]
    expected = [line for line in collector.collect().decode().splitlines()
                if line.startswith("homelab_expected_ingress_info{")]
    assert any('k8s_cluster="two",name="local"' in line for line in expected)
    assert all('k8s_cluster="one",name="local"' not in line for line in expected)


def test_recovery_prerequisites_from_evidence_only(small_inventory, monkeypatch):
    import collector
    now = 2_000_000_000

    class Api(FakeApi):
        def get(self, path):
            if path.endswith("/clusters"):
                return {"items": [{"metadata": {"name": "test-pg"}, "spec": {"instances": 1},
                                   "status": {"phase": "Cluster in healthy state", "readyInstances": 1}}]}
            if path.endswith("/backups"):
                return {"items": [{"spec": {"cluster": {"name": "test-pg"}},
                                   "status": {"phase": "completed", "stoppedAt": "2033-05-18T02:00:00Z"}}]}
            if path.endswith("/cronjobs"):
                return {"items": [{"metadata": {"name": "site-lease-fence"},
                                   "status": {"lastSuccessfulTime": "2033-05-18T03:32:00Z"}}]}
            if "/restores" in path:
                return {"items": [{"metadata": {"labels": {"tnwks.us/pvc": "data"},
                                                "creationTimestamp": "2033-05-14T00:00:00Z"},
                                   "status": {"phase": "Failed"}}]}
            return super().get(path)

    small_inventory["apps"][0]["pvcs"] = ["data"]
    leases = {"test.lease.tnwks.local.": "one"}
    monkeypatch.setattr(collector, "lease_txt", leases.get)
    out = Collector(Api(), small_inventory, "one", clock=lambda: now).collect().decode()

    def got(prerequisite):
        line = next(row for row in out.splitlines() if f'prerequisite="{prerequisite}"' in row)
        return line.rsplit(" ", 1)[1]
    assert got("database") == "1" and got("backup") == "1"
    assert got("restore") == "3"  # the standby's last drill failed
    assert got("fence") == "3"  # the lease names this site
    leases["test.lease.tnwks.local."] = "two"
    out = Collector(Api(), small_inventory, "one", clock=lambda: now).collect().decode()
    assert 'prerequisite="fence"' not in out  # a fleet Job cannot attest a former primary's fence
    assert 'homelab_fence_last_verified_timestamp_seconds' not in out
    assert 'homelab_fence_job_last_success_timestamp_seconds' in out
    assert 'homelab_lease_authority_reachable{app="test",k8s_cluster="one",observer_cluster="one"} 1' in out
    leases.clear()  # unreadable lease: no fence evidence at all
    out = Collector(Api(), small_inventory, "one", clock=lambda: now).collect().decode()
    assert 'prerequisite="fence"' not in out


def test_fence_needs_a_fresh_attestation_from_the_other_site(small_inventory, monkeypatch):
    import json

    import collector
    now = 2_000_000_000
    small_inventory["sites"][1]["probe_url"] = "http://prometheus-two.monitoring.svc.cluster.local:9090/-/ready"
    status = {"test": json.dumps({"lease": "none", "result": "clear", "checked": now - 30}),
              "unknown-app": json.dumps({"lease": "none", "result": "clear", "checked": now}),
              "TEST_REPLICAS": "0"}

    class Api(FakeApi):
        def get(self, path):
            if "site-lease-fence-status" in path:
                return {"items": [{"data": status}]}
            return super().get(path)

    peer = {}
    asked = []
    monkeypatch.setattr(collector, "peer_attestations", lambda base, cluster: (asked.append((base, cluster)), peer)[1])
    monkeypatch.setattr(collector, "lease_txt", lambda _: "none")

    def collect():
        return Collector(Api(), small_inventory, "one", clock=lambda: now).collect().decode()

    out = collect()
    # This site's own attestation is published; it never vouches for this site.
    assert 'homelab_fence_last_verified_timestamp_seconds{app="test",k8s_cluster="one",observer_cluster="one"} 1999999970' in out
    assert 'homelab_fence_attestation_info{app="test",k8s_cluster="one",lease="none",observer_cluster="one",result="clear"} 1' in out
    assert "unknown-app" not in out and "TEST_REPLICAS" not in out
    assert asked == [("http://prometheus-two.monitoring.svc.cluster.local:9090", "two")]
    assert 'prerequisite="fence"' not in out  # nothing from the other site
    peer["test"] = now - 600
    assert 'prerequisite="fence"' not in collect()  # stale
    peer["test"] = now + 600
    assert 'prerequisite="fence"' not in collect()  # from the future
    peer["test"] = now - 90
    assert 'homelab_recovery_prerequisite_state{app="test",k8s_cluster="one",observer_cluster="one",prerequisite="fence"} 1' in collect()
    status["test"] = json.dumps({"lease": "none", "result": "clear", "checked": now + 3600})
    assert "homelab_fence_last_verified_timestamp_seconds" not in collect()  # a future attestation isn't published


@pytest.mark.parametrize("scenario", ["unhealthy", "future-backup", "future-restore", "running-without-drill"])
def test_recovery_never_substitutes_readiness_or_future_timestamps_for_proof(small_inventory, monkeypatch, scenario):
    import datetime

    import collector
    now = 2_000_000_000

    def iso(seconds):
        return datetime.datetime.fromtimestamp(seconds, datetime.UTC).isoformat()

    class Api(FakeApi):
        def get(self, path):
            if path.endswith("/clusters"):
                return {"items": [{"metadata": {"name": "test-pg"}, "spec": {"instances": 1},
                                   "status": {"phase": "Cluster in unhealthy state" if scenario == "unhealthy"
                                              else "Cluster in healthy state", "readyInstances": 1}}]}
            if path.endswith("/backups"):
                return {"items": [{"spec": {"cluster": {"name": "test-pg"}},
                                   "status": {"phase": "completed", "stoppedAt": iso(now + 60 if scenario == "future-backup" else now - 60)}}]}
            if "/restores" in path and scenario != "running-without-drill":
                return {"items": [{"metadata": {"labels": {"tnwks.us/pvc": "data"},
                                                "creationTimestamp": iso(now + 60 if scenario == "future-restore" else now - 60)},
                                   "status": {"phase": "Completed"}}]}
            return super().get(path)

    small_inventory["apps"][0]["pvcs"] = ["data"]
    monkeypatch.setattr(collector, "lease_txt", lambda _: "two")
    c = Collector(Api(), small_inventory, "one", clock=lambda: now)
    if scenario == "running-without-drill":
        c.workloads = lambda metrics, labels: c.desired.update(test=1)
    out = c.collect().decode()
    if scenario == "running-without-drill":
        assert 'prerequisite="restore"' not in out
    else:
        prerequisite = {"unhealthy": "database", "future-backup": "backup", "future-restore": "restore"}[scenario]
        line = next(row for row in out.splitlines() if f'prerequisite="{prerequisite}"' in row)
        assert line.endswith(" 3")


def test_mqtt_probe_logs_in_and_reads_the_sys_client_count():
    import socket
    import threading

    import collector

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    seen = {}

    def broker(accept: bool):
        conn, _ = server.accept()
        with conn:
            kind, body = collector._mqtt_read(conn)
            seen["connect"] = (kind, b"MQTT" in body, b"secret" in body)
            conn.sendall(bytes([0x20, 2, 0, 0 if accept else 5]))
            if not accept:
                return
            kind, body = collector._mqtt_read(conn)
            seen["subscribe"] = body[4:].rstrip(b"\x00").decode()
            conn.sendall(bytes([0x90, 3, 0, 1, 0]))
            topic = b"$SYS/broker/clients/connected"
            conn.sendall(collector._mqtt_packet(0x31, len(topic).to_bytes(2, "big") + topic + b"7"))
            collector._mqtt_read(conn)  # DISCONNECT

    port = server.getsockname()[1]
    thread = threading.Thread(target=broker, args=(True,))
    thread.start()
    assert collector.mqtt_probe("127.0.0.1", "observability", "secret", port=port)[:2] == (True, 7)
    thread.join()
    assert seen["connect"] == (0x10, True, True)
    assert seen["subscribe"] == "$SYS/broker/clients/connected"
    thread = threading.Thread(target=broker, args=(False,))
    thread.start()
    assert collector.mqtt_probe("127.0.0.1", "observability", "wrong", port=port)[:2] == (False, None)
    thread.join()
    server.close()


def test_archive_index_summarizes_blocks_per_source_site(tmp_path):
    import collector

    def block(cluster, lo, hi, size):
        return {"minTime": lo * 1000, "maxTime": hi * 1000,
                "thanos": {"labels": {"cluster": cluster}, "files": [{"size_bytes": size}, {}]}}

    index = tmp_path / "blocks.json"
    index.write_text(json.dumps({"status": "success", "data": {"blocks": [
        block("one", 100, 200, 5), block("one", 200, 400, 7), block("two", 50, 90, 1),
        {"minTime": 0, "maxTime": 999000, "thanos": {"labels": {}}}]}}))
    assert collector.archive_index(index.as_uri()) == {
        "one": {"newest": 400, "oldest": 100, "blocks": 2, "bytes": 12},
        "two": {"newest": 90, "oldest": 50, "blocks": 1, "bytes": 1}}
    assert collector.archive_index((tmp_path / "missing.json").as_uri()) is None


def test_ingress_probe_checks_dns_tls_routing_and_reads_the_serving_site(tmp_path):
    import shutil
    import ssl
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    import collector

    if not shutil.which("openssl"):
        pytest.skip("openssl not installed")
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                    "-subj", "/CN=app.test", "-addext", "subjectAltName=DNS:app.test",
                    "-keyout", key, "-out", cert], check=True, capture_output=True)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            known = self.headers["Host"] == "app.test"
            self.send_response(302 if known else 404)
            self.send_header(collector.SITE_HEADER, "site-b")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.minimum_version = ssl.TLSVersion.TLSv1_2
    server_context.load_cert_chain(cert, key)
    server.socket = server_context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = ssl.create_default_context(cafile=str(cert))
    port = server.server_address[1]

    def probe(host="app.test", answer=("127.0.0.1",), vip="127.0.0.1", context=client):
        return collector.ingress_probe(host, vip, port=port, context=context, resolve=lambda _: answer)

    result = probe()
    assert (result["ok"], result["dns"], result["status"], result["served_by"]) == (True, True, 302, "site-b")
    assert result["expiry"] > 0
    assert probe(vip="10.0.0.1")["ok"] is False  # the router answered another address
    assert probe(context=ssl.create_default_context())["ok"] is False  # untrusted certificate
    status = {"code": 404}

    def default_backend(self):
        self.send_response(status["code"])
        self.send_header("Content-Length", "0")
        self.end_headers()
    Handler.do_GET = default_backend
    assert probe()["ok"] is False
    status["code"] = 503
    assert probe()["ok"] is False
    status["code"] = 400  # the app's own answer still proves the route
    assert probe()["ok"] is True
    server.shutdown()


def test_slos_fit_local_history_and_pyrra_generic_rules():
    import yaml

    from rules import SLO_WINDOW_SECONDS

    path = Path(__file__).resolve().parents[2] / "kubernetes/apps/monitoring/pyrra/app/slos.yaml"
    slos = [doc for doc in yaml.safe_load_all(path.read_text()) if doc]
    assert slos
    for slo in slos:
        spec, labels = slo["spec"], slo["metadata"]["labels"]
        # Evaluated on each site's 15 d Prometheus: the window must fit inside it.
        assert spec["window"] == f"{SLO_WINDOW_SECONDS // 86400}d"
        assert labels["pyrra.dev/k8s_cluster"] == "${CLUSTER_NAME}"  # the site on every pyrra_* series
        indicator = next(iter(spec["indicator"].values()))
        assert not indicator.get("grouping")  # generic rules refuse grouping
        assert not (spec.get("alerting") or {}).get("disabled")  # burn-rate alerts are on


def test_failed_collection_retains_old_success_time_without_cached_healthy_samples(small_inventory):
    api = FakeApi()
    now = [1000]
    c = Collector(api, small_inventory, "one", clock=lambda: now[0])
    c.collect()
    api.fail = True
    now[0] = 2000
    failed = c.collect().decode()
    assert "homelab_expected_site_info" in failed
    assert 'homelab_observer_last_success_timestamp_seconds{k8s_cluster="one",observer_cluster="one"} 1000' in failed
    assert "homelab_workload_ready_replicas" not in failed
    assert "private API detail" not in failed


def test_metrics_escape_labels_without_exposing_config_contents():
    m = Metrics()
    m.add("example", 1, name='line\nquote"slash\\')
    m.add("example", float("nan"))
    assert m.render() == b'example{name="line\\nquote\\"slash\\\\"} 1\n'
    assert timestamp("bad") is None
    assert timestamp("2026-11-06T00:00:00Z") > 0


def vector(*states):
    return {"status": "success", "data": {"resultType": "vector", "result": [
        {"metric": {"domain": "internet", "private_entity": "redacted"},
         "value": [100 + i, str(state)]} for i, state in enumerate(states)]}}


def test_household_facade_drops_identity_and_never_hides_unknown_or_failed_observer():
    cleaned = sanitize(vector(3, 1))
    assert cleaned["data"]["result"][0]["value"][1] == "3"
    assert cleaned["data"]["result"][0]["metric"] == {"domain": "internet"}
    assert sanitize(vector(0, 1))["data"]["result"][0]["value"][1] == "0"
    assert sanitize(vector(1, 4))["data"]["result"][0]["value"][1] == "1"
    assert sanitize(vector())["data"]["result"] == []
    with pytest.raises(ValueError):
        sanitize(vector(999))
    with pytest.raises(ValueError):
        sanitize({"status": "error"})


def test_flux_event_history_uses_api_event_times(small_inventory):
    class Api(FakeApi):
        def get(self, path):
            if "gitrepositories" in path:
                return {"items": [{"metadata": {"name": "flux-system", "namespace": "flux-system"},
                                   "status": {"artifact": {"revision": "main@sha1:abc",
                                                           "lastUpdateTime": "2026-11-07T10:00:00Z"}}}]}
            if "helmrepositories" in path:  # An index digest is not a deploy event.
                return {"items": [{"metadata": {"name": "charts", "namespace": "flux-system"},
                                   "status": {"artifact": {"revision": "sha256:def",
                                                           "lastUpdateTime": "2026-11-07T10:00:00Z"}}}]}
            if "helmreleases" in path:
                return {"items": [{"metadata": {"name": "grafana", "namespace": "monitoring"},
                                   "status": {"conditions": [{"type": "Ready", "status": "False",
                                                              "lastTransitionTime": "2026-11-07T11:00:00Z"}],
                                              "history": [{"chartName": "grafana", "chartVersion": "14.4.0",
                                                           "appVersion": "13.3.0", "status": "failed",
                                                           "lastDeployed": "2026-11-07T10:59:00Z"}]}}]}
            return super().get(path)

    out = Collector(Api(), small_inventory, "one", clock=lambda: 1000).collect().decode()
    assert ('homelab_flux_source_revision_timestamp_seconds{k8s_cluster="one",kind="GitRepository",'
            'namespace="flux-system",observer_cluster="one",resource="flux-system",revision="main@sha1:abc"} '
            f'{timestamp("2026-11-07T10:00:00Z"):.12g}') in out
    assert 'revision="sha256:def"' not in out
    assert ('chart_version="14.4.0"' in out and 'release_status="failed"' in out
            and f'{timestamp("2026-11-07T10:59:00Z"):.12g}' in out)
    assert ('homelab_flux_ready_transition_timestamp_seconds{k8s_cluster="one",kind="HelmRelease",'
            'namespace="monitoring",observer_cluster="one",ready="False",resource="grafana"}') in out
    # No transition time, no event: the Unknown Kustomization emits none.
    assert 'ready="Unknown"' not in out


def test_backup_schedules_and_drill_duration_per_app(small_inventory):
    small_inventory["apps"][0]["pvcs"] = ["data", "cache"]
    small_inventory["objectives"] = {"rpo": 108000, "rto": 3600}
    small_inventory["databases"] = [{"name": "other-pg", "app": "other", "namespace": "databases", "cluster": "one"}]
    now = 2_000_000_000
    created = "2033-05-18T03:00:00Z"

    class Api(FakeApi):
        def get(self, path):
            if path.endswith("/snapshotpolicies"):
                return {"items": [{"metadata": {"name": "test"},
                                   "spec": {"sources": [{"pvc": {"name": "data"}}]}}]}
            if path.endswith("/snapshotschedules"):
                return {"items": [{"spec": {"policyRef": {"name": "test"}, "schedule": {"suspend": False}}}]}
            if "/restores" in path:
                return {"items": [{"metadata": {"labels": {"tnwks.us/pvc": pvc}, "creationTimestamp": created},
                                   "status": {"phase": "Completed", "conditions": [
                                       {"type": "Ready", "status": "True",
                                        "lastTransitionTime": f"2033-05-18T03:0{minute}:00Z"}]}}
                                  for pvc, minute in (("data", 2), ("cache", 5))]}
            return super().get(path)

    out = Collector(Api(), small_inventory, "one", clock=lambda: now).collect().decode()
    assert 'homelab_app_backup_scheduled{app="test",k8s_cluster="one",namespace="apps",observer_cluster="one",policy="test",pvc="data"} 1' in out
    # No SnapshotPolicy covers it: unscheduled, not silently dropped.
    assert 'policy="none",pvc="cache"} 0' in out
    assert 'homelab_app_recovery_objective_seconds{app="test",k8s_cluster="two",objective="rpo",observer_cluster="one"} 108000' in out
    assert 'objective="rto"' in out
    # A database outside the failover catalogue still has a recovery point.
    assert 'homelab_app_recovery_objective_seconds{app="other",k8s_cluster="one",objective="rpo",observer_cluster="one"} 108000' in out
    # The slowest PVC: five minutes.
    assert 'homelab_restore_last_duration_seconds{app="test",k8s_cluster="one",observer_cluster="one"} 300' in out


def drill_api(rows, restores):
    """An API with the drill's results ConfigMap (rows: pvc -> row) and its
    Restores still there (pvc, created, phase, ready)."""
    class Api(FakeApi):
        def get(self, path):
            if "configmaps?fieldSelector=metadata.name%3Dstandby-restore-results" in path:
                return {"items": [{"data": {f"apps.{pvc}": json.dumps(row) for pvc, row in rows.items()}}]}
            if "/restores" in path:
                return {"items": [{"metadata": {"labels": {"tnwks.us/pvc": pvc}, "creationTimestamp": created},
                                   "status": {"phase": phase, "conditions": [
                                       {"type": "Ready", "status": "True", "lastTransitionTime": ready}] if ready else []}}
                                  for pvc, created, phase, ready in restores]}
            return super().get(path)
    return Api()


def drill_metrics(small_inventory, rows, restores, now=2_000_000_000):
    small_inventory["apps"][0]["pvcs"] = ["data"]
    out = Collector(drill_api(rows, restores), small_inventory, "one", clock=lambda: now).collect().decode()
    state = next((row.rsplit(" ", 1)[1] for row in out.splitlines() if 'prerequisite="restore"' in row), None)
    found = {}
    for name in ("homelab_restore_last_success_timestamp_seconds", "homelab_restore_last_duration_seconds"):
        found[name] = next((float(row.rsplit(" ", 1)[1]) for row in out.splitlines()
                            if row.startswith(name + "{") and 'app="test"' in row), None)
    return state, found


def test_the_drill_rows_are_the_restore_evidence(small_inventory):
    # A row and no Restore: the drill removed it.
    row = {"restore": "data-drill-1", "created": "2033-05-18T03:00:00Z", "phase": "Completed",
           "ready": "2033-05-18T03:04:00Z"}
    state, got = drill_metrics(small_inventory, {"data": row}, [])
    assert state == "1"
    assert got["homelab_restore_last_success_timestamp_seconds"] == timestamp("2033-05-18T03:00:00Z")
    assert got["homelab_restore_last_duration_seconds"] == 240
    # A failed row is a failed drill, and so is a timed-out one, even with
    # an older success still there.
    state, _ = drill_metrics(small_inventory, {"data": dict(row, phase="Failed", ready="")}, [])
    assert state == "3"
    state, _ = drill_metrics(small_inventory, {"data": dict(row, phase="TimedOut", ready="")},
                             [("data", "2033-05-11T03:00:00Z", "Completed", "2033-05-11T03:02:00Z")])
    assert state == "3"
    # No row: the Restores still there are the evidence.
    state, got = drill_metrics(small_inventory, {}, [("data", "2033-05-18T03:00:00Z", "Completed", "2033-05-18T03:02:00Z")])
    assert state == "1" and got["homelab_restore_last_duration_seconds"] == 120
    # The newest that has ended wins, row or Restore.
    state, got = drill_metrics(small_inventory, {"data": row},
                               [("data", "2033-05-11T03:00:00Z", "Completed", "2033-05-11T03:01:00Z")])
    assert got["homelab_restore_last_success_timestamp_seconds"] == timestamp("2033-05-18T03:00:00Z")
    # A restore still running is no evidence: the last result stays.
    state, got = drill_metrics(small_inventory, {"data": row}, [("data", "2033-05-25T03:00:00Z", "Restoring", None)],
                               now=timestamp("2033-05-25T03:01:00Z"))
    assert state == "1" and got["homelab_restore_last_duration_seconds"] == 240


def test_the_first_drill_after_the_change_keeps_the_evidence_continuous(small_inventory):
    """The first Sunday after the merge, step by step: the Restores of the
    drills before (no row yet), the new Restore running, then done, then its
    row written, then the ended Restores deleted. The restore prerequisite
    stays met, and its metrics are there at each step and never go back."""
    old = [("data", "2033-05-11T03:00:00Z", "Completed", "2033-05-11T03:03:00Z"),
           ("data", "2033-05-04T03:00:00Z", "Completed", "2033-05-04T03:03:00Z")]
    new = ("data", "2033-05-18T03:00:00Z", "Restoring", None)
    done = ("data", "2033-05-18T03:00:00Z", "Completed", "2033-05-18T03:05:00Z")
    row = {"restore": "data-drill-2", "created": "2033-05-18T03:00:00Z", "phase": "Completed",
           "ready": "2033-05-18T03:05:00Z"}
    now = timestamp("2033-05-18T03:10:00Z")
    steps = [({}, old), ({}, old + [new]), ({}, old + [done]), ({"data": row}, old + [done]), ({"data": row}, [])]
    seen = []
    for rows, restores in steps:
        state, got = drill_metrics(small_inventory, rows, restores, now=now)
        assert state == "1", (rows, restores)
        assert None not in got.values(), (rows, restores, got)
        seen.append(got["homelab_restore_last_success_timestamp_seconds"])
    assert seen == sorted(seen) and seen[0] < seen[-1]
    assert seen[-1] == timestamp("2033-05-18T03:00:00Z")


def test_unscheduled_policy_outside_inventory_is_zero_and_never_an_app(small_inventory):
    # Like unifi-mongo: a policy only a site failover uses. No schedule names it
    # and no inventory PVC uses it, so it gets a 0 row (KopiurBackupStale skips
    # it) under app="none". A scheduled one outside the inventory gets no row:
    # a 1 would count as an app's backup in the RPO rules.
    small_inventory["apps"][0]["pvcs"] = ["data"]

    class Api(FakeApi):
        def get(self, path):
            if path.endswith("/snapshotpolicies"):
                return {"items": [{"metadata": {"name": name}, "spec": {"sources": [{"pvc": {"name": pvc}}]}}
                                  for name, pvc in (("test", "data"), ("failover-only", "mongo"),
                                                    ("extra", "scratch"))]}
            if path.endswith("/snapshotschedules"):
                return {"items": [{"spec": {"policyRef": {"name": name}, "schedule": {"suspend": False}}}
                                  for name in ("test", "extra")]}
            return super().get(path)

    out = Collector(Api(), small_inventory, "one", clock=lambda: 1000).collect().decode()
    assert ('homelab_app_backup_scheduled{app="none",k8s_cluster="one",namespace="apps",observer_cluster="one",'
            'policy="failover-only",pvc="mongo"} 0') in out
    assert 'policy="extra"' not in out
    assert 'policy="test",pvc="data"} 1' in out


def test_probe_needs_every_expected_string_and_other_databases_are_expected(small_inventory, monkeypatch):
    import collector

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            return b'{"postgres":"ok","clickhouse":"down"}'

    monkeypatch.setattr(collector.urllib.request, "urlopen", lambda *a, **k: Response())
    assert collector.content_probe("http://x/api/health", '"postgres":"ok"')[0]
    assert not collector.content_probe("http://x/api/health", ['"postgres":"ok"', '"clickhouse":"ok"'])[0]
    small_inventory["other_databases"] = [{"namespace": "db", "kind": "statefulset", "workload": "mongo",
                                           "engine": "mongodb", "app": "test"}]
    small_inventory["other_databases"].append({"namespace": "cache", "kind": "deployment", "workload": "valkey",
                                               "engine": "valkey", "app": "valkey", "clusters": ["one"]})
    out = Collector(FakeApi(), small_inventory, "one", clock=lambda: 1000).collect().decode()
    for site in ("one", "two"):
        assert (f'homelab_expected_other_database_info{{app="test",engine="mongodb",k8s_cluster="{site}",kind="statefulset",'
                f'namespace="db",observer_cluster="one",workload="mongo"}} 1') in out
    # Expected only where it's deployed, so the other site doesn't read Unknown forever.
    assert 'k8s_cluster="one",kind="deployment",namespace="cache"' in out
    assert 'k8s_cluster="two",kind="deployment",namespace="cache"' not in out


def test_ai_parts_are_rows_on_each_site_absent_where_a_site_does_not_run_them(small_inventory):
    """A declared AI part is a row on each site: expected where it runs, absent by
    design (Not applicable) on the other. A part gone from the cluster stays a row:
    the collector emits the list, not what it finds."""
    from inventory import ai_inventory

    small_inventory["ai"] = {
        "parts": [{"trust_domain": "main", "part": "Agent pod", "namespace": "agents-main", "kind": "deployment",
                   "workload": "agent", "clusters": ["one"]},
                  {"trust_domain": "shared", "part": "Browser tool server", "namespace": "ai",
                   "kind": "deployment", "workload": "browser", "clusters": ["one", "two"]}],
        "schedules": [{"trust_domain": "main", "namespace": "agents-main", "cronjob": "check", "within": 3600,
                       "clusters": ["one"]}],
        "results": [{"trust_domain": "main", "check": "memory-index", "clusters": ["one"]}],
        "backups": [{"trust_domain": "main", "namespace": "agents-main", "policy": "state", "within": 108000,
                     "clusters": ["one"]}],
    }
    api = FakeApi()
    api.workload_present = False
    out = Collector(api, small_inventory, "one", clock=lambda: 1000).collect().decode()
    labels = 'kind="deployment",namespace="agents-main",observer_cluster="one",part="Agent pod",trust_domain="main",workload="agent"'
    assert f'homelab_expected_ai_part_info{{k8s_cluster="one",{labels}}} 1' in out
    assert f'homelab_absent_ai_part_info{{k8s_cluster="two",{labels}}} 1' in out
    for site in ("one", "two"):
        assert f'homelab_expected_ai_part_info{{k8s_cluster="{site}",kind="deployment",namespace="ai"' in out
    assert ('homelab_ai_schedule_objective_seconds{cronjob="check",k8s_cluster="one",namespace="agents-main",'
            'observer_cluster="one",trust_domain="main"} 3600') in out
    assert 'homelab_expected_ai_result_info{check="memory-index",k8s_cluster="one",observer_cluster="one",trust_domain="main"} 1' in out
    assert ('homelab_ai_backup_objective_seconds{k8s_cluster="one",namespace="agents-main",observer_cluster="one",'
            'policy="state",trust_domain="main"} 108000') in out
    assert 'k8s_cluster="two",namespace="agents-main"' not in out.replace("homelab_absent_ai_part_info", "")
    # The real lists: every part on both sites, once each.
    real = ai_inventory([{"cluster": "homelab-wsl"}, {"cluster": "homelab-wsl-02"}])
    assert all(set(part["clusters"]) <= {"homelab-wsl", "homelab-wsl-02"} for part in real["parts"])
    assert len({(p["namespace"], p["workload"]) for p in real["parts"]}) == len(real["parts"])
