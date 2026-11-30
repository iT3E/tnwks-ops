"""bin/photo-archive-restore keeps the rules of the drill and of a restore.

docs/operations/photo-archive.md: the prefixes it takes, the current
versions it lists, the cost and the disk of a plan, the state of a restore
from `x-amz-restore`, a request that asks only once, a download that checks
the size and the ETag, the counts of the zips and of Immich, the drill
record with no name in it, and the key and the profile that never reach a
command line or the caller's AWS environment. The zips are made in memory
in the shape of the test export (OBS-066 of design effort 0009), with no
photo in them. S3, immich-go and Immich are fakes: nothing reaches a network.
"""

import datetime
import hashlib
import importlib.util
import json
import sys
import types
import zipfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin/photo-archive-restore"
UTC = datetime.UTC
GIB = 1 << 30
STAMP = "20261130T101500Z"
PREFIX = "pilot/adult1/2026-11-30/"
ALBUM = "Takeout/Google Photos/Sample album/"
YEARS = "Takeout/Google Photos/Photos from 2021/"


@pytest.fixture(scope="module")
def tool():
    loader = SourceFileLoader("photo_archive_restore", str(SCRIPT))
    spec = importlib.util.spec_from_loader("photo_archive_restore", loader)
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look their module up by name.
    sys.modules[spec.name] = module
    loader.exec_module(module)
    return module


def sidecar(ts: int) -> bytes:
    return json.dumps({"title": "x", "photoTakenTime": {"timestamp": str(ts)}}).encode()


