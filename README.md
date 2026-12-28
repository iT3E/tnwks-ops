<div align="center">

<img src="docs/diagrams/00-banner.svg" alt="tnwks-ops: home operations, as code. Talos, Kubernetes, Cilium, Flux, Renovate, Terraform, Ansible, Cloudflare, GitHub Actions, MikroTik" width="820">

_Two Talos clusters and the network around them, built from one Git repository._<br>
_Flux reconciles it, Renovate keeps it current, CI guards every change._

<br>

[![Talos](https://img.shields.io/badge/Talos-FF7300?style=for-the-badge&logo=talos&logoColor=white)](https://www.talos.dev)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)](https://kubernetes.io)
[![Cilium](https://img.shields.io/badge/Cilium-F8C517?style=for-the-badge&logo=cilium&logoColor=black)](https://cilium.io)
[![Flux](https://img.shields.io/badge/GitOps-Flux-5468FF?style=for-the-badge&logo=flux&logoColor=white)](https://fluxcd.io)
[![Renovate](https://img.shields.io/badge/Renovate-enabled-1A1F6C?style=for-the-badge&logo=renovatebot&logoColor=white)](https://github.com/renovatebot/renovate)

[![Release](https://img.shields.io/github/v/release/iT3E/tnwks-ops?style=flat-square&label=release&color=blue)](https://github.com/iT3E/tnwks-ops/releases)
[![Last commit](https://img.shields.io/github/last-commit/iT3E/tnwks-ops/main?style=flat-square&label=last%20commit)](https://github.com/iT3E/tnwks-ops/commits/main)
[![License](https://img.shields.io/github/license/iT3E/tnwks-ops?style=flat-square)](LICENSE)

</div>

---

## 👋 Overview

**tnwks** (_/tee-networks/_) is the source of truth for my home
infrastructure: two Kubernetes clusters, the router and wireless network
in front of them, and the cloud accounts behind them. Everything is
declared here, and every change lands through a pull request.

A few rules shape the whole repo:

- 🧭 **`main` is the truth.** Flux is the only thing that changes a
  cluster. Nothing is hand-applied, so nothing drifts.
- ⏩ **Fix forward.** Gain confidence before the merge with checks that
  change nothing, then let the system reconcile. If it breaks, the next
  commit fixes it.
- 🔐 **Secrets stay encrypted.** [SOPS](https://github.com/getsops/sops)
  with age and AWS KMS. A secret scan runs on every commit and every PR.
- 🤖 **Machines do the chores.** Renovate bumps versions, Changie writes
  the changelog, and each merge cuts a release.

---

## 🗺️ How it fits together

![01 GitOps: the owner and Renovate open pull requests, CI checks them, a merge lands on main, and Flux, Terraform and Ansible apply main to the clusters, the cloud and network, and the hosts](docs/diagrams/01-gitops.svg)

_01 GitOps. Source: [01-gitops.excalidraw](docs/diagrams/01-gitops.excalidraw), from [01-gitops.py](docs/diagrams/01-gitops.py)._

---

## ☸️ Clusters

Two peer clusters, each [Talos Linux](https://www.talos.dev) in Docker on
a WSL2 host: one control plane and two workers. They share every manifest
under `kubernetes/apps/`. Each one picks its apps in its own overlay, and
gets its own values (addresses, storage, domains) from Flux variable
substitution.

![02 Two sites: on each Windows host a WSL2 distro runs a Talos cluster in Docker, its apps on one control plane and two workers; main feeds both through Flux, Cloudflare tunnels into site 1, USB devices reach site 1's worker 2 through usbipd, Cluster Mesh is being built between the two clusters, and the home network reaches both hosts](docs/diagrams/02-sites.svg)

_02 Two sites. Source: [02-sites.excalidraw](docs/diagrams/02-sites.excalidraw), from [02-sites.py](docs/diagrams/02-sites.py)._

<table>
<tr>
<th width="50%">🏠 <code>homelab-wsl</code> (site 1)</th>
<th width="50%">🏡 <code>homelab-wsl-02</code> (site 2)</th>
</tr>
<tr valign="top">
<td>

Primary for the home apps. Hosts the USB-attached workloads (Coral TPU
for Frigate, Z-Wave stick for Z-Wave JS UI) through
[usbipd-win](docs/wsl/usb-passthrough.md).

|              |                                     |
| ------------ | ----------------------------------- |
| CNI          | Cilium, cluster ID 1                |
| Pods         | `10.46.0.0/16`                      |
| LoadBalancer | Cilium LB IPAM + L2 (`10.5.0.0/24`) |
| Storage      | `local-path`                        |

</td>
<td>

Primary for the less critical apps, and standby for site 1's key apps.
Runs its own copy of the platform: monitoring, ingress, databases.

|              |                                     |
| ------------ | ----------------------------------- |
| CNI          | Cilium, cluster ID 2                |
| Pods         | `10.44.0.0/16`                      |
| LoadBalancer | Cilium LB IPAM + L2 (`10.6.0.0/24`) |
| Storage      | `local-path`                        |

</td>
</tr>
</table>

Both run Cilium with kube-proxy replacement, so NetworkPolicies are
enforced on each cluster. The two sites are being joined with Cilium
Cluster Mesh and shared BGP addresses. The design is in
[`docs/wsl/multi-site.md`](docs/wsl/multi-site.md).

---

## 🚀 How a change ships

There is no central deploy step. Each kind of change is checked and
applied by the system that owns it:

![03 Change paths: four lanes, Kubernetes, Terraform, Ansible and Talos; each is checked on the PR, applied on merge by Flux, CI, a site runner, or talosctl by hand, and lands on the clusters, the cloud and network, the hosts, or the Talos nodes](docs/diagrams/03-change-paths.svg)

_03 Change paths. Source: [03-change-paths.excalidraw](docs/diagrams/03-change-paths.excalidraw), from [03-change-paths.py](docs/diagrams/03-change-paths.py)._

Each PR adds a [Changie](https://changie.dev) fragment. A merge turns the
fragments into [`CHANGELOG.md`](CHANGELOG.md), bumps the version and
publishes a [GitHub release](https://github.com/iT3E/tnwks-ops/releases).

---

## 📦 What runs here

<details open>
<summary><b>Platform</b></summary>

|                          |                                                                                                                                                                                                                           |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 🕸️ Networking            | [Cilium](https://cilium.io), [ingress-nginx](https://github.com/kubernetes/ingress-nginx), [k8s-gateway](https://github.com/ori-edge/k8s_gateway), [cloudflared](https://github.com/cloudflare/cloudflared)               |
| 🔏 Certificates and auth | [cert-manager](https://cert-manager.io), [oauth2-proxy](https://github.com/oauth2-proxy/oauth2-proxy) with Amazon Cognito                                                                                                 |
| 🗄️ Data                  | [CloudNativePG](https://cloudnative-pg.io), [Valkey](https://valkey.io), kopiur backups to S3                                                                                                                             |
| 🔄 Lifecycle             | [Flux](https://fluxcd.io), [Renovate](https://github.com/renovatebot/renovate), tuppr for Talos upgrades, [Reloader](https://github.com/stakater/Reloader), [Descheduler](https://github.com/kubernetes-sigs/descheduler) |
| 🏃 CI runners            | [Actions Runner Controller](https://github.com/actions/actions-runner-controller)                                                                                                                                         |

</details>

<details open>
<summary><b>Observability and security</b></summary>

|                    |                                                                                                                                                                                 |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 📈 Metrics         | [kube-prometheus-stack](https://github.com/prometheus-community/helm-charts), [Thanos](https://thanos.io), [Pyrra](https://github.com/pyrra-dev/pyrra) SLOs                     |
| 📜 Logs and traces | [Loki](https://grafana.com/oss/loki), [Vector](https://vector.dev), [Alloy](https://grafana.com/oss/alloy), [Tempo](https://grafana.com/oss/tempo)                              |
| 📊 Dashboards      | [Grafana](https://grafana.com), with boards generated from [`observability/`](observability/)                                                                                   |
| 🛰️ Network         | SNMP, MikroTik, UniFi and UISP exporters, flow collection, Smokeping probes                                                                                                     |
| 🛡️ Security        | [Trivy Operator](https://github.com/aquasecurity/trivy-operator), [Wazuh](https://wazuh.com), [Prowler](https://github.com/prowler-cloud/prowler). See [`security/`](security/) |

</details>

<details open>
<summary><b>Apps</b></summary>

|                    |                                                                                                                                                                                                                                                       |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 🏠 Home automation | [Home Assistant](https://www.home-assistant.io), [Z-Wave JS UI](https://github.com/zwave-js/zwave-js-ui), [Mosquitto](https://mosquitto.org), [Frigate](https://frigate.video)                                                                        |
| 🎬 Media           | [Jellyfin](https://jellyfin.org), [Ombi](https://ombi.io), [Wizarr](https://github.com/wizarrrr/wizarr)                                                                                                                                               |
| 🗂️ Self-hosted     | [Immich](https://immich.app), [Mealie](https://mealie.io), [Vaultwarden](https://github.com/dani-garcia/vaultwarden), [Firefly III](https://www.firefly-iii.org), [Plausible](https://plausible.io), [changedetection.io](https://changedetection.io) |
| 🤖 AI              | [LiteLLM](https://github.com/BerriAI/litellm), an MCP gateway, and sandboxed agents. See [`docs/apps/agent-platform.md`](docs/apps/agent-platform.md)                                                                                                 |

</details>

---

## 🌐 Network and DNS

- **Router:** a MikroTik RB5009, configured by Terraform. UniFi access
  points, with their controller running in the cluster.
- **Internal names:** `*.internal.tnwks.us`, answered by
  [k8s-gateway](https://github.com/ori-edge/k8s_gateway) for cluster
  ingresses.
- **Public ingress:** a [Cloudflare Tunnel](https://github.com/cloudflare/cloudflared).
- **Off-site heartbeats:** [healthchecks.io](https://healthchecks.io)
  alerts when power, the WAN or a cluster goes quiet.

Topology, VLANs and access rules: [`docs/network/architecture.md`](docs/network/architecture.md).

---

## 🧰 Getting started

```bash
task init                 # workstation tools (Homebrew)
direnv allow              # KUBECONFIG + SOPS key from .envrc
task precommit:init       # secret scan + privacy hooks

# Bootstrap a cluster end to end: Talos → Cilium → SOPS keys → Flux
export GITHUB_TOKEN=$(op read 'op://Private/GitHub Flux Token/credential')
task bootstrap:wsl        # site 1
task bootstrap:wsl-02     # site 2 (run on that site's WSL distro)
```

After the bootstrap, every change goes through Git. Useful day-to-day tasks:

```bash
task cluster:reconcile:wsl   # force a Flux sync
task cluster:resources       # nodes, Kustomizations, HelmReleases, certs, pods
task cluster:hr-restart      # retry failed HelmReleases
```

Step-by-step guides: [`docs/wsl/bootstrap.md`](docs/wsl/bootstrap.md)
and [`talos/wsl-02/README.md`](talos/wsl-02/README.md).

---

## 📂 Repository layout

```text
tnwks-ops/
├── 🐧 talos/                     Talos machine config and patches, per cluster
├── ☸️ kubernetes/
│   ├── apps/                     Shared app manifests, one folder per namespace
│   ├── flux/meta/                Shared Helm and OCI repositories
│   └── clusters/
│       ├── wsl/                  Site 1: Flux entry point, settings, app overlay
│       └── wsl-02/               Site 2: same shape
├── 🏗️ infrastructure/
│   ├── ansible/                  Bootstrap and host playbooks, one inventory
│   ├── outside-sources/          What this repo takes from GitHub, checked in CI
│   └── terraform/
│       ├── environments/         Thin roots: AWS, Cloudflare, GitHub, MikroTik, UniFi…
│       └── modules/              Shared modules, by provider
├── 📈 observability/             Generated dashboards, rules and their tests
├── 🛡️ security/                  Security findings catalogue and checks
├── 🧪 bin/                       Repo tools (sops wrapper, privacy check)
└── 📚 docs/                      Runbooks, design notes, and the diagrams above
```

---

## 📚 Documentation

|                                                              |                                                                |
| ------------------------------------------------------------ | -------------------------------------------------------------- |
| 🗂️ [**Docs index**](docs/README.md)                          | Every runbook and design note                                  |
| 🆘 [Disaster recovery](docs/operations/disaster-recovery.md) | Priorities, single points of failure, the off-site kit, drills |
| 💾 [Backups](docs/operations/backups.md)                     | What is backed up, where, and how to restore                   |
| 🔑 [Secrets](docs/operations/sops.md)                        | SOPS recipients, editing and re-keying                         |
| ✅ [CI](docs/operations/ci.md)                               | The one entry point, the Build Success gate, adding a check    |
| 🔁 [Renovate](docs/operations/renovate.md)                   | Update tiers and how they are reviewed                         |
| 🔌 [USB passthrough](docs/wsl/usb-passthrough.md)            | Coral TPU and Z-Wave stick into the cluster                    |

---

## 🙏 Thanks

To the [Home Operations](https://github.com/home-operations) community:
their repos, charts and tools made most of this easier. This repo started
from the Flux cluster template ([archived README](docs/archive/flux-template-readme.md)).

<div align="center">

---

<sub>Licensed under <a href="LICENSE">MIT</a>.</sub>

</div>
