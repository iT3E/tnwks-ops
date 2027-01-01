# Docs

Runbooks and design notes. The repo-wide orientation (clusters, change
workflow, conventions) is [`../AGENTS.md`](../AGENTS.md).

## Network

| | |
| --- | --- |
| [`network/architecture.md`](network/architecture.md) | Topology, VLANs and zones, router services, observability flows |
| [`network/access.md`](network/access.md) | Who reaches what (admin VPN only), and break-glass |
| [`network/ci.md`](network/ci.md) | MikroTik and EdgeOS changes via the self-hosted runner |
| [`network/unifi.md`](network/unifi.md) | UniFi APs: inventory, the controller on WSL, adoption, Terraform |
| [`network/migration/`](network/migration/) | The finished RB5009 cutover: [checklist](network/migration/cutover-checklist.md), [VyOS port](network/migration/vyos-port.md), [EdgeRouter discovery](network/migration/edgerouter-discovery.md) |

Device config lives with its tooling: `infrastructure/terraform/modules/mikrotik`
(RouterOS) and `infrastructure/edgeos` (EP-R6).

## WSL cluster (`homelab-wsl`)

| | |
| --- | --- |
| [`wsl/bootstrap.md`](wsl/bootstrap.md) | Building the Talos-in-Docker cluster |
| [`wsl/lan-exposure.md`](wsl/lan-exposure.md) | How the LAN reaches cluster services (and the Windows host's exporters) |
| [`wsl/usb-passthrough.md`](wsl/usb-passthrough.md) | Coral TPU and Z-Wave stick into the cluster |
| [`wsl/coral-detector.md`](wsl/coral-detector.md) | Corals served from Windows services to Frigate's zmq detector: design, apply, cutover and rollback |
| [`wsl/windows-ansible.md`](wsl/windows-ansible.md) | Managing the Windows host with Ansible over its OpenSSH server: bootstrap, check mode, what's next |
| [`wsl/host-mcp-user.md`](wsl/host-mcp-user.md) | The local user of the host server of the main agent on the Windows host and in the distro: its rights, a first apply, the way back |
| [`wsl/move-disk-off-c.md`](wsl/move-disk-off-c.md) | Moving the WSL disk off `C:` |
| [`wsl/multi-site.md`](wsl/multi-site.md) | Two WSL clusters on Cilium Cluster Mesh (design): routed network, BGP shared VIPs, runtime switchover, app tiers, router capacity, spike plan |

Talos access and break-glass: [`../talos/wsl/README.md`](../talos/wsl/README.md).

## MS-01 cluster (`homelab-ms-01`)

| | |
| --- | --- |
| [`ms-01/bootstrap.md`](ms-01/bootstrap.md) | Bare-metal Talos bootstrap |
| [`ms-01/ceph-notes.md`](ms-01/ceph-notes.md) | Rook Ceph troubleshooting |

## Operations

| | |
| --- | --- |
| [`operations/disaster-recovery.md`](operations/disaster-recovery.md) | BCP: priorities, single points of failure, keys and the off-site kit, recovery scenarios, drills |
| [`operations/backups.md`](operations/backups.md) | Backups: what, where, why (S3 via barman-cloud and kopiur, Drive for UniFi and the switch), credentials, restores |
| [`operations/photo-archive.md`](operations/photo-archive.md) | The write-once photo archive: its privacy policy, the Google OAuth app and Drive token, exports and their deletes, certificates, the drill into Immich, a full restore |
| [`operations/external-monitoring.md`](operations/external-monitoring.md) | Off-site heartbeats (healthchecks.io): power, WAN and "cluster didn't come back" alerts |
| [`operations/observability-implementation.md`](operations/observability-implementation.md) | Observability as built: evidence collector, rules, generated boards, archive, objectives, dashboard ownership |
| [`operations/observability-operations.md`](operations/observability-operations.md) | Observability in use: access per site, recovery, quarterly and after-incident review, resilience drills |
| [`operations/observability-panel-catalogue.md`](operations/observability-panel-catalogue.md) | Every operator panel: its sources, observation budget and runbook |
| [`operations/sops.md`](operations/sops.md) | Secrets: recipients, editing, re-keying |
| [`operations/ansible.md`](operations/ansible.md) | Ansible: the pinned controller, the one inventory, running playbooks, adding a host |
| [`operations/windows-patching.md`](operations/windows-patching.md) | Windows Update on the WSL hosts (design): brakes, approval in git, armed windows, failover before patching, pre and post checks |
| [`operations/renew-kubeconfig-cert.md`](operations/renew-kubeconfig-cert.md) | Renewing the kubeconfig client certificate |
| [`operations/renovate.md`](operations/renovate.md) | Renovate tiers, and how impact/high PRs reach Ori's reviewer agent |
| [`operations/ci.md`](operations/ci.md) | CI: the one entrypoint (`ci.yaml`), domains and the Build Success gate, adding a check |
| [`operations/envoy-gateway.md`](operations/envoy-gateway.md) | Envoy Gateway: what runs, how to check it, the way back of each change, and its alerts |
| [`../infrastructure/outside-sources/README.md`](../infrastructure/outside-sources/README.md) | The inventory of outside sources: what this repository takes from GitHub, and how to add a source |
| [`operations/github.md`](operations/github.md) | The GitHub account in Terraform: what it manages, what stays by hand, the token, the one-time bootstrap |

## Development

| | |
| --- | --- |
| [`development/app-repos.md`](development/app-repos.md) | The app repos deployed from here, and pointers to their standard setup: iT3E/app-repo-template (the Copier template) and iT3E/github-workflows (reusable workflows, Renovate presets) |

## Apps

| | |
| --- | --- |
| [`apps/agent-platform.md`](apps/agent-platform.md) | Agent platform: the sandbox controller, one namespace and sandbox gateway for each trust domain, their network policies and checks |
| [`apps/agent-platform-runbook.md`](apps/agent-platform-runbook.md) | Agent platform runbook: each alert, the restore of an agent's state, the fast stop of the workflow agent, the move to Bedrock by hand, a limit of the Claude plan |
| [`apps/security-platform-runbook.md`](apps/security-platform-runbook.md) | Security platform runbook: each alert of the security platform, what it means, the first reads, the fix, and who decides |
| [`apps/changedetection.md`](apps/changedetection.md) | changedetection.io: the watched pages (AI labs' misalignment reports), its login and API, and the alert path to an OpenClaw agent |
| [`apps/home-assistant.md`](apps/home-assistant.md) | Home Assistant |
| [`apps/immich.md`](apps/immich.md) | Immich: photo library for the kitchen screensaver, its storage, login and break-glass |
| [`apps/kitchen-screensaver.md`](apps/kitchen-screensaver.md) | Kitchen screensaver: the page the kitchen display's screensaver shows (photos, time, weather, events, dinner, stars), its API, accounts and how to switch back |
| [`apps/immichframe.md`](apps/immichframe.md) | ImmichFrame: the kitchen display's screensaver (photos, clock, today's events), its settings and the tablet setup |
| [`apps/peloton-to-garmin.md`](apps/peloton-to-garmin.md) | peloton-to-garmin: the console-v6.1.0 image, what v4 to v6 changed, the Garmin login, and why Renovate does not see it |
| [`apps/browserless.md`](apps/browserless.md) | The native browser spike: Browserless for the Browser panel of the main agent's Control UI, its wall and the owner's test |
| [`apps/litellm.md`](apps/litellm.md) | LiteLLM: local models and Claude on Bedrock, the Roles Anywhere credentials, per-app keys |
| [`apps/mcp-gateway.md`](apps/mcp-gateway.md) | The MCP gateway of the agent platform: the keys of the agents, the tool rule of each trust domain, its probe |
| [`apps/playwright-mcp.md`](apps/playwright-mcp.md) | The browser tool: the Playwright MCP server, for finance and health of the household, and its network policy |
| [`apps/ski-planner.md`](apps/ski-planner.md) | Ski planner: the test version on the home network, its database, its router (Valhalla) and the monthly build of the road data |
| [`apps/ski-dev.md`](apps/ski-dev.md) | Ski dev: a second site of the ski planner for work before its release, with samples only and no way out |
| [`apps/ski-elevation.md`](apps/ski-elevation.md) | Ski elevation try: one public elevation tile against known survey marks, the rule for the marks, and what a miss means |
| [`apps/transcriber.md`](apps/transcriber.md) | Transcriber: camera speech transcribed and diarized, the web UI, speakers, daily summaries |

## Other

- [`terraform/tfcloud-flow.drawio`](terraform/tfcloud-flow.drawio): how
  Terraform Cloud reaches AWS (`environments/bootstrap/aws-init`).
- [`archive/`](archive/): the README of the Flux cluster template this repo
  started from; reference only.
