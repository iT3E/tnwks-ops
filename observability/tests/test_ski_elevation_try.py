"""The try with an elevation tile for the ski planner (docs/apps/ski-elevation.md).

- It is suspended. The pull request that starts it changes this test too.
- Its pod reaches four hosts, and no other pod of the namespace reaches anything.
- The places are invented, and a fault of the trees does not take the ground or a secret with it.
- The rule for the marks was decided before any miss was known, so a change of it is seen here.
- The limit that it tests, and what is a pass, were decided before any miss of this tile was known.
"""

import base64
import csv
import hashlib
import io
import json
import lzma
import random
import re
import sys
import tarfile
import zlib
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from packaging import tags
from packaging.specifiers import SpecifierSet
from packaging.utils import parse_wheel_filename

ROOT = Path(__file__).resolve().parents[2]
TRY = ROOT / "kubernetes/apps/ski-elevation"
NAME = "ski-elevation-try"
HOSTS = [
    "prd-tnm.s3.amazonaws.com",
    "planetarycomputer.microsoft.com",
    "naipeuwest.blob.core.windows.net",
    "files.pythonhosted.org",
]
# The commit of tnwks-ski-planner that the image and the tool for the trees are of, and the name that
# git gives the tool there: git rev-parse COMMIT:tools/tree_cover.py
COMMIT = "241aa5da25efb14937257258ad12aa3fa1c5d5ba"
TREE_TOOL = "36ba7ad421942c4482a1c5a94a1c1e9122ab8729"
SOUTH_WEST, SOUTH_EAST, NORTH_WEST, NORTH_EAST = (9.2, -19.8), (9.2, -19.2), (9.8, -19.8), (9.8, -19.2)


def objects(*kinds):
    """Each one, also two with the same name."""
    files = sorted(p for p in TRY.rglob("*") if p.suffix in (".yaml", ".yml"))
    found = [d for p in files for d in yaml.safe_load_all(p.read_text()) if d]
    return [d for d in found if d["kind"].endswith(kinds)]


def test_it_is_suspended():
    """The schedule has no year, so without this it would run again each year. A run that is
    started for one day is not tried again when it fails."""
    (job,) = objects("CronJob")
    spec = job["spec"]
    assert spec["suspend"] is True
    assert "timeZone" not in spec
    assert (spec["concurrencyPolicy"], spec["startingDeadlineSeconds"]) == ("Forbid", 600)
    assert spec["jobTemplate"]["spec"]["backoffLimit"] == 0
    assert spec["jobTemplate"]["spec"]["template"]["spec"]["restartPolicy"] == "Never"


@pytest.mark.parametrize("code", [0, 1])
def test_the_log_stays_and_the_code_is_kept(monkeypatch, capsys, code):
    """The cluster deletes a finished pod at once, so the step stays after its last line."""
    (job,) = objects("CronJob")
    spec = job["spec"]["jobTemplate"]["spec"]
    (step,) = spec["template"]["spec"]["containers"]
    assert step["command"] == ["python3", "/scripts/stay.py"]
    (maps,) = [m for k in objects("Kustomization") for m in k.get("configMapGenerator", ())]
    assert {Path(f).name for f in maps["files"]} == {p.name for p in (TRY / "app/scripts").glob("*.*")}
    source = spec_from_file_location("ski_elevation_stay", TRY / "app/scripts/stay.py")
    stay = module_from_spec(source)
    source.loader.exec_module(stay)
    did = []
    monkeypatch.setattr(stay.subprocess, "run", lambda c, **_: did.append(c[1:]) or SimpleNamespace(returncode=code))
    monkeypatch.setattr(stay.signal, "pthread_sigmask", lambda *_: did.append("hears"))
    monkeypatch.setattr(stay.signal, "sigtimedwait", lambda _, seconds: did.append(seconds))
    assert stay.main() == code
    assert did == [["/scripts/spots.py"], "hears", 3 * 3600]
    assert capsys.readouterr().out.startswith(f"END spots.py ended with code {code}.")
    assert spec["activeDeadlineSeconds"] == 3600 + stay.STAY_S


