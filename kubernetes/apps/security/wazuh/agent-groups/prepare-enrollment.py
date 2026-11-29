#!/usr/bin/env python3
"""Run on the owner's controller during the approved enrollment window."""
import argparse
import base64
import getpass
import http.client
import json
import os
import socket
import ssl
import subprocess
import warnings
from pathlib import Path

API_NAME = "wazuh-api.security.svc.cluster.local"
GROUPS = ("windows-host", "wsl-distro")


class ForwardedAPI(http.client.HTTPSConnection):
    """Connect to the local port-forward and verify the manager's service name."""

    def __init__(self, port: int, tls: ssl.SSLContext):
        super().__init__(API_NAME, port=port, timeout=30, context=tls)
        self.tls = tls

    def connect(self):
        stream = socket.create_connection(("127.0.0.1", self.port), self.timeout)
        self.sock = self.tls.wrap_socket(stream, server_hostname=API_NAME)


def call(api, method, path, auth, body=None, kind="application/json", ok=(200,)):
    api.request(method, path, body, {"Authorization": auth, "Content-Type": kind})
    response = api.getresponse()
    raw = response.read()
    if response.status not in ok:
        raise SystemExit(f"{method} {path} returned HTTP {response.status}")
    document = json.loads(raw)
    if document.get("error", 0):
        raise SystemExit(f"{method} {path} returned an API error")
    return document.get("data", {})


def prepare(api, user: str, password: str, group: str, address: str, config: bytes) -> str:
    basic = base64.b64encode(f"{user}:{password}".encode()).decode()
    auth = "Bearer " + call(api, "POST", "/security/user/authenticate", "Basic " + basic)["token"]
    groups = call(api, "GET", f"/groups?q=name%3D{group}", auth)
    if groups["total_affected_items"] == 0:
        call(api, "POST", "/groups", auth, json.dumps({"group_id": group}))
    call(api, "PUT", f"/groups/{group}/configuration", auth, config, "application/xml")
    body = json.dumps({"address": address, "port": 1517, "ttl": "1h", "max_uses": 1})
    return call(api, "POST", "/agents/enrollment-tokens", auth, body)["token"]


def git(directory: Path, *argv: str) -> str:
    run = subprocess.run(["git", "-C", str(directory), *argv], check=False, capture_output=True, text=True)
    if run.returncode:
        raise SystemExit(f"git {argv[0]} failed in {directory}: {run.stderr.strip()}")
    return run.stdout.strip()


def require_main_checkout(directory: Path) -> None:
    """The group files change only through git: publish them only from a clean
    checkout of this directory at the commit of origin/main, fetched now."""
    git(directory, "fetch", "--quiet", "origin", "main")
    head = git(directory, "rev-parse", "--verify", "HEAD^{commit}")
    main = git(directory, "rev-parse", "--verify", "FETCH_HEAD^{commit}")
    if head != main:
        raise SystemExit(f"refusing to publish: HEAD {head[:12]} is not origin/main {main[:12]};"
                         " check out origin/main first")
    if git(directory, "status", "--porcelain", "--untracked-files=all", "--", "."):
        raise SystemExit(f"refusing to publish: {directory} has changes that are not on origin/main;"
                         " commit them through a pull request, or remove them")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=15500)
    parser.add_argument("--ca", required=True, type=Path)
    parser.add_argument("--user", required=True)
    parser.add_argument("--group", required=True, choices=GROUPS)
    parser.add_argument("--manager-name", required=True)
    parser.add_argument("--token-file", required=True, type=Path)
    args = parser.parse_args()

    here = Path(__file__).resolve().parent
    require_main_checkout(here)
    context = ssl.create_default_context(cafile=str(args.ca))
    config = here.joinpath(args.group, "agent.conf").read_bytes()
    api = ForwardedAPI(args.port, context)
    fd = os.open(args.token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as token_file:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("Wazuh manager API password: ")
            token_file.write(prepare(api, args.user, password, args.group, args.manager_name, config) + "\n")
    except BaseException:
        args.token_file.unlink()
        raise
    finally:
        api.close()


if __name__ == "__main__":
    main()
