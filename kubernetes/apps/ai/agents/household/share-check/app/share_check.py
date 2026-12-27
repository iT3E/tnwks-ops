"""The read only check of the household shares before the switch (effort 0017).

For each agent it compares the old workspace on the state volume with the
root of its share, and prints:

- files and bytes of both, .git at the root apart (the copy leaves it out);
- the free space of the share, and if the old workspace fits;
- .git and the reserved names of share-move.sh in either root;
- each folder that both roots have (the copy merges into it);
- each clash: a path that both have and that is not a folder in both, with
  same-content=yes when both are files with the same bytes.

A path is printed as JSON, so a strange name stays on its line. The check
follows no link and writes nothing. Exit 0: all of it was read, with clashes
or with none. Exit 1: a part was not read, so the result is not complete.
"""

import json
import os
import stat
import sys

STATE = os.environ.get("STATE", "/state/state")
SHARES = os.environ.get("SHARES", "/shares")
MOUNTS = os.environ.get("MOUNTS", "/proc/mounts")
SERVER = "10.5.0.3"
EXPORTS = {
    "coordinator": "/vault-main",
    "finance": "/vault-finance",
    "health": "/agents-household-health",
}
# share-move.sh: its marker, its mark and the sentinel of OpenShell.
RESERVED = (".tnwks-workspace-moved", ".tnwks-workspace-moved.partial", ".tnwks-copy-in", ".openshell-initialized")


def say(agent, step, **values):
    fields = " ".join(f"{key.replace('_', '-')}={value}" for key, value in values.items())
    print(f"household-share-check agent={agent} step={step} {fields}", flush=True)


def yes(value):
    return "yes" if value else "no"


def kind(mode):
    if stat.S_ISDIR(mode):
        return "dir"
    if stat.S_ISREG(mode):
        return "file"
    return "link" if stat.S_ISLNK(mode) else "other"


def walk(root):
    """Each path under root with its kind and size, and the paths not read."""
    entries, errors = {}, []

    def visit(folder):
        try:
            names = sorted(os.listdir(os.path.join(root, folder)))
        except OSError as error:
            errors.append((folder or ".", error.errno))
            return
        for name in names:
            path = os.path.join(folder, name)
            try:
                found = os.lstat(os.path.join(root, path))
            except OSError as error:
                errors.append((path, error.errno))
                continue
            entries[path] = (kind(found.st_mode), found.st_size)
            if stat.S_ISDIR(found.st_mode):
                visit(path)

    visit("")
    return entries, errors


def mounted(share, export):
    """The share is the NFS mount of its export, read only."""
    with open(MOUNTS, encoding="utf-8") as mounts:
        rows = [line.split() for line in mounts]
    return any(
        row[0] == f"{SERVER}:{export}" and row[1] == share and row[2].startswith("nfs") and "ro" in row[3].split(",")
        for row in rows
    )


def same(left, right):
    with open(left, "rb") as a, open(right, "rb") as b:
        while True:
            x, y = a.read(1 << 20), b.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def in_git(path):
    return path == ".git" or path.startswith(".git/")


def report(agent, step, entries):
    """The counts of one tree. Returns the bytes that the copy would take."""
    git = {p: e for p, e in entries.items() if in_git(p)}
    tree = {p: e for p, e in entries.items() if not in_git(p)}

    def total(part):
        sizes = [size for what, size in part.values() if what == "file"]
        return len(sizes), sum(sizes)

    files, size = total(tree)
    git_files, git_size = total(git)
    count = {what: sum(1 for k, _ in tree.values() if k == what) for what in ("dir", "link", "other")}
    say(agent, step, files=files, bytes=size, dirs=count["dir"], links=count["link"], other=count["other"],
        git_at_root=yes(".git" in entries), git_files=git_files, git_bytes=git_size)
    for name in RESERVED:
        if name in entries:
            say(agent, "reserved-name", where=step, name=name)
    return size


def check(agent, export):
    """True when all of the agent was read."""
    old, share = os.path.join(STATE, f"workspace-{agent}"), os.path.join(SHARES, agent)
    if not mounted(share, export):
        say(agent, "result", result="incomplete", reason="share-not-mounted-read-only")
        return False
    if not os.path.isdir(old):
        say(agent, "result", result="incomplete", reason="no-old-workspace")
        return False
    old_entries, errors = walk(old)
    share_entries, share_errors = walk(share)
    size = report(agent, "old-workspace", old_entries)
    report(agent, "share", share_entries)
    space = os.statvfs(share)
    free = space.f_bavail * space.f_frsize
    say(agent, "space", free_bytes=free, needed_bytes=size, fits=yes(size < free))

    clashes = equal = 0
    for path, (what, length) in old_entries.items():
        if in_git(path) or path not in share_entries:
            continue
        there, there_length = share_entries[path]
        if what == there == "dir":
            if "/" not in path:
                say(agent, "folder-in-both-roots", path=json.dumps(path))
            continue
        clashes += 1
        match = False
        if what == there == "file" and length == there_length:
            try:
                match = same(os.path.join(old, path), os.path.join(share, path))
            except OSError as error:
                errors.append((path, error.errno))
        equal += match
        say(agent, "clash", path=json.dumps(path), old=what, share=there, same_content=yes(match))
    for where, found in (("old-workspace", errors), ("share", share_errors)):
        for path, number in found:
            say(agent, "not-read", where=where, path=json.dumps(path), errno=number)
    complete = not errors and not share_errors
    say(agent, "result", result="complete" if complete else "incomplete", clashes=clashes, same_content=equal,
        not_read=len(errors) + len(share_errors))
    return complete


def main():
    complete = True
    for agent, export in EXPORTS.items():
        try:
            complete = check(agent, export) and complete
        except OSError as error:
            say(agent, "result", result="incomplete", reason=f"errno-{error.errno}")
            complete = False
    print(f"household-share-check result={'complete' if complete else 'incomplete'}", flush=True)
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
