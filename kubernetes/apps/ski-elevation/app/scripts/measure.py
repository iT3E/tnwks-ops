"""Pick survey marks by a fixed rule, print how far the file misses them, and try the
reader of the app. It judges nothing: the limit is not decided.

The rule is in docs/apps/ski-elevation.md. The marks are picked before a miss is
computed, and no mark is taken out because it misses.
"""

import csv
import math
import os
import re
import resource
import sys
import time
from pathlib import Path

WORK = Path("/work")
MARKS = Path("/scripts/marks.csv")
MOST_MARKS = 8
LEAST_MARKS = 5
LEAST_QUARTERS = 3
MOST_RELIEF_M = 10.0  # between the lowest and the highest of the 3 x 3 cells
# Between the lowest and the highest mark, so that they are not all at one height. This is our
# own number for this try, with no source.
LEAST_SPREAD_M = 50.0
SEEN_SINCE = 2000
NO_DATA = -9999.0

# From ITRF2014 to NAD 83 (2011) at 2010.0, EPSG 8970: metres, thousandths of a second of
# arc, and parts per billion. WGS 84 is ITRF2014 to some centimetres. The reader of the app
# uses the same numbers, the other way.
MOVE = (1.0053, -1.90921, -0.54157)
TURN = tuple(math.radians(x / 3_600_000) for x in (26.78138, -0.42027, 10.93206))
GROW = 0.36891e-9
RADIUS = 6378137.0
FLAT = 1 / 298.257223563  # the two ellipsoids differ by 0.1 mm


def marks() -> list[dict]:
    with MARKS.open(newline="") as file:
        return list(csv.DictReader(line for line in file if not line.startswith("#")))


def heights(name: str, count: int) -> list[float]:
    """One number for each line, NaN for a place with no height."""
    lines = (WORK / name).read_text().splitlines()
    if len(lines) != count:
        raise SystemExit(f"BROKEN: {name} has {len(lines)} lines, expected {count}")
    found = [float(line) if line.strip() else math.nan for line in lines]
    return [math.nan if h == NO_DATA else h for h in found]


def why_not(mark: dict, cells: list[float]) -> str | None:
    """Why the rule does not take a mark. It never looks at the height of the mark."""
    if mark["on_structure"] != "no":
        return "on a structure"
    is_seen = mark["condition"] == "MONUMENTED" and int(mark["last_seen"]) >= SEEN_SINCE
    if not (mark["condition"] == "GOOD" or is_seen):
        return "condition"
    if any(map(math.isnan, cells)):
        return "no height in the file"
    if max(cells) - min(cells) > MOST_RELIEF_M:
        return "steep ground"
    return None


def pick(good: list[dict], middle: tuple[float, float]) -> list[dict]:
    """In turn from each quarter of the tile, in the order of the PID."""
    quarters: dict[tuple[bool, bool], list[dict]] = {}
    for mark in sorted(good, key=lambda m: m["pid"]):
        quarter = (float(mark["lat"]) >= middle[1], float(mark["lon"]) >= middle[0])
        quarters.setdefault(quarter, []).append(mark)
    taken = []
    while len(taken) < MOST_MARKS and any(quarters.values()):
        for quarter in sorted(quarters):
            if quarters[quarter] and len(taken) < MOST_MARKS:
                taken.append({**quarters[quarter].pop(0), "quarter": quarter})
    return taken


def is_enough(taken: list[dict]) -> bool:
    high = [float(m["height_m"]) for m in taken]
    return (
        len(taken) >= LEAST_MARKS
        and len({m["quarter"] for m in taken}) >= LEAST_QUARTERS
        and max(high) - min(high) >= LEAST_SPREAD_M
    )


def middle_of(address: str) -> tuple[float, float]:
    """The name has the north west corner, for example n10w020."""
    north, west = map(int, re.search(r"_n(\d\d)w(\d\d\d)_", address).groups())
    return -west + 0.5, north - 0.5


