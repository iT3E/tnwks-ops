#!/usr/bin/env python3
"""Each GitHub address that a file of this repository names is in the inventory.

    python3 .github/scripts/outside-sources.py [repo root]
    python3 .github/scripts/outside-sources.py --list [repo root]

The inventory (infrastructure/outside-sources/inventory.yaml) holds the classes
of outside sources, the sources that stay without a copy (not_copied) and the
exclusions (addresses that are no source). The last two give a reason. This script
reads each file that Git tracks and fails (exit 1) with a GitHub annotation per
address that none of them covers. infrastructure/outside-sources/README.md
tells how to add a source.

An address is one of these, in the short form that the inventory uses (no
https://, no version of an image, no query):

    github.com/o/r/..., *.githubusercontent.com/..., *.github.io/...
    ghcr.io/o/image            an image; also from a registry: and repository: pair
    oci://ghcr.io/o/chart      a chart, or a folder of charts
    host/path                  the url of a HelmRepository, on any host, because a
                               domain of its own can still be GitHub Pages
    registry.terraform.io/o/p    a provider: required_providers or a lock file
    registry.terraform.io/o/m/p  a module of the Terraform registry
    github.com/o/homebrew-tap  the tap of a Homebrew formula of a Taskfile
    uses:o/r                   an action or a workflow that a workflow calls

It finds only what Git names. An address that a program builds at run time, or
that an outside file names, is not visible here.

Reads YAML through `yq -o=json` (on GitHub's runner images) to stay stdlib.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import NamedTuple

INVENTORY = "infrastructure/outside-sources/inventory.yaml"
HELP = "infrastructure/outside-sources/README.md"
SECTIONS = {"version", "methods", "classes", "not_copied", "exclusions"}

# No pattern may cover these: each stands for a source that nobody listed. Only
# a class whose method is `image` may cover each image, because the copy reads
# the image names from Git and from the running containers.
ANY_IMAGE = "ghcr.io/some-owner/some-image"
UNLISTED = (
    ANY_IMAGE,
    "oci://ghcr.io/some-owner/some-chart",
    "github.com/some-owner/some-repo",
    "github.com/some-owner/some-repo/releases/download/v1/file",
    "github.com/some-owner/some-repo/archive/refs/tags/v1.tar.gz",
    "github.com/some-owner/some-repo/raw/main/file",
    "raw.githubusercontent.com/some-owner/some-repo/main/file",
    "codeload.github.com/some-owner/some-repo/tar.gz/v1",
    "api.github.com/repos/some-owner/some-repo/tarball/v1",
    "some-owner.github.io/charts",
    "charts.example.org",
    "registry.terraform.io/some-owner/some-provider",
    "registry.terraform.io/some-owner/some-module/aws",
)

HOST = r"(?:[a-z0-9-]+\.)*(?:github\.com|ghcr\.io|githubusercontent\.com|github\.io)"
# A path ends at a space, a quote or a bracket, but a variable of a shell, of
# Python or of a template is a part of it.
PATH = r"(?:\{\{[^{}]*\}\}|\$?\{[^{}\s\"']*\}|[^\s\"'\x60<>()\[\],;|\\{}])*"
ADDRESS = re.compile(
    rf"(?P<oci>oci://)?(?:[a-z0-9._-]+@)?(?<![a-z0-9-])(?P<host>\.?{HOST})(?![a-z0-9-]|\.[a-z0-9])(?P<path>(?:[:/]{PATH})?)",
    re.IGNORECASE,
)
REGISTRY = re.compile(r"^(?P<indent>[\s-]*)(?:image)?registry:\s*[\"']?ghcr\.io/?[\"']?\s*(?:#.*)?$", re.IGNORECASE)
REPOSITORY = re.compile(r"^(?P<indent>[\s-]*)(?:repository|image|name):\s*[\"']?(?P<name>[\w.-]+/[\w./-]+)[\"']?", re.IGNORECASE)
USES = re.compile(r"^[\s-]*uses:\s*[\"']?(?P<name>[\w.-]+/[\w./-]+)@")
FORMULA = re.compile(r"(?<!\S)(?P<owner>[\w.-]+)/(?P<tap>[\w.-]+)/[\w.@+-]+(?!\S)")
TF_BLOCK = re.compile(r"^\s*(?P<kind>required_providers|module\s+\"[^\"]+\")\s*=?\s*\{", re.MULTILINE)
TF_SOURCE = re.compile(r"\bsource\s*=\s*\"(?P<source>[^\"]+)\"")
TF_LOCK = re.compile(r"^provider\s+\"(?P<source>[^\"]+)\"")


class Found(NamedTuple):
    path: str
    line: int
    address: str


class Rule(NamedTuple):
    kind: str  # class, not_copied or exclusion
    id: str
    method: str
    pattern: str
    files: tuple[str, ...]


@cache
def glob_regex(pattern: str) -> re.Pattern[str]:
    """`*` stays in one segment, `**` crosses them, and `x/**` also is x itself."""
    tail = pattern.endswith("/**")
    out, i = [], 0
    body = pattern[:-3] if tail else pattern
    while i < len(body):
        if body.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif body.startswith("**", i):
            out.append(".*")
            i += 2
        elif body[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(body[i]))
            i += 1
    return re.compile("".join(out) + ("(?:/.*)?" if tail else "") + r"\Z", re.IGNORECASE)


def matches(value: str, patterns) -> bool:
    return any(glob_regex(p).match(value) for p in patterns)


def short(host: str, path: str = "", oci: bool = False) -> str:
    """The form of an address that the inventory uses."""
    host = host.lower().removeprefix("www.")
    path = re.sub(r"^:\d+(?=/|$)", "", path)
    path = path.replace(":", "/", 1) if path.startswith(":") else path
    if host == "github.com" and re.search(r"[?&]raw=(?:true|1)\b", path):
        path = path.replace("/blob/", "/raw/", 1)
    path = re.sub(r"[?#].*", "", path)
    path = re.sub(r"/{2,}", "/", path).rstrip(".:!/")
    if host == "ghcr.io":
        path = path.split("@")[0]
        head, slash, last = path.rpartition("/")
        path = head + slash + last.split(":")[0]
    elif host == "github.com":
        path = re.sub(r"@[^/]*$", "", path)
        path = re.sub(r"^(/[^/]+/[^/]+?)\.git(?=/|$)", r"\1", path)
    return ("oci://" if oci else "") + (host + path).rstrip("/")


def in_line(line: str) -> Iterator[str]:
    low = line.lower()
    if "github" not in low and "ghcr" not in low:
        return
    for m in ADDRESS.finditer(line):
        yield short(m["host"], m["path"], bool(m["oci"]))


def split_images(lines: list[str]) -> dict[int, str]:
    """registry: ghcr.io with its repository: in the same YAML mapping."""
    found = {}
    for i, line in enumerate(lines):
        m = REGISTRY.match(line)
        if not m:
            continue
        indent = len(m["indent"])
        for step in (1, -1):
            j = i + step
            while 0 <= j < len(lines):
                text = lines[j]
                depth = len(re.match(r"[\s-]*", text)[0])
                if text.strip() and not text.lstrip().startswith("#"):
                    if depth < indent:
                        break
                    r = REPOSITORY.match(text)
                    if r and depth == indent:
                        found[i] = short("ghcr.io", "/" + r["name"])
                        break
                j += step
            if i in found:
                break
    return found


def chart_repositories(lines: list[str]) -> Iterator[tuple[int, str]]:
    """The url of each HelmRepository, on any host."""
    start = 0
    for end in [i for i, line in enumerate(lines) if line.startswith("---")] + [len(lines)]:
        block = lines[start:end]
        if any(re.match(r"kind:\s*[\"']?HelmRepository\b", line) for line in block):
            for i, line in enumerate(block, start):
                m = re.match(r"\s+url:\s*[\"']?(?P<scheme>[a-z]+)://(?P<host>[^/\s\"':]+)(?P<path>[^\s\"']*)", line)
                if m:
                    yield i, short(m["host"], m["path"], m["scheme"] == "oci")
        start = end


def terraform(path: str, lines: list[str]) -> Iterator[tuple[int, str]]:
    if path.endswith(".terraform.lock.hcl"):
        for i, line in enumerate(lines):
            m = TF_LOCK.match(line)
            if m:
                yield i, m["source"].lower()
        return
    text = "\n".join("" if line.lstrip().startswith(("#", "//")) else line for line in lines)
    for block in TF_BLOCK.finditer(text):
        depth, end = 1, block.end()
        while end < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        for m in TF_SOURCE.finditer(text, block.end(), end):
            line = text.count("\n", 0, m.start())
            parts = m["source"].split("//")[0].split("/")
            if parts[0].startswith(".") or "" in parts:
                continue
            if "." in parts[0]:
                if parts[0].lower() == "registry.terraform.io":
                    yield line, "/".join(parts).lower()
            elif len(parts) == (2 if block["kind"] == "required_providers" else 3):
                yield line, "registry.terraform.io/" + "/".join(parts).lower()


def taps(lines: list[str]) -> Iterator[tuple[int, str]]:
    """owner/tap/formula, on a brew install line or alone on a line."""
    if not any("brew install" in line for line in lines):
        return
    for i, line in enumerate(lines):
        if "brew install" in line or FORMULA.fullmatch(line.strip()):
            for m in FORMULA.finditer(line):
                yield i, short("github.com", f"/{m['owner']}/homebrew-{m['tap'].removeprefix('homebrew-')}")


def scan(path: str, text: str, comments: tuple[str, ...] = ()) -> list[Found]:
    """Each address of a file. `comments` are the prefixes of its comment lines."""
    lines = text.splitlines()
    split = split_images(lines)
    found: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        found += [(i, split[i])] if i in split else [(i, a) for a in in_line(line)]
    if path.endswith((".yaml", ".yml")):
        found += chart_repositories(lines)
        if path.startswith((".github/workflows/", ".github/actions/")):
            found += [(i, "uses:" + m["name"]) for i, line in enumerate(lines) if (m := USES.match(line))]
        if path.startswith((".taskfiles/", "Taskfile")):
            found += taps(lines)
    if path.endswith((".tf", ".terraform.lock.hcl")):
        found += terraform(path, lines)
    return [
        Found(path, i + 1, address)
        for i, address in dict.fromkeys(sorted(found))
        if not (comments and lines[i].lstrip().startswith(comments))
    ]


class Inventory:
    def __init__(self, data: dict):
        self.data = data
        self.errors: list[str] = []
        self.rules: list[Rule] = []
        self.skipped: list[tuple[str, tuple[str, ...]]] = []
        self.comments: list[tuple[str, tuple[str, ...]]] = []
        self.not_copied: dict[str, str] = {}
        ids: set[str] = set()
        methods = data.get("methods") or {}
        for section in sorted(set(data) - SECTIONS):
            self.errors.append(f"{section} is no section of the inventory")

        def entry(kind: str, item: dict, *needed: str) -> str:
            name = str(item.get("id") or "")
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or name in ids:
                self.errors.append(f"{kind} {name!r}: the id is missing, not in kebab case or used twice")
            ids.add(name)
            for field in needed:
                if not item.get(field):
                    self.errors.append(f"{kind} {name}: no {field}")
            return name

        for item in data.get("classes") or []:
            name = entry("class", item, "name", "copies")
            for copy in item.get("copies") or []:
                method = str(copy.get("method") or "")
                if method not in methods:
                    self.errors.append(f"class {name}: method {method!r} is not in methods")
                if not copy.get("addresses"):
                    self.errors.append(f"class {name}: a method has no addresses")
                self.add("class", name, method, copy)
        for item in data.get("not_copied") or []:
            name = entry("not_copied", item, "reason", "addresses", "files")
            self.not_copied[name] = " ".join(str(item.get("reason") or "").split())
            self.add("not_copied", name, "", item)
        for item in data.get("exclusions") or []:
            name = entry("exclusion", item, "reason")
            files = tuple(item.get("files") or ())
            if item.get("comments"):
                self.comments += [(c["prefix"], tuple(c["files"])) for c in item["comments"]]
            elif item.get("addresses"):
                self.add("exclusion", name, "", item)
            elif files:
                self.skipped.append((name, files))
            else:
                self.errors.append(f"exclusion {name}: needs files, addresses or comments")

    def add(self, kind: str, name: str, method: str, item: dict) -> None:
        files = tuple(item.get("files") or ())
        for pattern in item.get("addresses") or []:
            wide = [a for a in UNLISTED if glob_regex(pattern).match(a) and not (method == "image" and a == ANY_IMAGE)]
            if wide:
                self.errors.append(f"{kind} {name}: {pattern} is too wide, it also covers {wide[0]}")
            self.rules.append(Rule(kind, name, method, pattern, files))

    def skip(self, path: str) -> str | None:
        return next((name for name, files in self.skipped if matches(path, files)), None)

    def comment_prefixes(self, path: str) -> tuple[str, ...]:
        return tuple(prefix for prefix, files in self.comments if matches(path, files))

    def rule(self, found: Found) -> Rule | None:
        """The rule with the longest text before its first wildcard wins."""
        hits = [
            r for r in self.rules
            if glob_regex(r.pattern).match(found.address) and (not r.files or matches(found.path, r.files))
        ]
        return max(hits, key=lambda r: (len(r.pattern.split("*")[0]), bool(r.files)), default=None)


def load(path: Path) -> Inventory:
    out = subprocess.run(["yq", "-o=json", ".", str(path)], capture_output=True, text=True, check=True).stdout
    return Inventory(json.loads(out))


def tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True).stdout
    return [p for p in out.split("\0") if p]


def check(root: Path, inventory: Inventory) -> tuple[list[tuple[Found, Rule]], list[Found]]:
    """The addresses that a rule covers, and the ones that none does."""
    covered, unknown = [], []
    for path in tracked(root):
        file = root / path
        if inventory.skip(path) or file.is_symlink() or not file.is_file():
            continue
        try:
            text = file.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # not text
        for found in scan(path, text, inventory.comment_prefixes(path)):
            rule = inventory.rule(found)
            if rule:
                covered.append((found, rule))
            else:
                unknown.append(found)
    return covered, unknown


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--list", action="store_true", help="print each address with its rule as JSON lines")
    args = parser.parse_args()

    inventory = load(args.root / INVENTORY)
    covered, unknown = check(args.root, inventory)
    if args.list:
        for found, rule in covered:
            print(json.dumps({"kind": rule.kind, "id": rule.id, "method": rule.method, **found._asdict()}))
        for found in unknown:
            print(json.dumps({"kind": "unknown", "id": "", "method": "", **found._asdict()}))
        return 1 if unknown or inventory.errors else 0

    by_rule: dict[tuple[str, str], set[str]] = defaultdict(set)
    used = set()
    for found, rule in covered:
        by_rule[rule.kind, rule.id].add(found.address)
        used.add(rule)
    for kind in ("class", "not_copied", "exclusion"):
        for name in dict.fromkeys(r.id for r in inventory.rules if r.kind == kind):
            print(f"{kind} {name}: {len(by_rule[kind, name])} addresses")
    for name, reason in inventory.not_copied.items():
        print(f"no copy of {name}: {reason}")
    for rule in inventory.rules:
        if rule.kind != "class" and rule not in used:
            print(f"::warning file={INVENTORY}::{rule.kind} {rule.id}: {rule.pattern} covers nothing now, remove it")
    for message in inventory.errors:
        print(f"::error file={INVENTORY}::{message}")
    for found in unknown:
        print(f"::error file={found.path},line={found.line}::{found.address} is not in {INVENTORY}. How to add it: {HELP}")
    print(f"{len(covered)} uses of addresses covered, {len(unknown)} not covered")
    return 1 if unknown or inventory.errors else 0


if __name__ == "__main__":
    sys.exit(main())
