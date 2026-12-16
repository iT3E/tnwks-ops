#!/usr/bin/env python3
"""The plan gate of a Terraform root (effort 0018 in tnwks-coe, contract C3).

Reads the JSON of a saved plan (terraform show -json tfplan) and the
plan-gate.toml of the root, and passes only when each change is allowed.
The file sets one of 3 modes:

- no file: no change and no import. Each create, update, delete, replace
  and import fails, an import with no action included.
- mode = "move" and no entry: the same rule, set on purpose by the move pull
  request of a root, whose plan with refresh must show no change and no
  import (task 2.12, Design Doc 4.1.6).
- a residual list (a rotation change): each change must match one entry by
  address and action. An unlisted create, update, delete, replace or import
  fails. An import that is then changed needs 2 entries: one with action
  import and one with its action.

In each mode a no-op changes nothing and passes, and so does a move (moved
block) with no action, which changes only the state address. A data source
(mode "data") is a read, never a change of a live object, so the gate does
not count it.

    mode = "move"            # the move pull request: no entry, no replace

    # A rotation change: no mode.
    replace = ["module.example.aws_iam_access_key.this"]

    [[residual]]
    address = "module.example.aws_iam_access_key.this"
    action  = "replace"
    reason  = "Why the apply may do this (optional)"

    [[residual]]
    address = "module.example.cloudflare_api_token.old"
    action  = "import"

The action is one of create, update, delete, replace or import (a replace
has the actions delete and create, in either order, in the plan JSON; an
import is a resource change with "importing", whatever its actions). An address
may hold "*": inside [...] it matches any instance key, elsewhere any part
of one name, never a dot.

The replace key (contract C4) lists the exact addresses that the plan job
and the apply job pass as -replace, so the gate checks the plan that
replaces. Each needs a residual entry with action replace that matches it.
The workflow reads it with --replace-output before the plan, so a rotation
change carries its replace list in its own root's directory. The change
after its apply removes it, or each later plan of the root replaces again.

    python3 -I .github/scripts/terraform-plan-gate.py --residuals plan-gate.toml \
        --replace-output "$GITHUB_OUTPUT"

writes the addresses, one a line, as the step output "replace" (empty with
no file or in move mode), and exits 2 if the file can't be read.

Prints counts, then the address and action of each change it refuses or
allows; never a value of the plan. Writes the same as markdown to the job
summary ($GITHUB_STEP_SUMMARY, or --summary). Exit 0: pass. Exit 1: a change
is not allowed. Exit 2: the plan or the file can't be read (also a fail).

    python3 -I .github/scripts/terraform-plan-gate.py --plan tfplan.json \
        --residuals infrastructure/terraform/environments/prod/aws/plan-gate.toml

Tests: python3 -m unittest discover -s .github/scripts -p test_terraform_plan_gate.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ACTIONS = ("create", "update", "delete", "replace", "import")
# The modes of plan-gate.toml. "none" is no file; "residual" a file with no mode.
MODES = ("move",)
STRICT = ("none", "move")
STRICT_NOTE = {
    "none": "no plan-gate.toml, so no change and no import (moves and no-ops pass).",
    "move": "move mode, so no change and no import (moves and no-ops pass).",
}


class GateError(Exception):
    """The plan or the residual list can't be read."""


@dataclass
class GateFile:
    mode: str
    residuals: list
    replace: list[str]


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


def load_list(path: Path | None) -> tuple[str, list[Residual]]:
    """The mode of the file ("none", "move" or "residual") and its entries."""
    f = load_file(path)
    return f.mode, f.residuals


def load_file(path: Path | None) -> GateFile:
    """The mode, the residual entries and the replace list of plan-gate.toml."""
    if path is None or not path.exists():
        return GateFile("none", [], [])
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise GateError(f"{path}: not readable TOML ({type(e).__name__})") from None
    unknown = set(data) - {"residual", "mode", "replace"}
    if unknown:
        raise GateError(f"{path}: unknown key {sorted(unknown)[0]}")
    mode = data.get("mode", "residual")
    if "mode" in data and mode not in MODES:
        raise GateError(f"{path}: mode must be one of {', '.join(MODES)}")
    entries = data.get("residual", [])
    if not isinstance(entries, list):
        raise GateError(f"{path}: residual is not a list of tables")
    if mode == "move" and entries:
        raise GateError(f"{path}: move mode holds no residual entry")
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
    return GateFile(mode, out, load_replace(path, data, mode, out))


