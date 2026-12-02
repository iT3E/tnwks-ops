"""The edit server of infra (docs/apps/github-edit.md): one MCP tool,
edit_file, that changes part of a file on a branch of GitHub.

The infra agent writes to GitHub only through the MCP gateway, behind the
write guard (docs/apps/write-guard.md). The writes of the code host server
replace a whole file, so a change of one line in a file of 30 KB means
sending the whole file back, letter for letter. edit_file takes the exact
old text and the new text of each change instead, and writes the file that
results.

The MCP gateway serves this server on the route infra-github-edit, and asks
the write guard first (extAuthz, path /edit). The guard reads the same file
by the same blob, applies the same edits (apply_edits, the same function as
in guard.py), and scans the whole file that results, not only the changed
text. So this server writes nothing that the guard did not see:

- The call names the blob SHA of the file as the agent read it (sha). The
  server and the guard each read the file at the branch, and each refuses
  when its SHA is not that one.
- The server writes with that SHA as the base (PUT contents with sha), so
  GitHub refuses the write when the file changed after the guard read it.

The server checks its own limits again (no default branch, a text file
under 1 MiB, each old text exactly once, no overlap), so a call that comes
around the guard still writes nothing else. It logs one line per call: the
result and the reason, never a path or a text.

It runs in the pod of the code host server (deployment.yaml), on the
loopback of the pod, and mounts no Secret: the proxy of the pod sets the
token of the App on each request (proxy/default.conf.template, location
/edit), as it does for the code host server, so the Secret
github-mcp-app-token stays in the proxy container (R2). With no token the
proxy answers 503 and sends nothing on; a request with no bearer here is
refused too.

Protocol: MCP over streamable HTTP, stateless, one JSON answer per POST
(no session, no stream). initialize, ping, tools/list and tools/call;
a notification gets 202.
"""

from __future__ import annotations

import base64
import http.server
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GITHUB_API", "https://api.github.com").rstrip("/")
LISTEN = os.environ.get("LISTEN", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8083"))
# Three calls (the repository, the file, the write) within the 30 s of the
# gateway and the 35 s of the proxy.
TIMEOUT = 8
MAX_BODY = 1024 * 1024
MAX_FILE = 1024 * 1024
MAX_EDITS = 50
PROTOCOL = "2025-06-18"
SHA = re.compile(r"[0-9a-f]{40}")
NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}")

