"""The in-pod services of the edge proxy lab: a fake OIDC issuer, an echo app
and a relay in front of the sign-in server. Python standard library only.
All users, groups and names are made up, and each key is made at run time."""

import base64
import hashlib
import http.server
import json
import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.parse

WORK = os.environ.get("LAB_WORK", "/work")
HOST = os.environ.get("POD_IP", "127.0.0.1")
ISSUER_PORT = 5556
ECHO_PORT = 9000
RELAY_PORT = 4181
CONTROL_PORT = 4182
SIGNIN_PORT = int(os.environ.get("LAB_SIGNIN_PORT", "4180"))
ISSUER = f"http://127.0.0.1:{ISSUER_PORT}"
USERS = {"alice": ["lab-a"], "bob": ["lab-b"], "carol": []}
CODES, REFRESH = {}, {}  # What the issuer gave out: code or refresh token to user.
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def sign(claims):
    head = b64(json.dumps({"alg": "RS256", "kid": "lab", "typ": "JWT"}).encode())
    body = f"{head}.{b64(json.dumps(claims).encode())}"
    out = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", f"{WORK}/issuer.key"],
        input=body.encode(),
        capture_output=True,
        check=True,
    )
    return f"{body}.{b64(out.stdout)}"


def jwks():
    out = subprocess.run(
        ["openssl", "rsa", "-in", f"{WORK}/issuer.key", "-noout", "-modulus"],
        capture_output=True,
        check=True,
        text=True,
    )
    modulus = bytes.fromhex(out.stdout.strip().split("=", 1)[1])
    key = {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": "lab", "n": b64(modulus), "e": "AQAB"}
    return {"keys": [key]}


class Issuer(http.server.BaseHTTPRequestHandler):
    """The part of OpenID Connect that oauth2-proxy uses. The caller names
    the user with login_hint: there is no password, as no one signs in."""

    def log_message(self, *args):
        pass

    def reply(self, status, body=None, location=None):
        raw = json.dumps(body or {}).encode()
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/.well-known/openid-configuration":
            self.reply(
                200,
                {
                    "issuer": ISSUER,
                    "authorization_endpoint": f"{ISSUER}/authorize",
                    "token_endpoint": f"{ISSUER}/token",
                    "jwks_uri": f"{ISSUER}/keys",
                    "response_types_supported": ["code"],
                    "subject_types_supported": ["public"],
                    "id_token_signing_alg_values_supported": ["RS256"],
                },
            )
        elif url.path == "/keys":
            self.reply(200, jwks())
        elif url.path == "/authorize" and query.get("login_hint") in USERS:
            code = secrets.token_urlsafe(16)
            CODES[code] = (query["login_hint"], query.get("nonce"))
            back = urllib.parse.urlencode({"code": code, "state": query.get("state", "")})
            self.reply(302, location=f"{query['redirect_uri']}?{back}")
        else:
            self.reply(404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        form = dict(urllib.parse.parse_qsl(self.rfile.read(size).decode()))
        client = form.get("client_id")
        basic = self.headers.get("Authorization", "")
        if not client and basic.startswith("Basic "):
            client = base64.b64decode(basic[6:]).decode().split(":", 1)[0]
        user, nonce = None, None
        if form.get("grant_type") == "authorization_code":
            user, nonce = CODES.pop(form.get("code"), (None, None))
        elif form.get("grant_type") == "refresh_token":
            user = REFRESH.get(form.get("refresh_token"))
        if not user:
            self.reply(400, {"error": "invalid_grant"})
            return
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": client,
            "sub": user,
            "iat": now,
            "exp": now + 3600,
            "email": f"{user}@lab.test",
            "email_verified": True,
            "groups": USERS[user],
        }
        if nonce:
            claims["nonce"] = nonce
        again = secrets.token_urlsafe(16)
        REFRESH[again] = user
        self.reply(
            200,
            {
                "token_type": "Bearer",
                "expires_in": 3600,
                "access_token": secrets.token_urlsafe(16),
                "refresh_token": again,
                "id_token": sign(claims),
            },
        )


def read_head(stream):
    """The start line and the headers as they are on the wire, or None."""
    line = stream.readline(65536)
    if not line.strip():
        return None
    headers = []
    for row in iter(lambda: stream.readline(65536), b""):
        if not row.strip():
            break
        name, _, value = row.decode("latin-1").partition(":")
        headers.append((name, value.strip()))
    return line.decode("latin-1").split(), headers


def is_identity(name):
    """True for X-Auth-Request-* and for a name that an app may read as it."""
    return "auth-request" in name.lower().replace("_", "-").replace(".", "-")


class Echo:
    """The app. It logs each request that reaches it: the raw target, the lab
    id and the identity headers, never a cookie."""

    lock = threading.Lock()

    def __init__(self, conn):
        try:
            with conn:
                conn.settimeout(120)
                stream = conn.makefile("rwb")
                for head in iter(lambda: read_head(stream), None):
                    if len(head[0]) < 3 or not self.answer(stream, *head):
                        break
        except OSError:
            pass

    def answer(self, stream, start, headers):
        plain = {name.lower(): value for name, value in headers}
        record = {
            "id": plain.get("x-lab-id", ""),
            "target": start[1],
            "identity": [[name, value] for name, value in headers if is_identity(name)],
        }
        with self.lock, open(f"{WORK}/echo.log", "a", encoding="utf-8") as log:
            log.write(json.dumps(record) + "\n")
        size = int(plain.get("content-length") or 0)
        if size:
            stream.read(size)
        if plain.get("upgrade", "").lower() == "websocket":
            self.websocket(stream, plain.get("sec-websocket-key", ""))
            return False
        stream.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 5\r\n\r\necho\n")
        stream.flush()
        return True

    @staticmethod
    def websocket(stream, key):
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest())
        stream.write(
            b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n"
        )
        stream.flush()
        head = stream.read(2)
        if len(head) < 2:
            return
        size = head[1] & 0x7F  # The test sends one short masked text frame.
        mask = stream.read(4)
        data = bytes(byte ^ mask[i % 4] for i, byte in enumerate(stream.read(size)))
        stream.write(bytes([0x81, len(data)]) + data)
        stream.flush()


