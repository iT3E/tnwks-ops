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
import http.server
import io
import json
import lzma
import random
import re
import subprocess
import sys
import sysconfig
import tarfile
import threading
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


def test_it_is_on_for_one_minute_of_one_day():
    """The schedule has no year, so without this it would run again each year. A run that is
    started for one day is not tried again when it fails."""
    (job,) = objects("CronJob")
    spec = job["spec"]
    assert (spec["suspend"], spec["schedule"]) == (False, "40 16 2 1 *")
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
    _, fetch, convert = pod["initContainers"]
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


def test_the_library_of_the_system_is_for_the_trees_only():
    """It comes from a pinned image of the Debian release of our image. No other step sees it."""
    (job,) = objects("CronJob")
    pod = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    system, *others = pod["initContainers"]
    assert re.fullmatch(r"docker\.io/library/httpd:[\d.]+-trixie@sha256:[0-9a-f]{64}", system["image"])
    assert system["command"] == ["/bin/sh", "/scripts/system.sh"]
    for key in ("resources", "securityContext", "volumeMounts"):
        assert system[key] == others[0][key]
    for container in (system, *others, *pod["containers"]):
        assert "LD_LIBRARY_PATH" not in {e["name"] for e in container.get("env", ())}


@pytest.mark.parametrize("is_there", [True, False])
def test_the_copy_of_the_library_never_ends_the_job(tmp_path, is_there):
    (tmp_path / "from").mkdir()
    if is_there:
        (tmp_path / "from/libexpat.so.1.2").write_bytes(b"made up")
        (tmp_path / "from/libexpat.so.1").symlink_to("libexpat.so.1.2")
    env = {"FROM": str(tmp_path / "from"), "TO": str(tmp_path / "to"), "PATH": "/usr/bin:/bin"}
    done = subprocess.run(["/bin/sh", TRY / "app/scripts/system.sh"], env=env, capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout) == (0, f"SYSTEM libexpat.so.1: {'copied' if is_there else 'not copied'}\n")
    made = tmp_path / "to/libexpat.so.1"
    assert made.exists() == is_there and not made.is_symlink()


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

    def start(libraries=True, broken=(), no_ground=(), sizes=None, tree_files=None, imports=True):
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
            if place in no_ground or (wants and place in broken):
                return False, ""
            has = wants and (spots.WORK / f"trees/{place}.trees.json").exists()
            size = sizes[place][0] + sizes[place][1] * has
            (folder / f"{place}.bin").write_bytes(random.Random(place).randbytes(size))
            (folder / f"{place}.json").write_text(json.dumps({"trees": {"cell": 5} if has else None}))
            return True, f"{place}: 1 MB\nother\n"

        monkeypatch.setattr(spots, "prepare", lambda: True)
        monkeypatch.setattr(spots, "libraries", lambda: libraries)
        monkeypatch.setattr(spots, "imports", lambda: imports)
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


def tree_file(share):
    return f'{{"share_under_trees": {share}, "photo_year": "2020"}}'


BROKEN = "the file about them is missing or broken, "


@pytest.mark.parametrize(
    ("left", "why"),
    [
        *((x, BROKEN) for x in (None, "", "{broken", "{}", "[]", "null", '{"share_under_trees": 0.2}', "[" * 200_000)),
        *((tree_file(x), "bad share\n") for x in ('"x"', "null", "true", "-0.1", "1.01", "NaN", "Infinity", "9" * 400)),
        ('{"photo_year": "2020"}', "bad share\n"),
    ],
)
def test_the_ground_comes_out_when_the_file_about_the_trees_is_bad(job, left, why):
    """The tree tool ended with 0 and left no good file. The others and RESULT come out all the same."""
    code, said, files, text = job(tree_files={"middle": left})
    assert (code, said) == (1, "2 of 3; middle: no trees")
    assert (len(files["small.bin"]), len(files["middle.bin"]), len(files["large.bin"])) == (1200, 900, 1200)
    assert f"  trees of middle: {why}" in text
    assert "  trees of large: 25.0% of the land, photos of 2020\n" in text


