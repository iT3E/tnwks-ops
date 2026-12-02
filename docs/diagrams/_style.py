"""Shared look of the README views: sketch style, one width, one look for each thing that comes back.

Built with the coe-diagram kit of tnwks-coe:

    python3 <tnwks-coe>/skills/coe-diagram/scripts/draw.py build docs/diagrams/*.py
"""
import inspect
from pathlib import Path

from coe_draw import View

STYLE = "sketch"  # hand-drawn: Excalifont and rough strokes
WIDTH = 1560  # each view is about this wide, so the set reads at one size


def view(number, title, sub=""):
    v = View(number, title, sub, style=STYLE)
    v.script = Path(inspect.stack()[1].filename)  # save beside the view script, not beside this module
    return v


def main_repo(v, at, h=90, w=200):
    """The repository's main branch: the one source of truth."""
    return v.node("main", "main", "the source of truth", kind="Git: GitHub", frame="cylinder", glyph="si:github",
                  at=at, w=w, h=h)


def both_ways(v, a, b):
    """Give the saved arrow from a to b a head at each end: a link that works in both directions."""
    import json

    path = v.script.with_suffix(".excalidraw")
    scene = json.loads(path.read_text())
    for el in scene["elements"]:
        coe = (el.get("customData") or {}).get("coe", {})
        if el["type"] == "arrow" and coe.get("from") == a and coe.get("to") == b:
            el["startArrowhead"] = el["endArrowhead"]
    path.write_text(json.dumps(scene, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