def make_export(dest: Path) -> list[Path]:
    """Two zips of one export: the archive browser part, and the album part.

    The album holds two photos, the `.MP` video of a motion photo of the
    first, one video, their sidecars and the album's metadata.json. The year
    folder holds the second photo again, with the same bytes.
    """
    dest.mkdir(parents=True, exist_ok=True)
    browser = dest / f"takeout-{STAMP}-001.zip"
    with zipfile.ZipFile(browser, "w") as z:
        z.writestr("Takeout/archive_browser.html", "<html></html>")
    album = dest / f"takeout-{STAMP}-1-001.zip"
    t2019 = int(datetime.datetime(2019, 6, 1, tzinfo=UTC).timestamp())
    t2021 = int(datetime.datetime(2021, 6, 1, tzinfo=UTC).timestamp())
    with zipfile.ZipFile(album, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{ALBUM}PXL_0001.jpg", b"photo-one")
        z.writestr(f"{ALBUM}PXL_0001.MP", b"motion-of-one")
        z.writestr(f"{ALBUM}PXL_0001.jpg.supplemental-metadata.json", sidecar(t2019))
        z.writestr(f"{ALBUM}IMG_0002.heic", b"photo-two")
        z.writestr(f"{ALBUM}IMG_0002.heic.supplemental-metadata.json", sidecar(t2021))
        z.writestr(f"{ALBUM}VID_0003.mp4", b"video-three")
        z.writestr(f"{ALBUM}VID_0003.mp4.supplemental-metadata.json", sidecar(t2021))
        z.writestr(f"{ALBUM}metadata.json", json.dumps({"title": "Sample album"}))
        z.writestr(f"{YEARS}IMG_0002.heic", b"photo-two")
        z.writestr(f"{YEARS}metadata.json", json.dumps({"title": "Photos from 2021"}))
    return [browser, album]


# The prefixes -----------------------------------------------------------------


@pytest.mark.parametrize("prefix", ["pilot/", "pilot/adult1/", PREFIX, "takeout/adult2/2027-01-10/",
                                    "immich/adult1/", "immich-db/"])
def test_a_prefix_of_the_archive_is_taken(tool, prefix):
    assert tool.check_prefix(prefix) == prefix


@pytest.mark.parametrize("prefix", ["", "/", "takeout/", "takeout/adult1/", "takeout/adult1/2027-01-10",
                                    "takeout/Someone/2027-01-10/", "seed-records/adult1/", "../pilot/",
                                    "takeout/adult1/2027-01-10/../"])
def test_the_whole_archive_or_another_prefix_is_refused(tool, prefix):
    with pytest.raises(tool.Refused):
        tool.check_prefix(prefix)


# The listing ------------------------------------------------------------------


def test_only_the_current_version_of_each_key_is_listed(tool):
    listing = {
        "Versions": [
            {"Key": f"{PREFIX}b.zip", "VersionId": "v2", "IsLatest": True, "Size": 20, "ETag": '"e2"',
             "StorageClass": "DEEP_ARCHIVE"},
            {"Key": f"{PREFIX}b.zip", "VersionId": "v1", "IsLatest": False, "Size": 19, "ETag": '"e1"',
             "StorageClass": "DEEP_ARCHIVE"},
            {"Key": f"{PREFIX}a.zip", "VersionId": "v3", "IsLatest": True, "Size": 10, "ETag": '"e3"',
             "StorageClass": "DEEP_ARCHIVE"},
            # A delete marker is the current version of c.zip: no version of it is the latest.
            {"Key": f"{PREFIX}c.zip", "VersionId": "v4", "IsLatest": False, "Size": 5, "ETag": '"e4"'},
            {"Key": PREFIX, "VersionId": "v5", "IsLatest": True, "Size": 0, "ETag": '"e5"'},
            {"Key": "pilot/adult2/2026-11-30/x.zip", "VersionId": "v6", "IsLatest": True, "Size": 1},
        ],
        "DeleteMarkers": [{"Key": f"{PREFIX}c.zip", "VersionId": "d1", "IsLatest": True}],
    }
    objects, older = tool.current_objects(listing, PREFIX)
    assert [(o.key, o.version, o.size, o.etag) for o in objects] == [
        (f"{PREFIX}a.zip", "v3", 10, "e3"), (f"{PREFIX}b.zip", "v2", 20, "e2")]
    assert older == 2


# The plan: cost and disk ------------------------------------------------------


def test_the_full_restore_of_the_design_costs_what_it_says(tool):
    """797 GB: about 74 USD at Bulk with 194,000 objects (OBS-053), and as zips
    of 4 GB about 14 USD more at Standard (section 8)."""
    size = 797 * GIB
    bulk = tool.estimate(size, 194_000, "Bulk", 7)
    assert bulk["total"] == pytest.approx(74, abs=1)
    assert bulk["egress"] == pytest.approx(62.7, abs=0.1)
    zips_bulk = tool.estimate(size, 200, "Bulk", 7)
    zips_standard = tool.estimate(size, 200, "Standard", 7)
    assert zips_standard["total"] - zips_bulk["total"] == pytest.approx(14, abs=0.5)
    assert (zips_bulk["hours_at_most"], zips_standard["hours_at_most"]) == (48, 12)


def test_a_pilot_costs_cents_and_its_egress_is_free(tool):
    e = tool.estimate(int(1.3 * GIB), 2, "Standard", 7)
    assert e["egress"] == 0
    assert e["total"] < 0.1


def test_another_tier_is_refused(tool):
    with pytest.raises(tool.Refused):
        tool.estimate(GIB, 1, "Expedited", 7)


def test_the_disk_counts_only_what_is_not_verified_and_keeps_a_margin(tool):
    a = tool.Obj("k/a", "v", 10 * GIB, "e", "DEEP_ARCHIVE")
    b = tool.Obj("k/b", "v", 30 * GIB, "e", "DEEP_ARCHIVE")
    assert tool.disk_needed([a, b], {"k/a"}) == 30 * GIB
    assert tool.disk_ok(0, 0)
    assert not tool.disk_ok(30 * GIB, 30 * GIB)
    assert tool.disk_ok(30 * GIB, int(30 * GIB * 1.02) + GIB + 1)


# The state of a restore -------------------------------------------------------


@pytest.mark.parametrize(("head", "state"), [
    ({"StorageClass": "DEEP_ARCHIVE"}, "archived"),
    ({"StorageClass": "DEEP_ARCHIVE", "Restore": 'ongoing-request="true"'}, "ongoing"),
    ({"StorageClass": "DEEP_ARCHIVE",
      "Restore": 'ongoing-request="false", expiry-date="Fri, 21 Dec 2029 00:00:00 GMT"'}, "ready"),
    ({"StorageClass": "GLACIER", "Restore": 'ongoing-request="true"'}, "ongoing"),
    ({}, "online"),
    ({"StorageClass": "STANDARD_IA"}, "online"),
])
def test_the_state_comes_from_the_storage_class_and_x_amz_restore(tool, head, state):
    assert tool.parse_restore(head).state == state


def test_a_ready_copy_has_its_expiry(tool):
    s = tool.parse_restore({"StorageClass": "DEEP_ARCHIVE",
                            "Restore": 'ongoing-request="false", expiry-date="Fri, 21 Dec 2029 00:00:00 GMT"'})
    assert s.expiry == datetime.datetime(2029, 12, 21, tzinfo=UTC)


def test_an_unknown_restore_header_is_an_error(tool):
    with pytest.raises(ValueError):
        tool.parse_restore({"StorageClass": "DEEP_ARCHIVE", "Restore": "something new"})


NOW = datetime.datetime(2026, 12, 5, tzinfo=UTC)


@pytest.mark.parametrize(("state", "action"), [
    (("archived", None), "request"),
    (("ongoing", None), "skip-ongoing"),
    (("ready", datetime.datetime(2026, 12, 9, tzinfo=UTC)), "skip-ready"),
    (("ready", datetime.datetime(2026, 12, 1, tzinfo=UTC)), "request"),
    (("online", None), "skip-online"),
])
def test_only_an_object_with_no_restore_is_asked(tool, state, action):
    assert tool.decide(tool.RestoreState(*state), NOW) == action


def test_a_restore_under_way_is_not_an_error(tool):
    assert tool.restore_error("An error occurred (RestoreAlreadyInProgress) when calling ...") == "ongoing"
    assert tool.restore_error("An error occurred (AccessDenied) when calling ...") is None


# The ETag ---------------------------------------------------------------------


def test_the_etag_of_a_single_part_upload_is_its_md5(tool, tmp_path):
    f = tmp_path / "a.zip"
    f.write_bytes(b"abc" * 1000)
    assert tool.etag_kind(hashlib.md5(b"x").hexdigest()) == ("md5", 1)
    assert tool.file_etag(f, 1, 0) == hashlib.md5(b"abc" * 1000).hexdigest()


def test_the_etag_of_a_multipart_upload_is_the_md5_of_its_part_md5s(tool, tmp_path):
    data = bytes(range(256)) * 41  # 10,496 bytes: parts of 4,096, 4,096 and 2,304
    f = tmp_path / "a.zip"
    f.write_bytes(data)
    parts = [data[i:i + 4096] for i in range(0, len(data), 4096)]
    want = hashlib.md5(b"".join(hashlib.md5(p).digest() for p in parts)).hexdigest() + "-3"
    assert tool.etag_kind(want) == ("multipart", 3)
    assert tool.file_etag(f, 3, 4096) == want
    assert tool.etag_kind("not-an-etag") == ("other", 0)


# A fake S3 --------------------------------------------------------------------


class FakeAws:
    """S3 for the commands: objects with their bytes, their heads, and the calls."""

    def __init__(self, tool, objects: dict[str, bytes], restore: dict[str, str], part_size: int = 0):
        self.tool, self.data, self.restore_header, self.part_size = tool, objects, restore, part_size
        self.restored, self.got = [], []

    def etag(self, body: bytes) -> str:
        if not self.part_size or len(body) <= self.part_size:
            return hashlib.md5(body).hexdigest()
        parts = [body[i:i + self.part_size] for i in range(0, len(body), self.part_size)]
        return hashlib.md5(b"".join(hashlib.md5(p).digest() for p in parts)).hexdigest() + f"-{len(parts)}"

    def versions(self, bucket, prefix):
        return {"Versions": [{"Key": k, "VersionId": "v1", "IsLatest": True, "Size": len(b),
                              "ETag": f'"{self.etag(b)}"', "StorageClass": "DEEP_ARCHIVE"}
                             for k, b in self.data.items()]}

    def head(self, bucket, o, part=None):
        if part:
            return {"ContentLength": min(self.part_size, o.size)}
        h = {"StorageClass": "DEEP_ARCHIVE", "ContentLength": o.size}
        if self.restore_header.get(o.key):
            h["Restore"] = self.restore_header[o.key]
        return h

    def restore(self, bucket, o, tier, days):
        if self.restore_header.get(o.key) == 'ongoing-request="true"':
            raise self.tool.AwsError(["s3api", "restore-object"], "An error occurred (RestoreAlreadyInProgress)")
        self.restored.append((o.key, tier, days))
        self.restore_header[o.key] = 'ongoing-request="true"'

    def get(self, bucket, o, dest):
        self.got.append(o.key)
        dest.write_bytes(self.data[o.key])


READY = 'ongoing-request="false", expiry-date="Fri, 21 Dec 2029 00:00:00 GMT"'


def args(tool, target, **kw):
    base = {"bucket": "archive", "prefix": PREFIX, "target": target, "tier": "Bulk", "days": 7,
            "free_egress_gib": 100.0, "yes": True}
    return types.SimpleNamespace(**{**base, **kw})


def test_a_request_asks_once_for_each_object_with_no_restore(tool, tmp_path, capsys):
    s3 = FakeAws(tool, {f"{PREFIX}a.zip": b"a" * 10, f"{PREFIX}b.zip": b"b" * 10, f"{PREFIX}c.zip": b"c" * 10},
                 {f"{PREFIX}b.zip": 'ongoing-request="true"', f"{PREFIX}c.zip": READY})
    assert tool.cmd_request(args(tool, tmp_path), s3) == 0
    assert s3.restored == [(f"{PREFIX}a.zip", "Bulk", 7)]
    state = json.loads((tmp_path / tool.STATE_FILE).read_text())
    assert set(state["requests"]) == {f"{PREFIX}a.zip"}
    # A second run finds each one on its way or ready, and asks for nothing.
    assert tool.cmd_request(args(tool, tmp_path), s3) == 0
    assert len(s3.restored) == 1
    assert "nothing to ask" in capsys.readouterr().out


def test_a_restore_that_s3_says_is_under_way_counts_as_asked(tool, tmp_path):
    s3 = FakeAws(tool, {f"{PREFIX}a.zip": b"a"}, {})
    s3.head = lambda bucket, o, part=None: {"StorageClass": "DEEP_ARCHIVE"}  # HEAD before the other request
    s3.restore_header[f"{PREFIX}a.zip"] = 'ongoing-request="true"'
    assert tool.cmd_request(args(tool, tmp_path), s3) == 0
    assert s3.restored == []


def test_a_request_without_the_room_asks_nothing(tool, tmp_path, monkeypatch):
    s3 = FakeAws(tool, {f"{PREFIX}a.zip": b"a" * 10}, {})
    monkeypatch.setattr(tool, "free_bytes", lambda path: 0)
    monkeypatch.setattr(tool, "DISK_SLACK", 0)
    with pytest.raises(tool.Refused, match="free"):
        tool.cmd_request(args(tool, tmp_path), s3)
    assert s3.restored == []


def test_a_download_fetches_the_ready_ones_verifies_and_skips_them_next_time(tool, tmp_path):
    body = bytes(range(256)) * 41
    s3 = FakeAws(tool, {f"{PREFIX}a.zip": body, f"{PREFIX}b.zip": b"small", f"{PREFIX}c.zip": b"later"},
                 {f"{PREFIX}a.zip": READY, f"{PREFIX}b.zip": READY, f"{PREFIX}c.zip": 'ongoing-request="true"'},
                 part_size=4096)
    assert tool.cmd_download(args(tool, tmp_path), s3) == 2  # c.zip is not ready yet
    assert (tmp_path / PREFIX / "a.zip").read_bytes() == body
    assert not list(tmp_path.rglob("*.part"))
    state = json.loads((tmp_path / tool.STATE_FILE).read_text())
    assert {k: v["check"] for k, v in state["verified"].items()} == {f"{PREFIX}a.zip": "etag",
                                                                    f"{PREFIX}b.zip": "etag"}
    s3.restore_header[f"{PREFIX}c.zip"] = READY
    s3.got.clear()
    assert tool.cmd_download(args(tool, tmp_path), s3) == 0
    assert s3.got == [f"{PREFIX}c.zip"]


def test_a_download_with_other_bytes_fails_and_is_not_kept(tool, tmp_path):
    s3 = FakeAws(tool, {f"{PREFIX}a.zip": b"good bytes"}, {f"{PREFIX}a.zip": READY})
    s3.get = lambda bucket, o, dest: dest.write_bytes(b"evil bytes")
    with pytest.raises(tool.Refused, match="ETag"):
        tool.cmd_download(args(tool, tmp_path), s3)
    assert not (tmp_path / PREFIX / "a.zip").exists()
    assert tool.load_state(tmp_path)["verified"] == {}


# The AWS CLI and immich-go see no credential they should not ----------------


def test_the_aws_cli_gets_the_profile_and_none_of_the_callers_aws_settings(tool, monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "rolesanywhere-bedrock")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLE")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/home/x/.aws/config")
    seen = {}

    def run(cmd, **kw):
        seen.update(cmd=cmd, env=kw["env"])
        return types.SimpleNamespace(returncode=0, stdout="{}", stderr="")

    tool.Aws("tnwks-photo-archive-restore", "us-west-2", run).versions("archive", PREFIX)
    cmd = seen["cmd"]
    assert cmd[cmd.index("--profile") + 1] == "tnwks-photo-archive-restore"
    assert "AWS_PROFILE" not in seen["env"] and "AWS_ACCESS_KEY_ID" not in seen["env"]
    assert seen["env"]["AWS_CONFIG_FILE"] == "/home/x/.aws/config"