@pytest.mark.parametrize("fault", ["libraries", "imports"])
def test_the_ground_comes_out_also_with_no_libraries(job, fault):
    code, said, files, _ = job(**{fault: False})
    assert (code, said) == (1, "0 of 3; small: no trees; middle: no trees; large: no trees")
    assert {f"{name}.bin" for name in ALL} <= set(files)


@pytest.fixture
def module_that_needs(spots):
    """A real module for Python, with the name of one library of the system changed in it."""

    def make(name, needs):
        found = sorted(Path(sysconfig.get_config_var("DESTSHARED") or "/none").glob("_*.so"))
        found += [Path(x.origin) for x in [find_spec("yaml._yaml")] if x and x.origin]
        old = b"\0libc.so.6\0"
        bodies = (file.read_bytes() for file in found)
        body = next((b for b in bodies if b.count(old) == 1), None)
        if body is None or not Path("/usr/bin/ldd").exists():
            pytest.skip("no module here that can be changed")
        assert len(needs) == len("libc.so.6")
        (spots.WORK / "lib").mkdir(exist_ok=True)
        (spots.WORK / f"lib/{name}.so").write_bytes(body.replace(old, b"\0" + needs.encode() + b"\0"))

    return make


def test_a_missing_library_of_the_system_has_its_name_in_the_log(spots, monkeypatch, capsys, module_that_needs):
    """All of them at once in the first line, and the one that stopped the import in the last one."""
    module_that_needs("made_up", "libq.so.6")
    module_that_needs("other", "libw.so.7")
    monkeypatch.setattr(spots, "IMPORTS", ("json", "made_up"))
    assert spots.imports() is False
    first, step, why = capsys.readouterr().out.splitlines()
    assert first == "LIBRARIES that the system does not have: libq.so.6, libw.so.7"
    assert step.startswith("STEP imports: code 1, ")
    assert why == "  why: the system has no libq.so.6, at made_up"


def test_a_library_that_was_copied_is_found(spots, monkeypatch, capsys, module_that_needs):
    """LD_LIBRARY_PATH shows the folder of system.sh, to ldd as well."""
    module_that_needs("other", "libw.so.7")
    (spots.WORK / "system").mkdir()
    (spots.WORK / "system/libw.so.7").write_bytes((spots.WORK / "lib/other.so").read_bytes())
    assert "libw.so.7" not in spots.not_in_the_system()
    monkeypatch.setattr(spots, "IMPORTS", ("json",))
    assert spots.imports() is True
    assert "why:" not in capsys.readouterr().out


def test_the_imports_are_the_ones_of_the_tool(spots):
    """The import step would prove little if the tool takes one more library."""
    code = (TRY / "app/scripts/tree_cover.py").read_text()
    found = set()
    for line in re.findall(r"^(?:import|from) .+", code, re.MULTILINE):
        words = line.split()
        if words[1].split(".")[0] in {"numpy", "PIL", "rasterio"}:
            names = [f"PIL.{x.strip()}" for x in line.partition(" import ")[2].split(",")] if words[1] == "PIL" else [words[1]]
            found |= set(names)
        else:
            assert words[1].split(".")[0] in {*sys.stdlib_module_names, "ski_planner"}, line
    assert found == set(spots.IMPORTS)


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("ImportError: /x/a.so: version `GLIBC_2.99' not found (required by /x/a.so)", "a library of the system is too old, no GLIBC_2.99, at b"),
        ("ModuleNotFoundError: No module named 'c'", "ModuleNotFoundError, at b"),
    ],
)
def test_the_reason_of_an_import_that_is_no_library_of_the_system(spots, said, why):
    assert spots.why(1, ["-c"], "AT a\nAT b\n", said) == why


def test_a_place_with_no_ground(job):
    code, said, files, _ = job(no_ground=("small",))
    assert (code, said) == (1, "2 of 3; small: no ground")
    assert "small.bin" not in files


STAMP = "2027-01-02T13:26:03.123456789+00:00 stdout F "  # the longest that a cluster writes before a line


