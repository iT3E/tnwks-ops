"""The extension Job of the photo archive keeps the lock on, and never shortens it.

kubernetes/apps/photo-archive/archive-extend: the loop over the object versions
(delete markers, pilot/, dates that are already later, versions with no lock,
refusals), the cap test of phase 2, the metrics, and the manifests. The shared S3
client (kubernetes/apps/photo-archive/lib/archive_s3.py) is tested here too: its
signature against the examples of the S3 reference, the session files, the pages of
a list and the retries. S3 is a fake (photo_archive_fake_s3.py): nothing reaches a
network.
"""

import datetime
import io
import urllib.error
from pathlib import Path

import pytest
import yaml
from photo_archive_fake_s3 import Bucket, answer, load

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/photo-archive/archive-extend/app"
UTC = datetime.UTC
NOW = datetime.datetime(2027, 1, 1, 11, 0, tzinfo=UTC)
DAY = datetime.timedelta(days=1)
CREDS = {"access_key": "an-access-key-id", "secret_key": "a-secret-access-key", "token": "a-session-token",
         "region": "us-west-2"}


@pytest.fixture(scope="module")
def extend():
    return load("photo_archive_extend", APP / "scripts/extend.py")


@pytest.fixture(scope="module")
def s3lib(extend):
    return extend.archive_s3


def client(s3lib, bucket):
    return s3lib.S3(bucket.name, "us-west-2", lambda: CREDS, opener=bucket, sleep=lambda _: None,
                    jitter=lambda: 0.0, now=lambda: NOW)


def documents(name):
    return [doc for doc in yaml.safe_load_all((APP / name).read_text()) if doc]


# The S3 client ------------------------------------------------------------------------

