"""The write guard of the GitHub routes of infra (Design Doc of effort 0007,
section 4.2.8, "The write guard"; docs/apps/write-guard.md).

The MCP gateway calls this service through extAuthz (protocol http) on each
request of the routes infra-github and infra-github-ask, with the whole
body (1 MiB, no partial message) and the content type only: never the key
of the agent. A 2xx answer admits the request; any other answer, or no
answer, refuses it (failureMode denyWithStatus).

- A request that is not a POST, or a JSON-RPC message that is not
  tools/call (initialize, tools/list, a notification), passes: it writes
  nothing.
- A JSON-RPC batch (a list), a body that is not one JSON object, or a
  partial body is refused, so each call comes alone and whole.
- A tools/call of a write tool is refused when one of these holds:
  1. a term of the privacy denylist, or a key form that betterleaks finds
     with the config of tnwks-ops (betterleaks.toml beside this file, a
     copy of .betterleaks.toml), in any text of its arguments;
  2. a file or push write whose branch is the default branch of its
     repository, or is not given;
  3. a merge with no expectedHeadSha, or one that is not the head of the
     pull request; a head with no check; a head with a check or status
     that is not green (success, skipped or neutral); on infra-github, a
     merge in a repository of the ask list whose head has no approving
     review of the owner (the newest review of the owner that approves or
     asks for changes must approve, at that head), refusal
     merge-owner-review; on infra-github, a merge in any repository whose
     pull request changes a file under .github/workflows/ (a name or a
     previous name there), with no such review, refusal
     merge-workflow-review. The guard reads the files of the pull request
     with the read token, each page; a read that fails, or that gives
     fewer files than the pull request has, refuses;
  4. create_or_update_file with allow_symlink_write;
  5. reviewers or assignees other than the owner, or an @ mention of
     another login or team in a title, body or message;
  6. an owner or repo that is not, letter for letter, the name GitHub
     gives the repository;
  7. actions_run_trigger with any method but rerun_failed_jobs or
     rerun_workflow_run, with any argument but method, owner, repo and
     run_id (the guard reads only those four, so it admits no other: an
     argument the guard does not read never reaches the server, whatever
     the server would make of it), or with a run that is not a run of a
     pull_request event, off the default branch, of that repository.
  And by route: on infra-github-ask, a repository that is not on the ask
  list (each repository takes the writes of infra-github, and the ask list
  adds the owner review of rule 3 to a merge there; the card of
  infra-github-ask is itself the approval of the owner, so neither review
  of rule 3 applies on that route). The list matches by the
  ID of each repository, which the guard reads at start and each hour with
  the read token, so each name of a repository (an old name, another case)
  is the same entry. While an entry does not resolve, each write is refused
  on both routes, and the log names the position of the entry only.
- A tool that is not a write tool of this file is refused: the reads have
  a route of their own (infra-github-read), with no guard.
- On the route infra-github-edit (path /edit), the one tool is edit_file of
  the edit server (docs/apps/github-edit.md), which changes part of a file.
  The guard reads the file at the branch by the blob SHA of the call, with
  the read token, applies the edits with the same function as the edit
  server (apply_edits, letter for letter: a test compares the two), and
  scans the whole file that results with rule 1, not only the new text.
  A file that is not that blob, or edits that do not apply, are refused.
  Rules 2, 5 and 6 hold as for a file write, on any repository.
- With GUARD_SEAL=on (off by default), rule 9 (effort 0012 of tnwks-coe):
  a file write or an edit of a sealed file (.sops. in its path) in the
  repository of the target list is refused (seal-digest) when no recent
  seal has the digest of each such file of the call, by its path, under one
  request ID. The seal plugin gives the digests on a port of its own
  (POST /seal). The guard takes them only when they are all the copies of a
  target in the target list of the default branch, with an approved card
  where the target or the action needs one.

The guard reads GitHub with the read token of the token job (the Secret
github-guard-token, a file), at each request, so a new token takes effect
at once. It logs one line for each refusal, with the tool, the ID of the
repository and the rule, never the text that matched.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

OWNER = os.environ.get("GUARD_OWNER", "iT3E")
API = os.environ.get("GITHUB_API", "https://api.github.com").rstrip("/")
TOKEN_FILE = os.environ.get("GUARD_TOKEN_FILE", "/var/run/github-guard-token/GITHUB_GUARD_TOKEN")
TERMS_FILE = os.environ.get("GUARD_TERMS_FILE", "/var/run/privacy-terms/PRIVACY_TERMS")
ASK_FILE = os.environ.get("GUARD_ASK_FILE", "/app/ask-repositories.txt")
EXPECTED_FILE = os.environ.get("GUARD_EXPECTED_FILE", "/app/expected-checks.txt")
# The gate list (gate-repositories.txt, phase 2 of design 0011): in each of
# its repositories a merge needs a green Merge gate of the reviewer App.
GATE_FILE = os.environ.get("GUARD_GATE_FILE", "/app/gate-repositories.txt")
BETTERLEAKS = os.environ.get("GUARD_BETTERLEAKS", "/tools/betterleaks")
# The config of the scanner: the copy of .betterleaks.toml beside this file
# (the config map puts both in /app), so the guard has the rules and the
# allowlist of the secret scan of CI and the pre-commit hook.
BETTERLEAKS_CONFIG = os.environ.get(
    "GUARD_BETTERLEAKS_CONFIG", os.path.join(os.path.dirname(os.path.abspath(__file__)), "betterleaks.toml"))
PORT = int(os.environ.get("PORT", "8080"))
RESOLVE_SECONDS = int(os.environ.get("GUARD_RESOLVE_SECONDS", "3600"))
MAX_BODY = 1024 * 1024
OPAQUE = "#privacy-terms:v1:"

# The seal record (effort 0012 of tnwks-coe, contract C8; docs/apps/write-guard.md,
# "The seal record"). off (the default): no endpoint, and no rule for sealed
# files. on: the endpoint listens on a port of its own, and rule 9 holds.
SEAL = os.environ.get("GUARD_SEAL", "off")
SEAL_PORT = int(os.environ.get("GUARD_SEAL_PORT", "8081"))
SEAL_TOKEN_FILE = os.environ.get("GUARD_SEAL_TOKEN_FILE", "/var/run/seal-token/SEAL_TOKEN")
SEAL_REPOSITORY = os.environ.get("GUARD_SEAL_REPOSITORY", "iT3E/tnwks-ops")
SEAL_TARGETS = os.environ.get(
    "GUARD_SEAL_TARGETS", "kubernetes/apps/ai/agents/infra/agent/config/seal-targets.yaml")
# How long the guard keeps the digests of a seal, and how many.
SEAL_KEEP_SECONDS = 7 * 24 * 3600
SEAL_MAX_RECORDS = 1000
# The file of the records, on a volume of its own. Empty (the default): in
# memory only, so a restart drops them all.
SEAL_STORE = os.environ.get("GUARD_SEAL_STORE", "")
SEAL_MAX_STORE = 1024 * 1024
# The read of the records by the merge check (contract C9), on a port of its
# own with a bearer of its own: off (the default) or on.
SEAL_READ = os.environ.get("GUARD_SEAL_READ", "off")
SEAL_READ_PORT = int(os.environ.get("GUARD_SEAL_READ_PORT", "8082"))
SEAL_READ_TOKEN_FILE = os.environ.get("GUARD_SEAL_READ_TOKEN_FILE", "/var/run/seal-read-token/SEAL_READ_TOKEN")
SEAL_MAX_BODY = 64 * 1024
SEAL_MAX_FILES = 20
# The plugin gives up after 15 seconds. Past this the guard stores nothing.
SEAL_DEADLINE = 12
SEAL_MIN_TOKEN = 32
SEAL_POLICY = ".sops.yaml"
SEAL_ACTIONS = frozenset({"seal", "rotate", "create"})
SEAL_FIELDS = frozenset({"version", "request_id", "action", "target", "card_id", "files"})
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SEAL_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?")
SEAL_PATH = re.compile(r"[A-Za-z0-9._/-]{1,512}")
SHA256 = re.compile(r"[0-9a-f]{64}")

# The routes, by the path that the extAuthz policy of each route sets
# (protocol.http.path), whatever path the client used.
ROUTES = {"/write": "write", "/ask": "ask", "/edit": "edit"}

# The write tools of the routes (section 4.2.8, "GitHub write"): branch,
# file and push, pull request create, update and merge, review and comment,
# issue, sub-issue and label writes, and the rerun of a pull request run (rule 7). No
# repository create, fork or delete, no file delete, no settings, and no
# workflow dispatch, cancel or log delete.
WRITE_TOOLS = frozenset({
    "actions_run_trigger", "create_branch", "create_or_update_file", "push_files", "create_pull_request", "update_pull_request",
    "update_pull_request_branch", "merge_pull_request", "pull_request_review_write",
    "add_comment_to_pending_review", "add_reply_to_pull_request_comment", "add_issue_comment", "issue_write",
    "label_write", "sub_issue_write"})
FILE_WRITES = frozenset({"create_or_update_file", "push_files"})
# Rule 3: the pull request writes whose base the guard holds to the default
# branch of the repository.
PR_BASE_TOOLS = frozenset({"create_pull_request", "update_pull_request"})
# Rule 7: the one write of Actions, a rerun, and its exact arguments.
RERUN_TOOL = "actions_run_trigger"
RERUN_METHODS = frozenset({"rerun_failed_jobs", "rerun_workflow_run"})
RERUN_ARGS = frozenset({"method", "owner", "repo", "run_id"})
# Rule 8: a sub-issue write takes the checks of issue_write, and links,
# unlinks or orders the sub-issues of an issue: these methods only, never
# replace_parent, and a remove or reprioritize only of a sub-issue of that
# issue. GitHub gives a parent at most 100 sub-issues; the guard reads up to
# SUB_ISSUE_PAGES pages of 100 and refuses past them.
SUB_ISSUE_TOOL = "sub_issue_write"
SUB_ISSUE_METHODS = frozenset({"add", "remove", "reprioritize"})
SUB_ISSUE_PAGES = 3
# The arguments that hold prose, where an @ mention reaches a person.
PROSE = frozenset({"title", "body", "message", "commit_message", "commit_title"})
# A mention: @ after no letter, digit, dot or other part of an address,
# then a login, or an org/team.
MENTION = re.compile(r"(?<![A-Za-z0-9_.@/-])@([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))(/[A-Za-z0-9_.-]+)?")
GREEN = frozenset({"success", "skipped", "neutral"})
# Rule 3: GitHub Actions is the app of the job token of each workflow of a
# repository, so a workflow pushed on any branch can post a check run or a
# commit status of any name on any head. The guard ties each to a run.
ACTIONS_APP = 15368
ACTIONS_LOGIN = "github-actions[bot]"
# The merge check of design 0011 of tnwks-coe (docs/apps/merge-check.md): the
# check run Merge gate of the reviewer App. A green one holds the record of
# the inputs of the default branch it was decided on, one JSON object in its
# output.text (the README of iT3E/tnwks-workflow-agents, "The merge check").
MERGE_CHECK_APP = 5740538
MERGE_GATE = "Merge gate"
GATE_FORMAT = "merge-check/main-inputs/v1"
GATE_TIER_FILE = ".github/merge-tiers.toml"
GATE_MAX_FILES = 50
BLOB_SHA = re.compile(r"[0-9a-f]{40}")
# The answer of GitHub (403, as documented by users of the API) to a read of
# the rules of a private repository on a plan with no rulesets (GitHub
# Free). Such a repository has no classic branch protection either, so it
# requires no check. Matched whole, in any case, with or without the period.
NO_RULESETS_MESSAGE = "upgrade to github pro or make this repository public to enable this feature"
# The events of a run on the head of a pull request: GitHub gives it the
# head SHA and the head branch of the pull request (pull_request_target
# too). Any other event runs on the default branch.
HEAD_EVENTS = frozenset({"pull_request", "pull_request_target", "push"})
WORKFLOWS = ".github/workflows/"
# Rule 3: a merge whose pull request changes a file here needs the review
# of the owner on infra-github, in any repository.
WORKFLOW_DIR = ".github/workflows/"
# The one tool of the route infra-github-edit, and the largest file it edits
# (the contents API gives a file above 1 MiB with no content).
EDIT_TOOL = "edit_file"
MAX_FILE = 1024 * 1024
# betterleaks v1.10.1 on stdin: no check of a finding against a live API,
# the finding redacted, and exit 1 for a finding. scan() adds `--config`
# BETTERLEAKS_CONFIG: the rules and the allowlist of tnwks-ops, which
# extend the rules of the image.
SCANNER_FLAGS = ("stdin", "--no-banner", "--no-color", "--redact", "--validation=false", "--log-level", "error",
                 "--exit-code", "1")


def is_int(value) -> bool:
    """An integer of JSON: not a bool, which Python counts as one."""
    return isinstance(value, int) and not isinstance(value, bool)


def on_default_branch(branch, found: dict) -> bool:
    """Rule 3: whether a branch is the default branch of the repository,
    letter for letter, with or without refs/heads/. A branch that is not a
    name, or a default branch that GitHub does not give, is not: the guard
    fails closed."""
    default = found.get("default_branch") if isinstance(found, dict) else None
    if not isinstance(default, str) or not default.strip() or not isinstance(branch, str):
        return False
    return branch.removeprefix("refs/heads/") == default



class Expected(NamedTuple):
    """An entry of the expected list (rule 3): a check run or a commit
    status of GitHub Actions, the path of the workflow file whose run makes
    it, the events of that run, and for a run off the head (workflow_run)
    the workflow file and event of the run on the head that starts it."""
    kind: str
    workflow: str
    events: frozenset[str]
    after: tuple[str, ...] | None


def read_expected(text: str) -> dict[str, dict[str, Expected]]:
    """The expected list (expected-checks.txt), by the full name of each
    repository in lower case, then by the name of the check or status. A
    line is: owner/repository | check or status | name | workflow file |
    events. An entry of workflow_run, a status only, has a sixth cell: the
    workflow file and event of the run on the head before it. A line that
    does not parse, or a name twice in a repository, stops the guard."""
    expected: dict[str, dict[str, Expected]] = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) not in (5, 6) or not all(cells):
            raise ValueError(f"expected list, line {number}")
        repo, kind, name, workflow = cells[:4]
        events = frozenset(cells[4].split())
        after = tuple(cells[5].split()) if len(cells) == 6 else None
        owner, _, short = repo.partition("/")
        valid = bool(owner) and bool(short) and "/" not in short and kind in ("check", "status") \
            and workflow.startswith(WORKFLOWS) and bool(events)
        if events <= HEAD_EVENTS:
            valid = valid and after is None
        else:
            valid = valid and events == {"workflow_run"} and kind == "status" and after is not None \
                and len(after) == 2 and after[0].startswith(WORKFLOWS) and after[1] in HEAD_EVENTS
        entries = expected.setdefault(repo.lower(), {})
        if not valid or name in entries:
            raise ValueError(f"expected list, line {number}")
        entries[name] = Expected(kind, workflow, events, after)
    return expected


class Refused(Exception):
    def __init__(self, rule: str, repo: str = "-", tool: str = "-") -> None:
        super().__init__(rule)
        self.rule = rule
        self.repo = repo
        self.tool = tool


class GitHubError(Refused):
    """A read of GitHub that failed (rule github): the HTTP status of the
    answer, or None with no answer, and the message of the answer."""

    def __init__(self, status: int | None, message: str = "") -> None:
        super().__init__("github")
        self.status = status
        self.message = message


# --- The edits of edit_file. The edit server has the same class and
# function, letter for letter (observability/tests/test_github_edit.py
# compares them), so the guard scans the file that the server writes.

class EditError(Exception):
    """A refusal, with a reason the agent can act on. The reason never holds
    a path or a text of the call."""


def apply_edits(text: str, edits: object) -> str:
    if not isinstance(edits, list) or not 1 <= len(edits) <= 50:
        raise EditError("edits: 1 to 50 edits")
    spans = []
    for n, e in enumerate(edits, 1):
        if not isinstance(e, dict) or set(e) != {"old_text", "new_text"}:
            raise EditError(f"edit {n}: old_text and new_text only")
        old, new = e["old_text"], e["new_text"]
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            raise EditError(f"edit {n}: old_text must be a text that is not empty")
        count = text.count(old)
        if count != 1:
            raise EditError(f"edit {n}: old_text occurs {count} times, not once")
        start = text.index(old)
        spans.append((start, start + len(old), new, n))
    spans.sort()
    for (_, end, _, a), (start, _, _, b) in zip(spans, spans[1:]):
        if start < end:
            raise EditError(f"edits {a} and {b} overlap")
    out, at = [], 0
    for start, end, new, _ in spans:
        out.append(text[at:start])
        out.append(new)
        at = end
    out.append(text[at:])
    return "".join(out)


# --- The denylist, read as bin/privacy-check reads it.

def read_terms(raw: str) -> list[str]:
    raw = raw.replace("\r", "").strip("\n")
    if "privacy-terms:" in raw:
        if "\n" in raw or not raw.startswith(OPAQUE):
            raise ValueError("terms")
        body = raw[len(OPAQUE):]
        if not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", body):
            raise ValueError("terms")
        payload = gzip.decompress(base64.b64decode(body)).decode()
        terms = []
        for line in payload.splitlines():
            m = re.fullmatch(r"[0-9a-f]{16} (.+)", line)
            if not m:
                raise ValueError("terms")
            terms.append(m[1])
        return terms
    terms = []
    for line in raw.splitlines():
        line = line.strip()
        if re.fullmatch(r"[A-Za-z0-9+/=]{40,}", line):
            raise ValueError("terms")
        if line and not line.startswith("#"):
            terms.append(line)
    return terms


def patterns(terms: list[str]) -> list[re.Pattern]:
    out = []
    for t in terms:
        q = re.escape(t)
        if "@" in t or "." in t:
            out.append(re.compile(q, re.IGNORECASE))
        else:
            out.append(re.compile(rf"(?<![a-z]){q}(?:s)?(?![a-z])", re.IGNORECASE))
    return out


# --- GitHub, with the read token.

def token() -> str:
    with open(TOKEN_FILE) as f:
        value = f.read().strip()
    if not value or value == "pending":
        raise Refused("token")
    return value


def get(path: str) -> dict | list:
    request = urllib.request.Request(f"{API}{path}", headers={
        "Authorization": f"Bearer {token()}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "tnwks-write-guard"})
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return json.loads(answer.read() or b"{}")
    except urllib.error.HTTPError as e:
        message = ""
        try:
            body = json.loads(e.read() or b"{}")
            if isinstance(body, dict) and isinstance(body.get("message"), str):
                message = body["message"]
        except (OSError, ValueError):
            pass
        log(f"result=refused step=github path={log_path(path)} status={e.code}")
        raise GitHubError(e.code, message) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
            status = "timeout"
        else:
            status = "invalid" if isinstance(e, ValueError) else "none"
        log(f"result=refused step=github path={log_path(path)} status={status}")
        raise GitHubError(None) from None


def log_path(path: str) -> str:
    """The path of a read for the log: no query, and no owner, repository,
    branch or file name, since the log never holds a name."""
    path = re.sub(r"^/repos/[^/]+/[^/]+", "/repos/{owner}/{repo}", path.partition("?")[0])
    path = re.sub(r"/rules/branches/.*$", "/rules/branches/{branch}", path)
    path = re.sub(r"/git/ref/heads/.*$", "/git/ref/heads/{branch}", path)
    return re.sub(r"/contents/.*$", "/contents/{path}", path)


def repository(owner: str, repo: str) -> dict:
    q = urllib.parse.quote
    found = get(f"/repos/{q(owner, safe='')}/{q(repo, safe='')}")
    if not isinstance(found, dict) or not isinstance(found.get("id"), int):
        raise Refused("github")
    return found


# --- The seal record (docs/apps/write-guard.md, "The seal record").

class SealRefused(Exception):
    """A refusal of the seal endpoint: the HTTP status, the reason of contract
    C8, and a detail for the log. None holds a part of the request or of a
    file. bearer, route and method are off the contract: such a call is not
    from the plugin."""

    def __init__(self, status: int, reason: str, detail: str | None = None) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.detail = detail or reason


class Target(NamedTuple):
    """What the guard reads of an entry of the target list."""
    domain: str
    card: bool
    paths: frozenset[str]


def is_sealed(path: object) -> bool:
    """Whether rule 9 reads this path as a sealed file: .sops. anywhere in
    it, in any case, also behind percent escapes. The policy file .sops.yaml
    at the root holds no sealed value. A path that is not a text counts as
    sealed: no digest matches it, so the guard fails closed."""
    if not isinstance(path, str):
        return True
    if path == SEAL_POLICY:
        return False
    for _ in range(4):
        if ".sops." in path.lower():
            return True
        plain = urllib.parse.unquote(path)
        if plain == path:
            return False
        path = plain
    return True


def clean_path(path: object) -> bool:
    return isinstance(path, str) and SEAL_PATH.fullmatch(path) is not None and \
        not any(p in ("", ".", "..") for p in path.split("/"))


# The target list is YAML, and the image of the guard has no YAML parser. This
# one reads a small part of YAML and refuses the rest (ValueError), so it
# never reads a list in another way than the parser of the plugin does:
# block maps and lists, lists of scalars in one line, and scalars in one line.
# Anchors, tags, block scalars, flow maps, escapes, tabs, more documents, a
# key twice, and plain words that YAML 1.1 and 1.2 read apart are refused. A
# test compares it with PyYAML.
YAML_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*):(?:[ ]+(.*))?")
YAML_QUOTED = re.compile(r"\"([^\"\\]*)\"|'([^']*)'")
YAML_INT = re.compile(r"0|[1-9][0-9]{0,8}")
YAML_APART = re.compile(
    r"[-+.]?[0-9][0-9_.,:]*(?:e[-+]?[0-9]+)?|0[xob][0-9a-f_]+|[-+]?\.(?:inf|nan)|[0-9]{4}-[0-9]{1,2}-[0-9].*"
    r"|yes|no|on|off|y|n|true|false|null|~|=|<<", re.IGNORECASE)


def yaml_plain(text: str) -> object:
    if text in ("true", "false"):
        return text == "true"
    if YAML_INT.fullmatch(text):
        return int(text)
    if not text or text[0] in "&*!|>%@`\"'{}[],#?" or text[:2] in ("- ", ": ") or text in ("-", ":") \
            or ": " in text or text.endswith(":") or YAML_APART.fullmatch(text):
        raise ValueError("yaml")
    return text


def yaml_scalar(text: str) -> object:
    """A value in one line, with a comment after it or none."""
    text = text.strip(" ")
    if text[:1] in ("\"", "'"):
        m = YAML_QUOTED.match(text)
        if not m or not re.fullmatch(r"(?: +#.*)?", text[m.end():]):
            raise ValueError("yaml")
        return m[1] if m[1] is not None else m[2]
    if text[:1] == "[":
        out, at = [], 1
        while True:
            at += len(text[at:]) - len(text[at:].lstrip(" "))
            if text[at:at + 1] == "]" and not out:
                break
            m = YAML_QUOTED.match(text, at)
            if m:
                out.append(m[1] if m[1] is not None else m[2])
                at = m.end()
            else:
                m = re.compile(r"[^\[\]{},#\"']+").match(text, at)
                if not m:
                    raise ValueError("yaml")
                out.append(yaml_plain(m[0].strip(" ")))
                at = m.end()
            at += len(text[at:]) - len(text[at:].lstrip(" "))
            if text[at:at + 1] == "]":
                break
            if text[at:at + 1] != ",":
                raise ValueError("yaml")
            at += 1
        if not re.fullmatch(r"(?: +#.*)?", text[at + 1:]):
            raise ValueError("yaml")
        return out
    return yaml_plain(re.split(r" +#", text, maxsplit=1)[0])


def yaml_block(lines: list[tuple[int, str]], depth: int = 0) -> object:
    """The map or the list at the head of lines, which it takes off."""
    if depth > 8:
        raise ValueError("yaml")
    indent = lines[0][0]
    listed = lines[0][1].startswith("- ")
    out: list | dict = [] if listed else {}
    while lines and lines[0][0] == indent:
        text = lines[0][1]
        if text.startswith("- ") != listed:
            # A list may sit at the indent of its key, and ends at the next key.
            if listed:
                break
            raise ValueError("yaml")
        if listed:
            rest = text[2:].lstrip(" ")
            if rest.startswith("#") or rest.startswith("- "):
                raise ValueError("yaml")
            if YAML_KEY.fullmatch(rest):
                lines[0] = (indent + len(text) - len(rest), rest)
                out.append(yaml_block(lines, depth + 1))
            else:
                lines.pop(0)
                out.append(yaml_scalar(rest))
            continue
        m = YAML_KEY.fullmatch(text)
        if not m or m[1] in out or YAML_APART.fullmatch(m[1]):
            raise ValueError("yaml")
        lines.pop(0)
        rest = (m[2] or "").strip(" ")
        if rest and not rest.startswith("#"):
            out[m[1]] = yaml_scalar(rest)
        elif lines and (lines[0][0] > indent or (lines[0][0] == indent and lines[0][1].startswith("- "))):
            out[m[1]] = yaml_block(lines, depth + 1)
        else:
            raise ValueError("yaml")
    if lines and lines[0][0] > indent:
        raise ValueError("yaml")
    return out


def read_yaml(text: str) -> object:
    lines = []
    for number, line in enumerate(text.split("\n")):
        line = line.removesuffix("\r").rstrip(" ")
        if any(ord(c) < 32 or ord(c) in (127, 0x85, 0x2028, 0x2029, 0xfeff) for c in line):
            raise ValueError("yaml")
        body = line.lstrip(" ")
        if not body or body.startswith("#") or (line == "---" and not lines):
            continue
        lines.append((len(line) - len(body), body))
    if not lines:
        raise ValueError("yaml")
    out = yaml_block(lines)
    if lines:
        raise ValueError("yaml")
    return out


def read_targets(text: str) -> dict[str, Target]:
    """The target list (contract C2), by name. One entry that is not whole
    refuses the whole list."""
    top = read_yaml(text)
    entries = top.get("targets") if isinstance(top, dict) and set(top) == {"targets"} else None
    if not isinstance(entries, list):
        raise ValueError("targets")
    out: dict[str, Target] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("targets")
        name, domain, card, copies = (entry.get(k) for k in ("name", "domain", "card", "copies"))
        if not isinstance(name, str) or not SEAL_NAME.fullmatch(name) or name in out or \
                not isinstance(domain, str) or not SEAL_NAME.fullmatch(domain) or \
                not isinstance(card, bool) or not isinstance(copies, list) or not copies:
            raise ValueError("targets")
        paths = [c.get("path") if isinstance(c, dict) else None for c in copies]
        if not all(clean_path(p) and is_sealed(p) for p in paths) or len(set(paths)) != len(paths):
            raise ValueError("targets")
        out[name] = Target(domain, card, frozenset(paths))
    return out


def no_twice(pairs: list[tuple[str, object]]) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("twice")
    return out


def read_seal(raw: bytes) -> dict:
    """The body of a seal call (contract C8), with a closed schema."""
    try:
        call = json.loads(raw.decode("utf-8"), object_pairs_hook=no_twice)
    except (ValueError, RecursionError):
        raise SealRefused(403, "bad-request", "json") from None
    return seal_schema(call)


def seal_schema(call: object) -> dict:
    if not isinstance(call, dict) or set(call) != SEAL_FIELDS:
        raise SealRefused(403, "bad-request", "schema")
    if not is_int(call["version"]) or call["version"] != 1:
        raise SealRefused(403, "bad-request", "version")
    files, card = call["files"], call["card_id"]
    if not isinstance(call["request_id"], str) or not UUID.fullmatch(call["request_id"]) or \
            not isinstance(call["action"], str) or call["action"] not in SEAL_ACTIONS or \
            not isinstance(call["target"], str) or not SEAL_NAME.fullmatch(call["target"]) or \
            not (card is None or (isinstance(card, str) and UUID.fullmatch(card))) or \
            not isinstance(files, list) or not 1 <= len(files) <= SEAL_MAX_FILES:
        raise SealRefused(403, "bad-request", "schema")
    for f in files:
        if not isinstance(f, dict) or set(f) != {"path", "sha256"} or not clean_path(f["path"]) or \
                not isinstance(f["sha256"], str) or not SHA256.fullmatch(f["sha256"]):
            raise SealRefused(403, "bad-request", "schema")
    if len({f["path"] for f in files}) != len(files):
        raise SealRefused(403, "bad-request", "schema")
    return call


def seal_request_id(raw: bytes) -> str | None:
    """The request ID of a body, also of one that the schema refuses."""
    try:
        call = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    request_id = call.get("request_id") if isinstance(call, dict) else None
    return request_id if isinstance(request_id, str) and UUID.fullmatch(request_id) else None


class Record(NamedTuple):
    """An accepted seal. seq gives the order: it only goes up, also when the
    clock does not."""
    seq: int
    at: int
    body: str
    call: dict


RECORD_FIELDS = frozenset(Record._fields)


def read_store(raw: bytes) -> tuple[dict[str, Record], int]:
    """The records of the store file, by request ID, and the last number that
    was given. ValueError for any part that the guard does not write."""
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=no_twice)
    except RecursionError:
        raise ValueError("store") from None
    if not isinstance(data, dict) or set(data) != {"version", "last", "records"} or not is_int(data["version"]) \
            or data["version"] != 1 or not is_int(data["last"]) or not isinstance(data["records"], list):
        raise ValueError("store")
    records: dict[str, Record] = {}
    seq = 0
    for entry in data["records"]:
        if not isinstance(entry, dict) or set(entry) != RECORD_FIELDS:
            raise ValueError("store")
        record = Record(**entry)
        if not is_int(record.seq) or not is_int(record.at) or record.seq <= seq or \
                not isinstance(record.body, str) or not SHA256.fullmatch(record.body):
            raise ValueError("store")
        try:
            request_id = seal_schema(record.call)["request_id"]
        except SealRefused:
            raise ValueError("store") from None
        if request_id in records:
            raise ValueError("store")
        records[request_id], seq = record, record.seq
    if data["last"] < seq:
        raise ValueError("store")
    return records, data["last"]


def write_store(records: dict[str, Record], last: int) -> bytes:
    data = {"version": 1, "last": last, "records": [r._asdict() for r in records.values()]}
    return json.dumps(data, separators=(",", ":")).encode()


class Seals:
    """The recent seals, by request ID and oldest first, in memory and in the
    file of the store when there is one; and the recent refusals, in memory.
    A refusal never pushes a seal out: each has its own limit.

    A store that does not read, does not write, or is not what this guard
    wrote last is broken until a restart: it takes no seal, covers no file
    and gives no record. Each write that has no sealed file goes on."""

    def __init__(self, path: str = "") -> None:
        self.lock = threading.Lock()
        self.records: dict[str, Record] = {}
        # The time, the sha256 of the body, and the refusal.
        self.refusals: dict[str, tuple[float, str, SealRefused]] = {}
        self.last = 0
        self.path = path
        self.raw = b""
        self.broken = False
        if path:
            try:
                self.load()
            except (OSError, ValueError):
                self.fail("load")

    # --- The file.

    def fail(self, step: str) -> None:
        self.broken = True
        log(f"result=failed step=seal-store at={step}")

    def read_file(self) -> bytes:
        with open(self.path, "rb") as f:
            raw = f.read(SEAL_MAX_STORE + 1)
        if len(raw) > SEAL_MAX_STORE:
            raise ValueError("store")
        return raw

    def write_file(self, raw: bytes) -> None:
        """The whole file, through a second one, so a stop in the middle
        leaves the old file. The folder must be there: with no volume the
        write fails."""
        with open(self.path + ".new", "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(self.path + ".new", self.path)
        folder = os.open(os.path.dirname(self.path), os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)

    def load(self) -> None:
        try:
            raw, state = self.read_file(), "read"
        except FileNotFoundError:
            # The first start: an empty store, which covers no file.
            raw, state = write_store({}, 0), "new"
            self.write_file(raw)
        self.records, self.last = read_store(raw)
        self.raw = raw
        log(f"result=ok step=seal-store store={state} records={len(self.records)}")

    def ready(self) -> bool:
        """With the lock: whether the records are the ones to trust."""
        if self.path and not self.broken:
            try:
                if self.read_file() != self.raw:
                    self.fail("compare")
            except (OSError, ValueError):
                self.fail("read")
        return not self.broken

    # --- The records.

    def drop_old(self) -> None:
        # From the oldest on, and never one behind it: a seal must not
        # outlive a newer one, also when the clock went back.
        oldest = time.time() - SEAL_KEEP_SECONDS
        while self.records and next(iter(self.records.values())).at <= oldest:
            del self.records[next(iter(self.records))]
        oldest = time.monotonic() - SEAL_KEEP_SECONDS
        for request_id in [r for r, (at, *_) in self.refusals.items() if at <= oldest]:
            del self.refusals[request_id]

    def seen(self, request_id: str, body: str) -> bool:
        """With the lock: whether the guard accepted this body before. A body
        that it refused gets the same refusal, and another body under the
        same request ID is refused."""
        self.drop_old()
        record, refusal = self.records.get(request_id), self.refusals.get(request_id)
        if record is None and refusal is None:
            return False
        if (record.body if record else refusal[1]) != body:
            raise SealRefused(409, "request-id-reused")
        if record is None:
            raise SealRefused(refusal[2].status, refusal[2].reason, refusal[2].detail)
        return True

    def known(self, request_id: str, body: str) -> bool:
        with self.lock:
            if not self.ready():
                raise SealRefused(403, "unavailable", "seal-store")
            return self.seen(request_id, body)

    def accept(self, request_id: str, body: str, call: dict) -> None:
        with self.lock:
            if not self.ready():
                raise SealRefused(403, "unavailable", "seal-store")
            if self.seen(request_id, body):
                return
            records, last = dict(self.records), self.last + 1
            records[request_id] = Record(last, int(time.time()), body, call)
            while len(records) > SEAL_MAX_RECORDS:
                del records[next(iter(records))]
            raw = write_store(records, last)
            while len(raw) > SEAL_MAX_STORE:
                del records[next(iter(records))]
                raw = write_store(records, last)
            if self.path:
                try:
                    self.write_file(raw)
                except OSError:
                    self.fail("write")
                    raise SealRefused(403, "unavailable", "seal-store") from None
            self.records, self.last, self.raw = records, last, raw

    def refuse(self, request_id: str, body: str, refusal: SealRefused) -> None:
        with self.lock:
            if self.seen(request_id, body):
                return
            while len(self.refusals) >= SEAL_MAX_RECORDS:
                del self.refusals[next(iter(self.refusals))]
            self.refusals[request_id] = (time.monotonic(), body, refusal)

    def cover(self, digests: dict[str, str]) -> bool:
        """Whether one request ID has each of these files, by its path."""
        with self.lock:
            if not self.ready():
                raise Refused("seal-store")
            self.drop_old()
            want = set(digests.items())
            return any(want <= {(f["path"], f["sha256"]) for f in r.call["files"]} for r in self.records.values())

    def listing(self) -> list[dict]:
        """The records for the merge check, oldest first."""
        with self.lock:
            if not self.ready():
                raise SealRefused(503, "unavailable", "seal-store")
            self.drop_old()
            return [{"seq": r.seq, "at": r.at, **{k: v for k, v in r.call.items() if k != "version"}}
                    for r in self.records.values()]


def read_bearer(path: str) -> bytes:
    """A bearer token, read at each call, so a new one takes effect at once.
    Empty when the file is not there or the token is too short."""
    try:
        with open(path, "rb") as f:
            want = f.read(4096).strip()
    except OSError:
        return b""
    return want if len(want) >= SEAL_MIN_TOKEN else b""


def same_bearer(want: bytes, values: list[str] | None) -> bool:
    given = values[0] if values and len(values) == 1 else ""
    # The digests have one length, so the compare shows no length either.
    return hmac.compare_digest(hashlib.sha256(given.encode("utf-8", "surrogateescape")).digest(),
                               hashlib.sha256(b"Bearer " + want).digest())


def seal_bearer(values: list[str] | None) -> None:
    """The bearer token of the Gateway, in constant time."""
    want = read_bearer(SEAL_TOKEN_FILE)
    if not want:
        raise SealRefused(403, "unavailable", "seal-token")
    if not same_bearer(want, values):
        raise SealRefused(401, "bearer")


def seal_read_bearer(values: list[str] | None) -> None:
    """The bearer token of the merge check. It must not be the one of the
    Gateway: the reader never gets the right to write a record."""
    want = read_bearer(SEAL_READ_TOKEN_FILE)
    if not want or hmac.compare_digest(want, read_bearer(SEAL_TOKEN_FILE)):
        raise SealRefused(503, "unavailable", "seal-read-token")
    if not same_bearer(want, values):
        raise SealRefused(401, "bearer")


class Guard:
    def __init__(self) -> None:
        if SEAL not in ("on", "off"):
            raise ValueError("seal")
        self.seal_on = SEAL == "on"
        self.seal_ids: frozenset[int] | None = None
        if SEAL_READ not in ("on", "off") or (SEAL_READ == "on" and not (self.seal_on and SEAL_STORE)):
            raise ValueError("seal-read")
        self.seals = Seals(SEAL_STORE if self.seal_on else "")
        with open(TERMS_FILE) as f:
            self.terms = patterns(read_terms(f.read()))
        if not self.terms:
            raise ValueError("terms")
        with open(ASK_FILE) as f:
            self.ask_names = [x.strip() for x in f if x.strip() and not x.lstrip().startswith("#")]
        self.ask_ids: frozenset[int] | None = None
        with open(GATE_FILE) as f:
            self.gate_names = [x.strip() for x in f if x.strip() and not x.lstrip().startswith("#")]
        self.gate_ids: frozenset[int] | None = None
        with open(EXPECTED_FILE) as f:
            self.expected = read_expected(f.read())

    def resolve(self) -> None:
        """Each entry of the ask list and of the gate list by the name that
        tnwks-ops knows, which GitHub also answers for an old name. One entry
        that does not resolve leaves its list unresolved: each write is
        refused for the ask list, each merge with no gate for the gate list."""
        self.ask_ids = self.resolve_list("ask-list", self.ask_names)
        self.gate_ids = self.resolve_list("gate-list", self.gate_names)
        if self.seal_on:
            self.seal_ids = self.resolve_list("seal-repository", [SEAL_REPOSITORY])

    @staticmethod
    def resolve_list(step: str, names: list[str]) -> frozenset[int] | None:
        ids = set()
        for position, entry in enumerate(names, 1):
            owner, _, repo = entry.partition("/")
            try:
                ids.add(repository(owner, repo)["id"])
            except Refused:
                log(f"result=failed step={step} entry={position}")
                return None
        log(f"result=ok step={step} entries={len(ids)}")
        return frozenset(ids)

    def resolve_each(self, seconds: int) -> None:
        stop = threading.Event()
        while True:
            self.resolve()
            # Sooner while the list is unresolved (a first token not yet in).
            whole = self.ask_ids is not None and self.gate_ids is not None and \
                (self.seal_ids is not None or not self.seal_on)
            stop.wait(seconds if whole else 60)

    def ask_list(self) -> frozenset[int]:
        ids = self.ask_ids
        if ids is None:
            raise Refused("ask-list-unresolved")
        return ids

    def gate_list(self) -> frozenset[int]:
        ids = self.gate_ids
        if ids is None:
            raise Refused("gate-list-unresolved")
        return ids

    # --- The rules.

    def texts(self, value, key: str = "") -> list[tuple[str, str]]:
        if isinstance(value, str):
            return [(key, value)]
        if isinstance(value, dict):
            return [x for k, v in value.items() for x in self.texts(v, str(k))]
        if isinstance(value, list):
            return [x for v in value for x in self.texts(v, key)]
        return []

    def scan(self, texts: list[tuple[str, str]]) -> None:
        for _, text in texts:
            if any(p.search(text) for p in self.terms):
                raise Refused("privacy")
        blob = "\n".join(text for _, text in texts)
        if not blob:
            return
        # No config, no scan: the rules of the image alone are not the
        # rules of tnwks-ops.
        if not os.path.isfile(BETTERLEAKS_CONFIG):
            raise Refused("betterleaks")
        try:
            done = subprocess.run([BETTERLEAKS, *SCANNER_FLAGS, "--config", BETTERLEAKS_CONFIG], input=blob.encode(),
                                  capture_output=True, timeout=10, check=False, cwd="/tmp")
        except (OSError, subprocess.TimeoutExpired):
            raise Refused("betterleaks") from None
        if done.returncode == 1:
            raise Refused("secret")
        if done.returncode != 0:
            raise Refused("betterleaks")

    def people(self, tool: str, args: dict, texts: list[tuple[str, str]]) -> None:
        for key in ("reviewers", "assignees"):
            names = args.get(key)
            if names is None:
                continue
            if not isinstance(names, list) or any(not isinstance(n, str) or n.lower() != OWNER.lower() for n in names):
                raise Refused("person")
        for key, text in texts:
            if key not in PROSE:
                continue
            for m in MENTION.finditer(text):
                if m[2] or m[1].lower() != OWNER.lower():
                    raise Refused("mention")

    def merge(self, owner: str, repo: str, args: dict, found: dict, owner_review: bool = False,
              workflow_review: bool = False) -> None:
        expected = args.get("expectedHeadSha")
        number = args.get("pullNumber")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
            raise Refused("merge-head")
        if isinstance(number, bool) or not isinstance(number, int | float) or int(number) != number or number < 1:
            raise Refused("merge-head")
        pull = get(f"/repos/{owner}/{repo}/pulls/{int(number)}")
        if not isinstance(pull, dict) or (pull.get("head") or {}).get("sha") != expected:
            raise Refused("merge-head")
        # Rule 3: only a pull request into the default branch merges. A base
        # that GitHub does not give refuses.
        base = pull.get("base")
        if not on_default_branch(base.get("ref") if isinstance(base, dict) else None, found):
            raise Refused("pr-base")
        runs, page = [], 1
        while True:
            answer = get(f"/repos/{owner}/{repo}/commits/{expected}/check-runs?per_page=100&page={page}")
            batch = answer.get("check_runs") if isinstance(answer, dict) else None
            if not isinstance(batch, list):
                raise Refused("github")
            runs += batch
            if len(batch) < 100:
                break
            page += 1
        statuses, page = [], 1
        while True:
            batch = get(f"/repos/{owner}/{repo}/commits/{expected}/statuses?per_page=100&page={page}")
            if not isinstance(batch, list):
                raise Refused("github")
            statuses += batch
            if len(batch) < 100:
                break
            page += 1
        if not runs and not statuses:
            raise Refused("merge-no-checks")
        # Rule 3: a check run or a status of GitHub Actions counts only when
        # it is tied to a run (tied_check, tied_status). One that is not
        # tied and not green refuses; a green one that is not tied is left
        # out, so it never hides or replaces another of the same name.
        listed = self.listed(owner, repo, found)
        head_ref = (pull.get("head") or {}).get("ref")
        head_runs = self.head_runs(owner, repo, expected)
        actions_runs = any(isinstance(run, dict) and isinstance(run.get("app"), dict)
                           and run["app"].get("id") == ACTIONS_APP for run in runs)
        jobs = self.jobs(owner, repo, head_runs, expected) if actions_runs else {}
        # Only the newest run of each check (app and name) counts, as branch
        # protection reads them: a re-run, or a run of a later event on the
        # same head, gets a higher id. A run with no app id, name or id
        # refuses: no grouping on a missing key.
        newest: dict[tuple[int, str], dict] = {}
        for run in runs:
            app = run.get("app") if isinstance(run, dict) else None
            app_id = app.get("id") if isinstance(app, dict) else None
            name, run_id = (run.get("name"), run.get("id")) if isinstance(run, dict) else (None, None)
            if not (is_int(app_id) and is_int(run_id) and isinstance(name, str) and name):
                raise Refused("merge-checks")
            if app_id == ACTIONS_APP and not self.tied_check(name, jobs.get(run_id), listed, expected, head_ref):
                if run.get("status") != "completed" or run.get("conclusion") not in GREEN:
                    raise Refused("merge-checks")
                continue
            kept = newest.get((app_id, name))
            if kept is None or run_id > kept["id"]:
                newest[(app_id, name)] = run
        for run in newest.values():
            if run.get("status") != "completed" or run.get("conclusion") not in GREEN:
                raise Refused("merge-checks")
        # A green Merge gate of the reviewer App counts only with a record of
        # the default branch that is still the default branch now.
        self.merge_gate(owner, repo, found, newest.get((MERGE_CHECK_APP, MERGE_GATE)))
        # The newest status of each context counts, as the combined status
        # reads them, apart for GitHub Actions and for the other creators. A
        # status with no context or id refuses.
        latest: dict[tuple[bool, str], dict] = {}
        read: dict[int, dict] = {}
        for s in statuses:
            context, status_id = (s.get("context"), s.get("id")) if isinstance(s, dict) else (None, None)
            if not (is_int(status_id) and isinstance(context, str) and context):
                raise Refused("merge-checks")
            creator = s.get("creator")
            actions = isinstance(creator, dict) and creator.get("login") == ACTIONS_LOGIN
            if actions and not self.tied_status(owner, repo, found, s, listed, head_runs, expected, head_ref, read):
                if s.get("state") != "success":
                    raise Refused("merge-checks")
                continue
            kept = latest.get((actions, context))
            if kept is None or status_id > kept["id"]:
                latest[(actions, context)] = s
        for s in latest.values():
            if s.get("state") != "success":
                raise Refused("merge-checks")
        if not newest and not latest:
            raise Refused("merge-no-checks")
        # Each check and status of the expected list needs a tied one, and
        # the newest of those is green (above).
        for name, entry in listed.items():
            if (entry.kind == "check" and (ACTIONS_APP, name) not in newest) or \
                    (entry.kind == "status" and (True, name) not in latest):
                raise Refused("merge-check-origin")
        if owner_review:
            self.owner_approved(owner, repo, int(number), expected)
        elif workflow_review and self.changes_workflow(owner, repo, int(number), pull):
            self.owner_approved(owner, repo, int(number), expected, rule="merge-workflow-review")

    def merge_gate(self, owner: str, repo: str, found: dict, gate: dict | None) -> None:
        """Rule 3: the record of a green Merge gate of the reviewer App
        (merge-check/main-inputs/v1). No output.text, or one that is not one
        JSON object, a format that is not v1, a branch that is not the default
        branch, or files that are not a list of blobs with the blob of the tier
        file (null refuses):
        merge-gate-record. A file whose blob on the default branch now is not
        the blob of the record (null for no file): merge-gate-stale. A newer
        commit of the default branch with the same blobs does not void the
        gate. A head with no gate: merge-gate-missing in a repository of the gate
        list, else this rule passes."""
        if gate is None:
            # Phase 2: in a repository of the gate list each head needs it.
            if found.get("id") in self.gate_list():
                raise Refused("merge-gate-missing")
            return
        if gate.get("conclusion") not in GREEN:
            return
        output = gate.get("output")
        text = output.get("text") if isinstance(output, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise Refused("merge-gate-record")
        try:
            record = json.loads(text)
        except ValueError:
            raise Refused("merge-gate-record") from None
        if not isinstance(record, dict) or record.get("format") != GATE_FORMAT:
            raise Refused("merge-gate-record")
        if not on_default_branch(record.get("branch"), found) or record.get("branch") != found.get("default_branch"):
            raise Refused("merge-gate-record")
        files = record.get("files")
        if not isinstance(files, dict) or GATE_TIER_FILE not in files or len(files) > GATE_MAX_FILES:
            raise Refused("merge-gate-record")
        for path, blob in files.items():
            parts = path.split("/") if isinstance(path, str) else [""]
            if any(p in ("", ".", "..") for p in parts) or any(ord(c) < 32 or ord(c) == 127 for c in path):
                raise Refused("merge-gate-record")
            if blob is not None and not (isinstance(blob, str) and BLOB_SHA.fullmatch(blob)):
                raise Refused("merge-gate-record")
        # The merge check never makes a green gate on a default branch with no
        # tier file, so a null tier file is a broken or forged record.
        if files[GATE_TIER_FILE] is None:
            raise Refused("merge-gate-record")
        if self.main_blobs(owner, repo, found, sorted(files)) != files:
            raise Refused("merge-gate-stale")

    def main_blobs(self, owner: str, repo: str, found: dict, paths: list[str]) -> dict[str, str | None]:
        """The blob of each path on the default branch now (None for no file,
        "" for a folder or a submodule), at one commit: the branch is read once,
        then the folder of each path. A folder that is not there gives None
        for its files; any other failed read refuses (github). GitHub lists
        at most 1000 entries of a folder: a file past them reads as no file,
        so the gate reads as stale (fail closed)."""
        return self.blobs_at(owner, repo, self.main_commit(owner, repo, found), paths)

    @staticmethod
    def main_commit(owner: str, repo: str, found: dict) -> str:
        """The commit of the default branch now."""
        q = urllib.parse.quote
        base = f"/repos/{q(owner, safe='')}/{q(repo, safe='')}"
        ref = get(f"{base}/git/ref/heads/{q(found['default_branch'], safe='')}")
        commit = (ref.get("object") or {}).get("sha") if isinstance(ref, dict) else None
        if not isinstance(commit, str) or not BLOB_SHA.fullmatch(commit):
            raise Refused("github")
        return commit

    @staticmethod
    def blobs_at(owner: str, repo: str, commit: str, paths: list[str]) -> dict[str, str | None]:
        """main_blobs, at a commit that the caller read."""
        q = urllib.parse.quote
        base = f"/repos/{q(owner, safe='')}/{q(repo, safe='')}"
        folders: dict[str, dict[str, tuple[object, object]]] = {}
        out: dict[str, str | None] = {}
        for path in paths:
            folder, _, name = path.rpartition("/")
            if folder not in folders:
                where = f"{base}/contents/{q(folder, safe='/')}" if folder else f"{base}/contents"
                try:
                    listing = get(f"{where}?ref={commit}")
                except GitHubError as e:
                    if e.status != 404:
                        raise
                    listing = []
                if not isinstance(listing, list):
                    raise Refused("github")
                folders[folder] = {e.get("name"): (e.get("type"), e.get("sha"))
                                   for e in listing if isinstance(e, dict)}
            kind, blob = folders[folder].get(name, (None, None))
            if kind is None:
                out[path] = None
            elif kind in ("file", "symlink") and isinstance(blob, str):
                out[path] = blob
            else:
                out[path] = ""
        return out

    def listed(self, owner: str, repo: str, found: dict) -> dict[str, Expected]:
        """Rule 3: the entries of the expected list for the repository. Each
        check that a ruleset of the default branch requires from GitHub
        Actions, or from any app, needs one (merge-expected). The guard reads
        the rules with its own token, each page; a read that fails refuses,
        but for the answer of a private repository on a plan with no
        rulesets (NO_RULESETS_MESSAGE), which has no rules."""
        listed = self.expected.get(str(found.get("full_name", "")).lower(), {})
        branch = found.get("default_branch")
        if not isinstance(branch, str) or not branch.strip():
            raise Refused("github")
        q = urllib.parse.quote
        rules, page = [], 1
        while True:
            try:
                batch = get(f"/repos/{owner}/{repo}/rules/branches/{q(branch, safe='')}?per_page=100&page={page}")
            except GitHubError as e:
                if page == 1 and e.status in (403, 404) and \
                        e.message.strip().rstrip(".").lower() == NO_RULESETS_MESSAGE:
                    log(f"result=ok step=rules repository={found.get('id')} rulesets=not-on-plan")
                    return listed
                raise
            if not isinstance(batch, list):
                raise Refused("github")
            rules += batch
            if len(batch) < 100:
                break
            page += 1
        for rule in rules:
            if not isinstance(rule, dict):
                raise Refused("github")
            if rule.get("type") != "required_status_checks":
                continue
            parameters = rule.get("parameters")
            checks = parameters.get("required_status_checks") if isinstance(parameters, dict) else None
            if not isinstance(checks, list):
                raise Refused("github")
            for check in checks:
                context = check.get("context") if isinstance(check, dict) else None
                if not isinstance(context, str) or not context:
                    raise Refused("github")
                app = check.get("integration_id")
                if app is not None and app != ACTIONS_APP:
                    continue
                if context not in listed:
                    raise Refused("merge-expected")
        return listed

    @staticmethod
    def head_runs(owner: str, repo: str, head: str) -> list[dict]:
        """The runs of GitHub Actions on the head, each page; a read that
        fails refuses."""
        runs, page = [], 1
        while True:
            answer = get(f"/repos/{owner}/{repo}/actions/runs?head_sha={head}&per_page=100&page={page}")
            batch = answer.get("workflow_runs") if isinstance(answer, dict) else None
            if not isinstance(batch, list) or not all(isinstance(run, dict) for run in batch):
                raise Refused("github")
            runs += batch
            if len(batch) < 100:
                break
            page += 1
        return runs

    @staticmethod
    def jobs(owner: str, repo: str, runs: list[dict], head: str) -> dict[int, dict]:
        """The run of each job of the runs on the head, by the job id, which
        is the id of its check run. Each attempt (filter=all): the first
        attempt of a re-run job stays tied, and the newest counts."""
        tied: dict[int, dict] = {}
        for run in runs:
            if run.get("head_sha") != head:
                continue
            run_id = run.get("id")
            if not is_int(run_id):
                raise Refused("github")
            page = 1
            while True:
                answer = get(f"/repos/{owner}/{repo}/actions/runs/{run_id}/jobs?filter=all&per_page=100&page={page}")
                batch = answer.get("jobs") if isinstance(answer, dict) else None
                if not isinstance(batch, list):
                    raise Refused("github")
                for job in batch:
                    job_id = job.get("id") if isinstance(job, dict) else None
                    if not is_int(job_id):
                        raise Refused("github")
                    tied[job_id] = run
                if len(batch) < 100:
                    break
                page += 1
        return tied

    @staticmethod
    def tied_check(name: str, run, listed: dict[str, Expected], head: str, head_ref) -> bool:
        """Rule 3: whether a check run of GitHub Actions is a job of run, a
        run on the head. A check run that the checks API posts is no job of
        any run. For a name of the expected list, run is a run of its
        workflow file, of one of its events, on the head branch."""
        if not isinstance(run, dict) or run.get("head_sha") != head:
            return False
        entry = listed.get(name)
        if entry is None:
            return True
        return entry.kind == "check" and run.get("path") == entry.workflow and run.get("event") in entry.events \
            and isinstance(head_ref, str) and run.get("head_branch") == head_ref

    def tied_status(self, owner: str, repo: str, found: dict, status: dict, listed: dict[str, Expected],
                    head_runs: list[dict], head: str, head_ref, read: dict[int, dict]) -> bool:
        """Rule 3: whether a commit status of GitHub Actions is one of the
        expected list, posted by the run that its target_url names: a run of
        its workflow file and of one of its events, on the head and its
        branch, or for a workflow_run on the default branch, made after a
        completed run of the starting workflow on the head. A success needs
        that run completed with success. The guard reads the run with its
        own token; a read that fails refuses."""
        entry = listed.get(status.get("context"))
        if entry is None or entry.kind != "status":
            return False
        m = re.fullmatch(r"https://github\.com/([^/]+)/([^/]+)/actions/runs/(\d+)", str(status.get("target_url") or ""))
        if not m or f"{m[1]}/{m[2]}".lower() != str(found.get("full_name", "")).lower():
            return False
        run_id = int(m[3])
        if run_id not in read:
            answer = get(f"/repos/{owner}/{repo}/actions/runs/{run_id}")
            if not isinstance(answer, dict) or answer.get("id") != run_id:
                raise Refused("github")
            read[run_id] = answer
        run = read[run_id]
        if run.get("path") != entry.workflow or run.get("event") not in entry.events:
            return False
        if entry.after is None:
            if run.get("head_sha") != head or not isinstance(head_ref, str) or run.get("head_branch") != head_ref:
                return False
        else:
            created = run.get("created_at")
            if not on_default_branch(run.get("head_branch"), found) or not isinstance(created, str):
                return False
            path, event = entry.after
            if not any(r.get("path") == path and r.get("event") == event and r.get("status") == "completed"
                       and isinstance(r.get("created_at"), str) and r["created_at"] <= created for r in head_runs):
                return False
        return status.get("state") != "success" or \
            (run.get("status") == "completed" and run.get("conclusion") == "success")

    def changes_workflow(self, owner: str, repo: str, number: int, pull: dict) -> bool:
        """Rule 3: whether the pull request changes a file under
        .github/workflows/, by its name or its previous name (a rename or a
        move out of the folder changes the workflows too). Each page of the
        files; a page that is not a list of files, or fewer files than the
        pull request counts (GitHub lists 3000 at most), refuses."""
        files, page = [], 1
        while True:
            batch = get(f"/repos/{owner}/{repo}/pulls/{number}/files?per_page=100&page={page}")
            if not isinstance(batch, list) or not all(isinstance(f, dict) for f in batch):
                raise Refused("github")
            files += batch
            if len(batch) < 100:
                break
            page += 1
        count = pull.get("changed_files")
        if not is_int(count) or len(files) < count:
            raise Refused("github")
        for f in files:
            names = [f.get("filename"), f.get("previous_filename")]
            if not isinstance(names[0], str) or not names[0]:
                raise Refused("github")
            if any(isinstance(n, str) and n.lower().startswith(WORKFLOW_DIR) for n in names):
                return True
        return False

    def owner_approved(self, owner: str, repo: str, number: int, head: str,
                       rule: str = "merge-owner-review") -> None:
        """Rule 3, on infra-github, for a repository of the ask list
        (refusal merge-owner-review) and for a pull request that changes a
        workflow file in any repository (refusal merge-workflow-review): the
        newest review of the owner that approves or asks for changes (a
        comment decides nothing) approves, at the head. A push after it
        needs a new review."""
        reviews, page = [], 1
        while True:
            batch = get(f"/repos/{owner}/{repo}/pulls/{number}/reviews?per_page=100&page={page}")
            if not isinstance(batch, list):
                raise Refused("github")
            reviews += batch
            if len(batch) < 100:
                break
            page += 1
        decided = [r for r in reviews if isinstance(r, dict)
                   and str((r.get("user") or {}).get("login", "")).lower() == OWNER.lower()
                   and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")]
        if not decided or decided[-1].get("state") != "APPROVED" or decided[-1].get("commit_id") != head:
            raise Refused(rule)

    def check(self, path: str, body: bytes, partial: str | None) -> None:
        mode = ROUTES.get(path.split("?", 1)[0])
        if mode is None:
            raise Refused("route")
        if partial not in (None, "false"):
            raise Refused("partial")
        if len(body) > MAX_BODY:
            raise Refused("size")
        try:
            message = json.loads(body)
        except ValueError:
            raise Refused("json") from None
        if isinstance(message, list):
            raise Refused("batch")
        if not isinstance(message, dict):
            raise Refused("json")
        if message.get("method") != "tools/call":
            return
        params = message.get("params")
        if not isinstance(params, dict):
            raise Refused("json")
        tool, args = params.get("name"), params.get("arguments") or {}
        if not isinstance(tool, str) or not isinstance(args, dict):
            raise Refused("json")
        if mode == "edit":
            if tool != EDIT_TOOL:
                raise Refused("tool", tool=tool if re.fullmatch(r"[a-z_]{1,64}", tool) else "-")
            try:
                self.edit(message, args)
            except Refused as e:
                raise Refused(e.rule, e.repo, tool) from None
            return
        if tool not in WRITE_TOOLS:
            raise Refused("tool", tool=tool if re.fullmatch(r"[a-z_]{1,64}", tool) else "-")
        try:
            self.write(mode, tool, message, args)
        except Refused as e:
            raise Refused(e.rule, e.repo, tool) from None

    def write(self, mode: str, tool: str, message: dict, args: dict) -> None:
        self.ask_list()
        # Rule 1 reads each text of the whole message, not only the
        # arguments: all but the owner and the repo, which rule 6 holds to
        # the name that GitHub gives (the name of a renamed repository can
        # hold a term; it is never written into content).
        named = {"owner": args.get("owner"), "repo": args.get("repo")}
        texts = self.texts(args)
        self.scan([t for t in self.texts({k: v for k, v in message.items() if k != "params"})]
                  + self.texts({k: v for k, v in message["params"].items() if k != "arguments"})
                  + [(k, v) for k, v in texts if not (k in named and v == named[k])])
        owner, repo = args.get("owner"), args.get("repo")
        if not isinstance(owner, str) or not isinstance(repo, str) or not owner or not repo:
            raise Refused("repository")
        found = repository(owner, repo)
        rid = str(found["id"])
        # Rule 6: the name as GitHub gives it, letter for letter.
        if found.get("full_name") != f"{owner}/{repo}":
            raise Refused("name", rid)
        listed = found["id"] in self.ask_list()
        if mode == "ask" and not listed:
            raise Refused("not-ask-list", rid)
        if tool in FILE_WRITES:
            branch = args.get("branch")
            if isinstance(branch, str) and branch.lower().startswith("refs/heads/"):
                branch = branch[len("refs/heads/"):]
            if not isinstance(branch, str) or not branch.strip() or branch.lower() == str(found.get("default_branch", "")).lower():
                raise Refused("default-branch", rid)
        # Rule 3: a pull request goes into the default branch only. A create
        # names its base; an update may leave the base out, but a base that it
        # gives (even null) is held to the same rule.
        if tool in PR_BASE_TOOLS and (tool == "create_pull_request" or "base" in args) \
                and not on_default_branch(args.get("base"), found):
            raise Refused("pr-base", rid)
        if tool == "create_or_update_file" and args.get("allow_symlink_write") not in (None, False):
            raise Refused("symlink", rid)
        try:
            self.people(tool, args, texts)
        except Refused as e:
            raise Refused(e.rule, rid) from None
        if tool in FILE_WRITES:
            try:
                self.seal_rule(found, self.written(tool, args))
            except Refused as e:
                raise Refused(e.rule, rid) from None
        if tool == "merge_pull_request":
            try:
                # A card of infra-github-ask is the approval of the owner;
                # on infra-github, a repository of the ask list, or a pull
                # request that changes a workflow file in any repository,
                # needs his review (rule 3).
                self.merge(owner, repo, args, found, owner_review=mode == "write" and listed,
                           workflow_review=mode == "write")
            except Refused as e:
                raise Refused(e.rule, rid) from None
        if tool == RERUN_TOOL:
            try:
                self.rerun(owner, repo, args, found)
            except Refused as e:
                raise Refused(e.rule, rid) from None
        if tool == SUB_ISSUE_TOOL:
            try:
                self.sub_issue(owner, repo, args)
            except Refused as e:
                raise Refused(e.rule, rid) from None

    def rerun(self, owner: str, repo: str, args: dict, found: dict) -> None:
        """Rule 7: a rerun of a pull request run, and nothing else."""
        if set(args) != RERUN_ARGS:
            raise Refused("rerun-args")
        if not isinstance(args["method"], str) or args["method"] not in RERUN_METHODS:
            raise Refused("rerun-method")
        number = args["run_id"]
        if isinstance(number, bool) or not isinstance(number, int | float) or int(number) != number or number < 1:
            raise Refused("rerun-run")
        run = get(f"/repos/{owner}/{repo}/actions/runs/{int(number)}")
        if not isinstance(run, dict) or run.get("id") != int(number):
            raise Refused("github")
        branch = run.get("head_branch")
        if run.get("event") != "pull_request" or not isinstance(branch, str) or \
                branch.lower() == str(found.get("default_branch", "")).lower():
            raise Refused("rerun-run")

    def sub_issue(self, owner: str, repo: str, args: dict) -> None:
        """Rule 8: a sub-issue write under a parent issue of the checked
        repository. Never replace_parent, which would take an issue away from
        its parent in any repository the token reaches. An add without it
        links any issue the token reaches: GitHub refuses an add when the
        issue has a parent already, so the accepted residual is that an issue
        with no parent, in any repository the token reaches, can be put under
        an allowed parent. A remove or a reprioritize acts only on the
        sub-issues of the parent, as the guard reads them with its own token;
        a read that fails refuses."""
        method = args.get("method")
        if not isinstance(method, str) or method not in SUB_ISSUE_METHODS:
            raise Refused("sub-issue-method")
        if args.get("replace_parent") is not None and args.get("replace_parent") is not False:
            raise Refused("sub-issue-replace-parent")
        if method == "add":
            return
        number = args.get("issue_number")
        if not is_int(number) or number < 1:
            raise Refused("sub-issue-not-child")
        q = urllib.parse.quote
        children: set[int] = set()
        for page in range(1, SUB_ISSUE_PAGES + 1):
            found = get(f"/repos/{q(owner, safe='')}/{q(repo, safe='')}/issues/{number}/sub_issues"
                        f"?per_page=100&page={page}")
            if not isinstance(found, list) or any(not isinstance(c, dict) or not is_int(c.get("id")) for c in found):
                raise Refused("github")
            children |= {c["id"] for c in found}
            if len(found) < 100:
                break
        else:
            raise Refused("github")
        for key in ("sub_issue_id", "after_id", "before_id"):
            if key != "sub_issue_id" and args.get(key) is None:
                continue
            if not is_int(args.get(key)) or args[key] not in children:
                raise Refused("sub-issue-not-child")

    def edit(self, message: dict, args: dict) -> None:
        """edit_file on the route infra-github-edit. Rule 1 reads each text
        of the call (as write does), then the whole file that results."""
        self.ask_list()
        named = {"owner": args.get("owner"), "repo": args.get("repo")}
        texts = self.texts(args)
        self.scan([t for t in self.texts({k: v for k, v in message.items() if k != "params"})]
                  + self.texts({k: v for k, v in message["params"].items() if k != "arguments"})
                  + [(k, v) for k, v in texts if not (k in named and v == named[k])])
        owner, repo = args.get("owner"), args.get("repo")
        if not isinstance(owner, str) or not isinstance(repo, str) or not owner or not repo:
            raise Refused("repository")
        found = repository(owner, repo)
        rid = str(found["id"])
        if found.get("full_name") != f"{owner}/{repo}":
            raise Refused("name", rid)
        branch, path, sha = args.get("branch"), args.get("path"), args.get("sha")
        if isinstance(branch, str) and branch.lower().startswith("refs/heads/"):
            branch = branch[len("refs/heads/"):]
        if not isinstance(branch, str) or not branch.strip() or branch.lower() == str(found.get("default_branch", "")).lower():
            raise Refused("default-branch", rid)
        if not isinstance(path, str) or not path or path.startswith("/") or \
                any(p in ("", ".", "..") for p in path.split("/")):
            raise Refused("edit-path", rid)
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise Refused("edit-sha", rid)
        try:
            self.people(EDIT_TOOL, args, texts)
        except Refused as e:
            raise Refused(e.rule, rid) from None
        q = urllib.parse.quote
        try:
            current = get(f"/repos/{q(owner, safe='')}/{q(repo, safe='')}/contents/{q(path)}?ref={q(branch, safe='')}")
        except Refused as e:
            raise Refused(e.rule, rid) from None
        if not isinstance(current, dict) or current.get("type") != "file" or current.get("encoding") != "base64":
            raise Refused("edit-file", rid)
        # The file as the agent read it, and as the edit server will read it:
        # the server writes with this SHA as the base, so GitHub refuses its
        # write when the file changed after this read.
        if current.get("sha") != sha:
            raise Refused("edit-sha", rid)
        try:
            raw = base64.b64decode(current.get("content") or "")
            text = raw.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise Refused("edit-file", rid) from None
        if len(raw) > MAX_FILE:
            raise Refused("edit-file", rid)
        try:
            result = apply_edits(text, args.get("edits"))
        except EditError:
            raise Refused("edit", rid) from None
        if result == text or len(result.encode()) > MAX_FILE:
            raise Refused("edit", rid)
        try:
            self.scan([("file", result)])
            self.seal_rule(found, [(path, result)])
        except Refused as e:
            raise Refused(e.rule, rid) from None


    # --- The seal record.

    def seal(self, raw: bytes) -> dict:
        """A call of the seal endpoint: check it, then store its digests. Any
        fault refuses. The same request ID with the same body gets the same
        answer, accepted or refused."""
        request_id, body = seal_request_id(raw), hashlib.sha256(raw).hexdigest()
        if request_id is None:
            read_seal(raw)
            raise SealRefused(403, "bad-request", "schema")
        if self.seals.known(request_id, body):
            return read_seal(raw)
        try:
            call = self.seal_check(raw)
            self.seals.accept(request_id, body, call)
        except SealRefused as e:
            refusal = e
        except Refused as e:
            refusal = SealRefused(403, "unavailable", e.rule)
        except Exception:  # noqa: BLE001 - any fault refuses
            refusal = SealRefused(403, "unavailable", "fault")
        else:
            return call
        self.seals.refuse(request_id, body, refusal)
        raise refusal

    def seal_check(self, raw: bytes) -> dict:
        """The call against the target list and the files of the default
        branch (contract C8)."""
        start = time.monotonic()
        call = read_seal(raw)
        owner, _, repo = SEAL_REPOSITORY.partition("/")
        found = repository(owner, repo)
        q = urllib.parse.quote
        base = f"/repos/{q(owner, safe='')}/{q(repo, safe='')}"
        # The list and the paths at one commit of the default branch.
        commit = self.main_commit(owner, repo, found)
        blob = self.blobs_at(owner, repo, commit, [SEAL_TARGETS])[SEAL_TARGETS]
        if not blob:
            raise SealRefused(403, "unavailable", "target-list")
        answer = get(f"{base}/git/blobs/{blob}")
        try:
            if not isinstance(answer, dict) or answer.get("encoding") != "base64":
                raise ValueError("blob")
            targets = read_targets(base64.b64decode(answer.get("content") or "").decode("utf-8"))
        except (ValueError, RecursionError):
            raise SealRefused(403, "unavailable", "target-list") from None
        target = targets.get(call["target"])
        if target is None:
            raise SealRefused(403, "unknown-target")
        paths = {f["path"] for f in call["files"]}
        if not paths <= target.paths:
            raise SealRefused(403, "path-not-a-copy")
        if paths != target.paths:
            raise SealRefused(403, "copies-incomplete")
        if (target.domain != "infra" or target.card or call["action"] == "create") and call["card_id"] is None:
            raise SealRefused(403, "approval-missing")
        there = self.blobs_at(owner, repo, commit, sorted(paths))
        if call["action"] == "create":
            if any(b is not None for b in there.values()):
                raise SealRefused(403, "path-on-main")
        elif not all(there.values()):
            raise SealRefused(403, "path-not-on-main")
        if time.monotonic() - start > SEAL_DEADLINE:
            raise SealRefused(403, "unavailable", "deadline")
        return call

    def seal_rule(self, found: dict, files: list[tuple[object, object]]) -> None:
        """Rule 9: each sealed file of a write to the repository of the target
        list has the digest of a recent seal, and all of them of one request
        ID. The digest is the sha256 of the bytes that the write makes."""
        if not self.seal_on:
            return
        sealed = [(path, text) for path, text in files if is_sealed(path)]
        if not sealed:
            return
        if self.seal_ids is None:
            raise Refused("seal-unresolved")
        if found["id"] not in self.seal_ids:
            return
        digests: dict[str, str] = {}
        for path, text in sealed:
            if not isinstance(path, str) or not isinstance(text, str) or path in digests:
                raise Refused("seal-digest")
            try:
                digests[path] = hashlib.sha256(text.encode("utf-8")).hexdigest()
            except UnicodeEncodeError:
                raise Refused("seal-digest") from None
        if not self.seals.cover(digests):
            raise Refused("seal-digest")

    @staticmethod
    def written(tool: str, args: dict) -> list[tuple[object, object]]:
        """The path and the text of each file of a file write."""
        if tool == "create_or_update_file":
            return [(args.get("path"), args.get("content"))]
        files = args.get("files")
        if not isinstance(files, list):
            return [(None, None)]
        return [(f.get("path"), f.get("content")) if isinstance(f, dict) else (None, None) for f in files]


def log(line: str) -> None:
    print(f"write-guard {line}", flush=True)


def handler(guard: Guard):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def answer(self, code: int) -> None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            if self.path == "/healthz":
                return self.answer(200)
            # No tool call is in a GET.
            return self.answer(200 if self.path.split("?", 1)[0] in ROUTES else 403)

        def do_DELETE(self):
            self.answer(200 if self.path.split("?", 1)[0] in ROUTES else 403)

        def body(self) -> bytes | None:
            if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                out = b""
                while True:
                    line = self.rfile.readline(64)
                    try:
                        n = int(line.split(b";", 1)[0].strip(), 16)
                    except ValueError:
                        return None
                    if n == 0:
                        self.rfile.readline(64)
                        return out
                    if len(out) + n > MAX_BODY:
                        return None
                    out += self.rfile.read(n)
                    self.rfile.readline(64)
            try:
                n = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                return None
            if not 0 <= n <= MAX_BODY:
                return None
            return self.rfile.read(n)

        def do_POST(self):
            body = self.body()
            if body is None:
                log("result=refused rule=size")
                self.close_connection = True
                return self.answer(403)
            try:
                guard.check(self.path, body, self.headers.get("x-envoy-auth-partial-body"))
            except Refused as e:
                log(f"result=refused tool={e.tool} repository={e.repo} rule={e.rule}")
                return self.answer(403)
            except Exception:  # noqa: BLE001 - any fault refuses
                log("result=refused rule=fault")
                return self.answer(403)
            return self.answer(200)

    return H


def seal_handler(guard: Guard):
    """The endpoint of the seal plugin, on a port of its own: POST /seal."""
    class S(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 10

        def log_message(self, *a):
            pass

        def answer(self, code: int, result: str, request_id: str | None = None, reason: str | None = None) -> None:
            out = {"request_id": request_id, "result": result}
            if reason is not None:
                out["reason"] = reason
            body = json.dumps(out).encode()
            self.close_connection = True
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def refuse(self, code: int, reason: str, detail: str, request_id: str | None = None) -> None:
            log(f"result=refused step=seal status={code} reason={reason} detail={detail} request={request_id or '-'}")
            self.answer(code, "refused", request_id, reason)

        def do_GET(self):
            self.refuse(405, "method", "method")

        do_PUT = do_DELETE = do_PATCH = do_GET

        def body(self) -> bytes:
            if self.headers.get_all("Transfer-Encoding"):
                raise SealRefused(403, "bad-request", "length")
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,9}", lengths[0]):
                raise SealRefused(403, "bad-request", "length")
            if int(lengths[0]) > SEAL_MAX_BODY:
                raise SealRefused(403, "bad-request", "size")
            if (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower() != "application/json":
                raise SealRefused(403, "bad-request", "content-type")
            raw = self.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]):
                raise SealRefused(403, "bad-request", "length")
            return raw

        def do_POST(self):
            request_id = None
            try:
                if self.path != "/seal":
                    raise SealRefused(404, "route")
                # The bearer first: with none, the guard reads no body.
                seal_bearer(self.headers.get_all("Authorization"))
                raw = self.body()
                # The plugin takes a reason only with the ID of its request.
                request_id = seal_request_id(raw)
                call = guard.seal(raw)
            except SealRefused as e:
                return self.refuse(e.status, e.reason, e.detail, request_id)
            except Exception:  # noqa: BLE001 - any fault refuses
                return self.refuse(403, "unavailable", "fault", request_id)
            files = ",".join(f"{f['path']}:{f['sha256']}" for f in call["files"])
            log(f"result=ok step=seal request={call['request_id']} action={call['action']} target={call['target']} "
                f"card={call['card_id'] or 'none'} files={files}")
            self.answer(200, "accepted", call["request_id"])

    return S


def seal_read_handler(guard: Guard):
    """The read of the records, on a port of its own: GET /seals, and no
    write. The answer holds digests, never a part of a file."""
    class R(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 10

        def log_message(self, *a):
            pass

        def answer(self, code: int, out: dict) -> None:
            body = json.dumps(out, separators=(",", ":")).encode()
            self.close_connection = True
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def refuse(self, code: int, reason: str, detail: str) -> None:
            log(f"result=refused step=seal-read status={code} reason={reason} detail={detail}")
            self.answer(code, {"result": "refused", "reason": reason})

        def do_POST(self):
            self.refuse(405, "method", "method")

        do_PUT = do_DELETE = do_PATCH = do_POST

        def do_GET(self):
            try:
                if self.path != "/seals":
                    raise SealRefused(404, "route")
                seal_read_bearer(self.headers.get_all("Authorization"))
                records = guard.seals.listing()
            except SealRefused as e:
                return self.refuse(e.status, e.reason, e.detail)
            except Exception:  # noqa: BLE001 - any fault refuses
                return self.refuse(503, "unavailable", "fault")
            log(f"result=ok step=seal-read records={len(records)}")
            self.answer(200, {"version": 1, "records": records})

    return R


def main() -> int:
    try:
        guard = Guard()
    except (OSError, ValueError):
        log("result=failed step=config")
        return 1
    threading.Thread(target=guard.resolve_each, args=(RESOLVE_SECONDS,), daemon=True).start()
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), handler(guard))
    if guard.seal_on:
        seal = http.server.ThreadingHTTPServer(("0.0.0.0", SEAL_PORT), seal_handler(guard))
        threading.Thread(target=seal.serve_forever, daemon=True).start()
        log(f"result=ok step=seal listening={SEAL_PORT}")
    if SEAL_READ == "on":
        reader = http.server.ThreadingHTTPServer(("0.0.0.0", SEAL_READ_PORT), seal_read_handler(guard))
        threading.Thread(target=reader.serve_forever, daemon=True).start()
        log(f"result=ok step=seal-read listening={SEAL_READ_PORT}")
    if guard.seals.path:
        # As process 1 the guard ignores SIGTERM. With a store it stops at
        # once, before the next guard reads the file.
        signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    log(f"result=ok listening={PORT} ask={len(guard.ask_names)} gate={len(guard.gate_names)}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
