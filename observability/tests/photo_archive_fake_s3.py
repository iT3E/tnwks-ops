"""A fake of the S3 API calls of the photo archive Jobs, as an opener for urllib.

The extension and the audit Jobs (kubernetes/apps/photo-archive/archive-{extend,audit})
call S3 through kubernetes/apps/photo-archive/lib/archive_s3.py. This fake answers
those requests from memory, with the rules of S3 that the Jobs rely on: Object Lock
retention (no shorter COMPLIANCE date, Content-MD5 on each retention request) and the
cap of the bucket policy of the archive (modules/aws/photo-archive, s3_archive.tf:
DenyRetentionOverCap at 400 days). Nothing reaches a network.
"""

import base64
import datetime
import hashlib
import importlib.util
import io
import sys
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "kubernetes/apps/photo-archive/lib"
NS = "http://s3.amazonaws.com/doc/2006-03-01/"
UTC = datetime.UTC
CAP_DAYS = 400


def load(name, path):
    """A script of the photo archive, with the shared module next to it, as in the pod."""
    if str(LIB) not in sys.path:
        sys.path.insert(0, str(LIB))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def answer(body: bytes):
    response = io.BytesIO(body)
    response.__enter__ = lambda *_: response
    response.__exit__ = lambda *_: None
    return response


def error(url, code, s3_code, message="refused"):
    body = f"<Error><Code>{s3_code}</Code><Message>{message}</Message><AWSAccessKeyId>AKIDSECRETLIKE</AWSAccessKeyId></Error>"
    return urllib.error.HTTPError(url, code, s3_code, {}, io.BytesIO(body.encode()))


class Bucket:
    """One bucket: versions by key, each {version_id, delete_marker, retention, body}."""

    def __init__(self, name, now, page=2):
        self.name = name
        self.now = now
        self.page = page
        self.versions: dict[str, list[dict]] = {}
        self.objects: dict[str, bytes] = {}
        self.requests: list[tuple[str, str, dict]] = []
        self.fail: dict[tuple[str, str], tuple[int, str]] = {}

    def add(self, key, version_id, retention=None, delete_marker=False):
        self.versions.setdefault(key, []).append(
            {"version_id": version_id, "delete_marker": delete_marker, "retention": retention})

    def __call__(self, req, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        assert url.hostname == f"{self.name}.s3.us-west-2.amazonaws.com", url.hostname
        assert req.get_header("Authorization").startswith("AWS4-HMAC-SHA256 Credential=")
        path = urllib.parse.unquote(url.path)
        query = dict(urllib.parse.parse_qsl(url.query, keep_blank_values=True))
        method = req.get_method()
        self.requests.append((method, path, query))
        key = path[1:]
        failure = self.fail.get((method, key))
        if failure:
            raise error(req.full_url, *failure)
        if method == "GET" and path == "/" and "versions" in query:
            return answer(self.list_versions(query))
        if method == "GET" and path == "/" and query.get("list-type") == "2":
            return answer(self.list_objects(query))
        if "retention" in query:
            version = self.version(key, query["versionId"])
            if version is None:
                raise error(req.full_url, 404, "NoSuchVersion")
            if method == "GET":
                if version["retention"] is None:
                    raise error(req.full_url, 404, "NoSuchObjectLockConfiguration")
                mode, until = version["retention"]
                return answer(f'<Retention xmlns="{NS}"><Mode>{mode}</Mode><RetainUntilDate>'
                              f'{until:%Y-%m-%dT%H:%M:%S.000Z}</RetainUntilDate></Retention>'.encode())
            return answer(self.put_retention(req, version))
        if method == "GET":
            if key not in self.objects:
                raise error(req.full_url, 404, "NoSuchKey")
            return answer(self.objects[key])
        raise AssertionError(f"an unexpected request: {method} {req.full_url}")

    def version(self, key, version_id):
        return next((v for v in self.versions.get(key, []) if v["version_id"] == version_id), None)

    def put_retention(self, req, version):
        body = req.data
        md5 = base64.b64encode(hashlib.md5(body).digest()).decode()
        if req.get_header("Content-md5") != md5:
            raise error(req.full_url, 400, "InvalidRequest", "Content-MD5 is required")
        root = ET.fromstring(body)
        mode = root.findtext(f"{{{NS}}}Mode")
        until = datetime.datetime.fromisoformat(root.findtext(f"{{{NS}}}RetainUntilDate"))
        # DenyRetentionOverCap of the bucket policy.
        if (until - self.now).total_seconds() / 86400 > CAP_DAYS:
            raise error(req.full_url, 403, "AccessDenied", "Access Denied")
        if version["retention"] is not None:
            old_mode, old_until = version["retention"]
            if old_mode == "COMPLIANCE" and (until < old_until or mode != "COMPLIANCE"):
                raise error(req.full_url, 403, "AccessDenied", "Access Denied because object protected by object lock")
        version["retention"] = (mode, until)
        return b""

    def list_versions(self, query):
        prefix = query.get("prefix", "")
        flat = [(k, v) for k in sorted(self.versions) if k.startswith(prefix) for v in self.versions[k]]
        start = 0
        if query.get("key-marker"):
            start = next(i for i, (k, v) in enumerate(flat)
                         if (k, v["version_id"]) == (query["key-marker"], query["version-id-marker"])) + 1
        chunk = flat[start:start + self.page]
        truncated = start + self.page < len(flat)
        items = "".join(
            f'<{"DeleteMarker" if v["delete_marker"] else "Version"}><Key>{k}</Key><VersionId>{v["version_id"]}'
            f'</VersionId><IsLatest>false</IsLatest></{"DeleteMarker" if v["delete_marker"] else "Version"}>'
            for k, v in chunk)
        tail = ""
        if truncated:
            k, v = chunk[-1]
            tail = f"<NextKeyMarker>{k}</NextKeyMarker><NextVersionIdMarker>{v['version_id']}</NextVersionIdMarker>"
        return (f'<ListVersionsResult xmlns="{NS}"><IsTruncated>{str(truncated).lower()}</IsTruncated>'
                f"{tail}{items}</ListVersionsResult>").encode()

    def list_objects(self, query):
        prefix, delimiter = query.get("prefix", ""), query.get("delimiter", "")
        keys, prefixes = [], set()
        for key in sorted(self.objects):
            if not key.startswith(prefix):
                continue
            rest = key[len(prefix):]
            if delimiter and delimiter in rest:
                prefixes.add(prefix + rest.split(delimiter)[0] + delimiter)
            else:
                keys.append(key)
        body = "".join(f"<Contents><Key>{k}</Key></Contents>" for k in keys)
        body += "".join(f"<CommonPrefixes><Prefix>{p}</Prefix></CommonPrefixes>" for p in sorted(prefixes))
        return f'<ListBucketResult xmlns="{NS}"><IsTruncated>false</IsTruncated>{body}</ListBucketResult>'.encode()
