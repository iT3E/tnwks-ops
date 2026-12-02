"""Copy each new Takeout zip file from Drive to the write-once archive bucket.

The nightly Job of the photo archive (../../README.md has the contract, and
design effort 0009 the rules). For each source (a user key and an rclone
remote of a Takeout folder in Drive) it:

1. lists the folder, and groups the zip files into exports by the timestamp
   in their names. A part is `takeout-<YYYYMMDDTHHMMSSZ>-NNN.zip` or
   `takeout-<YYYYMMDDTHHMMSSZ>-K-NNN.zip`: each `-K` is a series of its own.
   An export is whole when each series runs from 001 with no gap, and no
   part is newer than QUIET_HOURS;
2. takes an export only when its timestamp is PILOT_EXPORT (it goes under
   `pilot/`) or at or after SEED_FROM (under `takeout/`). Older exports stay
   where they are;
3. reads the index of each zip of a whole export with range reads
   (`rclone cat --offset --count`): the end of the zip and its central
   directory, and never a member. An export with no entry under
   `Takeout/Google Photos/` is not a Photos export, and is skipped. The
   count: each media file by extension, unique by (CRC-32, size) across the
   export, and an item for each, where the `.MP` video of a motion photo
   counts with its photo;
4. skips a later export of a user key that is more than SIZE_RATIO of the
   size of that user's seed export (the first one), for the owner to decide;
5. copies each zip that is not in the bucket yet, one rclone process for
   each, between WINDOW_START and WINDOW_END only, and only when it can end
   by WINDOW_END at the last measured rate, with a margin. A run starts at
   the cap of BWLIMIT_KIB. A copied zip gives the new rate only when it is
   large enough to measure (MEASURE_SECONDS of the cap or more), and the
   rate is never more than the cap;
6. writes the done record of each whole export with each zip in the bucket,
   `seed-records/<user key>/<export date>.json` in the inventory bucket;
7. pushes its metrics to the Pushgateway.

The AWS session is read from the mounted Secret files before each rclone
process that reaches S3, and goes to that process in its environment only.
The S3 remote is defined by environment variables, so no file holds an AWS
credential. The log names keys, sizes and counts only, never a credential.
"""

from __future__ import annotations

import dataclasses
import datetime
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
import zoneinfo

UTC = datetime.UTC
NAME = re.compile(r"^takeout-(\d{8}T\d{6}Z)-(?:(\d+)-)?(\d{3,})\.zip$")
STAMP = re.compile(r"^\d{8}T\d{6}Z$")
# The extensions of photos and videos that Takeout writes (case does not
# matter). `.MP` is the video part of a motion photo.
PHOTO_EXTENSIONS = {"jpg", "jpeg", "heic", "heif", "png", "gif", "webp", "bmp", "tif", "tiff", "avif",
                    "dng", "raw", "cr2", "cr3", "nef", "arw", "orf", "rw2"}
VIDEO_EXTENSIONS = {"mp4", "mov", "m4v", "3gp", "3g2", "avi", "mkv", "webm", "mpg", "mpeg", "mts", "m2ts",
                    "wmv", "mp"}
MEDIA_EXTENSIONS = PHOTO_EXTENSIONS | VIDEO_EXTENSIONS
# The first range read of a zip: the end record, the ZIP64 locator and end
# record, and room for the longest comment that a zip can have.
TAIL_BYTES = 65536 + 22 + 20 + 56
# rclone's exit code for a directory that is not there.
DIR_NOT_FOUND = 3
JOB = "photo-archive-seed"
# A copied zip measures the rate only when it is at least this many seconds
# of transfer at the cap. Each rclone process spends some seconds before the
# first byte (start, listings, the multipart upload), so a small zip measures
# that start and not the link: the first night copied a zip of 58 KB in the
# floor of 1 s (40 KiB/s) and then refused a zip of 1.29 GB. A size rule and
# not a time rule, so that a small zip with a slow start is never taken as a
# slow link. At 300 s the start is a few percent of the copy, well inside
# RATE_MARGIN. At the default cap that is about 349 MiB.
MEASURE_SECONDS = 300
# The flags of each copy (the rules of the seed Job in the design):
# - one part of 512 MiB in memory, one at a time;
# - Deep Archive;
# - compare by size only (a new modtime would upload a Deep Archive object
#   again), and fail on a different file under the same name;
# - no HEAD after the upload, and no check of the bucket: the upload role can
#   list the bucket, and can not read an object;
# - no multi-thread copy: above --multi-thread-cutoff (256 MiB) rclone copies
#   with its own multipart code, which reads the new object back (a HEAD)
#   whatever --s3-no-head says, and fails on the 403. The S3 backend's own
#   multipart upload does no HEAD with --s3-no-head, sends each part with its
#   MD5, and compares the ETag of the complete upload with the MD5 of the
#   parts' MD5s;
# - one try of the whole zip, so that a retry can not run past the window
#   (each part still has rclone's low-level retries). The next night tries
#   it again.
COPY_FLAGS = (
    "--s3-chunk-size", "512M",
    "--s3-upload-concurrency", "1",
    "--s3-storage-class", "DEEP_ARCHIVE",
    "--size-only",
    "--immutable",
    "--s3-no-head",
    "--s3-no-check-bucket",
    "--multi-thread-streams", "0",
    "--retries", "1",
    "--stats", "10m",
    "--stats-one-line",
    "--stats-log-level", "NOTICE",
)
STS_KEYS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_REGION")


