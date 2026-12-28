"""The search of the purge test (job.yaml). It prints counts, never a row.

present: waits for the marker in the deleted row, the WAL archive and a base
backup, which proves the search. Then it sets the delete back 31 days.
absent: after the start of the test gateway, checks the purge, then waits for
the prune of each copy that holds the marker.
"""

import gzip
import io
import os
import sys
import time

import boto3
import botocore.exceptions
import psycopg2
import zstandard

MARKER = os.environ["MARKER"].encode()
PREFIX = "cnpg-infra/purge-test-pg/"
SESSION = "/var/run/backup-session"
BACK_MS = 31 * 86_400_000
MINUTE = 60


def count(stream) -> int:
    found, tail = 0, b""
    for chunk in iter(lambda: stream.read(1 << 20), b""):
        data = tail + chunk
        found += data.count(MARKER)
        tail = data[1 - len(MARKER):]
    return found


def unpacked(body: bytes):
    stream = io.BytesIO(body)
    if body[:2] == b"\x1f\x8b":
        return gzip.GzipFile(fileobj=stream)
    if body[:4] == b"\x28\xb5\x2f\xfd":
        return zstandard.ZstdDecompressor().stream_reader(stream, read_across_frames=True)
    return stream


def run(statement: str, *args) -> tuple[int, list]:
    db = psycopg2.connect(os.environ["OPENCLAW_DATABASE_DSN"])
    db.autocommit = True
    try:
        with db.cursor() as cur:
            cur.execute(statement, args or None)
            return cur.rowcount, cur.fetchall() if cur.description else []
    finally:
        db.close()


def tables() -> list[str]:
    return [name for (name,) in run(
        "SELECT quote_ident(schemaname) || '.' || quote_ident(tablename) FROM pg_tables "
        "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') ORDER BY 1")[1]]


def store_table() -> str:
    (name,) = [t for t in tables() if t.endswith(".secret_store_entries")]
    return name


def rows() -> int:
    """The rows of all tables that hold the marker."""
    return sum(run(f"SELECT count(*) FROM {t} t WHERE strpos(t::text, %s) > 0", MARKER.decode())[1][0][0]
               for t in tables())


def set_back() -> int:
    return run(f"UPDATE {store_table()} SET deleted_at_ms = deleted_at_ms - %s "
               "WHERE name = 'PURGE_TEST' AND deleted_at_ms IS NOT NULL", BACK_MS)[0]


def rewrite() -> None:
    run(f"VACUUM FULL {store_table()}")


class Archive:
    """The objects of the test cluster in the backup bucket, each read once."""

    def __init__(self):
        self.hits = {}

    def scan(self) -> None:
        def key(name):
            with open(f"{SESSION}/{name}") as f:
                return f.read().strip()

        # The session changes during the Job, so each scan reads it again.
        s3 = boto3.client("s3", region_name=key("AWS_REGION"),
                          aws_access_key_id=key("AWS_ACCESS_KEY_ID"),
                          aws_secret_access_key=key("AWS_SECRET_ACCESS_KEY"),
                          aws_session_token=key("AWS_SESSION_TOKEN"))
        bucket, now = os.environ["BUCKET"], {}
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX):
            for item in page.get("Contents", []):
                seen = (item["Key"], item["ETag"])
                if seen not in self.hits:
                    body = s3.get_object(Bucket=bucket, Key=item["Key"])["Body"].read()
                    self.hits[seen] = count(unpacked(body))
                now[seen] = self.hits[seen]
        self.hits = now

    def holding(self, kind: str) -> int:
        """The objects under wals/ or base/ that hold the marker."""
        return sum(1 for (key, _), n in self.hits.items() if f"/{kind}/" in key and n)

    def base_after(self, start: str) -> int | None:
        """The hits of the first base backup that started after start."""
        done = {key: n for (key, _), n in self.hits.items()
                if "/data.tar" in key and key.split("/base/")[1].split("/")[0] > start}
        return done[min(done)] if done else None


def wait(step: str, archive: Archive, ready, minutes: int):
    """The first answer of ready that is not None, one try each minute."""
    for minute in range(minutes):
        try:
            archive.scan()
            answer = ready()
        except (botocore.exceptions.BotoCoreError, botocore.exceptions.ClientError,
                psycopg2.OperationalError) as e:
            print(f"{step}: {type(e).__name__}, again in a minute", flush=True)
            answer = None
        if answer is not None:
            return answer
        if minute % 60 == 0:
            print(f"{step}: minute={minute} objects that hold the marker: "
                  f"wal={archive.holding('wals')} base={archive.holding('base')}", flush=True)
        time.sleep(MINUTE)
    return sys.exit(f"purge-test result=fail step={step} wal={archive.holding('wals')} "
                    f"base={archive.holding('base')}")


def stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%S", time.gmtime())


def present() -> None:
    archive = Archive()
    wait("present", archive,
         lambda: rows() and archive.holding("wals") and archive.holding("base") or None, 60)
    print(f"present: rows={rows()} wal={archive.holding('wals')} base={archive.holding('base')}")
    if set_back() != 1:
        sys.exit("purge-test result=fail step=set-back")


def absent() -> None:
    archive = Archive()
    wait("purge", archive, lambda: None if rows() else True, 10)
    start = stamp()
    first = wait("first-base", archive, lambda: archive.base_after(start), 60)
    print(f"first base backup after the purge: hits={first}", flush=True)
    if first:
        rewrite()
        start = stamp()
        second = wait("second-base", archive, lambda: archive.base_after(start), 60)
        print(f"first base backup after VACUUM FULL: hits={second}", flush=True)
    begin = time.monotonic()
    wait("prune", archive,
         lambda: None if archive.holding("wals") or archive.holding("base") else True, 48 * 60)
    print(f"purge-test result=pass rows={rows()} wal=0 base=0 vacuum_full={'yes' if first else 'no'} "
          f"hours={(time.monotonic() - begin) / 3600:.1f}")


if __name__ == "__main__":
    {"present": present, "absent": absent}[sys.argv[1]]()
