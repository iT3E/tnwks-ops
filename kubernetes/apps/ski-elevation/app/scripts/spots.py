"""Make the 3D ground of three invented places with the command of the app, and print what it took.

The steps are the ones of docs/spot-ground.md in tnwks-ski-planner: the file of the USGS in metres
(convert.sh), the list with its known points and its source, the trees, and then the command. The
ground is real and public. The places, their lines and their names are invented (places.json).

The list of the app takes points in two states only, and this tile is in neither. So each step
here sets those two numbers in its own process. That changes nothing in the app.
"""

import base64
import hashlib
import io
import json
import lzma
import math
import os
import subprocess
import sys
import tarfile
import time
import zlib
from pathlib import Path

import measure

SCRIPTS = Path("/scripts")
WORK = Path("/work")
LAT, LON = (37.0, 38.0), (-108.0, -107.0)
EDGE = 0.01  # degrees. So far from the edge of the tile, each cell has its four neighbours
# The heap of one step. Over it the step fails alone. Over the limit of the container, the cluster
# would end all of it, and the log with it.
MOST_HEAP = 1600 * 2**20
MOST_S = 600  # for one step
PART = 3000  # characters. One read of the log gives 4,000
MOST_EXPORT = 1_000_000  # bytes, so at most 445 parts

# What runs one tool of the app, and prints the most memory of this process alone.
CHILD = """
import re, resource, runpy, sys
from ski_planner import places
heap, lat, lon, tool, *rest = sys.argv[1:]
resource.setrlimit(resource.RLIMIT_DATA, (int(heap), int(heap)))
places.LAT, places.LON = (tuple(map(float, x.split("/"))) for x in (lat, lon))
sys.argv = [tool, *rest]
try:
    if tool.endswith(".py"):
        runpy.run_path(tool, run_name="__main__")
    else:
        runpy.run_module(tool, run_name="__main__", alter_sys=True)
finally:
    with open("/proc/self/status") as file:
        print("PEAK", re.search("VmHWM:[^0-9]+([0-9]+)", file.read()).group(1), flush=True)
"""


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def run(what: str, command: list, **env: str) -> tuple[bool, str]:
    """One step. Its text goes back, and never into the log: a fault of the photo server can have
    a signed address in it."""
    start = time.monotonic()
    try:
        done = subprocess.run(
            [sys.executable, *map(str, command)],
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            timeout=MOST_S,
            check=False,
        )
        code, out, said = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired:
        code, out, said = "time", "", ""
    peak = [line.split()[1] for line in out.splitlines() if line.startswith("PEAK ")]
    most = f"{int(peak[-1]) // 1024} MiB" if peak else "not known"
    print(f"STEP {what}: code {code}, {time.monotonic() - start:.1f} s, most memory {most}", flush=True)
    if code:
        last = (said.strip().splitlines() or [""])[-1]
        # The command says "ID: no view, reason". Of all others only the kind of the fault.
        print(f"  why: {last if ': no view, ' in last else last.split(':')[0][:80]}")
    return code == 0, out


def tool(what: str, name: str, *rest, **env: str) -> tuple[bool, str]:
    """A tool of the app, in a process of its own."""
    limits = [MOST_HEAP, *("/".join(map(str, x)) for x in (LAT, LON))]
    return run(what, ["-c", CHILD, *limits, name, *rest], **env)


def prepare() -> bool:
    """The list of the elevation files with its known points, and the source of the file."""
    given = measure.marks()

    def heights(name: str, count: int) -> list[float]:
        # The tile marks a hole with its own number, far under each real height.
        return [math.nan if h < -1000 else h for h in measure.heights(name, count)]

    cells = heights("cells", 9 * len(given))
    good = [
        {**m, "line": i} for i, m in enumerate(given) if not measure.why_not(m, cells[9 * i : 9 * i + 9])
    ]
    taken = measure.pick(good, measure.middle_of(os.environ["TILE_URL"]))
    if not measure.is_enough(taken):
        print("RESULT not known: too few marks fit the rule")
        return False
    converted = heights("converted", len(given))
    misses = [abs(converted[m["line"]] - float(m["height_m"])) for m in taken]
    print(f"MARKS {len(given)} given, {len(good)} fit the rule, {len(taken)} taken, largest miss {max(misses):.2f} m")
    found = sha256(WORK / "utm.tif")
    (west, east), (south, north) = LON, LAT
    listed = {
        "file": "utm.tif",
        "sha256": found,
        "box": [west + EDGE, south + EDGE, east - EDGE, north - EDGE],
        "known": [
            {
                "lon": float(m["lon"]),
                "lat": float(m["lat"]),
                "height_m": float(m["height_m"]),
                "datum": "NAD83(2011)",
            }
            for m in taken
        ],
        "stated": {"height_unit": "m"},
    }
    day = os.environ["TILE_URL"].rsplit("_", 1)[1].removesuffix(".tif")
    source = {
        "title": "USGS 3DEP, 1/3 arc-second",
        "url": os.environ["TILE_URL"],
        "date": f"{day[:4]}-{day[4:6]}-{day[6:]}",
    }
    (WORK / "elevation.json").write_text(json.dumps({"schema": 1, "files": [listed]}))
    (WORK / "sources.json").write_text(json.dumps({"schema": 1, "files": {found: source}}))
    return True