EXAMPLE = {"access_key": "AKIAIOSFODNN7EXAMPLE", "secret_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "token": ""}
EXAMPLE_TIME = datetime.datetime(2013, 5, 24, tzinfo=UTC)
EXAMPLE_HOST = "examplebucket.s3.amazonaws.com"


def test_the_signature_of_a_get_is_the_one_of_the_s3_reference(s3lib):
    headers = s3lib.signed_headers("GET", EXAMPLE_HOST, "/test.txt", {}, "us-east-1", EXAMPLE, EXAMPLE_TIME,
                                   extra={"Range": "bytes=0-9"})
    assert headers["Authorization"].endswith(
        "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, "
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")


def test_the_signature_of_a_put_with_a_body_is_the_one_of_the_s3_reference(s3lib):
    headers = s3lib.signed_headers("PUT", EXAMPLE_HOST, "/test$file.text", {}, "us-east-1", EXAMPLE, EXAMPLE_TIME,
                                   body=b"Welcome to Amazon S3.",
                                   extra={"Date": "Fri, 24 May 2013 00:00:00 GMT",
                                          "x-amz-storage-class": "REDUCED_REDUNDANCY"})
    assert headers["x-amz-content-sha256"] == "44ce7dd67c959e0d3524ffac1771dfbba87d2b6b4b4e99e42034a8b803f8b072"
    assert headers["Authorization"].endswith(
        "SignedHeaders=date;host;x-amz-content-sha256;x-amz-date;x-amz-storage-class, "
        "Signature=98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd")


def test_the_session_comes_from_the_files_and_a_placeholder_is_refused(s3lib, tmp_path):
    for key, value in (("AWS_ACCESS_KEY_ID", "id"), ("AWS_SECRET_ACCESS_KEY", "secret"),
                       ("AWS_SESSION_TOKEN", "pending"), ("AWS_REGION", "us-west-2")):
        (tmp_path / key).write_text(value + "\n")
    with pytest.raises(s3lib.SessionError, match="placeholder"):
        s3lib.read_session(str(tmp_path))
    (tmp_path / "AWS_SESSION_TOKEN").write_text("token\n")
    assert s3lib.read_session(str(tmp_path)) == {"access_key": "id", "secret_key": "secret", "token": "token",
                                                 "region": "us-west-2"}
    (tmp_path / "AWS_REGION").unlink()
    with pytest.raises(s3lib.SessionError, match="AWS_REGION"):
        s3lib.read_session(str(tmp_path))


def test_a_throttled_request_is_tried_again_and_an_error_shows_no_key_id(s3lib):
    bucket = Bucket("archive", NOW)
    calls = []

    def opener(req, timeout=None):
        calls.append(req)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 503, "SlowDown", {}, io.BytesIO(b"<Error><Code>SlowDown</Code></Error>"))
        if len(calls) == 2:
            return answer(b"ok")
        raise AssertionError
    s3 = s3lib.S3("archive", "us-west-2", lambda: CREDS, opener=opener, sleep=lambda _: None, jitter=lambda: 0.0)
    assert s3.get("a") == b"ok" and s3.requests == 2
    bucket.fail[("GET", "b")] = (403, "AccessDenied")
    with pytest.raises(s3lib.S3Error) as caught:
        client(s3lib, bucket).get("b")
    assert caught.value.status == 403 and caught.value.code == "AccessDenied"
    assert "AKID" not in str(caught.value)


def test_a_list_of_versions_follows_its_pages_with_the_markers(s3lib):
    bucket = Bucket("archive", NOW, page=2)
    for n in range(5):
        bucket.add(f"takeout/adult1/2026-12-10/z-{n}.zip", f"v{n}")
    bucket.add("takeout/adult1/2026-12-10/z-1.zip", "dm", delete_marker=True)
    items = list(client(s3lib, bucket).versions("takeout/"))
    assert [(i["key"][-7:], i["version_id"], i["delete_marker"]) for i in items] == [
        ("z-0.zip", "v0", False), ("z-1.zip", "v1", False), ("z-1.zip", "dm", True),
        ("z-2.zip", "v2", False), ("z-3.zip", "v3", False), ("z-4.zip", "v4", False)]
    assert sum(1 for method, _, q in bucket.requests if "versions" in q) == 3


# The extension ------------------------------------------------------------------------


def archive():
    """Versions of each kind outside and inside pilot/."""
    bucket = Bucket("archive", NOW)
    # A lock that ends in 180 days: it gets the date plus 365 days.
    bucket.add("takeout/adult1/2026-12-10/takeout-a-001.zip", "v1", ("COMPLIANCE", NOW + 180 * DAY))
    # A newer upload whose default retention ends after the target: left.
    bucket.add("takeout/adult2/2026-12-12/takeout-b-001.zip", "v2", ("COMPLIANCE", NOW + 366 * DAY))
    # A noncurrent version under a delete marker is still locked, and extended.
    bucket.add("takeout/adult2/2026-12-12/takeout-b-002.zip", "v3", ("COMPLIANCE", NOW + 10 * DAY))
    bucket.add("takeout/adult2/2026-12-12/takeout-b-002.zip", "dm", delete_marker=True)
    # No retention: the lock goes on by the default retention, not by this Job.
    bucket.add("immich-db/dump.sql.gz", "v4")
    # The pilot is never touched by a run of the extension.
    bucket.add("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1")
    return bucket


def test_a_run_extends_earlier_locks_and_leaves_the_rest(extend, s3lib):
    bucket = archive()
    lines = []
    counts = extend.extend(client(s3lib, bucket), ["takeout/", "immich/", "immich-db/"], NOW, 365, lines.append)
    target = NOW + 365 * DAY
    assert counts == {"versions": 4, "set": 2, "later": 1, "unlocked": 1, "failed": 0, "lists_failed": 0,
                      "target": int(target.timestamp())}
    assert bucket.version("takeout/adult1/2026-12-10/takeout-a-001.zip", "v1")["retention"] == ("COMPLIANCE", target)
    assert bucket.version("takeout/adult2/2026-12-12/takeout-b-002.zip", "v3")["retention"] == ("COMPLIANCE", target)
    assert bucket.version("takeout/adult2/2026-12-12/takeout-b-001.zip", "v2")["retention"] == (
        "COMPLIANCE", NOW + 366 * DAY)
    assert bucket.version("immich-db/dump.sql.gz", "v4")["retention"] is None
    assert bucket.version("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1")["retention"] is None
    # No request reads or names pilot/, and no request goes to a delete marker.
    assert not any("pilot/" in path or "pilot/" in q.get("prefix", "") for _, path, q in bucket.requests)
    assert not any(q.get("versionId") == "dm" for _, _, q in bucket.requests)
    assert any("no retention" in line for line in lines)


def test_a_second_run_sets_nothing(extend, s3lib):
    bucket = archive()
    extend.extend(client(s3lib, bucket), ["takeout/"], NOW, 365, lambda _: None)
    puts = sum(1 for method, _, _ in bucket.requests if method == "PUT")
    counts = extend.extend(client(s3lib, bucket), ["takeout/"], NOW, 365, lambda _: None)
    assert counts["set"] == 0 and counts["later"] == 3
    assert sum(1 for method, _, _ in bucket.requests if method == "PUT") == puts


def test_a_refused_version_counts_as_failed_and_the_run_goes_on(extend, s3lib):
    bucket = archive()
    bucket.fail[("PUT", "takeout/adult1/2026-12-10/takeout-a-001.zip")] = (403, "AccessDenied")
    lines = []
    counts = extend.extend(client(s3lib, bucket), ["takeout/"], NOW, 365, lines.append)
    assert counts["failed"] == 1 and counts["set"] == 1
    assert any("takeout-a-001.zip (v1): failed: S3 answered 403 AccessDenied" in line for line in lines)


def test_a_retention_over_the_cap_is_refused_by_the_bucket_policy(extend, s3lib):
    bucket = archive()
    counts = extend.extend(client(s3lib, bucket), ["takeout/"], NOW, 500, lambda _: None)
    assert counts["set"] == 0 and counts["failed"] == 3 and counts["later"] == 0


def test_a_list_that_fails_counts_and_the_other_prefixes_go_on(extend, s3lib):
    bucket = archive()
    original = bucket.list_versions

    def list_versions(query):
        if query["prefix"] == "immich/":
            raise urllib.error.HTTPError("u", 403, "AccessDenied", {}, io.BytesIO(b"<Error><Code>AccessDenied</Code></Error>"))
        return original(query)
    bucket.list_versions = list_versions
    counts = extend.extend(client(s3lib, bucket), ["takeout/", "immich/", "immich-db/"], NOW, 365, lambda _: None)
    assert counts["lists_failed"] == 1 and counts["set"] == 2 and counts["unlocked"] == 1


@pytest.mark.parametrize("text", ["pilot/", "takeout/,pilot/", "pilot/adult1/", "", "takeout"])
def test_the_prefixes_never_take_the_pilot(extend, text):
    with pytest.raises(ValueError):
        extend.prefixes(text)


def test_the_metrics_of_a_run(extend):
    counts = {"versions": 4, "set": 2, "later": 1, "unlocked": 1, "failed": 1, "lists_failed": 1, "target": 5}
    assert {n: v for n, _, v in extend.extend_samples(counts)} == {
        "photo_archive_extend_versions": 4, "photo_archive_extend_set": 2, "photo_archive_extend_later": 1,
        "photo_archive_extend_unlocked": 1, "photo_archive_extend_failed": 2,
        "photo_archive_extend_retain_until_seconds": 5}


def test_a_failed_run_pushes_its_counts_and_no_last_success(extend, s3lib, monkeypatch, tmp_path):
    bucket = archive()
    bucket.fail[("PUT", "takeout/adult1/2026-12-10/takeout-a-001.zip")] = (403, "AccessDenied")
    pushes = []
    real = s3lib.S3
    monkeypatch.setattr(s3lib, "push", lambda url, group, samples: pushes.append((group, samples)))
    monkeypatch.setattr(s3lib, "S3", lambda name, region, session: real(
        name, region, lambda: CREDS, opener=bucket, sleep=lambda _: None, jitter=lambda: 0.0, now=lambda: NOW))
    for key, value in {"ARCHIVE_BUCKET": "archive", "PUSHGATEWAY_URL": "http://pushgateway.test:9091",
                       "STS_DIR": str(tmp_path), "MODE": "extend"}.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit, match="failed"):
        extend.main()
    assert [g for g, _ in pushes] == ["photo-archive-extend"]
    del bucket.fail[("PUT", "takeout/adult1/2026-12-10/takeout-a-001.zip")]
    extend.main()
    assert [g for g, _ in pushes][1:] == ["photo-archive-extend", "photo-archive-extend/result/success"]