def test_a_profile_with_no_signing_helper_is_refused(tool):
    def run(cmd, **kw):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="")

    with pytest.raises(tool.Refused, match="task aws:photo-archive-restore-profile"):
        tool.check_profile("tnwks-photo-archive-restore", run)


def test_the_api_key_goes_to_immich_go_in_its_environment_only(tool, tmp_path):
    key = "immich-key-0123456789"
    cmd = tool.immich_go_command("/bin/immich-go", "https://immich.example", [tmp_path / "a.zip"],
                                 tmp_path / "x.log", dry_run=True)
    assert key not in " ".join(cmd)
    assert not any("api-key" in c for c in cmd)
    for flag in ("--include-unmatched", "--include-trashed", "--include-untitled-albums", "--dry-run",
                 "--pause-immich-jobs=false"):
        assert flag in cmd
    env = tool.immich_go_env({"PATH": "/bin", "IMMICH_API_KEY": key, "AWS_PROFILE": "p"}, key)
    assert env == {"PATH": "/bin", "IMMICH_GO_UPLOAD_API_KEY": key}
    assert tool.redact(f"using key {key}\n", [key]) == "using key (redacted)\n"


def test_no_immich_go_says_how_to_get_the_pinned_one(tool, monkeypatch):
    monkeypatch.setattr(tool.shutil, "which", lambda name: None)
    with pytest.raises(tool.Refused) as err:
        tool.find_immich_go()
    assert tool.IMMICH_GO_VERSION in str(err.value) and tool.IMMICH_GO_SHA256 in str(err.value)
    assert tool.immich_go_version("immich-go version:0.32.0 commit:abc") == "0.32.0"


