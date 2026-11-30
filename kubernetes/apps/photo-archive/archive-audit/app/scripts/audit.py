"""Check the archive each week from S3 Inventory and the done records, and push the result.

The audit Job of the photo archive (../../README.md has the contract, design effort 0009,
section 4.1). The audit role reads the inventory bucket only, so the Job sees the archive
bucket through its weekly inventory (all versions, CSV, with the lock fields):

1. The newest report: the newest dated folder under
   inventory/<archive bucket>/<inventory name>/ that has a manifest.json, and the CSV.gz
   files that it names. With no report yet (the first report can take 48 hours), the run
   pushes photo_archive_inventory_present 0 and the counts of the done records, and ends
   well.
2. Each row is one object version or delete marker. Outside pilot/, it takes:
   - the days left on the lock of each version: the least and the most;
   - each version with no COMPLIANCE retention (after phase 3 there must be none);
   - each delete marker.
   And over each key: the keys outside the prefixes of the archive
   (takeout/<user key>/<YYYY-MM-DD>/<name>, immich/<user key>/..., immich-db/...,
   pilot/...), with the user keys of USER_KEYS.
3. The exports under takeout/ (the current versions) against the done records of
   seed-records/: an export with zips that has no record and no new zip for
   RECORD_GRACE_DAYS (the seed writes the record when the last zip is in), and a record,
   older than the report, whose zips are not all there.

Keys, sizes, dates and counts only: the inventory holds no photo.
"""

from __future__ import annotations

import csv
import datetime
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.parse

import archive_s3

