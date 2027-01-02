"""Find the trees of a resort on the aerial photos of the USDA.

  python3 tools/tree_cover.py crystal-mountain [--preview FILE.jpg]
  python3 tools/tree_cover.py PLACE-ID --places LIST --out FOLDER

A person runs this after tools/osm_snapshot.py, and commits the two files that it
writes to mountains/. With --places it is for one place of that list (docs/spot-ground.md),
and the files go to the folder and never into this repository. It needs numpy, Pillow and rasterio. The image build and
the page never ask the photo server.

The photos (NAIP, 4 bands, summer) are a work of the USDA, in the public domain.
The credit is "USDA NAIP".

A cell of 5 m gets the share of its area under trees, in 4 steps. A conifer is
dark in red light and brighter in near infrared. Grass is bright in both, and
rock and a road have about the same value in both.
"""

import argparse
import json
import sys
import urllib.parse
import zlib
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageFilter
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ski_planner import places, spot_ground
from ski_planner.web import mountains
from ski_planner.web.assets import download

# Microsoft keeps a copy of the photos of the USDA, with the date of each flight.
SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
ABOUT = "https://planetarycomputer.microsoft.com/dataset/naip"
SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"
PIXELS = 5  # for one side of a cell of tree cover, so about 1 m
STEPS = (0.15, 0.45, 0.75)
# The darkest hundredth of the photo of Crystal Mountain: red, green, blue and near
# infrared. The limits below fit that photo. Haze makes the shadows of another
# photo lighter, so each photo first moves to these values.
DARKEST = (13, 17, 24, 19)


def get(address: str, **query) -> dict:
    return json.loads(download(f"{address}?{urllib.parse.urlencode(query)}"))


def photo(land: mountains.Frame) -> tuple[np.ndarray, np.ndarray, str]:
    """Color, near infrared and the year, one pixel for each meter, north at the
    top. The newest flight comes first, and an older one fills its holes."""
    half = land.tree_cell / 2
    west, south = land.degrees(-land.half_x - half, -land.half_y - half)
    east, north = land.degrees(land.half_x + half, land.half_y + half)
    nx, ny = land.size(land.tree_cell)
    width, height = nx * PIXELS, ny * PIXELS
    grid = from_bounds(west, south, east, north, width, height)
    box = f"{west},{south},{east},{north}"
    found = get(SEARCH, collections="naip", bbox=box, limit=50)["features"]
    found.sort(key=lambda one: one["properties"]["datetime"], reverse=True)
    whole, years = np.zeros((4, height, width), np.uint8), set()
    for one in found:
        empty = ~whole.any(axis=0)
        if not empty.any():
            break
        signed = get(SIGN, href=one["assets"]["image"]["href"])["href"]
        with (
            rasterio.open(signed) as file,
            WarpedVRT(
                file,
                crs="EPSG:4326",
                transform=grid,
                width=width,
                height=height,
                resampling=Resampling.average,
            ) as view,
        ):
            piece = view.read((1, 2, 3, 4))
        use = empty & piece.any(axis=0)
        print(one["id"], f"{use.mean():.1%} of the land")
        if use.any():
            whole[:, use] = piece[:, use]
            years.add(str(one["properties"]["datetime"])[:4])
    return np.moveaxis(whole[:3], 0, 2), whole[3], " and ".join(sorted(years))


def smooth(a: np.ndarray, radius: float) -> np.ndarray:
    picture = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return np.asarray(picture.filter(ImageFilter.GaussianBlur(radius))).astype(np.float32)


def canopy(color: np.ndarray, infrared: np.ndarray) -> np.ndarray:
    bands = (color[..., 0], color[..., 1], color[..., 2], infrared)
    red, green, blue, near = (
        band.astype(np.float32) - float(np.percentile(band[::4, ::4], 1)) + dark
        for band, dark in zip(bands, DARKEST, strict=True)
    )
    green_share = (near - red) / np.maximum(near + red, 1)
    light = (red + green + blue) / 3
    # A crown, and the shadow that it throws on the next one.
    crown = (green_share > 0.12) & (red < 92) & (light < 100)
    shadow = (light < 66) & (green_share > 0.02)
    raw = (crown | shadow).astype(np.float32) * 255
    # One dark pixel is a bush or a stone. A crown is some meters wide.
    return smooth(raw, 1.6) > 120


def preview(color: np.ndarray, trees: np.ndarray, file: Path) -> None:
    """The photo next to the photo with the trees in green: all of it, and one
    part in full size."""
    marked = color.copy()
    marked[trees] = (marked[trees] * 0.35 + np.array([0, 150, 60]) * 0.65).astype(np.uint8)
    both = Image.fromarray(np.concatenate([color, marked], axis=1))
    both.resize((both.width // 3, both.height // 3)).save(file, quality=80)
    y, x = color.shape[0] * 2 // 5, color.shape[1] * 2 // 5
    near = [a[y : y + 900, x : x + 900] for a in (color, marked)]
    Image.fromarray(np.concatenate(near, axis=1)).save(
        file.with_stem(file.stem + "-near"), quality=80
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("resort", help="a resort, or the ID of a place")
    parser.add_argument("--places", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()
    if bool(args.places) != bool(args.out):
        parser.error("--places and --out go together")
    if args.places:
        (entry,) = (x for x in places.entries(args.places) if x["id"] == args.resort)
        land, folder = spot_ground.land_of(places.one(entry)), args.out
        folder.mkdir(parents=True, exist_ok=True)
    else:
        file = mountains.DATA / f"{args.resort}.osm.json"
        land, folder = mountains.frame(json.loads(file.read_text())), mountains.DATA
    nx, ny = land.size(land.tree_cell)
    color, infrared, years = photo(land)
    trees = canopy(color, infrared)
    share = trees.reshape(ny, PIXELS, nx, PIXELS).mean(axis=(1, 3))[::-1]  # south first
    steps = np.digitize(share, STEPS).astype(np.uint8).ravel()
    padded = np.zeros((len(steps) + 3) // 4 * 4, np.uint8)
    padded[: len(steps)] = steps
    four = padded.reshape(-1, 4)
    body = (four[:, 0] | four[:, 1] << 2 | four[:, 2] << 4 | four[:, 3] << 6).tobytes()
    (folder / f"{args.resort}.trees.bin").write_bytes(zlib.compress(body, 9))
    about = {
        "nx": nx,
        "ny": ny,
        "cell_m": land.tree_cell,
        "photo_year": years,
        "source": "NAIP aerial photos of the USDA Farm Production and Conservation Business Center",
        "service": SEARCH,
        "license": "Public domain",
        "credit": "USDA NAIP",
        "read_on": datetime.now(UTC).date().isoformat(),
        "share_under_trees": round(float(share.mean()), 3),
    }
    if args.places:
        source = {
            "title": f"USDA NAIP aerial photos, {years}",
            "url": ABOUT,
            "date": about["read_on"],
        }
        about |= {k: getattr(land, k) for k in ("lat", "lon", "half_x", "half_y")}
        about["source"] = source
    text = json.dumps(about, indent=1) + "\n"
    (folder / f"{args.resort}.trees.json").write_text(text)
    print(text, "steps:", np.bincount(steps, minlength=4).tolist())
    if args.preview:
        preview(color, trees, args.preview)


if __name__ == "__main__":
    main()
