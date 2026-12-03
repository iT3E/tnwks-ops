"""The audit Job of the photo archive reads the inventory and the done records right.

kubernetes/apps/photo-archive/archive-audit: the newest S3 Inventory report (its
manifest and its CSV.gz files, in the form of the AWS docs, "Amazon S3 Inventory
list", with the fields of modules/aws/photo-archive/s3_inventory.tf), the lock days
outside pilot/, the keys outside the prefixes, the delete markers, the versions with
no lock, the exports against their done records, a bucket with no report yet, and
the manifests. The inventory and the records are synthetic: keys, sizes and dates
only. S3 is a fake (photo_archive_fake_s3.py).
"""

import csv
import datetime
import gzip
import io
import json
import re
import urllib.parse
from pathlib import Path

import pytest
import yaml
from photo_archive_fake_s3 import Bucket, load

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/photo-archive/archive-audit/app"
UTC = datetime.UTC
NOW = datetime.datetime(2027, 3, 1, 14, 0, tzinfo=UTC)
REPORT = NOW - datetime.timedelta(days=2)
DAY = datetime.timedelta(days=1)
CREDS = {"access_key": "id", "secret_key": "secret", "token": "token", "region": "us-west-2"}
USERS = ["adult1", "adult2"]
BASE = "inventory/archive/weekly-all-versions/"
SCHEMA = ("Bucket, Key, VersionId, IsLatest, IsDeleteMarker, Size, LastModifiedDate, StorageClass, ETag,"
          " IsMultipartUploaded, EncryptionStatus, ObjectLockRetainUntilDate, ObjectLockMode,"
          " ObjectLockLegalHoldStatus, ObjectLockEventHoldStatus")


@pytest.fixture(scope="module")
def audit():
    return load("photo_archive_audit", APP / "scripts/audit.py")


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def row(key, version, latest=True, marker=False, size=4 * 2**30, modified=None, until=None, mode="COMPLIANCE"):
    return ["archive", urllib.parse.quote_plus(key, safe="/"), version, str(latest).lower(), str(marker).lower(),
            "" if marker else str(size), iso(modified or NOW - 30 * DAY), "" if marker else "DEEP_ARCHIVE",
            "" if marker else "etag", "true", "SSE-S3", iso(until) if until else "", mode if until else "",
            "OFF" if until else "", ""]


def csv_gz(rows):
    out = io.StringIO()
    csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(rows)
    return gzip.compress(out.getvalue().encode())


def inventory(bucket, rows, when=REPORT, folder="2027-02-27T01-00Z", parts=2):
    """A report: its rows split over `parts` CSV.gz files, and its manifest."""
    files = []
    for n in range(parts):
        key = f"{BASE}data/part-{folder}-{n}.csv.gz"
        bucket.objects[key] = csv_gz(rows[n::parts])
        files.append({"key": key, "size": len(bucket.objects[key]), "MD5checksum": "x"})
    bucket.objects[f"{BASE}{folder}/manifest.json"] = json.dumps({
        "sourceBucket": "archive", "destinationBucket": "arn:aws:s3:::inventory", "version": "2016-11-30",
        "creationTimestamp": str(int(when.timestamp() * 1000)), "fileFormat": "CSV", "fileSchema": SCHEMA,
        "files": files}).encode()
    bucket.objects[f"{BASE}{folder}/manifest.checksum"] = b"x"


def record(bucket, user, date, zips, prefix="takeout", written=NOW - 20 * DAY):
    bucket.objects[f"seed-records/{user}/{date}.json"] = json.dumps({
        "user_key": user, "export": date.replace("-", "") + "T101500Z", "export_date": date,
        "prefix": f"{prefix}/{user}/{date}/", "zips": len(zips), "zip_names": zips,
        "written": written.strftime("%Y-%m-%dT%H:%M:%SZ")}).encode()


def client(audit, bucket):
    return audit.archive_s3.S3(bucket.name, "us-west-2", lambda: CREDS, opener=bucket, sleep=lambda _: None,
                               jitter=lambda: 0.0, now=lambda: NOW)


def run(audit, bucket):
    lines = []
    out = audit.audit(client(audit, bucket), "archive", "weekly-all-versions", USERS, NOW, 7, lines.append)
    return {(name, tuple(sorted(labels.items()))): value for name, labels, value in out}, lines


def archive_rows():
    a = "takeout/adult1/2026-12-10/takeout-20261210T101500Z-"
    b = "takeout/adult2/2026-12-12/takeout-20261212T101500Z-"
    return [
        row(a + "001.zip", "v1", until=NOW + 200 * DAY),
        row(a + "1-001.zip", "v2", until=NOW + 340.5 * DAY),
        row(b + "001.zip", "v3", until=NOW + 365 * DAY),
        # A pilot version with no lock, and its delete marker: neither counts.
        row("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1", latest=False),
        row("pilot/adult1/2026-12-01/takeout-p-001.zip", "pm", marker=True),
    ]