def shut(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def serve(host, port, handler):
    """Listen, and run handler(conn) in a thread for each connection. The
    socket comes back: shut() and close() on it end the service."""
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(64)

    def accept():
        try:
            for conn, _ in iter(sock.accept, None):
                threading.Thread(target=handler, args=(conn,), daemon=True).start()
        except OSError:
            pass

    threading.Thread(target=accept, daemon=True).start()
    return sock


class Relay:
    """A TCP relay to oauth2-proxy. One line on the control port sets its
    mode, and the answer comes when the mode is in force: ok, refuse (the
    port is closed) or error (each request gets a 500)."""

    def __init__(self):
        self.sock = None
        self.conns = set()
        self.lock = threading.Lock()
        self.set("ok")

    def control(self, conn):
        with conn, conn.makefile("rw", encoding="utf-8") as stream:
            mode = stream.readline().strip()
            if mode in ("ok", "refuse", "error"):
                self.set(mode)
                stream.write(f"{mode}\n")

    def set(self, mode):
        if self.sock:
            shut(self.sock)
            self.sock.close()
            self.sock = None
        with self.lock:
            for conn in self.conns:
                shut(conn)
            self.conns.clear()
        if mode != "refuse":
            self.sock = serve(HOST, RELAY_PORT, self.fail if mode == "error" else self.forward)

    @staticmethod
    def fail(conn):
        with conn, conn.makefile("rwb") as stream:
            if read_head(stream):
                stream.write(b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")

    def forward(self, conn):
        try:
            back = socket.create_connection(("127.0.0.1", SIGNIN_PORT), 5)
        except OSError:
            conn.close()
            return
        back.settimeout(None)
        with conn, back:
            with self.lock:
                self.conns.update((conn, back))
            other = threading.Thread(target=self.copy, args=(back, conn), daemon=True)
            other.start()
            self.copy(conn, back)
            other.join()
            with self.lock:
                self.conns.difference_update((conn, back))

    @staticmethod
    def copy(source, target):
        try:
            for data in iter(lambda: source.recv(65536), b""):
                target.sendall(data)
        except OSError:
            pass
        shut(source)
        shut(target)


def main():
    serve(HOST, ECHO_PORT, Echo)
    serve("127.0.0.1", CONTROL_PORT, Relay().control)
    print("services: the echo app and the relay are up", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", ISSUER_PORT), Issuer).serve_forever()


if __name__ == "__main__":
    main()
