"""The egress check of the calendar proxy of the household (tnwks-coe effort
0014, Design Doc 4.1.2, "Egress check"). It runs in a pod with the name
label of the proxy and no key, so the policy of the proxy
(networkpolicy.yaml) applies to it, and it shows what a taken proxy pod
could reach:

- www.googleapis.com and oauth2.googleapis.com on 443: a TLS
  handshake with a checked certificate;
- another address: a time out;
- another DNS name, also one of Google: refused by the DNS rule.

One JSON line per row; a row that differs makes the Job fail
(AgentPlatformCronJobFailed). Standard library only. It sends no request
to Google, only the handshake.
"""

import json
import socket
import ssl
import sys

failures = 0


def report(target: str, expected: str, got: str) -> None:
    global failures
    ok = got.startswith(expected)
    failures += not ok
    print(json.dumps({"check": "calendar-mcp-egress", "target": target, "expected": expected,
                      "got": got, "ok": ok}), flush=True)


def tls(host: str) -> str:
    context = ssl.create_default_context()
    # No TLS 1.0 or 1.1 (CodeQL py/insecure-protocol); Google serves 1.3.
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        with socket.create_connection((host, 443), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=host) as conn:
                return f"TLS {conn.version()}"
    except TimeoutError:
        return "blocked: TimeoutError"
    except socket.gaierror as e:
        return f"refused: {e.errno}"
    except (OSError, ssl.SSLError) as e:
        return f"failed: {type(e).__name__}"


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


report("www.googleapis.com:443", "TLS", tls("www.googleapis.com"))
report("oauth2.googleapis.com:443", "TLS", tls("oauth2.googleapis.com"))
# An address outside the cluster, by its number: the policy has no rule for it.
report("1.1.1.1:443", "blocked: TimeoutError", reach("1.1.1.1", 443))
# A Google name that the rule does not name (the hosted Calendar MCP server,
# no longer used), and another name.
report("DNS name of Google that the rule does not name", "refused", resolve("calendarmcp.googleapis.com"))
report("DNS name that the rule does not name", "refused", resolve("example.com"))
sys.exit(1 if failures else 0)