def test_a_report_gives_the_lock_days_and_no_finding(audit):
    bucket = Bucket("inventory", NOW)
    inventory(bucket, archive_rows())
    record(bucket, "adult1", "2026-12-10", ["takeout-20261210T101500Z-001.zip", "takeout-20261210T101500Z-1-001.zip"])
    record(bucket, "adult2", "2026-12-12", ["takeout-20261212T101500Z-001.zip"])
    # The pilot's record stays after its lifecycle rule removed its zips: it does not count.
    record(bucket, "adult1", "2026-12-01", ["takeout-p-001.zip", "takeout-p-002.zip"], prefix="pilot")
    got, lines = run(audit, bucket)
    assert got[("photo_archive_inventory_present", ())] == 1
    assert got[("photo_archive_inventory_age_seconds", ())] == 2 * 86400
    assert got[("photo_archive_lock_days_min", ())] == 200
    assert got[("photo_archive_lock_days_max", ())] == 365
    assert got[("photo_archive_locked_versions", ())] == 3
    assert got[("photo_archive_unlocked_versions", ())] == 0
    assert got[("photo_archive_delete_markers", ())] == 0
    assert got[("photo_archive_keys_outside_prefixes", ())] == 0
    assert got[("photo_archive_inventory_versions", ())] == 3
    assert got[("photo_archive_archived_exports", (("user_key", "adult1"),))] == 1
    assert got[("photo_archive_archived_zips", (("user_key", "adult1"),))] == 2
    assert got[("photo_archive_archived_bytes", (("user_key", "adult2"),))] == 4 * 2**30
    assert got[("photo_archive_recorded_exports", (("user_key", "adult1"),))] == 1
    assert got[("photo_archive_records_missing", (("user_key", "adult1"),))] == 0
    assert got[("photo_archive_records_missing", (("user_key", "adult2"),))] == 0
    assert any("3 versions outside pilot/, 3 locked" in line for line in lines)


def test_the_findings_of_a_report(audit):
    bucket = Bucket("inventory", NOW)
    rows = archive_rows() + [
        # A delete marker outside pilot/ hides a version (the version stays, locked).
        row("takeout/adult2/2026-12-12/takeout-20261212T101500Z-001.zip", "dm", marker=True),
        # A version with no lock, and one in GOVERNANCE mode: no COMPLIANCE retention.
        row("immich-db/dump-2027-01.sql.gz", "u1"),
        row("immich/adult1/2027/01/a.jpg", "g1", until=NOW + 30 * DAY, mode="GOVERNANCE"),
        # A lock past the cap, which a request can not set: an owner's path did.
        row("takeout/adult1/2027-01-05/takeout-20270105T101500Z-001.zip", "v9", until=NOW + 410 * DAY),
        # Keys outside the prefixes: a name, a user key not in the list, a key with a space.
        row("photos/one.zip", "x1", until=NOW + 300 * DAY),
        row("takeout/someone/2026-12-10/z.zip", "x2", until=NOW + 300 * DAY),
        row("takeout/adult1/not a date/z.zip", "x3", until=NOW + 300 * DAY),
        row("takeout/adult1/not a date/z.zip", "x4", latest=False, until=NOW + 300 * DAY),
    ]
    inventory(bucket, rows)
    got, _ = run(audit, bucket)
    assert got[("photo_archive_delete_markers", ())] == 1
    assert got[("photo_archive_unlocked_versions", ())] == 2
    assert got[("photo_archive_lock_days_min", ())] == 200
    assert got[("photo_archive_lock_days_max", ())] == 410
    # Three keys (the fourth row is a second version of the third key).
    assert got[("photo_archive_keys_outside_prefixes", ())] == 3


