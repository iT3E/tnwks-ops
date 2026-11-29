#!/usr/bin/env python3
"""The decryption Secrets of Flux that 03-sops-keys.yml creates, with the key
file of each, checked against git.

    sops-key-secrets.py <repo root> <site> <age dir>

- A site of lockdown.KEYS (kubernetes/apps/flux-system/lockdown/lockdown.py,
  the WSL sites): sops-age-class from <age dir>/class-homelab-<site>.txt and
  sops-age-apps from <age dir>/apps-homelab-<site>.txt. The public key of
  each file must be the one of git for that Secret.
- Any other cluster (MS-01) is refused: name its Flux keys in
  lockdown.KEYS first, so the check has a key of git to hold each file to.

Each file must be there, not empty, and readable by its owner only (mode 600
or 400). age-keygen -y reads its public key. The script never makes a key
and never prints one: it prints a JSON list of {"name", "file"}, or a line
"refused: ..." on stderr and exits 1.
"""

from __future__ import annotations

import json
import re
import stat
import subprocess
import sys
from pathlib import Path

# The prefix of the file of each Flux decryption Secret of a site of
# lockdown.KEYS. The names avoid words that a scanner reads as a secret
# value: the script handles names, paths and public keys only.
FILE_PREFIX = {"sops-age-class": "class-", "sops-age-apps": "apps-"}


def refuse(message: str) -> None:
    print(f"refused: {message}", file=sys.stderr)
    sys.exit(1)


def recipient_of(path: Path) -> str:
    """The public key of an age key file, from age-keygen -y."""
    if not path.is_file() or path.stat().st_size == 0:
        refuse(f"{path} is missing or empty: restore it from the off-site kit; this play makes no key")
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode not in (0o600, 0o400):
        refuse(f"{path} has mode {mode:o}, not 600 or 400")
    out = subprocess.run(["age-keygen", "-y", str(path)], capture_output=True, text=True, check=False)
    if out.returncode != 0 or not out.stdout.strip():
        refuse(f"age-keygen -y can not read {path}")
    return out.stdout.strip()


def map_of_git(root: Path) -> dict:
    """lockdown.KEYS: the public key of each Flux decryption Secret, by site."""
    sys.path.insert(0, str(root / "kubernetes/apps/flux-system/lockdown"))
    import lockdown

    return lockdown.KEYS


def flux_rows(root: Path, site: str, age_dir: Path) -> list:
    published = map_of_git(root)
    if site not in published:
        refuse(f"{site} has no Flux keys in git: name its public keys in lockdown.KEYS "
               "(kubernetes/apps/flux-system/lockdown/lockdown.py) before its bootstrap")
    rows = []
    for name, prefix in FILE_PREFIX.items():
        expected = published[site].get(name)
        if not expected:
            refuse(f"lockdown.KEYS[{site!r}] has no entry for {name}")
        path = age_dir / f"{prefix}homelab-{site}.txt"
        if recipient_of(path) != expected:
            refuse(f"the public key of {path} is not the one of git for {name}")
        rows.append({"name": name, "file": str(path)})
    return rows


def main(argv: list) -> int:
    if len(argv) != 3 or not re.fullmatch(r"[a-z0-9-]+", argv[1]):
        print(__doc__, file=sys.stderr)
        return 2
    root, site, age_dir = Path(argv[0]).resolve(), argv[1], Path(argv[2])
    print(json.dumps(flux_rows(root, site, age_dir)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