def test_the_bucket_comes_from_the_cluster_settings(tool):
    text = 'data:\n  CLUSTER_NAME: "homelab-wsl-02"\n  PHOTO_ARCHIVE_BUCKET: "tnwks-photo-archive-123"\n'
    assert tool.bucket_from_settings(text) == "tnwks-photo-archive-123"
    assert tool.bucket_from_settings("data:\n  X: y\n") is None


# The counts and the drill record ---------------------------------------------


def test_the_zips_count_like_the_seed_job(tool, tmp_path):
    zips = make_export(tmp_path / PREFIX)
    groups = tool.export_groups(zips + [tmp_path / "notes.txt"])
    assert list(groups) == [STAMP]
    c = tool.count_zips(groups[STAMP])
    assert c["media_files"] == 5        # the year folder's copy is a file too
    assert c["unique_media"] == 4       # but not a new media file
    assert c["motion_videos"] == 1
    assert c["items"] == 3              # what the Dashboard counts
    assert c["dated_sidecars"] == 3
    assert c["years"] == {"2019": 1, "2021": 2}
    assert c["album_folders"] == 1      # the year folder is not an album
    assert c["album_media"] == 4


def immich_assets(dates):
    return [{"localDateTime": d, "exifInfo": {"dateTimeOriginal": d}} for d in dates]