def test_exports_and_records_that_do_not_match(audit):
    bucket = Bucket("inventory", NOW)
    a = "takeout/adult1/2026-12-10/takeout-20261210T101500Z-"
    rows = [
        row(a + "001.zip", "v1", until=NOW + 300 * DAY),
        # An export with zips and no record, its newest zip 10 days old: missing.
        row("takeout/adult1/2027-01-05/takeout-20270105T101500Z-001.zip", "v2", modified=NOW - 10 * DAY,
            until=NOW + 300 * DAY),
        # An export that the seed still copies (a zip of yesterday): not yet.
        row("takeout/adult2/2027-02-20/takeout-20270220T101500Z-001.zip", "v3", modified=NOW - DAY,
            until=NOW + 360 * DAY),
    ]
    inventory(bucket, rows)
    # A record whose second zip is not in the report: missing.
    record(bucket, "adult1", "2026-12-10", ["takeout-20261210T101500Z-001.zip", "takeout-20261210T101500Z-002.zip"])
    # A record written after the report: its zips can be newer than the report.
    record(bucket, "adult2", "2027-02-28", ["takeout-20270228T101500Z-001.zip"], written=NOW - DAY)
    got, _ = run(audit, bucket)
    assert got[("photo_archive_records_missing", (("user_key", "adult1"),))] == 2
    assert got[("photo_archive_records_missing", (("user_key", "adult2"),))] == 0
    assert got[("photo_archive_recorded_exports", (("user_key", "adult2"),))] == 1


def test_a_zip_with_a_delete_marker_is_not_in_its_export(audit):
    bucket = Bucket("inventory", NOW)
    key = "takeout/adult1/2026-12-10/takeout-20261210T101500Z-001.zip"
    inventory(bucket, [row(key, "v1", latest=False, until=NOW + 300 * DAY), row(key, "dm", marker=True)])
    record(bucket, "adult1", "2026-12-10", ["takeout-20261210T101500Z-001.zip"])
    got, _ = run(audit, bucket)
    assert got[("photo_archive_records_missing", (("user_key", "adult1"),))] == 1
    assert got[("photo_archive_delete_markers", ())] == 1


def test_the_newest_report_with_a_manifest_is_read(audit):
    bucket = Bucket("inventory", NOW)
    old = [row("takeout/adult1/2026-12-10/takeout-x-001.zip", "v1", until=NOW + 100 * DAY)]
    inventory(bucket, old, when=NOW - 9 * DAY, folder="2027-02-20T01-00Z")
    inventory(bucket, archive_rows(), when=REPORT, folder="2027-02-27T01-00Z")
    # A report that S3 still writes: its data, no manifest yet.
    bucket.objects[f"{BASE}2027-03-06T01-00Z/manifest.checksum"] = b"x"
    got, _ = run(audit, bucket)
    assert got[("photo_archive_inventory_age_seconds", ())] == 2 * 86400
    assert got[("photo_archive_lock_days_min", ())] == 200


def test_no_report_yet_ends_well_with_the_records_only(audit):
    bucket = Bucket("inventory", NOW)
    record(bucket, "adult1", "2026-12-10", ["takeout-20261210T101500Z-001.zip"])
    got, lines = run(audit, bucket)
    assert got == {("photo_archive_inventory_present", ()): 0,
                   ("photo_archive_recorded_exports", (("user_key", "adult1"),)): 1,
                   ("photo_archive_recorded_exports", (("user_key", "adult2"),)): 0}
    assert "no inventory report yet" in lines[0]


def test_no_locked_version_gives_no_lock_days(audit):
    bucket = Bucket("inventory", NOW)
    inventory(bucket, [row("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1")], parts=1)
    got, _ = run(audit, bucket)
    assert ("photo_archive_lock_days_min", ()) not in got and ("photo_archive_lock_days_max", ()) not in got
    assert got[("photo_archive_unlocked_versions", ())] == 0
    assert got[("photo_archive_inventory_versions", ())] == 0


def test_a_report_of_another_bucket_or_format_fails(audit):
    bucket = Bucket("inventory", NOW)
    inventory(bucket, archive_rows())
    key = f"{BASE}2027-02-27T01-00Z/manifest.json"
    manifest = json.loads(bucket.objects[key])
    bucket.objects[key] = json.dumps({**manifest, "sourceBucket": "other"}).encode()
    with pytest.raises(ValueError, match="not of archive"):
        run(audit, bucket)
    bucket.objects[key] = json.dumps({**manifest, "fileFormat": "Parquet"}).encode()
    with pytest.raises(ValueError, match="not CSV"):
        run(audit, bucket)


