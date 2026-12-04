"""The inhibit of a Windows patch window, in the Alertmanager of the HelmRelease.

While WindowsPatchWindowOpen fires for the host of a site, Alertmanager holds
LanServiceUnreachable and PeerSiteUnreachable of that site, and nothing else
(kubernetes/apps/monitoring/alertmanager/app/config/alertmanager.yml, Design
Doc 0008 of the CoE, section 4.1.7). The test starts that Alertmanager with
the file as it is, with no network, posts alerts with amtool, and reads
which ones Alertmanager holds and by which alert.

While WindowsPatchWindowRecent fires for a host (its window was open in the
last 25 minutes), Alertmanager holds the alerts about the scrapes of that
host that the boots of the window stop: SecurityHostUnreachable,
WindowsHostDown, SmartctlExporterDown and CoralDetectorDown, never the patch
alerts or WindowsHostRestarted.

Each test that starts Alertmanager needs Docker. Without it such a test is
skipped, except in CI, where it fails. The test that reads the inhibit rules
of the file in Python needs nothing.
"""

import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
import yaml
from test_alertmanager_routes import CONFIG, alertmanager_image
from test_hand_written_rules import docker

URL = "http://127.0.0.1:9093"
SITE_1, SITE_2 = "homelab-wsl", "homelab-wsl-02"


def exec_in(binary, name, *args):
    result = subprocess.run([binary, "exec", name, *args], capture_output=True, text=True, timeout=60,
                            check=False)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
    return result.stdout


@pytest.fixture(scope="module")
def alertmanager():
    binary = docker()
    secrets = Path(tempfile.mkdtemp(prefix="alertmanager-secrets-"))
    # Made-up values: the receivers never send, the container has no network.
    for name in ("telegram_bot_token", "healthchecks_watchdog_url", "healthchecks_delivery_url"):
        (secrets / name).write_text("http://127.0.0.1:1/none\n" if name.endswith("url") else "0:none\n")
    subprocess.run(["chmod", "-R", "a+rX", str(secrets)], check=True)
    name = f"windows-patch-inhibit-{int(time.time() * 1000)}"
    subprocess.run([
        binary, "run", "-d", "--rm", "--name", name, "--network", "none",
        "--mount", f"type=bind,src={CONFIG},dst=/etc/alertmanager/alertmanager.yml,readonly",
        "--mount", f"type=bind,src={secrets},dst=/etc/secrets,readonly",
        alertmanager_image(), "--config.file=/etc/alertmanager/alertmanager.yml",
        "--storage.path=/tmp", "--cluster.listen-address=",
    ], capture_output=True, text=True, timeout=300, check=True)
    try:
        for _ in range(60):
            ready = subprocess.run([binary, "exec", name, "wget", "-qO-", f"{URL}/-/ready"],
                                   capture_output=True, text=True, timeout=30, check=False)
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            logs = subprocess.run([binary, "logs", name], capture_output=True, text=True, check=False)
            pytest.fail(f"Alertmanager did not start: {(logs.stdout + logs.stderr)[-4000:]}")
        yield binary, name
    finally:
        subprocess.run([binary, "rm", "-f", name], capture_output=True, check=False)
        shutil.rmtree(secrets, ignore_errors=True)


def post(binary, name, labels):
    exec_in(binary, name, "amtool", f"--alertmanager.url={URL}", "alert", "add",
            *[f"{key}={value}" for key, value in labels.items()])


def held_by(binary, name):
    """{alertname/k8s_cluster/instance: [the fingerprints that hold it]}."""
    alerts = json.loads(exec_in(binary, name, "wget", "-qO-", f"{URL}/api/v2/alerts"))
    return {"/".join(a["labels"].get(k, "") for k in ("alertname", "k8s_cluster", "instance")):
            a["status"]["inhibitedBy"] for a in alerts}


