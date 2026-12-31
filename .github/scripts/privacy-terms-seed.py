#!/usr/bin/env python3
"""Give each listed repository its first PRIVACY_TERMS secret.

    python3 -I .github/scripts/privacy-terms-seed.py --gh PATH --repos FILE

deploy.yaml runs this after the GitHub Terraform root. FILE has one name of a
public repository of iT3E per line (# starts a comment). A repository that has
no PRIVACY_TERMS Actions secret gets the copy of this repository, which comes in
the environment variable PRIVACY_TERMS and goes to gh on stdin. One that has the
secret is left alone: "task privacy:edit" keeps those current (bin/privacy-terms).

GH_TOKEN is the token of the GitHub Terraform root. No value is ever printed,
and output of gh is not repeated: the log is public.

Exit 1 when a variable is empty, a name is not valid, a repository is private,
archived or not found, or gh fails. Each other repository is still done.
"""
import argparse
import os
import re
import subprocess
import sys

OWNER = "iT3E"
COPY_NAME = "PRIVACY_TERMS"  # the name of the Actions secret, not a value
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def names(text: str) -> list[str]:
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    found = [line for line in lines if line]
    for name in found:
        if not NAME.fullmatch(name):
            raise ValueError("a line of the list is not the name of a repository")
    return found


def status(result: subprocess.CompletedProcess) -> str:
    code = re.search(r"HTTP (\d{3})", result.stderr or "")
    return f"HTTP {code.group(1)}" if code else f"gh exit {result.returncode}"


def seed(gh: str, name: str, terms: str) -> str | None:
    """Do one repository. The reason of a failure, or None."""
    def run(args: list[str], stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([gh, *args], input=stdin, text=True,
                              capture_output=True, check=False, timeout=60)

    repo = run(["api", f"repos/{OWNER}/{name}", "--jq", "[.private, .archived] | @json"])
    if repo.returncode != 0:
        return f"can't read the repository ({status(repo)})"
    if repo.stdout.strip() != "[false,false]":
        return "the repository is private or archived"
    has = run(["api", f"repos/{OWNER}/{name}/actions/secrets/{COPY_NAME}", "--jq", ".name"])
    if has.returncode == 0:
        print(f"{name}: has {COPY_NAME}, left alone")
        return None
    if status(has) != "HTTP 404":
        return f"can't tell whether it has {COPY_NAME} ({status(has)})"
    put = run(["secret", "set", COPY_NAME, "--repo", f"{OWNER}/{name}"], terms)
    if put.returncode != 0:
        return f"can't set {COPY_NAME} ({status(put)}): the token needs Secrets write"
    print(f"{name}: {COPY_NAME} set")
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gh", required=True)
    parser.add_argument("--repos", required=True)
    args = parser.parse_args()
    terms = os.environ.pop(COPY_NAME, "")
    if not terms.strip() or not os.environ.get("GH_TOKEN"):
        print(f"::error::{COPY_NAME} or GH_TOKEN is empty")
        return 1
    with open(args.repos, encoding="utf-8") as f:
        try:
            todo = names(f.read())
        except ValueError as error:
            print(f"::error::{error}")
            return 1
    failed = 0
    for name in todo:
        reason = seed(args.gh, name, terms)
        if reason:
            failed += 1
            print(f"::error::{name}: {reason}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
