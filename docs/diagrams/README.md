# Diagrams

The README's banner and views. Each view is a script (`NN-name.py`) beside
its scene (`NN-name.excalidraw`) and the SVG that the README embeds. The
script is the source; the scene opens in [Excalidraw](https://excalidraw.com)
for a look, but a change goes in the script.

They are drawn with the `coe-diagram` kit of tnwks-coe, in its sketch style
(Excalifont, rough strokes). `_style.py` holds what the views share. To
rebuild them, from a tnwks-coe checkout:

```bash
python3 skills/coe-diagram/scripts/draw.py build <tnwks-ops>/docs/diagrams/0*.py
```

The build lints each scene, renders each SVG with Excalidraw's own
exporter, and prints the path of a PNG preview outside the repo.
