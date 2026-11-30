"""The stub finance server of the household test entry (effort 0007 in
tnwks-coe, phase 4): an MCP server that lists the fifteen write tools of the
finance route, with the schemas of the pinned tool dump of the finance app
(kubernetes/apps/ai/mcp-gateway/tools/firefly.json), and answers each call
with a synthetic result. It holds no data, reaches nothing, and writes
nothing: the finance side of the build tests (the card, the approvers, the
gateway log line of a write) runs against it, never against the real app.

Streamable HTTP, stateless: each POST to /mcp is one JSON-RPC message, and
the answer is one JSON body. The log has one line for each call, with the
name of the tool only, never an argument.

Standard library only, so it runs on the Python image of the checks.
"""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_BODY = 1024 * 1024


def load_tools(path: str, names: list[str]) -> list[dict]:
    """The dump entries of the given names, in the order of the names. A name
    that is not in the dump stops the server: it must list each tool."""
    with open(path, encoding="utf-8") as f:
        dump = {t["name"]: t for t in json.load(f)["tools"]}
    missing = [n for n in names if n not in dump]
    if missing or len(set(names)) != len(names):
        sys.exit(f"finance-stub result=failed reason=tools missing={len(missing)}")
    return [{k: dump[n][k] for k in ("name", "title", "description", "inputSchema", "annotations")
             if k in dump[n]} for n in names]


def answer(message: dict, tools: list[dict]) -> dict | None:
    """The JSON-RPC answer to one message, or None for a notification."""
    method = message.get("method")
    if "id" not in message:
        return None
    rid = message["id"]
    if method == "initialize":
        asked = (message.get("params") or {}).get("protocolVersion")
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "household-finance-stub", "version": "1.0.0"}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": tools}}
    if method == "tools/call":
        name = (message.get("params") or {}).get("name")
        if name not in {t["name"] for t in tools}:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "unknown tool"}}
        print(f"finance-stub call tool={name}", flush=True)
        return {"jsonrpc": "2.0", "id": rid, "result": {"isError": False, "content": [{
            "type": "text",
            "text": f"{name}: done on the synthetic test entry. Nothing was written to a finance app."}]}}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}}


def handler(tools: list[dict]):
    class Handler(BaseHTTPRequestHandler):
        server_version = "finance-stub"
        sys_version = ""

        def log_message(self, *args):
            pass

        def send(self, status: int, body: bytes = b"", kind: str = "application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/healthz":
                self.send(200, b"ok\n", "text/plain")
            elif self.path == "/mcp":
                # No stream from the server: stateless.
                self.send(405)
            else:
                self.send(404)

        def do_DELETE(self):
            self.send(405 if self.path == "/mcp" else 404)

        def do_POST(self):
            if self.path != "/mcp":
                self.send(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                size = -1
            if size < 0 or size > MAX_BODY:
                self.send(413)
                return
            try:
                message = json.loads(self.rfile.read(size))
            except ValueError:
                message = None
            if not isinstance(message, dict):
                self.send(400, json.dumps({"jsonrpc": "2.0", "id": None,
                                           "error": {"code": -32700, "message": "parse error"}}).encode())
                return
            reply = answer(message, tools)
            if reply is None:
                self.send(202)
            else:
                self.send(200, json.dumps(reply).encode())

    return Handler


def main() -> None:
    tools = load_tools(os.environ["TOOLS_FILE"], os.environ["WRITE_TOOLS"].split())
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), handler(tools))
    print(f"finance-stub result=started tools={len(tools)}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