def read_from_the_end(log, tail):
    """What our log reader gives: over 4,000 characters only the first and the last 2,000. Some
    readers have the time before each line, so the line has to fit with it."""
    text = "\n".join(STAMP + line for line in log.splitlines()[-tail:])
    return text if len(text) <= 4000 else f"{text[:2000]}\n[cut]\n{text[-2000:]}"


@pytest.mark.parametrize("middle", [(900, 300), (400_000, 200_000)])
def test_each_part_can_be_read_whole_by_its_number(job, middle):
    """A part of 3,000 characters did not come back whole in run 4."""
    *_, files, log = job(sizes={"middle": middle})
    log += "END spots.py ended with code 0. The log stays for 3 hours.\n"  # as stay.py does
    (head,) = [line for line in log.splitlines() if line.startswith("EXPORT ")]
    count = int(re.search(r"(\d+) parts", head)[1])
    assert len(STAMP) == 45
    read = [read_from_the_end(log, count - i + 2).splitlines()[0][len(STAMP) :] for i in range(1, count + 1)]
    assert unpacked([head, *read]) == files
    assert count <= 520
    # Over this the reader gives nothing.
    assert sum(len(STAMP) + len(line) + 1 for line in log.splitlines()) < 1_048_576


def test_the_limit_counts_the_end_of_each_line(spots, monkeypatch):
    for run in ("land", "bare"):
        (spots.WORK / run).mkdir()
        (spots.WORK / run / "small.bin").write_bytes(random.Random(1).randbytes(30_000))
    lines = spots.lines_of(spots.pack({"small": "land"}))
    assert len(lines) > 20
    size = len("\n".join(lines) + "\n")
    for limit, chosen in ((size, {"small": "land"}), (size - 1, {})):
        monkeypatch.setattr(spots, "MOST_EXPORT", limit)
        assert spots.choose({"small": "land"})[0] == chosen