def test_it_reaches_these_hosts_only():
    """Rules add up, so one more policy here could open the namespace."""
    (job,) = objects("CronJob")
    labels = job["spec"]["jobTemplate"]["spec"]["template"]["metadata"]["labels"]
    dns = {
        "io.kubernetes.pod.namespace": "kube-system",
        "k8s-app": "kube-dns",
        "io.cilium.k8s.policy.cluster": "$" + "{CLUSTER_NAME}",
    }
    found = [(o["metadata"]["name"], o["spec"]) for o in objects("NetworkPolicy")]
    assert sorted(found, key=lambda x: x[0]) == [
        ("default-deny", {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}),
        (
            NAME,
            {
                "endpointSelector": {"matchLabels": labels},
                "egress": [
                    {
                        "toEndpoints": [{"matchLabels": dns}],
                        "toPorts": [
                            {
                                "ports": [{"port": "53", "protocol": "ANY"}],
                                "rules": {"dns": [{"matchName": host} for host in HOSTS]},
                            }
                        ],
                    },
                    {
                        "toFQDNs": [{"matchName": host} for host in HOSTS],
                        "toPorts": [{"ports": [{"port": "443", "protocol": "TCP"}]}],
                    },
                ],
            },
        ),
    ]


def test_the_namespace_has_room_for_this_job_only():
    (namespace,) = objects("Namespace")
    enforced = {k: v for k, v in namespace["metadata"]["labels"].items() if "pod-security" in k}
    assert enforced == {
        "pod-security.kubernetes.io/enforce": "restricted",
        "pod-security.kubernetes.io/enforce-version": "latest",
    }
    (quota,) = objects("ResourceQuota")
    none = ("count/deployments.apps", "count/statefulsets.apps", "count/ingresses.networking.k8s.io")
    assert quota["spec"] == {
        "hard": {
            "pods": "1",
            "requests.cpu": "100m",
            "requests.memory": "256Mi",
            "limits.cpu": "1",
            "limits.memory": "2Gi",
            "count/cronjobs.batch": "1",
            **dict.fromkeys((*none, "persistentvolumeclaims", "secrets", "services"), "0"),
        }
    }


def test_the_tile_the_zone_and_the_marks_fit_together():
    """A new tile changes four things in three files."""
    (job,) = objects("CronJob")
    pod = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    fetch, convert = pod["initContainers"]
    (step,) = pod["containers"]
    assert step["env"] == fetch["env"]
    assert {c["resources"]["limits"]["memory"] for c in (fetch, convert, step)} == {"2Gi"}
    env = {e["name"]: e["value"] for e in (*fetch["env"], *convert["env"])}
    corner = env["TILE_URL"].rsplit("/", 1)[1].split("_")[2]
    north, west = int(corner[1:3]), -int(corner[4:])
    # NAD 83 (2011) in UTM zone n is EPSG 6329 + n.
    assert env["SOURCE_CRS"] == "EPSG:6318"
    assert env["TARGET_CRS"] == f"EPSG:{6329 + (west + 180) // 6 + 1}"
    lines = (TRY / "app/scripts/marks.csv").read_text().splitlines()
    marks = list(csv.DictReader(line for line in lines if not line.startswith("#")))
    assert len({m["pid"] for m in marks}) == len(marks) == 114
    assert all(north - 1 <= float(m["lat"]) <= north and west <= float(m["lon"]) <= west + 1 for m in marks)


def test_the_code_is_of_one_commit():
    (job,) = objects("CronJob")
    pod = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    images = {c["image"] for c in (*pod["initContainers"], *pod["containers"]) if "ski-planner" in c["image"]}
    (image,) = images
    assert re.fullmatch(rf"ghcr\.io/it3e/tnwks-ski-planner:preview-{COMMIT}@sha256:[0-9a-f]{{64}}", image)
    body = (TRY / "app/scripts/tree_cover.py").read_bytes()
    assert hashlib.sha1(b"blob %d\0" % len(body) + body, usedforsecurity=False).hexdigest() == TREE_TOOL


