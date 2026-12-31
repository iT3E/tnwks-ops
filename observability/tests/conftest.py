"""Test selection and dependency recording for observability/tests
(docs/operations/ci.md, "Test selection").

Both are off unless the environment turns them on, so a run on a laptop is
the run it always was.

TNWKS_TESTS          "all", or a JSON list of test files (repository paths).
                     The tests of every other file are deselected. ci.yaml
                     passes the list that bin/ci-changes chose from the map
                     (.github/ci/test-deps/observability.json) on a pull
                     request. A part of the matrix with no file in the list
                     passes with no test run.
TNWKS_TEST_DEPS_OUT  a directory. Each process (each xdist worker) writes
                     there what each file of this folder read from the
                     repository: the files it opened, the directories it
                     listed, and the repository paths in the commands it
                     started. bin/ci-test-deps makes the map of them, and
                     checks the map against them.

A read is the test file's when its test (fixtures included) is running, and
the module's whose top level runs when it happens at import: a helper module
read at import is a read of each test file that imports it (bin/ci-test-deps
adds the imports). While recording, the cached functions of this folder are
cleared at each new file, so a cache filled by one file does not hide the
reads of the next.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).resolve().parent
_ROOT = str(ROOT)
_TESTS = str(TESTS) + os.sep
SKIP = (".git/", "observability/.venv/", ".venv/")
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


# PyYAML's own loader is pure Python, and the tests that walk a site parse all
# of kubernetes/ again in each test: that was most of the time of the part
# "labs". libyaml's loader builds the same objects with the same constructors,
# about 8 times faster. Only the two functions change, so a test that names a
# loader keeps it.
if yaml.__with_libyaml__:
    def _safe_load(stream):
        return yaml.load(stream, Loader=yaml.CSafeLoader)

    def _safe_load_all(stream):
        return yaml.load_all(stream, Loader=yaml.CSafeLoader)

    yaml.safe_load, yaml.safe_load_all = _safe_load, _safe_load_all

_out = os.environ.get("TNWKS_TEST_DEPS_OUT")
_current: str | None = None
_collecting = False
_last_file: str | None = None
_reads: dict[str, dict[str, set[str]]] = {}


def rel(path, base: str | None = None) -> str | None:
    """The repository path of path ("" for the root), or None outside it."""
    try:
        p = os.fspath(path)
    except TypeError:
        return None
    if isinstance(p, bytes):
        p = os.fsdecode(p)
    if not isinstance(p, str) or not p or "\x00" in p:
        return None
    if not os.path.isabs(p):
        p = os.path.join(base or os.getcwd(), p)
    p = os.path.normpath(p)
    if p == _ROOT:
        return ""
    if not p.startswith(_ROOT + os.sep):
        return None
    r = p[len(_ROOT) + 1:]
    if r.startswith(SKIP) or "__pycache__" in r:
        return None
    return r


def _owner() -> str | None:
    if not _collecting:
        return _current
    frame = sys._getframe(2)
    while frame is not None:
        name = frame.f_code.co_filename
        if frame.f_code.co_name == "<module>" and name.startswith(_TESTS):
            return rel(name)
        frame = frame.f_back
    return _current


def _add(kind: str, path: str) -> None:
    owner = _owner()
    if owner is not None:
        _reads.setdefault(owner, {"files": set(), "dirs": set(), "trees": set()})[kind].add(path)


def _command_paths(argv, cwd) -> None:
    base = os.fspath(cwd) if cwd else os.getcwd()
    if cwd:
        r = rel(cwd)
        if r is not None:
            _add("trees", r)
    args = argv if isinstance(argv, (list, tuple)) else [argv]
    for arg in args[1:] if isinstance(argv, (list, tuple)) else args:
        try:
            text = os.fsdecode(os.fspath(arg))
        except TypeError:
            continue
        for piece in re.split(r"[\s:=,]", text):
            if not piece or piece.startswith("-"):
                continue
            r = rel(piece, base)
            if r is None:
                continue
            full = os.path.join(_ROOT, r)
            if os.path.isdir(full):
                _add("trees", r)
            elif os.path.exists(full):
                _add("files", r)


def _is_rmtree() -> bool:
    """True when shutil.rmtree made the open that _hook got.

    It opens each folder by its bare name, relative to the open parent, and the
    event does not say so: a temporary folder would look like a path in the
    root of the repository. A name that is new in each run then makes the map
    stale for ever. What a test deletes is no input of it.
    """
    code = sys._getframe(2).f_code
    return code.co_filename == shutil.__file__ and code.co_name.startswith("_rmtree")


def _hook(event: str, args: tuple) -> None:
    if event == "open":
        path, mode, flags = args
        if isinstance(path, int):
            return
        if mode is not None and any(c in str(mode) for c in "wax+"):
            return
        if mode is None and isinstance(flags, int) and flags & WRITE_FLAGS:
            return
        if _is_rmtree():
            return
        r = rel(path)
        if r:
            _add("files", r)
    elif event in ("os.listdir", "os.scandir"):
        r = rel(args[0] if args and args[0] is not None else ".")
        if r is not None:
            _add("dirs", r)
    elif event == "subprocess.Popen":
        _command_paths(args[1], args[2])


def _clear_caches() -> None:
    for module in list(sys.modules.values()):
        if not str(getattr(module, "__file__", "") or "").startswith(_TESTS):
            continue
        for value in list(vars(module).values()):
            clear = getattr(value, "cache_clear", None)
            if callable(clear):
                clear()


def pytest_configure(config):
    if _out:
        sys.addaudithook(_hook)


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector):
    global _collecting, _current
    if not _out or not isinstance(collector, pytest.Module):
        return (yield)
    _collecting, _current = True, rel(collector.path)
    try:
        return (yield)
    finally:
        _collecting, _current = False, None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    global _current, _last_file
    if not _out:
        return (yield)
    _current = rel(item.path)
    if _current != _last_file:
        _clear_caches()
        _last_file = _current
    try:
        return (yield)
    finally:
        _current = None


def selection() -> set[str] | None:
    raw = os.environ.get("TNWKS_TESTS", "").strip()
    if not raw or raw == "all":
        return None
    try:
        chosen = json.loads(raw)
    except json.JSONDecodeError as e:
        raise pytest.UsageError(f"TNWKS_TESTS is neither all nor a JSON list: {e}") from e
    if not isinstance(chosen, list) or not all(isinstance(f, str) for f in chosen):
        raise pytest.UsageError("TNWKS_TESTS is neither all nor a JSON list of paths")
    return set(chosen)


def pytest_collection_modifyitems(config, items):
    chosen = selection()
    if chosen is None:
        return
    keep = [item for item in items if rel(item.path) in chosen]
    drop = [item for item in items if rel(item.path) not in chosen]
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


def pytest_sessionfinish(session, exitstatus):
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and selection() is not None:
        session.exitstatus = pytest.ExitCode.OK
    if _out:
        worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
        out = Path(_out)
        out.mkdir(parents=True, exist_ok=True)
        data = {owner: {kind: sorted(paths) for kind, paths in kinds.items()}
                for owner, kinds in sorted(_reads.items())}
        # The parts of the matrix are runners, and their reads meet in one
        # folder: the name of each file is its own.
        name = f"reads-{worker}-{os.getpid()}-{uuid.uuid4().hex[:12]}.json"
        (out / name).write_text(json.dumps(data, indent=1) + "\n")
