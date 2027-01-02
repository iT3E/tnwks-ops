"""Make the 3D ground of three invented places with the command of the app, and print what it took.

The steps are the ones of docs/spot-ground.md in tnwks-ski-planner: the file of the USGS in metres
(convert.sh), the list with its known points and its source, the trees, and then the command. The
ground is real and public. The places, their lines and their names are invented (places.json).

The list of the app takes points in its own area only, and this tile is outside it. So each step
here sets an other area in its own process. That changes nothing in the app, and a pass does not
show that the command takes this tile without that.
"""

import base64
import contextlib
import hashlib
import io
import json
import lzma
import math
import os
import re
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
# Characters. One read of the log shows the first 2,000 of the line that it starts with, so a line
# stays under that with its number and its CRC-32.
PART = 1800
# Characters of all numbered lines. The whole log stays under 1 MB: the rest is for the other lines and
# for the time that the cluster writes before each one.
MOST_EXPORT = 940_000
NO_ROOM = "the log is full"
# What pip says, in this order, and the kind that the log gets. Its own text has addresses.
PIP = (
    (r"DO NOT MATCH THE HASHES", "wrong hash"),
    (r"HTTP error 404", "not found"),
    (r"HTTP error (\d{3})|too many (\d{3}) error responses", "the host says {}"),
    (r"not a supported wheel", "not for this Python"),
    (r"No space left", "the disk is full"),
    (r"(?i)certificate", "the certificate is not good"),
    (r"(?i)timed out|timeout", "no answer in time"),
    (r"(?i)failed to connect|connection-failed|failed to establish|connection broken|name resolution", "no connection"),
    (r"incomplete-download|IncompleteRead", "the download broke off"),
)

# What tree_cover.py imports beside the app and Python itself.
IMPORTS = ("numpy", "PIL.Image", "PIL.ImageFilter", "rasterio", "rasterio.enums", "rasterio.transform", "rasterio.vrt")
IMPORT = """
import importlib, resource, sys
heap, *names = sys.argv[1:]
resource.setrlimit(resource.RLIMIT_DATA, (int(heap), int(heap)))
for name in names:
    print("AT", name, flush=True)
    importlib.import_module(name)
"""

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


def why(code: int | str, command: list, out: str, said: str) -> str:
    """The reason of a fault with no address in it."""
    if code == "time":
        return f"more than {MOST_S} s"
    if "pip" in command:
        found = ((re.search(words, said), kind) for words, kind in PIP)
        found = ((hit, kind) for hit, kind in found if hit)
        kind = next((kind.format(*filter(None, hit.groups())) for hit, kind in found), "an other fault of pip")
        names = re.findall(r"^Collecting ([\w.-]+)", out, re.MULTILINE)
        return f"{kind}, at {names[-1]}" if names else kind
    at = "".join(f", at {name}" for name in re.findall(r"^AT (.+)", out, re.MULTILINE)[-1:])
    if hit := re.search(r"(lib[\w.+-]+): cannot open shared object file", said):
        return f"the system has no {hit[1]}{at}"
    if hit := re.search(r"version .([\w.]+). not found", said):
        return f"a library of the system is too old, no {hit[1]}{at}"
    last = (said.strip().splitlines() or [""])[-1]
    # The command says "ID: no view, reason". Of all others only the kind of the fault.
    if not last:  # a crash ends a process with no words
        return f"no reason given, code {code}{at}"
    return last if ": no view, " in last else last.split(":")[0][:80] + at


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
            errors="replace",  # one odd byte of a tool must not end this script
            timeout=MOST_S,
            check=False,
        )
        code, out, said = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired:
        code, out, said = "time", "", ""
    peak = re.findall(r"^PEAK (\d+)$", out, re.MULTILINE | re.ASCII)
    most = f"{int(peak[-1]) // 1024} MiB" if peak else "not known"
    print(f"STEP {what}: code {code}, {time.monotonic() - start:.1f} s, most memory {most}", flush=True)
    if code:
        print(f"  why: {why(code, command, out, said)}", flush=True)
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


def for_the_trees() -> dict[str, str]:
    """Where the libraries are, and how they run. Only the steps for the trees get this, the one that
    tries the imports too, and nothing else of the job."""
    path = os.pathsep.join(filter(None, (os.environ.get("PYTHONPATH"), str(WORK / "lib"))))
    return {
        "PYTHONPATH": path,
        "LD_LIBRARY_PATH": str(WORK / "system"),
        "OPENBLAS_NUM_THREADS": "1",
        "GDAL_CACHEMAX": "64",
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    }