UTC = datetime.UTC
JOB = "photo-archive-audit"
DAY = 86400
REPORT = re.compile(r"/(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}Z)/$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        sys.exit(f"{name} is not set")
    return value


# --- the inventory ---


def newest_manifest(s3, base: str) -> tuple[str, dict] | None:
    """The key and the content of the manifest of the newest report under `base`, or None."""
    _, folders = s3.keys(base, delimiter="/")
    dated = sorted((f for f in folders if REPORT.search(f)), reverse=True)
    for folder in dated:
        try:
            return folder + "manifest.json", json.loads(s3.get(folder + "manifest.json"))
        except archive_s3.S3Error as error:
            # A report that S3 is still writing has its data before its manifest.
            if error.code != "NoSuchKey":
                raise
    return None


def rows(manifest: dict, read) -> list[dict]:
    """The rows of each CSV.gz file of a manifest, as dicts by the names of fileSchema."""
    if manifest.get("fileFormat") != "CSV":
        raise ValueError(f"the inventory is {manifest.get('fileFormat')}, not CSV")
    names = [name.strip() for name in manifest["fileSchema"].split(",")]
    out = []
    for item in manifest["files"]:
        data = gzip.decompress(read(item["key"]))
        for values in csv.reader(io.StringIO(data.decode())):
            if not values:
                continue
            row = dict(zip(names, values, strict=True))
            # S3 Inventory writes each key URL-encoded.
            row["Key"] = urllib.parse.unquote_plus(row["Key"])
            out.append(row)
    return out


def manifest_time(manifest: dict) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(int(manifest["creationTimestamp"]) / 1000, UTC)


def inside(key: str, users: set[str]) -> bool:
    """A key under one of the prefixes of the archive, with a neutral user key."""
    parts = key.split("/")
    if parts[0] == "pilot" and len(parts) > 1 and parts[-1]:
        return True
    if parts[0] == "immich-db" and len(parts) > 1 and parts[-1]:
        return True
    if parts[0] == "immich" and len(parts) > 2 and parts[1] in users and parts[-1]:
        return True
    return bool(parts[0] == "takeout" and len(parts) == 4 and parts[1] in users and DATE.match(parts[2]) and parts[3])


def flag(row: dict, name: str) -> bool:
    return row.get(name, "").lower() == "true"


def inventory_counts(table: list[dict], users: set[str], now: datetime.datetime) -> dict:
    """The lock, prefix and delete marker counts of the rows of one report."""
    days_left: list[float] = []
    unlocked = markers = versions = 0
    outside: set[str] = set()
    for row in table:
        key = row["Key"]
        if not inside(key, users):
            outside.add(key)
        if key.startswith("pilot/"):
            continue
        if flag(row, "IsDeleteMarker"):
            markers += 1
            continue
        versions += 1
        until = row.get("ObjectLockRetainUntilDate", "")
        if until and row.get("ObjectLockMode", "") == "COMPLIANCE":
            days_left.append((archive_s3.parse_time(until) - now).total_seconds() / DAY)
        else:
            unlocked += 1
    return {"versions": versions, "locked": len(days_left), "unlocked": unlocked, "delete_markers": markers,
            "outside": len(outside), "days_min": min(days_left) if days_left else None,
            "days_max": max(days_left) if days_left else None}


def archived_exports(table: list[dict], users: set[str]) -> dict[tuple[str, str], dict]:
    """The current zips under takeout/, by (user key, export date): their names and newest time."""
    exports: dict[tuple[str, str], dict] = {}
    for row in table:
        key = row["Key"]
        if not key.startswith("takeout/") or not inside(key, users):
            continue
        if flag(row, "IsDeleteMarker") or not flag(row, "IsLatest"):
            continue
        _, user, date, name = key.split("/")
        entry = exports.setdefault((user, date), {"names": set(), "bytes": 0, "newest": None})
        entry["names"].add(name)
        entry["bytes"] += int(row.get("Size") or 0)
        modified = row.get("LastModifiedDate", "")
        if modified:
            moment = archive_s3.parse_time(modified)
            entry["newest"] = max(entry["newest"] or moment, moment)
    return exports


# --- the done records ---


def records(s3, users: set[str]) -> dict[tuple[str, str], dict]:
    """The done records under seed-records/, of the prefix takeout/, by (user key, export date)."""
    keys, _ = s3.keys("seed-records/")
    out = {}
    for key in keys:
        if not key.endswith(".json"):
            continue
        data = json.loads(s3.get(key))
        prefix = data.get("prefix", "")
        if not prefix.startswith("takeout/"):
            # The pilot: its lifecycle rule removes its zips, and its record stays.
            continue
        user, date = data.get("user_key", ""), data.get("export_date", "")
        if user not in users:
            continue
        out[(user, date)] = data
    return out


def record_counts(exports: dict, done: dict, report: datetime.datetime | None,
                  now: datetime.datetime, grace_days: float) -> dict[str, int]:
    """For each user key, the exports that miss their record or whose record misses zips."""
    missing: dict[str, int] = {}
    if report is None:
        return missing
    for (user, date), entry in exports.items():
        if (user, date) in done:
            continue
        # The seed copies an export over some nights, and writes its record after its last
        # zip. An export with no new zip for the grace days and no record is missing it.
        if entry["newest"] and (now - entry["newest"]).total_seconds() > grace_days * DAY:
            missing[user] = missing.get(user, 0) + 1
    for (user, date), data in done.items():
        written = archive_s3.parse_time(data["written"]) if data.get("written") else now
        if written >= report:
            # Written after the report: its zips can be newer than the report.
            continue
        names = exports.get((user, date), {}).get("names", set())
        if not set(data.get("zip_names", [])) <= names:
            missing[user] = missing.get(user, 0) + 1
    return missing


# --- the run ---


def samples(inv: dict | None, report: datetime.datetime | None, exports: dict, done: dict,
            missing: dict, users: list[str], now: datetime.datetime) -> list[tuple[str, dict, float]]:
    out: list[tuple[str, dict, float]] = [("photo_archive_inventory_present", {}, int(inv is not None))]
    if inv is not None:
        out += [
            ("photo_archive_inventory_age_seconds", {}, int((now - report).total_seconds())),
            ("photo_archive_inventory_versions", {}, inv["versions"]),
            ("photo_archive_locked_versions", {}, inv["locked"]),
            ("photo_archive_unlocked_versions", {}, inv["unlocked"]),
            ("photo_archive_delete_markers", {}, inv["delete_markers"]),
            ("photo_archive_keys_outside_prefixes", {}, inv["outside"]),
        ]
        if inv["days_min"] is not None:
            out += [("photo_archive_lock_days_min", {}, round(inv["days_min"], 2)),
                    ("photo_archive_lock_days_max", {}, round(inv["days_max"], 2))]
    for user in users:
        mine = [entry for (u, _), entry in exports.items() if u == user]
        if inv is not None:
            out += [
                ("photo_archive_archived_exports", {"user_key": user}, len(mine)),
                ("photo_archive_archived_zips", {"user_key": user}, sum(len(e["names"]) for e in mine)),
                ("photo_archive_archived_bytes", {"user_key": user}, sum(e["bytes"] for e in mine)),
                ("photo_archive_records_missing", {"user_key": user}, missing.get(user, 0)),
            ]
        out.append(("photo_archive_recorded_exports", {"user_key": user},
                    sum(1 for (u, _) in done if u == user)))
    return out


def audit(s3, archive_bucket: str, inventory_name: str, users: list[str], now: datetime.datetime,
          grace_days: float, log=print) -> list[tuple[str, dict, float]]:
    known = set(users)
    found = newest_manifest(s3, f"inventory/{archive_bucket}/{inventory_name}/")
    inv = report = None
    exports: dict = {}
    if found is None:
        log("no inventory report yet: S3 writes the first one within 48 hours of its setup")
    else:
        key, manifest = found
        if manifest.get("sourceBucket") not in ("", None, archive_bucket):
            raise ValueError(f"{key} is the inventory of {manifest.get('sourceBucket')}, not of {archive_bucket}")
        report = manifest_time(manifest)
        table = rows(manifest, s3.get)
        inv = inventory_counts(table, known, now)
        exports = archived_exports(table, known)
        log(f"{key}: {len(table)} rows from {report:%Y-%m-%dT%H:%M:%SZ}: {inv['versions']} versions outside"
            f" pilot/, {inv['locked']} locked, {inv['unlocked']} with no COMPLIANCE retention,"
            f" {inv['delete_markers']} delete markers, {inv['outside']} keys outside the prefixes")
    done = records(s3, known)
    missing = record_counts(exports, done, report, now, grace_days)
    for user in users:
        log(f"{user}: {sum(1 for (u, _) in exports if u == user)} exports in the report,"
            f" {sum(1 for (u, _) in done if u == user)} done records, {missing.get(user, 0)} without a match")
    return samples(inv, report, exports, done, missing, users, now)


def main() -> None:
    region = env("AWS_REGION", "us-west-2")
    sts_dir = env("STS_DIR", "/sts")
    pushgateway = env("PUSHGATEWAY_URL")
    users = [u.strip() for u in env("USER_KEYS").split(",") if u.strip()]
    s3 = archive_s3.S3(env("INVENTORY_BUCKET"), region, lambda: archive_s3.read_session(sts_dir))
    out = audit(s3, env("ARCHIVE_BUCKET"), env("INVENTORY_NAME", "weekly-all-versions"), users,
                datetime.datetime.now(UTC), float(env("RECORD_GRACE_DAYS", "7")))
    # The default retention of the bucket, as the module of phase 3 sets it (0: none yet).
    # The alert on versions with no lock waits for it.
    out.append(("photo_archive_default_retention_days", {}, int(env("DEFAULT_RETENTION_DAYS", "0"))))
    archive_s3.push(pushgateway, JOB, out)
    archive_s3.push(pushgateway, f"{JOB}/result/success",
                    [("photo_archive_audit_last_success", {}, int(time.time()))])
    print(f"the audit ended well: {s3.requests} requests")


if __name__ == "__main__":
    try:
        main()
    except (archive_s3.S3Error, archive_s3.SessionError, ValueError, KeyError) as error:
        sys.exit(f"failed: {type(error).__name__}: {error}")
