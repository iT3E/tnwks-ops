"""The parts that the extension Job and the audit Job of the photo archive share.

- The AWS session of the Job, read from the files of its mounted Secret (the
  refresher of ../archive-credentials writes a new one each 30 minutes, so it
  is read again for each request).
- A small S3 client: Signature Version 4 with the Python standard library, in
  the form of kubernetes/apps/security/trail-copy/app/scripts/trail_copy.py.
  Virtual-hosted requests, so each host is the one of a bucket, the host
  names of the network policies. Only the calls the two Jobs make.
- The push of a group of gauges to the Pushgateway.

The contract is ../README.md. Nothing here prints a credential: an error of
S3 is logged as its status, its code and its message, never its whole body.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import http.client
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UTC = datetime.UTC
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
STS_KEYS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_REGION")
PLACEHOLDER = "pending"
# The tries of one request, and the answers that a later try can change:
# throttling (429, 503 SlowDown) and the faults of the server.
TRIES = 4
BACKOFF_SECONDS = 1
BACKOFF_CAP_SECONDS = 20
RETRY_CODES = (429, 500, 502, 503, 504)
TIMEOUT = 60


class SessionError(RuntimeError):
    """The session files hold the placeholder, or are not there."""


class S3Error(RuntimeError):
    """An S3 request that failed. `status` is the HTTP status (0 with no answer), `code` the
    S3 error code, such as AccessDenied or NoSuchObjectLockConfiguration."""

    def __init__(self, status: int, code: str, text: str):
        super().__init__(text)
        self.status = status
        self.code = code


def read_session(sts_dir: str) -> dict:
    """The session of the Job, from the files of its Secret."""
    values = {}
    for key in STS_KEYS:
        try:
            with open(os.path.join(sts_dir, key)) as f:
                values[key] = f.read().strip()
        except OSError as error:
            raise SessionError(f"the session file {key} can not be read: {error.strerror}") from None
    if any(values[key] in ("", PLACEHOLDER) for key in STS_KEYS[:3]):
        raise SessionError(f"the session in {sts_dir} is a placeholder: the refresher has not run yet")
    return {"access_key": values["AWS_ACCESS_KEY_ID"], "secret_key": values["AWS_SECRET_ACCESS_KEY"],
            "token": values["AWS_SESSION_TOKEN"], "region": values["AWS_REGION"] or "us-west-2"}


# --- Signature Version 4 ---


def quote(text: str, safe: str = "") -> str:
    return urllib.parse.quote(text, safe=safe + "-_.~")


def canonical_query(query: dict) -> str:
    return "&".join(f"{quote(key)}={quote(value)}" for key, value in sorted(query.items()))


def signed_headers(method: str, host: str, path: str, query: dict, region: str, creds: dict,
                   now: datetime.datetime, body: bytes = b"", extra: dict | None = None) -> dict:
    """The headers of one S3 request, with its Authorization."""
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    payload = hashlib.sha256(body).hexdigest() if body else EMPTY_SHA256
    headers = {"host": host, "x-amz-content-sha256": payload, "x-amz-date": amz_date}
    if creds.get("token"):
        headers["x-amz-security-token"] = creds["token"]
    headers.update({key.lower(): value for key, value in (extra or {}).items()})
    names = ";".join(sorted(headers))
    canonical = "\n".join([
        method,
        quote(path, safe="/"),
        canonical_query(query),
        "".join(f"{key}:{headers[key].strip()}\n" for key in sorted(headers)),
        names,
        payload,
    ])
    scope = f"{amz_date[:8]}/{region}/s3/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = ("AWS4" + creds["secret_key"]).encode()
    for part in (amz_date[:8], region, "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={creds['access_key']}/{scope}, SignedHeaders={names}, Signature={signature}"
    )
    return headers


def s3_error(body: bytes) -> tuple[str, str]:
    """The code and the message of an S3 error body. Not the rest: some have the key ID."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return "", ""
    return root.findtext("Code") or "", root.findtext("Message") or ""


def text(element, name: str) -> str:
    return element.findtext(f"{S3_NS}{name}") or ""


def parse_time(value: str) -> datetime.datetime:
    """An S3 time (ISO 8601, with Z or an offset, with or without fractions)."""
    return datetime.datetime.fromisoformat(value).astimezone(UTC)