def test_immich_counts_the_assets_albums_and_dates(tool):
    before = datetime.datetime(2026, 11, 30, 10, 15, tzinfo=UTC)
    s = tool.immich_summary({"images": 2, "videos": 1, "total": 3}, [{"assetCount": 3, "albumName": "Sample"}],
                            immich_assets(["2019-06-01T00:00:00.000Z", "2021-06-01T00:00:00.000Z",
                                           "2026-12-05T09:00:00.000Z"]), before)
    assert s["total"] == 3 and s["albums"] == 1 and s["album_assets"] == 3
    assert s["dated_before_export"] == 2  # the third one has the date of its import
    assert s["years"] == {"2019": 1, "2021": 1, "2026": 1}


def empty_immich():
    return {"images": 0, "videos": 0, "total": 0, "albums": 0, "album_assets": 0, "assets_read": 0,
            "dated_before_export": 0, "years": {}}


def test_a_drill_that_brings_back_each_item_date_and_album_passes(tool, tmp_path):
    zips = make_export(tmp_path / PREFIX)
    exports = {STAMP: tool.count_zips(zips)}
    before = datetime.datetime(2026, 11, 30, tzinfo=UTC)
    after = tool.immich_summary({"images": 2, "videos": 1, "total": 3}, [{"assetCount": 3}],
                                immich_assets(["2019-06-01T00:00:00Z", "2021-06-01T00:00:00Z",
                                               "2021-06-01T00:00:00Z"]), before)
    rec = tool.drill_record(PREFIX, exports, empty_immich(), after, {"version": "0.32.0", "exit": 0},
                            {"tier": "Standard", "objects": 2, "bytes": 2000}, NOW)
    assert rec["verdict"] == "pass"
    assert all(c["pass"] for c in rec["checks"].values())
    md = tool.record_markdown(rec)
    assert "pass" in md and PREFIX in md