TOOL = {
    "name": "edit_file",
    "title": "Edit part of a file",
    "description": (
        "Change part of one text file on a branch that is not the default branch, in one commit. "
        "Each edit names the exact old text, which must occur exactly once in the file as it is at "
        "`sha`, and its new text. Edits apply to the file as read, must not overlap, and the file "
        "is written only when all of them apply. Read the file first (get_file_contents) for its "
        "blob `sha`. The write guard scans the whole file that results."),
    "inputSchema": {
        "type": "object",
        "properties": {
            "owner": {"type": "string", "description": "Repository owner"},
            "repo": {"type": "string", "description": "Repository name"},
            "branch": {"type": "string", "description": "The branch to commit to; never the default branch"},
            "path": {"type": "string", "description": "Path of the file in the repository"},
            "sha": {"type": "string", "description": "Blob SHA of the file as you read it (40 hex)"},
            "message": {"type": "string", "description": "Commit message"},
            "edits": {
                "type": "array", "minItems": 1, "maxItems": MAX_EDITS,
                "items": {
                    "type": "object",
                    "properties": {
                        "old_text": {"type": "string", "description": "Exact text to replace; once in the file"},
                        "new_text": {"type": "string", "description": "The text that replaces it"},
                    },
                    "required": ["old_text", "new_text"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["owner", "repo", "branch", "path", "sha", "message", "edits"],
        "additionalProperties": False,
    },
}


class EditError(Exception):
    """A refusal, with a reason the agent can act on. The reason never holds
    a path or a text of the call."""


# --- The edits. guard.py has the same function, letter for letter (a test
# compares them), so the guard scans the file that this server writes.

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


# --- GitHub, with the token that the proxy set.

def bearer(header: str | None) -> str:
    value = (header or "").strip()
    if not value.startswith("Bearer "):
        return ""
    value = value[len("Bearer "):].strip()
    return value if re.fullmatch(r"[\x21-\x7e]+", value) and value != "pending" else ""


def call(token: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    if not token:
        raise EditError("no token")
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"{API}{path}", data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "tnwks-github-edit",
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            return answer.status, json.loads(answer.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            found = json.loads(e.read() or b"{}")
        except ValueError:
            found = {}
        return e.code, found if isinstance(found, dict) else {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise EditError("GitHub did not answer") from None


def checked(args: object) -> dict:
    if not isinstance(args, dict):
        raise EditError("arguments: an object")
    extra = set(args) - set(TOOL["inputSchema"]["properties"])
    if extra:
        raise EditError("arguments: unknown keys")
    for key in ("owner", "repo", "branch", "path", "sha", "message"):
        if not isinstance(args.get(key), str) or not args[key].strip():
            raise EditError(f"{key}: a text that is not empty")
    if not NAME.fullmatch(args["owner"]) or not NAME.fullmatch(args["repo"]):
        raise EditError("owner, repo: plain names")
    if not SHA.fullmatch(args["sha"]):
        raise EditError("sha: the 40 hex digits of the blob")
    path = args["path"]
    if path.startswith("/") or any(p in ("", ".", "..") for p in path.split("/")):
        raise EditError("path: a plain path in the repository")
    branch = args["branch"]
    if branch.lower().startswith("refs/heads/"):
        branch = branch[len("refs/heads/"):]
    return {**args, "branch": branch}


def edit(args: object, token: str) -> dict:
    a = checked(args)
    q = urllib.parse.quote
    repo = f"/repos/{q(a['owner'], safe='')}/{q(a['repo'], safe='')}"
    status, found = call(token, "GET", repo)
    if status != 200 or not isinstance(found.get("default_branch"), str):
        raise EditError("the repository was not found")
    if a["branch"].lower() == found["default_branch"].lower():
        raise EditError("branch: never the default branch")
    where = f"{repo}/contents/{q(a['path'])}?ref={q(a['branch'], safe='')}"
    status, current = call(token, "GET", where)
    if status == 404:
        raise EditError("the file or branch was not found")
    if status != 200 or not isinstance(current, dict):
        raise EditError(f"GitHub answered {status}")
    if current.get("type") != "file" or current.get("encoding") != "base64":
        raise EditError("path: not a regular file, or over 1 MiB")
    if current.get("sha") != a["sha"]:
        raise EditError("sha: the file changed on the branch since you read it; read it again")
    raw = base64.b64decode(current.get("content") or "")
    if len(raw) > MAX_FILE:
        raise EditError("path: over 1 MiB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise EditError("path: not UTF-8 text") from None
    result = apply_edits(text, a["edits"])
    if result == text:
        raise EditError("edits: the file would not change")
    if len(result.encode()) > MAX_FILE:
        raise EditError("the result is over 1 MiB")
    status, done = call(token, "PUT", f"{repo}/contents/{q(a['path'])}", {
        "message": a["message"], "branch": a["branch"], "sha": a["sha"],
        "content": base64.b64encode(result.encode()).decode()})
    if status in (409, 422):
        raise EditError("GitHub refused the write: the file or branch changed; read it again")
    if status not in (200, 201):
        raise EditError(f"GitHub answered {status}")
    commit = (done.get("commit") or {}).get("sha")
    blob = (done.get("content") or {}).get("sha")
    old_lines, new_lines = text.count("\n"), result.count("\n")
    return {"commit": commit, "sha": blob, "edits": len(a["edits"]), "lines": new_lines - old_lines}


# --- MCP.

def rpc(message: object, token: str = "") -> dict | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    if "id" not in message:
        return None
    mid, method, params = message["id"], message["method"], message.get("params") or {}

    def ok(result: dict) -> dict:
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    if method == "initialize":
        asked = params.get("protocolVersion") if isinstance(params, dict) else None
        return ok({"protocolVersion": asked if isinstance(asked, str) else PROTOCOL,
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "tnwks-github-edit", "version": "1.0.0"}})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": [TOOL]})
    if method == "tools/call":
        if not isinstance(params, dict) or params.get("name") != "edit_file":
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}}
        try:
            result = edit(params.get("arguments"), token)
        except EditError as e:
            log(f"result=refused reason={json.dumps(str(e).split(':')[0])}")
            return ok({"content": [{"type": "text", "text": f"Not written: {e}"}], "isError": True})
        except Exception:  # noqa: BLE001 - any fault writes nothing more
            log("result=failed reason=fault")
            return ok({"content": [{"type": "text", "text": "Not written: a fault in the edit server"}],
                       "isError": True})
        log(f"result=ok edits={result['edits']}")
        return ok({"content": [{"type": "text", "text": json.dumps(result)}], "structuredContent": result})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}


def log(line: str) -> None:
    print(f"github-edit {line}", flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code: int, body: dict | None = None) -> None:
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(code)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            return self.send(200)
        # No stream: the server never sends a message of its own.
        self.send(405)

    def do_DELETE(self):
        self.send(405)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/mcp":
            self.close_connection = True
            return self.send(404)
        try:
            n = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            self.close_connection = True
            return self.send(413)
        try:
            message = json.loads(self.rfile.read(n))
        except ValueError:
            return self.send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
        if isinstance(message, list):
            return self.send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "no batch"}})
        answer = rpc(message, bearer(self.headers.get("Authorization")))
        if answer is None:
            return self.send(202)
        self.send(200, answer)


def main() -> int:
    server = http.server.ThreadingHTTPServer((LISTEN, PORT), Handler)
    log(f"result=ok listening={PORT}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