def s3_time(when: datetime.datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class S3:
    """The calls of the two Jobs on one bucket. `session` gives the credentials for each try."""

    def __init__(self, bucket: str, region: str, session, opener=urllib.request.urlopen,
                 sleep=time.sleep, jitter=random.random, now=lambda: datetime.datetime.now(UTC)):
        self.host = f"{bucket}.s3.{region}.amazonaws.com"
        self.region = region
        self.session = session
        self.opener = opener
        self.sleep = sleep
        self.jitter = jitter
        self.now = now
        self.requests = 0

    def request(self, method: str, path: str, query: dict, body: bytes = b"",
                headers: dict | None = None) -> bytes:
        url = f"https://{self.host}{quote(path, safe='/')}"
        if query:
            url += "?" + canonical_query(query)
        for attempt in range(TRIES):
            self.requests += 1
            # Signed again for each try: the signature has the time of its request, and the
            # refresher can have written a new session.
            signed = signed_headers(method, self.host, path, query, self.region, self.session(),
                                    self.now(), body, headers)
            req = urllib.request.Request(url, data=body or None, method=method, headers=signed)
            try:
                with self.opener(req, timeout=TIMEOUT) as answer:
                    return answer.read()
            except urllib.error.HTTPError as error:
                try:
                    data = error.read()
                except (OSError, http.client.HTTPException):
                    data = b""
                code, message = s3_error(data)
                problem = S3Error(error.code, code, f"S3 answered {error.code} {code}: {message} for {method} {path}")
                if error.code not in RETRY_CODES:
                    raise problem from None
            except (OSError, http.client.HTTPException) as error:
                reason = error.reason if isinstance(error, urllib.error.URLError) else error
                problem = S3Error(0, type(reason).__name__, f"S3 did not answer for {method} {path}: {reason}")
            if attempt + 1 == TRIES:
                raise problem
            wait = self.jitter() * min(BACKOFF_CAP_SECONDS, BACKOFF_SECONDS * 2 ** attempt)
            print(f"S3: {problem}, try {attempt + 2} of {TRIES} in {wait:.1f} s", file=sys.stderr, flush=True)
            self.sleep(wait)
        raise AssertionError("not reached")

    def versions(self, prefix: str):
        """Each version and delete marker under a prefix, in the order of S3 (ListObjectVersions)."""
        key_marker = version_marker = ""
        while True:
            query = {"versions": "", "prefix": prefix}
            if key_marker:
                query["key-marker"] = key_marker
            if version_marker:
                query["version-id-marker"] = version_marker
            root = ET.fromstring(self.request("GET", "/", query))
            for item in root:
                kind = item.tag.removeprefix(S3_NS)
                if kind not in ("Version", "DeleteMarker"):
                    continue
                yield {"key": text(item, "Key"), "version_id": text(item, "VersionId"),
                       "delete_marker": kind == "DeleteMarker", "is_latest": text(item, "IsLatest") == "true"}
            if text(root, "IsTruncated") != "true":
                return
            key_marker, version_marker = text(root, "NextKeyMarker"), text(root, "NextVersionIdMarker")
            if not key_marker:
                raise S3Error(0, "BadList", f"a truncated list of {prefix} with no next marker")

    def retention(self, key: str, version_id: str) -> tuple[str, datetime.datetime] | None:
        """The mode and the retain-until date of a version, or None with no retention."""
        try:
            body = self.request("GET", "/" + key, {"retention": "", "versionId": version_id})
        except S3Error as error:
            if error.code == "NoSuchObjectLockConfiguration":
                return None
            raise
        root = ET.fromstring(body)
        mode, until = text(root, "Mode"), text(root, "RetainUntilDate")
        if not until:
            return None
        return mode, parse_time(until)

    def put_retention(self, key: str, version_id: str, mode: str, until: datetime.datetime) -> None:
        """PutObjectRetention. Object Lock requests carry Content-MD5."""
        body = (f'<Retention xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Mode>{mode}</Mode>'
                f"<RetainUntilDate>{s3_time(until)}</RetainUntilDate></Retention>").encode()
        md5 = base64.b64encode(hashlib.md5(body, usedforsecurity=False).digest()).decode()
        self.request("PUT", "/" + key, {"retention": "", "versionId": version_id}, body,
                     {"content-md5": md5, "content-type": "application/xml"})

    def keys(self, prefix: str, delimiter: str = "") -> tuple[list[str], list[str]]:
        """The keys and the common prefixes under a prefix (ListObjectsV2)."""
        keys, prefixes, token = [], [], ""
        while True:
            query = {"list-type": "2", "prefix": prefix}
            if delimiter:
                query["delimiter"] = delimiter
            if token:
                query["continuation-token"] = token
            root = ET.fromstring(self.request("GET", "/", query))
            keys += [text(item, "Key") for item in root.iter(f"{S3_NS}Contents")]
            prefixes += [text(item, "Prefix") for item in root.iter(f"{S3_NS}CommonPrefixes")]
            token = text(root, "NextContinuationToken")
            if text(root, "IsTruncated") != "true" or not token:
                return keys, prefixes

    def get(self, key: str) -> bytes:
        return self.request("GET", "/" + key, {})


# --- the Pushgateway ---


def labels(values: dict) -> str:
    def esc(value) -> str:
        return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    if not values:
        return ""
    return "{" + ",".join(f'{k}="{esc(v)}"' for k, v in sorted(values.items())) + "}"


def exposition(samples: list[tuple[str, dict, float]]) -> str:
    lines, typed = [], set()
    for name, values, value in samples:
        if name not in typed:
            lines.append(f"# TYPE {name} gauge")
            typed.add(name)
        number = f"{value:g}" if isinstance(value, float) else str(int(value))
        lines.append(f"{name}{labels(values)} {number}")
    return "\n".join(lines) + "\n"


def push(url: str, group: str, samples: list[tuple[str, dict, float]], opener=None) -> None:
    """PUT: the group then holds exactly these series."""
    req = urllib.request.Request(f"{url.rstrip('/')}/metrics/job/{group}", data=exposition(samples).encode(),
                                 method="PUT", headers={"Content-Type": "text/plain; version=0.0.4"})
    with (opener or urllib.request.urlopen)(req, timeout=30) as answer:
        answer.read()