class RcloneError(RuntimeError):
    """rclone failed. The message has its exit code and the end of its log."""


# The parts of an export ------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Part:
    name: str
    size: int
    modtime: datetime.datetime
    stamp: str
    series: str  # "" for the -NNN series, else K of -K-NNN
    number: int

    @property
    def series_name(self) -> str:
        return f"{self.series}-NNN" if self.series else "NNN"


@dataclasses.dataclass
class Export:
    user_key: str
    remote: str
    stamp: str
    parts: list[Part]

    @property
    def date(self) -> str:
        return export_date(self.stamp)

    @property
    def size(self) -> int:
        return sum(p.size for p in self.parts)

    def ordered(self) -> list[Part]:
        return sorted(self.parts, key=lambda p: (p.series != "", int(p.series or 0), p.number))


def export_date(stamp: str) -> str:
    return f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]}"


def stamp_seconds(stamp: str) -> int:
    moment = datetime.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return int(moment.timestamp())


def parse_name(name: str) -> tuple[str, str, int] | None:
    """(timestamp, series, number) of a Takeout part, or None for another file."""
    found = NAME.match(name)
    if not found:
        return None
    return found.group(1), found.group(2) or "", int(found.group(3))


def parse_time(text: str) -> datetime.datetime:
    """An RFC 3339 time of rclone, with any number of digits of a second."""
    text = text.replace("Z", "+00:00")
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)
    moment = datetime.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def group_exports(user_key: str, remote: str, listing: list[dict]) -> dict[str, Export]:
    """The Takeout parts of a folder listing (rclone lsjson), by timestamp."""
    exports: dict[str, Export] = {}
    for item in listing:
        if item.get("IsDir"):
            continue
        parsed = parse_name(item["Name"])
        if not parsed:
            continue
        stamp, series, number = parsed
        part = Part(item["Name"], int(item["Size"]), parse_time(item["ModTime"]), stamp, series, number)
        exports.setdefault(stamp, Export(user_key, remote, stamp, [])).parts.append(part)
    return exports


def whole(export: Export, now: datetime.datetime, quiet: datetime.timedelta) -> tuple[bool, str]:
    """Whether each series runs from 001 with no gap, and no part is newer than `quiet`."""
    names = [p.name for p in export.parts]
    if len(names) != len(set(names)):
        return False, "two files of one name"
    series: dict[str, list[int]] = {}
    for part in export.parts:
        series.setdefault(part.series, []).append(part.number)
    for key, numbers in sorted(series.items()):
        if sorted(numbers) != list(range(1, len(numbers) + 1)):
            label = f"{key}-NNN" if key else "NNN"
            return False, f"series {label} has {sorted(numbers)}, not 1 to {len(numbers)}"
    newest = max(p.modtime for p in export.parts)
    if now - newest < quiet:
        return False, f"its newest part is from {newest:%Y-%m-%dT%H:%M:%SZ}, less than {quiet} ago"
    return True, ""


def route(stamp: str, seed_from: str, pilot: str) -> str | None:
    """The prefix of an export in the archive bucket, or None to leave it."""
    if pilot and stamp == pilot:
        return "pilot"
    if seed_from and stamp >= seed_from:
        return "takeout"
    return None


def archive_key(prefix: str, user_key: str, stamp: str, name: str = "") -> str:
    base = f"{prefix}/{user_key}/{export_date(stamp)}/"
    return base + name


# The index of a zip, by range reads -----------------------------------------


