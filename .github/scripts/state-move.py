#!/usr/bin/env python3
"""The state move of effort 0018 in tnwks-coe (.github/workflows/state-move.yaml).

    state-move.py validate
    state-move.py select --event push --before SHA --after SHA --github-output FILE
    state-move.py select --event workflow_run --head-sha SHA --github-output FILE
    state-move.py plan-check --plan PLAN_JSON --allow create[,import] [--only ADDRESS ...]
    state-move.py plan-check --plan PLAN_JSON --step ID --part remote|local|policy
    state-move.py handoff-check --entries ID[,ID] --repo OWNER/REPO --run-id N --job NAME --key-modified TIME --outputs FILE
    state-move.py handoff-write --entries ID[,ID] --outputs FILE
    state-move.py record --entry ID --run-url URL [--version-id ID --sha256 HEX]
    state-move.py record-handoffs --entries ID[,ID] --run-url URL

.github/ci/state-move.toml holds the roots that move out of HCP Terraform and
the steps that agents add to it, one per pull request. A step runs once: on
the push to main that adds it, or for a handoff, on the Deploy run of that
push (docs/operations/ci.md, "The state move"). select tells the workflow
which step a run takes; plan-check is the gate of the step 0 applies;
handoff-check and handoff-write move a new output of a root into the SOPS
file of its consumer; record writes what a step did into the 2 TOML files,
for the handoff branch.

Prints names, IDs, addresses and pass or stop, never a value of a state, an
output or a SOPS file, and never the error text of sops or of an API.
Stdlib only. Exit 0: done or nothing to do. 1: a check stopped the step.
2: bad input or a failed call.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG = ".github/ci/state-move.toml"
DOMAINS = ".github/ci/domains.toml"
KINDS = ("step0", "step0-cleanup", "move", "handoff", "cleanup")
FIELDS = {
    "move": {"root"},
    "step0": {"root", "remote_root", "temporary_role", "remote_addresses", "policy_address", "remote_updates"},
    "step0-cleanup": {"root", "remote_root", "temporary_role", "remote_addresses"},
    "handoff": {"root", "set", "unset"},
    "cleanup": set(),
}
EVIDENCE = ("local-ci", "remote-ci", "remote-hand")
AFTER = ("local", "state-admin")
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
ROOT_RE = re.compile(r"[a-z0-9][a-z0-9_-]*(/[a-z0-9][a-z0-9_-]*)*")
ROLE_RE = re.compile(r"[A-Za-z0-9+=,.@_-]{1,64}")
WORKSPACE_RE = re.compile(r"[A-Za-z0-9_-]{1,90}")
OUTPUT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
SOPS_KEY_RE = re.compile(r'(\["[^"\\\[\]]+"\]|\[[0-9]+\])+')
ADDRESS_RE = re.compile(r"[A-Za-z_][^\s]*")
SOPS_FILE_RE = re.compile(r"[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*\.sops\.yaml")
VERSION_RE = re.compile(r"sv-[A-Za-z0-9]+")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
RUN_URL_RE = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/runs/[0-9]+(/attempts/[0-9]+)?")
HANDOFF_RUNNER = "tnwks-ops-runner"
CLEANUP_RUNNER = "ubuntu-26.04"


class Stop(Exception):
    """A check failed: the step stops (exit 1)."""


class Bad(Exception):
    """Bad input or a failed call (exit 2)."""


def log(message: str) -> None:
    print(message, flush=True)


def parse_time(text: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("no time zone")
    return t


# --- The 2 files -------------------------------------------------------------

def members(domains: dict) -> dict[str, dict]:
    """root -> its member of [groups.terraform] in domains.toml: the fields
    but paths, plus name (as bin/ci-changes gives a matrix)."""
    out = {}
    for name, spec in ((domains.get("groups") or {}).get("terraform") or {}).items():
        member = {k: v for k, v in spec.items() if k != "paths"}
        member["name"] = name
        out[spec.get("root", "")] = member
    return out


def steps(cfg: dict) -> list[dict]:
    return list(cfg.get("step") or [])


def find(cfg: dict, entry: str) -> dict:
    for s in steps(cfg):
        if s.get("id") == entry:
            return s
    raise Bad(f"no step {entry} in {CONFIG}")


def validate(cfg: dict) -> list[str]:
    """The errors of state-move.toml, as messages with names only."""
    errors: list[str] = []
    for key in ("organization", "baseline_before", "bucket"):
        if not isinstance(cfg.get(key), str) or not cfg.get(key):
            errors.append(f"{key}: missing")
    try:
        parse_time(cfg.get("baseline_before", ""))
    except (ValueError, TypeError):
        errors.append("baseline_before: not an ISO 8601 time with a zone")
    others = cfg.get("other_workspaces", [])
    if not isinstance(others, list) or not all(isinstance(w, str) and WORKSPACE_RE.fullmatch(w) for w in others):
        errors.append("other_workspaces: not a list of workspace names")
    roots = cfg.get("roots") or {}
    for root, r in roots.items():
        if not ROOT_RE.fullmatch(root):
            errors.append(f"roots.{root}: not a root path")
        if not isinstance(r.get("workspace"), str) or not WORKSPACE_RE.fullmatch(r["workspace"]):
            errors.append(f"roots.{root}: workspace")
        if r.get("evidence") not in EVIDENCE:
            errors.append(f"roots.{root}: evidence is one of {', '.join(EVIDENCE)}")
        if r.get("after", "local") not in AFTER:
            errors.append(f"roots.{root}: after is one of {', '.join(AFTER)}")
        if "evidence_job" in r and not isinstance(r["evidence_job"], str):
            errors.append(f"roots.{root}: evidence_job")
        if "version_id" in r and not VERSION_RE.fullmatch(str(r["version_id"])):
            errors.append(f"roots.{root}: version_id")
        if "sha256" in r and not SHA256_RE.fullmatch(str(r["sha256"])):
            errors.append(f"roots.{root}: sha256")
        if "baseline_before" in r:
            try:
                if parse_time(r["baseline_before"]) < parse_time(cfg.get("baseline_before", "")):
                    errors.append(f"roots.{root}: baseline_before is before the top-level one")
            except (ValueError, TypeError):
                errors.append(f"roots.{root}: baseline_before is not an ISO 8601 time with a zone")
        extra = set(r) - {"workspace", "evidence", "after", "evidence_job", "version_id", "sha256", "baseline_before"}
        if extra:
            errors.append(f"roots.{root}: unknown keys {', '.join(sorted(extra))}")
    ids: set[str] = set()
    for i, s in enumerate(steps(cfg)):
        sid = s.get("id")
        if not isinstance(sid, str) or not ID_RE.fullmatch(sid):
            errors.append(f"step {i + 1}: id")
            continue
        where = f"step {sid}"
        if sid in ids:
            errors.append(f"{where}: the id is not unique")
        ids.add(sid)
        kind = s.get("kind")
        if kind not in KINDS:
            errors.append(f"{where}: kind is one of {', '.join(KINDS)}")
            continue
        extra = set(s) - {"id", "kind", "done"} - FIELDS[kind]
        if extra:
            errors.append(f"{where}: unknown keys {', '.join(sorted(extra))}")
        if "done" in s and not (isinstance(s["done"], str) and RUN_URL_RE.fullmatch(s["done"])):
            errors.append(f"{where}: done is the URL of a run")
        if kind != "cleanup" and not (isinstance(s.get("root"), str) and ROOT_RE.fullmatch(s["root"])):
            errors.append(f"{where}: root")
        if kind == "move" and s.get("root") not in roots:
            errors.append(f"{where}: root is not in [roots]")
        if kind in ("step0", "step0-cleanup"):
            if s.get("remote_root") not in roots:
                errors.append(f"{where}: remote_root is not in [roots]")
            if not ROLE_RE.fullmatch(str(s.get("temporary_role", ""))):
                errors.append(f"{where}: temporary_role")
            addrs = s.get("remote_addresses")
            if not isinstance(addrs, list) or not addrs or not all(isinstance(a, str) and ADDRESS_RE.fullmatch(a) for a in addrs):
                errors.append(f"{where}: remote_addresses")
            ups = s.get("remote_updates", [])
            if not isinstance(ups, list) or not all(isinstance(a, str) and ADDRESS_RE.fullmatch(a) for a in ups):
                errors.append(f"{where}: remote_updates")
        if kind == "step0" and not ADDRESS_RE.fullmatch(str(s.get("policy_address", ""))):
            errors.append(f"{where}: policy_address")
        if kind == "handoff":
            sets, unsets = s.get("set") or [], s.get("unset") or []
            if not sets and not unsets:
                errors.append(f"{where}: no set and no unset")
            for n, x in enumerate(sets, 1):
                if set(x) != {"output", "file", "key"}:
                    errors.append(f"{where}: set {n} needs output, file and key only")
                    continue
                if not OUTPUT_RE.fullmatch(str(x["output"])):
                    errors.append(f"{where}: set {n}: output")
            for n, x in enumerate(sets + unsets, 1):
                if not isinstance(x.get("file"), str) or not SOPS_FILE_RE.fullmatch(x["file"]) or ".." in x["file"].split("/"):
                    errors.append(f"{where}: {n}: file is a .sops.yaml path in the repository")
                if not isinstance(x.get("key"), str) or not SOPS_KEY_RE.fullmatch(x["key"]):
                    errors.append(f'{where}: {n}: key is a sops path such as ["a"]["b"]')
            for x in unsets:
                if set(x) != {"file", "key"}:
                    errors.append(f"{where}: an unset needs file and key only")
    return errors


def load(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise Bad(f"{path.name}: {type(e).__name__}") from None


def git(*args: str, cwd: Path = REPO, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise Bad(f"git {args[0]} failed (exit {r.returncode})")
    return r


def load_at(sha: str, path: str, cwd: Path = REPO) -> dict:
    """The TOML file at a commit; {} if the commit has no such file. A
    commit of all zeros (no before) has none."""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise Bad("not a commit SHA")
    if set(sha) == {"0"}:
        return {}
    r = git("show", f"{sha}:{path}", cwd=cwd, check=False)
    if r.returncode != 0:
        if git("cat-file", "-e", f"{sha}^{{commit}}", cwd=cwd, check=False).returncode != 0:
            raise Bad(f"commit {sha} is not in the clone")
        return {}
    try:
        return tomllib.loads(r.stdout)
    except tomllib.TOMLDecodeError:
        raise Bad(f"{path} at {sha[:12]} is not TOML") from None


# --- select ------------------------------------------------------------------

def apply_job(member: dict) -> str:
    return f"terraform / Apply {member.get('title', member['name'])}"


def all_workspaces(cfg: dict, but: str = "") -> list[str]:
    return [r["workspace"] for root, r in sorted((cfg.get("roots") or {}).items()) if root != but]


def root_baseline(cfg: dict, root: str) -> str:
    """The baseline time of a root: its own baseline_before, set later than
    the top-level one when a gated run of the state move itself wrote a
    version of its workspace (step 0), or the top-level one."""
    return ((cfg.get("roots") or {}).get(root) or {}).get("baseline_before") or cfg["baseline_before"]


def plan_for(s: dict, cfg: dict, mem: dict) -> dict:
    """The outputs of select for one new step (not a handoff)."""
    kind, roots = s["kind"], cfg.get("roots") or {}
    base = {"org": cfg["organization"], "baseline_before": cfg["baseline_before"],
            "bucket": cfg["bucket"], "step": kind, "entry": s["id"]}
    if kind == "cleanup":
        left = [root for root, r in sorted(roots.items()) if "version_id" not in r]
        if left:
            raise Stop(f"cleanup: these roots have not moved: {', '.join(left)}")
        m = {**base, "name": "cleanup", "root": "", "lock": "state-move-cleanup", "runner": CLEANUP_RUNNER,
             "delete_workspaces": "\n".join(all_workspaces(cfg)), "admin_env": False}
        return outputs("cleanup", m, "prod")
    root = s["root"]
    member = mem.get(root)
    if member is None:
        raise Stop(f"{kind}: {root} has no member in [groups.terraform] of {DOMAINS}")
    # step0-cleanup runs after step 0, whose handoff sets its root to state-admin.
    want = "state-admin" if kind == "step0-cleanup" else "move"
    if member.get("backend") != want:
        raise Stop(f'{kind}: {root} has backend = "{member.get("backend")}", not "{want}"')
    m = {**member, **base, "key": f"{root}/terraform.tfstate"}
    if kind == "move":
        r = roots[root]
        if "version_id" in r:
            raise Stop(f"move: {root} has moved already")
        after = r.get("after", "local")
        m.update(workspace=r["workspace"], evidence=r["evidence"], baseline_before=root_baseline(cfg, root),
                 evidence_job=r.get("evidence_job") or apply_job(member), after=after,
                 admin_env=after == "state-admin")
        return outputs("move", m, "admin" if after == "state-admin" else "prod")
    remote = s["remote_root"]
    rr = roots[remote]
    if "version_id" in rr:
        raise Stop(f"{kind}: {remote} has moved already, so its workspace no longer holds the temporary role")
    m.update(remote_root=remote, remote_workspace=rr["workspace"], remote_evidence=rr["evidence"],
             baseline_before=root_baseline(cfg, remote),
             remote_evidence_job=rr.get("evidence_job") or (apply_job(mem[remote]) if remote in mem else ""),
             remote_addresses="\n".join(s["remote_addresses"]), temporary_role=s["temporary_role"],
             admin_env=True)
    if kind == "step0":
        m.update(remote_action="create", policy_address=s["policy_address"],
                 lock_workspaces="\n".join(all_workspaces(cfg, but=remote) + list(cfg.get("other_workspaces") or [])))
    else:
        m.update(remote_action="delete", lock_workspaces=rr["workspace"])
    return outputs(kind, m, "prod")


def outputs(step: str, matrix: dict | None = None, write: str = "", handoffs: list[str] | None = None) -> dict:
    matrix = matrix or {}
    root = matrix.get("root", "")
    return {"step": step, "entry": matrix.get("entry", ""), "root": root,
            "runner": matrix.get("runner", ""), "write": write,
            "slug": root.replace("/", "-") or step,
            "handoffs": json.dumps(handoffs or []),
            "matrix": json.dumps([matrix] if matrix else [])}


def new_steps(before: dict, after: dict) -> list[dict]:
    old = {s.get("id") for s in steps(before)}
    return [s for s in steps(after) if s.get("id") not in old and "done" not in s]


def select_push(before: dict, after: dict, domains: dict, changed_roots: list[str]) -> dict:
    """A push to main: the one new step it adds, else the admin-apply of the
    one state-admin root it changes, else nothing."""
    errors = validate(after)
    if errors:
        raise Bad(f"{CONFIG}: " + "; ".join(errors))
    mem = members(domains)
    new = new_steps(before, after)
    plain = [s for s in new if s["kind"] != "handoff"]
    admin = sorted({r for r in changed_roots if (mem.get(r) or {}).get("backend") == "state-admin"})
    if len(plain) > 1:
        raise Stop(f"one new step per push, not {len(plain)}: {', '.join(s['id'] for s in plain)}")
    if plain and admin:
        raise Stop(f"a new step ({plain[0]['id']}) and a change of a state-admin root ({', '.join(admin)}) in one push")
    if plain:
        return plan_for(plain[0], after, mem)
    if len(admin) > 1:
        raise Stop(f"one state-admin root per push, not {', '.join(admin)}")
    if admin:
        root = admin[0]
        member = mem[root]
        m = {**member, "org": after["organization"], "bucket": after["bucket"], "step": "admin-apply",
             "entry": "", "key": f"{root}/terraform.tfstate", "admin_env": True, "apply_job": "Write admin"}
        return outputs("admin-apply", m, "admin", [s["id"] for s in new if s["kind"] == "handoff" and s["root"] == root])
    return outputs("none")


def rotation_commit(entry: str, cwd: Path = REPO) -> str | None:
    """The first commit on the checked out branch whose state-move.toml has
    the entry: the commit that added it."""
    for sha in git("log", "--format=%H", "--reverse", "--", CONFIG, cwd=cwd).stdout.split():
        if any(s.get("id") == entry for s in steps(load_at(sha, CONFIG, cwd))):
            return sha
    return None


def is_ancestor(a: str, b: str, cwd: Path = REPO) -> bool:
    r = git("merge-base", "--is-ancestor", a, b, cwd=cwd, check=False)
    if r.returncode not in (0, 1):
        raise Bad("git merge-base failed")
    return r.returncode == 0


def select_workflow_run(cfg: dict, domains: dict, head_sha: str, commit_of=rotation_commit,
                        ancestor=is_ancestor) -> dict:
    """A Deploy run on main that passed: the pending handoffs of one root
    with backend local whose rotation commit is the head of that run or an
    earlier commit."""
    errors = validate(cfg)
    if errors:
        raise Bad(f"{CONFIG}: " + "; ".join(errors))
    mem = members(domains)
    due = []
    for s in steps(cfg):
        if s["kind"] != "handoff" or "done" in s or (mem.get(s["root"]) or {}).get("backend") != "local":
            continue
        c = commit_of(s["id"])
        if c and ancestor(c, head_sha):
            due.append(s)
    if not due:
        return outputs("none")
    roots = sorted({s["root"] for s in due})
    if len(roots) > 1:
        raise Stop(f"handoffs of more than one root are due: {', '.join(roots)}")
    member = mem[roots[0]]
    m = {**member, "org": cfg["organization"], "bucket": cfg["bucket"], "step": "handoff", "entry": "",
         "key": f"{roots[0]}/terraform.tfstate", "admin_env": False, "apply_job": apply_job(member)}
    return outputs("handoff", m, "", [s["id"] for s in due])


def changed_roots(before: str, after: str, cwd: Path = REPO) -> list[str]:
    """The roots of [groups.terraform] that bin/ci-changes finds in the push
    (always paths left out: a CI change applies nothing)."""
    r = subprocess.run([sys.executable, "-I", str(cwd / "bin/ci-changes"), "--base", before, "--head", after,
                        "--ignore-always"], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise Bad(f"bin/ci-changes failed (exit {r.returncode})")
    return parse_changes(r.stdout)


def parse_changes(text: str) -> list[str]:
    for line in text.splitlines():
        if line.startswith("terraform="):
            return [m["root"] for m in json.loads(line.split("=", 1)[1])]
    raise Bad("bin/ci-changes gave no terraform group")


# --- plan-check --------------------------------------------------------------

def address_match(address: str, pattern: str) -> bool:
    """* matches any run of characters; each other character, brackets and
    quotes included, matches itself (an address has brackets)."""
    return re.fullmatch(".*".join(re.escape(part) for part in pattern.split("*")), address) is not None


def plan_check(plan: dict, allow: set[str], only: list[str], updates=()) -> list[str]:
    """The changes of the plan that are not one of the allowed kinds (create,
    update, delete, replace, import, move) at an address of --only. Reads and
    no-ops pass, and so does a plain update at an address of updates. A kind
    is never a value."""
    bad = []
    for rc in plan.get("resource_changes") or []:
        if rc.get("mode") == "data":
            continue
        change = rc.get("change") or {}
        actions = change.get("actions") or []
        kinds = set()
        if change.get("importing") is not None:
            kinds.add("import")
        if rc.get("previous_address") not in (None, rc.get("address")):
            kinds.add("move")
        if actions not in (["no-op"], ["read"]):
            kinds.add({("create",): "create", ("update",): "update", ("delete",): "delete"}.get(tuple(actions), "replace"))
        if not kinds:
            continue
        addr = rc.get("address", "")
        if kinds == {"update"} and any(address_match(addr, g) for g in updates):
            continue
        if not kinds <= allow or (only and not any(address_match(addr, g) for g in only)):
            names = changed_attributes(change) if kinds & {"update", "replace"} else []
            note = f" (attributes: {', '.join(names)})" if names else ""
            bad.append(f"{'+'.join(sorted(kinds))} {addr}{note}")
    return bad


def _any_true(v) -> bool:
    if isinstance(v, dict):
        return any(_any_true(x) for x in v.values())
    if isinstance(v, list):
        return any(_any_true(x) for x in v)
    return v is True


def changed_attributes(change: dict) -> list[str]:
    """The names of the top-level attributes that a change sets to another
    value or to one known only after the apply. Names only, never a value."""
    before, after = change.get("before"), change.get("after")
    unknown = change.get("after_unknown")
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    unknown = unknown if isinstance(unknown, dict) else {}
    keys = set(before) | set(after) | set(unknown)
    return sorted(k for k in keys if before.get(k) != after.get(k) or _any_true(unknown.get(k)))


def step_rule(s: dict, part: str) -> tuple[set[str], list[str]]:
    """The gate of a part of step 0 (Design Doc 4.1.13): remote, the run of
    the remote root, passes only the creates (step0) or the deletes
    (step0-cleanup) of remote_addresses; local, the first apply on local
    state, only creates and imports; policy, only the create of
    policy_address."""
    if s.get("kind") not in ("step0", "step0-cleanup"):
        raise Bad(f"step {s.get('id')} is not a step 0")
    if part == "remote":
        return {"create" if s["kind"] == "step0" else "delete"}, list(s["remote_addresses"])
    if s["kind"] != "step0":
        raise Bad(f"{part} is a part of step0 only")
    if part == "local":
        return {"create", "import"}, []
    if part == "policy":
        return {"create"}, [s["policy_address"]]
    raise Bad("--part is remote, local or policy")


def step_updates(s: dict, part: str) -> list[str]:
    """The addresses where the remote run of step0 may also plan an update
    (remote_updates): changes the remote root has waiting that step 0 does
    not make, each named in the step. Replaces and deletes still fail."""
    if part == "remote" and s.get("kind") == "step0":
        return list(s.get("remote_updates") or [])
    return []


SAFE_NAME_RE = re.compile(r"[A-Za-z0-9_.:/*-]{1,128}")


def _name(k) -> str:
    """A key or an IAM name as it may be printed: never one that holds an
    account number, an ARN or an address."""
    k = str(k)
    if not SAFE_NAME_RE.fullmatch(k) or re.search(r"[0-9]{6,}|arn:|@", k):
        return "<name>"
    return k


def _join(path: str, k) -> str:
    return f"{path}.{_name(k)}" if path else _name(k)


def _diff_paths(b, a, path: str, out: list, depth: int = 0) -> None:
    if b == a:
        return
    if depth < 8 and isinstance(b, dict) and isinstance(a, dict):
        for k in sorted(set(b) | set(a), key=str):
            _diff_paths(b.get(k), a.get(k), _join(path, k), out, depth + 1)
    elif depth < 8 and isinstance(b, list) and isinstance(a, list) and len(b) == len(a):
        for i, (x, y) in enumerate(zip(b, a)):
            _diff_paths(x, y, f"{path}[{i}]", out, depth + 1)
    else:
        out.append(path or "(all)")


def _marked(m, path: str, out: set, depth: int = 0) -> None:
    if m is True:
        out.add(path or "(all)")
    elif depth < 8 and isinstance(m, dict):
        for k, v in m.items():
            _marked(v, _join(path, k), out, depth + 1)
    elif depth < 8 and isinstance(m, list):
        for i, v in enumerate(m):
            _marked(v, f"{path}[{i}]", out, depth + 1)


def _policy(text):
    """The shape of an IAM policy document: statements, actions (with
    effect), condition operator and key with the count of values, principal
    type with the count of principals. Never a value of a condition or a
    principal."""
    if not isinstance(text, str):
        return None
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    if not isinstance(doc, dict) or "Statement" not in doc:
        return None
    st = doc["Statement"] if isinstance(doc["Statement"], list) else [doc["Statement"]]
    actions, conds, princ = set(), {}, {}
    for s in st:
        if not isinstance(s, dict):
            continue
        for key in ("Action", "NotAction"):
            v = s.get(key)
            for x in v if isinstance(v, list) else [v] if v else []:
                actions.add(f"{_name(s.get('Effect', '?'))} {'not ' if key == 'NotAction' else ''}{_name(x)}")
        cond = s.get("Condition") if isinstance(s.get("Condition"), dict) else {}
        for op, kv in cond.items():
            for k, vals in (kv.items() if isinstance(kv, dict) else []):
                n = len(vals) if isinstance(vals, list) else 1
                ck = f"{_name(op)} {_name(k)}"
                conds[ck] = conds.get(ck, 0) + n
        p = s.get("Principal")
        for typ, vals in (p.items() if isinstance(p, dict) else ([("*", p)] if p else [])):
            n = len(vals) if isinstance(vals, list) else 1
            princ[_name(typ)] = princ.get(_name(typ), 0) + n
    return {"statements": len(st), "actions": actions, "conditions": conds, "principals": princ}


def _policy_diff(b, a):
    pb, pa = _policy(b), _policy(a)
    if pb is None or pa is None:
        return None
    out = []
    if pb["statements"] != pa["statements"]:
        out.append(f"statements {pb['statements']} -> {pa['statements']}")
    added, removed = sorted(pa["actions"] - pb["actions"]), sorted(pb["actions"] - pa["actions"])
    if added:
        out.append("actions added: " + ", ".join(added))
    if removed:
        out.append("actions removed: " + ", ".join(removed))
    for what, key in (("condition", "conditions"), ("principal", "principals")):
        for k in sorted(set(pb[key]) | set(pa[key])):
            x, y = pb[key].get(k, 0), pa[key].get(k, 0)
            if x != y:
                out.append(f"{what} {k}: {x} -> {y} values")
    return ", ".join(out) or "same statements, actions, condition keys and counts; values differ"


def change_detail(change: dict) -> str:
    """What an update or a replace changes, by name: the paths of changed
    values, unknown values and changed sensitivity, and the shape of a
    changed policy document. Never a value."""
    before = change.get("before") if isinstance(change.get("before"), dict) else {}
    after = change.get("after") if isinstance(change.get("after"), dict) else {}
    paths = []
    _diff_paths(before, after, "", paths)
    unknown, sens_b, sens_a = set(), set(), set()
    _marked(change.get("after_unknown"), "", unknown)
    _marked(change.get("before_sensitive"), "", sens_b)
    _marked(change.get("after_sensitive"), "", sens_a)
    parts = []
    if paths:
        parts.append("values: " + ", ".join(paths[:20]) + (" and more" if len(paths) > 20 else ""))
    if unknown:
        parts.append("known after apply: " + ", ".join(sorted(unknown)[:20]))
    if sens_a - sens_b:
        parts.append("now sensitive: " + ", ".join(sorted(sens_a - sens_b)[:20]))
    if sens_b - sens_a:
        parts.append("no longer sensitive: " + ", ".join(sorted(sens_b - sens_a)[:20]))
    for k in sorted(set(before) & set(after), key=str):
        if before[k] != after[k]:
            d = _policy_diff(before[k], after[k])
            if d:
                parts.append(f"{_name(k)} policy: {d}")
    rp = change.get("replace_paths") or []
    if rp:
        parts.append("forces replacement: " + ", ".join(
            ".".join(f"[{p}]" if isinstance(p, int) else _name(p) for p in path) for path in rp if isinstance(path, list)))
    return "; ".join(parts) or "no change of value, sensitivity or known values in the plan"


def update_details(plan: dict) -> list[str]:
    """One line for each update or replace of the plan (change_detail)."""
    out = []
    for rc in plan.get("resource_changes") or []:
        if rc.get("mode") == "data":
            continue
        actions = (rc.get("change") or {}).get("actions") or []
        if "update" in actions or ("create" in actions and "delete" in actions):
            out.append(f"change detail: {rc.get('address', '')}: {change_detail(rc.get('change') or {})}")
    return out


# --- handoff -----------------------------------------------------------------

def handoff_entries(cfg: dict, ids: list[str]) -> list[dict]:
    out = []
    for i in ids:
        s = find(cfg, i)
        if s["kind"] != "handoff":
            raise Bad(f"step {i} is not a handoff")
        if "done" in s:
            raise Stop(f"handoff {i} is done already")
        out.append(s)
    if len({s["root"] for s in out}) > 1:
        raise Bad("handoffs of more than one root")
    return out


def value_text(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def github_job(repo: str, run_id: str, name: str, token: str, opener=urllib.request.urlopen) -> dict | None:
    """The job of the run whose name is name (or name and a matrix suffix);
    None if the run has none. 2 matches are an error."""
    found, page = [], 1
    while True:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100&page={page}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with opener(req, timeout=30) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            raise Bad(f"the jobs of run {run_id}: HTTP {e.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError):
            raise Bad(f"the jobs of run {run_id}: no answer") from None
        jobs = data.get("jobs") or []
        found += [j for j in jobs if j.get("name") == name or str(j.get("name", "")).startswith(name + " (")]
        if len(jobs) < 100:
            break
        page += 1
    if len(found) > 1:
        raise Bad(f"run {run_id} has {len(found)} jobs named {name}")
    return found[0] if found else None


def sops_get(file: str, key: str, sops: str = "sops", cwd: Path = REPO) -> str | None:
    """The value at key, or None if the file has no such key."""
    r = subprocess.run([sops, "decrypt", "--extract", key, file], cwd=cwd, capture_output=True)
    if r.returncode == 0:
        return r.stdout.decode()
    if b"not found" in r.stderr:
        return None
    raise Bad(f"sops could not read {file} (exit {r.returncode})")


def handoff_check(entries: list[dict], job: dict | None, modified, outputs: dict, current) -> str:
    """pass, or skip when the run has no apply job of the root. Stops unless
    that job passed, the state in the key is newer than its start, and each
    output is there and differs from the value in SOPS."""
    if job is None:
        log("Handoff: skip. The run has no apply job of the root.")
        return "skip"
    if job.get("conclusion") != "success":
        raise Stop(f"the apply job ended {job.get('conclusion')}")
    started = parse_time(job.get("started_at", ""))
    if modified() <= started:
        raise Stop("the state in the key is not newer than the start of the apply job")
    for s in entries:
        for x in s.get("set") or []:
            name = x["output"]
            if name not in outputs:
                raise Stop(f"{s['id']}: the root has no output {name}")
            old = current(x["file"], x["key"])
            if old is not None and digest(old) == digest(value_text(outputs[name].get("value"))):
                raise Stop(f"{s['id']}: output {name} equals the value in {x['file']}")
            log(f"{s['id']}: output {name} differs from {x['file']} {x['key']}")
    log("Handoff check: pass.")
    return "pass"


def handoff_write(entries: list[dict], outputs: dict, sops: str = "sops", cwd: Path = REPO) -> list[str]:
    """sops set (value on stdin, as JSON) and sops unset. The files it changed."""
    changed = []
    for s in entries:
        for x in s.get("set") or []:
            value = outputs[x["output"]].get("value")
            r = subprocess.run([sops, "set", "--value-stdin", x["file"], x["key"]], cwd=cwd,
                               input=json.dumps(value).encode(), capture_output=True)
            if r.returncode != 0:
                raise Bad(f"{s['id']}: sops set failed on {x['file']} (exit {r.returncode})")
            log(f"{s['id']}: set {x['file']} {x['key']} from output {x['output']}")
            changed.append(x["file"])
        for x in s.get("unset") or []:
            r = subprocess.run([sops, "unset", x["file"], x["key"]], cwd=cwd, capture_output=True)
            if r.returncode != 0:
                raise Bad(f"{s['id']}: sops unset failed on {x['file']} (exit {r.returncode})")
            log(f"{s['id']}: unset {x['file']} {x['key']}")
            changed.append(x["file"])
    return sorted(set(changed))


# --- record ------------------------------------------------------------------

def insert_after(text: str, pattern: str, line: str, what: str) -> str:
    found = list(re.finditer(pattern, text, re.M))
    if len(found) != 1:
        raise Bad(f"{what}: found {len(found)} times")
    end = found[0].end()
    return text[:end] + "\n" + line + text[end:]


def set_backend(text: str, name: str, old: str, new: str) -> str:
    """backend = old -> new in [groups.terraform.<name>] of domains.toml."""
    head = re.search(rf"^\[groups\.terraform\.{re.escape(name)}\]\s*$", text, re.M)
    if not head:
        raise Bad(f"no [groups.terraform.{name}]")
    nxt = re.search(r"^\[", text[head.end():], re.M)
    end = head.end() + (nxt.start() if nxt else len(text) - head.end())
    section = text[head.end():end]
    pat = rf'^backend\s*=\s*"{re.escape(old)}"\s*$'
    if len(re.findall(pat, section, re.M)) != 1:
        raise Bad(f'[groups.terraform.{name}] has no backend = "{old}"')
    return text[:head.end()] + re.sub(pat, f'backend = "{new}"', section, count=1, flags=re.M) + text[end:]


def mark_done(text: str, entry: str, run_url: str) -> str:
    return insert_after(text, rf'^id\s*=\s*"{re.escape(entry)}"\s*$', f'done = "{run_url}"', f"step {entry}")


def fragment(repo: Path, entry: str, body: str, now: dt.datetime) -> Path:
    path = repo / ".changes/unreleased" / f"Changed-{now:%Y%m%d-%H%M%S}-{entry}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"kind: Changed\nbody: '{body}'\ntime: {now.isoformat()}\n")
    return path


def record(entry: str, run_url: str, version_id: str = "", sha256: str = "", repo: Path = REPO,
           now: dt.datetime | None = None) -> list[str]:
    """What a step did, into state-move.toml and domains.toml: done for the
    step; a move also records the version and its SHA-256 and sets backend
    = after; step 0 sets backend = "state-admin" for its root. No value."""
    if not RUN_URL_RE.fullmatch(run_url):
        raise Bad("--run-url is not the URL of a run")
    cfg_path, dom_path = repo / CONFIG, repo / DOMAINS
    cfg, text, dom = load(cfg_path), cfg_path.read_text(), dom_path.read_text()
    s = find(cfg, entry)
    if "done" in s:
        raise Stop(f"step {entry} is done already")
    kind = s["kind"]
    changed = [CONFIG]
    text = mark_done(text, entry, run_url)
    mem = members(tomllib.loads(dom))
    if kind == "move":
        if not VERSION_RE.fullmatch(version_id) or not SHA256_RE.fullmatch(sha256):
            raise Bad("a move records --version-id and --sha256")
        root = s["root"]
        if "version_id" in cfg["roots"][root]:
            raise Stop(f"{root} has a version on record already")
        text = insert_after(text, rf'^\[roots\."{re.escape(root)}"\]\s*$',
                            f'version_id = "{version_id}"\nsha256 = "{sha256}"', f"[roots.\"{root}\"]")
        dom = set_backend(dom, mem[root]["name"], "move", cfg["roots"][root].get("after", "local"))
        changed.append(DOMAINS)
    elif version_id or sha256:
        raise Bad("only a move records a version")
    if kind == "step0":
        dom = set_backend(dom, mem[s["root"]]["name"], "move", "state-admin")
        changed.append(DOMAINS)
    new_cfg = tomllib.loads(text)
    errors = validate(new_cfg)
    if errors:
        raise Bad("the record breaks state-move.toml: " + "; ".join(errors))
    tomllib.loads(dom)
    cfg_path.write_text(text)
    dom_path.write_text(dom)
    what = s.get("root") or "all roots"
    f = fragment(repo, entry, f"State move: {kind} of {what} is done ({entry}).", now or dt.datetime.now(dt.timezone.utc))
    changed.append(str(f.relative_to(repo)))
    for c in changed:
        log(f"recorded: {c}")
    return changed


# --- main --------------------------------------------------------------------

def write_outputs(path: str | None, values: dict) -> None:
    lines = [f"{k}={v}" for k, v in values.items()]
    if path:
        with open(path, "a") as f:
            f.write("\n".join(lines) + "\n")
    for k, v in values.items():
        if k != "matrix":
            log(f"{k}: {v}")


def ids(text: str) -> list[str]:
    out = [i for i in (x.strip() for x in text.replace("\n", ",").split(",")) if i]
    if not out:
        raise Bad("no entry")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    p = sub.add_parser("select")
    p.add_argument("--event", choices=("push", "workflow_run"), required=True)
    p.add_argument("--before", default="")
    p.add_argument("--after", default="")
    p.add_argument("--head-sha", default="")
    p.add_argument("--github-output")
    p = sub.add_parser("plan-check")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--allow", default="")
    p.add_argument("--only", action="append", default=[])
    p.add_argument("--step", default="")
    p.add_argument("--part", default="")
    p = sub.add_parser("handoff-check")
    p.add_argument("--entries", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--job", required=True)
    p.add_argument("--key-modified", required=True,
                   help="LastModified of the latest object version of the key of the root")
    p.add_argument("--outputs", type=Path, required=True)
    p.add_argument("--github-output")
    p = sub.add_parser("handoff-write")
    p.add_argument("--entries", required=True)
    p.add_argument("--outputs", type=Path, required=True)
    p = sub.add_parser("record")
    p.add_argument("--entry", required=True)
    p.add_argument("--run-url", required=True)
    p.add_argument("--version-id", default="")
    p.add_argument("--sha256", default="")
    p = sub.add_parser("record-handoffs")
    p.add_argument("--entries", required=True)
    p.add_argument("--run-url", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "validate":
            errors = validate(load(REPO / CONFIG))
            for e in errors:
                print(f"::error file={CONFIG}::{e}")
            log(f"{CONFIG}: {len(errors)} error(s)")
            return 2 if errors else 0
        if args.cmd == "select":
            domains = load(REPO / DOMAINS)
            if args.event == "push":
                before, after = load_at(args.before, CONFIG), load_at(args.after, CONFIG)
                result = select_push(before, after, domains, changed_roots(args.before, args.after))
            else:
                if not re.fullmatch(r"[0-9a-f]{40}", args.head_sha):
                    raise Bad("--head-sha is not a commit SHA")
                result = select_workflow_run(load(REPO / CONFIG), domains, args.head_sha)
            write_outputs(args.github_output, result)
            return 0
        if args.cmd == "plan-check":
            allow = {a.strip() for a in args.allow.split(",") if a.strip()}
            updates = []
            if args.step:
                if allow or args.only:
                    raise Bad("--step takes no --allow or --only")
                step = find(load(REPO / CONFIG), args.step)
                allow, args.only = step_rule(step, args.part)
                updates = step_updates(step, args.part)
            elif not allow:
                raise Bad("plan-check needs --allow or --step")
            if not allow <= {"create", "update", "delete", "replace", "import", "move"}:
                raise Bad("--allow takes create, update, delete, replace, import and move")
            plan = json.loads(args.plan.read_text())
            bad = plan_check(plan, allow, args.only, updates)
            for line in update_details(plan):
                log(line)
            for b in bad:
                log(f"not allowed: {b}")
            log(f"Plan check: {'fail' if bad else 'pass'}. Allowed: {', '.join(sorted(allow))}"
                + (f" at {', '.join(args.only)}" if args.only else "")
                + (f"; update at {', '.join(updates)}" if updates else ""))
            return 1 if bad else 0
        cfg = load(REPO / CONFIG)
        if args.cmd == "handoff-check":
            entries = handoff_entries(cfg, ids(args.entries))
            try:
                modified = parse_time(args.key_modified)
            except ValueError:
                raise Bad("--key-modified is not a time with a zone") from None
            token = os.environ.get("GITHUB_TOKEN", "")
            if not token:
                raise Bad("GITHUB_TOKEN is not set")
            job = github_job(args.repo, args.run_id, args.job, token)
            outputs = json.loads(args.outputs.read_text()) if args.outputs.exists() else {}
            result = handoff_check(entries, job, lambda: modified,
                                   outputs, lambda f, k: sops_get(f, k))
            write_outputs(args.github_output, {"handoff": result})
            return 0
        if args.cmd == "handoff-write":
            entries = handoff_entries(cfg, ids(args.entries))
            handoff_write(entries, json.loads(args.outputs.read_text()))
            return 0
        if args.cmd == "record":
            record(args.entry, args.run_url, args.version_id, args.sha256)
            return 0
        if args.cmd == "record-handoffs":
            for i in ids(args.entries):
                record(i, args.run_url)
            return 0
    except Stop as e:
        print(f"::error::State move: stop. {e}")
        return 1
    except Bad as e:
        print(f"::error::State move: {e}")
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
