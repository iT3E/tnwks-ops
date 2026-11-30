"""Keep the lock of the archive on: each six months, each locked object version gets a
retention of the date of the run plus RETAIN_DAYS, in COMPLIANCE mode.

The extension Job of the photo archive (../../README.md has the contract, design effort
0009, sections 4.1 and 5.4). MODE selects what a run does:

extend (the CronJob, 1 January and 1 July)
    For each prefix of PREFIXES (never pilot/), it lists each object version
    (ListObjectVersions) and skips each delete marker. For each version it reads the
    retention (GetObjectRetention):
    - a retain-until date at or after the target is left as it is: a run never
      shortens a lock (S3 refuses that in COMPLIANCE mode anyway);
    - an earlier date gets the target (PutObjectRetention, COMPLIANCE);
    - no retention at all is left, and counted: the lock goes on only by the merge
      of the default retention (phase 3), never by this Job. The audit alerts on
      such a version after phase 3.
    A request that fails counts as a failed version, and the run goes on with the
    next. A run with a failure ends with exit code 1 and does not push its last
    success.

cap-test (phase 2 only, set in git for one run, never by hand)
    The test of the cap of the bucket policy (design section 7, row 2), on one
    version under pilot/: CAP_TEST_KEY, or the first version there. 1 day in
    GOVERNANCE mode must be accepted, then CAP_TEST_DAYS (500) days must be refused.
    A pilot version that has a retention already is not used. Both results are
    log lines and gauges; the run ends well only if both are as expected.

The session comes from the files of the Secret photo-archive-extend-sts. Nothing here
prints it.
"""

from __future__ import annotations

import datetime
import os
import sys
import time

import archive_s3

UTC = datetime.UTC
JOB = "photo-archive-extend"
MODES = ("extend", "cap-test")
PILOT = "pilot/"


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        sys.exit(f"{name} is not set")
    return value


def prefixes(text: str) -> list[str]:
    """The prefixes of PREFIXES. pilot/ is refused: a COMPLIANCE lock there would outlive the
    lifecycle rule of the pilot."""
    items = [p.strip() for p in text.split(",") if p.strip()]
    for p in items:
        if not p.endswith("/"):
            raise ValueError(f"the prefix {p} does not end in /")
        if p.startswith(PILOT) or PILOT.startswith(p):
            raise ValueError(f"the prefix {p} would take pilot/: the extension never locks the pilot")
    if not items:
        raise ValueError("PREFIXES is empty")
    return items


def extend(s3, names: list[str], now: datetime.datetime, days: int, log=print) -> dict:
    """One run of the extension. Returns its counts."""
    target = (now + datetime.timedelta(days=days)).replace(microsecond=0)
    counts = {"versions": 0, "set": 0, "later": 0, "unlocked": 0, "failed": 0, "lists_failed": 0}
    for prefix in names:
        try:
            for version in s3.versions(prefix):
                if version["delete_marker"]:
                    continue
                counts["versions"] += 1
                key, vid = version["key"], version["version_id"]
                try:
                    current = s3.retention(key, vid)
                    if current is None:
                        counts["unlocked"] += 1
                        log(f"{key} ({vid}): no retention, left for the default retention")
                        continue
                    _, until = current
                    if until >= target:
                        counts["later"] += 1
                        continue
                    s3.put_retention(key, vid, "COMPLIANCE", target)
                    counts["set"] += 1
                except archive_s3.S3Error as error:
                    counts["failed"] += 1
                    log(f"{key} ({vid}): failed: {error}")
        except (archive_s3.S3Error, archive_s3.SessionError) as error:
            # The versions of the prefix after the failure are not seen: one failure for the
            # list, so the alert fires and the next run takes them.
            counts["lists_failed"] += 1
            log(f"the list of {prefix} failed: {error}")
    counts["target"] = int(target.timestamp())
    return counts


