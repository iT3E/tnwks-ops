"""The write guard of the GitHub routes of infra (Design Doc of effort 0007,
section 4.2.8, "The write guard"; docs/apps/write-guard.md).

The guard (kubernetes/apps/ai/agents/infra/write-guard/app/guard.py) runs
here on a fake GitHub and a fake scanner, in this process and on loopback:

- each of its rules, and the routes: an ask-list repository takes each
  write on infra-github, and a merge there needs the approving review of
  the owner at the head; so does a merge of a pull request that changes a
  workflow file, in any repository; a repository off the list is refused on
  infra-github-ask; a renamed repository matches by its ID;
- a list that does not resolve refuses each write on both routes;
- a JSON-RPC batch, a partial body and a term after 8 KiB are refused;
- the log holds the tool, the repository ID and the rule, never the text
  that matched or a name;
- the gateway sends each request of the write routes to the guard, with
  the whole body and no key, and fails closed.

The scanner of the image (betterleaks, with the flags and the config of the
guard) runs in a container: in CI only (DOCKER_HOST is unset there).
Without Docker that test is skipped, except in CI, where it fails.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import http.client
import importlib.util
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import uuid
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/infra/write-guard/app"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"

# Made-up terms and names: none is a real term of the denylist.
TERMS = ["zorblax", "quill@example.invalid"]
OWNER = "iT3E"
SHA = "a" * 40
OTHER_SHA = "b" * 40


def load_guard():
    spec = importlib.util.spec_from_file_location("write_guard", APP / "guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ACTIONS = 15368  # the app id of GitHub Actions
ACTIONS_BOT = "github-actions[bot]"
# The expected list of the test world (the real one is expected-checks.txt).
TEST_EXPECTED = (
    "# repository | kind | name | workflow | events | after\n"
    "iT3E/checked-repo | check | lint | .github/workflows/ci.yaml | pull_request\n"
    "iT3E/checked-repo | status | privacy / pr | .github/workflows/privacy-pr.yaml | workflow_run"
    " | .github/workflows/privacy.yaml pull_request\n"
)
EXPECTED = APP / "expected-checks.txt"
MAIN_TF = ROOT / "infrastructure/terraform/environments/prod/github/main.tf"


def check_run(run_id: int, name: str, conclusion: str | None = "success", status: str = "completed",
              app: int | None = ACTIONS) -> dict:
    """A check run as GET /commits/{sha}/check-runs gives it, with the keys
    the guard reads."""
    return {"id": run_id, "name": name, "app": None if app is None else {"id": app},
            "status": status, "conclusion": conclusion}



def actions_run(run_id: int, workflow: str, event: str, head: str = SHA, branch: str = "feat/x",
                created: str = "2026-01-01T00:00:00Z", conclusion: str | None = "success") -> dict:
    """A run of GitHub Actions as GET /actions/runs gives it, with the keys
    the guard reads."""
    return {"id": run_id, "path": f".github/workflows/{workflow}", "event": event, "head_sha": head,
            "head_branch": branch, "status": "completed" if conclusion else "in_progress",
            "conclusion": conclusion, "created_at": created}


def commit_status(status_id: int, context: str, state: str = "success", run: int | None = None,
                  creator: str = "other-app[bot]") -> dict:
    """A commit status as GET /commits/{sha}/statuses gives it; run is the
    Actions run of its target_url."""
    url = None if run is None else f"https://github.com/{OWNER}/checked-repo/actions/runs/{run}"
    return {"id": status_id, "context": context, "state": state, "creator": {"login": creator},
            "target_url": url}


def required_checks(*checks: tuple[str, int | None]) -> dict:
    """A rule of required checks as GET /rules/branches/{branch} gives it."""
    return {"type": "required_status_checks", "parameters": {"required_status_checks": [
        {"context": c} if app is None else {"context": c, "integration_id": app} for c, app in checks]}}


class FakeGitHub:
    """The answers of GitHub that the guard reads, by path. A renamed
    repository answers under its old name too, with its new name, as GitHub
    does; a name in another case answers with the name of GitHub."""

    def __init__(self):
        self.repos = {
            "tnwks-ops": (1, "main"),
            "tnwks-agent-image": (2, "main"),
            "github-workflows": (3, "main"),
            "renamed-canonical": (4, "trunk"),
            "public-docs": (5, "main"),
            "tnwks-coe": (6, "main"),
            "checked-repo": (7, "main"),
        }
        # Old names: the alias of the ask list.
        self.aliases = {"old-alias": "renamed-canonical"}
        self.pulls = {("tnwks-ops", 7): SHA, ("tnwks-agent-image", 7): SHA, ("renamed-canonical", 7): SHA,
                      ("checked-repo", 7): SHA}
        # The base branch of a pull request; the default branch of its
        # repository when not set here.
        self.bases: dict[tuple[str, int], str | None] = {}
        # The reviews of a pull request, oldest first, as GitHub gives them.
        self.reviews: dict[tuple[str, int], list[dict]] = {}
        # The files of a pull request, as GET /pulls/{n}/files gives them;
        # the pull request counts them in changed_files.
        self.files: dict[tuple[str, int], list[dict]] = {}
        self.runs: dict[str, list[dict]] = {SHA: [check_run(1, "lint")]}
        self.statuses: dict[str, list[dict]] = {SHA: []}
        # The sub-issue IDs of an issue, by (repository, issue number).
        self.sub_issues: dict[tuple[str, int], list[int]] = {("tnwks-ops", 1): [42, 43, 44], ("tnwks-coe", 1): [42]}
        # The workflow runs, by ID: (event, head branch).
        self.workflow_runs: dict[int, tuple[str, str]] = {
            11: ("pull_request", "feat/x"), 12: ("push", "main"), 13: ("schedule", "main"),
            14: ("pull_request_target", "feat/x"), 15: ("workflow_dispatch", "feat/x"),
            16: ("pull_request", "main"), 17: ("pull_request", "MAIN")}
        # GitHub Actions on a head: its runs by head SHA, and the job IDs of
        # a run. By default each check run of SHA but a forged one is a job
        # of run 501; a check run that the checks API posts is no job.
        self.actions: dict[str, list[dict]] = {SHA: [actions_run(501, "ci.yaml", "pull_request"),
                                                     actions_run(502, "privacy.yaml", "pull_request")]}
        self.jobs: dict[int, list[int]] = {}
        self.forged: set[int] = set()
        # The runs that GET /actions/runs/{id} gives whole: privacy-pr.yaml
        # of the default branch, after run 502 of the head.
        self.run_details: dict[int, dict] = {
            601: actions_run(601, "privacy-pr.yaml", "workflow_run", head="c" * 40, branch="main",
                             created="2026-01-01T00:05:00Z")}
        # The rules of the default branch, by repository.
        self.rules: dict[str, list[dict]] = {"checked-repo": [
            {"type": "pull_request", "parameters": {}},
            required_checks(("lint", ACTIONS), ("privacy / pr", ACTIONS), ("deploy", 99))]}
        # The reads that fail, by kind.
        self.failing: set[str] = set()
        # The answer of a read of the rules that fails: (status, message).
        self.rules_error: tuple[int | None, str] | None = None
        self.calls: list[str] = []
        self.down = False
        # The default branch now, for the record of a Merge gate: its commit,
        # and the listing of each folder at that commit, as GET
        # /contents/{folder}?ref= gives it. A folder that is not here is 404.
        self.main_commit = "d" * 40
        self.folders: dict[str, list[dict]] = {
            "": [{"name": ".betterleaks.toml", "type": "file", "sha": "1" * 40},
                 {"name": ".github", "type": "dir", "sha": "9" * 40}],
            ".github": [{"name": "merge-tiers.toml", "type": "file", "sha": "2" * 40},
                        {"name": "workflows", "type": "dir", "sha": "8" * 40}],
            ".github/workflows": [{"name": "ci.yaml", "type": "file", "sha": "3" * 40}],
            "kubernetes/apps/flux-system/admission": [{"name": "classlist.py", "type": "file", "sha": "4" * 40}],
        }

    def fails(self, kind: str) -> None:
        if kind in self.failing:
            raise self.refused("github")

    def job_ids(self, run_id: int) -> list[int]:
        if run_id in self.jobs:
            return self.jobs[run_id]
        if run_id != 501:
            return []
        return [r["id"] for r in self.runs.get(SHA, [])
                if isinstance(r, dict) and isinstance(r.get("id"), int) and r["id"] not in self.forged]

    def repo(self, owner: str, name: str):
        if owner.lower() != OWNER.lower():
            return None
        name = self.aliases.get(name.lower(), name.lower())
        return name if name in self.repos else None

    def get(self, path: str):
        self.calls.append(path)
        if self.down:
            raise self.refused("github")
        m = re.fullmatch(r"/repos/([^/]+)/([^/?]+)", path)
        if m:
            name = self.repo(m[1], m[2])
            if name is None:
                raise self.refused("github")
            rid, branch = self.repos[name]
            return {"id": rid, "full_name": f"{OWNER}/{name}", "default_branch": branch}
        m = re.fullmatch(r"/repos/([^/]+)/([^/]+)/pulls/(\d+)", path)
        if m:
            key = (m[2].lower(), int(m[3]))
            return {"head": {"sha": self.pulls.get((m[2], int(m[3])), OTHER_SHA), "ref": "feat/x"},
                    "base": {"ref": self.bases.get(key, self.repos.get(key[0], (0, "main"))[1])},
                    "changed_files": len(self.files.get(key, [{"filename": "a.txt"}]))}
        m = re.fullmatch(r"/repos/[^/]+/([^/]+)/pulls/(\d+)/files\?per_page=100&page=(\d+)", path)
        if m:
            files = self.files.get((m[1].lower(), int(m[2])), [{"filename": "a.txt"}])
            page = int(m[3])
            return files[(page - 1) * 100:page * 100]
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/commits/([0-9a-f]{40})/check-runs\?per_page=100&page=(\d+)", path)
        if m:
            runs = self.runs.get(m[1], [])
            page = int(m[2])
            return {"check_runs": runs[(page - 1) * 100:page * 100]}
        m = re.fullmatch(r"/repos/[^/]+/([^/]+)/pulls/(\d+)/reviews\?per_page=100&page=(\d+)", path)
        if m:
            reviews = self.reviews.get((m[1].lower(), int(m[2])), [])
            page = int(m[3])
            return reviews[(page - 1) * 100:page * 100]
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/commits/([0-9a-f]{40})/statuses\?per_page=100&page=(\d+)", path)
        if m:
            self.fails("statuses")
            items = self.statuses.get(m[1], [])
            page = int(m[2])
            return items[(page - 1) * 100:page * 100]
        m = re.fullmatch(r"/repos/[^/]+/([^/]+)/rules/branches/([^/?]+)\?per_page=100&page=(\d+)", path)
        if m:
            self.fails("rules")
            if self.rules_error is not None:
                raise self.error(*self.rules_error)
            rules = self.rules.get(m[1].lower(), [])
            page = int(m[3])
            return rules[(page - 1) * 100:page * 100]
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/actions/runs\?head_sha=([0-9a-f]{40})&per_page=100&page=(\d+)", path)
        if m:
            self.fails("runs")
            runs = self.actions.get(m[1], [])
            page = int(m[2])
            return {"total_count": len(runs), "workflow_runs": runs[(page - 1) * 100:page * 100]}
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/actions/runs/(\d+)/jobs\?filter=all&per_page=100&page=(\d+)", path)
        if m:
            self.fails("jobs")
            ids = self.job_ids(int(m[1]))
            page = int(m[2])
            return {"total_count": len(ids), "jobs": [{"id": i} for i in ids[(page - 1) * 100:page * 100]]}
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/actions/runs/(\d+)", path)
        if m:
            if int(m[1]) in self.run_details:
                self.fails("run")
                return self.run_details[int(m[1])]
            if int(m[1]) not in self.workflow_runs:
                raise self.refused("github")
            event, branch = self.workflow_runs[int(m[1])]
            return {"id": int(m[1]), "event": event, "head_branch": branch}
        m = re.fullmatch(r"/repos/[^/]+/([^/]+)/issues/(\d+)/sub_issues\?per_page=100&page=(\d+)", path)
        if m:
            if (m[1].lower(), int(m[2])) not in self.sub_issues:
                raise self.refused("github")
            ids = self.sub_issues[(m[1].lower(), int(m[2]))]
            page = int(m[3])
            return [{"id": i, "number": i + 1000} for i in ids[(page - 1) * 100:page * 100]]
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/git/ref/heads/([^/?]+)", path)
        if m:
            self.fails("ref")
            return {"ref": f"refs/heads/{m[1]}", "object": {"type": "commit", "sha": self.main_commit}}
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/contents(?:/([^?]*))?\?ref=([0-9a-f]{40})", path)
        if m:
            self.fails("contents")
            assert m[2] == self.main_commit, "each folder is read at the one commit of the branch"
            folder = urllib.parse.unquote(m[1] or "")
            if folder not in self.folders:
                raise self.error(404, "Not Found")
            return self.folders[folder]
        raise AssertionError(path)


@pytest.fixture
def world(tmp_path, monkeypatch):
    g = load_guard()
    gh = FakeGitHub()
    gh.refused = g.Refused
    gh.error = g.GitHubError
    terms = tmp_path / "terms"
    terms.write_text("# a comment\n" + "\n".join(TERMS) + "\n")
    ask = tmp_path / "ask"
    ask.write_text("# the ask list\niT3E/tnwks-agent-image\niT3E/github-workflows\niT3E/old-alias\n")
    scanner = tmp_path / "betterleaks"
    # The fake scanner: a finding (exit 1) for a planted key form, exit 2
    # for a planted fault, else none.
    scanner.write_text(f"#!{sys.executable}\nimport sys\nt = sys.stdin.read()\n"
                       "sys.exit(1 if 'PLANTED_KEY_FORM' in t else 2 if 'PLANTED_FAULT' in t else 0)\n")
    scanner.chmod(0o755)
    monkeypatch.setattr(g, "TERMS_FILE", str(terms))
    monkeypatch.setattr(g, "ASK_FILE", str(ask))
    gate = tmp_path / "gate"
    gate.write_text("# the gate list, empty here (see gated)\n")
    monkeypatch.setattr(g, "GATE_FILE", str(gate))
    expected = tmp_path / "expected"
    expected.write_text(TEST_EXPECTED)
    monkeypatch.setattr(g, "EXPECTED_FILE", str(expected))
    monkeypatch.setattr(g, "BETTERLEAKS", str(scanner))
    monkeypatch.setattr(g, "get", gh.get)
    guard = g.Guard()
    guard.resolve()
    return g, guard, gh


def call(tool: str, **arguments) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": arguments}}).encode()


def verdict(world, route: str, body: bytes, partial: str | None = "false") -> str:
    g, guard, _ = world
    try:
        guard.check(f"/{route}", body, partial)
    except g.Refused as e:
        return e.rule
    return "admitted"


def branch_write(repo: str = "tnwks-ops", owner: str = OWNER, **extra) -> bytes:
    args = {"owner": owner, "repo": repo, "path": "a.txt", "content": "text", "message": "docs: a change",
            "branch": "feat/x"}
    return call("create_or_update_file", **{**args, **extra})


def merge(repo: str = "tnwks-ops", **extra) -> bytes:
    return call("merge_pull_request", owner=OWNER, repo=repo, pullNumber=7, merge_method="squash", **extra)


# --- What passes with no check.

@pytest.mark.parametrize("method", ["initialize", "tools/list", "notifications/initialized", "ping"])
def test_a_message_that_is_not_a_tool_call_passes(world, method):
    body = json.dumps({"jsonrpc": "2.0", "method": method, "params": {}}).encode()
    assert verdict(world, "write", body) == verdict(world, "ask", body) == "admitted"


def test_a_feature_branch_write_in_a_repository_off_the_list_passes(world):
    assert verdict(world, "write", branch_write()) == "admitted"


# --- The form of a request.

def test_a_batch_is_refused(world):
    body = json.dumps([json.loads(branch_write()), json.loads(branch_write())]).encode()
    assert verdict(world, "write", body) == "batch"
    empty_and_read = json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]).encode()
    assert verdict(world, "write", empty_and_read) == "batch"


@pytest.mark.parametrize("body", [b"", b"{", b"null", b'"text"', b"[1"])
def test_a_body_that_is_not_one_json_object_is_refused(world, body):
    assert verdict(world, "write", body) in ("json", "batch")


def test_a_partial_body_is_refused(world):
    assert verdict(world, "write", branch_write(), partial="true") == "partial"


def test_a_body_above_1_mib_is_refused(world):
    assert verdict(world, "write", branch_write(content="x" * (1024 * 1024))) == "size"


def test_an_unknown_route_is_refused(world):
    assert verdict(world, "infra-github/mcp", branch_write()) == "route"


@pytest.mark.parametrize("tool", ["delete_file", "create_repository", "fork_repository", "actions_get",
                                  "get_file_contents", "Sub_Issue_Write", "Create_Branch", "Actions_Run_Trigger"])
def test_a_tool_that_is_not_a_write_of_the_route_is_refused(world, tool):
    assert verdict(world, "write", call(tool, owner=OWNER, repo="tnwks-ops")) == "tool"


# --- Rule 1: the denylist and the scanner, on the whole call.

@pytest.mark.parametrize("term", TERMS + ["ZORBLAX", "Zorblaxs"])
def test_a_term_after_8_kib_is_refused(world, term):
    body = branch_write(content="x" * 9000 + f" {term} " + "y" * 100)
    assert len(body) > 8192
    assert verdict(world, "write", body) == "privacy"


def test_a_term_inside_a_longer_word_passes_as_privacy_check_does(world):
    assert verdict(world, "write", branch_write(content="azorblaxb")) == "admitted"


@pytest.mark.parametrize("where", ["message", "branch", "path"])
def test_a_term_in_each_argument_is_refused(world, where):
    args = {"owner": OWNER, "repo": "tnwks-ops", "path": "a.txt", "content": "text", "message": "m",
            "branch": "feat/x"}
    args[where] = f"{args[where]}-zorblax"
    assert verdict(world, "write", call("create_or_update_file", **args)) == "privacy"


def test_a_term_in_a_list_of_files_is_refused(world):
    body = call("push_files", owner=OWNER, repo="tnwks-ops", branch="feat/x", message="m",
                files=[{"path": "a", "content": "ok"}, {"path": "b", "content": "zorblax"}])
    assert verdict(world, "write", body) == "privacy"


def test_a_term_outside_the_arguments_is_refused(world):
    message = json.loads(branch_write())
    message["params"]["_meta"] = {"note": "zorblax"}
    assert verdict(world, "write", json.dumps(message).encode()) == "privacy"


def test_a_term_written_with_json_escapes_is_refused(world):
    body = branch_write(content="zorblax").replace(b"zorblax", b"\\u007aorblax")
    assert verdict(world, "write", body) == "privacy"


def test_a_key_form_that_the_scanner_finds_is_refused(world):
    assert verdict(world, "write", branch_write(content="x" * 9000 + " PLANTED_KEY_FORM")) == "secret"


def test_a_scanner_fault_refuses(world):
    assert verdict(world, "write", branch_write(content="PLANTED_FAULT")) == "betterleaks"


def test_a_scanner_that_does_not_run_refuses(world, monkeypatch):
    g, _, _ = world
    monkeypatch.setattr(g, "BETTERLEAKS", "/nonexistent/betterleaks")
    assert verdict(world, "write", branch_write()) == "betterleaks"


def test_the_denylist_reads_the_opaque_form_of_privacy_check(world):
    g, _, _ = world
    payload = "".join(f"{secrets.token_hex(8)} {t}\n" for t in TERMS)
    value = "#privacy-terms:v1:" + base64.b64encode(gzip.compress(payload.encode())).decode()
    assert g.read_terms(value + "\n") == TERMS
    for broken in ("#privacy-terms:v1:not base64!", "#privacy-terms:v2:AAAA", value + "\nmore"):
        with pytest.raises(ValueError):
            g.read_terms(broken)
    assert g.read_terms("# c\n\n zorblax \n") == ["zorblax"]


def test_the_guard_does_not_start_with_no_term(world, tmp_path, monkeypatch):
    g, _, _ = world
    empty = tmp_path / "empty"
    empty.write_text("# nothing\n")
    monkeypatch.setattr(g, "TERMS_FILE", str(empty))
    with pytest.raises(ValueError):
        g.Guard()


# --- Rule 2: no write to the default branch.

@pytest.mark.parametrize("branch", ["main", "MAIN", "refs/heads/main", None, "", " "])
def test_a_file_write_to_the_default_branch_or_none_is_refused(world, branch):
    args = {"owner": OWNER, "repo": "tnwks-ops", "path": "a", "content": "c", "message": "m"}
    if branch is not None:
        args["branch"] = branch
    assert verdict(world, "write", call("create_or_update_file", **args)) == "default-branch"
    args.pop("path"), args.pop("content")
    assert verdict(world, "write", call("push_files", files=[{"path": "a", "content": "c"}], **args)) == \
        "default-branch"


def test_the_default_branch_is_the_one_of_the_repository(world):
    # The renamed repository has the default branch trunk, and is on the ask list.
    body = branch_write(repo="renamed-canonical", branch="trunk")
    assert verdict(world, "ask", body) == "default-branch"
    assert verdict(world, "ask", branch_write(repo="renamed-canonical")) == "admitted"


def test_a_write_to_a_private_repository_default_branch_is_refused(world):
    """Threat row 42: the 11 private repositories have the guard alone."""
    _, _, gh = world
    gh.repos["private-repo"] = (9, "main")
    assert verdict(world, "write", branch_write(repo="private-repo", branch="main")) == "default-branch"


# --- Rule 3: a merge.

def test_a_merge_of_a_green_head_passes(world):
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


@pytest.mark.parametrize("expected", [None, "", "abc", SHA.upper(), OTHER_SHA])
def test_a_merge_with_no_head_or_another_head_is_refused(world, expected):
    extra = {} if expected is None else {"expectedHeadSha": expected}
    assert verdict(world, "write", merge(**extra)) == "merge-head"


@pytest.mark.parametrize("number", [0, -1, 1.5, True, "7", None])
def test_a_merge_with_no_valid_number_is_refused(world, number):
    body = call("merge_pull_request", owner=OWNER, repo="tnwks-ops", pullNumber=number, expectedHeadSha=SHA)
    assert verdict(world, "write", body) == "merge-head"


def test_a_merge_of_a_head_with_no_check_is_refused(world):
    _, _, gh = world
    gh.runs[SHA] = []
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-no-checks"


@pytest.mark.parametrize("status, conclusion", [
    ("completed", "failure"),
    ("completed", "cancelled"),
    ("completed", "timed_out"),
    ("completed", "action_required"),
    ("in_progress", None),
    ("queued", None),
])
def test_a_merge_of_a_head_with_a_check_that_is_not_green_is_refused(world, status, conclusion):
    _, _, gh = world
    gh.runs[SHA] = [check_run(i, f"check {i}") for i in range(150)] + [check_run(150, "last", conclusion, status)]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


def test_skipped_and_neutral_checks_are_green(world):
    _, _, gh = world
    gh.runs[SHA] = [check_run(i, c, c) for i, c in enumerate(("success", "skipped", "neutral"))]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


# Only the newest run of each check (app and name) counts, as branch
# protection reads them.

def test_an_older_failed_run_under_a_newer_green_run_passes(world):
    _, _, gh = world
    gh.runs[SHA] = [check_run(46830254708, "Owner label", "failure"), check_run(46830254999, "Owner label")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


def test_an_older_green_run_under_a_newer_failed_run_is_refused(world):
    _, _, gh = world
    gh.runs[SHA] = [check_run(46830254999, "Owner label", "failure"), check_run(46830254708, "Owner label")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


def test_the_same_name_from_another_app_is_another_check(world):
    _, _, gh = world
    gh.runs[SHA] = [check_run(1, "build", "failure", app=99), check_run(2, "build")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


def test_a_newest_run_in_progress_is_refused(world):
    _, _, gh = world
    gh.runs[SHA] = [check_run(1, "Owner label"), check_run(2, "Owner label", None, "in_progress")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


@pytest.mark.parametrize("broken", [
    {"app": None},
    {"app": {}},
    {"app": {"id": "15368"}},
    {"app": {"id": True}},
    {"name": None},
    {"name": ""},
    {"id": None},
    {"id": "7"},
])
def test_a_run_with_no_app_name_or_id_is_refused(world, broken):
    _, _, gh = world
    gh.runs[SHA] = [check_run(1, "lint"), {**check_run(2, "build"), **broken}]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


@pytest.mark.parametrize("state", ["failure", "error", "pending"])
def test_a_commit_status_that_is_not_success_refuses(world, state):
    _, _, gh = world
    gh.statuses[SHA] = [commit_status(1, "deploy"), commit_status(2, "deploy/other", state)]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


def test_a_commit_status_alone_counts_as_a_check(world):
    _, _, gh = world
    gh.runs[SHA] = []
    gh.statuses[SHA] = [commit_status(1, "deploy")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


# --- Rule 3: a check or status of GitHub Actions counts only from a run of its workflow.

def actions_status(status_id: int = 301, state: str = "success", run: int | None = 601,
                   context: str = "privacy / pr") -> dict:
    return commit_status(status_id, context, state, run, creator=ACTIONS_BOT)


@pytest.fixture
def checked(world):
    """checked-repo: lint from ci.yaml, and privacy / pr from privacy-pr.yaml
    after privacy.yaml, both tied and green."""
    _, _, gh = world
    gh.statuses[SHA] = [actions_status()]
    return world


def merge_checked() -> bytes:
    return merge("checked-repo", expectedHeadSha=SHA)


def test_a_merge_with_each_expected_check_from_its_workflow_passes(checked):
    assert verdict(checked, "write", merge_checked()) == "admitted"


def test_a_real_green_re_run_over_its_red_passes(checked):
    _, _, gh = checked
    gh.runs[SHA] = [check_run(1, "lint", "failure"), check_run(2, "lint")]
    assert verdict(checked, "write", merge_checked()) == "admitted"


@pytest.mark.parametrize("repo", ["checked-repo", "tnwks-ops"])
def test_a_forged_newer_green_over_a_real_red_is_refused(checked, repo):
    _, _, gh = checked
    gh.runs[SHA] = [check_run(1, "lint", "failure"), check_run(2, "lint")]
    gh.forged = {2}
    assert verdict(checked, "write", merge(repo, expectedHeadSha=SHA)) == "merge-checks"


def test_a_forged_green_with_no_real_run_is_refused(checked):
    _, _, gh = checked
    gh.forged = {1}
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


def test_a_head_with_only_forged_greens_has_no_checks(world):
    _, _, gh = world
    gh.forged = {1}
    gh.statuses[SHA] = [actions_status(context="anything")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-no-checks"


@pytest.mark.parametrize("forged", [{"status": "in_progress", "conclusion": None}, {"conclusion": "failure"}])
def test_a_forged_check_that_is_not_green_refuses(world, forged):
    _, _, gh = world
    gh.runs[SHA] = [check_run(1, "lint"), {**check_run(2, "anything"), **forged}]
    gh.forged = {2}
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-checks"


@pytest.mark.parametrize("run", [
    actions_run(503, "other.yaml", "pull_request"),
    actions_run(503, "ci.yaml", "push"),
    actions_run(503, "ci.yaml", "pull_request", branch="agent/other"),
    actions_run(503, "ci.yaml", "pull_request", head=OTHER_SHA),
])
def test_an_expected_check_from_another_run_is_not_tied(checked, run):
    _, _, gh = checked
    gh.actions[SHA] = [run, actions_run(502, "privacy.yaml", "pull_request")]
    gh.jobs[503] = [1]
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


def test_a_pending_then_green_privacy_status_of_its_run_passes(checked):
    _, _, gh = checked
    gh.statuses[SHA] = [actions_status(300, "pending"), actions_status(301)]
    assert verdict(checked, "write", merge_checked()) == "admitted"


@pytest.mark.parametrize("run", [None, 601])
def test_a_forged_green_privacy_status_over_a_real_red_is_refused(checked, run):
    _, _, gh = checked
    gh.run_details[601]["conclusion"] = "failure"
    gh.statuses[SHA] = [actions_status(301, "failure"), actions_status(302, run=run)]
    assert verdict(checked, "write", merge_checked()) == "merge-checks"


def test_a_forged_green_privacy_status_with_no_real_run_is_refused(checked):
    _, _, gh = checked
    gh.statuses[SHA] = [actions_status(run=None)]
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


@pytest.mark.parametrize("change", [
    {"path": ".github/workflows/other.yaml"},
    {"event": "push"},
    {"head_branch": "feat/x"},
    {"created_at": "2025-12-31T23:59:59Z"},
    {"status": "in_progress", "conclusion": None},
    {"conclusion": "failure"},
])
def test_a_green_privacy_status_of_another_run_is_not_tied(checked, change):
    _, _, gh = checked
    gh.run_details[601].update(change)
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


def test_a_privacy_status_with_no_run_of_privacy_on_the_head_is_not_tied(checked):
    _, _, gh = checked
    gh.actions[SHA] = [actions_run(501, "ci.yaml", "pull_request")]
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


@pytest.mark.parametrize("url", [
    "https://github.com/iT3E/tnwks-ops/actions/runs/601",
    "https://github.com/iT3E/checked-repo/actions/runs/601/attempts/1",
    "https://example.invalid/iT3E/checked-repo/actions/runs/601",
])
def test_a_privacy_status_whose_target_is_not_a_run_of_the_repository_is_not_tied(checked, url):
    _, _, gh = checked
    gh.statuses[SHA] = [{**actions_status(), "target_url": url}]
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


def test_a_privacy_status_of_another_creator_is_not_tied(checked):
    _, _, gh = checked
    gh.statuses[SHA] = [commit_status(301, "privacy / pr", run=601)]
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


def test_an_actions_status_that_is_not_tied_and_not_green_refuses(checked):
    _, _, gh = checked
    gh.statuses[SHA] = [actions_status(), actions_status(310, "failure", run=None, context="anything")]
    assert verdict(checked, "write", merge_checked()) == "merge-checks"


@pytest.mark.parametrize("kind", ["rules", "runs", "jobs", "run", "statuses"])
def test_a_read_of_actions_or_rules_that_fails_refuses(checked, kind):
    _, _, gh = checked
    gh.failing = {kind}
    assert verdict(checked, "write", merge_checked()) == "github"


@pytest.mark.parametrize("app", [ACTIONS, None])
def test_a_required_check_with_no_entry_refuses(world, app):
    _, _, gh = world
    gh.rules["tnwks-ops"] = [required_checks(("lint", app))]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-expected"


def test_a_required_check_of_another_app_needs_no_entry(world):
    _, _, gh = world
    gh.rules["tnwks-ops"] = [required_checks(("lint", 99))]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


NO_RULESETS = "Upgrade to GitHub Pro or make this repository public to enable this feature."


@pytest.mark.parametrize("status, message", [
    (403, NO_RULESETS), (404, NO_RULESETS), (403, NO_RULESETS.upper()), (403, NO_RULESETS.rstrip(".")),
])
def test_a_private_repository_on_a_plan_with_no_rulesets_has_no_rules(world, capsys, status, message):
    _, _, gh = world
    gh.rules_error = (status, message)
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"
    assert "write-guard result=ok step=rules repository=1 rulesets=not-on-plan" in capsys.readouterr().out


def test_the_expected_list_still_holds_on_a_plan_with_no_rulesets(checked):
    _, _, gh = checked
    gh.rules_error = (403, NO_RULESETS)
    gh.forged = {1}
    assert verdict(checked, "write", merge_checked()) == "merge-check-origin"


@pytest.mark.parametrize("status, message", [
    (403, "Resource not accessible by integration"),
    (404, "Not Found"),
    (403, ""),
    (403, NO_RULESETS + " Or not."),
    (500, NO_RULESETS),
    (None, ""),
])
def test_any_other_failed_read_of_the_rules_refuses(world, status, message):
    _, _, gh = world
    gh.rules_error = (status, message)
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "github"


RULES = "/repos/iT3E/some-private/rules/branches/main?per_page=100&page=1"


def real_get(monkeypatch, answer):
    """The get() of the guard, with urlopen giving answer: an exception to
    raise, or the body of a 200."""
    g = load_guard()
    monkeypatch.setattr(g, "token", lambda: "the-token")

    def urlopen(request, timeout):
        if isinstance(answer, BaseException):
            raise answer
        return io.BytesIO(answer)
    monkeypatch.setattr(g.urllib.request, "urlopen", urlopen)
    return g


def http_error(status: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://api.github.com" + RULES, status, "error", None, io.BytesIO(body))


@pytest.mark.parametrize("status", [403, 404, 500])
def test_a_read_that_github_refuses_logs_the_path_and_the_status(monkeypatch, capsys, status):
    body = json.dumps({"message": NO_RULESETS, "documentation_url": "https://docs.github.com"}).encode()
    g = real_get(monkeypatch, http_error(status, body))
    with pytest.raises(g.GitHubError) as e:
        g.get(RULES)
    assert (e.value.rule, e.value.status, e.value.message) == ("github", status, NO_RULESETS)
    # The path and the status only: no query, name, token or body.
    assert capsys.readouterr().out == (
        f"write-guard result=refused step=github path=/repos/{{owner}}/{{repo}}/rules/branches/{{branch}} "
        f"status={status}\n")


@pytest.mark.parametrize("answer, status", [
    (TimeoutError("timed out"), "timeout"),
    (urllib.error.URLError(TimeoutError("timed out")), "timeout"),
    (urllib.error.URLError("refused"), "none"),
    (b"not json", "invalid"),
])
def test_a_read_with_no_answer_logs_why(monkeypatch, capsys, answer, status):
    g = real_get(monkeypatch, answer)
    with pytest.raises(g.GitHubError) as e:
        g.get("/repos/iT3E/some-private/actions/runs/7/jobs?filter=all&per_page=100&page=1")
    assert e.value.status is None
    assert capsys.readouterr().out == (
        f"write-guard result=refused step=github path=/repos/{{owner}}/{{repo}}/actions/runs/7/jobs status={status}\n")


def test_an_answer_that_is_not_json_has_no_message(monkeypatch):
    g = real_get(monkeypatch, http_error(403, b"<html>"))
    with pytest.raises(g.GitHubError) as e:
        g.get(RULES)
    assert (e.value.status, e.value.message) == (403, "")


def test_a_file_path_is_left_out_of_the_log(monkeypatch, capsys):
    g = real_get(monkeypatch, http_error(404, b"{}"))
    with pytest.raises(g.GitHubError):
        g.get("/repos/iT3E/some-private/contents/docs/a%20b.md?ref=agent%2Fx")
    assert capsys.readouterr().out == \
        "write-guard result=refused step=github path=/repos/{owner}/{repo}/contents/{path} status=404\n"


@pytest.mark.parametrize("line", [
    "iT3E/r | check | x | .github/workflows/a.yaml",
    "iT3E/r | job | x | .github/workflows/a.yaml | push",
    "iT3E/r | check | x | a.yaml | push",
    "iT3E/r | check | x | .github/workflows/a.yaml | schedule",
    "iT3E/r | check | x | .github/workflows/a.yaml | workflow_run | .github/workflows/b.yaml pull_request",
    "iT3E/r | status | x | .github/workflows/a.yaml | workflow_run",
    "iT3E/r | status | x | .github/workflows/a.yaml | workflow_run | .github/workflows/b.yaml schedule",
    "iT3E/r | status | x | .github/workflows/a.yaml | push | .github/workflows/b.yaml pull_request",
    "r | check | x | .github/workflows/a.yaml | push",
])
def test_a_line_of_the_expected_list_that_does_not_parse_stops_the_guard(world, line):
    g, _, _ = world
    with pytest.raises(ValueError):
        g.read_expected(line + "\n")


def test_a_name_twice_in_the_expected_list_stops_the_guard(world):
    g, _, _ = world
    with pytest.raises(ValueError):
        g.read_expected("iT3E/r | check | x | .github/workflows/a.yaml | push\n" * 2)


def required_actions_checks() -> set[tuple[str, str]]:
    """The checks of GitHub Actions that the rulesets of main.tf require,
    by repository."""
    required, repo, local, shared = set(), None, None, {}
    for line in MAIN_TF.read_text().splitlines():
        code = line.split("#", 1)[0]
        m = re.fullmatch(r"    ([a-z0-9-]+) = \{", line)
        if m:
            repo = m[1]
        elif repo is None and (n := re.match(r"  ([a-z0-9_]+) = ", line)):
            local = n[1]
        names = re.findall(r'"([^"]+)"\s*=\s*local\.github_actions_app_id', code)
        if repo is None:
            # A shared ruleset of the locals (privacy_pr_ruleset): its checks
            # count for each repository that uses it.
            shared.setdefault(local, set()).update(names)
            continue
        names += [c for u in re.findall(r"local\.([a-z0-9_]+)", code) for c in shared.get(u, ())]
        for name in names:
            required.add((f"it3e/{repo}", name))
    return required


def test_the_expected_list_holds_each_required_check_of_github_actions_in_main_tf(world):
    g, _, _ = world
    real = g.read_expected(EXPECTED.read_text())
    required = required_actions_checks()
    assert required
    assert {(repo, name) for repo, entries in real.items() for name in entries} == required


def test_each_workflow_of_tnwks_ops_in_the_expected_list_is_in_the_repository(world):
    g, _, _ = world
    for entry in g.read_expected(EXPECTED.read_text())["it3e/tnwks-ops"].values():
        assert (ROOT / entry.workflow).is_file(), entry.workflow


# --- Rule 3: a pull request goes into the default branch only.

def create_pull(repo: str = "tnwks-ops", **extra) -> bytes:
    args = {"owner": OWNER, "repo": repo, "title": "docs: a change", "head": "agent/x", "base": "main"}
    return call("create_pull_request", **{**args, **extra})


def update_pull(repo: str = "tnwks-ops", **extra) -> bytes:
    return call("update_pull_request", owner=OWNER, repo=repo, pullNumber=7, title="docs: a change", **extra)


@pytest.mark.parametrize("base", ["main", "refs/heads/main"])
def test_a_pull_request_into_the_default_branch_passes(world, base):
    assert verdict(world, "write", create_pull(base=base)) == "admitted"
    assert verdict(world, "write", update_pull(base=base)) == "admitted"


def test_an_update_that_leaves_the_base_out_passes(world):
    assert verdict(world, "write", update_pull()) == "admitted"


@pytest.mark.parametrize("base", ["feat/x", "agent/y", "MAIN", "refs/heads/feat/x", " main", "", None, 7])
def test_a_pull_request_into_another_branch_is_refused(world, base):
    assert verdict(world, "write", create_pull(base=base)) == "pr-base"
    assert verdict(world, "write", update_pull(base=base)) == "pr-base"


def test_a_create_with_no_base_is_refused(world):
    body = call("create_pull_request", owner=OWNER, repo="tnwks-ops", title="docs: a change", head="agent/x")
    assert verdict(world, "write", body) == "pr-base"


def test_the_base_is_the_default_branch_of_that_repository(world):
    assert verdict(world, "write", create_pull("renamed-canonical", base="trunk")) == "admitted"
    assert verdict(world, "write", create_pull("renamed-canonical", base="main")) == "pr-base"


def test_a_merge_into_the_default_branch_passes(world):
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


@pytest.mark.parametrize("base", ["feat/x", "MAIN", None])
def test_a_merge_of_a_pull_request_into_another_branch_is_refused(world, base):
    _, _, gh = world
    gh.bases[("tnwks-ops", 7)] = base
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "pr-base"


@pytest.mark.parametrize("default", [None, "", 7])
def test_a_default_branch_that_github_does_not_give_refuses(world, default):
    _, _, gh = world
    gh.repos["tnwks-ops"] = (1, default)
    gh.bases[("tnwks-ops", 7)] = "main"
    assert verdict(world, "write", create_pull()) == "pr-base"
    assert verdict(world, "write", update_pull(base="main")) == "pr-base"
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "pr-base"


# --- Rule 7: a rerun of a pull request run.

def rerun(method: str = "rerun_failed_jobs", run_id=11, repo: str = "tnwks-ops", **extra) -> bytes:
    return call("actions_run_trigger", method=method, owner=OWNER, repo=repo, run_id=run_id, **extra)


@pytest.mark.parametrize("method", ["rerun_failed_jobs", "rerun_workflow_run"])
def test_a_rerun_of_a_pull_request_run_passes(world, method):
    _, _, gh = world
    assert verdict(world, "write", rerun(method)) == "admitted"
    assert gh.calls[-1] == "/repos/iT3E/tnwks-ops/actions/runs/11"


def test_a_rerun_with_a_run_id_of_a_float_that_is_whole_passes(world):
    assert verdict(world, "write", rerun(run_id=11.0)) == "admitted"


@pytest.mark.parametrize("method", ["run_workflow", "cancel_workflow_run", "delete_workflow_run_logs",
                                    "Rerun_Failed_Jobs", "", None, ["rerun_failed_jobs"]])
def test_a_trigger_that_is_not_a_rerun_is_refused(world, method):
    assert verdict(world, "write", rerun(method)) == "rerun-method"


@pytest.mark.parametrize("extra", [{"METHOD": "run_workflow"}, {"Method": "run_workflow"}, {"workflow_id": "ci.yaml"},
                                   {"ref": "main"}, {"inputs": {}}, {"REPO": "tnwks-agent-image"},
                                   {"Run_Id": 12}])
def test_a_rerun_with_another_argument_is_refused(world, extra):
    """The guard reads only method, owner, repo and run_id, so it admits no
    other key: a key it does not read never reaches the server. The pinned
    server (2.2.0) ignores a key in another case, but the guard does not
    lean on that."""
    assert verdict(world, "write", rerun(**extra)) == "rerun-args"


def test_a_rerun_with_no_run_id_is_refused(world):
    assert verdict(world, "write", call("actions_run_trigger", method="rerun_failed_jobs", owner=OWNER,
                                        repo="tnwks-ops")) == "rerun-args"


@pytest.mark.parametrize("run_id", [0, -11, 11.5, "11", True, None])
def test_a_run_id_that_is_not_a_whole_number_above_zero_is_refused(world, run_id):
    assert verdict(world, "write", rerun(run_id=run_id)) == "rerun-run"


@pytest.mark.parametrize("run_id", [12, 13, 14, 15, 16, 17])
def test_a_rerun_of_a_run_that_is_not_of_a_pull_request_off_the_default_branch_is_refused(world, run_id):
    assert verdict(world, "write", rerun(run_id=run_id)) == "rerun-run"


def test_a_rerun_of_a_run_that_github_does_not_give_is_refused(world):
    assert verdict(world, "write", rerun(run_id=99)) == "github"


def test_a_rerun_holds_to_the_route_and_the_name(world):
    assert verdict(world, "write", rerun(repo="tnwks-agent-image")) == "admitted"
    assert verdict(world, "ask", rerun(repo="tnwks-agent-image")) == "admitted"
    assert verdict(world, "ask", rerun()) == "not-ask-list"
    assert verdict(world, "write", rerun(repo="TNWKS-ops")) == "name"


# --- Rule 4: a link write.

@pytest.mark.parametrize("value", [True, "true", 1])
def test_a_symlink_write_is_refused(world, value):
    assert verdict(world, "write", branch_write(allow_symlink_write=value)) == "symlink"


def test_a_symlink_write_that_is_off_passes(world):
    assert verdict(world, "write", branch_write(allow_symlink_write=False)) == "admitted"


# --- Rule 5: who gets reached.

@pytest.mark.parametrize("key", ["reviewers", "assignees"])
def test_people_other_than_the_owner_are_refused(world, key):
    tool = "update_pull_request" if key == "reviewers" else "issue_write"
    base = {"owner": OWNER, "repo": "tnwks-ops", "pullNumber": 7} if key == "reviewers" else \
        {"owner": OWNER, "repo": "tnwks-ops", "method": "create", "title": "t"}
    assert verdict(world, "write", call(tool, **base, **{key: [OWNER]})) == "admitted"
    assert verdict(world, "write", call(tool, **base, **{key: [OWNER.lower()]})) == "admitted"
    assert verdict(world, "write", call(tool, **base, **{key: [OWNER, "someone"]})) == "person"
    assert verdict(world, "write", call(tool, **base, **{key: "someone"})) == "person"


@pytest.mark.parametrize("text", ["thanks @someone", "@org/team please", "cc @iT3E/team", "(@someone)",
                                  "@someone-else."])
def test_a_mention_of_anyone_but_the_owner_is_refused(world, text):
    body = call("add_issue_comment", owner=OWNER, repo="tnwks-ops", issue_number=1, body=text)
    assert verdict(world, "write", body) == "mention"
    assert verdict(world, "write", branch_write(message=text)) == "mention"


@pytest.mark.parametrize("text", ["for @iT3E", "for @it3e.", "mail a@b.example", "x@y", "no mention"])
def test_the_owner_and_an_address_are_not_a_mention(world, text):
    body = call("add_issue_comment", owner=OWNER, repo="tnwks-ops", issue_number=1, body=text)
    assert verdict(world, "write", body) == "admitted"


# --- Rule 6 and the routes, with names compared as GitHub gives them.

@pytest.mark.parametrize("owner,repo", [("it3e", "tnwks-ops"), (OWNER, "TNWKS-OPS"), (OWNER, "Tnwks-Ops")])
def test_a_name_in_another_case_is_refused(world, owner, repo):
    assert verdict(world, "write", branch_write(owner=owner, repo=repo)) == "name"


@pytest.mark.parametrize("repo", ["tnwks-agent-image", "github-workflows"])
def test_an_ask_list_repository_takes_each_write_on_infra_github(world, repo):
    assert verdict(world, "write", branch_write(repo=repo)) == "admitted"
    # Each write tool, not only a file write.
    body = call("add_issue_comment", owner=OWNER, repo=repo, issue_number=1, body="ok")
    assert verdict(world, "write", body) == "admitted"
    body = call("create_pull_request", owner=OWNER, repo=repo, title="t", head="feat/x", base="main")
    assert verdict(world, "write", body) == "admitted"


@pytest.mark.parametrize("repo", ["TNWKS-Agent-Image", "GitHub-Workflows"])
def test_an_ask_list_repository_in_another_case_is_refused_by_the_name(world, repo):
    assert verdict(world, "write", branch_write(repo=repo)) == "name"


def test_an_ask_list_repository_keeps_rule_2_on_infra_github(world):
    assert verdict(world, "write", branch_write(repo="tnwks-agent-image", branch="main")) == "default-branch"


def test_an_ask_list_repository_passes_on_infra_github_ask(world):
    assert verdict(world, "ask", branch_write(repo="tnwks-agent-image")) == "admitted"
    assert verdict(world, "ask", merge(repo="tnwks-agent-image", expectedHeadSha=SHA)) == "admitted"


# --- sub_issue_write: the checks of issue_write, and three methods.

def sub_issue(repo: str = "tnwks-ops", **extra) -> bytes:
    args = {"method": "add", "issue_number": 1, "sub_issue_id": 42}
    args.update(extra)
    return call("sub_issue_write", owner=OWNER, repo=repo, **args)


@pytest.mark.parametrize("method", ["add", "remove", "reprioritize"])
@pytest.mark.parametrize("repo", ["tnwks-ops", "tnwks-coe"])
def test_a_sub_issue_write_passes_on_infra_github(world, repo, method):
    assert verdict(world, "write", sub_issue(repo=repo, method=method)) == "admitted"


@pytest.mark.parametrize("route,repo,rule", [
    ("ask", "tnwks-ops", "not-ask-list"),
    ("ask", "tnwks-coe", "not-ask-list"),
    ("write", "TNWKS-ops", "name"),
    ("write", "TNWKS-Agent-Image", "name"),
])
def test_a_sub_issue_write_is_refused_where_issue_write_is(world, route, repo, rule):
    issue = call("issue_write", owner=OWNER, repo=repo, method="update", issue_number=1, title="t")
    assert verdict(world, route, issue) == rule
    assert verdict(world, route, sub_issue(repo=repo)) == rule


def test_a_sub_issue_write_on_the_ask_list_passes_on_infra_github_ask(world):
    assert verdict(world, "ask", sub_issue(repo="tnwks-agent-image")) == "admitted"


@pytest.mark.parametrize("method", [None, "delete", "ADD", ["add"]])
def test_a_sub_issue_write_with_another_method_is_refused(world, method):
    assert verdict(world, "write", sub_issue(method=method)) == "sub-issue-method"


@pytest.mark.parametrize("method", ["add", "remove", "reprioritize"])
@pytest.mark.parametrize("value", [True, "true", 1, 0, "false", []])
def test_a_sub_issue_write_with_replace_parent_is_refused(world, method, value):
    assert verdict(world, "write", sub_issue(method=method, replace_parent=value)) == "sub-issue-replace-parent"


@pytest.mark.parametrize("extra", [{}, {"replace_parent": False}, {"replace_parent": None}])
def test_an_add_without_replace_parent_passes_with_no_read(world, extra):
    # Any issue ID: GitHub refuses an add of an issue that has a parent.
    _, _, gh = world
    assert verdict(world, "write", sub_issue(sub_issue_id=99, **extra)) == "admitted"
    assert not [c for c in gh.calls if "/sub_issues" in c]


@pytest.mark.parametrize("method", ["remove", "reprioritize"])
def test_a_remove_or_reprioritize_of_a_child_passes(world, method):
    _, _, gh = world
    assert verdict(world, "write", sub_issue(method=method, sub_issue_id=43)) == "admitted"
    assert "/repos/iT3E/tnwks-ops/issues/1/sub_issues?per_page=100&page=1" in gh.calls


@pytest.mark.parametrize("key", ["after_id", "before_id"])
def test_a_reprioritize_next_to_a_child_passes(world, key):
    assert verdict(world, "write", sub_issue(method="reprioritize", sub_issue_id=43, **{key: 44})) == "admitted"


@pytest.mark.parametrize("method", ["remove", "reprioritize"])
@pytest.mark.parametrize("child", [99, 1, "42", None, 42.5, True])
def test_a_remove_or_reprioritize_of_a_non_child_is_refused(world, method, child):
    assert verdict(world, "write", sub_issue(method=method, sub_issue_id=child)) == "sub-issue-not-child"


@pytest.mark.parametrize("key", ["after_id", "before_id"])
@pytest.mark.parametrize("other", [99, "44", 0])
def test_a_reprioritize_next_to_a_non_child_is_refused(world, key, other):
    body = sub_issue(method="reprioritize", sub_issue_id=43, **{key: other})
    assert verdict(world, "write", body) == "sub-issue-not-child"


def test_a_child_of_another_parent_is_refused(world):
    _, _, gh = world
    gh.sub_issues[("tnwks-ops", 2)] = [77]
    assert verdict(world, "write", sub_issue(method="remove", issue_number=1, sub_issue_id=77)) == "sub-issue-not-child"
    assert verdict(world, "write", sub_issue(method="remove", issue_number=2, sub_issue_id=77)) == "admitted"


@pytest.mark.parametrize("number", [0, -1, "1", None])
def test_a_remove_with_no_parent_number_is_refused(world, number):
    assert verdict(world, "write", sub_issue(method="remove", issue_number=number)) == "sub-issue-not-child"


@pytest.mark.parametrize("method", ["remove", "reprioritize"])
def test_a_failed_read_of_the_sub_issues_refuses(world, method):
    # No such parent in the stand-in: the read fails, so the write is refused.
    assert verdict(world, "write", sub_issue(method=method, issue_number=9)) == "github"


def test_a_parent_with_more_pages_than_the_guard_reads_is_refused(world):
    _, _, gh = world
    gh.sub_issues[("tnwks-ops", 1)] = list(range(1000, 1000 + 100 * 3)) + [42]
    assert verdict(world, "write", sub_issue(method="remove")) == "github"


# --- Rule 3 on the ask list: the review of the owner.

def review(state: str, login: str = OWNER, commit: str = SHA) -> dict:
    """A review as GET /pulls/{n}/reviews gives it, with the keys the guard
    reads."""
    return {"user": {"login": login}, "state": state, "commit_id": commit}


def ask_merge() -> bytes:
    return merge(repo="tnwks-agent-image", expectedHeadSha=SHA)


def test_a_merge_on_the_ask_list_needs_the_review_of_the_owner(world):
    _, _, gh = world
    assert verdict(world, "write", ask_merge()) == "merge-owner-review"
    gh.reviews[("tnwks-agent-image", 7)] = [review("APPROVED")]
    assert verdict(world, "write", ask_merge()) == "admitted"


def test_the_owner_review_matches_the_login_in_any_case(world):
    _, _, gh = world
    gh.reviews[("tnwks-agent-image", 7)] = [review("APPROVED", login=OWNER.lower())]
    assert verdict(world, "write", ask_merge()) == "admitted"


@pytest.mark.parametrize("reviews", [
    [review("APPROVED", commit=OTHER_SHA)],
    [review("APPROVED", login="someone")],
    [review("COMMENTED")],
    [review("APPROVED"), review("CHANGES_REQUESTED")],
    [review("APPROVED"), review("DISMISSED")],
    [review("APPROVED"), review("APPROVED", commit=OTHER_SHA)],
])
def test_a_merge_on_the_ask_list_without_an_approval_at_the_head_is_refused(world, reviews):
    _, _, gh = world
    gh.reviews[("tnwks-agent-image", 7)] = reviews
    assert verdict(world, "write", ask_merge()) == "merge-owner-review"


@pytest.mark.parametrize("reviews", [
    [review("CHANGES_REQUESTED", commit=OTHER_SHA), review("APPROVED")],
    [review("APPROVED"), review("COMMENTED")],
    [review("APPROVED"), review("APPROVED", login="someone", commit=OTHER_SHA)],
])
def test_the_newest_decision_of_the_owner_counts(world, reviews):
    _, _, gh = world
    gh.reviews[("tnwks-agent-image", 7)] = reviews
    assert verdict(world, "write", ask_merge()) == "admitted"


def test_the_owner_review_reads_each_page(world):
    _, _, gh = world
    gh.reviews[("tnwks-agent-image", 7)] = [review("COMMENTED", login="someone")] * 100 + [review("APPROVED")]
    assert verdict(world, "write", ask_merge()) == "admitted"


def test_the_checks_still_hold_on_the_ask_list(world):
    _, _, gh = world
    gh.reviews[("tnwks-agent-image", 7)] = [review("APPROVED")]
    gh.runs[SHA] = [check_run(1, "lint", conclusion="failure")]
    assert verdict(world, "write", ask_merge()) == "merge-checks"
    assert verdict(world, "write", merge(repo="tnwks-agent-image", expectedHeadSha=OTHER_SHA)) == "merge-head"


def test_a_merge_off_the_list_or_on_the_ask_route_needs_no_review(world):
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"
    assert verdict(world, "ask", ask_merge()) == "admitted"


def test_reviews_that_github_does_not_give_refuse(world, monkeypatch):
    g, _, gh = world
    real = gh.get
    monkeypatch.setattr(g, "get", lambda path: {} if "/reviews" in path else real(path))
    assert verdict(world, "write", ask_merge()) == "github"


# --- Rule 3 in any repository: a change of a workflow file needs the
# review of the owner.

WORKFLOW = {"filename": ".github/workflows/ci.yaml", "status": "modified"}


def test_a_merge_that_changes_a_workflow_file_with_no_review_is_refused(world):
    _, _, gh = world
    gh.files[("tnwks-ops", 7)] = [{"filename": "docs/a.md"}, WORKFLOW]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-workflow-review"
    # A review of another login, or one that asks for changes, is no
    # approval of the owner.
    gh.reviews[("tnwks-ops", 7)] = [review("APPROVED", login="someone-else")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-workflow-review"
    gh.reviews[("tnwks-ops", 7)] = [review("APPROVED"), review("CHANGES_REQUESTED")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-workflow-review"


def test_a_merge_that_changes_a_workflow_file_with_the_owner_review_at_the_head_passes(world):
    _, _, gh = world
    gh.files[("tnwks-ops", 7)] = [WORKFLOW]
    gh.reviews[("tnwks-ops", 7)] = [review("APPROVED")]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"


def test_a_merge_that_changes_a_workflow_file_with_a_review_of_an_older_head_is_refused(world):
    _, _, gh = world
    gh.files[("tnwks-ops", 7)] = [WORKFLOW]
    gh.reviews[("tnwks-ops", 7)] = [review("APPROVED", commit=OTHER_SHA)]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-workflow-review"


@pytest.mark.parametrize("file", [
    {"filename": ".github/workflows/sub/x.yml", "status": "added"},
    {"filename": ".github/WORKFLOWS/ci.yaml", "status": "added"},
    {"filename": "old/ci.yaml", "previous_filename": ".github/workflows/ci.yaml", "status": "renamed"},
    {"filename": ".github/workflows/ci.yaml", "status": "removed"},
])
def test_each_change_of_a_workflow_file_needs_the_review(world, file):
    _, _, gh = world
    gh.files[("tnwks-ops", 7)] = [file]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-workflow-review"


def test_the_files_of_each_page_are_read(world):
    _, _, gh = world
    gh.files[("tnwks-ops", 7)] = [{"filename": f"docs/{i}.md"} for i in range(150)] + [WORKFLOW]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "merge-workflow-review"
    assert any(p.endswith("/pulls/7/files?per_page=100&page=2") for p in gh.calls)


@pytest.mark.parametrize("answer", [{}, None, [{"filename": ""}], ["a.txt"], [{"status": "added"}]])
def test_files_that_github_does_not_give_refuse(world, monkeypatch, answer):
    g, _, gh = world
    real = gh.get
    monkeypatch.setattr(g, "get", lambda path: answer if "/files" in path else real(path))
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "github"


def test_a_read_of_the_files_that_fails_refuses(world, monkeypatch):
    g, _, gh = world
    real = gh.get

    def failing(path):
        if "/files" in path:
            raise g.Refused("github")
        return real(path)

    monkeypatch.setattr(g, "get", failing)
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "github"


def test_fewer_files_than_the_pull_request_counts_refuse(world, monkeypatch):
    """GitHub lists 3000 files at most: a pull request with more could hide
    a workflow file."""
    g, _, gh = world
    real = gh.get

    def more(path):
        answer = real(path)
        return {**answer, "changed_files": 3001} if path.endswith("/pulls/7") else answer

    monkeypatch.setattr(g, "get", more)
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "github"


def test_a_merge_with_no_workflow_file_keeps_the_rules_of_today(world):
    _, _, gh = world
    gh.files[("tnwks-ops", 7)] = [{"filename": "docs/workflows.md"}, {"filename": "github/workflows/x.yaml"},
                                  {"filename": ".github/actions/x/action.yaml"}]
    assert verdict(world, "write", merge(expectedHeadSha=SHA)) == "admitted"
    # The ask list still needs its own review, with its own refusal.
    gh.files[("tnwks-agent-image", 7)] = [WORKFLOW]
    assert verdict(world, "write", ask_merge()) == "merge-owner-review"
    gh.reviews[("tnwks-agent-image", 7)] = [review("APPROVED")]
    assert verdict(world, "write", ask_merge()) == "admitted"


def test_the_card_of_infra_github_ask_needs_no_workflow_review(world):
    _, _, gh = world
    gh.files[("tnwks-agent-image", 7)] = [WORKFLOW]
    assert verdict(world, "ask", ask_merge()) == "admitted"


@pytest.mark.parametrize("repo", ["tnwks-ops", "public-docs"])
def test_a_repository_off_the_list_is_refused_on_infra_github_ask(world, repo):
    assert verdict(world, "ask", branch_write(repo=repo)) == "not-ask-list"


def test_a_renamed_repository_matches_by_its_id(world):
    """The list holds the old name (an alias). A call by the new name in
    another case is matched by the ID and refused by rule 6; a call by the
    exact new name passes on both routes, and a merge on infra-github needs
    the review of the owner, as for each repository of the list."""
    assert verdict(world, "ask", branch_write(repo="Renamed-Canonical")) == "name"
    assert verdict(world, "write", branch_write(repo="Renamed-Canonical")) == "name"
    assert verdict(world, "ask", branch_write(repo="renamed-canonical")) == "admitted"
    assert verdict(world, "write", branch_write(repo="renamed-canonical")) == "admitted"
    assert verdict(world, "write", merge(repo="renamed-canonical", expectedHeadSha=SHA)) == "merge-owner-review"
    # The old name itself is not the name of GitHub.
    assert verdict(world, "ask", branch_write(repo="old-alias")) == "name"


def test_a_repository_that_does_not_resolve_is_refused(world):
    assert verdict(world, "write", branch_write(repo="no-such-repo")) == "github"
    assert verdict(world, "write", branch_write(owner="someone-else")) == "github"


@pytest.mark.parametrize("args", [{}, {"owner": OWNER}, {"repo": "tnwks-ops"}, {"owner": 1, "repo": "x"}])
def test_a_write_with_no_owner_or_repo_is_refused(world, args):
    assert verdict(world, "write", call("add_issue_comment", issue_number=1, body="b", **args)) == "repository"


def test_an_entry_that_does_not_resolve_refuses_each_write_on_both_routes(world, capsys):
    _, guard, gh = world
    gh.aliases.clear()
    guard.resolve()
    out = capsys.readouterr().out
    assert "result=failed step=ask-list entry=3" in out
    assert "old-alias" not in out and "renamed" not in out
    for route in ("write", "ask"):
        assert verdict(world, route, branch_write()) == "ask-list-unresolved"
        assert verdict(world, route, branch_write(repo="tnwks-agent-image")) == "ask-list-unresolved"
    # A read message still passes: initialize and tools/list write nothing.
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
    assert verdict(world, "write", body) == "admitted"
    gh.aliases["old-alias"] = "renamed-canonical"
    guard.resolve()
    assert verdict(world, "write", branch_write()) == "admitted"


def test_a_list_that_did_not_resolve_at_start_refuses(world):
    g, _, gh = world
    gh.down = True
    guard = g.Guard()
    guard.resolve()
    assert verdict((g, guard, gh), "write", branch_write()) == "ask-list-unresolved"


def test_a_pending_token_refuses(world, tmp_path, monkeypatch):
    g, _, _ = world
    token = tmp_path / "token"
    token.write_text("pending\n")
    monkeypatch.setattr(g, "TOKEN_FILE", str(token))
    with pytest.raises(g.Refused):
        g.token()


# --- The log.

def serve(world):
    g, guard, _ = world
    server = g.http.server.ThreadingHTTPServer(("127.0.0.1", 0), g.handler(guard))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def post(server, path: str, body: bytes, headers: dict | None = None, chunked: bool = False) -> int:
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    try:
        if chunked:
            conn.putrequest("POST", path)
            conn.putheader("Transfer-Encoding", "chunked")
            for k, v in (headers or {}).items():
                conn.putheader(k, v)
            conn.endheaders()
            for i in range(0, len(body), 3000):
                piece = body[i:i + 3000]
                conn.send(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
            conn.send(b"0\r\n\r\n")
        else:
            conn.request("POST", path, body=body, headers=headers or {})
        return conn.getresponse().status
    finally:
        conn.close()


def test_the_service_answers_2xx_to_admit_and_403_to_refuse(world, capsys):
    server = serve(world)
    try:
        assert post(server, "/write", branch_write(), {"x-envoy-auth-partial-body": "false"}) == 200
        assert post(server, "/write", branch_write(), chunked=True) == 200
        assert post(server, "/write", branch_write(content="x" * 9000 + " zorblax"), chunked=True) == 403
        assert post(server, "/write", branch_write(), {"x-envoy-auth-partial-body": "true"}) == 403
        assert post(server, "/ask", branch_write()) == 403
        assert post(server, "/other", branch_write()) == 403
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
        conn.request("GET", "/healthz")
        assert conn.getresponse().status == 200
        conn.close()
    finally:
        server.shutdown()
    out = capsys.readouterr().out
    for word in ("zorblax", "tnwks-ops", "feat/x", "a.txt"):
        assert word not in out, word
    assert "write-guard result=refused tool=create_or_update_file repository=- rule=privacy" in out
    assert "write-guard result=refused tool=create_or_update_file repository=1 rule=not-ask-list" in out


def test_a_refusal_logs_the_tool_the_id_and_the_rule_only(world, capsys):
    server = serve(world)
    try:
        assert post(server, "/write", branch_write(repo="TNWKS-Agent-Image")) == 403
        assert post(server, "/write", merge(expectedHeadSha=OTHER_SHA)) == 403
    finally:
        server.shutdown()
    lines = [x for x in capsys.readouterr().out.splitlines() if "refused" in x]
    assert lines == ["write-guard result=refused tool=create_or_update_file repository=2 rule=name",
                     "write-guard result=refused tool=merge_pull_request repository=1 rule=merge-head"]


# --- The manifests and the gateway.

def gateway() -> dict:
    return yaml.safe_load(GATEWAY_CONFIG.read_text())


def route(name: str) -> dict:
    (r,) = [r for r in gateway()["routes"] if r["name"] == name]
    return r


def rule_list(name: str) -> list[str]:
    allow = route(name)["policies"]["mcpAuthorization"]["rules"][0]["allow"]
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", allow, re.DOTALL)
    return re.findall(r'"([^"]+)"', names)


@pytest.mark.parametrize("name,path", [("infra-github", "/write"), ("infra-github-ask", "/ask"),
                                       ("infra-github-edit", "/edit")])
def test_the_gateway_sends_each_request_of_a_write_route_to_the_guard(name, path):
    g = load_guard()
    policy = route(name)["policies"]["extAuthz"]
    assert policy == {
        "host": "write-guard.agents-infra.svc.cluster.local:8080",
        "protocol": {"http": {"path": f'"{path}"'}},
        # The content type only: never the key of the agent.
        "includeRequestHeaders": ["content-type"],
        "includeRequestBody": {"maxRequestBytes": 1048576, "allowPartialMessage": False},
        "failureMode": {"denyWithStatus": 403},
        "policies": {"http": {"requestTimeout": "40s"}},
    }
    assert g.ROUTES[path] == {"infra-github": "write", "infra-github-ask": "ask", "infra-github-edit": "edit"}[name]
    assert g.MAX_BODY == policy["includeRequestBody"]["maxRequestBytes"]
    # No condition: each request, a batch too, goes to the guard.
    assert "conditional" not in policy
    # The edit route has the one tool of the edit server, and no other.
    want = [g.EDIT_TOOL] if name == "infra-github-edit" else sorted(g.WRITE_TOOLS)
    assert sorted(rule_list(name)) == want
    assert route(name)["policies"]["timeout"]["requestTimeout"] == "60s"
    clients = {k["metadata"]["client"] for k in route(name)["policies"]["apiKey"]["keys"]}
    assert clients == {"infra"}
    assert "mcpGuardrails" not in route(name)["policies"]


def test_the_read_route_has_the_reads_and_no_guard():
    g = load_guard()
    r = route("infra-github-read")
    assert "extAuthz" not in r["policies"] and "mcpGuardrails" not in r["policies"]
    assert rule_list("infra-github-read")
    assert not set(rule_list("infra-github-read")) & g.WRITE_TOOLS


def test_the_write_tools_leave_out_each_tool_of_the_design():
    """No settings, rulesets, repository create, fork or delete, file
    delete, workflow file, gist or alert tool. The one Actions write,
    actions_run_trigger, is held to reruns (rule 7)."""
    g = load_guard()
    for tool in g.WRITE_TOOLS:
        assert not re.search(r"delete|fork|create_repository|setting|ruleset|workflow|gist|alert|star|secret",
                             tool), tool


def test_the_server_lists_the_reads_and_writes_of_the_routes():
    (dep,) = [d for d in yaml.safe_load_all(
        (ROOT / "kubernetes/apps/ai/agents/infra/github-mcp/app/deployment.yaml").read_text())
        if d and d["kind"] == "Deployment"]
    (server,) = [c for c in dep["spec"]["template"]["spec"]["containers"] if c["name"] == "server"]
    (tools,) = [a for a in server["args"] if a.startswith("--tools=")]
    want = sorted(rule_list("infra-github-read") + rule_list("infra-github"))
    assert tools.removeprefix("--tools=").split(",") == want
    assert rule_list("infra-github") == rule_list("infra-github-ask")
    assert "--read-only" not in server["args"] and "--lockdown-mode" in server["args"]
    assert "--toolsets=" in server["args"]


def test_the_guard_runs_with_the_read_token_the_denylist_and_the_pinned_images():
    docs = [d for d in yaml.safe_load_all((APP / "deployment.yaml").read_text()) if d]
    (dep,) = [d for d in docs if d["kind"] == "Deployment"]
    spec = dep["spec"]["template"]["spec"]
    (init,) = spec["initContainers"]
    (c,) = spec["containers"]
    # The scanner at the version of the hook of this repository.
    hook = [r for r in yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())["repos"]
            if r["repo"] == "https://github.com/betterleaks/betterleaks"]
    assert init["image"].startswith(f"ghcr.io/betterleaks/betterleaks:{hook[0]['rev']}@sha256:")
    assert hook[0]["rev"] == "v1.10.1"
    assert c["image"] == next(d for d in yaml.safe_load_all(
        (ROOT / "kubernetes/apps/ai/agents/infra/checks/app/mcp-gateway-probe.yaml").read_text())
        if d)["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["image"]
    assert c["command"] == ["python3", "-I", "/app/guard.py"]
    assert c["resources"] == {"requests": {"cpu": "10m", "memory": "32Mi"}, "limits": {"memory": "128Mi"}}
    vols = {v["name"]: v for v in spec["volumes"]}
    assert vols["token"]["secret"]["secretName"] == "github-guard-token"
    assert vols["terms"]["secret"]["secretName"] == "write-guard-terms"
    assert spec["automountServiceAccountToken"] is False
    for x in (init, c):
        assert x["securityContext"]["readOnlyRootFilesystem"] is True
        assert x["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    # No other pod mounts the denylist or the read token. The git gate of
    # infra reads the denylist too (docs/apps/git-gate.md), never the read
    # token.
    own = (APP.parent, ROOT / "kubernetes/apps/ai/agents/infra/github-token")
    gate = ROOT / "kubernetes/apps/ai/agents/infra/git-gate"
    # The merge check reads the same terms from a byte copy of the Secret of
    # the guard in agents-workflows, which keeps the name write-guard-terms
    # as the sops MAC covers it (docs/apps/merge-check.md): the copy, its
    # kustomization, the Job template and the admission policy name it, and
    # no other file of the run receiver.
    receiver = ROOT / "kubernetes/apps/ai/agents/workflows/run-receiver"
    copy = {receiver / "app/secret-merge-check.sops.yaml", receiver / "app/kustomization.yaml",
            receiver / "app/agents.yaml", receiver / "admission/admissionpolicy.yaml"}
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        if any(d in path.parents for d in own):
            continue
        text = path.read_text()
        assert "github-guard-token" not in text, path
        assert gate in path.parents or path in copy or "write-guard-terms" not in text, path


def test_only_the_two_gateways_reach_the_guard():
    (policy,) = [d for d in yaml.safe_load_all((APP / "networkpolicy.yaml").read_text()) if d]
    froms = [p["matchLabels"] for r in policy["spec"]["ingress"] for p in r.get("fromEndpoints", [])]
    assert [(p["io.kubernetes.pod.namespace"], p["app.kubernetes.io/name"]) for p in froms] == [
        ("ai", "mcp-gateway"), ("agents-infra", "agent")]
    # Each its own port: the Gateway pod gets the seal port only
    # (test_seal_targets.py).
    to = {p["app.kubernetes.io/name"]: r["toPorts"][0]["ports"] for r in policy["spec"]["ingress"]
          for p in [e["matchLabels"] for e in r.get("fromEndpoints", [])]}
    assert {k: [p["port"] for p in v] for k, v in to.items()} == {"mcp-gateway": ["8080"], "agent": ["8081"]}
    assert [e for r in policy["spec"]["ingress"] for e in r.get("fromEntities", [])] == ["host"]
    fqdns = [f["matchName"] for r in policy["spec"]["egress"] for f in r.get("toFQDNs", [])]
    assert fqdns == ["api.github.com"]


def test_the_ask_list_is_in_the_config_map_of_the_guard():
    k = yaml.safe_load((APP / "kustomization.yaml").read_text())
    (gen,) = k["configMapGenerator"]
    assert gen["files"] == ["guard.py=./guard.py", "ask-repositories.txt=./ask-repositories.txt",
                            "gate-repositories.txt=./gate-repositories.txt", "betterleaks.toml=./betterleaks.toml", "expected-checks.txt=./expected-checks.txt"]


# --- The scanner of the image, in a container (CI only).

def docker():
    if os.environ.get("DOCKER_HOST", "").startswith("unix:///nonexistent"):
        pytest.skip("DOCKER_HOST guard: container tests run in CI only")
    if shutil.which("docker"):
        return "docker"
    if os.environ.get("CI"):
        pytest.fail("Docker is needed to run the scanner of the guard")
    pytest.skip("docker not installed")


def test_the_pinned_scanner_finds_a_key_form_with_the_flags_and_config_of_the_guard():
    tool = docker()
    g = load_guard()
    docs = [d for d in yaml.safe_load_all((APP / "deployment.yaml").read_text()) if d]
    (init,) = next(d for d in docs if d["kind"] == "Deployment")["spec"]["template"]["spec"]["initContainers"]
    # A made-up token of the GitHub form, new at each run.
    planted = "ghp_" + "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789")
                               for _ in range(36))
    assert "--redact" in g.SCANNER_FLAGS and "--validation=false" in g.SCANNER_FLAGS
    assert init["command"] == ["cp", "/usr/bin/betterleaks", "/tools/betterleaks"]
    # The config of the guard (docs/apps/write-guard.md, "The scanner"): the
    # whole of cognito.tf and of the config pass, a key form in place of the
    # placeholder that the allowlist names is still found.
    config = APP / "betterleaks.toml"
    cognito = (ROOT / "infrastructure/terraform/modules/aws/cognito.tf").read_text()
    (line,) = [x for x in cognito.splitlines() if "<code>{####}</code>" in x]
    key = "AKIA" + "TQ4L7XN2RB5WK3PZ"
    # A line of cognito.tf whose temporary password is a reference, with a
    # made-up literal value in its place (generic-password must find it).
    (ref, *_) = [x for x in cognito.splitlines() if re.search(r"^\s*temporary_" + r"password\s*=", x)]
    value = "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789") for _ in range(24))
    cases = (("planted token", f"x = '{planted}'\n", 1), ("no key", "no key here\n", 0),
             ("cognito.tf", cognito, 0), ("config", config.read_text(), 0),
             ("key on the placeholder line", line.replace("{####}", key) + "\n", 1),
             ("value in place of a reference", ref.split("=")[0] + f'= "{value}"\n', 1))
    run = [tool, "run", "--rm", "-i", "--network", "none", "-v", f"{config}:/cfg/betterleaks.toml:ro",
           "--entrypoint", "/usr/bin/betterleaks", init["image"], *g.SCANNER_FLAGS, "--config", "/cfg/betterleaks.toml"]
    for name, text, want in cases:
        result = subprocess.run(run, input=text, capture_output=True, text=True, timeout=300, check=False)
        if result.returncode != want:
            # The flags of the guard print nothing: run again with the
            # findings (redacted) and the log, to name the rule and the line.
            more = subprocess.run([*run, "--log-level", "info", "--verbose"], input=text, capture_output=True,
                                  text=True, timeout=300, check=False)
            pytest.fail(f"{name}: exit {result.returncode}, want {want}\n{more.stdout[-3000:]}{more.stderr[-3000:]}")
        assert planted not in result.stdout + result.stderr


# --- The lab: the gateway at its pin with the real config, the guard on the
# pinned Python image, a fake GitHub API and a fake GitHub MCP server that
# records each call it gets (CI only).

FAKE_GITHUB = r'''
import http.server, json, re
REPOS = {"tnwks-ops": (1, "main"), "tnwks-agent-image": (2, "main"), "github-workflows": (3, "main"),
         "renamed-canonical": (4, "main")}
ALIASES = {"old-alias": "renamed-canonical"}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_GET(self):
        m = re.fullmatch(r"/repos/([^/]+)/([^/?]+)", self.path)
        if m and m[1].lower() == "it3e":
            name = ALIASES.get(m[2].lower(), m[2].lower())
            if name in REPOS:
                rid, branch = REPOS[name]
                body = json.dumps({"id": rid, "full_name": "iT3E/" + name, "default_branch": branch}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
        self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
http.server.ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
'''

# The guard of git, with each request's header names written to /rec, so
# the lab sees what the gateway sends it.
GUARD_RECORDER = r'''
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("guard", "/app/guard.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
make = g.handler
def handler(guard):
    H = make(guard)
    post = H.do_POST
    def do_POST(self):
        with open("/rec/guard.jsonl", "a") as f:
            f.write(json.dumps({"path": self.path, "headers": sorted(k.lower() for k in self.headers)}) + "\n")
        return post(self)
    H.do_POST = do_POST
    return H
g.handler = handler
sys.exit(g.main())
'''

FAKE_MCP = r'''
import http.server, json, sys
TOOLS = json.loads(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def answer(self, code, obj=None):
        body = b"" if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        self.answer(405)
    def do_DELETE(self):
        self.answer(405)
    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        method = msg.get("method")
        if method == "tools/call":
            with open("/rec/mcp.jsonl", "a") as f:
                f.write(json.dumps({"tool": msg["params"]["name"], "arguments": msg["params"].get("arguments"),
                                    "headers": sorted(k.lower() for k in self.headers)}) + "\n")
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"],
                                     "result": {"content": [{"type": "text", "text": "done"}]}})
        if "id" not in msg:
            return self.answer(202)
        if method == "initialize":
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {
                "protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-github", "version": "0"}}})
        if method == "tools/list":
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": [
                {"name": t, "description": t, "inputSchema": {"type": "object"}} for t in TOOLS]}})
        return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {}})
http.server.ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
'''

CLIENT = r'''
import json, sys, urllib.request, urllib.error
key = sys.argv[1]
with open(sys.argv[2]) as f:
    cases = json.load(f)
out = {}
for name, (route, body) in cases.items():
    data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
    req = urllib.request.Request(f"http://mcp-gateway.ai.svc.cluster.local:3000/{route}/mcp", method="POST",
                                 data=data, headers={"Authorization": f"Bearer {key}",
                                                     "Content-Type": "application/json",
                                                     "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode()
            events = [x[5:].strip() for x in raw.splitlines() if x.startswith("data:")]
            doc = json.loads(events[-1] if events else raw)
            tools = doc.get("result", {}).get("tools")
            out[name] = ["ok", r.status, sorted(t["name"] for t in tools) if tools is not None else None,
                         "error" in doc]
    except urllib.error.HTTPError as e:
        out[name] = ["http", e.code, None, None]
print(json.dumps(out))
'''


def lab_run(args, check=True):
    result = subprocess.run(args, capture_output=True, text=True, timeout=600, check=False)
    if check:
        assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
    return result


@pytest.fixture(scope="module")
def guard_lab(tmp_path_factory):
    tool = docker()
    from test_mcp_gateway import client_hashes, gateway_image, probe_python
    work = tmp_path_factory.mktemp("guard-lab")
    work.chmod(0o755)
    rec = work / "rec"
    rec.mkdir()
    rec.chmod(0o777)
    app = work / "app"
    app.mkdir()
    (app / "guard.py").write_text((APP / "guard.py").read_text())
    (app / "ask-repositories.txt").write_text("iT3E/tnwks-agent-image\niT3E/github-workflows\niT3E/old-alias\n")
    (app / "gate-repositories.txt").write_text("# none in the lab\n")
    (app / "expected-checks.txt").write_text(EXPECTED.read_text())
    # The guard refuses each write without its scanner config beside it.
    (app / "betterleaks.toml").write_text((APP / "betterleaks.toml").read_text())
    (work / "token").write_text("lab-token\n")
    (work / "terms").write_text("\n".join(TERMS) + "\n")
    (work / "betterleaks").write_text("#!/usr/local/bin/python3\nimport sys\n"
                                      "sys.exit(1 if 'PLANTED_KEY_FORM' in sys.stdin.read() else 0)\n")
    (work / "betterleaks").chmod(0o755)
    for name, text in (("github.py", FAKE_GITHUB), ("recorder.py", GUARD_RECORDER), ("mcp.py", FAKE_MCP),
                       ("client.py", CLIENT)):
        (work / name).write_text(text)
    for p in [*work.iterdir(), *app.iterdir()]:
        if p.is_file() and p.name != "betterleaks":
            p.chmod(0o644)
    app.chmod(0o755)
    text = GATEWAY_CONFIG.read_text()
    key = f"test-infra-{uuid.uuid4().hex}"
    text = text.replace(client_hashes(text)["infra"], "sha256:" + hashlib.sha256(key.encode()).hexdigest())
    (work / "config.yaml").write_text(text)
    (work / "config.yaml").chmod(0o644)
    reads = rule_list("infra-github-read")
    writes = rule_list("infra-github")
    tag = uuid.uuid4().hex[:8]
    front, back = f"wguard-front-{tag}", f"wguard-back-{tag}"
    names = {n: f"wguard-{n}-{tag}" for n in ("github", "guard", "mcp", "gateway")}
    python = probe_python()
    try:
        for net in (front, back):
            lab_run([tool, "network", "create", "--internal", net])
        lab_run([tool, "run", "-d", "--name", names["github"], "--network", back, "--network-alias", "fake-github",
                 "--read-only", "--cap-drop", "ALL", "--user", "65534", "-v", f"{work}/github.py:/github.py:ro",
                 python, "python3", "-I", "/github.py"])
        lab_run([tool, "run", "-d", "--name", names["guard"], "--network", back,
                 "--network-alias", "write-guard.agents-infra.svc.cluster.local",
                 "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--user", "65534",
                 "-e", "GITHUB_API=http://fake-github:8080", "-e", "GUARD_TOKEN_FILE=/lab/token",
                 "-e", "GUARD_TERMS_FILE=/lab/terms", "-e", "GUARD_BETTERLEAKS=/lab/betterleaks",
                 "-v", f"{app}:/app:ro", "-v", f"{work}/token:/lab/token:ro", "-v", f"{work}/terms:/lab/terms:ro",
                 "-v", f"{work}/betterleaks:/lab/betterleaks:ro", "-v", f"{work}/recorder.py:/recorder.py:ro",
                 "-v", f"{rec}:/rec", python, "python3", "-I", "/recorder.py"])
        lab_run([tool, "run", "-d", "--name", names["mcp"], "--network", back,
                 "--network-alias", "github-mcp.agents-infra.svc.cluster.local",
                 "--read-only", "--cap-drop", "ALL", "--user", "65534", "-v", f"{work}/mcp.py:/mcp.py:ro",
                 "-v", f"{rec}:/rec", python, "python3", "-I", "/mcp.py", json.dumps(reads + writes)])
        lab_run([tool, "create", "--name", names["gateway"], "--network", back, "--read-only", "--tmpfs", "/tmp",
                 "--cap-drop", "ALL", "--user", "65532", "-v", f"{work}/config.yaml:/config/config.yaml:ro",
                 gateway_image(), "-f", "/config/config.yaml"])
        lab_run([tool, "network", "connect", "--alias", "mcp-gateway.ai.svc.cluster.local", front,
                 names["gateway"]])
        lab_run([tool, "start", names["gateway"]])

        def client(cases: dict) -> dict:
            # The cases go in a file: a body above 1 MiB is too long for argv.
            path = work / f"cases-{uuid.uuid4().hex}.json"
            path.write_text(json.dumps(cases))
            path.chmod(0o644)
            out = lab_run([tool, "run", "--rm", "--network", front, "--read-only", "--cap-drop", "ALL",
                           "--user", "65534", "-v", f"{work}/client.py:/client.py:ro",
                           "-v", f"{path}:/cases.json:ro", python, "python3", "-I", "/client.py", key,
                           "/cases.json"])
            return json.loads(out.stdout)

        ready = {"list": ["infra-github-read", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}]}
        for _ in range(60):
            if client(ready)["list"][0] == "ok":
                break
            time.sleep(2)
        yield {"tool": tool, "client": client, "rec": rec, "names": names, "reads": reads, "writes": writes}
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        for net in (front, back):
            subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def recorded(rec: Path, name: str) -> list[dict]:
    path = rec / name
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def test_the_lab_admits_a_clean_write_and_refuses_each_planted_one(guard_lab):
    lab = guard_lab
    clean = json.loads(branch_write(content="ok"))
    term = json.loads(branch_write(content="x" * 9000 + " zorblax"))
    key = json.loads(branch_write(content="x" * 9000 + " PLANTED_KEY_FORM"))
    big = json.loads(branch_write(content="x" * (1024 * 1024 + 10)))
    batch = [json.loads(branch_write(content="one")), json.loads(branch_write(content="two"))]
    ask = json.loads(branch_write(repo="tnwks-agent-image", content="ask"))
    ask_case = json.loads(branch_write(repo="TNWKS-Agent-Image", content="case"))
    off = json.loads(branch_write(content="off the list"))
    got = lab["client"]({
        "list-write": ["infra-github", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}],
        "list-read": ["infra-github-read", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}],
        "clean": ["infra-github", clean],
        "term": ["infra-github", term],
        "key": ["infra-github", key],
        "big": ["infra-github", big],
        "batch": ["infra-github", batch],
        "ask-on-write": ["infra-github", ask],
        "ask-case-on-write": ["infra-github", ask_case],
        "ask-on-ask": ["infra-github-ask", ask],
        "off-on-ask": ["infra-github-ask", off],
        "read-on-write": ["infra-github", json.loads(call("get_file_contents", owner=OWNER, repo="tnwks-ops",
                                                          path="README.md"))],
    })
    assert got["list-write"][:3] == ["ok", 200, sorted(lab["writes"])]
    assert got["list-read"][:3] == ["ok", 200, sorted(lab["reads"])]
    assert got["clean"][:2] == ["ok", 200] and got["clean"][3] is False
    assert got["ask-on-ask"][:2] == ["ok", 200] and got["ask-on-ask"][3] is False
    assert got["ask-on-write"][:2] == ["ok", 200] and got["ask-on-write"][3] is False
    for name in ("term", "key", "batch", "ask-case-on-write", "off-on-ask"):
        assert got[name][:2] == ["http", 403], (name, got[name])
    # Above 1 MiB the gateway refuses before the guard: no part of the body goes.
    assert got["big"][:2] == ["http", 413], got["big"]
    # A read on a write route: refused at the gateway (its rule), not sent on.
    assert got["read-on-write"][0] in ("http", "ok") and got["read-on-write"][1] in (400, 403)
    calls = recorded(lab["rec"], "mcp.jsonl")
    assert [c["arguments"]["content"] for c in calls] == ["ok", "ask", "ask"]
    for c in calls:
        assert "authorization" not in c["headers"]
    seen = recorded(lab["rec"], "guard.jsonl")
    assert seen and {s["path"] for s in seen} <= {"/write", "/ask"}
    for s in seen:
        # The content type, the length and the partial flag; never the key.
        assert "authorization" not in s["headers"], s
        assert "content-type" in s["headers"]


def test_the_lab_refuses_each_write_while_the_guard_is_down_and_reads_go_on(guard_lab):
    lab = guard_lab
    lab_run([lab["tool"], "stop", "-t", "1", lab["names"]["guard"]])
    before = len(recorded(lab["rec"], "mcp.jsonl"))
    got = lab["client"]({
        "write": ["infra-github", json.loads(branch_write(content="while down"))],
        "list-write": ["infra-github", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}],
        "read": ["infra-github-read", json.loads(call("get_file_contents", owner=OWNER, repo="tnwks-ops",
                                                      path="README.md"))],
    })
    assert got["write"][:2] == ["http", 403], got["write"]
    assert got["list-write"][:2] == ["http", 403], got["list-write"]
    assert got["read"][:2] == ["ok", 200], got["read"]
    calls = recorded(lab["rec"], "mcp.jsonl")[before:]
    assert [c["tool"] for c in calls] == ["get_file_contents"]


# --- The ask: the approval plugin of the image of the infra agent, on the
# config of git (CI only).

AGENT = ROOT / "kubernetes/apps/ai/agents/infra/agent"
PLUGIN_DECIDE = r'''
import fs from "node:fs";
const lib = await import("/opt/openclaw/local-plugins/host-approval/lib.js");
const {splitWebApprover, webTurn} = await import("/opt/openclaw/local-plugins/host-approval/index.js");
const env = {TELEGRAM_ALLOW_FROM: "123456789"};
const ref = /\x24\x7b([A-Z_][A-Z0-9_]*)\x7d/g;
const fill = (v) => typeof v === "string" ? v.replace(ref, (m, n) => env[n] ?? m)
  : Array.isArray(v) ? v.map(fill)
  : v && typeof v === "object" ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, fill(x)])) : v;
const c = fill(JSON.parse(fs.readFileSync("/cfg/openclaw.json", "utf8")));
// As index.js does in the product: the web approver (webApproverId and
// webApproverDeviceIds) comes out of the config before lib.js reads it, the
// product config passes the check of the plugin (the modes "both" and "session"
// only with a device of the approver), and each turn is mapped before lib.js decides.
const web = splitWebApprover(c.plugins.entries["host-approval"].config);
if (web.errors.length) { console.log(JSON.stringify({error: "config"})); process.exit(0); }
const parsed = lib.parseConfig(web.rest);
if (!parsed.ok) { console.log(JSON.stringify({error: "config"})); process.exit(0); }
if (lib.checkProductConfig(c, parsed.config, env, {allowBoth: web.devices.length > 0}).length) {
  console.log(JSON.stringify({error: "product"})); process.exit(0);
}
const state = {config: parsed.config};
const WEB_OWNER = "c1fdf292-2ec5-43ba-b478-c732ac70ee25";
// The first paired device of the approver in the config.
const DEVICE = web.devices[0];
if (!DEVICE) { console.log(JSON.stringify({error: "no device"})); process.exit(0); }
const contexts = {
  "telegram turn of the owner": {requester: {channel: "telegram", senderId: "123456789"}},
  "telegram chat of the owner": {channelId: "telegram:123456789"},
  "another telegram sender": {requester: {channel: "telegram", senderId: "987654321"}},
  "web turn of the owner": {requester: {channel: "webchat", senderId: WEB_OWNER}},
  "web turn of the owner, prefixed": {requester: {channel: "webchat", senderId: `webchat:${WEB_OWNER}`}},
  "the owner's web ID on telegram": {requester: {channel: "telegram", senderId: WEB_OWNER}},
  "web turn of a device of the owner": {requester: {channel: "webchat", deviceId: DEVICE}},
  "web turn of another device": {requester: {channel: "webchat", deviceId: "another-device"}},
  "web turn with an empty device": {requester: {channel: "webchat", deviceId: ""}},
  "the owner's device on telegram": {requester: {channel: "telegram", deviceId: DEVICE}},
  "the owner's device as a sender ID": {requester: {channel: "webchat", senderId: DEVICE}},
  "the owner's device outside the requester": {deviceId: DEVICE, approvalReviewerDeviceId: DEVICE,
    requester: {channel: "webchat"}},
  "another web sender": {requester: {channel: "webchat", senderId: "0b6c1e0a-5d3f-4c1e-9a7b-2f4e8d9c1a23"}},
  "web app turn": {requester: {channel: "webchat", senderId: "someone@example.invalid"}},
  "web chat of the owner, no requester": {channelId: `webchat:${WEB_OWNER}`},
  "web app chat": {channelId: "webchat:abc"},
  "scheduled turn": {},
  "sub-agent": {agentId: "infra", sessionKey: "agent:infra:subagent:1"},
};
const kind = (d) => d === undefined ? "pass" : d.block ? "refused" : d.requireApproval ? "asks" : "other";
const out = {};
for (const tool of JSON.parse(process.argv[1])) {
  for (const [name, ctx] of Object.entries(contexts)) {
    const d = lib.safeDecide(state, {toolName: tool, params: {owner: "iT3E", repo: "x", branch: "feat/x"}},
                             webTurn(web.id, parsed.config, ctx, web.devices));
    out[`${tool} | ${name}`] = kind(d);
  }
}
// The same config with no device: the plugin refuses its mode.
out["mode with no device"] = lib.checkProductConfig(c, parsed.config, env).length ? "refused" : "pass";
console.log(JSON.stringify(out));
'''
# The turns of PLUGIN_DECIDE where an ask tool asks the owner (Telegram, the
# Control UI user of webApproverId, and a paired device of webApproverDeviceIds
# in requester.deviceId), and the turns where it is refused.
ASK_TURNS = ("telegram turn of the owner", "telegram chat of the owner", "web turn of the owner",
             "web turn of the owner, prefixed", "web turn of a device of the owner")
REFUSED_TURNS = ("another telegram sender", "the owner's web ID on telegram", "another web sender", "web app turn",
                 "web chat of the owner, no requester", "web app chat", "scheduled turn", "sub-agent",
                 "web turn of another device", "web turn with an empty device", "the owner's device on telegram",
                 "the owner's device as a sender ID", "the owner's device outside the requester")


def test_the_config_names_the_web_approver():
    config = json.loads((AGENT / "config/openclaw.json").read_text())
    assert config["plugins"]["entries"]["host-approval"]["config"]["webApproverId"] == \
        "c1fdf292-2ec5-43ba-b478-c732ac70ee25"


def test_each_ask_tool_asks_the_owner_and_fails_closed_in_any_other_turn():
    tool = docker()
    config = json.loads((AGENT / "config/openclaw.json").read_text())
    prompt = config["plugins"]["entries"]["host-approval"]["config"]["promptTools"]
    writes = sorted(rule_list("infra-github-ask"))
    assert [t for t in prompt if t.startswith("github_")] == [f"github_ask__{t}" for t in writes]
    # The other asks of the plugin are the Flux writes (test_infra_flux_writes.py).
    prompt = [t for t in prompt if t.startswith("github_")]
    (dep,) = [d for d in yaml.safe_load_all((AGENT / "app/deployment.yaml").read_text())
              if d and d["kind"] == "Deployment"]
    (agent,) = [c for c in dep["spec"]["template"]["spec"]["containers"] if c["name"] == "agent"]
    tools = [*prompt, "github_write__create_branch", "github_write__merge_pull_request", "github__get_commit"]
    result = subprocess.run([tool, "run", "--rm", "--network", "none", "-v", f"{AGENT / 'config'}:/cfg:ro",
                             "--entrypoint", "node", agent["image"], "--input-type=module", "-e", PLUGIN_DECIDE,
                             json.dumps(tools)], capture_output=True, text=True, timeout=300, check=False)
    assert result.returncode == 0, result.stderr[-3000:]
    got = json.loads(result.stdout.strip().splitlines()[-1])
    assert "error" not in got, got
    # The mode of git passes the plugin only with its device list.
    assert got["mode with no device"] == "refused"
    for t in prompt:
        for turn in ASK_TURNS:
            assert got[f"{t} | {turn}"] == "asks", (t, turn)
        for other in REFUSED_TURNS:
            assert got[f"{t} | {other}"] == "refused", (t, other)
    # The writes off the ask list and the reads pass with no card: the
    # write guard holds them.
    for t in tools[len(prompt):]:
        assert {v for k, v in got.items() if k.startswith(f"{t} |")} == {"pass"}, t


# --- The record of a green Merge gate of the reviewer App (merge-check/main-inputs/v1).

MERGE_CHECK_APP = 5740538
GATE_FILES = {".betterleaks.toml": "1" * 40, ".github/merge-tiers.toml": "2" * 40,
              ".github/workflows/ci.yaml": "3" * 40,
              "kubernetes/apps/flux-system/admission/classlist.py": "4" * 40}


def gate_record(**change) -> str:
    record = {"branch": "main", "code_version": "0123456789abcdef", "decided_at": "2026-12-16T05:01:00Z",
              "files": dict(GATE_FILES), "format": "merge-check/main-inputs/v1", "main_sha": "c" * 40,
              "prompt_sha256": "e" * 64, "read_at": "2026-12-16T05:00:00Z"}
    for key, value in change.items():
        if value is None:
            record.pop(key, None)
        else:
            record[key] = value
    return json.dumps(record, sort_keys=True)


def gate_run(run_id: int = 900, conclusion: str = "success", text: str | None = None, app: int = MERGE_CHECK_APP,
             output: bool = True) -> dict:
    run = check_run(run_id, "Merge gate", conclusion, app=app)
    if output:
        run["output"] = {"title": "Merge gate", "summary": "s", "text": gate_record() if text is None else text}
    return run


def gate_merge(world, *runs) -> str:
    _, _, gh = world
    gh.runs[SHA] = [check_run(1, "lint"), *runs]
    return verdict(world, "write", merge(expectedHeadSha=SHA))


def test_a_green_gate_with_the_record_of_main_now_passes(world):
    assert gate_merge(world, gate_run()) == "admitted"
    _, _, gh = world
    reads = [c for c in gh.calls if "/git/ref/" in c or "/contents" in c]
    # The branch once, then each folder of the record once.
    assert len([c for c in reads if "/git/ref/" in c]) == 1
    assert len(reads) == 1 + 4


def test_a_newer_commit_of_main_with_the_same_blobs_passes(world):
    _, _, gh = world
    gh.main_commit = "f" * 40
    assert gate_merge(world, gate_run(text=gate_record(main_sha="c" * 40))) == "admitted"


@pytest.mark.parametrize("text", ["", "   ", "not json", "[]", '"text"', "{} {}", gate_record()[:-1]])
def test_a_gate_whose_text_is_not_one_json_object_is_refused(world, text):
    assert gate_merge(world, gate_run(text=text)) == "merge-gate-record"


def test_a_gate_with_no_output_is_refused(world):
    assert gate_merge(world, gate_run(output=False)) == "merge-gate-record"
    run = gate_run()
    run["output"] = {"title": "Merge gate", "summary": "s", "text": None}
    assert gate_merge(world, run) == "merge-gate-record"


@pytest.mark.parametrize("change", [
    {"format": None},  # a gate made before the record
    {"format": "merge-check/main-inputs/v2"},
    {"format": "merge-check/main-inputs/v1 "},
    {"branch": "trunk"},
    {"branch": "refs/heads/main"},
    {"branch": None},
    {"files": None},
    {"files": []},
    {"files": {}},
    {"files": {k: v for k, v in GATE_FILES.items() if k != ".github/merge-tiers.toml"}},
    {"files": {**GATE_FILES, ".github/merge-tiers.toml": "2" * 39}},
    {"files": {**GATE_FILES, ".betterleaks.toml": 1}},
    {"files": {**GATE_FILES, "../x": None}},
    {"files": {**GATE_FILES, "/x": None}},
    {"files": {**GATE_FILES, "a//b": None}},
    {"files": {**GATE_FILES, "a\nb": None}},
    {"files": {**GATE_FILES, **{f"f{i}": None for i in range(50)}}},
])
def test_a_gate_with_a_record_that_is_not_v1_of_main_is_refused(world, change):
    assert gate_merge(world, gate_run(text=gate_record(**change))) == "merge-gate-record"


def test_a_null_tier_file_is_refused_even_when_main_has_none(world):
    # A record with no blob for the tier file: the merge check never makes a
    # green gate on a default branch with no tier file.
    _, _, gh = world
    gh.folders[".github"] = [e for e in gh.folders[".github"] if e["name"] != "merge-tiers.toml"]
    files = {**GATE_FILES, ".github/merge-tiers.toml": None}
    assert gate_merge(world, gate_run(text=gate_record(files=files))) == "merge-gate-record"


def test_a_file_that_changed_on_main_makes_the_gate_stale(world):
    _, _, gh = world
    gh.folders[".github"][0]["sha"] = "7" * 40
    assert gate_merge(world, gate_run()) == "merge-gate-stale"


def test_a_file_that_main_added_or_removed_makes_the_gate_stale(world):
    # The record says no file (null), and main has one now.
    assert gate_merge(world, gate_run(text=gate_record(files={**GATE_FILES, ".github/workflows/ci.yaml": None}))) \
        == "merge-gate-stale"
    # The record has a blob, and main has no such file (or no such folder) now.
    _, _, gh = world
    gh.folders[".github/workflows"] = []
    assert gate_merge(world, gate_run()) == "merge-gate-stale"
    del gh.folders["kubernetes/apps/flux-system/admission"]
    gh.folders[".github/workflows"] = [{"name": "ci.yaml", "type": "file", "sha": "3" * 40}]
    assert gate_merge(world, gate_run()) == "merge-gate-stale"


def test_a_null_file_that_main_still_does_not_have_passes(world):
    files = {**GATE_FILES, "kubernetes/apps/x/classlist.py": None}
    assert gate_merge(world, gate_run(text=gate_record(files=files))) == "admitted"


def test_a_folder_where_the_record_has_a_file_is_stale(world):
    files = {**GATE_FILES, ".github/workflows": "8" * 40}
    assert gate_merge(world, gate_run(text=gate_record(files=files))) == "merge-gate-stale"


@pytest.mark.parametrize("kind", ["ref", "contents"])
def test_a_read_of_main_that_fails_refuses(world, kind):
    _, _, gh = world
    gh.failing.add(kind)
    assert gate_merge(world, gate_run()) == "github"


def test_only_the_newest_gate_counts(world):
    old_bad = gate_run(900, text="not json")
    assert gate_merge(world, old_bad, gate_run(901)) == "admitted"
    assert gate_merge(world, gate_run(900), gate_run(901, text="not json")) == "merge-gate-record"


def test_a_gate_that_is_not_green_is_refused_as_before(world):
    assert gate_merge(world, gate_run(conclusion="action_required")) == "merge-checks"


@pytest.mark.parametrize("app", [ACTIONS, 99])
def test_a_merge_gate_of_another_app_is_not_read_for_a_record(world, app):
    _, _, gh = world
    if app == ACTIONS:
        gh.forged.add(900)
    verdict_ = gate_merge(world, gate_run(text="not json", app=app))
    assert verdict_ != "merge-gate-record"
    assert not [c for c in gh.calls if "/git/ref/" in c]


def test_a_head_with_no_gate_is_not_refused_outside_the_gate_list(world):
    assert gate_merge(world) == "admitted"


def gated(world, text: str):
    """The world with the gate list `text`: a new guard, as at a start."""
    g, _, gh = world
    Path(g.GATE_FILE).write_text(text)
    guard = g.Guard()
    guard.resolve()
    return g, guard, gh


def test_a_head_with_no_gate_is_refused_in_a_repository_of_the_gate_list(world):
    assert gate_merge(gated(world, "iT3E/tnwks-ops\n")) == "merge-gate-missing"


def test_a_green_gate_passes_in_a_repository_of_the_gate_list(world):
    assert gate_merge(gated(world, "iT3E/tnwks-ops\n"), gate_run()) == "admitted"


def test_a_red_gate_is_refused_in_a_repository_of_the_gate_list(world):
    assert gate_merge(gated(world, "iT3E/tnwks-ops\n"), gate_run(conclusion="failure")) == "merge-checks"


def test_the_gate_list_covers_only_its_repositories(world):
    assert gate_merge(gated(world, "iT3E/github-workflows\n")) == "admitted"


def test_a_gate_list_entry_that_does_not_resolve_refuses_each_merge_with_no_gate(world):
    w = gated(world, "iT3E/tnwks-ops\niT3E/no-such-repository\n")
    assert w[1].gate_ids is None
    assert gate_merge(w) == "gate-list-unresolved"
    assert gate_merge(w, gate_run()) == "admitted"


def test_the_gate_list_holds_only_repositories_that_the_merge_check_posts_on():
    text = (APP / "gate-repositories.txt").read_text()
    gated = [x.strip() for x in text.splitlines() if x.strip() and not x.startswith("#")]
    assert gated == ["iT3E/tnwks-ops", "iT3E/tnwks-agent-image", "iT3E/tnwks-ski-planner"]
    # A gate the merge check never posts would stop each agent merge there.
    schedule = (ROOT / "kubernetes/apps/ai/agents/workflows/run-receiver/app/merge-check-schedule.yaml").read_text()
    [checked] = re.findall(r"name: MERGE_CHECK_REPOSITORIES\n\s+value: (\S+)", schedule)
    assert set(gated) <= set(checked.split(","))
    assert "gate-repositories.txt=./gate-repositories.txt" in (APP / "kustomization.yaml").read_text()


def test_the_log_path_of_the_branch_read_holds_no_branch_name(world):
    g, _, _ = world
    assert g.log_path("/repos/iT3E/tnwks-ops/git/ref/heads/main") == "/repos/{owner}/{repo}/git/ref/heads/{branch}"
    assert g.log_path("/repos/iT3E/tnwks-ops/contents/.github?ref=" + "d" * 40) == "/repos/{owner}/{repo}/contents/{path}"