@pytest.fixture
def read_log():
    spec = spec_from_file_location("read_log", TRY / "read_log.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def reads(job):
    """What one reads of a run: an answer for each part, and one for the line EXPORT."""
    *_, files, log = job(sizes={"middle": (12_000, 300)})
    log += "END spots.py ended with code 0. The log stays for 3 hours.\n"
    count = int(re.search(r"(\d+) parts", log)[1])
    assert count > 5
    return files, log, [read_from_the_end(log, count - i + 2) for i in range(count + 1)]


def saved(folder, texts):
    files = [folder / f"read-{i}" for i in range(len(texts))]
    for file, text in zip(files, texts, strict=True):
        file.write_text(text)
    return [str(file) for file in files]


def test_the_script_puts_the_reads_together(read_log, reads, tmp_path, capsys):
    files, log, answers = reads
    assert "[cut]" in answers[1]
    (tmp_path / "odd").write_bytes(b"\xff\n")
    assert read_log.main(str(tmp_path / "with-odd"), str(tmp_path / "odd"), *saved(tmp_path, [log])) == 0
    capsys.readouterr()
    for name, texts in (("single", answers), ("whole", [log]), ("mixed", [*answers[::-1], log, answers[2]])):
        assert read_log.main(str(tmp_path / name), *saved(tmp_path, texts)) == 0
        assert {p.name: p.read_bytes() for p in (tmp_path / name).iterdir()} == files
        assert capsys.readouterr().out.endswith("all parts are there, and the SHA-256 is right\n")


def test_the_script_names_what_is_missing_or_changed(read_log, reads, tmp_path, capsys):
    _, log, _ = reads
    lines = log.splitlines()
    at = {int(x[5:9]): i for i, x in enumerate(lines) if x.startswith("PART ")}
    lines[at[2]] = lines[at[2]][:-5] + ("A" if lines[at[2]][-5] != "A" else "B") + lines[at[2]][-4:]
    lines[at[4]] = lines[at[4]][:1000]
    gone = {at[3], at[max(at)]}
    out = tmp_path / "out"
    assert read_log.main(str(out), *saved(tmp_path, ["\n".join(x for i, x in enumerate(lines) if i not in gone)])) == 1
    assert capsys.readouterr().out.splitlines() == [
        "part 2: changed or cut",
        "part 3: missing",
        "part 4: changed or cut",
        f"part {max(at)}: missing",
    ]
    assert not out.exists()


def test_the_script_takes_no_reads_of_two_runs(read_log, reads, tmp_path, capsys):
    _, log, _ = reads
    body = "QUJD"
    other = f"PART 0001 {zlib.crc32(body.encode()):08x} {body}"
    head = next(x for x in log.splitlines() if x.startswith("EXPORT "))
    wrong = head[:-1] + ("0" if head[-1] != "0" else "1")
    for texts, said in (
        ([log, other], "part 1: two different ones"),
        ([log, wrong], "2 different EXPORT lines"),
        ([other], "0 different EXPORT lines"),
        ([log.replace(head, wrong)], "each part is right, and the SHA-256 of all is not"),
        ([log, other.replace("0001", "9999")], "part 9999: more than the "),
    ):
        assert read_log.main(str(tmp_path / "out"), *saved(tmp_path, texts)) == 1
        assert said in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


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
    "ERROR: Could not install packages due to an OSError: HTTPSConnectionPool(host='x.invalid', port=443): Max retries "
    "exceeded with url: /a?sig=abc (Caused by ResponseError('too many 503 error responses'))": "the host says 503",
    "error: incomplete-download\n\n× Download failed because not enough bytes\n  URL: https://x.invalid/a": "the download broke off",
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


@pytest.mark.skipif(find_spec("pip") is None, reason="this Python has no pip")
@pytest.mark.parametrize(("path", "kind"), [("503", "the host says 503"), ("cut", "the download broke off")])
def test_a_busy_host_and_a_broken_download(spots, monkeypatch, tmp_path, capsys, path, kind):
    """With the real pip, because its words are not the same as for a 404."""

    class Host(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.send_response(503 if path == "503" else 200)
            self.send_header("Content-Length", "0" if path == "503" else "500000")
            self.end_headers()
            if path == "cut":
                self.wfile.write(b"x" * 1000)
            self.close_connection = True

    monkeypatch.setattr(spots, "SCRIPTS", tmp_path)
    for name in ("PIP_RETRIES", "PIP_RESUME_RETRIES"):
        monkeypatch.setenv(name, "0")
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Host) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}/{path}/made_up-1.0-py3-none-any.whl?sig=abc"
        (tmp_path / "libraries.txt").write_text(f"{address} --hash=sha256:{64 * '0'}\n")
        assert spots.libraries() is False
        server.shutdown()
    said = capsys.readouterr().out
    assert re.search(rf"^  why: {kind}(, at made[-_]up)?$", said, re.MULTILINE), said
    assert "sig=" not in said


@pytest.mark.parametrize("code", [0, 1])
def test_a_byte_that_is_no_text_does_not_end_the_script(spots, capsys, code):
    """In run() itself, so no RESULT and no EXPORT would come, and the ground would be lost."""
    tool = (
        "import os; os.write(1, b'small: \\xff\\xfe\\nPEAK 2048\\nPEAK \\xff\\n');"
        f"os.write(2, b'a\\xff\\nOSError: \\xff\\n'); os._exit({code})"
    )
    good, out = spots.run("trees", ["-c", tool])
    assert good is (code == 0)
    assert out.startswith("small: \ufffd\ufffd\n")
    said = capsys.readouterr().out
    assert said.startswith(f"STEP trees: code {code}, ") and "most memory 2 MiB\n" in said
    assert said.endswith("  why: OSError\n") == (code == 1)


