"""The code of the check and of both versions of the model, at fixed commits."""

import io
import os
import sys
import tarfile
import urllib.request
from pathlib import Path

# The two commits of the model are the ones of tools/terrain_model/frozen.json.
CODE = {
    "planner": ("iT3E/tnwks-ski-planner", os.environ["PLANNER_COMMIT"]),
    "v2": ("AutoATES/AutoATES-v2.0", "3afcb49ae8c8a2385666f6fb4b999c69c82b1e83"),
    "v3": ("AutoATES/autoATES-v3.0-issw", "5558c16469173cd14725576c1a5a60b7a8e14628"),
}

target = Path(sys.argv[1])
target.mkdir()
for name, (repository, commit) in CODE.items():
    address = f"https://codeload.github.com/{repository}/tar.gz/{commit}"
    with urllib.request.urlopen(address, timeout=300) as answer:
        body = answer.read()
    with tarfile.open(fileobj=io.BytesIO(body)) as archive:
        tops = {member.name.split("/")[0] for member in archive.getmembers()}
        if len(tops) != 1:
            raise SystemExit(f"{name}: the archive has {len(tops)} folders, expected 1")
        archive.extractall(target, filter="data")
    (target / tops.pop()).rename(target / name)
    print(name, commit, flush=True)