def not_in_the_system() -> str:
    """All libraries that some file of ours needs and nobody has, and not only the first one."""
    files = sorted(str(p) for p in (WORK / "lib").rglob("*.so*") if p.is_file())
    try:
        said = subprocess.run(
            ["ldd", *files],
            env={**os.environ, **for_the_trees()},
            capture_output=True,
            text=True,
            errors="replace",
            timeout=120,
            check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return "not known"
    ours = {Path(file).name for file in files}
    missing = sorted({*re.findall(r"^\s*(lib[\w.+-]+) => not found", said, re.MULTILINE)} - ours)
    return ", ".join(missing) or ("none" if " => " in said else "not known")


def imports() -> bool:
    """Right after the libraries came, so that a fault here is not taken for one of the photos."""
    print(f"LIBRARIES that the system does not have: {not_in_the_system()}")
    return run("imports", ["-c", IMPORT, MOST_HEAP, *IMPORTS], **for_the_trees())[0]


def fault_of_trees(place: str) -> tuple[str, bool]:
    """What the log says about the trees, and if it is a fault."""
    try:
        about = json.loads((WORK / f"trees/{place}.trees.json").read_text())
        share, year = about.get("share_under_trees"), about["photo_year"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as fault:
        return f"the file about them is missing or broken, {type(fault).__name__}", True
    if type(share) not in (int, float) or not 0 <= share <= 1:
        return "bad share", True
    return f"{share:.1%} of the land, photos of {re.sub('[^ -~]', '?', str(year)[:20])}", False


def trees(place: str) -> bool:
    done, _ = tool(
        f"trees of {place}",
        str(SCRIPTS / "tree_cover.py"),
        *(place, "--places", SCRIPTS / "places.json", "--out", WORK / "trees"),
        **for_the_trees(),
    )
    if done:
        said, is_fault = fault_of_trees(place)
        print(f"  trees of {place}: {said}")
        done = not is_fault
    if not done:  # so the command makes this place with no trees, and the others keep theirs
        with contextlib.suppress(OSError):  # if it stays, the command refuses it
            (WORK / f"trees/{place}.trees.json").unlink()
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


def pack(chosen: dict[str, str]) -> bytes:
    """The files of these places, each from its run. The same files give the same bytes."""
    files = {"index.json": json.dumps(sorted(chosen)).encode()}
    files |= {f.name: f.read_bytes() for name, out in chosen.items() for f in files_of(out, name)}
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in files.items():
            about = tarfile.TarInfo(name)
            about.size = len(content)
            tar.addfile(about, io.BytesIO(content))
    return lzma.compress(body.getvalue())


def lines_of(body: bytes) -> list[str]:
    text = base64.b64encode(body).decode()
    parts = [text[i : i + PART] for i in range(0, len(text), PART)]
    return [f"PART {i:04} {zlib.crc32(part.encode()):08x} {part}" for i, part in enumerate(parts, 1)]


def choose(runs: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """What fits into the log, and why something is not there. A place that does not fit loses its
    trees first. With no trees it is the one of the run "bare"."""
    chosen, missing = {}, {}
    for name, run_of_it in runs.items():
        for out in dict.fromkeys((run_of_it, "bare")):
            lines = lines_of(pack({**chosen, name: out}))
            if sum(len(line) + 1 for line in lines) <= MOST_EXPORT:
                chosen[name] = out
                break
            missing[name] = f"no trees, {NO_ROOM}" if out != "bare" else f"left out, {NO_ROOM}"
    return chosen, missing


def has_trees(out: str, name: str) -> bool:
    """From the file itself, and not from what a step said."""
    return json.loads((WORK / out / f"{name}.json").read_text())["trees"] is not None


def main() -> int:
    names = [p["id"] for p in json.loads((SCRIPTS / "places.json").read_text())["places"]]
    if not prepare():
        return 1
    # The ground first, so that its numbers are there also when the trees fail.
    made = [name for name in names if ground(name, "bare")]
    (WORK / "trees").mkdir(exist_ok=True)  # the command wants the folder, also with no trees in it
    if libraries() and imports():
        for name in made:
            trees(name)
    runs = {}
    for name in made:
        both = [ground(name, out, "--trees", WORK / "trees") for out in ("land", "again")]
        runs[name] = "land" if all(both) else "bare"
        for file in files_of(runs[name], name):
            body = file.read_bytes()
            packed = len(zlib.compress(body, 6))
            is_same = (WORK / "again" / file.name).read_bytes() == body if all(both) else "not known"
            print(f"FILE {file.name}: {len(body)} bytes, {packed} compressed, the same two times: {is_same}")
    used = subprocess.run(["du", "-sk", WORK], capture_output=True, text=True, errors="replace", check=False).stdout.split()
    print(f"DISK {used[0] if used else 'not known'} KiB")
    for name in ("memory.peak", "memory.max", "memory.events"):
        try:
            print(f"{name}: {' '.join(Path('/sys/fs/cgroup', name).read_text().split())}")
        except OSError:
            print(f"{name}: not known")
    chosen, missing = choose(runs)
    wooded = [name for name, out in chosen.items() if has_trees(out, name)]
    for name in names:
        if name not in made:
            missing[name] = "no ground"
        elif name not in wooded:
            missing.setdefault(name, "no trees")
    print(f"RESULT in the files: ground {len(chosen)} of {len(names)}, trees {len(wooded)} of {len(names)}", end="")
    print("".join(f"; {name}: {reason}" for name, reason in missing.items()))
    body = pack(chosen)
    lines = lines_of(body) if chosen else []
    print(
        f"EXPORT {', '.join(chosen) or 'nothing'}: {len(body)} bytes, {len(lines)} parts, "
        f"sha256 {hashlib.sha256(body).hexdigest()}"
    )
    print("\n".join(lines))
    return 0 if len(chosen) == len(wooded) == len(names) else 1


if __name__ == "__main__":
    sys.exit(main())