def to_wgs84(lon: float, lat: float) -> tuple[float, float]:
    """A position in NAD 83 (2011) as WGS 84. At the marks this is about 1.3 m to the west and
    0.4 m to the north. The height does not change it, and it does not change the height."""
    a, b = math.radians(lon), math.radians(lat)
    square = FLAT * (2 - FLAT)
    normal = RADIUS / math.sqrt(1 - square * math.sin(b) ** 2)
    x, y = normal * math.cos(b) * math.cos(a), normal * math.cos(b) * math.sin(a)
    z = normal * (1 - square) * math.sin(b)
    (mx, my, mz), (rx, ry, rz) = MOVE, TURN
    # NAD 83 less WGS 84, so it is taken off.
    dx = mx + GROW * x + rz * y - ry * z
    dy = my + GROW * y - rz * x + rx * z
    dz = mz + GROW * z + ry * x - rx * y
    east = -math.sin(a) * dx + math.cos(a) * dy
    north = -math.sin(b) * (math.cos(a) * dx + math.sin(a) * dy) + math.cos(b) * dz
    along = normal * (1 - square) / (1 - square * math.sin(b) ** 2)
    return lon - math.degrees(east / (normal * math.cos(b))), lat - math.degrees(north / along)


def try_reader(taken: list[dict], middle: tuple[float, float]) -> int:
    """The smallest limit, in steps of 0.5 m, with which the app takes the file."""
    try:
        from ski_planner import elevation_file as ef
    except ImportError:
        print("WAITS: this release of the app has no elevation_file")
        return 1
    # The reader takes a mark as WGS 84. GDAL has compared them in NAD 83 (2011) before.
    known = [ef.KnownPoint(*to_wgs84(float(m["lon"]), float(m["lat"])), float(m["height_m"])) for m in taken]
    stated = ef.Stated(height_unit=ef.METRES)
    lon, lat = middle

    def load(limit_m: float, wide: float, high: float):
        box = (lon - wide, lat - high, lon + wide, lat + high)
        return ef.load(WORK / "utm.tif", known, limit_m, stated, box)

    last = None
    for step in range(1, 101):
        fault = load(step / 2, 0.005, 0.005).fault
        if fault != last:
            print(f"reader: with {step / 2} m: {fault or 'takes the file'}")
        last = fault
        if fault is None:
            break
    else:
        print("RESULT the reader does not take the file")
        return 0
    start = time.monotonic()
    fault = load(step / 2, 0.135, 0.108).fault  # a square of 24 km
    most = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    print(f"reader: 24 km: {fault or 'good'}, {time.monotonic() - start:.0f} s, {most} MiB")
    print(f"RESULT the reader takes the file with a limit of {step / 2} m, not with less")
    return 0


def main() -> int:
    given = marks()
    cells = heights("cells", 9 * len(given))
    good, out = [], {}
    for i, mark in enumerate(given):
        reason = why_not(mark, cells[9 * i : 9 * i + 9])
        if reason:
            out[reason] = out.get(reason, 0) + 1
        else:
            good.append({**mark, "line": i})
    middle = middle_of(os.environ["TILE_URL"])
    taken = pick(good, middle)
    print(f"marks: {len(given)} given, {len(good)} fit the rule, {len(taken)} taken; not taken: {out}")
    if not is_enough(taken):
        print("RESULT not known: too few marks fit the rule")
        return 0
    converted, original = heights("converted", len(given)), heights("original", len(given))
    print("pid, file minus mark in m: after the conversion, in the tile itself")
    for mark in taken:
        height = float(mark["height_m"])
        print(f"{mark['pid']} {converted[mark['line']] - height:+.2f} {original[mark['line']] - height:+.2f}")
    most = max(abs(converted[m["line"]] - float(m["height_m"])) for m in taken)
    print(f"MISS largest {most:.2f} m. No limit is decided, so this is no pass and no fail.", flush=True)
    return try_reader(taken, middle)


if __name__ == "__main__":
    sys.exit(main())
