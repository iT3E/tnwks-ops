"""The seed Job of the photo archive keeps the rules of its design.

kubernetes/apps/photo-archive/archive-seed: the exports of a Takeout folder,
the rule of a whole export, the routes of SEED_FROM and the pilot, the index
read by range reads, the count of items, the size rule, the clock, the
command line of rclone, the done record and the metrics. The zips here are
made in memory in the shape of the test export (one archive_browser part and
one album part, OBS-066 of design effort 0009), with no photo in them. rclone
and the Pushgateway are fakes: nothing reaches a network.
"""

import datetime
import importlib.util
import io
import json
import random
import re
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/photo-archive/archive-seed/app"
UTC = datetime.UTC
ZONE = "America/Los_Angeles"
STAMP = "20261130T101500Z"
LATER = "20270130T101500Z"


@pytest.fixture(scope="module")
def seed():
    spec = importlib.util.spec_from_file_location("photo_archive_seed", APP / "scripts/seed.py")
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look their module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    yield module
    del sys.modules[spec.name]


def documents(name):
    return [doc for doc in yaml.safe_load_all((APP / name).read_text()) if doc]


def make_zip(files, comment=b"", compression=zipfile.ZIP_DEFLATED):
    """A zip in memory: `files` maps a name to its content."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for name, data in files.items():
            z.writestr(name, data)
        z.comment = comment
    return buf.getvalue()


def blob(seed_value, size=64):
    return random.Random(seed_value).randbytes(size)


ALBUM = "Takeout/Google Photos/Album 1/"


def album_files(photos=5, motion=2, videos=1, duplicate_of=None):
    """An album part: photos with their JSON, motion photos (.MP.jpg and .MP), a video."""
    files = {}
    for i in range(photos):
        files[f"{ALBUM}IMG_{i:04d}.jpg"] = blob(f"photo{i}")
        files[f"{ALBUM}IMG_{i:04d}.jpg.supplemental-metadata.json"] = b"{}"
    for i in range(motion):
        files[f"{ALBUM}PXL_2026010{i}_120000000.MP.jpg"] = blob(f"motion-photo{i}")
        files[f"{ALBUM}PXL_2026010{i}_120000000.MP"] = blob(f"motion-video{i}")
        files[f"{ALBUM}PXL_2026010{i}_120000000.MP.jpg.supplemental-metadata.json"] = b"{}"
    for i in range(videos):
        files[f"{ALBUM}VID_{i:04d}.mp4"] = blob(f"video{i}")
        files[f"{ALBUM}VID_{i:04d}.mp4.supplemental-metadata.json"] = b"{}"
    files[f"{ALBUM}metadata.json"] = b"{}"
    return files


def browser_zip():
    return make_zip({"Takeout/archive_browser.html": b"<html></html>"})


def listing(names_sizes, modtime="2026-11-30T10:40:00.123456789Z"):
    return [{"Path": n, "Name": n, "Size": s, "ModTime": modtime, "IsDir": False} for n, s in names_sizes]


NOW = datetime.datetime(2026, 12, 2, 8, 0, tzinfo=UTC)


# The parts of an export ------------------------------------------------------


def test_the_names_of_the_parts_are_read_with_their_series(seed):
    assert seed.parse_name(f"takeout-{STAMP}-001.zip") == (STAMP, "", 1)
    assert seed.parse_name(f"takeout-{STAMP}-1-001.zip") == (STAMP, "1", 1)
    assert seed.parse_name(f"takeout-{STAMP}-2-014.zip") == (STAMP, "2", 14)
    assert seed.parse_name(f"takeout-{STAMP}-1-001.tgz") is None
    assert seed.parse_name("archive_browser.html") is None
    assert seed.parse_name(f"Copy of takeout-{STAMP}-001.zip") is None


def test_parts_are_grouped_by_timestamp(seed):
    exports = seed.group_exports("adult1", "archive-drive:Takeout", listing([
        (f"takeout-{STAMP}-001.zip", 58000), (f"takeout-{STAMP}-1-001.zip", 1290000000),
        (f"takeout-{LATER}-001.zip", 10), ("notes.txt", 5),
    ]))
    assert sorted(exports) == [STAMP, LATER]
    assert [p.name for p in exports[STAMP].ordered()] == [f"takeout-{STAMP}-001.zip", f"takeout-{STAMP}-1-001.zip"]
    assert exports[STAMP].size == 1290058000
    assert exports[STAMP].date == "2026-11-30"


def export_of(seed, parts, modtime="2026-11-30T10:40:00Z", stamp=STAMP):
    return seed.group_exports("adult1", "archive-drive:Takeout",
                              listing([(f"takeout-{stamp}-{p}.zip", 100) for p in parts], modtime))[stamp]


QUIET = datetime.timedelta(hours=24)


def test_an_export_is_whole_when_each_series_runs_from_001_with_no_gap(seed):
    assert seed.whole(export_of(seed, ["001", "1-001", "1-002", "1-003"]), NOW, QUIET) == (True, "")
    ok, why = seed.whole(export_of(seed, ["001", "1-001", "1-003"]), NOW, QUIET)
    assert not ok and "1-NNN" in why
    ok, why = seed.whole(export_of(seed, ["001", "1-002"]), NOW, QUIET)
    assert not ok and "1-NNN" in why
    ok, why = seed.whole(export_of(seed, ["002", "1-001"]), NOW, QUIET)
    assert not ok and "series NNN" in why
    # A second series of its own.
    assert seed.whole(export_of(seed, ["001", "1-001", "2-001", "2-002"]), NOW, QUIET)[0]


def test_an_export_is_whole_only_after_a_day_with_no_new_part(seed):
    fresh = export_of(seed, ["001", "1-001"], modtime="2026-12-01T09:00:00Z")
    ok, why = seed.whole(fresh, NOW, QUIET)
    assert not ok and "newest part" in why
    assert seed.whole(fresh, NOW + datetime.timedelta(hours=1), QUIET)[0]


def test_two_files_of_one_name_are_not_a_whole_export(seed):
    exports = seed.group_exports("adult1", "r:", listing([(f"takeout-{STAMP}-001.zip", 1)] * 2, "2026-11-01T00:00:00Z"))
    assert seed.whole(exports[STAMP], NOW, QUIET) == (False, "two files of one name")


def test_seed_from_and_the_pilot_route_each_export(seed):
    seed_from, pilot = "20261210T000000Z", "20261130T101500Z"
    assert seed.route(pilot, seed_from, pilot) == "pilot"
    assert seed.route("20261201T000000Z", seed_from, pilot) is None  # older than SEED_FROM
    assert seed.route("20261210T000000Z", seed_from, pilot) == "takeout"  # at SEED_FROM
    assert seed.route("20270210T000000Z", seed_from, pilot) == "takeout"
    assert seed.route("20270210T000000Z", "", pilot) is None  # no seed yet: the pilot only
    assert seed.route(pilot, "", "") is None
    assert seed.archive_key("pilot", "adult1", pilot, "x.zip") == "pilot/adult1/2026-11-30/x.zip"
    assert seed.archive_key("takeout", "adult2", "20261210T000000Z") == "takeout/adult2/2026-12-10/"


# The index read ------------------------------------------------------------------


class Remote:
    """A file behind `fetch(offset, count)`, which counts each fetch."""

    def __init__(self, data):
        self.data = data
        self.calls = []

    def __call__(self, offset, count):
        self.calls.append((offset, count))
        return self.data[offset:offset + count]


def test_the_index_comes_from_the_end_and_the_central_directory_only(seed):
    # Stored members of 256 KiB each: their bytes are far from the end.
    files = {f"{ALBUM}IMG_{i:04d}.jpg": blob(i, 256 * 1024) for i in range(8)}
    data = make_zip(files, compression=zipfile.ZIP_STORED)
    remote = Remote(data)
    entries = seed.read_index(remote, len(data))
    assert {e.name for e in entries} == set(files)
    assert {(e.crc, e.size) for e in entries} == {(zlib.crc32(d), len(d)) for d in files.values()}
    # One fetch: the last 64 KiB hold the end records and the central directory.
    assert len(remote.calls) == 1
    assert sum(c for _, c in remote.calls) <= seed.TAIL_BYTES
    first_member_end = 30 + len(f"{ALBUM}IMG_0000.jpg") + 256 * 1024
    assert all(offset > first_member_end for offset, _ in remote.calls)


def test_a_large_central_directory_and_zip64_take_one_more_read(seed):
    # More than 65535 entries: the zip has the ZIP64 end records.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for i in range(65600):
            z.writestr(f"Takeout/Google Photos/Photos from 2020/IMG_{i:05d}.jpg", b"")
    data = buf.getvalue()
    remote = Remote(data)
    entries = seed.read_index(remote, len(data))
    assert len(entries) == 65600
    assert len(remote.calls) == 2
    # The central directory and the tail, and no member data (each is empty).
    assert sum(c for _, c in remote.calls) <= len(data)


def test_a_comment_at_the_end_is_inside_the_first_read(seed):
    data = make_zip({"Takeout/archive_browser.html": b"x"}, comment=b"c" * 5000)
    remote = Remote(data)
    assert [e.name for e in seed.read_index(remote, len(data))] == ["Takeout/archive_browser.html"]
    assert len(remote.calls) == 1


def test_a_short_range_read_is_an_error(seed):
    data = browser_zip()
    with pytest.raises(seed.RcloneError):
        seed.read_index(lambda o, c: data[o:o + c - 1], len(data))


def test_a_file_that_is_not_a_zip_is_a_bad_zip(seed):
    data = blob("not a zip", 4096)
    with pytest.raises(zipfile.BadZipFile):
        seed.read_index(Remote(data), len(data))


def indexes_of(seed, zips):
    return {name: seed.read_index(Remote(data), len(data)) for name, data in zips.items()}


# The count ----------------------------------------------------------------------


def test_the_count_of_the_test_export(seed):
    zips = {f"takeout-{STAMP}-001.zip": browser_zip(),
            f"takeout-{STAMP}-1-001.zip": make_zip(album_files(photos=5, motion=2, videos=1))}
    counts = seed.count(indexes_of(seed, zips))
    # 5 photos, 2 motion photos and their 2 .MP videos, 1 video: 10 media
    # files, and 8 items (each .MP counts with its photo). No JSON counts.
    assert counts == {"media_files": 10, "unique_media": 10, "motion_videos": 2, "items": 8}


def test_a_photo_in_two_folders_and_two_zips_counts_once(seed):
    year = "Takeout/Google Photos/Photos from 2026/"
    album = album_files(photos=3, motion=1, videos=0)
    copy = {name.replace(ALBUM, year): data for name, data in album.items()}
    zips = {f"takeout-{STAMP}-1-001.zip": make_zip(album), f"takeout-{STAMP}-1-002.zip": make_zip(copy)}
    counts = seed.count(indexes_of(seed, zips))
    assert counts == {"media_files": 10, "unique_media": 5, "motion_videos": 1, "items": 4}


def test_an_mp_file_pairs_with_its_photo_in_any_case_and_form(seed):
    names = {"a/pxl_1.mp.jpg", "a/img_2.heic", "b/img_3.jpg"}
    assert seed.motion_partner("a/PXL_1.MP", names)
    assert seed.motion_partner("a/IMG_2.MP", names)
    assert not seed.motion_partner("a/IMG_3.MP", names)  # its photo is in another folder
    assert not seed.motion_partner("a/PXL_1.MP.jpg", names)  # not an .MP file
    # An .MP with no photo is an item of its own.
    zips = {"z.zip": make_zip({f"{ALBUM}LONE.MP": blob("lone")})}
    assert seed.count(indexes_of(seed, zips))["items"] == 1


def test_media_files_are_known_by_extension(seed):
    for name in ("a.JPG", "a.jpeg", "a.HEIC", "a.mp4", "a.MOV", "a.MP", "a.png", "a.gif", "a.dng"):
        assert seed.is_media(name), name
    for name in ("a.json", "metadata.json", "archive_browser.html", "a.jpg.supplemental-metadata.json", "noext"):
        assert not seed.is_media(name), name


def test_an_export_with_no_photos_folder_is_not_a_photos_export(seed):
    photos = indexes_of(seed, {"a": browser_zip(), "b": make_zip(album_files())})
    mail = indexes_of(seed, {"a": browser_zip(), "b": make_zip({"Takeout/Mail/All mail.mbox": b"x"})})
    assert seed.has_photos(photos, "Takeout/Google Photos/")
    assert not seed.has_photos(mail, "Takeout/Google Photos/")


# A night ------------------------------------------------------------------------


def config(seed, **changes):
    env = {
        "SOURCES": json.dumps([{"user_key": "adult1", "remote": "archive-drive:Takeout"},
                               {"user_key": "adult2", "remote": "archive-drive,shared_with_me:Takeout"}]),
        "ARCHIVE_BUCKET": "archive-bucket",
        "INVENTORY_BUCKET": "inventory-bucket",
        "SEED_FROM": "20261210T000000Z",
        "PILOT_EXPORT": STAMP,
        "TIMEZONE": ZONE,
        "PUSHGATEWAY_URL": "http://pushgateway.test:9091",
    }
    env.update(changes)
    return seed.Config.from_env(env)


class Drive:
    """The Takeout folders of the sources, as zip bytes, and a reader of their indexes."""

    def __init__(self, seed):
        self.seed = seed
        self.files = {}
        self.reads = []

    def add(self, stamp, parts, modtime="2026-11-30T10:40:00Z"):
        for part, data in parts.items():
            self.files[f"takeout-{stamp}-{part}.zip"] = (data, modtime)

    def listing(self):
        return [{"Path": n, "Name": n, "Size": len(d), "ModTime": m, "IsDir": False}
                for n, (d, m) in sorted(self.files.items())]

    def read(self, export):
        self.reads.append(export.stamp)
        return {p.name: self.seed.read_index(Remote(self.files[p.name][0]), p.size) for p in export.ordered()}


def planned(seed, cfg, drive, archive=None, records=None, user="adult1"):
    plan = seed.Plan(user)
    plan.exports = seed.group_exports(user, "archive-drive:Takeout", drive.listing())
    plan.archive = dict(archive or {})
    plan.records = records
    seed.plan_source(cfg, plan, NOW, drive.read)
    return plan


def test_the_pilot_goes_under_pilot_and_older_exports_stay(seed):
    cfg = config(seed)
    drive = Drive(seed)
    drive.add(STAMP, {"001": browser_zip(), "1-001": make_zip(album_files())})
    drive.add("20261001T000000Z", {"001": browser_zip(), "1-001": make_zip(album_files())})
    plan = planned(seed, cfg, drive, records=set())
    assert plan.admitted == [STAMP]
    assert plan.prefixes == {STAMP: "pilot"}
    assert drive.reads == [STAMP]  # the older export's index is not read
    assert [seed.archive_key(prefix, "adult1", e.stamp, p.name) for e, prefix, p in seed.pending(plan)] == [
        f"pilot/adult1/2026-11-30/takeout-{STAMP}-001.zip", f"pilot/adult1/2026-11-30/takeout-{STAMP}-1-001.zip"]


def test_an_export_that_is_not_whole_waits(seed):
    cfg = config(seed)
    drive = Drive(seed)
    drive.add(STAMP, {"001": browser_zip(), "1-002": make_zip(album_files())})
    plan = planned(seed, cfg, drive, records=set())
    assert plan.admitted == [] and drive.reads == [] and plan.whole == {STAMP: False}


def test_a_takeout_that_is_not_photos_is_skipped_with_its_reason(seed):
    cfg = config(seed)
    drive = Drive(seed)
    drive.add("20261210T000000Z", {"001": browser_zip(), "1-001": make_zip({"Takeout/Drive/a.txt": b"a"})})
    plan = planned(seed, cfg, drive, records=set())
    assert plan.admitted == [] and plan.skipped == {"20261210T000000Z": "not_photos"}
    names = {(name, tuple(sorted(labels.items()))) for name, labels, _ in seed.samples(cfg, [plan], None)}
    assert ("photo_archive_seed_skipped_exports",
            (("export", "2026-12-10"), ("reason", "not_photos"), ("user_key", "adult1"))) in names


def test_a_later_export_of_more_than_half_the_seed_waits_for_the_owner(seed):
    cfg = config(seed)
    seed_stamp, small, full = "20261210T000000Z", "20270210T000000Z", "20270410T000000Z"
    big = make_zip(album_files(photos=40))
    drive = Drive(seed)
    drive.add(small, {"1-001": make_zip(album_files(photos=1, motion=0, videos=0))})
    drive.add(full, {"1-001": big}, modtime="2026-11-30T00:00:00Z")
    # The seed export is in the bucket and gone from Drive.
    archive = {f"takeout/adult1/2026-12-10/takeout-{seed_stamp}-1-001.zip": len(big) + 100}
    plan = planned(seed, cfg, drive, archive=archive, records={"2026-12-10"})
    assert plan.admitted == [small]
    assert plan.skipped == {full: "size"}
    assert seed.too_large(51, 100, 0.5) and not seed.too_large(50, 100, 0.5)
    assert not seed.too_large(10**12, 0, 0.5)


def test_the_seed_itself_is_never_too_large(seed):
    cfg = config(seed)
    drive = Drive(seed)
    drive.add("20261210T000000Z", {"001": browser_zip(), "1-001": make_zip(album_files(photos=30))})
    drive.add("20270210T000000Z", {"1-001": make_zip(album_files(photos=1))})
    plan = planned(seed, cfg, drive, records=set())
    assert plan.admitted == ["20261210T000000Z", "20270210T000000Z"] and plan.skipped == {}


def test_an_export_in_the_bucket_with_its_record_is_not_read_again(seed):
    cfg = config(seed)
    drive = Drive(seed)
    drive.add(STAMP, {"001": browser_zip(), "1-001": make_zip(album_files())})
    archive = {f"pilot/adult1/2026-11-30/{n}": len(d) for n, (d, _) in drive.files.items()}
    plan = planned(seed, cfg, drive, archive=archive, records={"2026-11-30"})
    assert drive.reads == [] and plan.admitted == [] and seed.pending(plan) == []
    assert seed.done_exports(plan) == {("pilot", STAMP): True}


# The clock ---------------------------------------------------------------------


def local(hour, minute=0, day=2):
    import zoneinfo
    return datetime.datetime(2026, 12, day, hour, minute, tzinfo=zoneinfo.ZoneInfo(ZONE))


def test_the_window_is_the_night(seed):
    start, end = seed.clock("23:00"), seed.clock("07:00")
    assert seed.in_window(local(23, 0), start, end)
    assert seed.in_window(local(2, 30), start, end)
    assert not seed.in_window(local(7, 0), start, end)
    assert not seed.in_window(local(12, 0), start, end)
    assert seed.window_end(local(23, 0), end) == local(7, 0, day=3)
    assert seed.window_end(local(1, 0), end) == local(7, 0, day=2)


def test_a_zip_starts_only_when_it_ends_by_seven_with_the_margin(seed):
    deadline = local(7, 0)
    gib4 = 4 * 1024**3
    cap = 1190 * 1024.0
    # 4 GiB at the cap is about 3524 s, 4229 s with 20 %.
    ok, ends = seed.can_start(local(5, 45), gib4, cap, deadline, 1.2)
    assert ok and ends <= deadline
    ok, ends = seed.can_start(local(6, 0), gib4, cap, deadline, 1.2)
    assert not ok and ends > deadline
    # Without the margin the same zip would fit.
    assert seed.can_start(local(6, 0), gib4, cap, deadline, 1.0)[0]


class Runner:
    """A fake subprocess.run for rclone: each copy takes `seconds` on a fake clock."""

    def __init__(self, clock, seconds, fail_on=None):
        self.clock = clock
        self.seconds = seconds
        self.fail_on = fail_on
        self.calls = []

    def __call__(self, args, env, **kwargs):
        self.calls.append((args, env))
        name = args[args.index("--include") + 1][1:] if "--include" in args else ""
        self.clock.advance(self.seconds.pop(0) if self.seconds else 1)
        code = 1 if self.fail_on and name == self.fail_on else 0
        return subprocess.CompletedProcess(args, code, b"", b"an error\n")


class Clock:
    def __init__(self, start):
        self.now = start
        self.t = 0.0

    def advance(self, seconds):
        self.now += datetime.timedelta(seconds=seconds)
        self.t += seconds


def sts(tmp_path, value="a-value"):
    d = tmp_path / "sts"
    d.mkdir()
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        (d / key).write_text(f"{value}-{key}" if value != "pending" else "pending")
    (d / "AWS_REGION").write_text("us-west-2")
    return d


def night_plan(seed, sizes):
    plan = seed.Plan("adult1")
    parts = {f"1-{i:03d}": size for i, size in enumerate(sizes, 1)}
    plan.exports = seed.group_exports("adult1", "archive-drive:Takeout", listing(
        [(f"takeout-20261210T000000Z-{p}.zip", s) for p, s in parts.items()], "2026-11-01T00:00:00Z"))
    plan.prefixes = {"20261210T000000Z": "takeout"}
    plan.whole = {"20261210T000000Z": True}
    plan.admitted = ["20261210T000000Z"]
    return plan


def test_the_first_zip_uses_the_cap_and_the_next_the_rate_of_the_one_before(seed, tmp_path):
    cfg = config(seed)
    gib4 = 4 * 1024**3
    plan = night_plan(seed, [gib4] * 10)
    clock = Clock(local(23, 0, day=1))
    # Each zip takes 3000 s, faster than the cap, so the rate stays at the cap.
    runner = Runner(clock, [3000] * 10)
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    errors = seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t)
    assert errors == []
    copied = len(runner.calls)
    # 23:00 + n x 3000 s, and the next needs 4229 s (the cap with the margin) by 07:00.
    assert copied == 9
    assert plan.uploaded_files == 9 and plan.uploaded_bytes == 9 * gib4
    assert len(seed.pending(plan)) == 1


def test_a_slow_first_zip_stops_the_night_early(seed, tmp_path):
    cfg = config(seed)
    gib4 = 4 * 1024**3
    plan = night_plan(seed, [gib4] * 4)
    clock = Clock(local(1, 0, day=2))
    runner = Runner(clock, [5 * 3600])  # 5 hours for the first zip
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    assert seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t) == []
    assert len(runner.calls) == 1


def test_a_tiny_first_zip_does_not_set_the_rate(seed, tmp_path, capsys):
    # The first night (2026-12-01): a zip of 58 KB took the floor of 1 s, and
    # its 57 KiB/s refused the zip of 1.29 GB that fits at the cap.
    cfg = config(seed)
    plan = night_plan(seed, [58014, 1292920876])
    clock = Clock(local(23, 0, day=1))
    runner = Runner(clock, [0.4, 1086])
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    assert seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t) == []
    assert len(runner.calls) == 2
    assert plan.uploaded_files == 2 and seed.pending(plan) == []
    out = capsys.readouterr().out
    assert "58014 bytes in 1 s (57 KiB/s, too small to measure; the rate stays 1190 KiB/s)" in out
    assert "1292920876 bytes in 1086 s (1163 KiB/s)" in out
    assert "stopped" not in out


def test_a_long_slow_copy_lowers_the_rate_and_stops_the_next_zip(seed, tmp_path, capsys):
    cfg = config(seed)
    gib = 1024**3
    plan = night_plan(seed, [gib, 2 * gib])
    clock = Clock(local(23, 0, day=1))
    # 1 GiB in 3 hours (97 KiB/s): large enough to measure. At that rate the
    # 2 GiB zip needs 7.2 hours with the margin, and 02:00 + 7.2 h is after
    # 07:00; at the cap it would fit.
    runner = Runner(clock, [3 * 3600])
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    assert seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t) == []
    assert len(runner.calls) == 1
    assert seed.can_start(local(2, 0), 2 * gib, 1190 * 1024.0, local(7, 0), 1.2)[0]
    out = capsys.readouterr().out
    assert f"{gib} bytes in 10800 s (97 KiB/s)" in out
    assert "stopped: takeout-20261210T000000Z-1-002.zip" in out


def test_a_measured_rate_is_never_more_than_the_cap(seed, tmp_path):
    cfg = config(seed)
    gib4 = 4 * 1024**3
    plan = night_plan(seed, [gib4, gib4])
    clock = Clock(local(5, 35))
    # 4 GiB in 1000 s is faster than the cap. The next zip starts at 05:51:40:
    # at that rate it would end at 06:11, at the cap with the margin at 07:02.
    runner = Runner(clock, [1000])
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    assert seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t) == []
    assert len(runner.calls) == 1
    assert len(seed.pending(plan)) == 1


def test_no_copy_starts_in_the_day(seed, tmp_path):
    cfg = config(seed)
    plan = night_plan(seed, [10])
    clock = Clock(local(12, 0))
    runner = Runner(clock, [])
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    assert seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t) == []
    assert runner.calls == []


def test_a_failed_zip_stops_the_night_and_fails_the_run(seed, tmp_path):
    cfg = config(seed)
    plan = night_plan(seed, [10, 10, 10])
    clock = Clock(local(23, 30, day=1))
    runner = Runner(clock, [], fail_on="takeout-20261210T000000Z-1-002.zip")
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    errors = seed.copy_night(cfg, rclone, [plan], clock_now=lambda: clock.now, monotonic=lambda: clock.t)
    assert len(errors) == 1 and "1-002" in errors[0]
    assert len(runner.calls) == 2 and plan.uploaded_files == 1


# rclone -------------------------------------------------------------------------


DESIGN_FLAGS = ["--bwlimit", "1190k", "--s3-chunk-size", "512M", "--s3-upload-concurrency", "1",
                "--s3-storage-class", "DEEP_ARCHIVE", "--size-only", "--immutable", "--s3-no-head",
                "--s3-no-check-bucket", "--multi-thread-streams", "0"]


def test_the_copy_of_a_zip_has_the_flags_of_the_design(seed):
    args = seed.copy_args("archive-drive,shared_with_me:Takeout", "archive-bucket", "takeout/adult2/2026-12-10/",
                          "takeout-20261210T000000Z-1-001.zip", 1190)
    assert args[:5] == ["copy", "archive-drive,shared_with_me:Takeout", "s3:archive-bucket/takeout/adult2/2026-12-10/",
                        "--include", "/takeout-20261210T000000Z-1-001.zip"]
    text = " ".join(args)
    for flag, value in zip(DESIGN_FLAGS, DESIGN_FLAGS[1:] + ["--"]):
        if flag.startswith("--"):
            assert (f"{flag} {value}" if not value.startswith("--") else flag) in text, flag
    # One try of the whole zip, so a retry can't run past the window.
    assert "--retries 1" in text
    # Never copyto (a HEAD of the key) and never a key without its folder.
    assert "copyto" not in args and args[2].endswith("/")


def test_the_copy_of_a_large_zip_does_not_read_the_object_back(seed):
    # A multi-thread copy (rclone's default above 256 MiB) reads the new
    # object back with a HEAD whatever --s3-no-head says, and the upload role
    # can not: the 1.29 GB zip of the first night failed on its 403. Streams of
    # 0 (or 1) turn it off, and the S3 backend's own multipart upload does no
    # HEAD with --s3-no-head.
    args = seed.copy_args("archive-drive:Takeout", "b", "takeout/adult1/2026-12-10/", "x.zip", 1190)
    streams = args.index("--multi-thread-streams")
    assert int(args[streams + 1]) <= 1
    assert "--s3-no-head" in args
    assert not any(a.startswith("--multi-thread-cutoff") for a in args)


def test_the_session_goes_to_rclone_in_its_environment_and_never_its_arguments(seed, tmp_path):
    clock = Clock(local(23, 30, day=1))
    runner = Runner(clock, [])
    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", runner)
    rclone.run(seed.copy_args("archive-drive:Takeout", "b", "takeout/adult1/2026-12-10/", "x.zip", 1190), s3=True)
    rclone.run(["lsjson", "archive-drive:Takeout"])
    (args, env), (_, drive_env) = runner.calls
    assert args[0] == "/tools/rclone"
    assert env["AWS_SESSION_TOKEN"] == "a-value-AWS_SESSION_TOKEN"
    assert env["RCLONE_CONFIG_S3_TYPE"] == "s3" and env["RCLONE_CONFIG_S3_ENV_AUTH"] == "true"
    assert env["RCLONE_CONFIG_S3_PROVIDER"] == "AWS" and env["RCLONE_CONFIG_S3_REGION"] == "us-west-2"
    assert env["RCLONE_CONFIG_S3_FORCE_PATH_STYLE"] == "false"
    assert env["RCLONE_CONFIG"] == str(tmp_path / "rclone.conf")
    assert not any("a-value" in a for a in args)
    # A command of Drive only gets no AWS session.
    assert not any(k.startswith("AWS_") for k in drive_env)


def test_a_placeholder_session_is_refused(seed, tmp_path):
    with pytest.raises(RuntimeError, match="placeholder"):
        seed.s3_env(str(sts(tmp_path, "pending")), "us-west-2")


def test_an_s3_listing_reads_no_modtime(seed, tmp_path):
    runner_out = []

    def run(args, env, **kwargs):
        runner_out.append(args)
        return subprocess.CompletedProcess(args, 3, b"", b"directory not found")

    rclone = seed.Rclone("/tools/rclone", str(tmp_path / "rclone.conf"), str(sts(tmp_path)), "us-west-2", run)
    assert rclone.lsjson("s3:b/takeout/adult1/", s3=True, recursive=True) == []
    assert "--no-modtime" in runner_out[0] and "-R" in runner_out[0]


# The record and the metrics -------------------------------------------------------


def test_the_done_record_has_the_counts_and_no_name_of_a_photo(seed):
    drive = Drive(seed)
    drive.add(STAMP, {"001": browser_zip(), "1-001": make_zip(album_files(photos=5, motion=2, videos=1))})
    export = seed.group_exports("adult1", "archive-drive:Takeout", drive.listing())[STAMP]
    body = seed.record(export, "pilot", drive.read(export), NOW)
    assert body["prefix"] == "pilot/adult1/2026-11-30/"
    assert body["export"] == STAMP and body["export_date"] == "2026-11-30"
    assert body["zips"] == 2 and body["bytes"] == export.size
    assert body["series"]["NNN"]["zips"] == 1 and body["series"]["NNN"]["media_files"] == 0
    assert body["series"]["1-NNN"]["media_files"] == 10
    assert (body["items"], body["unique_media"], body["media_files"]) == (8, 10, 10)
    assert "IMG_" not in json.dumps(body) and "Album" not in json.dumps(body)


def test_the_metrics_name_the_contract(seed):
    cfg = config(seed)
    drive = Drive(seed)
    drive.add(STAMP, {"001": browser_zip(), "1-001": make_zip(album_files())})
    archive = {f"pilot/adult1/2026-11-30/{n}": len(d) for n, (d, _) in drive.files.items()}
    archive["takeout/adult1/2026-12-10/takeout-20261210T000000Z-1-001.zip"] = 5
    plan = planned(seed, cfg, drive, archive=archive, records={"2026-11-30", "2026-12-10"})
    plan.waiting_bytes = 123
    text = seed.exposition(seed.samples(cfg, [plan], 0.42))
    assert 'photo_archive_export_done{export="2026-11-30",prefix="pilot",user_key="adult1"} 1' in text
    assert 'photo_archive_export_done{export="2026-12-10",prefix="takeout",user_key="adult1"} 1' in text
    seconds = int(datetime.datetime(2026, 12, 10, tzinfo=UTC).timestamp())
    assert f'photo_archive_newest_export_seconds{{user_key="adult1"}} {seconds}' in text
    assert 'photo_archive_drive_waiting_bytes{user_key="adult1"} 123' in text
    # The export in Drive, by its date: the notice joins it with photo_archive_export_done.
    size = sum(len(d) for d, _ in drive.files.values())
    assert f'photo_archive_drive_export_bytes{{export="2026-11-30",user_key="adult1"}} {size}' in text
    assert 'photo_archive_drive_export_bytes{export="2026-12-10"' not in text
    assert "photo_archive_drive_used_ratio 0.42" in text
    assert 'photo_archive_seed_uploaded_bytes{user_key="adult1"} 0' in text
    assert "# TYPE photo_archive_export_done gauge" in text
    assert "last_success" not in text


def test_the_used_ratio_of_the_drive_counts_gmail_and_photos(seed):
    assert seed.drive_used_ratio({"total": 100, "used": 10, "other": 50, "free": 30, "trashed": 10}) == 0.7
    assert seed.drive_used_ratio({"total": 100, "used": 10, "other": 50, "trashed": 10}) == 0.7
    assert seed.drive_used_ratio({"used": 10}) is None


def test_a_push_replaces_the_group(seed):
    sent = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b""

    def opener(req, timeout):
        sent.append(req)
        return Response()

    seed.push("http://pushgateway.test:9091/", "photo-archive-seed/result/success",
              [("photo_archive_seed_last_success", {}, 1700000000)], opener=opener)
    (req,) = sent
    assert req.method == "PUT"
    assert req.full_url == "http://pushgateway.test:9091/metrics/job/photo-archive-seed/result/success"
    assert req.data == b"# TYPE photo_archive_seed_last_success gauge\nphoto_archive_seed_last_success 1700000000\n"


# The whole run, against fakes ---------------------------------------------------------


class World:
    """Drive folders, two buckets, and rclone's commands over them, for main()."""

    def __init__(self, seed, clock):
        self.seed = seed
        self.clock = clock
        self.drive = {"archive-drive:Takeout": {}, "archive-drive,shared_with_me:Takeout": {}}
        self.s3 = {}
        self.commands = []

    def __call__(self, args, env, input=None, **kwargs):
        cmd = args[1]
        self.commands.append(args[1:])
        out = b""
        if cmd == "lsjson":
            remote = args[-1]
            if remote.startswith("s3:"):
                path = remote[3:]
                items = [{"Path": k[len(path):], "Name": k.rsplit("/", 1)[-1], "Size": len(v), "IsDir": False}
                         for k, v in self.s3.items() if k.startswith(path)]
                if "-R" not in args:
                    items = [i for i in items if "/" not in i["Path"]]
                out = json.dumps(items).encode()
            else:
                out = json.dumps([{"Path": n, "Name": n, "Size": len(d), "ModTime": m, "IsDir": False}
                                  for n, (d, m) in self.drive[remote].items()]).encode()
        elif cmd == "cat":
            offset, count, path = int(args[3]), int(args[5]), args[6]
            remote, name = path.rsplit("/", 1)
            out = self.drive[remote][name][0][offset:offset + count]
        elif cmd == "copy":
            remote, dest, name = args[2], args[3][3:], args[5][1:]
            assert env["AWS_SESSION_TOKEN"]
            self.s3[dest + name] = self.drive[remote][name][0]
            self.clock.advance(60)
        elif cmd == "rcat":
            self.s3[args[2][3:]] = input
        elif cmd == "about":
            out = json.dumps({"total": 1000, "used": 100, "other": 300, "trashed": 0, "free": 600}).encode()
        return subprocess.CompletedProcess(args, 0, out, b"")