class RangeFile:
    """A read-only, seekable file over `fetch(offset, count)`, for zipfile.

    Each range is fetched once. The first read near the end fetches the last
    TAIL_BYTES at once: the end records of a zip and its comment. zipfile then
    reads the central directory in one read, so a zip costs two fetches as a
    rule, and no member is read.
    """

    def __init__(self, fetch, size: int, tail: int = TAIL_BYTES):
        self._fetch = fetch
        self.size = size
        self._tail = tail
        self._pos = 0
        self._segments: list[tuple[int, bytes]] = []
        self.fetched: list[tuple[int, int]] = []

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self._pos, 2: self.size}[whence]
        self._pos = max(0, base + offset)
        return self._pos

    def close(self) -> None:
        pass

    def _load(self, start: int, end: int) -> bytes:
        data = self._fetch(start, end - start)
        if len(data) != end - start:
            raise RcloneError(f"a range read gave {len(data)} bytes, not {end - start}")
        self.fetched.append((start, end - start))
        self._segments.append((start, data))
        self._segments.sort()
        return data

    def _get(self, start: int, end: int) -> bytes:
        out = bytearray()
        pos = start
        for seg_start, data in list(self._segments):
            seg_end = seg_start + len(data)
            if seg_end <= pos or seg_start >= end:
                continue
            if seg_start > pos:
                out += self._load(pos, seg_start)
                pos = seg_start
            take = min(seg_end, end)
            out += data[pos - seg_start:take - seg_start]
            pos = take
            if pos >= end:
                break
        if pos < end:
            out += self._load(pos, end)
        return bytes(out)

    def read(self, n: int = -1) -> bytes:
        if self._pos >= self.size:
            return b""
        end = self.size if n is None or n < 0 else min(self.size, self._pos + n)
        if not self._segments and end > self.size - self._tail:
            self._load(max(0, self.size - self._tail), self.size)
        data = self._get(self._pos, end)
        self._pos = end
        return data


@dataclasses.dataclass(frozen=True)
class Entry:
    name: str
    crc: int
    size: int


def read_index(fetch, size: int) -> list[Entry]:
    """The files of a zip, from its central directory only."""
    with zipfile.ZipFile(RangeFile(fetch, size)) as archive:
        return [Entry(i.filename, i.CRC, i.file_size) for i in archive.infolist() if not i.is_dir()]


def extension(name: str) -> str:
    leaf = name.rsplit("/", 1)[-1]
    return leaf.rsplit(".", 1)[-1].lower() if "." in leaf else ""


def is_media(name: str) -> bool:
    return extension(name) in MEDIA_EXTENSIONS


def motion_partner(name: str, names: set[str]) -> bool:
    """Whether the `.MP` file `name` has its photo in the same folder.

    `<base>.MP` pairs with `<base>.<photo>` or `<base>.MP.<photo>`, any case.
    `names` holds the lowercased names of the export.
    """
    if extension(name) != "mp":
        return False
    base = name[:-3].lower()
    return any(f"{base}.{ext}" in names or f"{base}.mp.{ext}" in names for ext in PHOTO_EXTENSIONS)


def has_photos(indexes: dict[str, list[Entry]], folder: str) -> bool:
    return any(e.name.startswith(folder) for entries in indexes.values() for e in entries)


def count(indexes: dict[str, list[Entry]]) -> dict:
    """The media files of an export, unique by (CRC-32, size), and its items."""
    media = [e for entries in indexes.values() for e in entries if is_media(e.name)]
    names = {e.name.lower() for e in media}
    unique: dict[tuple[int, int], bool] = {}
    for entry in media:
        key = (entry.crc, entry.size)
        paired = motion_partner(entry.name, names)
        unique[key] = unique.get(key, False) or paired
    paired = sum(unique.values())
    return {
        "media_files": len(media),
        "unique_media": len(unique),
        "motion_videos": paired,
        "items": len(unique) - paired,
    }