def test_the_cap_test_mode_pushes_its_own_group(extend, s3lib, monkeypatch, tmp_path):
    bucket = pilot()
    pushes = []
    real = s3lib.S3
    monkeypatch.setattr(s3lib, "push", lambda url, group, samples: pushes.append((group, samples)))
    monkeypatch.setattr(s3lib, "S3", lambda name, region, session: real(
        name, region, lambda: CREDS, opener=bucket, sleep=lambda _: None, jitter=lambda: 0.0, now=lambda: NOW))
    for key, value in {"ARCHIVE_BUCKET": "archive", "PUSHGATEWAY_URL": "http://pushgateway.test:9091",
                       "STS_DIR": str(tmp_path), "MODE": "cap-test"}.items():
        monkeypatch.setenv(key, value)
    extend.main()
    assert [g for g, _ in pushes] == ["photo-archive-extend/mode/cap-test"]
    monkeypatch.setenv("MODE", "other")
    with pytest.raises(SystemExit, match="not one of"):
        extend.main()


# The cap test (phase 2) ---------------------------------------------------------------


def pilot():
    bucket = Bucket("archive", NOW)
    bucket.add("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1")
    bucket.add("pilot/adult1/2026-12-01/takeout-p-001.zip", "pm", delete_marker=True)
    bucket.add("takeout/adult1/2026-12-10/takeout-a-001.zip", "v1", ("COMPLIANCE", NOW + 180 * DAY))
    return bucket