def test_an_open_window_holds_the_lan_and_peer_alerts_of_its_site_only(alertmanager):
    binary, name = alertmanager
    # A window on the host of site 2, as the Prometheus of site 1 raises it.
    post(binary, name, {"alertname": "WindowsPatchWindowOpen", "severity": "none", "job": "windows-exporter",
                        "instance": "host2", "k8s_cluster": SITE_2})
    targets = [
        {"alertname": "LanServiceUnreachable", "severity": "critical", "job": "lan-bridge-probe",
         "service": "ingress", "instance": "192.0.2.2:443", "k8s_cluster": SITE_2},
        {"alertname": "PeerSiteUnreachable", "severity": "warning", "job": "peer-federate",
         "instance": "192.0.2.2:9090", "k8s_cluster": SITE_2, "source_site": SITE_2},
        # The other site: no window there.
        {"alertname": "LanServiceUnreachable", "severity": "critical", "job": "lan-bridge-probe",
         "service": "ingress", "instance": "192.0.2.1:443", "k8s_cluster": SITE_1},
        {"alertname": "PeerSiteUnreachable", "severity": "warning", "job": "peer-federate",
         "instance": "192.0.2.1:9090", "k8s_cluster": SITE_1, "source_site": SITE_1},
        # The patch alerts of the same site are never held.
        {"alertname": "WindowsPatchWindowFailed", "severity": "critical", "job": "windows-exporter",
         "instance": "host2", "k8s_cluster": SITE_2, "state": "failed"},
        {"alertname": "WindowsHostRestarted", "severity": "critical", "job": "windows-exporter",
         "instance": "host2", "k8s_cluster": SITE_2},
    ]
    for labels in targets:
        post(binary, name, labels)
    held = held_by(binary, name)
    assert held[f"LanServiceUnreachable/{SITE_2}/192.0.2.2:443"], held
    assert held[f"PeerSiteUnreachable/{SITE_2}/192.0.2.2:9090"], held
    for key in (f"LanServiceUnreachable/{SITE_1}/192.0.2.1:443", f"PeerSiteUnreachable/{SITE_1}/192.0.2.1:9090",
                f"WindowsPatchWindowFailed/{SITE_2}/host2", f"WindowsHostRestarted/{SITE_2}/host2",
                f"WindowsPatchWindowOpen/{SITE_2}/host2"):
        assert held[key] == [], (key, held)



def test_a_recent_window_of_the_site_1_host_holds_the_unreachable_alert_of_that_host_only(alertmanager):
    binary, name = alertmanager
    # 10 to 20 minutes after a window of the site 1 host, as the Prometheus of
    # site 2 raises it: the window is closed (no WindowsPatchWindowOpen), and
    # SecurityHostUnreachable still fires for the boots of the window (its
    # keep_firing_for). WindowsPatchWindowRecent holds it.
    window = {"alertname": "WindowsPatchWindowRecent", "severity": "none", "job": "windows-exporter-security",
              "instance": "host1", "k8s_cluster": SITE_1, "behind_site": SITE_1}
    post(binary, name, window)
    unreachable = {"alertname": "SecurityHostUnreachable", "severity": "warning", "job": "windows-exporter-security",
                   "behind_site": SITE_1}
    post(binary, name, {**unreachable, "instance": "host1", "k8s_cluster": SITE_1})
    # Another host of the same site, and the same host name on another site.
    post(binary, name, {**unreachable, "instance": "host3", "k8s_cluster": SITE_1})
    post(binary, name, {**unreachable, "instance": "host1", "k8s_cluster": SITE_2, "behind_site": SITE_2})
    # WindowsPatchWindowOpen alone is not its source: host4 has only that one.
    post(binary, name, {**window, "alertname": "WindowsPatchWindowOpen", "instance": "host4"})
    post(binary, name, {**unreachable, "instance": "host4", "k8s_cluster": SITE_1})
    held = held_by(binary, name)
    assert held[f"SecurityHostUnreachable/{SITE_1}/host1"], held
    assert held[f"SecurityHostUnreachable/{SITE_1}/host3"] == [], held
    assert held[f"SecurityHostUnreachable/{SITE_2}/host1"] == [], held
    assert held[f"SecurityHostUnreachable/{SITE_1}/host4"] == [], held


