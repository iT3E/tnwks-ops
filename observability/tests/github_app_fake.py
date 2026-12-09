"""A fake GitHub API for the token jobs of an App, and its helpers (moved from
test_main_github_token.py, removed with the main agent on 2026-12-09)."""

import base64
import http.server
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

REPOSITORY = "iT3E/tnwks-ops"


INSTALLED = {
    "metadata": "read",
    "contents": "write",
    "pull_requests": "write",
    "actions": "read",
    "issues": "write",
}


PERMISSIONS = {
    "metadata": "read",
    "contents": "read",
    "pull_requests": "read",
    "actions": "read",
    "issues": "read",
}


needs_openssl = pytest.mark.skipif(
    shutil.which("openssl") is None and not os.environ.get("CI"), reason="no openssl here"
)


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def openssl(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["openssl", *args], input=data, capture_output=True, check=True).stdout


@pytest.fixture(scope="module")
def keys(tmp_path_factory) -> dict[str, Path]:
    """Throwaway keys: the forms that pass and the forms that fail."""
    d = tmp_path_factory.mktemp("keys")
    made = {
        "rsa2048": openssl(
            "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-outform", "PEM"
        ),
        "rsa1024": openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:1024"),
        "ec": openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"),
    }
    # The form the code host gives: PKCS#1, "BEGIN RSA PRIVATE KEY", with
    # CRLF line ends as a download on Windows can have.
    made["rsa-pkcs1-crlf"] = openssl("rsa", "-traditional", data=made["rsa2048"]).replace(
        b"\n", b"\r\n"
    )
    made["with-passphrase"] = openssl("pkey", "-aes256", "-passout", "pass:x", data=made["rsa2048"])
    made["public"] = openssl("pkey", "-pubout", data=made["rsa2048"])
    # The markers of a key around text that is no key. The line is built
    # here, so the secret scan does not read it as a key.
    marker = b"PRIVATE KEY-----\n"
    made["junk"] = b"-----BEGIN " + marker + b"not a key\n-----END " + marker
    made["rsa2048-b"] = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
    out = {}
    for name, data in made.items():
        out[name] = d / f"{name}.pem"
        out[name].write_bytes(data)
    return out


TOKEN = "ghs_" + "T" * 36


MARKER = "a-body-the-job-never-prints"


KUBE_MEDIA = {
    "application/json",
    "application/yaml",
    "application/vnd.kubernetes.protobuf",
    "application/*",
    "*/*",
}


class Fake:
    """The API of the code host and the API server, in one server."""

    def __init__(self, public: bytes, tmp: Path) -> None:
        self.public = public
        self.tmp = tmp
        self.calls: list[tuple[str, str, dict, dict]] = []
        self.install = {
            "id": 42,
            "permissions": dict(INSTALLED),
            "repository_selection": "selected",
        }
        self.token = {
            "token": TOKEN,
            "permissions": dict(PERMISSIONS),
            "repositories": [{"full_name": REPOSITORY}],
            "repository_selection": "selected",
        }
        self.life = 3600
        self.status: dict[str, int] = {}

    def check_jwt(self, auth: str) -> bool:
        head, body, sig = auth.removeprefix("Bearer ").split(".")
        pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        claims = json.loads(pad(body))
        if json.loads(pad(head)) != {"alg": "RS256", "typ": "JWT"}:
            return False
        if claims["iss"] != "123456" or not 0 < claims["exp"] - claims["iat"] <= 600:
            return False
        if claims["iat"] > time.time():
            return False
        pub = self.tmp / "pub.pem"
        pub.write_bytes(self.public)
        sigf = self.tmp / "sig"
        sigf.write_bytes(pad(sig))
        done = subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", str(pub), "-signature", str(sigf)],
            input=f"{head}.{body}".encode(),
            capture_output=True,
            check=False,
        )
        return done.returncode == 0

    def handler(self):
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, code: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_any(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                fake.calls.append((method, self.path, dict(self.headers), body))
                path = self.path
                auth = self.headers.get("Authorization", "")
                for key, code in fake.status.items():
                    if key in path:
                        return self.answer(code, {"message": MARKER})
                if path.startswith("/api/"):
                    # As the real API server: 406 for an Accept that it can
                    # not serve, and 415 for a body that is not JSON. It
                    # gets no header of the code host either.
                    accept = {
                        a.split(";")[0].strip()
                        for a in self.headers.get("Accept", "*/*").split(",")
                    }
                    if not accept & KUBE_MEDIA:
                        return self.answer(406, {"message": MARKER})
                    if (
                        method == "PUT"
                        and self.headers.get("Content-Type", "").split(";")[0] != "application/json"
                    ):
                        return self.answer(415, {"message": MARKER})
                    if any(k.lower().startswith("x-github") for k in self.headers):
                        return self.answer(400, {"message": MARKER})
                if path == f"/repos/{REPOSITORY}/installation" and method == "GET":
                    if not fake.check_jwt(auth):
                        return self.answer(401, {"message": MARKER})
                    return self.answer(200, fake.install)
                if path == "/app/installations/42/access_tokens" and method == "POST":
                    if not fake.check_jwt(auth):
                        return self.answer(401, {"message": MARKER})
                    until = time.gmtime(time.time() + fake.life)
                    return self.answer(
                        201,
                        {**fake.token, "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", until)},
                    )
                if (
                    path == "/api/v1/namespaces/agents-main/secrets/github-mcp-app-token"
                    and method == "PUT"
                ):
                    if auth != "Bearer sa-token":
                        return self.answer(401, {})
                    return self.answer(200, body)
                return self.answer(404, {"message": MARKER})

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

            def do_PUT(self):
                self.handle_any("PUT")

        return H
