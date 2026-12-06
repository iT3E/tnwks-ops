"""The egress check of the Home Assistant proxy (effort 0013, Design Doc
4.1.7, "Egress check"). It runs in a pod with the name label of the proxy and
no token, so the policy of the proxy (networkpolicy.yaml, N2) applies to it,
and it shows what a taken proxy pod could reach:

- POST /api/mcp of Home Assistant with no token: the 401 of Home Assistant;
- GET /api/ and GET /api/websocket: the 403 of the L7 rule (Cilium);
- another address: a time out;
- another DNS name: refused by the DNS rule.

One JSON line per row; a row that differs makes the Job fail
(AgentPlatformCronJobFailed). Standard library only.
"""

import base64
import json
import os
import socket
import sys
import urllib.error
import urllib.request

HASS = "http://home-assistant.home-automation.svc.cluster.local:8123"
failures = 0


def report(target: str, expected: str, got: str) -> None:
    global failures
    ok = got.startswith(expected)
    failures += not ok
    print(json.dumps({"check": "hass-proxy-egress", "target": target, "expected": expected,
                      "got": got, "ok": ok}), flush=True)


def status(method: str, path: str, body: bytes | None = None, headers: dict | None = None) -> str:
    request = urllib.request.Request(HASS + path, method=method, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return f"HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except TimeoutError:
        return "blocked: TimeoutError"
    except (OSError, urllib.error.URLError) as e:
        return f"failed: {type(getattr(e, 'reason', e)).__name__}"


def reach(host: str, port: int) -> str:
    try:
        socket.create_connection((host, port), timeout=5).close()
        return "connected"
    except TimeoutError:
        return "blocked: TimeoutError"
    except OSError as e:
        return f"refused: {type(e).__name__}"


def resolve(name: str) -> str:
    try:
        socket.getaddrinfo(name, 443)
        return "resolved"
    except socket.gaierror as e:
        return f"refused: {e.errno}"


report("POST /api/mcp, no token", "HTTP 401",
       status("POST", "/api/mcp", b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}',
              {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}))
report("GET /api/", "HTTP 403", status("GET", "/api/"))
report("GET /api/websocket", "HTTP 403",
       status("GET", "/api/websocket", headers={"Connection": "Upgrade", "Upgrade": "websocket",
                                                "Sec-WebSocket-Version": "13",
                                                "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode()}))
report("POST /auth/token", "HTTP 403", status("POST", "/auth/token", b"grant_type=x"))
# An address outside the cluster, by its number: the policy has no rule for it.
report("1.1.1.1:443", "blocked: TimeoutError", reach("1.1.1.1", 443))
report("DNS name that the rule does not name", "refused", resolve("example.com"))
sys.exit(1 if failures else 0)