def test_a_drill_with_a_missing_item_or_date_says_check(tool, tmp_path):
    exports = {STAMP: tool.count_zips(make_export(tmp_path / PREFIX))}
    before = datetime.datetime(2026, 11, 30, tzinfo=UTC)
    after = tool.immich_summary({"images": 1, "videos": 1, "total": 2}, [{"assetCount": 2}],
                                immich_assets(["2019-06-01T00:00:00Z", "2026-12-05T00:00:00Z"]), before)
    rec = tool.drill_record(PREFIX, exports, empty_immich(), after, {"version": "0.32.0", "exit": 0}, {}, NOW)
    assert rec["verdict"] == "check"
    assert rec["checks"]["items_imported"] == {"expected": 3, "got": 2, "pass": False}
    assert not rec["checks"]["dates"]["pass"]
    assert "check by hand" in tool.record_markdown(rec)


def test_a_dry_run_record_has_no_checks(tool, tmp_path):
    exports = {STAMP: tool.count_zips(make_export(tmp_path / PREFIX))}
    rec = tool.drill_record(PREFIX, exports, None, None, {"version": "0.32.0", "exit": None}, {}, NOW)
    assert rec["verdict"] == "dry-run" and rec["checks"] == {}
    tool.record_markdown(rec)


def test_the_drill_record_holds_no_name_of_a_photo_or_an_album(tool, tmp_path):
    zips = make_export(tmp_path / PREFIX)
    exports = {STAMP: tool.count_zips(zips)}
    after = tool.immich_summary({"images": 2, "videos": 1, "total": 3},
                                [{"assetCount": 3, "albumName": "Sample album"}],
                                immich_assets(["2019-06-01T00:00:00Z"]), datetime.datetime(2026, 11, 30, tzinfo=UTC))
    rec = tool.drill_record(PREFIX, exports, empty_immich(), after, {"version": "0.32.0", "exit": 0}, {}, NOW)
    text = json.dumps(rec) + tool.record_markdown(rec)
    for name in ("Sample album", "PXL_0001", "IMG_0002", "VID_0003", "takeout-"):
        assert name not in text


def test_the_restore_facts_come_from_the_state_of_the_target(tool, tmp_path):
    tool.save_state(tmp_path, {
        "requests": {f"{PREFIX}a.zip": {"tier": "Standard", "days": 7, "version": "v1", "at": "2026-12-01T08:00:00Z"}},
        "verified": {f"{PREFIX}a.zip": {"version": "v1", "size": 5, "check": "etag", "at": "2026-12-01T20:00:00Z"},
                     "pilot/adult2/2026-11-30/b.zip": {"version": "v1", "size": 9, "check": "etag",
                                                       "at": "2026-12-02T00:00:00Z"}},
    })
    facts = tool.restore_facts(tmp_path, PREFIX)
    assert facts == {"tier": "Standard", "days": 7, "objects": 1, "bytes": 5, "checks": {"etag": 1},
                     "requested": "2026-12-01T08:00:00Z", "downloaded": "2026-12-01T20:00:00Z"}
    assert (tmp_path / tool.STATE_FILE).stat().st_mode & 0o077 == 0


def test_the_cli_refuses_a_bad_prefix_before_any_call(tool, capsys):
    with pytest.raises(SystemExit):
        tool.main(["plan", "takeout/", "--target", "/tmp/x"])
    assert "never the whole archive" in capsys.readouterr().err.lower()
