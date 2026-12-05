"""The scanner config of the write guard (docs/apps/write-guard.md, "The
scanner"): the guard runs betterleaks with the config of tnwks-ops, the one
that the secret scan of CI and the pre-commit hook use, from a copy beside
guard.py in its config map.

The line of the Cognito invitation template that the allowlist names is
read from cognito.tf, never written here: the guard scans this file whole
too. The scanner tests run where the pinned betterleaks is on the PATH (or
named by BETTERLEAKS), and skip elsewhere.
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import re
import shutil
import subprocess
import tomllib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/infra/write-guard/app"
CONFIG = ROOT / ".betterleaks.toml"
COGNITO = ROOT / "infrastructure/terraform/modules/aws/cognito.tf"
# Built at run time, so this file holds no key form.
KEY = "AKIA" + "TQ4L7XN2RB5WK3PZ"


def load_guard(monkeypatch):
    monkeypatch.delenv("GUARD_BETTERLEAKS_CONFIG", raising=False)
    spec = importlib.util.spec_from_file_location("write_guard_under_config_test", APP / "guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def allowlist_regexes() -> list[str]:
    return tomllib.loads(CONFIG.read_text())["allowlist"]["regexes"]


def allowlisted(line: str) -> bool:
    return any(re.search(rx, line) for rx in allowlist_regexes())


def placeholder_line() -> str:
    found = [line for line in COGNITO.read_text().splitlines() if "<code>{####}</code>" in line]
    assert len(found) == 1, found
    return found[0]


# The attribute, built at run time so that no line here is a finding.
TEMPORARY = re.compile(r"^\s*" + "temporary_" + "password" + r"\s*=")


def reference_lines() -> list[str]:
    return [line for line in COGNITO.read_text().splitlines() if TEMPORARY.search(line)]


def test_the_copy_is_the_config_of_the_repository():
    assert (APP / "betterleaks.toml").read_bytes() == CONFIG.read_bytes()


def test_the_copy_is_in_the_config_map_of_the_guard():
    assert "- betterleaks.toml=./betterleaks.toml" in (APP / "kustomization.yaml").read_text()


def test_the_guard_scans_with_the_copy(monkeypatch):
    guard = load_guard(monkeypatch)
    assert pathlib.Path(guard.BETTERLEAKS_CONFIG) == APP / "betterleaks.toml"
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(guard.subprocess, "run", run)
    assert refused(guard, "text\n") is None
    assert seen[0][-2:] == ["--config", guard.BETTERLEAKS_CONFIG]


def test_the_allowlist_names_the_placeholder_line_of_cognito():
    assert allowlisted(placeholder_line())


def test_the_allowlist_names_the_references_of_cognito():
    lines = reference_lines()
    assert len(lines) == 3, lines
    assert all(allowlisted(line) for line in lines), lines
    # Only those: no other line of cognito.tf is allowlisted.
    other = [line for line in COGNITO.read_text().splitlines()
             if allowlisted(line) and line not in lines and line != placeholder_line()]
    assert not other, other


def test_a_value_in_place_of_a_reference_is_not_allowlisted():
    for line in reference_lines():
        head = line.split("=")[0]
        assert not allowlisted(f'{head}= "{KEY}"'), line
        assert not allowlisted(f"{head}= {KEY}"), line


def test_a_value_in_place_of_the_placeholder_is_not_allowlisted():
    line = placeholder_line().replace("{####}", KEY)
    assert not any(re.search(rx, line) for rx in allowlist_regexes())


def test_no_allowlist_regex_matches_its_own_line():
    # The guard scans the config whole: a regex whose own line it matches
    # would be a finding that the allowlist does not cover.
    lines = CONFIG.read_text().splitlines()
    for rx in allowlist_regexes():
        assert not any(re.search(rx, line) for line in lines), rx


def test_a_missing_config_refuses(monkeypatch, tmp_path):
    guard = load_guard(monkeypatch)
    guard.BETTERLEAKS_CONFIG = str(tmp_path / "none.toml")
    assert refused(guard, "text\n") == "betterleaks"


def refused(guard, text: str) -> str | None:
    """The rule that Guard.scan refuses the text by, or None."""
    g = object.__new__(guard.Guard)
    g.terms = []
    try:
        g.scan([("content", text)])
    except guard.Refused as e:
        return e.rule
    return None


@pytest.fixture
def scanning(monkeypatch):
    scanner = os.environ.get("BETTERLEAKS") or shutil.which("betterleaks")
    if not scanner:
        pytest.skip("betterleaks is not installed")
    guard = load_guard(monkeypatch)
    guard.BETTERLEAKS = scanner
    return guard


def test_the_whole_cognito_file_passes(scanning):
    assert refused(scanning, COGNITO.read_text()) is None


def test_the_whole_config_passes(scanning):
    assert refused(scanning, CONFIG.read_text()) is None


def test_a_key_form_is_still_found(scanning):
    assert refused(scanning, f'aws_access_key_id = "{KEY}"\n') == "secret"


def test_a_key_form_on_the_placeholder_line_is_still_found(scanning):
    assert refused(scanning, placeholder_line().replace("{####}", KEY) + "\n") == "secret"


def test_a_key_form_in_place_of_a_reference_is_still_found(scanning):
    for line in reference_lines():
        assert refused(scanning, line.split("=")[0] + f'= "{KEY}"\n') == "secret", line
