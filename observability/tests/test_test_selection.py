"""The test selection and the dependency recording of conftest.py
(docs/operations/ci.md, "Test selection").

Each test runs pytest on a scratch copy of this folder's conftest.py, laid out
as the repository is (observability/tests under a root), so the paths it
reports are paths of that root.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

CONFTEST = Path(__file__).resolve().parent / "conftest.py"
TEST_A = """
from pathlib import Path
import helper

ROOT = Path(__file__).resolve().parents[2]


def test_a():
    assert (ROOT / "kubernetes/a.yaml").read_text() == "a"
    assert helper.CONFIG == "c"
"""
TEST_B = """
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_b():
    assert os.listdir(ROOT / "kubernetes/b") == ["b.yaml"]
"""
HELPER = """
from pathlib import Path

CONFIG = (Path(__file__).resolve().parents[2] / "kubernetes/c.json").read_text()
"""


@pytest.fixture
def root(tmp_path):
    tests = tmp_path / "observability/tests"
    tests.mkdir(parents=True)
    (tests / "conftest.py").write_text(CONFTEST.read_text())
    (tests / "test_a.py").write_text(TEST_A)
    (tests / "test_b.py").write_text(TEST_B)
    (tests / "helper.py").write_text(HELPER)
    (tmp_path / "kubernetes/b").mkdir(parents=True)
    (tmp_path / "kubernetes/a.yaml").write_text("a")
    (tmp_path / "kubernetes/b/b.yaml").write_text("b")
    (tmp_path / "kubernetes/c.json").write_text("c")
    return tmp_path


def run(root: Path, **env) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items()
             if not k.startswith(("TNWKS_", "PYTEST_")) and k != "PYTHONPATH"}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "-p", "no:xdist", "observability/tests"],
                          cwd=root, env={**clean, **env}, capture_output=True, text=True, timeout=120,
                          check=False)


def test_with_no_selection_every_test_runs(root):
    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


def test_a_selection_runs_its_files_only(root):
    result = run(root, TNWKS_TESTS=json.dumps(["observability/tests/test_b.py"]))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed, 1 deselected" in result.stdout


def test_an_empty_selection_passes_with_no_test_run(root):
    result = run(root, TNWKS_TESTS="[]")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 deselected" in result.stdout


def test_a_selection_that_is_no_list_stops_the_run(root):
    result = run(root, TNWKS_TESTS="observability/tests/test_b.py")
    assert result.returncode == pytest.ExitCode.USAGE_ERROR


def test_the_recording_gives_each_file_its_reads(root, tmp_path_factory):
    out = tmp_path_factory.mktemp("reads")
    result = run(root, TNWKS_TEST_DEPS_OUT=str(out))
    assert result.returncode == 0, result.stdout + result.stderr
    (path,) = out.glob("reads-main-*.json")
    reads = json.loads(path.read_text())
    assert "kubernetes/a.yaml" in reads["observability/tests/test_a.py"]["files"]
    assert "kubernetes/b" in reads["observability/tests/test_b.py"]["dirs"]
    # Read at import, so the helper's: each importer gets it with the import.
    assert "kubernetes/c.json" in reads["observability/tests/helper.py"]["files"]
    assert "kubernetes/c.json" not in reads["observability/tests/test_a.py"]["files"]


def test_the_recording_leaves_out_the_folders_that_a_test_deletes(root, tmp_path_factory):
    # shutil.rmtree opens each folder by its bare name, relative to its parent.
    (root / "observability/tests/test_c.py").write_text("""
import shutil


def test_c(tmp_path):
    (tmp_path / "top/name-of-one-run/sub").mkdir(parents=True)
    shutil.rmtree(tmp_path / "top")
    assert not (tmp_path / "top").exists()
""")
    out = tmp_path_factory.mktemp("reads")
    result = run(root, TNWKS_TEST_DEPS_OUT=str(out))
    assert result.returncode == 0, result.stdout + result.stderr
    (path,) = out.glob("reads-main-*.json")
    reads = json.loads(path.read_text())
    files = reads.get("observability/tests/test_c.py", {}).get("files", [])
    assert not {"name-of-one-run", "sub"} & set(files)
    assert "kubernetes/a.yaml" in reads["observability/tests/test_a.py"]["files"]