def test_the_cap_test_sets_one_day_and_is_refused_500(extend, s3lib):
    bucket = pilot()
    lines = []
    result = extend.cap_test(client(s3lib, bucket), "", NOW, 500, lines.append)
    assert result == {"short_set": 1, "long_refused": 1, "passed": 1}
    assert bucket.version("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1")["retention"] == ("GOVERNANCE", NOW + DAY)
    assert lines[-3:] == [
        "cap test: pilot/adult1/2026-12-01/takeout-p-001.zip (p1): 1 day in GOVERNANCE mode: accepted",
        "cap test: pilot/adult1/2026-12-01/takeout-p-001.zip (p1): 500 days: refused (403 AccessDenied)",
        "cap test: passed"]
    # The test touches pilot/ only.
    assert all(q.get("prefix", "pilot/") == "pilot/" and (path == "/" or path.startswith("/pilot/"))
               for _, path, q in bucket.requests)


def test_the_cap_test_fails_when_the_cap_does_not_hold(extend, s3lib, monkeypatch):
    import photo_archive_fake_s3
    monkeypatch.setattr(photo_archive_fake_s3, "CAP_DAYS", 100000)
    bucket = pilot()
    lines = []
    result = extend.cap_test(client(s3lib, bucket), "", NOW, 500, lines.append)
    assert result == {"short_set": 1, "long_refused": 0, "passed": 0}
    assert "ACCEPTED, which the bucket policy must refuse" in lines[-2] and lines[-1] == "cap test: FAILED"


