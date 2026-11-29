# Bootstrap: WSL Talos Cluster

End-to-end procedure for spinning up the WSL Talos cluster from scratch.
This cluster runs real workloads on the desktop workstation, including
USB-attached apps (Frigate / Coral, zwave-js-ui / Aeotec Z-Stick).

## Prerequisites

Install the CLI tools:

```bash
brew install \
  age \
  ansible \
  fluxcd/tap/flux \
  go-task/tap/go-task \
  kubernetes-cli \
  siderolabs/tap/talosctl \
  sops
```

You also need:
- Docker Engine in the WSL2 distro (no Docker Desktop), installed by the
  Ansible role `wsl_docker` (`task wsl-host:distro-apply -- --tags docker`)
- A GitHub Personal Access Token with `repo` scope, exported as `GITHUB_TOKEN`
- 1Password CLI configured (or supply tokens manually)
- For USB-attached apps (Frigate, zwave-js-ui): `usbipd-win` on the Windows
  host with the dongles bound and attached. See
  [usb-passthrough.md](usb-passthrough.md).
- Working VPN credentials for `pod-gateway`. The VPN secret
  (`kubernetes/apps/vpn/pod-gateway/downloads/secrets.sops.yaml`) is
  encrypted to the existing repo age recipient — to use it on this cluster,
  you'll either need to add the WSL cluster's age public key as an
  additional recipient OR re-encrypt the file with the WSL key after
  `03-sops-keys.yml` has provisioned it. Until that's done, qbittorrent
  and the *arr stack will fail to reconcile (they `dependsOn` pod-gateway).

## Bootstrap

```bash
# 1. Provide your GitHub PAT
export GITHUB_TOKEN=$(op read 'op://Private/GitHub Flux Token/credential')

# 2. Run the full bootstrap chain
task bootstrap:wsl
```

This runs four Ansible playbooks in sequence:
1. **`01-talos-bootstrap.yml`** — `talosctl cluster create docker`
   (1 controlplane + 2 workers); fetches kubeconfig to `~/.kube/config-homelab-wsl`.
   Talos ships with no CNI, so nodes will register as `NotReady`.
2. **`02-cni-bootstrap.yml`** — `helm install` Cilium. The CNI choice and
   its values are read from `kubernetes/clusters/wsl/cluster-settings.yaml`
   (`CNI: cilium`, `CILIUM_IPAM_MODE: cluster-pool`). After
   this step, nodes go `Ready` and pods can be scheduled.