def libraries() -> bool:
    """What the tool for the trees needs, each file with its SHA-256, and no search for others."""
    (WORK / "tmp").mkdir(exist_ok=True)
    options = "--no-deps --no-index --only-binary=:all: --require-hashes --no-cache-dir --disable-pip-version-check"
    target = ["--target", WORK / "lib", "-r", SCRIPTS / "libraries.txt"]
    return run("libraries", ["-m", "pip", "install", *options.split(), *target], TMPDIR=str(WORK / "tmp"))[0]


def trees(place: str) -> bool:
    path = os.pathsep.join(filter(None, (os.environ.get("PYTHONPATH"), str(WORK / "lib"))))
    done, _ = tool(
        f"trees of {place}",
        str(SCRIPTS / "tree_cover.py"),
        *(place, "--places", SCRIPTS / "places.json", "--out", WORK / "trees"),
        PYTHONPATH=path,
        OPENBLAS_NUM_THREADS="1",
        GDAL_CACHEMAX="64",
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    )
    if done:
        about = json.loads((WORK / f"trees/{place}.trees.json").read_text())
        print(f"  trees of {place}: {about['share_under_trees']:.1%} of the land, photos of {about['photo_year']}")
    return done


def ground(place: str, out: str, *more) -> bool:
    """The command of the app. A code of 0 means that the check of the elevation file passed too."""
    inputs = ("--places", SCRIPTS / "places.json", "--elevation", WORK / "elevation.json")
    inputs += ("--sources", WORK / "sources.json", "--out", WORK / out)
    done, said = tool(f"ground of {place} ({out})", "ski_planner.spot_ground", *inputs, *more, place)
    for line in said.splitlines():
        if line.startswith(f"{place}: "):
            print(f"  {line}")
    return done


def files_of(out: str, place: str) -> list[Path]:
    return sorted((WORK / out).glob(f"{place}.*"))


def pack(out: str, names: list[str]) -> bytes:
    """The files of these places. The same files give the same bytes."""
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for path in [WORK / out / "index.json", *(f for name in names for f in files_of(out, name))]:
            about = tarfile.TarInfo(path.name)
            about.size = path.stat().st_size
            with path.open("rb") as file:
                tar.addfile(about, file)
    return lzma.compress(body.getvalue())


def export(out: str, names: list[str]) -> None:
    """The folder as numbered lines, to put together again from the log (docs/apps/ski-elevation.md)."""
    taken, body = [], b""
    for name in names:
        if len(more := pack(out, [*taken, name])) <= MOST_EXPORT:
            taken, body = [*taken, name], more
    text = base64.b64encode(body).decode()
    parts = [text[i : i + PART] for i in range(0, len(text), PART)]
    print(f"EXPORT {', '.join(taken) or 'nothing'}: {len(body)} bytes, {len(parts)} parts, sha256 {hashlib.sha256(body).hexdigest()}")
    for i, part in enumerate(parts, 1):
        print(f"PART {i:04} {zlib.crc32(part.encode()):08x} {part}")


def main() -> int:
    names = [p["id"] for p in json.loads((SCRIPTS / "places.json").read_text())["places"]]
    if not prepare():
        return 1
    # The ground first, so that its numbers are there also when the trees fail.
    made = [name for name in names if ground(name, "bare")]
    (WORK / "trees").mkdir(exist_ok=True)  # the command wants the folder, also with no trees in it
    has_trees = [name for name in made if trees(name)] if libraries() else []
    both = [
        ground(name, out, "--trees", WORK / "trees") for name in made for out in ("land", "again")
    ]
    last, other = ("land", "again") if all(both) else ("bare", "bare")
    print(f"FILES are of the run {last!r}")
    for name in made:
        for file in files_of(last, name):
            body = file.read_bytes()
            packed = len(zlib.compress(body, 6))
            is_same = (WORK / other / file.name).read_bytes() == body if last != other else "not known"
            print(f"FILE {file.name}: {len(body)} bytes, {packed} compressed, the same two times: {is_same}")
    used = subprocess.run(["du", "-sk", WORK], capture_output=True, text=True, check=False).stdout.split()
    print(f"DISK {used[0] if used else 'not known'} KiB")
    for name in ("memory.peak", "memory.max", "memory.events"):
        try:
            print(f"{name}: {' '.join(Path('/sys/fs/cgroup', name).read_text().split())}")
        except OSError:
            print(f"{name}: not known")
    print(f"RESULT ground {len(made)} of {len(names)}, trees {len(has_trees)} of {len(names)}")
    if made:
        export(last, made)
    return 0 if all(both) and len(made) == len(has_trees) == len(names) else 1


if __name__ == "__main__":
    sys.exit(main())
