"""No snippet annotations on the ingress controllers (task 9.8 of effort
0004).

Both controllers refuse snippet annotations (allow-snippet-annotations
"false") and each annotation above the risk level High (the snippets are the
Critical ones, docs/user-guide/nginx-configuration/annotations-risk.md of
ingress-nginx v1.15.1). With them off, the webhook of the controller refuses
an Ingress that has one (CheckIngress in internal/ingress/controller/
controller.go), so a manifest with one would fail its apply: no file under
kubernetes/ has one. The Ingresses that had one use standard annotations
(test_embed_hosts.py, security/tests/test_wazuh_dashboard_access.py).
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CONTROLLERS = {
    "ingress-nginx-internal": ROOT / "kubernetes/apps/networking/ingress-nginx-internal/app/helmrelease.yaml",
    "ingress-nginx": ROOT / "kubernetes/apps/networking/ingress-nginx/app/helmrelease.yaml",
}
# Each snippet annotation of v1.15.1 (annotations-risk.md: configuration-,
# server-, auth-, modsecurity- and stream-snippet), and any later one.
SNIPPET = re.compile(r"nginx\.ingress\.kubernetes\.io/[a-z-]*snippet")


@pytest.mark.parametrize("name", sorted(CONTROLLERS))
def test_the_controller_refuses_snippets_and_critical_annotations(name):
    release = yaml.safe_load(CONTROLLERS[name].read_text())
    assert release["spec"]["chart"]["spec"]["chart"] == "ingress-nginx"
    controller = release["spec"]["values"]["controller"]
    # The value of the chart that writes the same key into the ConfigMap
    # (controller.allowSnippetAnnotations): absent or false.
    assert controller.get("allowSnippetAnnotations", False) in (False, "false")
    config = controller["config"]
    assert config["allow-snippet-annotations"] == "false"
    assert config["annotations-risk-level"] == "High"
    # No snippet of the admin either (http-, server-, location-, main- and
    # stream-snippet of the ConfigMap).
    assert not [key for key in config if key.endswith("-snippet")]


def test_no_manifest_has_a_snippet_annotation():
    found = []
    for path in sorted((ROOT / "kubernetes").rglob("*")):
        if not path.is_file() or ".sops." in path.name or path.suffix not in (".yaml", ".yml", ".json"):
            continue
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if SNIPPET.search(line):
                found.append(f"{path.relative_to(ROOT)}:{number}")
    assert not found, found
