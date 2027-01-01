"""Temporary: the two packages of the chart gateway-helm give the same objects."""

import difflib
import shutil
import subprocess
import tarfile
import warnings
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "kubernetes/apps/networking/envoy-gateway/controller/helmrelease.yaml"
URL = "oci://docker.io/envoyproxy/gateway-helm"
TAGS = {
    "1.10.1": "sha256:6f8228d0f6828ae86956ac0654d64d5687b6cfc61af41dc163f69e42f1599058",
    "v1.10.1": "sha256:5f9c690878489c3560d841a73a9d1228ed6616bbb4e40844aee9a853e0fdee9a",
}


def helm(*args: str) -> str:
    run = subprocess.run(["helm", *args], capture_output=True, text=True, check=False, timeout=180)
    assert run.returncode == 0, run.stderr[-500:]
    return run.stdout + run.stderr if args[0] == "pull" else run.stdout


def drop_chart_label(value):
    if isinstance(value, dict):
        return {k: drop_chart_label(v) for k, v in value.items() if k != "helm.sh/chart"}
    return [drop_chart_label(v) for v in value] if isinstance(value, list) else value


@pytest.mark.skipif(not shutil.which("helm"), reason="helm not installed")
def test_both_packages_give_the_same_objects(tmp_path):
    values = tmp_path / "values.yaml"
    values.write_text(yaml.safe_dump(yaml.safe_load(RELEASE.read_text())["spec"]["values"]))
    text, objects, files = {}, {}, {}
    for tag, digest in TAGS.items():
        folder = tmp_path / tag
        folder.mkdir()
        assert digest in helm("pull", URL, "--version", tag, "--destination", str(folder))
        (package,) = folder.glob("*.tgz")
        with tarfile.open(package) as tar:
            files[tag] = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
        text[tag] = helm("template", "envoy-gateway", str(package), "--namespace", "networking",
                         "--include-crds", "--values", str(values))
        objects[tag] = [drop_chart_label(o) for o in yaml.safe_load_all(text[tag]) if o]
    old, new = TAGS
    lines = sorted({line for line in difflib.unified_diff(
        text[old].splitlines(), text[new].splitlines(), lineterm="", n=0)
        if not line.startswith(("---", "+++", "@@"))})
    names = sorted(files[old].keys() | files[new].keys())
    changed = [n for n in names if files[old].get(n) != files[new].get(n)]
    kinds = sorted(f"{o['kind']}/{o['metadata']['name']}" for o in objects[new])
    warnings.warn(f"CMP-LINES {lines}", stacklevel=1)
    warnings.warn(f"CMP-FILES {len(names)} files, changed {changed}", stacklevel=1)
    warnings.warn(f"CMP-OBJECTS {len(kinds)} {kinds}", stacklevel=1)
    assert objects[old] == objects[new]