def test_the_libraries_come_from_one_host_with_their_hash():
    lines = (TRY / "app/scripts/libraries.txt").read_text().splitlines()
    files = [line for line in lines if not line.startswith("#")]
    wanted = {"affine", "attrs", "certifi", "click", "numpy", "pillow", "pyparsing", "rasterio"}
    assert {line.rsplit("/", 1)[1].split("-")[0] for line in files} == wanted
    for line in files:
        assert re.fullmatch(r"https://files\.pythonhosted\.org/packages/\S+\.whl --hash=sha256:[0-9a-f]{64}", line)


LIBRARIES = json.loads(Path(__file__).with_name("ski_elevation_libraries.json").read_text())["files"]


def library_faults(lines):
    """What is wrong in the list, beside what the index said about each file when we read it."""
    index, faults = {x["address"]: x for x in LIBRARIES}, []
    for line in lines:
        address, _, found = line.partition(" --hash=sha256:")
        about = index.get(address)
        if about is None:
            faults.append("not read from the index")
        elif found == about["sha256_of_its_metadata"]:
            faults.append(f"{about['file']}: the hash of the metadata")
        elif found != about["sha256_of_the_file"]:
            faults.append(f"{about['file']}: an other hash")
    return faults


def test_each_hash_is_the_one_of_the_file():
    """In run 4 seven of them were the hash of the metadata, which the index lists beside the file."""
    lines = [x for x in (TRY / "app/scripts/libraries.txt").read_text().splitlines() if x[0] != "#"]
    assert len(lines) == len(LIBRARIES) == 8
    assert library_faults(lines) == []
    for about in LIBRARIES:
        assert about["address"].rsplit("/", 1)[1] == about["file"]
        assert about["read_from"] and about["sha256_of_the_file"] != about["sha256_of_its_metadata"]
    wrong = [f"{x['address']} --hash=sha256:{x['sha256_of_its_metadata']}" for x in LIBRARIES]
    faults = library_faults(wrong)
    assert len(faults) == 8 and sum("the hash of the metadata" in f for f in faults) == 7
    assert library_faults([lines[0][:-1] + ("0" if lines[0][-1] != "0" else "1")]) == [f"{LIBRARIES[0]['file']}: an other hash"]


def test_each_library_fits_the_python_of_the_image():
    """The image is python:3.13 on Debian 13, which has glibc 2.41, for x86-64."""
    platforms = [f"manylinux_2_{n}_x86_64" for n in range(41, 16, -1)]
    fits = {*tags.cpython_tags((3, 13), platforms=platforms), *tags.compatible_tags((3, 13), "cp313", platforms)}
    for about in LIBRARIES:
        assert parse_wheel_filename(about["file"])[3] & fits, about["file"]
        assert "3.13" in SpecifierSet(about["requires_python"] or "")
    for other in ("a-1-cp314-cp314-manylinux_2_28_x86_64.whl", "a-1-cp313-cp313-manylinux_2_28_aarch64.whl", "a-1-cp313-cp313-musllinux_1_2_x86_64.whl"):
        assert not parse_wheel_filename(other)[3] & fits


def test_the_places_are_invented_and_on_the_tile():
    """This repository is public. No real place of the planner may be here."""
    places = json.loads((TRY / "app/scripts/places.json").read_text())["places"]
    assert [p["id"] for p in places] == ["small", "middle", "large"]
    for place in places:
        points = [(place["lon"], place["lat"])]
        assert place["name"].startswith("Invented ")
        for route in place["routes"]:
            assert route["name"].startswith("Invented ") and route["trailhead"] is None
            assert {s["url"] for s in route["sources"]} == {"https://example.org/"}
            assert "sketch" not in route.get("line", {})  # so it is one
            points += [p for way in route.get("line", {}).values() for p in way]
        assert all(-107.9 < lon < -107.1 and 37.1 < lat < 37.9 for lon, lat in points)