def record(export: Export, prefix: str, indexes: dict[str, list[Entry]], now: datetime.datetime) -> dict:
    """The done record of an export: its counts, and no name of a photo."""
    series: dict[str, dict] = {}
    for part in export.ordered():
        entry = series.setdefault(part.series_name, {"zips": 0, "bytes": 0, "media_files": 0})
        entry["zips"] += 1
        entry["bytes"] += part.size
        entry["media_files"] += sum(1 for e in indexes[part.name] if is_media(e.name))
    return {
        "user_key": export.user_key,
        "export": export.stamp,
        "export_date": export.date,
        "prefix": f"{prefix}/{export.user_key}/{export.date}/",
        "zips": len(export.parts),
        "bytes": export.size,
        "series": series,
        **count(indexes),
        "zip_names": [p.name for p in export.ordered()],
        "written": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# The rules of a night ---------------------------------------------------------


def too_large(size: int, seed_size: int, ratio: float) -> bool:
    """A later export of more than `ratio` of the seed is a full copy: the owner decides."""
    return seed_size > 0 and size > ratio * seed_size


def clock(text: str) -> datetime.time:
    hours, minutes = text.split(":")
    return datetime.time(int(hours), int(minutes))


def in_window(now: datetime.datetime, start: datetime.time, end: datetime.time) -> bool:
    """Whether a local time is in the night window (start < end means the same day)."""
    t = now.timetz().replace(tzinfo=None)
    if start <= end:
        return start <= t < end
    return t >= start or t < end


def window_end(now: datetime.datetime, end: datetime.time) -> datetime.datetime:
    """The next end of the window after a local time."""
    moment = now.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if moment <= now:
        moment = (now + datetime.timedelta(days=1)).replace(hour=end.hour, minute=end.minute,
                                                            second=0, microsecond=0)
    return moment


def can_start(now: datetime.datetime, size: int, rate: float, deadline: datetime.datetime,
              margin: float) -> tuple[bool, datetime.datetime]:
    """Whether a zip of `size` bytes at `rate` bytes a second, times `margin`, ends by `deadline`."""
    seconds = size / rate * margin
    ends = now + datetime.timedelta(seconds=seconds)
    return ends <= deadline, ends


# rclone -----------------------------------------------------------------------


def copy_args(source: str, bucket: str, key_dir: str, name: str, bwlimit_kib: int) -> list[str]:
    """One zip from a Drive folder to its folder in the bucket.

    `copy` with a filter for the one name, and not `copyto`: copyto reads the
    destination object (HEAD) first, which the upload role can not do, while
    copy lists the destination folder. The trailing slash keeps rclone from
    a HEAD of the folder name too.
    """
    return ["copy", source, f"s3:{bucket}/{key_dir}", "--include", "/" + name,
            "--bwlimit", f"{bwlimit_kib}k", *COPY_FLAGS]


def s3_env(sts_dir: str, region: str) -> dict[str, str]:
    """The S3 remote and the session of the upload role, for one rclone process."""
    values = {}
    for key in STS_KEYS:
        with open(os.path.join(sts_dir, key)) as f:
            values[key] = f.read().strip()
    if any(values[k] in ("", "pending") for k in STS_KEYS[:3]):
        raise RuntimeError(f"the session in {sts_dir} is a placeholder: the refresher has not run yet")
    values.update({
        "RCLONE_CONFIG_S3_TYPE": "s3",
        "RCLONE_CONFIG_S3_PROVIDER": "AWS",
        "RCLONE_CONFIG_S3_ENV_AUTH": "true",
        "RCLONE_CONFIG_S3_REGION": region,
        # Virtual-hosted requests: <bucket>.s3.<region>.amazonaws.com, the
        # host names of the network policy.
        "RCLONE_CONFIG_S3_FORCE_PATH_STYLE": "false",
    })
    return values


class Rclone:
    def __init__(self, binary: str, config: str, sts_dir: str, region: str, runner=None):
        self.binary = binary
        self.config = config
        self.sts_dir = sts_dir
        self.region = region
        self.runner = runner or subprocess.run

    def _env(self, s3: bool) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.path.dirname(self.config),
            "RCLONE_CONFIG": self.config,
            "RCLONE_CACHE_DIR": os.path.join(os.path.dirname(self.config), "cache"),
        }
        if s3:
            env.update(s3_env(self.sts_dir, self.region))
        return env

    def run(self, args: list[str], s3: bool = False, timeout: float | None = 600,
            ok: tuple[int, ...] = (0,), capture: bool = True) -> subprocess.CompletedProcess:
        proc = self.runner([self.binary, *args], env=self._env(s3), capture_output=capture,
                           timeout=timeout, check=False)
        if proc.returncode not in ok:
            tail = (proc.stderr or b"")
            tail = tail.decode(errors="replace") if isinstance(tail, bytes) else tail
            raise RcloneError(f"rclone {args[0]} exited {proc.returncode}: {tail.strip()[-600:]}")
        return proc

    def lsjson(self, remote: str, s3: bool = False, recursive: bool = False) -> list[dict]:
        args = ["lsjson", "--files-only", "--no-mimetype", remote]
        if s3:
            # No modtime: on S3 it costs a HEAD of each object, which the
            # upload role can not do.
            args.insert(1, "--no-modtime")
        if recursive:
            args.insert(1, "-R")
        proc = self.run(args, s3=s3, ok=(0, DIR_NOT_FOUND))
        if proc.returncode == DIR_NOT_FOUND:
            return []
        return json.loads(proc.stdout or b"[]")

    def cat(self, path: str, offset: int, count_: int) -> bytes:
        proc = self.run(["cat", "--offset", str(offset), "--count", str(count_), path], timeout=300)
        return proc.stdout

    def about(self, remote: str) -> dict:
        return json.loads(self.run(["about", "--json", remote]).stdout)

    def rcat(self, path: str, data: bytes) -> None:
        proc = self.runner([self.binary, "rcat", path, "--s3-no-head", "--s3-no-check-bucket"],
                           env=self._env(True), input=data, capture_output=True, timeout=300, check=False)
        if proc.returncode != 0:
            raise RcloneError(f"rclone rcat exited {proc.returncode}: {proc.stderr.decode(errors='replace')[-600:]}")


