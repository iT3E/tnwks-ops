"""The inhibit of a Windows patch window, in the Alertmanager of the HelmRelease.

While WindowsPatchWindowOpen fires for the host of a site, Alertmanager holds
LanServiceUnreachable and PeerSiteUnreachable of that site, and nothing else
(kubernetes/apps/monitoring/alertmanager/app/config/alertmanager.yml, Design
Doc 0008 of the CoE, section 4.1.7). The test starts that Alertmanager with
the file as it is, with no network, posts alerts with amtool, and reads
which ones Alertmanager holds and by which alert.

Each test needs Docker. Without it a test is skipped, except in CI, where it
fails.
"""

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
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