def test_a_night_copies_the_pilot_writes_its_record_and_pushes(seed, tmp_path, monkeypatch, capsys):
    clock = Clock(local(23, 0, day=1))
    world = World(seed, clock)
    zips = {"001": browser_zip(), "1-001": make_zip(album_files())}
    for part, data in zips.items():
        world.drive["archive-drive:Takeout"][f"takeout-{STAMP}-{part}.zip"] = (data, "2026-11-30T10:40:00Z")
    (tmp_path / "drive.conf").write_text("[archive-drive]\ntype = drive\n")
    env = {
        "SOURCES": json.dumps([{"user_key": "adult1", "remote": "archive-drive:Takeout"},
                               {"user_key": "adult2", "remote": "archive-drive,shared_with_me:Takeout"}]),
        "ARCHIVE_BUCKET": "archive-bucket", "INVENTORY_BUCKET": "inventory-bucket",
        "SEED_FROM": "", "PILOT_EXPORT": STAMP, "TIMEZONE": ZONE,
        "PUSHGATEWAY_URL": "http://pushgateway.test:9091", "STS_DIR": str(sts(tmp_path)),
        "DRIVE_CONFIG": str(tmp_path / "drive.conf"), "WORK_DIR": str(tmp_path / "work"), "RCLONE": "/tools/rclone",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    pushes = []
    monkeypatch.setattr(seed.subprocess, "run", world)
    monkeypatch.setattr(seed, "push", lambda url, group, samples, opener=None: pushes.append((group, samples)))
    monkeypatch.setattr(seed.datetime, "datetime", type("D", (datetime.datetime,), {
        "now": classmethod(lambda cls, tz=None: clock.now.astimezone(tz) if tz else clock.now)}))
    seed.main()
    assert set(world.s3) == {
        f"archive-bucket/pilot/adult1/2026-11-30/takeout-{STAMP}-001.zip",
        f"archive-bucket/pilot/adult1/2026-11-30/takeout-{STAMP}-1-001.zip",
        "inventory-bucket/seed-records/adult1/2026-11-30.json",
    }
    body = json.loads(world.s3["inventory-bucket/seed-records/adult1/2026-11-30.json"])
    assert body["items"] == 8 and body["prefix"] == "pilot/adult1/2026-11-30/"
    groups = [g for g, _ in pushes]
    assert groups == ["photo-archive-seed", "photo-archive-seed/result/success"]
    state = {(n, tuple(sorted(lab.items()))): v for n, lab, v in pushes[0][1]}
    assert state[("photo_archive_export_done", (("export", "2026-11-30"), ("prefix", "pilot"),
                                                 ("user_key", "adult1")))] == 1
    assert state[("photo_archive_seed_uploaded_files", (("user_key", "adult1"),))] == 2
    assert state[("photo_archive_drive_used_ratio", ())] == 0.4
    # The range reads of the index read only the tails, and no copy reads a
    # zip from the bucket.
    assert all(c[0] != "copyto" for c in world.commands)
    out = capsys.readouterr().out
    assert "a-value" not in out


# The manifests -----------------------------------------------------------------------


def test_the_cronjob_keeps_the_schedule_and_the_limits_of_the_design():
    (cronjob,) = documents("cronjob.yaml")
    spec = cronjob["spec"]
    assert spec["schedule"] == "0 23 * * *" and spec["timeZone"] == "${TIMEZONE}"
    assert spec["startingDeadlineSeconds"] == 1800 and spec["concurrencyPolicy"] == "Forbid"
    job = spec["jobTemplate"]["spec"]
    assert job["activeDeadlineSeconds"] == 30600
    pod = job["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    (container,) = pod["containers"]
    assert container["resources"] == {"requests": {"cpu": "100m", "memory": "640Mi"},
                                      "limits": {"cpu": "1", "memory": "1Gi"}}
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    for c in pod["containers"] + pod["initContainers"]:
        assert "@sha256:" in c["image"], c["name"]
        assert c["securityContext"]["capabilities"]["drop"] == ["ALL"]
    volumes = {v["name"]: v for v in pod["volumes"]}
    assert volumes["sts"]["secret"]["secretName"] == "photo-archive-upload-sts"
    assert volumes["drive"]["secret"]["secretName"] == "photo-archive-drive"
    env = {e["name"]: e.get("value") for e in container["env"]}
    sources = json.loads(env["SOURCES"])
    # The account of the token first; the other account, once its folder is
    # shared, through "Shared with me". Neutral keys only.
    assert sources[0] == {"user_key": "adult1", "remote": "archive-drive:Takeout"}
    assert all(re.fullmatch(r"adult[0-9]+", s["user_key"]) for s in sources)
    assert len({s["user_key"] for s in sources}) == len(sources)
    assert all(s["remote"] == "archive-drive,shared_with_me:Takeout" for s in sources[1:])
    assert env["BWLIMIT_KIB"] == "1190" and env["RATE_MARGIN"] == "1.2"
    assert env["WINDOW_END"] == "07:00" and env["QUIET_HOURS"] == "24" and env["SIZE_RATIO"] == "0.5"
    # Since phase 3 (M3) the upload role may not write pilot/: no pilot export.
    assert env["PILOT_EXPORT"] == ""


def test_the_network_policy_names_the_hosts_of_the_design_and_nothing_else():
    (policy,) = documents("networkpolicy.yaml")
    names, patterns, endpoints = set(), set(), []
    for rule in policy["spec"]["egress"]:
        for fqdn in rule.get("toFQDNs", []):
            names.add(fqdn.get("matchName")) if "matchName" in fqdn else patterns.add(fqdn["matchPattern"])
        endpoints += rule.get("toEndpoints", [])
        assert "toEntities" not in rule and "toCIDR" not in rule and "toCIDRSet" not in rule
    assert names == {"www.googleapis.com", "oauth2.googleapis.com",
                     "${PHOTO_ARCHIVE_BUCKET}.s3.us-west-2.amazonaws.com",
                     "${PHOTO_ARCHIVE_INVENTORY_BUCKET}.s3.us-west-2.amazonaws.com"}
    assert patterns == {"*.googleusercontent.com"}
    namespaces = {e["matchLabels"]["io.kubernetes.pod.namespace"] for e in endpoints}
    assert namespaces == {"kube-system", "monitoring"}
    assert all(e["matchLabels"]["io.cilium.k8s.policy.cluster"] == "${CLUSTER_NAME}" for e in endpoints)


def test_the_pushgateway_keeps_the_metrics_of_the_seed_and_lets_it_push():
    import re
    gateway = ROOT / "kubernetes/apps/monitoring/pushgateway/app"
    (release,) = [d for d in yaml.safe_load_all((gateway / "helmrelease.yaml").read_text()) if d]
    keep, labelkeep = release["spec"]["values"]["serviceMonitor"]["metricRelabelings"]
    for name in ("photo_archive_seed_last_success", "photo_archive_export_done", "photo_archive_newest_export_seconds",
                 "photo_archive_drive_used_ratio", "photo_archive_drive_waiting_bytes",
                 "photo_archive_seed_skipped_exports"):
        assert re.fullmatch(keep["regex"], f"{name};photo-archive-seed;"), name
    assert not re.fullmatch(keep["regex"], "photo_archive_export_done;terraform_drift;")
    assert not re.fullmatch(keep["regex"], "node_load1;photo-archive-seed;")
    for label in ("user_key", "prefix", "export", "reason"):
        assert re.fullmatch(labelkeep["regex"], label)
    (policy,) = [d for d in yaml.safe_load_all((gateway / "networkpolicy.yaml").read_text()) if d]
    sources = [m["matchLabels"] for rule in policy["spec"]["ingress"] for m in rule.get("fromEndpoints", [])]
    assert {"io.kubernetes.pod.namespace": "photo-archive", "app.kubernetes.io/name": "archive-seed",
            "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}"} in sources