def test_all_places_come_out_when_each_step_writes_odd_bytes(spots, monkeypatch, capsys):
    """The whole way with real processes: the tree tool ends well, and its bytes are no text."""
    (spots.WORK / "elevation.json").touch()
    ground = """
import json, pathlib, sys
out, place = pathlib.Path(sys.argv[sys.argv.index("--out") + 1]), sys.argv[-1]
out.mkdir(exist_ok=True); (out / f"{place}.bin").write_bytes(b"x")
(out / f"{place}.json").write_text(json.dumps({"trees": None}))
sys.stdout.buffer.write(place.encode() + b": \\xff\\n")
"""
    odd = "import os; os.write(1, b'\\xff\\n'); os.write(2, b'\\xff\\n')"
    monkeypatch.setattr(spots, "prepare", lambda: True)
    monkeypatch.setattr(spots, "libraries", lambda: True)
    monkeypatch.setattr(spots, "IMPORT", odd)

    def tool(what, name, *rest, **env):
        return spots.run(what, ["-c", odd if name.endswith(".py") else ground, *rest], **env)

    monkeypatch.setattr(spots, "tool", tool)
    assert spots.main() == 1
    lines = capsys.readouterr().out.splitlines()
    assert "  small: \ufffd" in lines
    assert "RESULT in the files: ground 3 of 3, trees 0 of 3; small: no trees; middle: no trees; large: no trees" in lines
    assert {f"{name}.bin" for name in ALL} <= set(unpacked(lines))


def test_a_year_that_cannot_be_written_does_not_end_the_script(spots):
    (spots.WORK / "trees").mkdir()
    (spots.WORK / "trees/small.trees.json").write_text(r'{"share_under_trees": 0.2, "photo_year": "\ud800\n2020"}')
    assert spots.fault_of_trees("small") == ("20.0% of the land, photos of ??2020", False)


def test_a_folder_in_place_of_the_file_about_the_trees(spots, monkeypatch, capsys):
    (spots.WORK / "trees/small.trees.json").mkdir(parents=True)
    monkeypatch.setattr(spots, "tool", lambda *_, **__: (True, ""))
    assert spots.trees("small") is False
    assert "missing or broken, IsADirectoryError" in capsys.readouterr().out


def test_a_crash_has_its_code_in_the_reason(spots, capsys):
    code = "import os, signal; print('AT rasterio', flush=True); os.kill(os.getpid(), signal.SIGKILL)"
    assert spots.run("imports", ["-c", code])[0] is False
    assert capsys.readouterr().out.endswith("  why: no reason given, code -9, at rasterio\n")


def test_only_the_steps_for_the_trees_see_the_library(spots, monkeypatch):
    """The folder is the one that system.sh fills, and both steps run with the same settings."""
    source = (TRY / "app/scripts/spots.py").read_text()
    (to,) = re.findall(r'^to="\$\{TO:-(.+)\}"$', (TRY / "app/scripts/system.sh").read_text(), re.MULTILINE)
    assert 'WORK = Path("/work")\n' in source
    assert Path("/work") / Path(spots.for_the_trees()["LD_LIBRARY_PATH"]).relative_to(spots.WORK) == Path(to)
    steps = {}

    def run(what, command, **env):
        steps[what] = (env, command)
        return True, ""

    monkeypatch.setattr(spots, "run", run)
    spots.libraries()
    spots.imports()
    spots.trees("small")
    spots.ground("small", "bare")
    spots.ground("small", "land", "--trees", spots.WORK / "trees")
    with_it = {what for what, (env, _) in steps.items() if "LD_LIBRARY_PATH" in env}
    assert len(steps) == 5 and with_it == {"imports", "trees of small"}
    assert steps["imports"][0] == steps["trees of small"][0] == spots.for_the_trees()
    assert steps["imports"][0]["OPENBLAS_NUM_THREADS"] == "1"
    for what in with_it:
        assert steps[what][1][:3][2] == spots.MOST_HEAP


def test_the_import_step_has_the_memory_limit_of_the_trees(spots, monkeypatch, capsys):
    monkeypatch.setattr(spots, "MOST_HEAP", 200 * 2**20)
    (spots.WORK / "lib").mkdir()
    (spots.WORK / "lib/too_much.py").write_text("x = bytearray(300 * 2**20)\n")
    monkeypatch.setattr(spots, "IMPORTS", ("json", "too_much"))
    assert spots.imports() is False
    assert "  why: MemoryError, at too_much\n" in capsys.readouterr().out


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
