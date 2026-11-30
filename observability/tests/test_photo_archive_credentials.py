"""The credential refresher of the photo archive keeps its contract.

kubernetes/apps/photo-archive/archive-credentials runs the script of the
security refresher (security/tests/test_aws_credentials.py tests the script)
with three entries. Its manifests name the same Secrets, Leases and
certificates, and its CronJob has the helper of the security refresher.
"""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/photo-archive/archive-credentials/app"
SECURITY = ROOT / "kubernetes/apps/security/aws-credentials/app"
JOBS = ("upload", "extend", "audit")


def documents(path):
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc]


def container_of(path):
    (cronjob,) = documents(path)
    (container,) = cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    return cronjob, container


def sessions():
    cronjob, container = container_of(APP / "cronjob.yaml")
    env = {item["name"]: item.get("value") for item in container["env"]}
    return cronjob, container, json.loads(env["SESSIONS"])


def test_one_entry_for_each_role_with_the_settings_of_the_contract():
    _, _, entries = sessions()
    assert [e["name"] for e in entries] == list(JOBS)
    for e in entries:
        upper = e["name"].upper()
        assert e["profile_arn"] == f"${{RA_PHOTO_ARCHIVE_{upper}_PROFILE_ARN}}"
        assert e["role_arn"] == f"${{RA_PHOTO_ARCHIVE_{upper}_ROLE_ARN}}"
        assert e["secret"] == f"photo-archive-{e['name']}-sts"
        assert e["lease"] == f"photo-archive-{e['name']}-certificate"


def test_the_manifests_name_the_same_secrets_and_leases():
    _, _, entries = sessions()
    secrets = {doc["metadata"]["name"] for doc in documents(APP / "secret-sts.yaml")}
    leases = {doc["metadata"]["name"] for doc in documents(APP / "lease.yaml")}
    assert {e["secret"] for e in entries} == secrets
    assert {e["lease"] for e in entries} == leases
    for doc in documents(APP / "secret-sts.yaml"):
        assert doc["metadata"]["annotations"] == {"kustomize.toolkit.fluxcd.io/ssa": "IfNotPresent"}
        assert set(doc["stringData"]) == {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                                          "AWS_REGION"}
    role = next(doc for doc in documents(APP / "rbac.yaml") if doc["kind"] == "Role")
    by_resource = {rule["resources"][0]: rule for rule in role["rules"]}
    assert set(by_resource["secrets"]["resourceNames"]) == secrets
    assert set(by_resource["leases"]["resourceNames"]) == leases
    for rule in role["rules"]:
        assert rule["verbs"] == ["get", "patch"]


def test_each_entry_reads_a_mounted_certificate():
    cronjob, container, entries = sessions()
    mounts = {m["mountPath"]: m["name"] for m in container["volumeMounts"]}
    volumes = {v["name"]: v for v in cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]["volumes"]}
    names = {volumes[mounts[e["certificate"]]]["secret"]["secretName"] for e in entries}
    assert names == {f"photo-archive-{job}-certificate" for job in JOBS}


def test_the_script_is_the_one_of_the_security_refresher():
    (kustomization,) = documents(APP / "kustomization.yaml")
    (generator,) = kustomization["configMapGenerator"]
    (entry,) = generator["files"]
    key, _, source = entry.partition("=")
    assert key == "refresh.py"
    assert (APP / source).resolve() == SECURITY / "scripts/refresh.py"


def test_the_helper_and_the_image_are_those_of_the_security_refresher():
    """Renovate moves the helper of each CronJob; the two stay the same."""
    _, ours = container_of(APP / "cronjob.yaml")
    _, theirs = container_of(SECURITY / "cronjob.yaml")
    assert ours["image"] == theirs["image"]
    pick = ("HELPER_VERSION", "HELPER_URL", "HELPER_SHA256", "SESSION_SECONDS")
    assert ({e["name"]: e.get("value") for e in ours["env"] if e["name"] in pick}
            == {e["name"]: e.get("value") for e in theirs["env"] if e["name"] in pick})
    assert ours["resources"]["limits"] == {"memory": "64Mi"}


def test_the_seed_reads_the_upload_session_only():
    seed = ROOT / "kubernetes/apps/photo-archive/archive-seed/app/cronjob.yaml"
    (cronjob,) = documents(seed)
    volumes = cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]["volumes"]
    secrets = {v["secret"]["secretName"] for v in volumes if "secret" in v}
    assert secrets == {"photo-archive-upload-sts", "photo-archive-drive"}


def test_the_refresher_reaches_roles_anywhere_and_the_api_server_only():
    (policy,) = documents(APP / "networkpolicy.yaml")
    hosts = {f["matchName"] for rule in policy["spec"]["egress"] for f in rule.get("toFQDNs", [])}
    assert hosts == {"rolesanywhere.amazonaws.com", "rolesanywhere.us-west-2.amazonaws.com"}
    entities = [e for rule in policy["spec"]["egress"] for e in rule.get("toEntities", [])]
    assert entities == ["kube-apiserver"]