def join(remote: str, name: str) -> str:
    return remote + name if remote.endswith((":", "/")) else f"{remote}/{name}"


def export_indexes(rclone: Rclone, remote: str, export: Export) -> dict[str, list[Entry]]:
    """The index of each zip of an export, by range reads of rclone cat."""
    return {part.name: read_index(functools.partial(rclone.cat, join(remote, part.name)), part.size)
            for part in export.ordered()}


# Metrics ----------------------------------------------------------------------


def labels(**values: str) -> str:
    def esc(text: str) -> str:
        return str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    if not values:
        return ""
    return "{" + ",".join(f'{k}="{esc(v)}"' for k, v in sorted(values.items())) + "}"


def exposition(samples: list[tuple[str, dict, float]]) -> str:
    """The text format of the Pushgateway, a TYPE line for each name."""
    lines, typed = [], set()
    for name, values, value in samples:
        if name not in typed:
            lines.append(f"# TYPE {name} gauge")
            typed.add(name)
        lines.append(f"{name}{labels(**values)} {value:g}" if isinstance(value, float) else
                     f"{name}{labels(**values)} {value}")
    return "\n".join(lines) + "\n"


def push(url: str, group: str, samples: list[tuple[str, dict, float]], opener=None) -> None:
    """PUT: the group holds exactly these series, so a series of the last run goes."""
    body = exposition(samples).encode()
    req = urllib.request.Request(f"{url.rstrip('/')}/metrics/job/{group}", data=body, method="PUT",
                                 headers={"Content-Type": "text/plain; version=0.0.4"})
    with (opener or urllib.request.urlopen)(req, timeout=30) as resp:
        resp.read()


# A night ------------------------------------------------------------------------


@dataclasses.dataclass
class Config:
    sources: list[dict]
    archive_bucket: str
    inventory_bucket: str
    seed_from: str
    pilot: str
    zone: zoneinfo.ZoneInfo
    window_start: datetime.time
    window_end: datetime.time
    bwlimit_kib: int
    margin: float
    quiet: datetime.timedelta
    size_ratio: float
    photos_folder: str
    quota_remote: str
    pushgateway: str

    @classmethod
    def from_env(cls, env=os.environ) -> Config:
        def need(name: str) -> str:
            value = env.get(name, "")
            if not value:
                raise RuntimeError(f"missing env {name}")
            return value

        seed_from, pilot = env.get("SEED_FROM", ""), env.get("PILOT_EXPORT", "")
        for name, value in (("SEED_FROM", seed_from), ("PILOT_EXPORT", pilot)):
            if value and not STAMP.match(value):
                raise RuntimeError(f"{name} is not a Takeout timestamp (YYYYMMDDTHHMMSSZ)")
        sources = json.loads(need("SOURCES"))
        keys = [s["user_key"] for s in sources]
        if len(keys) != len(set(keys)) or not all(re.fullmatch(r"[a-z]+[0-9]+", k) for k in keys):
            raise RuntimeError("each source needs its own neutral user key, such as adult1")
        return cls(
            sources=sources,
            archive_bucket=need("ARCHIVE_BUCKET"),
            inventory_bucket=need("INVENTORY_BUCKET"),
            seed_from=seed_from,
            pilot=pilot,
            zone=zoneinfo.ZoneInfo(need("TIMEZONE")),
            window_start=clock(env.get("WINDOW_START", "23:00")),
            window_end=clock(env.get("WINDOW_END", "07:00")),
            bwlimit_kib=int(env.get("BWLIMIT_KIB", "1190")),
            margin=float(env.get("RATE_MARGIN", "1.2")),
            quiet=datetime.timedelta(hours=float(env.get("QUIET_HOURS", "24"))),
            size_ratio=float(env.get("SIZE_RATIO", "0.5")),
            photos_folder=env.get("PHOTOS_FOLDER", "Takeout/Google Photos/"),
            quota_remote=env.get("QUOTA_REMOTE", "archive-drive:"),
            pushgateway=need("PUSHGATEWAY_URL"),
        )


@dataclasses.dataclass
class Plan:
    """What a night does with the exports of one source."""
    user_key: str
    exports: dict[str, Export] = dataclasses.field(default_factory=dict)
    prefixes: dict[str, str] = dataclasses.field(default_factory=dict)   # stamp -> prefix
    whole: dict[str, bool] = dataclasses.field(default_factory=dict)
    indexes: dict[str, dict[str, list[Entry]]] = dataclasses.field(default_factory=dict)
    skipped: dict[str, str] = dataclasses.field(default_factory=dict)    # stamp -> reason
    admitted: list[str] = dataclasses.field(default_factory=list)        # stamps to copy
    archive: dict[str, int] = dataclasses.field(default_factory=dict)    # key -> size
    records: set[str] | None = None                                      # export dates
    waiting_bytes: int = 0
    uploaded_bytes: int = 0
    uploaded_files: int = 0


