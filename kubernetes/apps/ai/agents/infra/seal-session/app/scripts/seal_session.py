"""Give the seal of the infra agent a short session that encrypts and decrypts nothing.

Two hops (effort 0012 of tnwks-coe, contracts C3 and C4):

1. aws_signing_helper presents the certificate and gets a session of 15
   minutes as tnwks-rolesanywhere-sops-seal, which may only assume the role
   of the second hop.
2. sts:AssumeRole gives a session of one hour as iam-role-sops-seal, which has
   kms:Encrypt and kms:DescribeKey on the SOPS key. One hour is the limit of
   AWS for a role that a role assumes.

The second session goes into one Secret, as one AWS shared credentials file.
Only the Gateway container of the agent mounts it. The first session goes
nowhere. Never prints a credential value.

aws_credentials.py is the refresher of the security platform
(kubernetes/apps/security/aws-credentials/app/scripts/refresh.py): the
download of the helper, the first hop and the patch of the API server are its
functions.
"""

import base64
import datetime
import hashlib
import hmac
import sys
import urllib.error
import urllib.parse
import urllib.request
from xml.etree import ElementTree

import aws_credentials as aws

CERTIFICATE = "/certs/seal"
STS = "{https://sts.amazonaws.com/doc/2011-06-15/}"
CONTENT_TYPE = "application/x-www-form-urlencoded; charset=utf-8"


def signed_headers(creds: dict, *, method: str, host: str, query: str, body: bytes, region: str, service: str,
                   now: datetime.datetime) -> dict[str, str]:
    """The headers of one request to the path / with Signature Version 4."""
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{stamp[:8]}/{region}/{service}/aws4_request"
    headers = {"content-type": CONTENT_TYPE, "host": host, "x-amz-date": stamp}
    if creds.get("SessionToken"):
        headers["x-amz-security-token"] = creds["SessionToken"]
    names = ";".join(sorted(headers))
    lines = "".join(f"{name}:{headers[name]}\n" for name in sorted(headers))
    request = "\n".join([method, "/", query, lines, names, hashlib.sha256(body).hexdigest()])
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
    key = ("AWS4" + creds["SecretAccessKey"]).encode()
    for part in scope.split("/"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
    headers["authorization"] = (f"AWS4-HMAC-SHA256 Credential={creds['AccessKeyId']}/{scope}, "
                                f"SignedHeaders={names}, Signature={signature}")
    return headers


def assume_role(creds: dict, role_arn: str, region: str, seconds: int, now: datetime.datetime) -> dict:
    """The second hop: the credentials of role_arn, with the names of the first hop."""
    host = f"sts.{region}.amazonaws.com"
    body = urllib.parse.urlencode({
        "Action": "AssumeRole", "Version": "2011-06-15", "RoleArn": role_arn,
        "RoleSessionName": "seal-agents-infra", "DurationSeconds": str(seconds),
    }).encode()
    headers = signed_headers(creds, method="POST", host=host, query="", body=body, region=region, service="sts",
                             now=now)
    request = urllib.request.Request(f"https://{host}/", data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            answer = ElementTree.fromstring(resp.read())
    except urllib.error.HTTPError as error:
        # The code of the error only, such as AccessDenied.
        try:
            code = ElementTree.fromstring(error.read()).findtext(f"{STS}Error/{STS}Code")
        except ElementTree.ParseError:
            code = None
        raise RuntimeError(f"AssumeRole failed: status {error.code}, code {code}") from None
    found = answer.find(f"{STS}AssumeRoleResult/{STS}Credentials")
    names = ("AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration")
    values = {name: found.findtext(STS + name) if found is not None else None for name in names}
    if not all(values.values()):
        raise RuntimeError("AssumeRole gave no whole session")
    return values


def credentials_file(creds: dict) -> str:
    """One AWS shared credentials file, which sops reads (AWS_SHARED_CREDENTIALS_FILE)."""
    return ("[default]\n"
            f"aws_access_key_id = {creds['AccessKeyId']}\n"
            f"aws_secret_access_key = {creds['SecretAccessKey']}\n"
            f"aws_session_token = {creds['SessionToken']}\n")


def secret_patch(creds: dict, not_after: datetime.datetime) -> dict:
    return {
        "metadata": {"annotations": {
            "agents.home.arpa/expires": creds["Expiration"],
            "agents.home.arpa/certificate-not-after": not_after.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }},
        "data": {"credentials": base64.b64encode(credentials_file(creds).encode()).decode()},
    }


def main() -> None:
    region, namespace, secret = aws.env("AWS_REGION"), aws.env("POD_NAMESPACE"), aws.env("SECRET_NAME")
    with open(f"{CERTIFICATE}/tls.crt") as f:
        not_after = aws.certificate_not_after(f.read())
    aws.fetch_helper()
    first = aws.session({"certificate": CERTIFICATE, "profile_arn": aws.env("PROFILE_ARN"),
                         "role_arn": aws.env("ROLE_ARN")})
    now = datetime.datetime.now(datetime.UTC)
    creds = assume_role(first, aws.env("SEAL_ROLE_ARN"), region, int(aws.env("SEAL_SESSION_SECONDS")), now)
    aws.patch(f"/api/v1/namespaces/{namespace}/secrets/{secret}", secret_patch(creds, not_after))
    print(f"seal-session result=ok expires={creds['Expiration']}"
          f" certificate_ends={not_after:%Y-%m-%d} days={(not_after - now).days}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - one line for the log, and no traceback
        sys.exit(f"seal-session result=failed reason={type(error).__name__}: {error}")
