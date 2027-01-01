"""No config calls the internal host of an app that has a name under the apex
(apex_apps in dns-sites.tf, docs/wsl/multi-site.md, "Names under the apex").

The test reads the text of each file, so it sees a URL in a setting, in a rule
and in a generated file. It skips comments, docs and tests, the hosts that an
Ingress serves, and the probe inventory, which has its own tests
(test_internal_dns_records.py)."""

import re
from pathlib import Path

import pytest
from test_internal_dns_records import INTERNAL, ROOT, apex_apps

FOLDERS = ("bin", "infrastructure", "kubernetes", "observability", "security")
SKIPPED = {
    "kubernetes/apps/monitoring/observability-evidence/app/config/inventory.json",
    "observability/generated/inventory.json",
}
# The one list of files that keep an internal host: the apps, and the reason.
EXCEPTIONS = {
    "infrastructure/terraform/environments/prod/mikrotik/dns-sites.tf": (
        {"agents", "agents-sandbox", "changedetection", "firefly", "grafana", "grafana-embed", "hass", "immich",
         "immichframe", "infra-agents", "infra-agents-sandbox", "jellyfin", "kitchen-screensaver", "lab-agents",
         "mealie-embed", "qbittorrent", "ski", "transcriber", "unifi", "wazuh"},
        "the internal router records"),
    "infrastructure/terraform/modules/aws/cognito.tf": (
        {"grafana", "hass", "immich", "oauth2"}, "the registered URLs of the internal hosts"),
    "kubernetes/clusters/wsl-02/cluster-settings.yaml": (
        {"oauth2"}, "OAUTH2_PROXY_URL, the address of the sign-in check of homelab-wsl-02"),
    "kubernetes/apps/ai/agents/lab/agent/app/networkpolicy.yaml": (
        {"oauth2"}, "the DNS rule for OAUTH2_PROXY_URL"),
    "kubernetes/apps/networking/envoy-gateway/admission/policy.yaml": (
        {"oauth2"}, "the sign-in address of the internal hosts on the new edge"),
    "kubernetes/apps/ai/agents/household/agent/app/kustomization.yaml": (
        {"agents"}, "the allowed origin of the internal host, which still serves the UI"),
    "kubernetes/apps/ai/agents/infra/agent/config/openclaw.json": (
        {"ski"}, "the one site inside that the browser of the agent may open"),
    "kubernetes/apps/ai/agents/infra/agent/config/openclaw-port.json": (
        {"ski"}, "the copy of openclaw.json with its own port"),
    "kubernetes/apps/ai/agents/infra/fetch-proxy/app/envoy.yaml": (
        {"ski"}, "the route for the site that openclaw.json names"),
    "kubernetes/apps/ai/agents/infra/agent/app/kustomization.yaml": (
        {"infra-agents", "infra-agents-sandbox"},
        "the allowed origin of the internal host, which still serves the UI, and the one origin of its widgets"),
    "kubernetes/apps/ai/agents/lab/agent/app/kustomization.yaml": (
        {"lab-agents"}, "the allowed origin of the internal host, which still serves the UI"),
}
DOMAIN = rf"(?:{re.escape(INTERNAL)}|\$\{{{{?(?:INTERNAL|CLUSTER)_DOMAIN\}}}}?)"


def patterns(apps) -> tuple[re.Pattern, re.Pattern]:
    """A call of the internal host of an app, and the line of an Ingress host."""
    host = rf"({'|'.join(map(re.escape, sorted(apps, key=len, reverse=True)))})\.{DOMAIN}"
    return (re.compile(rf"(?:%2F|(?<![A-Za-z0-9_.%-])){host}", re.IGNORECASE),
            re.compile(rf"\s*- (?:host: )?(?:&\w+ )?[\"']?{host}[\"']?\s*"))


def callers(text: str, apps) -> set[str]:
    call, ingress_host = patterns(apps)
    return {app for line in text.splitlines()
            if not line.lstrip().startswith(("#", "//")) and not ingress_host.fullmatch(line)
            for app in call.findall(line)}


def files():
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).rglob("*")):
            name = path.relative_to(ROOT).as_posix()
            if (path.is_file() and path.suffix != ".md" and ".sops." not in path.name and name not in SKIPPED
                    and not {"tests", ".terraform", "__pycache__", "node_modules"} & set(path.relative_to(ROOT).parts)):
                yield name, path


def read(path: Path) -> str:
    return path.read_bytes().decode(errors="ignore")


def test_no_config_calls_the_internal_host_of_an_app_with_a_name_under_the_apex():
    apps = apex_apps()
    found = {name: apps_of_file for name, path in files() if (apps_of_file := callers(read(path), apps))}
    assert found == {name: apps_of_file for name, (apps_of_file, _) in EXCEPTIONS.items()}


@pytest.mark.parametrize("line, found", [
    ("  url: https://app.${INTERNAL_DOMAIN}/x", True),
    ("  url: https://app.${CLUSTER_DOMAIN}", True),
    (f"  url: https://app.{INTERNAL}", True),
    ("LINK = f'https://app.${{INTERNAL_DOMAIN}}/d/'", True),
    ("  url: https://a.test/?to=https%3A%2F%2Fapp.${INTERNAL_DOMAIN}%2Fx", True),
    ("    - app.${INTERNAL_DOMAIN}:8555", True),
    ("    - matchName: app.${INTERNAL_DOMAIN}", True),
    ("  url: https://app.${SECRET_DOMAIN}/x", False),
    ("  url: https://my-app.${INTERNAL_DOMAIN}", False),
    ("    - host: &host app.${INTERNAL_DOMAIN}", False),
    ("    - app.${INTERNAL_DOMAIN}", False),
    ("  # https://app.${INTERNAL_DOMAIN}", False),
])
def test_a_call_is_found(line, found):
    assert callers(line, {"app"}) == ({"app"} if found else set())
