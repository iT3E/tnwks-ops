"""Build bounded observability inventory from the existing failover catalogue."""

import json
import re
import shutil
import subprocess
from ipaddress import ip_address, ip_network
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def databases(sites):
    """Use each cluster's selected Flux graph, including database-only apps."""
    result = []
    for site in sites:
        command = (["kustomize", "build"] if shutil.which("kustomize")
                   else ["kubectl", "kustomize"])
        rendered = subprocess.run(command + ["--load-restrictor=LoadRestrictionsNone",
                                  str(ROOT / "kubernetes/clusters" / site["id"] / "apps")],
                                  check=True, capture_output=True, text=True).stdout
        for obj in yaml.safe_load_all(rendered):
            if not obj or obj.get("kind") != "Kustomization":
                continue
            spec = obj["spec"]
            app = spec.get("postBuild", {}).get("substitute", {}).get("CNPG_APP")
            if app:
                name = app + "-pg"
            elif obj["metadata"]["name"] == "cloudnative-pg-cluster":
                path = ROOT / spec["path"] / "cluster.yaml"
                name = yaml.safe_load(path.read_text())["metadata"]["name"]
                app = "shared-postgres"
            else:
                continue
            # The component puts a cluster in databases, unless the Kustomization
            # sets targetNamespace (agents-infra-db: the cluster of the gateway).
            result.append({"name": name, "app": app, "namespace": spec.get("targetNamespace", "databases"),
                           "cluster": site["cluster"], "source": obj["metadata"]["name"]})
    return sorted(result, key=lambda db: (db["cluster"], db["name"]))


# Content probe per app: its health URL through its Service, and a string the
# answer must contain (a 200 from a proxy or an error page isn't the app). The
# collector probes an app only on the site that runs it (desired replicas > 0).
# Per-app recovery objectives, in seconds. rpo: the oldest its newest backup
# (every scheduled PVC and every primary database) may be, a daily backup plus
# slack. rto: the longest its weekly standby restore drill may take to write
# the data back. Set 2026-11-07 (the owner delegated the choice): every app has
# the same daily Kopiur/Barman schedule and the same weekly drill, so one pair
# fits all. Override an app here once its schedule or importance differs.
OBJECTIVES = {"rpo": 30 * 3600, "rto": 3600}
APP_OBJECTIVES: dict[str, dict[str, int]] = {}

# Databases outside CloudNativePG, with no exporter of their own: watched
# through their workload's readiness (kube-state-metrics). Ready means every
# container in the pod passes its readiness check; ClickHouse has none, so for
# it Ready only means running, and Plausible's content probe covers its queries.
OTHER_DATABASES = [
    {"namespace": "networking", "kind": "statefulset", "workload": "unifi", "engine": "mongodb", "app": "unifi"},
    {"namespace": "selfhosted", "kind": "statefulset", "workload": "immich-postgres", "engine": "postgresql", "app": "immich"},
    {"namespace": "selfhosted", "kind": "statefulset", "workload": "plausible", "engine": "clickhouse", "app": "plausible"},
    {"namespace": "selfhosted", "kind": "deployment", "workload": "immich-valkey", "engine": "valkey", "app": "immich"},
    # Site 1 only (kubernetes/clusters/wsl-02 doesn't deploy the cache namespace).
    {"namespace": "cache", "kind": "deployment", "workload": "valkey", "engine": "valkey", "app": "valkey",
     "clusters": ["homelab-wsl"]},
]

