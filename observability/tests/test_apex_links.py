"""The address that an app gives out for itself is its name under the apex, and
the router has a record of that name (apex_apps in dns-sites.tf,
docs/wsl/multi-site.md, "Names under the apex")."""

import re
from pathlib import Path

import pytest
from test_internal_dns_records import apex_apps

APPS = Path(__file__).resolve().parents[2] / "kubernetes/apps"
ALERTMANAGER = APPS / "monitoring/alertmanager/app"
LINKS = {
    "alertmanager": (ALERTMANAGER / "helmrelease.yaml", "--web.external-url="),
    "prometheus": (APPS / "monitoring/kube-prometheus-stack/app/helmrelease.yaml", "externalUrl: "),
    "radarr": (APPS / "media/radarr/app/helmrelease.yaml", "RADARR__APPLICATION_URL: "),
    "sonarr": (APPS / "media/sonarr/app/helmrelease.yaml", "SONARR__APPLICATION_URL: "),
}


@pytest.mark.parametrize("app", LINKS)
def test_the_link_of_an_app_is_its_name_under_the_apex(app):
    path, key = LINKS[app]
    assert re.findall(re.escape(key) + r'"?(https://[^"/\s]+)', path.read_text()) == [f"https://{app}.${{SECRET_DOMAIN}}"]
    assert app in apex_apps()


def test_the_grafana_link_of_a_message_has_a_record():
    """telegram.tmpl makes it from the external URL of Alertmanager."""
    template = (ALERTMANAGER / "config/telegram.tmpl").read_text()
    (host,) = re.findall(r'"\^https://alertmanager\\\\\." "https://([a-z.]+)\." \$\.ExternalURL', template)
    assert host == "grafana.internal" or (host == "grafana" and "grafana" in apex_apps())