3. **`03-sops-keys.yml`**: creates the decryption Secrets of Flux,
   `sops-age-class` and `sops-age-apps`, from
   `~/.config/sops/age/class-homelab-wsl.txt` and `apps-homelab-wsl.txt`
   ([`flux-lockdown.md`](../operations/flux-lockdown.md#the-decryption-secrets)).
   It makes no key: restore both files from the off-site kit first
   ([`disaster-recovery.md`](../operations/disaster-recovery.md)). It
   refuses a file whose public key is not the one of git.
4. **`04-flux-install.yml`** — `flux bootstrap github` against
   `kubernetes/clusters/wsl/`. Requires `GITHUB_TOKEN` with `repo` scope
   (or fine-grained: Contents RW + Administration RW + Metadata R on this
   repo).

After step 4, **everything is GitOps**. Push to the tracked branch and
Flux reconciles.

## Cilium on Talos-in-Docker (and why `homelab-wsl` used to run Flannel)

`homelab-wsl` runs Flannel because Cilium, with its default values, could
not start on Talos-in-Docker on WSL2. That turned out to be avoidable: the
blocker is a capability Cilium asks for, not one it needs. Talos' Cilium
guide drops it (pods can't load kernel modules on Talos anyway), and so does
the shared HelmRelease now (`securityContext.capabilities`,
`cgroup.autoMount.enabled: false`). `homelab-wsl-02` runs Cilium that way,
tested on 2026-11-05 (`talos/wsl-02/README.md`). `homelab-wsl` moved from
Flannel to Cilium in place on 2026-11-06 (Cilium next to Flannel, one node
at a time, pods recycled; research note
2026-11-06-flannel-to-cilium-rehearsal), keeping cluster-pool IPAM on
`10.46.0.0/16`. What blocked the default values:

- Cilium's `clean-cilium-state` init container requests `CAP_SYS_MODULE`
  (along with `CAP_SYS_ADMIN`, `CAP_NET_ADMIN`, `CAP_SYS_RESOURCE`).
- The WSL2 kernel rejects `SYS_MODULE` cap requests in nested containers
  with `EPERM`, even when the outer container is privileged and the
  bounding set is widened via Talos `baseRuntimeSpecOverrides`.
- runc fails before Cilium's logic runs, regardless of Cilium version.
  Reproduced empirically with a 5-line busybox pod requesting just
  `SYS_MODULE`. All other caps work fine after widening the bounding
  set; only `SYS_MODULE` is rejected.
- Cilium has acknowledged the desire to drop this requirement
  ([cilium#13768](https://github.com/cilium/cilium/issues/13768),
  open since 2020) but no fix has shipped. The community-suggested
  workaround (custom WSL2 kernel) addresses different runtime issues
  (iptables/conntrack modules), not the cap-apply error at startup.

### Since the move

Every cluster runs Cilium with kube-proxy replacement, so `NetworkPolicy`
(and `CiliumNetworkPolicy`) is enforced everywhere, and Hubble is available.
Both get their LoadBalancer IPs from Cilium LB IPAM + L2 announcements
(MetalLB left `homelab-wsl` on 2026-11-06), and neither runs kube-proxy. A
kernel NFS mount can't reach a ClusterIP without kube-proxy: mount a node
address instead (nfs-server).
| L2/BGP LB | ✗ (no LB on WSL anyway) | ✓ |

### Apps excluded from WSL because of this

- **`vpn/pod-gateway`** — relies on `CiliumNetworkPolicy` to force
  qbittorrent/*arr egress through the VPN. Without enforcement, traffic
  could leak via the host network (DMCA exposure for qbittorrent).
- **`media/qbittorrent`** and **`media/prowlarr`** — both depend on
  `pod-gateway` for VPN routing.

`sonarr`, `radarr`, and `recyclarr` *are* deployed on WSL — they're
indexers/coordinators that don't push traffic over the VPN.

## Verify

```bash
export KUBECONFIG=~/.kube/config-homelab-wsl

kubectl get nodes
flux get all -A
task cluster:resources
```

## Iterate

```bash
task cluster:reconcile:wsl
```

## Teardown / reset

```bash
task talos:destroy:wsl
task talos:reset:wsl    # destroy + recreate
```

## What's different from the MS-01 cluster

This cluster shares all manifests under `kubernetes/apps/` with the MS-01
cluster. Per-cluster differences live in
`kubernetes/clusters/wsl/cluster-settings.yaml`:

| Setting | WSL | MS-01 |
|---|---|---|
| `STORAGE_CLASS_DEFAULT` | `local-path` | `ceph-block` |
| `STORAGE_CLASS_BULK` | `local-path` | `nfs-bulk` |
| `BULK_PVC_SIZE` | `10Gi` | `10Ti` |
| LB allocation | (none — Services pend) | Cilium L2/BGP on `10.10.91.0/24` |
| Ingress hostnames | `*.internal.tnwks.us` | `*.it3e.xyz` (external), `*.internal.tnwks.us` (internal) |

Apps not deployed on the WSL cluster:
- `storage/rook-ceph` — no real disks (`local-path` is the default class)
- `networking/cloudflared` — public tunnel terminates on MS-01
- `production/uisp` — lives on MS-01

Apps that are deployed but require USB passthrough to function:
- `production/frigate` (Coral TPU)
- `home-automation/zwave-js-ui` (Aeotec Z-Stick)

See [usb-passthrough.md](usb-passthrough.md).

## Troubleshooting

### `talosctl cluster create` hangs
- Docker should have at least 8GB of memory allocated
- Ports 50000–50099 must be free

### Flux can't decrypt SOPS secrets
- Verify both Secrets exist:
  `kubectl -n flux-system get secret sops-age-class sops-age-apps`
- `03-sops-keys.yml` checks the public key of each key file against
  `KEYS` in `kubernetes/apps/flux-system/lockdown/lockdown.py`. A new key
  opens no file of git: restore the key files from the off-site kit.

### LoadBalancer services pending
- Expected — no LB controller on this cluster. Use `kubectl port-forward`
  or NodePort.

### qbittorrent / *arr pods stuck Pending
- They `dependsOn: cluster-apps-pod-gateway-downloads`. Check
  `flux get kustomizations -A | grep pod-gateway`. If pod-gateway can't
  start, the *arr stack won't either. Most common cause: VPN secret not
  decryptable on this cluster (see Prerequisites).

### Frigate / zwave-js-ui pods crash on startup
- USB device probably isn't reaching the Talos container. Walk down the
  chain in [usb-passthrough.md](usb-passthrough.md#verification-commands).
