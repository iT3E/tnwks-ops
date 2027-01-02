"""Pick survey marks by a fixed rule, print how far the file misses them, try the reader of
the app, and say if the limit that we test holds.

The rules are in docs/apps/ski-elevation.md. The marks are picked before a miss is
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
# Between the lowest and the highest of the 3 x 3 cells. With cells of 10 m this takes slopes up to
# 27 degrees. It was decided before any miss was known.
MOST_RELIEF_M = 10.0
# Between the lowest and the highest mark, so that they are not all at one height. This is our
# own number for this try, with no source.
LEAST_SPREAD_M = 50.0
SEEN_SINCE = 2000
NO_DATA = -9999.0
# The limit that this run tests. It was decided after the first tile, before any miss of this one
# was known. If a mark misses by more, we look for the cause and do not raise it.
LIMIT_M = 5.0
CELL_M = 10.0
SHIFT_CELLS = 5  # the shift that the reader of the app must see
SIDES = {"north": (0, 1), "south": (0, -1), "east": (1, 0), "west": (-1, 0)}
STEEP = "steep ground"
BUILT = "not on the ground"
# Where a mark is set, by the codes of the survey: in the ground or in natural rock. A mark in a
# wall, a bridge or an other built thing can stand above the ground, and then its height is not the
# one of the ground. A code that is not here is out, and so is a mark with none.
ON_THE_GROUND = frozenset(("4", "7", "9", "15", "17", "49", "59", "60", "65", "66", "80"))
DATUM = "NAD 83(2011)"  # the system of the tile, by our assumption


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


def relief(cells: list[float]) -> float:
    return max(cells) - min(cells)


def why_not(mark: dict, cells: list[float]) -> str | None:
    """Why the rule does not take a mark. It never looks at the height of the mark."""
    if mark["datum"] != DATUM:
        return "other datum"
    if mark["setting"] not in ON_THE_GROUND:
        return BUILT
    is_seen = mark["condition"] == "MONUMENTED" and int(mark["last_seen"]) >= SEEN_SINCE
    if not (mark["condition"] == "GOOD" or is_seen):
        return "condition"
    if any(map(math.isnan, cells)):
        return "no height in the file"
    if relief(cells) > MOST_RELIEF_M:
        return STEEP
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


def moved(mark: dict, east_m: float, north_m: float) -> dict:
    """The same mark at another place. For the reader this is a file that is shifted the other
    way. The lengths of a degree are good to less than 1 m here."""
    lat = math.radians(float(mark["lat"]))
    north = 111132.95 - 559.85 * math.cos(2 * lat)
    east = 111412.84 * math.cos(lat) - 93.5 * math.cos(3 * lat)
    return {**mark, "lon": float(mark["lon"]) + east_m / east, "lat": float(mark["lat"]) + north_m / north}


def try_reader(ef, taken: list[dict], middle: tuple[float, float]) -> tuple[str | None, dict[str, str | None]]:
    """What the app says with the limit that we test: of the file, and of the marks 50 m to each
    side. The app has no limit (LIMIT_M is None), so this process sets one, as the tests of the
    app do. That changes nothing in the app."""
    if ef.LIMIT_M is not None:
        print(f"the app has a limit now: {ef.LIMIT_M} m")
    lon, lat = middle

    def load(limit_m: float, those: list[dict], wide: float = 0.005, high: float = 0.005) -> str | None:
        # The reader moves the marks from NAD 83 (2011) to WGS 84, as it moves the grid.
        known = [
            ef.KnownPoint(float(m["lon"]), float(m["lat"]), float(m["height_m"]), ef.NAD83_2011) for m in those
        ]
        box = (lon - wide, lat - high, lon + wide, lat + high)
        ef.LIMIT_M = limit_m
        return ef.load(WORK / "utm.tif", known, ef.Stated(height_unit=ef.METRES), box).fault

    fault = load(LIMIT_M, taken)
    print(f"reader: with the limit of {LIMIT_M} m: {fault or 'takes the file'}")
    shifted = {}
    for cells in range(1, SHIFT_CELLS + 1):
        far = cells * CELL_M
        shifted = {
            side: load(LIMIT_M, [moved(m, east * far, north * far) for m in taken])
            for side, (east, north) in SIDES.items()
        }
        said = ", ".join(f"{side} {found or 'TAKEN'}" for side, found in shifted.items())
        print(f"shift of {cells} cells at {LIMIT_M} m: {said}", flush=True)
    last = None
    for step in range(1, 101):
        found = load(step / 2, taken)
        if found != last:
            print(f"reader: with {step / 2} m: {found or 'takes the file'}")
        last = found
        if found is None:
            break
    else:
        print("RESULT the reader does not take the file")
        return fault, shifted
    start = time.monotonic()
    found = load(step / 2, taken, 0.135, 0.108)  # a square of 24 km
    most = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    print(f"reader: 24 km: {found or 'good'}, {time.monotonic() - start:.0f} s, {most} MiB")
    print(
        f"RESULT the reader takes the file with a limit of {step / 2} m, not with less. "
        "This is the largest miss, rounded up. It is no proposal for the limit."
    )
    return fault, shifted


def answer(
    taken: list[float], others: list[float], missed: str, fault: str | None, shifted: dict[str, str | None]
) -> str:
    """By the rule in docs/apps/ski-elevation.md, which is older than any miss of this tile."""
    if max(map(abs, taken)) > LIMIT_M or fault == missed:
        return "FAIL: a taken mark misses by more than the limit"
    why = [f"the reader says {fault}"] if fault else []
    if far := sum(abs(miss) > LIMIT_M for miss in others):
        why.append(f"{far} that fit and are not taken miss by more")
    if unseen := [side for side, found in shifted.items() if found != missed]:
        why.append(f"a shift of {SHIFT_CELLS} cells is not seen: {', '.join(unseen)}")
    return "OPEN, no pass: " + "; ".join(why) if why else "PASS"


def main() -> int:
    given = marks()
    cells = heights("cells", 9 * len(given))
    good, steep, built, out = [], [], [], {}
    for i, mark in enumerate(given):
        around = cells[9 * i : 9 * i + 9]
        reason = why_not(mark, around)
        if reason:
            out[reason] = out.get(reason, 0) + 1
        if reason == BUILT and why_not({**mark, "setting": "66"}, around):
            continue  # out for an other reason too
        kind = {None: good, STEEP: steep, BUILT: built}.get(reason)
        if kind is not None:
            kind.append({**mark, "line": i, "relief": relief(around)})
    middle = middle_of(os.environ["TILE_URL"])
    taken = pick(good, middle)
    print(f"marks: {len(given)} given, {len(good)} fit the rule, {len(taken)} taken; not taken: {out}")
    if not is_enough(taken):
        print("RESULT not known: too few marks fit the rule\nANSWER OPEN, no pass: too few marks")
        return 0
    converted, original = heights("converted", len(given)), heights("original", len(given))

    def miss(mark: dict, of: list[float]) -> float:
        return of[mark["line"]] - float(mark["height_m"])

    print("pid, file minus mark in m: after the conversion, in the tile itself; relief of the 3 x 3 cells in m")
    numbers = {mark["line"] for mark in taken}
    others = [m for m in good if m["line"] not in numbers]
    # The steep and the built ones are only to read. Nothing below uses them.
    for end, those in (("", taken), (" not taken", others), (" steep", steep), (f" {BUILT}", built)):
        for mark in those if those is taken else sorted(those, key=lambda m: m["pid"]):
            line = f"{mark['pid']} {miss(mark, converted):+.2f} {miss(mark, original):+.2f} {mark['relief']:.2f}"
            print(line + end)
    of_taken, of_others = ([miss(m, converted) for m in those] for those in (taken, others))
    if any(map(math.isnan, [*of_taken, *of_others])):
        raise SystemExit("BROKEN: a mark that fits has no height after the conversion")
    most, most_of_all = (max(map(abs, those)) for those in (of_taken, [*of_taken, *of_others]))
    print(f"MISS largest {most:.2f} m of the taken marks, {most_of_all:.2f} m of all that fit.", flush=True)
    try:
        from ski_planner import elevation_file as ef
    except ImportError:
        ef = None
    if not hasattr(ef, "LIMIT_M"):
        print("WAITS: this release of the app does not have the reader that we need")
        return 1
    fault, shifted = try_reader(ef, taken, middle)
    print(f"ANSWER for a limit of {LIMIT_M} m: {answer(of_taken, of_others, ef.MISSED, fault, shifted)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