def archive_exports(archive: dict[str, int], prefix: str) -> dict[str, dict[str, int]]:
    """The exports in the bucket under one prefix: stamp -> {zip name: size}."""
    out: dict[str, dict[str, int]] = {}
    for key, size in archive.items():
        if not key.startswith(prefix + "/"):
            continue
        parsed = parse_name(key.rsplit("/", 1)[-1])
        if parsed:
            out.setdefault(parsed[0], {})[key.rsplit("/", 1)[-1]] = size
    return out


def plan_source(cfg: Config, plan: Plan, now: datetime.datetime, read) -> None:
    """Route, check and count the exports of a source; `read(export)` gives its indexes."""
    in_archive = archive_exports(plan.archive, "takeout")
    candidates: dict[str, int] = {stamp: sum(zips.values()) for stamp, zips in in_archive.items()}
    for stamp in sorted(plan.exports):
        export = plan.exports[stamp]
        prefix = route(stamp, cfg.seed_from, cfg.pilot)
        if not prefix:
            continue
        plan.prefixes[stamp] = prefix
        ok, why = whole(export, now, cfg.quiet)
        plan.whole[stamp] = ok
        if not ok:
            print(f"{plan.user_key} {stamp}: waits, {why}")
            continue
        present = all(archive_key(prefix, plan.user_key, stamp, p.name) in plan.archive for p in export.parts)
        recorded = plan.records is not None and export.date in plan.records
        if present and recorded:
            continue
        try:
            plan.indexes[stamp] = read(export)
        except zipfile.BadZipFile as error:
            plan.skipped[stamp] = "bad_index"
            print(f"{plan.user_key} {stamp}: skipped, a zip index can not be read: {error}")
            continue
        if not has_photos(plan.indexes[stamp], cfg.photos_folder):
            plan.skipped[stamp] = "not_photos"
            print(f"{plan.user_key} {stamp}: skipped, no entry under {cfg.photos_folder}")
            continue
        if prefix == "takeout":
            # Drive has each part of a whole export; the bucket may have some.
            candidates[stamp] = export.size
        started = any(archive_key(prefix, plan.user_key, stamp, p.name) in plan.archive for p in export.parts)
        if prefix == "takeout" and not started:
            seed = min(candidates)
            if stamp != seed and too_large(export.size, candidates[seed], cfg.size_ratio):
                plan.skipped[stamp] = "size"
                print(f"{plan.user_key} {stamp}: skipped, {export.size} bytes is more than"
                      f" {cfg.size_ratio:g} of the seed export {seed} ({candidates[seed]} bytes)")
                continue
        counts = count(plan.indexes[stamp])
        print(f"{plan.user_key} {stamp}: {len(export.parts)} zips, {export.size} bytes,"
              f" {counts['unique_media']} unique media files, {counts['items']} items")
        plan.admitted.append(stamp)


def pending(plan: Plan) -> list[tuple[Export, str, Part]]:
    out = []
    for stamp in plan.admitted:
        export, prefix = plan.exports[stamp], plan.prefixes[stamp]
        for part in export.ordered():
            if archive_key(prefix, plan.user_key, stamp, part.name) not in plan.archive:
                out.append((export, prefix, part))
    return out