# The AI domain (docs/apps/agent-platform.md): the parts, scheduled checks,
# result lines and backups that each trust domain must have. A declared row
# stays on the AI board when its source is gone, as Unknown. `clusters` names
# the sites that run a part (homelab-wsl when it is not set); each other site
# declares the part absent by design, as Not applicable. The trust domain is
# the name after `agents-`, or `shared` for a part that serves each of them.
# tests/test_ai_inventory.py holds these lists to the manifests in git.
AI_SITE = "homelab-wsl"
AI_PARTS = [
    *[{"trust_domain": domain, "part": "Agent pod", "namespace": f"agents-{domain}", "kind": "deployment",
       "workload": "agent"} for domain in ("household", "infra")],
    *[{"trust_domain": domain, "part": "Sandbox gateway", "namespace": f"agents-{domain}", "kind": "statefulset",
       "workload": "openshell"} for domain in ("workflows", "infra", "household")],
    *[{"trust_domain": domain, "part": "Vault server", "namespace": f"agents-{domain}", "kind": "deployment",
       "workload": "vault-server"} for domain in ("main", "finance", "infra")],
    {"trust_domain": "main", "part": "Fetch proxy", "namespace": "agents-main", "kind": "deployment",
     "workload": "fetch-proxy"},
    # The fetch proxy of the household trust domain (effort 0007), a copy of
    # the proxy of main.
    {"trust_domain": "household", "part": "Fetch proxy", "namespace": "agents-household", "kind": "deployment",
     "workload": "fetch-proxy"},
    # The fetch proxy of the infra trust domain (effort 0007), a copy of the
    # proxy of the household.
    {"trust_domain": "infra", "part": "Fetch proxy", "namespace": "agents-infra", "kind": "deployment",
     "workload": "fetch-proxy"},
    # The diagram server of infra (docs/apps/diagram-server.md, tnwks-coe
    # effort 0011): renders Excalidraw scenes behind the MCP gateway.
    {"trust_domain": "infra", "part": "Diagram server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "diagram-server"},
    # The Home Assistant proxy of infra (docs/apps/home-assistant.md, tnwks-coe
    # effort 0013): holds the token of the HA user agent-infra behind the MCP
    # gateway.
    {"trust_domain": "infra", "part": "Home Assistant proxy", "namespace": "agents-infra", "kind": "deployment",
     "workload": "hass-proxy"},
    # The Home Assistant proxy of the household (docs/apps/home-assistant.md,
    # tnwks-coe effort 0013): holds the token of the HA user agent-household
    # behind the MCP gateway.
    {"trust_domain": "household", "part": "Home Assistant proxy", "namespace": "agents-household",
     "kind": "deployment", "workload": "hass-proxy"},
    # HA-MCP of the household (docs/apps/home-assistant.md, "HA-MCP route"):
    # holds the token of the HA admin user agent-household-mcp behind the MCP
    # gateway.
    {"trust_domain": "household", "part": "HA-MCP", "namespace": "agents-household",
     "kind": "deployment", "workload": "ha-mcp"},
    # The browser of the dashboard screenshots of HA-MCP (docs/apps/home-assistant.md,
    # "Dashboard screenshots"): holds the token of the HA user agent-household.
    {"trust_domain": "household", "part": "Dashboard screenshot browser", "namespace": "agents-household",
     "kind": "deployment", "workload": "puppet"},
    # The calendar proxy of the household (tnwks-coe effort 0014): holds the
    # token of the dedicated Google account behind the MCP gateway.
    {"trust_domain": "household", "part": "Calendar proxy", "namespace": "agents-household",
     "kind": "deployment", "workload": "calendar-mcp"},
    # The Mealie server of the household (tnwks-coe effort 0021): holds the
    # token of the Mealie user agent-household behind the MCP gateway.
    {"trust_domain": "household", "part": "Mealie server", "namespace": "agents-household",
     "kind": "deployment", "workload": "mealie-mcp"},
    # The sign-in check in front of the Control UI of main (task 6.57).
    # The sign-in check in front of the Control UI of the household (effort
    # 0007).
    {"trust_domain": "household", "part": "Control UI sign-in check", "namespace": "agents-household",
     "kind": "deployment", "workload": "ui-proxy"},
    # The sign-in check in front of the Control UI of infra (effort 0007).
    {"trust_domain": "infra", "part": "Control UI sign-in check", "namespace": "agents-infra",
     "kind": "deployment", "workload": "ui-proxy"},
    # The infra trust domain (effort 0007): the read servers of main, moved
    # as they are (kubernetes/apps/ai/agents/infra).
    {"trust_domain": "infra", "part": "Cluster MCP server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "cluster-mcp"},
    {"trust_domain": "infra", "part": "Flux MCP server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "flux-mcp"},
    {"trust_domain": "infra", "part": "Cluster MCP server, site 2 copy", "namespace": "agents-infra",
     "kind": "deployment", "workload": "cluster-mcp-site2", "clusters": ["homelab-wsl-02"]},
    {"trust_domain": "infra", "part": "Flux MCP server, site 2 copy", "namespace": "agents-infra",
     "kind": "deployment", "workload": "flux-mcp-site2", "clusters": ["homelab-wsl-02"]},
    {"trust_domain": "infra", "part": "Terraform MCP server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "terraform-mcp"},
    # The Grafana server of infra (effort 0007, section 4.2.8): new, not a
    # server of main.
    {"trust_domain": "infra", "part": "Grafana MCP server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "grafana-mcp"},
    {"trust_domain": "infra", "part": "Code host MCP server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "github-mcp"},
    # The write guard of the GitHub write routes (docs/apps/write-guard.md).
    {"trust_domain": "infra", "part": "Code host write guard", "namespace": "agents-infra", "kind": "deployment",
     "workload": "write-guard"},
    # The git gate of infra (docs/apps/git-gate.md, tnwks-coe effort 0010):
    # the sandboxes of infra clone and push through it.
    {"trust_domain": "infra", "part": "Git gate", "namespace": "agents-infra", "kind": "deployment",
     "workload": "git-gate"},
    {"trust_domain": "infra", "part": "Host MCP server", "namespace": "agents-infra", "kind": "deployment",
     "workload": "host-mcp"},
    {"trust_domain": "finance", "part": "Finance MCP server", "namespace": "agents-finance", "kind": "deployment",
     "workload": "firefly-mcp"},
    {"trust_domain": "finance", "part": "Finance proxy", "namespace": "agents-finance", "kind": "deployment",
     "workload": "firefly-proxy"},
    {"trust_domain": "workflows", "part": "Run receiver", "namespace": "agents-workflows", "kind": "deployment",
     "workload": "run-receiver"},
    {"trust_domain": "shared", "part": "Model gateway", "namespace": "ai", "kind": "deployment", "workload": "litellm"},
    {"trust_domain": "shared", "part": "Model bridge", "namespace": "ai", "kind": "deployment",
     "workload": "model-bridge"},
    {"trust_domain": "shared", "part": "MCP gateway", "namespace": "ai", "kind": "deployment",
     "workload": "mcp-gateway"},
    # At site 2 too, for the sandbox gateway of the lab.
    {"trust_domain": "shared", "part": "Sandbox controller", "namespace": "agent-sandbox-system",
     "kind": "deployment", "workload": "agent-sandbox-controller", "clusters": ["homelab-wsl", "homelab-wsl-02"]},
    # The lab (docs/apps/agent-platform.md, "The lab"): site 2 only, its agent
    # at 0 replicas in git.
    {"trust_domain": "lab", "part": "Agent pod", "namespace": "agents-lab", "kind": "deployment",
     "workload": "agent", "clusters": ["homelab-wsl-02"]},
    {"trust_domain": "lab", "part": "Sandbox gateway", "namespace": "agents-lab", "kind": "statefulset",
     "workload": "openshell", "clusters": ["homelab-wsl-02"]},
    # Beside the MCP gateway and the fetch proxy (docs/apps/playwright-mcp.md).
    {"trust_domain": "shared", "part": "Browser tool server", "namespace": "ai", "kind": "deployment",
     "workload": "playwright-mcp"},
    # The browser of the agents, at site 2 only (docs/apps/browserless.md).
    {"trust_domain": "shared", "part": "Browser at site 2 (Browserless)", "namespace": "ai", "kind": "deployment",
     "workload": "browserless-site2", "clusters": ["homelab-wsl-02"]},
]
# Each CronJob of the domain, and the longest time since its last good run:
# a day and two hours for a daily check, two runs and slack for the others.
DAILY = 26 * 3600
AI_SCHEDULES = [
    *[{"trust_domain": domain, "namespace": f"agents-{domain}", "cronjob": cronjob, "within": DAILY}
      for domain in ("workflows", "infra", "household")
      for cronjob in ("platform-check-isolation", "platform-check-probe")],
    *[{"trust_domain": domain, "namespace": f"agents-{domain}", "cronjob": "platform-check-mcp-gateway-probe",
       "within": DAILY} for domain in ("infra", "household")],
    {"trust_domain": "workflows", "namespace": "agents-workflows", "cronjob": "workflow-providers",
     "within": 35 * 60},
    {"trust_domain": "workflows", "namespace": "agents-workflows", "cronjob": "workflow-sweep", "within": 35 * 60},
    # The schedule of the merge check, each 5 minutes: three slots (MergeCheckStale, effort 0011).
    {"trust_domain": "workflows", "namespace": "agents-workflows", "cronjob": "merge-check-schedule",
     "within": 15 * 60},
    # The token job of the App of infra, the same App and job (effort 0007).
    {"trust_domain": "infra", "namespace": "agents-infra", "cronjob": "github-token", "within": 35 * 60},
    # The egress check of the Home Assistant proxy of infra (effort 0013).
    {"trust_domain": "infra", "namespace": "agents-infra", "cronjob": "hass-proxy-egress-check", "within": DAILY},
    # The nightly link check of the share of infra (effort
    # 0017, Design Doc section 4.1.4).
    {"trust_domain": "infra", "namespace": "agents-infra", "cronjob": "workspace-link-check", "within": DAILY},
    # The link checks of the shares of the three household agents.
    *[{"trust_domain": "household", "namespace": "agents-household", "cronjob": f"workspace-link-check-{agent}",
       "within": DAILY} for agent in ("coordinator", "finance", "health")],
    # The egress check of the Home Assistant proxy of the household (effort
    # 0013).
    {"trust_domain": "household", "namespace": "agents-household", "cronjob": "hass-proxy-egress-check",
     "within": DAILY},
    # The session of the seal, each 15 minutes (docs/apps/seal.md, effort 0012).
    # Suspended until its certificate exists.
    {"trust_domain": "infra", "namespace": "agents-infra", "cronjob": "seal-session", "within": 35 * 60},
    # The rewrite of the store table of the infra gateway (docs/apps/seal.md, effort 0012).
    {"trust_domain": "infra", "namespace": "agents-infra", "cronjob": "store-rewrite", "within": DAILY},
    # The egress check of the calendar proxy of the household (effort 0014).
    {"trust_domain": "household", "namespace": "agents-household", "cronjob": "calendar-mcp-egress-check",
     "within": DAILY},
    # The egress check of the Mealie server of the household, with the privacy
    # of its group (effort 0021).
    {"trust_domain": "household", "namespace": "agents-household", "cronjob": "mealie-mcp-egress-check",
     "within": DAILY},
    {"trust_domain": "shared", "namespace": "monitoring", "cronjob": "agent-heartbeat-check", "within": DAILY},
    {"trust_domain": "shared", "namespace": "monitoring", "cronjob": "trace-filter-check", "within": DAILY},
    # The network rule of Prometheus: a reader may not write (step 3 of the
    # AI board; kube-prometheus-stack/app/rule-check.yaml). It runs on each
    # site; this list covers the site of the agents, and KubeJobFailed both.
    {"trust_domain": "shared", "namespace": "monitoring", "cronjob": "prometheus-rule-check", "within": DAILY},
    # The key of the metrics scrape of the model gateway calls no model.
    {"trust_domain": "shared", "namespace": "ai", "cronjob": "litellm-key-check", "within": DAILY},
    # The admission objects that a Flux child outside the "ask first" class
    # owns, which the admission policy of the Flux children can not refuse
    # (kubernetes/apps/flux-system/admission/app/objects-check.yaml). It runs
    # on each site; this list covers the site of the agents, and KubeJobFailed
    # both.
    {"trust_domain": "shared", "namespace": "flux-system", "cronjob": "flux-admission-objects", "within": DAILY},
]
# The `<check> result=<result>` lines of the agent pods, which the Vector
# aggregator turns into homelab_agent_platform_result_timestamp_seconds, and
# the window in which a line must come. The memory index runs at each start
# of the pod, so its window is the local history of Prometheus (15 days).
AI_RESULT_WINDOWS = {"instruction-check": "26h", "daily-backup": "26h", "memory-index": "15d",
                     "app-drift": "30m"}
# A line that ends a pass well. Any other result (failed, drift) is a failure.
AI_GOOD_RESULTS = ("ok", "first", "none")
AI_RESULTS = [
    {"trust_domain": "workflows", "check": "app-drift"},
]
# The snapshot policies of the state volumes and the vault shares. Their
# recovery point objective is the one of every app (OBJECTIVES).
AI_BACKUPS = [
    # The share /vault-main of the coordinator of the household: its policy
    # stays in agents-main (main/vault-backup).
    {"trust_domain": "main", "namespace": "agents-main", "policy": "vault"},
    # The share /vault-finance of the finance agent of the household: its
    # policy stays in agents-finance (finance/vault-backup).
    {"trust_domain": "finance", "namespace": "agents-finance", "policy": "vault"},
    # workspace: the share of the infra agent, its workspace (effort 0017).
    *[{"trust_domain": "infra", "namespace": "agents-infra", "policy": policy}
      for policy in ("agent-state", "vault", "workspace")],
    # The state of the household agent (effort 0007). Its vault policy comes
    # with the vault server of the coordinator.
    {"trust_domain": "household", "namespace": "agents-household", "policy": "agent-state"},
    # The shares of the three household agents, their workspaces (effort 0017).
    *[{"trust_domain": "household", "namespace": "agents-household", "policy": f"workspace-{agent}"}
      for agent in ("coordinator", "finance", "health")],
]
# The checks of the restore tests. A result line lives 5 minutes in
# Prometheus, so a recording rule keeps the time of the newest one.
AI_RESTORE_CHECKS = ("restore-check", "vault-restore-check", "workspace-restore-check")


def ai_inventory(sites):
    """The AI lists for the collector: each part on each site, run or absent."""
    clusters = [site["cluster"] for site in sites]
    parts = [{**part, "clusters": part.get("clusters", [AI_SITE])} for part in AI_PARTS]
    for part in parts:
        assert set(part["clusters"]) <= set(clusters), part
    return {"parts": parts,
            "schedules": [{**item, "clusters": [AI_SITE]} for item in AI_SCHEDULES],
            "results": [{**item, "clusters": [AI_SITE]} for item in AI_RESULTS],
            "backups": [{**item, "clusters": [AI_SITE], "within": OBJECTIVES["rpo"]} for item in AI_BACKUPS]}


PROBES = {
    "mealie": ("http://mealie.production.svc.cluster.local:9000/api/app/about", '"version"'),
    "transcriber": ("http://transcriber-app.production.svc.cluster.local:8081/api/healthz", '"ok":true'),
    "changedetection": ("http://changedetection.production.svc.cluster.local:5000/", "<html"),
    "immich": ("http://immich-server.selfhosted.svc.cluster.local:2283/api/server/ping", "pong"),
    "firefly": ("http://firefly.production.svc.cluster.local:8080/health", "OK"),
    "media": ("http://sonarr.media.svc.cluster.local:8989/ping", "OK"),
    "home-assistant": ("http://home-assistant.home-automation.svc.cluster.local:8123/manifest.json", "Home Assistant"),
    # Self-signed on the controller itself: transport and content, not the certificate.
    "unifi": ("https://unifi.networking.svc.cluster.local:8443/status", '"up":true'),
    "ombi": ("http://ombi.production.svc.cluster.local:3579/", "<html"),
    "ombi-f": ("http://ombi-f.production.svc.cluster.local:3579/", "<html"),
    "wizarr": ("http://wizarr.production.svc.cluster.local:5690/", "<html"),
    "jellyfin": ("http://jellyfin.production.svc.cluster.local:8096/health", "Healthy"),
    # Plausible's health covers both its databases: Postgres and ClickHouse.
    "plausible": ("http://plausible.selfhosted.svc.cluster.local:8000/api/health", ['"postgres":"ok"', '"clickhouse":"ok"']),
    "grafana": ("http://grafana.monitoring.svc.cluster.local/api/health", '"database": "ok"'),
}


SITE_RECORDS = ROOT / "infrastructure/terraform/environments/prod/mikrotik/dns-sites.tf"
# Entries here are probed only at the sites that run the service: a client
# of a site reaches the ingress of its own site, so the other site answers
# 404 (tests/test_internal_dns_records.py holds this map to the Ingresses of
# each site). The Control UI of the main agent runs on homelab-wsl only (and
# the widget sandboxes of infra and household with it), and
# the media apps on homelab-wsl-02 only.
INGRESS_CLUSTERS = {"wazuh": ["homelab-wsl-02"], "agents": ["homelab-wsl"], "agents-sandbox": ["homelab-wsl"],
                    "infra-agents": ["homelab-wsl"], "infra-agents-sandbox": ["homelab-wsl"],
                    "qbittorrent": ["homelab-wsl-02"], "prowlarr": ["homelab-wsl-02"],
                    "radarr": ["homelab-wsl-02"], "sonarr": ["homelab-wsl-02"]}
# Names on a shared VIP that are never probed, so they raise no uptime alert and
# use no error budget: the lab (agents-lab) is started and stopped by hand, so
# down is a normal state for it. The router record stays. The test version of
# the ski planner (docs/apps/ski-planner.md) too, until its first release, and
# its dev site (docs/apps/ski-dev.md), which can show broken work.
UNPROBED = {"lab-agents", "ski", "ski-dev"}


# The apps whose probe asks the name under the apex (apex_apps in dns-sites.tf,
# docs/wsl/multi-site.md "Names under the apex"). An app joins in a pull request
# after the apply of its router record, so a probe never asks for a name that
# the router does not hold yet. Its internal record stays for clients. An entry
# with no Ingress (the services that are not HTTP) never joins. An app on a VIP
# of its own (wsl_app_ingress_vips) has no probe before it joins.
APEX_PROBES: set[str] = {"agents", "agents-sandbox", "alertmanager", "blackbox-exporter", "changedetection",
                         "firefly", "frigate", "grafana", "grafana-embed", "hajimari", "hass", "immich",
                         "immichframe", "jellyfin", "kitchen-screensaver", "mealie-embed", "oauth2",
                         "obsidian-couchdb", "prometheus", "prowlarr", "pyrra", "qbittorrent", "radarr", "sonarr",
                         "transcriber", "unifi", "wazuh", "zwave"}


EDGE_VIPS = ROOT / "kubernetes/apps/networking/envoy-gateway/internal/shared-vip.yaml"
SITE_TUNNELS = ROOT / "infrastructure/terraform/environments/prod/mikrotik/site-tunnels.tf"


def edge_vips():
    """The shared VIPs of the internal Gateway (Envoy Gateway), from their
    Services. The router prefers one site for each half of the pool
    (site_vip_halves in site-tunnels.tf). A name joins with its router record."""
    halves = {ip_network(cidr): cluster for cidr, cluster in re.findall(
        r'^\s*"([0-9./]+)"\s*=\s*"(wsl-site[12])"', SITE_TUNNELS.read_text(), re.MULTILINE)}
    clusters = {"wsl-site1": "homelab-wsl", "wsl-site2": "homelab-wsl-02"}
    return [{"address": address, "preferred": clusters[next(c for h, c in halves.items() if ip_address(address) in h)]}
            for address in (s["spec"]["loadBalancerIP"] for s in yaml.safe_load_all(EDGE_VIPS.read_text()) if s)]


def shared_vips():
    """The shared ingress VIPs, each with the site the router prefers, and every
    name on them, from the router's site records (dns-sites.tf). The names of
    APEX_PROBES on a VIP of their own come with them."""
    text = SITE_RECORDS.read_text()
    vips = {}
    for local, cluster in (("vip_wsl", "homelab-wsl"), ("vip_wsl_02", "homelab-wsl-02")):
        address = re.search(rf'^\s*{local}\s*=\s*"([0-9.]+)"', text, re.MULTILINE)[1]
        vips[local] = {"address": address, "preferred": cluster}
    names = [{"name": host.split(".")[0], "host": host, "vip": vips[local]["address"]}
             for host, local in re.findall(
                 r'name\s*=\s*"([^"]+)"\s*\n\s*address\s*=\s*local\.(vip_wsl(?:_02)?)\b', text)
             if host.split(".")[0] not in UNPROBED]
    # The apps of the loop over app names have no probe before they join APEX_PROBES.
    names += [{"name": app, "host": f"{app}.internal", "vip": vips[local]["address"]}
              for app, local in re.findall(r"^\s*([a-z0-9-]+)\s*= local\.(vip_wsl(?:_02)?)$", text, re.MULTILINE)
              if app in APEX_PROBES]
    apex = re.search(r'^  apex\s*=\s*"([^"]+)"', text, re.MULTILINE)[1]
    for name in names:
        if name["name"] in INGRESS_CLUSTERS:
            name["clusters"] = INGRESS_CLUSTERS[name["name"]]
        if name["name"] in APEX_PROBES:
            name["host"] = f"{name['name']}.{apex}"
    assert {n["vip"] for n in names} == {v["address"] for v in vips.values()}, "a shared VIP has no names"
    # homelab-wsl alone announces the VIPs of single apps (app-vips.yaml of that site).
    own = re.search(r"^  wsl_app_ingress_vips = \{\n(.*?)^  \}", text, re.MULTILINE | re.DOTALL)[1]
    names += [{"name": app, "host": f"{app}.{apex}", "vip": address, "clusters": ["homelab-wsl"]}
              for app, address in re.findall(r'^\s*([a-z0-9-]+)\s*= "([0-9.]+)"', own, re.MULTILINE)
              if app in APEX_PROBES]
    # A name whose record holds the address of the Windows host of homelab-wsl is
    # on no VIP. homelab-wsl-02 alone probes it, from the LAN like any client, as
    # the job lan-bridge-probe does (docs/wsl/lan-exposure.md).
    names += [{"name": app, "host": f"{app}.{apex}", "vip": address, "clusters": ["homelab-wsl-02"]}
              for app, address in re.findall(r'^ {4}([a-z0-9-]+)\s*= \{ address = "([0-9.]+)"', text, re.MULTILINE)
              if app in APEX_PROBES]
    return [*vips.values(), *edge_vips()], sorted(names, key=lambda n: n["name"])


def inventory():
    source = json.loads((ROOT / "bin/site-failover-apps.json").read_text())
    sites = [
        # router_peer / tunnel: the site's BGP connection and WireGuard interface on
        # the router (infrastructure/terraform/environments/prod/mikrotik/site-tunnels.tf).
        {"id": "wsl", "cluster": "homelab-wsl", "probe_url": "http://prometheus-homelab-wsl.monitoring.svc.cluster.local:9090/-/ready",
         "router_peer": "wsl-site1", "tunnel": "wg-site1"},
        {"id": "wsl-02", "cluster": "homelab-wsl-02", "probe_url": "http://prometheus-homelab-wsl-02.monitoring.svc.cluster.local:9090/-/ready",
         "router_peer": "wsl-site2", "tunnel": "wg-site2"},
    ]
    apps = []
    for name, spec in source.items():
        if name.startswith("_"):
            continue
        dbs = spec.get("postgres", [])
        if isinstance(dbs, str):
            dbs = [dbs]
        else:
            dbs = [db["cluster"] for db in dbs]
        apps.append({"name": name, "namespace": spec["namespace"], "prefix": spec["prefix"],
                     "workloads": spec.get("workloads", ["deployment/" + item for item in spec.get("deployments", [name])]),
                     # An app with "sites" runs there only (the media apps).
                     "clusters": spec.get("sites", [site["cluster"] for site in sites]), "databases": dbs,
                     "tier": "warm" if spec.get("lease") else "pinned" if len(spec.get("sites", sites)) == 1 else "movable",
                     "fencing_required": bool(spec.get("lease")),
                     # PVCs the weekly standby restore copies (restore evidence).
                     "pvcs": [pvc["name"] for pvc in spec.get("pvcs", []) if not pvc.get("transfer_only")],
                     "objectives": APP_OBJECTIVES.get(name, {})})
        if name in PROBES:
            url, expect = PROBES[name]
            apps[-1]["probe"] = {"url": url, "expect": expect}
    assert all(set(app["clusters"]) <= {site["cluster"] for site in sites} for app in apps)
    vips, ingress = shared_vips()
    assert all(set(name.get("clusters", ())) <= {site["cluster"] for site in sites} for name in ingress)
    return {"version": 1, "sites": sites, "apps": apps, "databases": databases(sites), "objectives": OBJECTIVES,
            "other_databases": OTHER_DATABASES,
            "vips": vips, "ingress": ingress, "ai": ai_inventory(sites)}


if __name__ == "__main__":
    target = ROOT / "observability/generated/inventory.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(inventory(), indent=2) + "\n")