def load_replace(path: Path, data: dict, mode: str, residuals: list[Residual]) -> list[str]:
    replace = data.get("replace", [])
    if not isinstance(replace, list):
        raise GateError(f"{path}: replace is not a list of addresses")
    if mode == "move" and replace:
        raise GateError(f"{path}: move mode holds no replace")
    out = []
    for n, address in enumerate(replace, 1):
        if not isinstance(address, str) or not address.strip():
            raise GateError(f"{path}: replace {n} is not an address")
        address = address.strip()
        if "*" in address or any(c.isspace() for c in address):
            raise GateError(f"{path}: replace {n} is not one exact address")
        if address in out:
            raise GateError(f"{path}: replace {n} is a duplicate")
        if not any(r.action == "replace" and r.regex.fullmatch(address) for r in residuals):
            raise GateError(f"{path}: replace {address} has no residual entry with action replace")
        out.append(address)
    return out


def write_replace(addresses: list[str], output: Path) -> None:
    """The step output "replace": the addresses, one a line."""
    delimiter = f"GATE_REPLACE_{secrets.token_hex(8)}"
    with output.open("a") as f:
        f.write(f"replace<<{delimiter}\n")
        for address in addresses:
            f.write(f"{address}\n")
        f.write(f"{delimiter}\n")


def load_residuals(path: Path | None) -> list[Residual]:
    return load_list(path)[1]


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


def evaluate(plan: dict, residuals: list[Residual], mode: str = "residual") -> Result:
    """Each change against the mode and the entries. In the strict modes
    ("none" and "move") each change and each import fails. In a residual list
    each needs an entry: an import with action import, and an import that is
    then changed one entry more, with its action."""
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
        if actions == ["no-op"] and not importing:
            prev = rc.get("previous_address")
            if prev and prev != address:
                result.moves += 1
            continue
        needed = ["import"] if importing else []
        if actions != ["no-op"]:
            needed.append(action_of(actions))
        shown = ", then ".join(needed)
        hits = [None if mode in STRICT else find(residuals, address, a) for a in needed]
        if None in hits:
            result.refused.append((address, shown))
        else:
            for hit in hits:
                hit.matched += 1
            result.allowed.append((address, shown))
    return result


def find(residuals: list[Residual], address: str, action: str) -> Residual | None:
    return next((r for r in residuals if r.matches(address, action)), None)


def report(result: Result, residuals: list[Residual], mode: str = "residual") -> tuple[str, str]:
    """The log text and the markdown of the job summary."""
    verdict = "pass" if result.passed else "fail"
    counts = (f"{result.imports} to import, {len(result.allowed)} allowed by the residual list, "
              f"{len(result.refused)} not allowed, {result.moves} to move.")
    log = [f"Plan gate: {verdict}. {counts}"]
    md = [f"**Plan gate: {verdict}.** {counts}", ""]
    if mode in STRICT:
        refused_title = "Not allowed (no import and no change in this mode):"
    else:
        refused_title = "Not allowed (no residual entry matches the address and the action):"
    sections = [
        (refused_title, result.refused),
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
    ap.add_argument("--plan", type=Path, help="terraform show -json of the saved plan")
    ap.add_argument("--residuals", type=Path,
                    help="plan-gate.toml (TOML); missing means no change and no import")
    ap.add_argument("--summary", type=Path, help="markdown out (default: $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--replace-output", type=Path,
                    help="write the replace list of --residuals as the step output replace, and check no plan")
    args = ap.parse_args(argv)
    if args.replace_output:
        try:
            addresses = load_file(args.residuals).replace
        except GateError as e:
            print(f"Plan gate: fail. {e}", file=sys.stderr)
            return 2
        write_replace(addresses, args.replace_output)
        print(f"Plan gate: {len(addresses)} address(es) to replace.")
        for address in addresses:
            print(f"  replace: {address}")
        return 0
    if args.plan is None:
        ap.error("--plan is required, unless --replace-output")
    env_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    summary = args.summary or (Path(env_summary) if env_summary else None)
    try:
        mode, residuals = load_list(args.residuals)
        result = evaluate(load_plan(args.plan), residuals, mode)
    except GateError as e:
        print(f"Plan gate: fail. {e}", file=sys.stderr)
        if summary:
            with summary.open("a") as f:
                f.write(f"**Plan gate: fail.** {e}\n")
        return 2
    log, md = report(result, residuals, mode)
    if mode in STRICT:
        log = f"Plan gate: {STRICT_NOTE[mode]}\n" + log
        md = md + f"\nThe plan gate ran with {STRICT_NOTE[mode]}\n"
    print(log, end="")
    if summary:
        with summary.open("a") as f:
            f.write(md)
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