@pytest.fixture
def spots(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(TRY / "app/scripts")
    monkeypatch.delitem(sys.modules, "measure", raising=False)
    spec = spec_from_file_location("ski_elevation_spots", TRY / "app/scripts/spots.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "WORK", tmp_path)
    monkeypatch.setattr(module, "SCRIPTS", TRY / "app/scripts")
    return module


def unpacked(lines):
    """The files that come out of the log, as somebody who reads it puts them together."""
    (head,) = [line for line in lines if line.startswith("EXPORT ")]
    parts = [line.split() for line in lines if line.startswith("PART ")]
    assert [int(p[1]) for p in parts] == list(range(1, len(parts) + 1))
    assert all(f"{zlib.crc32(p[3].encode()):08x}" == p[2] for p in parts)
    body = base64.b64decode("".join(p[3] for p in parts))
    assert hashlib.sha256(body).hexdigest() == head.split()[-1]
    with tarfile.open(fileobj=io.BytesIO(lzma.decompress(body))) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar}


@pytest.fixture
def job(spots, monkeypatch, capsys):
    """The job with made-up steps. broken: the tree tool ends well, and the command refuses its file.
    sizes: of the ground and of the trees of each place, in bytes that do not pack.
    tree_files: what the tree tool leaves for a place in place of a good file. None is no file."""

    def start(libraries=True, broken=(), no_ground=(), sizes=None, tree_files=None):
        sizes = {"small": (900, 300), "middle": (900, 300), "large": (900, 300)} | (sizes or {})

        def tool(what, name, *rest, **env):
            if name.endswith(".py"):
                about = json.dumps({"share_under_trees": 0.25, "photo_year": "2020"})
                about = (tree_files or {}).get(rest[0], about)
                if about is not None:
                    (spots.WORK / f"trees/{rest[0]}.trees.json").write_text(about)
                return True, ""
            place, wants = rest[-1], "--trees" in rest
            assert not wants or (spots.WORK / "trees").is_dir()
            folder = Path(rest[rest.index("--out") + 1])
            folder.mkdir(exist_ok=True)
            refused = place in broken or (tree_files or {}).get(place) is not None
            if place in no_ground or (wants and refused):
                return False, ""
            has = wants and (spots.WORK / f"trees/{place}.trees.json").exists()
            size = sizes[place][0] + sizes[place][1] * has
            (folder / f"{place}.bin").write_bytes(random.Random(place).randbytes(size))
            (folder / f"{place}.json").write_text(json.dumps({"trees": {"cell": 5} if has else None}))
            return True, f"{place}: 1 MB\nother\n"

        monkeypatch.setattr(spots, "prepare", lambda: True)
        monkeypatch.setattr(spots, "libraries", lambda: libraries)
        monkeypatch.setattr(spots, "tool", tool)
        code = spots.main()
        text = capsys.readouterr().out
        (result,) = [line for line in text.splitlines() if line.startswith("RESULT ")]
        files = unpacked(text.splitlines())
        # What RESULT counts is what somebody finds in the files.
        about = {n[:-5]: json.loads(b) for n, b in files.items() if n.endswith(".json") and n != "index.json"}
        assert json.loads(files["index.json"]) == sorted(about)
        wooded = sum(a["trees"] is not None for a in about.values())
        assert result.startswith(f"RESULT in the files: ground {len(about)} of 3, trees {wooded} of 3")
        return code, result.partition("trees ")[2], files, text

    return start


ALL = ("small", "middle", "large")


def test_all_places_come_out_of_the_log(spots, job):
    code, said, files, _ = job()
    assert (code, said) == (0, "3 of 3")
    assert {n: b for n, b in files.items() if n != "index.json"} == {
        p.name: p.read_bytes() for p in (spots.WORK / "land").iterdir()
    }


def test_trees_that_are_not_in_the_files_do_not_count(job):
    """The tree tool ends well each time, and the command does not take what it made."""
    code, said, files, _ = job(broken=ALL)
    assert (code, said) == (1, "0 of 3; small: no trees; middle: no trees; large: no trees")
    assert {f"{name}.bin" for name in ALL} <= set(files)
    # One broken file takes the trees of its own place only.
    code, said, files, _ = job(broken=("middle",))
    assert (code, said) == (1, "2 of 3; middle: no trees")
    assert (len(files["small.bin"]), len(files["middle.bin"])) == (1200, 900)


@pytest.mark.parametrize("left", [None, "", "{broken", "{}", "[]", '{"share_under_trees": "x", "photo_year": "2020"}'])
def test_the_ground_comes_out_when_the_file_about_the_trees_is_missing_or_broken(job, left):
    """The tree tool ended with 0 and left no good file. The others and RESULT come out all the same."""
    code, said, files, text = job(tree_files={"middle": left})
    assert (code, said) == (1, "2 of 3; middle: no trees")
    assert (len(files["small.bin"]), len(files["middle.bin"]), len(files["large.bin"])) == (1200, 900, 1200)
    assert "  trees of middle: the file about them is missing or broken, " in text
    assert "  trees of large: 25.0% of the land, photos of 2020\n" in text


def test_the_ground_comes_out_also_with_no_libraries(job):
    assert job(libraries=False)[:2] == (1, "0 of 3; small: no trees; middle: no trees; large: no trees")


def test_a_place_with_no_ground(job):
    code, said, files, _ = job(no_ground=("small",))
    assert (code, said) == (1, "2 of 3; small: no ground")
    assert "small.bin" not in files


def read_from_the_end(log, tail):
    """What our log reader gives: over 4,000 characters only the first and the last 2,000."""
    text = "\n".join(log.splitlines()[-tail:])
    return text if len(text) <= 4000 else f"{text[:2000]}\n[cut]\n{text[-2000:]}"


@pytest.mark.parametrize("middle", [(900, 300), (400_000, 200_000)])
def test_each_part_can_be_read_whole_by_its_number(job, middle):
    """A part of 3,000 characters did not come back whole in run 4."""
    *_, files, log = job(sizes={"middle": middle})
    log += "END spots.py ended with code 0. The log stays for 3 hours.\n"  # as stay.py does
    (head,) = [line for line in log.splitlines() if line.startswith("EXPORT ")]
    count = int(re.search(r"(\d+) parts", head)[1])
    read = [read_from_the_end(log, count - i + 2).splitlines()[0] for i in range(1, count + 1)]
    assert unpacked([head, *read]) == files
    assert count <= 520
    assert len(log.encode()) < 1_048_576  # over it the reader gives nothing


@pytest.mark.parametrize(
    ("middle", "said"),
    [
        ((400_000, 250_000), "2 of 3; middle: no trees, the log is full"),
        ((690_000, 10_000), "2 of 3; middle: left out, the log is full"),
    ],
)
def test_the_whole_log_stays_under_1_mb(job, middle, said):
    """The trees go first and then the place, and the places behind it still come."""
    code, found, files, text = job(sizes={"small": (60_000, 10_000), "middle": middle})
    assert (code, found) == (1, said)
    assert "large.bin" in files and ("middle.bin" in files) == ("no trees" in said)
    lines = text.splitlines()
    # The cluster writes the time and the stream before each line.
    assert len(text) + len(lines) * len("2027-01-02T00:00:00.000000000Z stdout F ") < 980_000
    assert max(map(len, lines)) < 3100


def test_the_log_is_used_and_not_cut_too_early(job):
    assert job(sizes={"middle": (400_000, 250_000)})[1] == "3 of 3"


PIP = {
    "ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.\n  a from https://x.invalid/a": "wrong hash",
    "  ERROR: HTTP error 404 while getting https://x.invalid/a.whl?sig=abc": "not found",
    "ERROR: HTTP error 503 while getting https://x.invalid/a.whl?sig=abc": "the host says 503",
    "error: connection-failed\n\n× Failed to connect to x.invalid while fetching https://x.invalid/a\n\nhint: Are you": "no connection",
    "ERROR: a-1.0-cp39-cp39-win32.whl is not a supported wheel on this platform.": "not for this Python",
    "ERROR: Could not install packages due to an OSError: [Errno 28] No space left on device": "the disk is full",
    "ERROR: Exception:\nTimeoutError: https://x.invalid/a?sig=abc timed out": "no answer in time",
    "ERROR: what nobody knows at https://x.invalid/a?sig=abc": "an other fault of pip",
}


@pytest.mark.parametrize(("said", "kind"), PIP.items())
def test_a_failed_library_says_why(spots, said, kind):
    out = "Collecting first==1.0 (from -r x)\nCollecting numpy==2.6.0 (from -r https://x.invalid/?sig=abc)\n"
    command = ["-m", "pip", "install"]
    assert spots.why(1, command, out, said) == f"{kind}, at numpy"
    assert spots.why(1, command, "", said) == kind
    assert spots.why("time", command, out, said) == "more than 600 s"


@pytest.mark.skipif(find_spec("pip") is None, reason="this Python has no pip")
def test_a_wrong_hash_and_a_host_that_is_not_there(spots, monkeypatch, capsys, tmp_path):
    """The real pip of this machine, with no network."""
    wheel = tmp_path / "made_up-1.0-py3-none-any.whl"
    wheel.write_text("x")
    monkeypatch.setattr(spots, "SCRIPTS", tmp_path)
    monkeypatch.setenv("PIP_RETRIES", "0")
    for address, kind in ((wheel.as_uri(), "wrong hash"), ("http://127.0.0.1:9/made_up-1.0-py3-none-any.whl", "no connection")):
        (tmp_path / "libraries.txt").write_text(f"{address} --hash=sha256:{64 * '0'}\n")
        assert spots.libraries() is False
        assert re.search(rf"^  why: {kind}(, at made[-_]up)?$", capsys.readouterr().out, re.MULTILINE)


def test_a_fault_of_a_step_shows_its_kind_and_no_address(spots, capsys):
    code = "raise OSError('https://host.invalid/a.tif?sig=not-for-the-log')"
    assert spots.run("trees", ["-c", code]) == (False, "")
    said = capsys.readouterr().out
    assert "why: OSError\n" in said
    assert "sig=" not in said and "host.invalid" not in said


@pytest.fixture
def measure(monkeypatch, tmp_path):
    spec = spec_from_file_location("ski_elevation_measure", TRY / "app/scripts/measure.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "WORK", tmp_path)
    monkeypatch.setattr(module, "MARKS", tmp_path / "marks.csv")
    monkeypatch.setenv("TILE_URL", "https://example.invalid/made_n10w020_up.tif")
    return module


STANDS = {"WALL": 32}  # all the others are in a concrete monument


def run(measure, monkeypatch, capsys, marks, fault=None, sees=5):
    """Made-up marks: pid, place, height, miss of the file and relief around it. The reader takes
    them from a limit of 1.2 m. It sees a shift of so many cells, and fault is what else it says."""
    rows = ["pid,lat,lon,height_m,datum,setting,condition,last_seen"]
    rows += [f"{pid},{at[0]},{at[1]},{high},NAD 83(2011),{STANDS.get(pid, 7)},GOOD,2020" for pid, at, high, *_ in marks]
    measure.MARKS.write_text("\n".join(rows) + "\n")
    for name, values in (
        ("cells", [high + (relief if k == 8 else 0) for *_, high, _, relief in marks for k in range(9)]),
        ("converted", [high + miss for *_, high, miss, _ in marks]),
        ("original", [high + 0.5 for *_, high, _, _ in marks]),
    ):
        (measure.WORK / name).write_text("".join(f"{v}\n" for v in values))
    known = []
    reader = SimpleNamespace(LIMIT_M=None, NAD83_2011="x", METRES="m", Stated=dict, MISSED="missed")
    reader.KnownPoint = lambda *values: values

    def load(path, points, stated, box):
        known[:] = known or points
        (lon, lat, *_), (lon_0, lat_0, *_) = points[0], known[0]
        # A degree has 110,600 m to the north and 109,900 m to the east at 9.2 to 9.8 degrees.
        cells = round(max(abs(lat - lat_0) * 11060, abs(lon - lon_0) * 10990), 1)
        return SimpleNamespace(fault="missed" if reader.LIMIT_M < 1.2 or cells >= sees else fault)

    reader.load = load
    monkeypatch.setitem(sys.modules, "ski_planner", SimpleNamespace(elevation_file=reader))
    assert measure.main() == 0
    return capsys.readouterr().out.splitlines(), [point[2] for point in known]


def test_the_rule_for_the_marks_is_as_decided(measure):
    numbers = (measure.MOST_MARKS, measure.LEAST_MARKS, measure.LEAST_QUARTERS)
    assert (*numbers, measure.MOST_RELIEF_M, measure.LEAST_SPREAD_M) == (8, 5, 3, 10.0, 50.0)
    assert measure.SEEN_SINCE == 2000
    assert measure.ON_THE_GROUND == {"4", "7", "9", "15", "17", "49", "59", "60", "65", "66", "80"}


def test_each_reason_of_the_rule_refuses_a_mark(measure, capsys):
    """Each mark differs from a good one in one thing only. The heights come from the file."""
    flat = [100.0] * 9
    asked = (
        ("good", {}, flat, None),
        ("good_and_not_seen_since", {"last_seen": "1999"}, flat, None),
        ("only_seen_in_2000", {"condition": "MONUMENTED", "last_seen": "2000"}, flat, None),
        ("only_seen_in_1999", {"condition": "MONUMENTED", "last_seen": "1999"}, flat, "condition"),
        ("not_found", {"condition": "MARK NOT FOUND"}, flat, "condition"),
        ("poor", {"condition": "POOR"}, flat, "condition"),
        ("older_datum", {"datum": "NAD 83(1991)"}, flat, "other datum"),
        ("no_version_of_the_datum", {"datum": "NAD 83"}, flat, "other datum"),
        ("wall", {"setting": "32"}, flat, "not on the ground"),
        ("massive_wall", {"setting": "37"}, flat, "not on the ground"),
        ("pavement", {"setting": "31"}, flat, "not on the ground"),
        ("unspecified", {"setting": "0"}, flat, "not on the ground"),
        ("no_setting", {"setting": ""}, flat, "not on the ground"),
        ("hole", {}, [*flat[:8], -9999.0], "no height in the file"),
        ("empty_line", {}, ["", *flat[1:]], "no height in the file"),
        ("relief_10_m", {}, [*flat[:8], 110.0], None),
        ("relief_10_01_m", {}, [*flat[:8], 110.01], "steep ground"),
    )
    good = {"lat": "10.5", "lon": "-19.5", "height_m": "100.0", "datum": "NAD 83(2011)"}
    good |= {"setting": "66", "condition": "GOOD", "last_seen": "2020"}
    rows = [{"pid": name} | good | change for name, change, *_ in asked]
    lines = [",".join(rows[0]), *(",".join(row.values()) for row in rows)]
    measure.MARKS.write_text("\n".join(lines) + "\n")
    (measure.WORK / "cells").write_text("".join(f"{h}\n" for _, _, cells, _ in asked for h in cells))
    cells = measure.heights("cells", 9 * len(asked))
    found = {m["pid"]: measure.why_not(m, cells[9 * i : 9 * i + 9]) for i, m in enumerate(measure.marks())}
    assert found == {name: reason for name, _, _, reason in asked}
    # The script asks the same rule. All marks are at one place, so it ends before any miss.
    assert measure.main() == 0
    counts = {"condition": 3, "other datum": 2, "not on the ground": 5, "no height in the file": 2, "steep ground": 1}
    out = capsys.readouterr().out
    assert "17 given, 4 fit the rule" in out and f"not taken: {counts}" in out and "RESULT not known" in out


def test_it_prints_the_relief_and_the_smallest_limit(measure, monkeypatch, capsys):
    """Each mark misses by 1.2 m, and the ground at each has another relief."""
    places = (NORTH_WEST, NORTH_EAST, SOUTH_WEST, SOUTH_EAST, SOUTH_EAST)
    marks = [(f"T{i}", at, 100 + 20 * i, 1.2, 2.5 * i) for i, at in enumerate(places)]
    lines, _ = run(measure, monkeypatch, capsys, marks)
    printed = {line for line in lines if line.startswith("T")}
    assert printed == {f"T{i} +1.20 +0.50 {2.5 * i:.2f}" for i in range(5)}
    assert lines[-2] == (
        "RESULT the reader takes the file with a limit of 1.5 m, not with less. "
        "This is the largest miss, rounded up. It is no proposal for the limit."
    )


def test_it_takes_eight_in_order_and_prints_the_others(measure, monkeypatch, capsys):
    """In turn from each quarter by the ID, and not by the line of the list. The others miss by
    9 m: they are printed, and they change no result."""
    places = {
        SOUTH_WEST: ("T09", "T01", "T05", "T07"),
        SOUTH_EAST: ("T02",),
        NORTH_WEST: ("T11", "T08", "T03", "T10"),
        NORTH_EAST: ("T04", "T00", "T06"),
    }
    taken = ["T01", "T02", "T03", "T00", "T05", "T08", "T04", "T07"]
    others = ["T06", "T09", "T10", "T11"]
    marks = [
        (pid, at, 100 + 10 * int(pid[1:]), 1.2 if pid in taken else 9.0, 3.0)
        for at, pids in places.items()
        for pid in pids
    ]
    lines, known = run(measure, monkeypatch, capsys, marks)
    assert [line for line in lines if line.startswith("T")] == [
        *(f"{pid} +1.20 +0.50 3.00" for pid in taken),
        *(f"{pid} +9.00 +0.50 3.00 not taken" for pid in others),
    ]
    assert known == [100 + 10 * int(pid[1:]) for pid in taken]
    assert any(line == "MISS largest 1.20 m of the taken marks, 9.00 m of all that fit." for line in lines)


def test_the_limit_that_it_tests_is_as_decided(measure):
    assert (measure.LIMIT_M, measure.SHIFT_CELLS, measure.CELL_M) == (5.0, 5, 10.0)


PASS, OPEN = "PASS", "OPEN, no pass: "
SIDES = "a shift of 5 cells is not seen: north, south, east, west"


@pytest.mark.parametrize(
    ("misses", "more", "said"),
    [
        ({}, {}, PASS),
        ({"T1": 5.0, "T5": -5.0}, {}, PASS),
        ({"T1": 5.01}, {}, "FAIL: a taken mark misses by more than the limit"),
        ({"T1": -5.01}, {}, "FAIL: a taken mark misses by more than the limit"),
        ({}, {"fault": "missed"}, "FAIL: a taken mark misses by more than the limit"),
        ({"T9": 5.01}, {}, OPEN + "1 that fit and are not taken miss by more"),
        ({"T9": -5.01}, {}, OPEN + "1 that fit and are not taken miss by more"),
        ({"T9": 5.0}, {}, PASS),
        ({}, {"fault": "no_proof"}, OPEN + "the reader says no_proof"),
        ({}, {"sees": 6}, OPEN + SIDES),
        ({"STEEP": 40.0}, {}, PASS),
        ({"WALL": 40.0}, {}, PASS),
    ],
)
def test_what_is_a_pass(measure, monkeypatch, capsys, misses, more, said):
    """T1 to T8 are taken. T9 fits and is not taken. The steep one and the one in a wall are only
    to read."""
    places = (NORTH_WEST, NORTH_EAST, SOUTH_WEST, SOUTH_EAST)
    marks = [(f"T{i}", places[i % 4], 100 + 20 * i, misses.get(f"T{i}", 1.0), 3.0) for i in range(1, 10)]
    marks.append(("STEEP", NORTH_EAST, 500, misses.get("STEEP", 1.0), 10.5))
    marks.append(("WALL", NORTH_EAST, 600, misses.get("WALL", 1.0), 3.0))
    lines, known = run(measure, monkeypatch, capsys, marks, **more)
    assert f"WALL {misses.get('WALL', 1.0):+.2f} +0.50 3.00 not on the ground" in lines
    assert sum(line.endswith(" not taken") for line in lines) == 1 and len(known) == 8
    assert [line for line in lines if line.startswith("STEEP")] == [
        f"STEEP {misses.get('STEEP', 1.0):+.2f} +0.50 10.50 steep"
    ]
    assert lines[-1] == f"ANSWER for a limit of 5.0 m: {said}"


def test_too_few_marks_are_no_pass(measure, monkeypatch, capsys):
    marks = [(f"T{i}", NORTH_WEST, 100 + 20 * i, 1.0, 3.0) for i in range(8)]
    lines, known = run(measure, monkeypatch, capsys, marks)
    assert lines[-1] == "ANSWER OPEN, no pass: too few marks" and not known