def test_the_cap_test_fails_when_one_day_is_refused(extend, s3lib):
    bucket = pilot()
    bucket.fail[("PUT", "pilot/adult1/2026-12-01/takeout-p-001.zip")] = (403, "AccessDenied")
    result = extend.cap_test(client(s3lib, bucket), "", NOW, 500, lambda _: None)
    assert result == {"short_set": 0, "long_refused": 0, "passed": 0}


def test_the_cap_test_does_not_use_a_locked_pilot_version_or_another_key(extend, s3lib):
    bucket = pilot()
    bucket.version("pilot/adult1/2026-12-01/takeout-p-001.zip", "p1")["retention"] = ("GOVERNANCE", NOW + DAY)
    lines = []
    assert extend.cap_test(client(s3lib, bucket), "", NOW, 500, lines.append)["passed"] == 0
    assert "has a retention already" in lines[-1]
    assert extend.cap_test(client(s3lib, bucket), "pilot/other.zip", NOW, 500, lines.append)["passed"] == 0
    assert "no version under pilot/" in lines[-1]
    assert not any(method == "PUT" for method, _, _ in bucket.requests)


def test_the_metrics_of_the_cap_test(extend):
    samples = extend.cap_samples({"short_set": 1, "long_refused": 1, "passed": 1}, NOW)
    assert {n: v for n, _, v in samples} == {
        "photo_archive_cap_test_short_set": 1, "photo_archive_cap_test_long_refused": 1,
        "photo_archive_cap_test_passed": 1, "photo_archive_cap_test_time_seconds": int(NOW.timestamp())}


# The manifests ------------------------------------------------------------------------


def test_the_cronjob_keeps_the_schedule_of_the_design_and_the_mode_of_a_run():
    (cronjob,) = documents("cronjob.yaml")
    spec = cronjob["spec"]
    assert spec["timeZone"] == "${TIMEZONE}"
    assert spec["concurrencyPolicy"] == "Forbid" and spec["startingDeadlineSeconds"] == 86400
    job = spec["jobTemplate"]["spec"]
    assert job["activeDeadlineSeconds"] == 3600
    pod = job["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False and pod["securityContext"]["runAsNonRoot"] is True
    (container,) = pod["containers"]
    assert "@sha256:" in container["image"]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["resources"]["limits"]["memory"] == "256Mi"
    env = {e["name"]: e.get("value") for e in container["env"]}
    # The mode in git is the run of each six months. The cap test is a pull
    # request of its own (README, "The cap test"): one run on a fixed date, on
    # one pilot/ version, and the next pull request sets it back.
    if env["MODE"] == "cap-test":
        minute, hour, day, month, weekday = spec["schedule"].split()
        assert all(f.isdigit() for f in (minute, hour, day, month)) and weekday == "*"
        assert env["CAP_TEST_KEY"] == "" or env["CAP_TEST_KEY"].startswith("pilot/")
    else:
        assert env["MODE"] == "extend" and spec["schedule"] == "0 3 1 1,7 *"
        assert env["CAP_TEST_KEY"] == ""
    assert env["RETAIN_DAYS"] == "365" and env["CAP_TEST_DAYS"] == "500"
    assert env["PREFIXES"] == "takeout/,immich/,immich-db/"
    volumes = {v["name"]: v for v in pod["volumes"]}
    assert volumes["sts"]["secret"]["secretName"] == "photo-archive-extend-sts"
    assert volumes["scripts"]["configMap"]["name"] == "archive-extend-scripts"


def test_the_network_policy_names_the_archive_bucket_and_nothing_else():
    (policy,) = documents("networkpolicy.yaml")
    names = {f["matchName"] for rule in policy["spec"]["egress"] for f in rule.get("toFQDNs", [])}
    assert names == {"${PHOTO_ARCHIVE_BUCKET}.s3.us-west-2.amazonaws.com"}
    for rule in policy["spec"]["egress"]:
        assert "toEntities" not in rule and "toCIDR" not in rule and "toCIDRSet" not in rule
