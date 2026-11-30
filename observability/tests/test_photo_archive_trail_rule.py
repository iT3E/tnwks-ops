"""The Loki rule on the trail stream for the photo archive bucket, and the ruler that reads it.

kubernetes/apps/security/trail-copy/rules: the alert PhotoArchiveBucketSettingsChanged
(design effort 0009, section 7, row 3). Loki has no unit test runner for its rules, so
this checks the form: the stream and the event names (as CloudTrail writes them), the
bucket from its setting with a default that matches nothing, the folder of the tenant
for the rules sidecar, and the ruler settings of the Loki of homelab-wsl-02. The rule
was also run once against a local Loki 3.6.11 with synthetic events (the pull request
of WS3 has the result).
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "kubernetes/apps/security/trail-copy/rules"
SITE = ROOT / "kubernetes/clusters/wsl-02/apps/kustomization.yaml"
# The CloudTrail event names of the design's five settings (the AWS docs, "Amazon S3
# bucket-level actions that are tracked by CloudTrail logging").
EVENTS = {"PutBucketPolicy", "DeleteBucketPolicy", "PutBucketLifecycle", "PutBucketVersioning",
          "PutBucketObjectLockConfiguration"}


def rule_configmap():
    (doc,) = [d for d in yaml.safe_load_all((RULES / "photo-archive-bucket.yaml").read_text()) if d]
    return doc


def test_the_configmap_is_one_the_rules_sidecar_of_loki_takes():
    doc = rule_configmap()
    assert doc["kind"] == "ConfigMap" and doc["metadata"]["namespace"] == "monitoring"
    assert "loki_rule" in doc["metadata"]["labels"]
    # auth_enabled is false: the tenant of each request is "fake".
    assert doc["metadata"]["annotations"]["k8s-sidecar-target-directory"] == "fake"
    kustomization = yaml.safe_load((RULES / "kustomization.yaml").read_text())
    assert kustomization["resources"] == ["./photo-archive-bucket.yaml"]


def test_the_rule_selects_the_events_of_the_archive_bucket_on_the_trail():
    (data,) = rule_configmap()["data"].values()
    (group,) = yaml.safe_load(data)["groups"]
    (rule,) = group["rules"]
    assert rule["alert"] == "PhotoArchiveBucketSettingsChanged"
    expr = rule["expr"]
    assert '{security_stream="cloudtrail"}' in expr
    assert '| eventSource = "s3.amazonaws.com"' in expr
    names = set(re.search(r'eventName =~ "([^"]+)"', expr)[1].split("|"))
    assert EVENTS <= names
    # The bucket by its setting, with a default that is no bucket name: a cluster with no
    # setting yet builds (strict substitution) and the rule matches nothing.
    assert expr.count('"${PHOTO_ARCHIVE_BUCKET:=photo-archive-bucket-not-set}"') == 2
    assert 'bucket="requestParameters.bucketName"' in expr
    # Longer than the 2 hours that a line of the stream can come late.
    assert "[3h]" in expr
    assert rule["labels"] == {"severity": "warning", "k8s_cluster": "${CLUSTER_NAME}"}
    assert "{{ $labels.eventName }}" in rule["annotations"]["summary"]


def test_the_loki_of_site_2_runs_its_ruler_on_the_folder_of_the_sidecar():
    site = yaml.safe_load(SITE.read_text())
    loki = next(p["patch"] for p in site["patches"] if "name: loki\n" in p["patch"])
    outer = yaml.safe_load(loki)
    (inner,) = outer["spec"]["patches"]
    values = yaml.safe_load(inner["patch"])["spec"]["values"]
    ruler = values["loki"]["rulerConfig"]
    assert ruler["storage"] == {"type": "local", "local": {"directory": "/rules"}}
    # The sidecar's folder holds only the rules; the ruler's own files go to the volume.
    assert ruler["rule_path"].startswith("/var/loki/")
    assert ruler["alertmanager_url"] == "http://alertmanager.monitoring.svc.cluster.local:9093"
    assert "../../../apps/security/trail-copy/rules-ks.yaml" in site["resources"]