def copy_night(cfg: Config, rclone: Rclone, plans: list[Plan], clock_now=None,
               monotonic=time.monotonic) -> list[str]:
    """Copy the pending zips, oldest export first, while each can end by the window's end.

    Returns the errors. A failed zip stops the night: the next night tries it
    again, and the run fails so that the alert sees it.
    """
    clock_now = clock_now or (lambda: datetime.datetime.now(cfg.zone))
    queue = sorted((item for plan in plans for item in pending(plan)),
                   key=lambda item: (item[0].stamp, item[0].user_key, item[2].series != "",
                                     int(item[2].series or 0), item[2].number))
    by_user = {plan.user_key: plan for plan in plans}
    if not queue:
        print("nothing to copy")
        return []
    start = clock_now()
    if not in_window(start, cfg.window_start, cfg.window_end):
        print(f"{len(queue)} zips wait: {start:%H:%M} is outside {cfg.window_start:%H:%M} to {cfg.window_end:%H:%M}")
        return []
    deadline = window_end(start, cfg.window_end)
    cap = cfg.bwlimit_kib * 1024.0
    rate = cap
    for done, (export, prefix, part) in enumerate(queue):
        ok, ends = can_start(clock_now(), part.size, rate, deadline, cfg.margin)
        if not ok:
            print(f"stopped: {part.name} ({part.size} bytes) would end at {ends:%H:%M},"
                  f" after {deadline:%H:%M}; {len(queue) - done} zips left for the next night")
            return []
        key_dir = archive_key(prefix, export.user_key, export.stamp)
        began = monotonic()
        try:
            rclone.run(copy_args(export.remote, cfg.archive_bucket, key_dir, part.name, cfg.bwlimit_kib),
                       s3=True, timeout=None, capture=False)
        except (RcloneError, RuntimeError) as error:
            print(f"{export.user_key} {part.name}: the copy failed: {error}", file=sys.stderr)
            return [f"{part.name}: {error}"]
        took = max(monotonic() - began, 1.0)
        measured = part.size / took
        if part.size >= cap * MEASURE_SECONDS:
            rate = min(measured, cap)
            note = ""
        else:
            note = f", too small to measure; the rate stays {rate / 1024:.0f} KiB/s"
        plan = by_user[export.user_key]
        plan.archive[key_dir + part.name] = part.size
        plan.uploaded_bytes += part.size
        plan.uploaded_files += 1
        print(f"{export.user_key} {key_dir}{part.name}: {part.size} bytes in {took:.0f} s"
              f" ({measured / 1024:.0f} KiB/s{note})")
    return []


def write_records(cfg: Config, rclone: Rclone, plans: list[Plan], now: datetime.datetime) -> list[str]:
    """The done record of each admitted export with each zip in the bucket."""
    errors = []
    for plan in plans:
        for stamp in plan.admitted:
            export, prefix = plan.exports[stamp], plan.prefixes[stamp]
            if not all(archive_key(prefix, plan.user_key, stamp, p.name) in plan.archive for p in export.parts):
                continue
            if plan.records is not None and export.date in plan.records:
                continue
            body = record(export, prefix, plan.indexes[stamp], now)
            path = f"s3:{cfg.inventory_bucket}/seed-records/{plan.user_key}/{export.date}.json"
            try:
                rclone.rcat(path, (json.dumps(body, indent=2, sort_keys=True) + "\n").encode())
            except (RcloneError, RuntimeError) as error:
                errors.append(f"record {plan.user_key}/{export.date}: {error}")
                continue
            if plan.records is not None:
                plan.records.add(export.date)
            print(f"{plan.user_key} {stamp}: done, record seed-records/{plan.user_key}/{export.date}.json")
    return errors


def done_exports(plan: Plan) -> dict[tuple[str, str], bool]:
    """(prefix, stamp) -> whether the export is done, for each export the night knows."""
    out: dict[tuple[str, str], bool] = {}
    for prefix in ("takeout", "pilot"):
        for stamp in archive_exports(plan.archive, prefix):
            if stamp in plan.exports and plan.prefixes.get(stamp) == prefix:
                continue
            # In the bucket and no longer in Drive: its owner deleted it after
            # the notice, which came with its done record.
            out[(prefix, stamp)] = plan.records is None or export_date(stamp) in plan.records
    for stamp, prefix in plan.prefixes.items():
        if stamp in plan.skipped:
            # Not an export of the archive: photo_archive_seed_skipped_exports.
            continue
        export = plan.exports[stamp]
        present = all(archive_key(prefix, plan.user_key, stamp, p.name) in plan.archive for p in export.parts)
        recorded = plan.records is None or export.date in plan.records
        out[(prefix, stamp)] = bool(plan.whole.get(stamp)) and present and recorded
    return out


def samples(cfg: Config, plans: list[Plan], drive_ratio: float | None) -> list[tuple[str, dict, float]]:
    out: list[tuple[str, dict, float]] = []
    for plan in plans:
        done = done_exports(plan)
        for (prefix, stamp), value in sorted(done.items()):
            out.append(("photo_archive_export_done",
                        {"user_key": plan.user_key, "prefix": prefix, "export": export_date(stamp)}, int(value)))
        newest = [stamp for (prefix, stamp), value in done.items() if value and prefix == "takeout"]
        if newest:
            out.append(("photo_archive_newest_export_seconds", {"user_key": plan.user_key},
                        stamp_seconds(max(newest))))
        out.append(("photo_archive_drive_waiting_bytes", {"user_key": plan.user_key}, plan.waiting_bytes))
        # Each export that is still in Drive, by its date: with photo_archive_export_done,
        # the notice that it is safe to delete, and the alert when it stays 7 days after.
        for stamp, export in sorted(plan.exports.items()):
            out.append(("photo_archive_drive_export_bytes",
                        {"user_key": plan.user_key, "export": export_date(stamp)}, export.size))
        out.append(("photo_archive_seed_uploaded_bytes", {"user_key": plan.user_key}, plan.uploaded_bytes))
        out.append(("photo_archive_seed_uploaded_files", {"user_key": plan.user_key}, plan.uploaded_files))
        out.append(("photo_archive_seed_zips_left", {"user_key": plan.user_key}, len(pending(plan))))
        for stamp, reason in sorted(plan.skipped.items()):
            out.append(("photo_archive_seed_skipped_exports",
                        {"user_key": plan.user_key, "export": export_date(stamp), "reason": reason}, 1))
    if drive_ratio is not None:
        out.append(("photo_archive_drive_used_ratio", {}, round(drive_ratio, 6)))
    # Two exports of one user on one date share a label set (and a folder):
    # one series, done only when both are, since the Pushgateway refuses a
    # push with a series twice.
    merged: dict[tuple[str, tuple], float] = {}
    for name, values, value in out:
        key = (name, tuple(sorted(values.items())))
        merged[key] = min(merged[key], value) if key in merged else value
    return [(name, dict(values), value) for (name, values), value in sorted(merged.items())]