def test_main_pushes_the_result_and_then_its_last_success(audit, monkeypatch, tmp_path):
    bucket = Bucket("inventory", NOW)
    inventory(bucket, archive_rows())
    pushes = []
    s3lib = audit.archive_s3
    real = s3lib.S3
    monkeypatch.setattr(s3lib, "push", lambda url, group, samples: pushes.append((group, samples)))
    monkeypatch.setattr(s3lib, "S3", lambda name, region, session: real(
        name, region, lambda: CREDS, opener=bucket, sleep=lambda _: None, jitter=lambda: 0.0, now=lambda: NOW))
    for key, value in {"ARCHIVE_BUCKET": "archive", "INVENTORY_BUCKET": "inventory", "USER_KEYS": "adult1,adult2",
                       "PUSHGATEWAY_URL": "http://pushgateway.test:9091", "STS_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(key, value)
    audit.main()
    assert [g for g, _ in pushes] == ["photo-archive-audit", "photo-archive-audit/result/success"]
    # Phase 1 and 2: no default retention, so the alert on versions with no lock waits.
    assert ("photo_archive_default_retention_days", {}, 0) in pushes[0][1]
    # Only the inventory bucket, and only reads.
    assert all(method == "GET" for method, _, _ in bucket.requests)


def test_the_push_is_the_text_format_of_the_pushgateway(audit):
    seen = []

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def opener(req, timeout=None):
        seen.append(req)
        return Answer(b"")
    audit.archive_s3.push("http://pushgateway.test:9091/", "photo-archive-audit",
                          [("photo_archive_lock_days_min", {}, 200.5),
                           ("photo_archive_records_missing", {"user_key": "adult1"}, 0)], opener=opener)
    (req,) = seen
    assert req.get_method() == "PUT" and req.full_url == "http://pushgateway.test:9091/metrics/job/photo-archive-audit"
    assert req.data == (b"# TYPE photo_archive_lock_days_min gauge\nphoto_archive_lock_days_min 200.5\n"
                        b"# TYPE photo_archive_records_missing gauge\n"
                        b'photo_archive_records_missing{user_key="adult1"} 0\n')


# The manifests ------------------------------------------------------------------------


def documents(name):
    return [doc for doc in yaml.safe_load_all((APP / name).read_text()) if doc]


def test_the_cronjob_runs_each_monday_and_reads_the_audit_session():
    (cronjob,) = documents("cronjob.yaml")
    spec = cronjob["spec"]
    assert spec["schedule"] == "0 6 * * 1" and spec["timeZone"] == "${TIMEZONE}"
    assert spec["concurrencyPolicy"] == "Forbid"
    pod = spec["jobTemplate"]["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    (container,) = pod["containers"]
    assert "@sha256:" in container["image"]
    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["USER_KEYS"] == "adult1,adult2" and env["INVENTORY_NAME"] == "weekly-all-versions"
    # Since phase 3 (M3): the default retention of the module, so the alert on
    # versions with no lock is on.
    assert env["DEFAULT_RETENTION_DAYS"] == "365"
    # The same number as default_retention_days of the module call, with the
    # pilot closed (the module refuses a default retention while it is open).
    root = (ROOT / "infrastructure/terraform/environments/prod/aws/main.tf").read_text()
    call = root[root.index('module "photo_archive"'):]
    call = call[:call.index("\n}\n")]
    days = re.search(r"^\s*default_retention_days\s*=\s*(\d+)\s*$", call, re.MULTILINE)
    assert days and days.group(1) == env["DEFAULT_RETENTION_DAYS"]
    assert re.search(r"^\s*pilot_open\s*=\s*false\s*$", call, re.MULTILINE)
    volumes = {v["name"]: v for v in pod["volumes"]}
    assert volumes["sts"]["secret"]["secretName"] == "photo-archive-audit-sts"


def test_the_network_policy_names_the_inventory_bucket_and_nothing_else():
    (policy,) = documents("networkpolicy.yaml")
    names = {f["matchName"] for rule in policy["spec"]["egress"] for f in rule.get("toFQDNs", [])}
    assert names == {"${PHOTO_ARCHIVE_INVENTORY_BUCKET}.s3.us-west-2.amazonaws.com"}


def test_the_pushgateway_keeps_the_metrics_of_both_jobs_and_lets_them_push():
    gateway = ROOT / "kubernetes/apps/monitoring/pushgateway/app"
    (release,) = [d for d in yaml.safe_load_all((gateway / "helmrelease.yaml").read_text()) if d]
    keep, _ = release["spec"]["values"]["serviceMonitor"]["metricRelabelings"]
    for name, group in (("photo_archive_lock_days_min", "photo-archive-audit"),
                        ("photo_archive_records_missing", "photo-archive-audit"),
                        ("photo_archive_extend_failed", "photo-archive-extend"),
                        ("photo_archive_cap_test_passed", "photo-archive-extend")):
        assert re.fullmatch(keep["regex"], f"{name};{group};"), name
    (policy,) = [d for d in yaml.safe_load_all((gateway / "networkpolicy.yaml").read_text()) if d]
    sources = [m["matchLabels"] for rule in policy["spec"]["ingress"] for m in rule.get("fromEndpoints", [])]
    for app in ("archive-extend", "archive-audit"):
        assert {"io.kubernetes.pod.namespace": "photo-archive", "app.kubernetes.io/name": app,
                "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}"} in sources
