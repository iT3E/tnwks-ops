#!/usr/bin/env python3
"""The plan gate of a Terraform root (effort 0018 in tnwks-coe, contract C3).

Reads the JSON of a saved plan (terraform show -json tfplan) and the
residual list of the root, and passes only when each change is allowed:

- an import with no action (actions ["no-op"] with "importing") passes;
- each other change must match one entry of the residual list by address
  and action. An unlisted create, update, delete or replace fails, an
  import that is then changed included.

A no-op that is not an import changes nothing and passes; a move (moved
block) with no action changes only the state address and passes too. A
data source (mode "data") is a read, never a change of a live object, so
the gate does not count it.

The residual list is a TOML file (plan-gate.toml in the root's directory):

    [[residual]]
    address = "module.example.terraform_data.this"
    action  = "create"
    reason  = "Why the first apply may do this (optional)"

The action is one of create, update, delete or replace (a replace has the
actions delete and create, in either order, in the plan JSON). An address
may hold "*": inside [...] it matches any instance key, elsewhere any part
of one name, never a dot. No file means an empty list: imports only.

Prints counts, then the address and action of each change it refuses or
allows; never a value of the plan. Writes the same as markdown to the job
summary ($GITHUB_STEP_SUMMARY, or --summary). Exit 0: pass. Exit 1: a change
is not allowed. Exit 2: the plan or the list can't be read (also a fail).

    python3 -I .github/scripts/terraform-plan-gate.py --plan tfplan.json \
        --residuals infrastructure/terraform/environments/prod/aws/plan-gate.toml

Tests: python3 -m unittest discover -s .github/scripts -p test_terraform_plan_gate.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ACTIONS = ("create", "update", "delete", "replace")


class GateError(Exception):
    """The plan or the residual list can't be read."""


@dataclass
class Residual:
    address: str
    action: str
    reason: str = ""
    matched: int = 0
    regex: re.Pattern = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.regex = pattern_regex(self.address)

    def matches(self, address: str, action: str) -> bool:
        return action == self.action and bool(self.regex.fullmatch(address))


@dataclass
class Result:
    imports: int = 0
    moves: int = 0
    allowed: list[tuple[str, str]] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.refused


def pattern_regex(pattern: str) -> re.Pattern:
    """A "*" inside [...] matches any key, elsewhere part of one name."""
    out, depth = [], 0
    for ch in pattern:
        if ch == "*":
            out.append(r"[^\]]*" if depth else r"[^.\[\]]*")
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(depth - 1, 0)
        out.append(re.escape(ch))
    return re.compile("".join(out))


def action_of(actions: list[str]) -> str:
    """The one word of a list of plan actions, or the list joined by "/"."""
    if sorted(actions) == ["create", "delete"]:
        return "replace"
    if len(actions) == 1:
        return actions[0]
    return "/".join(actions)


def load_residuals(path: Path | None) -> list[Residual]:
    if path is None or not path.exists():
        return []
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise GateError(f"{path}: not readable TOML ({type(e).__name__})") from None
    unknown = set(data) - {"residual"}
    if unknown:
        raise GateError(f"{path}: unknown key {sorted(unknown)[0]}")
    entries = data.get("residual", [])
    if not isinstance(entries, list):
        raise GateError(f"{path}: residual is not a list of tables")
    out = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise GateError(f"{path}: residual {n} is not a table")
        extra = set(entry) - {"address", "action", "reason"}
        if extra:
            raise GateError(f"{path}: residual {n}: unknown key {sorted(extra)[0]}")
        address, action = entry.get("address"), entry.get("action")
        if not isinstance(address, str) or not address.strip():
            raise GateError(f"{path}: residual {n}: no address")
        if action not in ACTIONS:
            raise GateError(f"{path}: residual {n}: action must be one of {', '.join(ACTIONS)}")
        reason = entry.get("reason", "")
        if not isinstance(reason, str):
            raise GateError(f"{path}: residual {n}: reason is not a string")
        out.append(Residual(address.strip(), action, reason))
    return out


def load_plan(path: Path) -> dict:
    try:
        plan = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise GateError(f"{path}: not readable plan JSON ({type(e).__name__})") from None
    if not isinstance(plan, dict) or "format_version" not in plan:
        raise GateError(f"{path}: not the JSON of a plan (terraform show -json)")
    if not isinstance(plan.get("resource_changes", []), list):
        raise GateError(f"{path}: resource_changes is not a list")
    return plan


def evaluate(plan: dict, residuals: list[Residual]) -> Result:
    result = Result()
    for rc in plan.get("resource_changes", []):
        if not isinstance(rc, dict):
            raise GateError("a resource change is not an object")
        if rc.get("mode") == "data":
            continue
        address = rc.get("address", "")
        change = rc.get("change") or {}
        actions = change.get("actions") or []
        importing = change.get("importing") is not None
        if importing:
            result.imports += 1
        if actions == ["no-op"]:
            prev = rc.get("previous_address")
            if prev and prev != address:
                result.moves += 1
            continue
        action = action_of(actions)
        hit = next((r for r in residuals if r.matches(address, action)), None)
        shown = f"import, then {action}" if importing else action
        if hit is None:
            result.refused.append((address, shown))
        else:
            hit.matched += 1
            result.allowed.append((address, shown))
    return result


def report(result: Result, residuals: list[Residual]) -> tuple[str, str]:
    """The log text and the markdown of the job summary."""
    verdict = "pass" if result.passed else "fail"
    counts = (f"{result.imports} to import, {len(result.allowed)} allowed by the residual list, "
              f"{len(result.refused)} not allowed, {result.moves} to move.")
    log = [f"Plan gate: {verdict}. {counts}"]
    md = [f"**Plan gate: {verdict}.** {counts}", ""]
    sections = [
        ("Not allowed (no residual entry matches the address and the action):", result.refused),
        ("Allowed by the residual list:", result.allowed),
        ("Residual entries that match no change:", [(r.address, r.action) for r in residuals if not r.matched]),
    ]
    for title, rows in sections:
        if not rows:
            continue
        log.append(title)
        md.append(title)
        for address, action in rows:
            log.append(f"  {action}: {address}")
            md.append(f"- `{action}` {address}")
        md.append("")
    return "\n".join(log) + "\n", "\n".join(md).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The plan gate of a Terraform root.")
    ap.add_argument("--plan", required=True, type=Path, help="terraform show -json of the saved plan")
    ap.add_argument("--residuals", type=Path, help="the residual list (TOML); missing means imports only")
    ap.add_argument("--summary", type=Path, help="markdown out (default: $GITHUB_STEP_SUMMARY)")
    args = ap.parse_args(argv)
    env_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    summary = args.summary or (Path(env_summary) if env_summary else None)
    try:
        residuals = load_residuals(args.residuals)
        result = evaluate(load_plan(args.plan), residuals)
    except GateError as e:
        print(f"Plan gate: fail. {e}", file=sys.stderr)
        if summary:
            with summary.open("a") as f:
                f.write(f"**Plan gate: fail.** {e}\n")
        return 2
    if args.residuals is None or not args.residuals.exists():
        print("Plan gate: no residual list, so imports only.")
    log, md = report(result, residuals)
    print(log, end="")
    if summary:
        with summary.open("a") as f:
            f.write(md)
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