def drive_used_ratio(about: dict) -> float | None:
    """The part of the Drive quota in use (Drive, Gmail and Photos), from `rclone about`."""
    total = about.get("total")
    if not total:
        return None
    if "free" in about:
        return (total - about["free"]) / total
    return (about.get("used", 0) + about.get("trashed", 0) + about.get("other", 0)) / total


def main() -> None:
    cfg = Config.from_env()
    work = os.environ.get("WORK_DIR", "/tmp/rclone")
    os.makedirs(work, mode=0o700, exist_ok=True)
    config = os.path.join(work, "rclone.conf")
    # rclone writes a new access token back to its config, and the Secret is
    # read-only: it works on a copy in the pod's own scratch volume.
    shutil.copyfile(os.environ.get("DRIVE_CONFIG", "/drive/rclone.conf"), config)
    os.chmod(config, 0o600)
    rclone = Rclone(os.environ.get("RCLONE", "/tools/rclone"), config,
                    os.environ.get("STS_DIR", "/sts"), os.environ.get("AWS_REGION", "us-west-2"))
    now = datetime.datetime.now(UTC)
    errors: list[str] = []
    plans: list[Plan] = []
    for source in cfg.sources:
        plan = Plan(source["user_key"])
        try:
            listing = rclone.lsjson(source["remote"])
            plan.exports = group_exports(plan.user_key, source["remote"], listing)
            plan.waiting_bytes = sum(p.size for e in plan.exports.values() for p in e.parts)
            # pilot/ only while there is a pilot: from phase 3 the upload role
            # may not list it.
            for prefix in ("takeout", "pilot") if cfg.pilot else ("takeout",):
                items = rclone.lsjson(f"s3:{cfg.archive_bucket}/{prefix}/{plan.user_key}/", s3=True, recursive=True)
                plan.archive.update({f"{prefix}/{plan.user_key}/{i['Path']}": int(i["Size"]) for i in items})
            try:
                names = rclone.lsjson(f"s3:{cfg.inventory_bucket}/seed-records/{plan.user_key}/", s3=True)
                plan.records = {n["Name"][:-5] for n in names if n["Name"].endswith(".json")}
            except RcloneError as error:
                print(f"{plan.user_key}: the list of the done records failed, so each whole export"
                      f" gets its record again tonight: {error}")
            plan_source(cfg, plan, now, functools.partial(export_indexes, rclone, source["remote"]))
            print(f"{plan.user_key}: {len(plan.exports)} exports in Drive ({plan.waiting_bytes} bytes),"
                  f" {len(plan.archive)} zips in the bucket, {len(pending(plan))} to copy")
            plans.append(plan)
        except (RcloneError, RuntimeError, ValueError, KeyError) as error:
            errors.append(f"{plan.user_key}: {error}")
            print(f"{plan.user_key}: {type(error).__name__}: {error}", file=sys.stderr)
    errors += copy_night(cfg, rclone, plans)
    errors += write_records(cfg, rclone, plans, datetime.datetime.now(UTC))
    ratio = None
    try:
        ratio = drive_used_ratio(rclone.about(cfg.quota_remote))
    except (RcloneError, ValueError) as error:
        errors.append(f"about: {error}")
    push(cfg.pushgateway, JOB, samples(cfg, plans, ratio))
    if errors:
        sys.exit("failed: " + "; ".join(errors))
    # Its own group, pushed only by a run that ended well: a failed run leaves
    # the time of the last good one.
    push(cfg.pushgateway, f"{JOB}/result/success",
         [("photo_archive_seed_last_success", {}, int(time.time()))])
    print("the night ended well")


if __name__ == "__main__":
    main()