def cap_test(s3, key: str, now: datetime.datetime, long_days: int, log=print) -> dict:
    """The cap test on one pilot version. Returns its results."""
    result = {"short_set": 0, "long_refused": 0, "passed": 0}
    version = None
    for item in s3.versions(PILOT):
        if item["delete_marker"] or (key and item["key"] != key):
            continue
        version = item
        break
    if version is None:
        log(f"cap test: no version under {PILOT}{' with the key ' + key if key else ''}")
        return result
    name = f"{version['key']} ({version['version_id']})"
    if s3.retention(version["key"], version["version_id"]) is not None:
        log(f"cap test: {name} has a retention already: the test needs a pilot version with none")
        return result
    try:
        s3.put_retention(version["key"], version["version_id"], "GOVERNANCE", now + datetime.timedelta(days=1))
        result["short_set"] = 1
        log(f"cap test: {name}: 1 day in GOVERNANCE mode: accepted")
    except archive_s3.S3Error as error:
        log(f"cap test: {name}: 1 day in GOVERNANCE mode: REFUSED, which it must not be: {error}")
        return result
    try:
        s3.put_retention(version["key"], version["version_id"], "GOVERNANCE",
                         now + datetime.timedelta(days=long_days))
        log(f"cap test: {name}: {long_days} days: ACCEPTED, which the bucket policy must refuse."
            " The version now has a GOVERNANCE lock that an administrator can remove")
    except archive_s3.S3Error as error:
        if error.status == 403:
            result["long_refused"] = 1
            log(f"cap test: {name}: {long_days} days: refused ({error.status} {error.code})")
        else:
            log(f"cap test: {name}: {long_days} days: failed for another cause: {error}")
    result["passed"] = int(result["short_set"] and result["long_refused"])
    log(f"cap test: {'passed' if result['passed'] else 'FAILED'}")
    return result


def extend_samples(counts: dict) -> list[tuple[str, dict, float]]:
    return [
        ("photo_archive_extend_versions", {}, counts["versions"]),
        ("photo_archive_extend_set", {}, counts["set"]),
        ("photo_archive_extend_later", {}, counts["later"]),
        ("photo_archive_extend_unlocked", {}, counts["unlocked"]),
        ("photo_archive_extend_failed", {}, counts["failed"] + counts["lists_failed"]),
        ("photo_archive_extend_retain_until_seconds", {}, counts["target"]),
    ]


def cap_samples(result: dict, now: datetime.datetime) -> list[tuple[str, dict, float]]:
    return [
        ("photo_archive_cap_test_short_set", {}, result["short_set"]),
        ("photo_archive_cap_test_long_refused", {}, result["long_refused"]),
        ("photo_archive_cap_test_passed", {}, result["passed"]),
        ("photo_archive_cap_test_time_seconds", {}, int(now.timestamp())),
    ]


def main() -> None:
    mode = env("MODE", "extend")
    if mode not in MODES:
        sys.exit(f"MODE is {mode}, not one of {', '.join(MODES)}")
    bucket = env("ARCHIVE_BUCKET")
    region = env("AWS_REGION", "us-west-2")
    sts_dir = env("STS_DIR", "/sts")
    pushgateway = env("PUSHGATEWAY_URL")
    s3 = archive_s3.S3(bucket, region, lambda: archive_s3.read_session(sts_dir))
    now = datetime.datetime.now(UTC)
    if mode == "cap-test":
        result = cap_test(s3, os.environ.get("CAP_TEST_KEY", ""), now, int(env("CAP_TEST_DAYS", "500")))
        archive_s3.push(pushgateway, f"{JOB}/mode/cap-test", cap_samples(result, now))
        if not result["passed"]:
            sys.exit("the cap test failed")
        return
    names = prefixes(env("PREFIXES", "takeout/,immich/,immich-db/"))
    counts = extend(s3, names, now, int(env("RETAIN_DAYS", "365")))
    print(f"{counts['versions']} versions: {counts['set']} set to"
          f" {datetime.datetime.fromtimestamp(counts['target'], UTC):%Y-%m-%dT%H:%M:%SZ},"
          f" {counts['later']} already later, {counts['unlocked']} with no retention,"
          f" {counts['failed']} failed, {counts['lists_failed']} lists failed; {s3.requests} requests")
    archive_s3.push(pushgateway, JOB, extend_samples(counts))
    if counts["failed"] or counts["lists_failed"]:
        sys.exit("failed: see the lines above")
    archive_s3.push(pushgateway, f"{JOB}/result/success",
                    [("photo_archive_extend_last_success", {}, int(time.time()))])
    print("the extension ended well")


if __name__ == "__main__":
    main()