# The alerts of homelab-wsl about the scrapes of a Windows host that the boots
# of its window stop, with the labels of their scrape jobs (helmrelease.yaml):
# the Windows computer name as instance, the site of the host as k8s_cluster.
SCRAPE_ALERTS = (
    ("WindowsHostDown", "windows-exporter", "critical"),
    ("SmartctlExporterDown", "smartctl-exporter", "warning"),
    ("CoralDetectorDown", "coral-detector", "warning"),
)
PATCH_ALERTS = ("WindowsPatchWindowFailed", "WindowsPatchWindowLong", "WindowsPatchUnapprovedInstall",
                "WindowsHostRestarted", "WindowsWslChangedOutsideWindow")


def held(alert, sources):
    """Whether Alertmanager holds `alert` while each of `sources` fires: the
    matchers of an inhibit rule, and the same value (or no value on both) of
    each `equal` label (as security/tests/test_host_check_scrape.py)."""
    def matches(labels, matchers):
        for matcher in matchers:
            name, value = re.fullmatch(r'(\w+) = "([^"]*)"', matcher).groups()
            if labels.get(name, "") != value:
                return False
        return True

    for rule in yaml.safe_load(CONFIG.read_text())["inhibit_rules"]:
        if not matches(alert, rule["target_matchers"]):
            continue
        for source in sources:
            if matches(source, rule["source_matchers"]) and all(
                    alert.get(name, "") == source.get(name, "") for name in rule["equal"]):
                return True
    return False


def test_a_recent_window_holds_the_scrape_alerts_of_its_host_only_in_the_rules():
    # A window of the site 2 host, as the Prometheus of site 1 raises it. In
    # the window both alerts fire; in its tail of 25 minutes, the second only.
    recent = {"alertname": "WindowsPatchWindowRecent", "severity": "none", "job": "windows-exporter",
              "instance": "host2", "k8s_cluster": SITE_2}
    open_ = {**recent, "alertname": "WindowsPatchWindowOpen"}
    for alertname, job, severity in SCRAPE_ALERTS:
        down = {"alertname": alertname, "severity": severity, "job": job, "instance": "host2", "k8s_cluster": SITE_2}
        assert held(down, [open_, recent]), alertname
        assert held(down, [recent]), alertname
        # No window in the last 25 minutes: it pages.
        assert not held(down, []), alertname
        # The open window alone is not its source.
        assert not held(down, [open_]), alertname
        # The other host, and the same name on the other site.
        assert not held({**down, "instance": "host1", "k8s_cluster": SITE_1}, [open_, recent]), alertname
        assert not held({**down, "k8s_cluster": SITE_1}, [open_, recent]), alertname
    for alertname in PATCH_ALERTS:
        patch = {"alertname": alertname, "severity": "critical", "job": "windows-exporter", "instance": "host2",
                 "k8s_cluster": SITE_2}
        assert not held(patch, [open_, recent]), alertname


def test_a_recent_window_holds_the_scrape_alerts_of_its_host_in_alertmanager(alertmanager):
    binary, name = alertmanager
    # As the Prometheus of site 1 raises them: host5 in its window (both
    # sources), host6 in the tail of its window (WindowsPatchWindowRecent
    # only), host7 with no window.
    recent = {"alertname": "WindowsPatchWindowRecent", "severity": "none", "job": "windows-exporter",
              "k8s_cluster": SITE_2}
    post(binary, name, {**recent, "instance": "host5"})
    post(binary, name, {**recent, "alertname": "WindowsPatchWindowOpen", "instance": "host5"})
    post(binary, name, {**recent, "instance": "host6"})
    for alertname, job, severity in SCRAPE_ALERTS:
        for host in ("host5", "host6", "host7"):
            post(binary, name, {"alertname": alertname, "severity": severity, "job": job, "instance": host,
                                "k8s_cluster": SITE_2})
    for alertname in PATCH_ALERTS:
        post(binary, name, {"alertname": alertname, "severity": "critical", "job": "windows-exporter",
                            "instance": "host5", "k8s_cluster": SITE_2})
    held = held_by(binary, name)
    for alertname, _, _ in SCRAPE_ALERTS:
        assert held[f"{alertname}/{SITE_2}/host5"], (alertname, held)
        assert held[f"{alertname}/{SITE_2}/host6"], (alertname, held)
        assert held[f"{alertname}/{SITE_2}/host7"] == [], (alertname, held)
    for alertname in PATCH_ALERTS:
        assert held[f"{alertname}/{SITE_2}/host5"] == [], (alertname, held)
