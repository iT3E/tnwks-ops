# Multi-site WSL: two clusters, one mesh

**Status: design (2026-11-05).** Nothing here is built. It describes the
target for the two WSL clusters and how an app moves between them, for
[Windows patching](../operations/windows-patching.md) and for real
failures. The [spike plan](#spike-plan) comes before any of it is built.
The routed network is going in in stages: the router side is applied, and
[Stage A](#stage-a-the-distros-as-border-routers) puts the tunnels and FRR
on the distros ([what B and C still need](#stages-b-and-c-still-open)).

| | wsl-01 | wsl-02 |
| --- | --- | --- |
| Windows host | `DESKTOP-HKE05KI`, `10.10.91.142`, wired | `WSL-02`, `10.10.91.112`, on wifi |
| Cluster | `homelab-wsl` | `homelab-wsl-02` |
| Role | primary for the home apps; standby for wsl-02's | primary for the non-critical apps; standby for wsl-01's key apps |
| Detector | Coral (Windows service, `zmq`) | RTX 3080 (Windows service, `zmq`) |

## Goals

- Both clusters run Cilium, joined by Cilium Cluster Mesh.
- Any movable app can run on either site. Moving it is a runtime switch
  that takes seconds to minutes: no pull request, no DNS change, and
  nothing on GitHub or CI has to be working.
- LAN and public clients use the same names and addresses whichever site
  is serving.
- Git still describes everything, including each app's default site.
  Flux is still the only thing that applies manifests.
- A planned move loses no data. An unplanned one loses at most the
  replication lag, and promoting a database stays a human decision.

## Superseded: placement map by pull request

The first design (second-cluster plan, 2026-11-04) moved an app by
changing a placement map in a PR, with DNS records generated from it by
Terraform in CI. It is replaced because it puts GitHub, Actions, a runner
on the surviving site, Flux's sync interval and a Terraform apply in the
path of every failover, which is exactly when some of them are likely to
be broken. A failover PR also has to be merged by CI, which needs a bot
token that can bypass review. The default site for each app still lives in
git (below); only the switch moved out of it.

## Topology

```mermaid
flowchart TB
    internet(("Internet"))
    cf["Cloudflare<br/>one tunnel per cluster"]

    subgraph rtr["sce-rtr01 · RB5009"]
        bgp["BGP<br/>prefers wsl-01"]
        wgs1["wg-site1"]
        wgs2["wg-site2"]
    end

    subgraph lan["VLANs"]
        v910["910 · clients, both hosts"]
        v610["610 · cameras"]
    end

    subgraph a["DESKTOP-HKE05KI · 10.10.91.142 · wired"]
        subgraph ad["WSL distro · border router (FRR)"]
            subgraph ac["homelab-wsl · id 1 · Cilium<br/>nodes 10.5.0.0/24 · pods 10.46.0.0/16"]
                aapps["apps · ingress · clustermesh-apiserver"]
            end
        end
        coral["Coral detector service"]
    end

    subgraph b["WSL-02 · 10.10.91.112 · wifi"]
        subgraph bd["WSL distro · border router (FRR)"]
            subgraph bc["homelab-wsl-02 · id 2 · Cilium<br/>nodes 10.6.0.0/24 · pods 10.44.0.0/16"]
                bapps["apps · ingress · clustermesh-apiserver"]
            end
        end
        gpu["GPU detector service<br/>RTX 3080"]
    end

    internet --> cf
    cf --> aapps & bapps
    v910 --- rtr
    v610 --- rtr
    wgs1 <-->|"WireGuard"| ad
    wgs2 <-->|"WireGuard over wifi"| bd
    aapps <-.->|"Cluster Mesh"| bapps
    aapps -->|"zmq"| coral
    bapps -->|"zmq"| gpu
```

Each WSL distro becomes its site's border router. It holds a WireGuard
tunnel to the router, runs FRR, peers BGP with its own Cilium nodes on the
Docker bridge, and passes their routes on to the router. The router never
needs to know which Docker container is which node.

## Addressing

Cluster Mesh needs a unique cluster name and ID per cluster, and pod
ranges that don't overlap. wsl-02 gets its ranges before its bootstrap;
changing them later means rebuilding the cluster.

| | `homelab-wsl` (exists) | `homelab-wsl-02` (decided 2026-11-05) |
| --- | --- | --- |
| Cluster ID | 1 | 2 |
| Docker bridge (nodes) | `10.5.0.0/24` | `10.6.0.0/24` |
| Pods | `10.46.0.0/16` (Cilium cluster-pool; `10.42` under Flannel until 2026-11-06) | `10.44.0.0/16` |
| Services | `10.43.0.0/16` | `10.45.0.0/16` |
| BGP ASN (Cilium nodes) | 64601 | 64602 |
| BGP ASN (distro FRR) | 64611 | 64612 |
| WireGuard to the router | `wg-site1` | `wg-site2` |

The router is ASN 64600. Shared service addresses (the ingress VIP, MQTT)
come from one new pool, `10.10.95.0/24`, which both clusters' Cilium LB
IPAM hand out with the same address per service. None of these ranges is
in use in `infrastructure/terraform/modules/mikrotik` or the Talos configs
today; the spike confirms against the live router.

## Network

### Why a routed network

Cluster Mesh needs every node to reach the other cluster's nodes and pods
without address translation. Today nothing outside a host can reach its
nodes: they sit behind Docker's NAT, then WSL's NAT, then Windows. The LAN
bridge (portproxy, socat, UDP relays) only forwards chosen ports.

### WireGuard: one interface per site

- Each distro dials a WireGuard tunnel to the router. The distro starts the
  connection, so WSL's NAT and its changing address don't matter
  (persistent keepalive keeps it open).
- **One WireGuard interface per site on the router, one peer each.**
  WireGuard picks the peer by the packet's destination address, and both
  sites announce the same shared VIP, so two peers on one interface would
  fight over it. With one peer per interface, BGP picks the interface and
  the peer follows. `wg01` stays the admin VPN.
- Each `wg-site` interface is its own zone in the router's zone firewall,
  allowed to reach what the clusters need (cameras, MQTT clients, the
  other site) and nothing else.
- MTU 1420 on the tunnels. Cilium's MTU is set explicitly to match,
  because it only sees the Docker bridge's 1500 and doesn't know about the
  tunnel. The spike measures the real path MTU over wsl-02's wifi.

### BGP

```mermaid
flowchart LR
    subgraph s1["site 1"]
        n1["Cilium nodes<br/>AS 64601"] -->|"pod CIDRs<br/>VIPs"| f1["distro FRR<br/>AS 64611"]
    end
    subgraph s2["site 2"]
        n2["Cilium nodes<br/>AS 64602"] -->|"pod CIDRs<br/>VIPs"| f2["distro FRR<br/>AS 64612"]
    end
    f1 -->|"wg-site1<br/>+ docker subnet"| r["sce-rtr01<br/>AS 64600"]
    f2 -->|"wg-site2<br/>+ docker subnet"| r
    r -->|"other site's routes"| f1 & f2
```

- Cilium's BGP control plane on every node peers with its distro's FRR at
  the Docker bridge gateway (`10.5.0.1`, `10.6.0.1`), which is directly
  connected, so BGP doesn't depend on the tunnel.
- Cilium announces each node's pod CIDR and the LoadBalancer addresses it
  serves. FRR adds the Docker subnet and passes everything to the router,
  with itself as next hop.
- **The router prefers wsl-01** for the shared VIPs (a routing filter on
  the `wg-site2` session sets a lower local preference). wsl-02's
  announcement takes over when wsl-01's session drops.
- Hold timer 9 seconds (keepalive 3), so a dead site is withdrawn in under
  10 seconds. Graceful restart on, so a Cilium agent restart doesn't flap
  the routes.
- All of the router side (interfaces, peers, zones, BGP connections,
  filters) is Terraform in `modules/mikrotik`, like the rest of the router.
  The distro side (WireGuard, FRR, the rules below) is Ansible, roles
  `wsl_*`.

### The distro as a router

- IP forwarding on. Static routes aren't needed: FRR learns its own
  cluster's routes from the nodes and the other site's from the router.
- **Docker 28 drops routed traffic into a bridge network** unless the
  network's gateway mode is `routed` or `nat-unprotected`. The Talos
  network needs one of them, plus a masquerade exemption so traffic from
  the nodes to the other site leaves with its real address. `routed` breaks
  talosctl (no host port publishing), so it's `nat-unprotected` with
  `enable_ip_masquerade=false` and a fixed bridge name, set when the network
  is created (Stage B below); talosctl reuses a network made beforehand.
- Cilium native routing, with `ipv4NativeRoutingCIDR` covering both pod
  ranges, so pod-to-pod traffic across sites isn't masqueraded. VXLAN would
  only need node routes, but it stacks a tunnel inside WireGuard; BGP is
  needed for the VIPs anyway.
- **Camera ingest stays off WireGuard.** Frigate pulls RTSP the way it does
  today: out through Docker, WSL and Windows' NAT. Only traffic that
  arrives through the tunnel goes back through it: the distro marks
  connections that came in on `wg-site` (connmark) and routes their replies
  back through it with a policy rule. Everything else keeps the default
  route.

### Packet paths

```mermaid
sequenceDiagram
    participant C as LAN client
    participant R as sce-rtr01
    participant D as distro (FRR)
    participant N as Cilium node
    participant P as app pod (either site)
    C->>R: https://app.internal.tnwks.us (shared VIP)
    R->>D: best BGP path: wg-site1 while wsl-01 is up
    D->>N: next hop learned from Cilium
    N->>P: Cilium LB to ingress, global service picks the live backend
    P-->>N: reply
    N-->>D: reply
    D-->>R: connmark: back through wg-site1
    R-->>C: reply
```

Pod to pod across sites: pod `10.46.x` to its node, the Docker bridge, the
distro, `wg-site1`, the router, `wg-site2`, wsl-02's distro, its node, pod
`10.44.x`. No NAT anywhere on the way.

### Router capacity

Measured on 2026-11-05 at about 00:25:

- RB5009UG+S+, RouterOS 7.25, 4 ARM64 cores. 9 to 11 percent total CPU,
  with the clock scaled down to 350 to 700 MHz at the time.
- Camera VLAN 610 to VLAN 910: about 54 Mbps live, and 55 Mbps averaged
  over 10.3 days of uptime (6.13 TB received on `bridge-lan-vlan610`).
- No FastTrack rule (65 filter rules), so today's camera traffic already
  takes the router's full path. The existing WireGuard interfaces are
  nearly idle.

Published RB5009 WireGuard results run to about 300 Mbps for one TCP flow,
400 to 800 Mbps per tunnel, and over 1 Gbps across several tunnels
([r/mikrotik](https://www.reddit.com/r/mikrotik/comments/13ckqkn/rb5009_wireguard_performance/),
[Improving the RB5009 WireGuard performance](https://blog.louis-vallat.dev/improving-the-rb5009-wireguard-performance/),
[MikroTik forum](https://forum.mikrotik.com/t/routeros-wireguard-performance-other-tunneling/183496)).
So even 100 Mbps of cameras through a tunnel would cost the router roughly
10 to 20 percent more CPU. With camera ingest kept off the tunnels, normal
tunnel traffic is single-digit Mbps: LAN clients on the VIPs, mesh control
traffic, Postgres replication, with spikes while someone watches live
camera views.

**The tighter link is wsl-02's wifi**: 270 Mbps reported, realistically
120 to 170 Mbps of TCP, shared in both directions. With Frigate failed over
to wsl-02, about 100 Mbps of camera streams (with the three planned
cameras) arrives over that wifi on top of replication and the tunnel.
**Decided 2026-11-05: wsl-02 stays on wifi for now, and Frigate may
underperform there while failed over.** Wiring it needs new copper and new
hardware first. Frigate keeps its normal profile on wsl-02; dropped frames
or recording gaps during a failover are accepted. When it's wired, move the
DHCP reservation to the 2.5GbE port's MAC.

### The router side in Terraform

Applied. The inputs are hand-written in
`infrastructure/terraform/environments/prod/mikrotik/site-tunnels.tf`; the
BGP resources are `modules/mikrotik/bgp.tf`. The router BGP spike
(2026-11-06) ran against exactly this config from throwaway namespaces on
both hosts: both tunnels and sessions came up, the shared VIP preferred site
1 and failed over in 1.3 s (FRR stopped) or about 8 s (site silent), and
connmark return routing was required.

| | `wg-site1` (homelab-wsl) | `wg-site2` (homelab-wsl-02) |
| --- | --- | --- |
| Router address / distro address | `10.10.33.1/30` / `10.10.33.2` | `10.10.34.1/30` / `10.10.34.2` |
| Router listen port | 51823 | 51824 |
| Accepted from (Windows host, VLAN 910) | `10.10.91.142` | `10.10.91.112` |
| Firewall zone | `wsl-site1` | `wsl-site2` |
| Distro FRR ASN | 64611 | 64612 |
| Local preference for shared VIPs | 100 | 50 |

- **WireGuard**: MTU 1420, no endpoint on the router side (the distro
  dials in). Each peer's allowed addresses are its tunnel address, its node
  subnet, its pod range and the VIP pool. The router's private keys are in
  the MikroTik SOPS file; each distro's is `wsl_site_wireguard_private_key`
  in `infrastructure/ansible/inventory/host_vars/<distro>/secrets.sops.yml`.
  The router's public keys are the module's `wireguard_public_keys` output
  (copied into each distro's host_vars, `wsl_site_routing_router_public_key`).
- **Firewall**: to the router, each tunnel's UDP port from its Windows host
  only, and tcp/179 from its distro's tunnel address only. Forward: VLAN 910
  and the admin VPN (`vpn`) to each site's nodes, pods and the VIP pool;
  site to site between nodes and pods (Cluster Mesh). Replies are the global
  established/related accept. Nothing is opened from a site to the LAN or the
  internet.
- **BGP**: instance `as64600`, router ID `10.10.91.1`, one eBGP connection
  per site to the distro's tunnel address, hold time 9 s, keepalive 3 s. In
  from each site: its node subnet (exactly `/24`), its pod range (`/16` to
  `/24`) and VIPs from `10.10.95.0/24` (only `/32`, so both sites announce
  the same prefix and local preference decides). Out to each site: the other
  site's node subnet and pod range, not the VIPs. Everything else is
  rejected (a RouterOS filter chain's default).
- **Not covered**: graceful restart can't be configured on the router
  (provider v1.99.1 has no argument; RouterOS 7 has no setting), so it's for
  Cilium and FRR in the distro. Site to LAN (MQTT clients, cameras over the
  tunnel) stays closed until something needs it. The router's strict
  reverse-path filter drops a VIP reply that comes back through the site
  that isn't the VIP's best path; with connmark return routing in the distro
  that shouldn't happen.

### Stage A: the distros as border routers

Role `wsl_site_routing` (`infrastructure/ansible/roles/wsl_site_routing/`,
playbook `wsl-distro.yml`, tag `site-routing`), on where a distro's
host_vars sets `wsl_site_routing_enabled`; both do. CI checks it on the
pull request and applies it on merge (`ansible-hosts.yaml`). Stage A
changes nothing a cluster uses today: no traffic arrives on the tunnels
until something announces a pod CIDR or a VIP. Each distro does learn the
other site's node subnet, routed into its tunnel, but nothing uses it yet,
and it can't carry traffic before Stage B (below).

| | site 1 (`DESKTOP-HKE05KI-ubuntu`) | site 2 (`WSL-02-ubuntu`) |
| --- | --- | --- |
| Tunnel | `wg-site1`, `10.10.33.2/30`, to `10.10.91.1:51823` | `wg-site2`, `10.10.34.2/30`, to `10.10.91.1:51824` |
| FRR ASN / router ID | 64611 / `10.10.33.2` | 64612 / `10.10.34.2` |
| Cilium peer group (Stage C) | `10.5.0.0/24`, AS 64601 | `10.6.0.0/24`, AS 64602 |
| Docker network (bridge looked up by name) | `homelab-wsl` | `homelab-wsl-02` |

- **WireGuard: `wg-quick@wg-site<N>`** (`/etc/wireguard/wg-site<N>.conf`),
  in the distro's root namespace, so its UDP leaves `eth0` and Windows NAT
  gives it the host's VLAN 910 address, which the router requires. MTU 1420,
  `AllowedIPs = 0.0.0.0/0` (LAN clients' sources are arbitrary; the router
  restricts), keepalive 25, and `Table = off`: routes come from FRR, replies
  from the connmark table. The private key is its own 0600 file, set by the
  first `PostUp`, so the config has nothing secret and its diff can be shown.
  The second `PostUp` puts back the connmark table's route, which goes away
  with the interface.
- **FRR 10.5 in a container: `tnwks-frr.service`**, a systemd unit around
  `docker run --rm --network host` with the image pinned by digest
  (`quay.io/frrouting/frr:10.5.0@sha256:…`) and `/etc/tnwks-frr` mounted
  read-only. Why a container: Ubuntu noble ships FRR 8.4, and FRR's apt
  repository needs an `apt update`, which fails on `DESKTOP-HKE05KI`. Why
  systemd around it rather than a restart policy: ordering after dockerd,
  `systemctl status`/`journalctl -u tnwks-frr` like the other `tnwks-*`
  units, and a restart when dockerd restarts. The image's entrypoint is
  tini, so the daemons are reaped (the spike's zombie `bgpd` came from
  replacing the entrypoint with `sleep`); no `--init`. Every config is
  checked with the pinned image's `vtysh --dryrun` before it's written; a
  change restarts the container, which sends NOTIFICATION, so the router
  moves any VIP at once.
  - To the router: timers 3/9, connect 5, graceful restart left at FRR's
    default (helper only). Out (`TO-RTR`): exactly what the router accepts,
    the node subnet (a `network` statement on the connected bridge route,
    so it's announced now, and withdrawn while the Docker network is gone),
    pod CIDRs `/16` to `/24` in the site's range, and `/32`s from the VIP
    pool. In (`FROM-RTR`): the other site's node subnet and pod CIDRs,
    installed in the main table.
  - Ready for Stage C: `bgp listen range <node subnet> peer-group CILIUM`
    (remote AS 64601 or 64602), timers 3/9, graceful-restart helper, in
    filter pod CIDRs and VIP `/32`s, `maximum-prefix 512`, `maximum-paths 8`
    (ECMP across nodes with the same VIP), and an out route-map that denies
    everything.
- **Forwarding and return routing: `tnwks-site-routing.service`**, a oneshot
  unit around `/usr/local/bin/tnwks-site-routing` (settings in
  `/etc/default/tnwks-site-routing`). It builds its own chains with
  `iptables-restore --noflush`, so a re-run (`systemctl reload
  tnwks-site-routing`) replaces them in place, and jumps to them once from
  the built-in chains and `DOCKER-USER`. It runs at boot after dockerd and on
  every apply that changes it.
  - `ip_forward=1`, `rp_filter=2` (also `/etc/sysctl.d/90-tnwks-site-routing.conf`).
  - Connmark: mangle `PREROUTING -i wg-site<N>` NEW sets bit `0x10000` on
    the connection; `PREROUTING -i <bridge>` copies it back onto the reply
    packets; `ip rule fwmark 0x10000/0x10000 lookup 200` (priority 1000),
    and table 200 holds `default dev wg-site<N>`. Never in `OUTPUT`: the
    distro's own frag-needed ICMP would follow the mark into the tunnel and
    break path MTU discovery.
  - MSS clamping on `wg-site<N>` both ways: set to 1380 on SYNs coming in,
    clamp to PMTU on SYNs going out.
  - Filter (`TNWKS-SR-FWD`, from `DOCKER-USER`): from the tunnel only to
    this site's node subnet, pod range and the VIP pool; anything else is
    dropped. Allowed traffic returns to Docker's own rules, it isn't
    accepted here.
  - `TNWKS-SR-MISROUTED`, a counted drop: a reply to a tunnel connection
    about to leave by `eth0` (the tunnel is down, so the table's route is
    gone), and anything from the VIP pool leaving by `eth0`. Without it those
    leave quietly past Docker's masquerade and Windows drops them.
    `iptables -vL TNWKS-SR-MISROUTED` shows the count; nothing alerts on it
    yet.
  - The bridge is looked up from the Docker network's name on every run
    (its `com.docker.network.bridge.name`, else `br-<id>`), so after Stage B
    renames it a `systemctl reload tnwks-site-routing` picks it up
    (`recreate-network.sh` does it; an Ansible apply doesn't, since nothing
    in the role changed). Without the network, the bridge rules are left
    out and the rest applies.

### Stages B and C

- **Stage B, the Docker networks.** Until then nothing on the tunnel reaches
  a node: Docker 28's nat-mode bridge drops routed traffic into it (raw
  `PREROUTING` drops per container address), and Docker masquerades the
  nodes' traffic to the other site to the distro's tunnel address, which
  the router's site-to-site policy doesn't allow. Stage B recreates each
  network as `nat-unprotected` with `enable_ip_masquerade=false` and a fixed
  bridge name (`br-site1`, `br-site2`), and the distro masquerades the node
  subnet out of `eth0` only (`wsl_site_routing_masquerade`, on in both
  distros' host_vars; next to Docker's nat-mode MASQUERADE it changes
  nothing, both rewrite to `eth0`'s address).
  - Where it's set: `talos_clusters.<site>.docker_network`
    (`inventory/group_vars/all/talos.yml`). `01-talos-bootstrap.yml` creates
    the network with it when it's missing (labels `talos.owned` and
    `talos.cluster.name`, explicit gateway), so a rebuild comes up right:
    talosctl 1.13 and 1.14 both reuse it. An existing network is only
    compared, and a difference is a warning
    (`-e talos_docker_network_strict=true` makes it fail).
  - Options are immutable, so a running cluster moves with
    `talos/wsl/recreate-network.sh` (`task talos:network:wsl`, or on
    WSL-02's distro the script itself). The containers aren't recreated:
    `docker stop -t 120`, disconnect, rm, create with the same subnet,
    gateway and labels plus the new options, `connect --ip <same address>`,
    start, then `systemctl reload tnwks-site-routing` (the bridge name
    changed) and a wait for the Talos and Kubernetes APIs. Volumes, binds,
    restart policy and the published `127.0.0.1` ports (so talosconfig and
    kubeconfig) stay as they are. Before anything goes down it checks the
    options on a scratch network and refuses when a bind source is missing
    (site 1's worker-2: `/dev/bus/usb`, the Z-Stick, E:). Docker would
    otherwise start the node with an empty directory in its place.
  - **About 90 s down per site** (rehearsed 2026-11-06 on a throwaway
    cluster on WSL-02, 6 runs): Services go at once (Talos's graceful
    shutdown takes about 30 s), the Kubernetes API is out about 45 s, the
    Talos API 2-3 s, and the swap itself is under a second. After that,
    each app needs its own start time. Deployment pods come back as new
    pods. Order of the nodes doesn't matter.
  - Order: the masquerade on first (merged and applied before the window;
    without it the nodes have no internet egress after the swap and image
    pulls fail), then site 2, then site 1. Per site:
    `recreate-network.sh --dry-run <cluster> <bridge>`, then the run.
    Afterwards, check the BGP sessions (`docker exec tnwks-frr vtysh -c
    'show bgp summary'`). The router loses the node subnet while the bridge
    is gone. On site 2, the Cilium sessions drop with the nodes and peer
    again once the agents are back, after about a minute; graceful restart
    is 30 s, so their routes are withdrawn first.
  - Rollback: `recreate-network.sh --rollback <cluster>` recreates it with
    only the MTU option, as talosctl made it (same 90 s). The masquerade can
    stay on.
  - With `nat-unprotected`, Docker accepts every port from any routed
    interface: `TNWKS-SR-FWD` (tunnel to node subnet, pod range and VIP
    pool only) and the router's policy are the only filters.
- **Stage C, Cilium's BGP control plane** toward FRR at the bridge gateway
  (`10.5.0.1`, `10.6.0.1`). `bgpControlPlane.enabled` is
  `CILIUM_BGP_ENABLED` in the shared HelmRelease; the peering is
  `kubernetes/apps/kube-system/cilium/bgp` (Flux Kustomization
  `cilium-bgp`, listed per cluster):
  - `CiliumBGPClusterConfig` on every node: local AS `CILIUM_BGP_LOCAL_ASN`
    (64601/64602), peer `CILIUM_BGP_PEER_ADDR` / `CILIUM_BGP_PEER_ASN`
    (64611/64612).
  - `CiliumBGPPeerConfig`: timers 9/3/5 like the router's, graceful restart
    30 s (FRR is a helper, so an agent restart doesn't withdraw a VIP; a node
    that really died keeps its routes in FRR that long).
  - `CiliumBGPAdvertisement`: each node's `PodCIDR`, and the
    `LoadBalancerIP` of Services labelled `tnwks.us/shared-vip: "true"`.
  - `CiliumLoadBalancerIPPool` `shared-vip` (`SHARED_VIP_POOL`,
    `10.10.95.0/24`), for those Services only, and only by asking for an
    address: the same one in both clusters.

  homelab-wsl-02 runs it first. homelab-wsl follows after its move to
  Cilium. The router learns the pod CIDRs and VIPs from then on, but the
  tunnel only carries client traffic after Stage B. No Service has a shared
  VIP yet. Non-TCP traffic over the tunnel relies on PMTUD (MSS clamping
  only covers TCP). Cilium's pod MTU stays 1500.
- **Monitoring.** The tunnel's handshake, the BGP sessions and the misrouted
  counter have no alert yet.

## Shared VIPs (live since 2026-11-06)

Cilium LB IPAM allocates service addresses from `10.10.95.0/24` (pool
`shared-vip`). The sites announce them over BGP. The router splits the pool
into halves, each preferred by one site (local preference 100, the other 50).
When both sites announce a VIP, it moves to the other site within the BGP hold
time (9 s, or immediately after a clean FRR stop):

| VIP | Preferred | Names (router site records, `dns-sites.tf`) |
| --- | --- | --- |
| `10.10.95.10` | homelab-wsl | `hass`, `firefly`, `grafana`, `grafana-embed`, `mealie-embed`, and on site 1 only `agents` (the Control UI of the household agent), `agents-sandbox`, `infra-agents`, `infra-agents-sandbox` |
| `10.10.95.11` | homelab-wsl | `mqtt` (Mosquitto) |
| `10.10.95.12–17` | homelab-wsl today | `oauth2`, `frigate`, `zwave`, `obsidian-couchdb`, `blackbox-exporter`, `hajimari` (in that order) |
| `10.10.95.200` | homelab-wsl-02 | `transcriber`, `changedetection`, `immich`, `immichframe`, `kitchen-screensaver`, `qbittorrent`, `jellyfin`, `wazuh`, `unifi`, `prowlarr`, `radarr`, `sonarr`, and on site 2 only `ski` |
| `10.10.95.201` | homelab-wsl-02 only | `wazuh-agents` (TCP 1517) |
| `10.10.95.202` | homelab-wsl-02 only | `valheim` (UDP 2456–2457) |
| `10.10.95.203` | active UniFi controller | `unifi` for AP inform and STUN (VLAN 900) |

The `.10` and `.200` addresses serve internal ingress (`networking/ingress-nginx-internal-vip-wsl` and
`-vip-wsl-02`, `externalTrafficPolicy: Cluster`). Either site's ingress serves
an app deployed on both sites, because the app's Service is global over Cluster
Mesh (`service.cilium.io/global: "true"`, `affinity: local`) and its Ingress goes
through the Service (`nginx.ingress.kubernetes.io/service-upstream: "true"`;
ingress-nginx otherwise uses EndpointSlices, which have no remote backends).
Measured: failover 0 failed requests, failback 5.6 s.

For an internal ingress app on both sites, deploy it at 0 on the standby, make the
Service global, add `service-upstream` to its internal Ingress, use
`${OAUTH2_PROXY_URL:=…}` for an oauth2-proxy `auth-url` (homelab-wsl-02 has
none of its own), then a site record for its name on the VIP of the site that
runs it. `observability/tests/test_internal_dns_records.py` holds each host
of an internal Ingress of homelab-wsl to a record in `dns-sites.tf`, except the
site-local UIs that reach it through the wildcard on purpose (below). A
single-site app can use a dedicated VIP that the serving site
advertises. Move its `*-ingress-vip` Kustomization alongside the app and its
state. For `oauth2`, the Valkey session store is part of that placement.
Direct services such as Valheim and UniFi inform have their own VIPs.
The site-local Prometheus, Alertmanager, and Pyrra instances retain separate
operator access ([observability operations](../operations/observability-operations.md#access-per-site)).

Clients that may reach the VIPs: VLAN 910, the admin VPN, the mobile VPN
(VIPs only). A client behind a site (its pods, the WSL host) reaches that
site's own ingress: each distro prefers its cluster's announcement.

Known issues:
- Cilium L2 announcements ignore `externalTrafficPolicy`, so L2-announced VIPs
  use `Cluster` (`LB_EXTERNAL_TRAFFIC_POLICY`).
- Replacing a shared-VIP Service with one of another name can leave the old
  frontend in the agents (`frontend already owned by another service`), and the
  new one isn't announced: restart the agents, one node at a time.
- The router answers AAAA for these names with NXDOMAIN, which musl (Alpine)
  resolvers treat as "no such name"; glibc clients are fine.

### Names under the apex

Effort 0016 gives each app one name under the apex, the same on the LAN and
off it. The router holds the LAN answer: the map `apex_apps` in
`dns-sites.tf` has one entry for each app name, with its address and
`lan_only`. The root makes an A record for each entry, and a dummy AAAA
(`::ffff`) for a LAN-only one, so a LAN-only name gets no NXDOMAIN for AAAA.
The records are plain names, not `match_subdomain`, so each answers its own
name only. The first entry is the test name `apex-test` (WS2): LAN-only, on
the shared VIP of site 1, with no Ingress and no probe. It goes when the
checks below pass (task 2.8 of the plan). The internal records above stay
until the clean-up of the effort.

The entry `oauth2` is the sign-in server: on its own VIP, and not
LAN-only, because it has a public path too. On the LAN the internal controller
of site 1 answers it, and off the LAN the public one does. Both lead to the
same server, sessions and cookie domain, so a session counts on both paths.

`observability/tests/test_internal_dns_records.py` holds these checks on both
sites, each with a test case that fails on purpose:

1. Each apex host of an internal Ingress has an entry. `OPTION_2` lists the
   apps with a public path that keep their LAN path through the tunnel. A name
   leaves the list in the pull request that adds its entry, and a name with an
   entry fails there.
2. Each LAN-only entry has its dummy AAAA.
3. No LAN-only entry is a host of a public Ingress or a record of the
   Cloudflare root.
4. The default certificate of the internal controller names only the apex and
   its wildcard, and no internal Ingress asks cert-manager for its own. Until
   the clean-up, the internal subdomain and its wildcard are allowed too.
5. An entry holds the address of the internal record of its app, or the site 1
   address of the internal wildcard for a UI of site 1, or the shared VIP of
   site 1 for the test name. An app with a VIP local reads its address from it.
6. An entry with no Ingress is on `NO_INGRESS`: `mqtt`, `wazuh-agents`,
   `valheim` and the test name.
7. Each internal Ingress of an app of the map has both names of the app, with the
   same paths, so a path that is refused is refused under both.

To move an app with a public path, the host comes first and the record after:

1. A pull request adds the apex host to its internal Ingress and the app to
   `OPTION_2`. The LAN still takes the public path.
2. When Flux shows the Ingress ready on each site that serves it, a second pull
   request adds the entry to the map and takes the app off `OPTION_2`.

A LAN-only app has its host and its entry in one pull request (check 1). Its
apex name can answer 404 until Flux has the Ingress ready, and its internal name
answers all the time.

The pull request with the entry has a `plan-gate.toml` in the MikroTik root for
the new records and the order of the records. Read the plan of the root there:
additions under `apex_` keys and that order only. After the apply, another pull
request adds the app to `APEX_PROBES` in `observability/inventory.py`, so its
probe asks the apex name.

The default certificate of the internal controller (WS4) has the name set of
option A of the Design Doc of effort 0016 (section 5.1.1) on both sites. The
common name is the apex, and the names are the apex, its wildcard and the
internal wildcard, so each apex name gets a valid certificate on the LAN. The
internal subdomain is not in the list: the certificate authority refuses an
order that names it next to the apex wildcard ("400 malformed", redundant with
a wildcard domain in the same request), and the apex wildcard covers it. The
names are in the shared file
`kubernetes/apps/networking/ingress-nginx/certificates/internal-production.yaml`.
Site 1 got them first, through a patch of the Kustomization
`ingress-nginx-certificates` in `kubernetes/clusters/wsl/apps.yaml`. The
shared file now holds the same spec (the same common name, and the same names
in the same order), so the patch is gone and site 1 orders no new certificate.
Check 4 reads the names of both sites, refuses a patch of the parent that
appends a name, and refuses a name that a wildcard of the same certificate
covers. The checks after a change of the names:

```sh
# On the cluster of each site: Ready is True. Site 2 shows a new revision.
# Site 1 keeps its revision (5): its spec did not change when the patch went.
kubectl -n networking get certificate internal-tnwks-us-production \
  -o jsonpath='{.status.conditions[?(@.type=="Ready")].status} {.status.revision}{"\n"}'
# From a LAN host, the test name on the shared VIP of a site (site 1 10.10.95.10,
# site 2 10.10.95.200): the subject is the apex, and the SAN lists exactly the
# apex, its wildcard and the internal wildcard.
openssl s_client -connect 10.10.95.200:443 -servername apex-test.tnwks.us </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -ext subjectAltName
# An internal name still verifies: Verify return code: 0 (ok).
openssl s_client -connect 10.10.95.200:443 -servername lan-probe.internal.tnwks.us -verify_return_error </dev/null 2>&1 \
  | grep 'Verify return code'
# The same with curl: any HTTP code means the chain verified, exit code 60 means it did not.
curl -sS -o /dev/null -w '%{http_code}\n' --resolve lan-probe.internal.tnwks.us:443:10.10.95.200 https://lan-probe.internal.tnwks.us/
```

The CT entry of each new certificate names exactly the apex, its wildcard and
the internal wildcard, and no app name. There is no waiting period: a change
passes these checks, or its pull request is reverted. If the new certificate is
not issued, revert: the old certificate keeps serving until a new one is ready.
A revert of the move to the shared file brings the patch of site 1 back with the
same names, so site 1 keeps its certificate.

#### Runbook: an apex name fails on the LAN

1. Use the internal name of the app. It answers until the clean-up.
2. Revert the entry in `apex_apps` and apply the MikroTik root. The router
   then forwards the name upstream, as before the entry. If the app is on
   `APEX_PROBES`, take it off in the same pull request.
3. Read the plan of the MikroTik root after the apply: it shows no change.

#### Runbook: the checks of the test name

The owner runs these on a Windows host of the LAN (VLAN 910), whose DNS
server is the router (`10.10.91.1`). Each step ends on its checks: they pass,
or the entry goes back out. There is no waiting period.

Before the merge (OQ-001):

```powershell
ipconfig /all   # DNS Servers: 10.10.91.1
Resolve-DnsName grafana.internal.tnwks.us -Type A -Server 10.10.91.1
Resolve-DnsName grafana.internal.tnwks.us -Type AAAA -Server 10.10.91.1
Resolve-DnsName <an app name with a public path> -Type A -Server 10.10.91.1
Resolve-DnsName apex-test.tnwks.us -Type AAAA -Server 10.10.91.1   # NXDOMAIN
```

Then ask the same four against a public resolver (`-Server <public resolver>`).

After the apply:

```powershell
Resolve-DnsName apex-test.tnwks.us -Type A -Server 10.10.91.1      # 10.10.95.10
Resolve-DnsName apex-test.tnwks.us -Type AAAA -Server 10.10.91.1   # ::ffff, no NXDOMAIN
Test-NetConnection apex-test.tnwks.us -Port 443                    # TcpTestSucceeded True, 10.10.95.10
Resolve-DnsName apex-test.tnwks.us -Type HTTPS -Server 10.10.91.1  # NXDOMAIN from upstream
Resolve-DnsName <an app name with a public path> -Type HTTPS -Server 10.10.91.1
```

`-Type 65` asks the same when this Windows does not know the name HTTPS. The
last answer shows whether the public HTTPS record of the app carries an ECH
key.

Then open `https://apex-test.tnwks.us` in Chrome on a laptop and on a
household phone. The internal controller answers with a certificate warning,
which is expected until the apex is in its default certificate. A DNS error
stops the phase: revert the entry and apply, as in the runbook above.

## Cluster Mesh

```mermaid
flowchart LR
    subgraph c1["homelab-wsl"]
        a1["cilium agents"] --> k1["kvstoremesh"]
        api1["clustermesh-apiserver<br/>LB VIP"]
        a1 --> api1
    end
    subgraph c2["homelab-wsl-02"]
        a2["cilium agents"] --> k2["kvstoremesh"]
        api2["clustermesh-apiserver<br/>LB VIP"]
        a2 --> api2
    end
    k1 -->|"reads remote state"| api2
    k2 -->|"reads remote state"| api1
```

- Requirements: unique `cluster.name` and `cluster.id` (table above),
  non-overlapping pod ranges, Cilium versions within one minor of each
  other, and a shared Cilium CA (the documented setup) so each side trusts
  the other's certificates.
- Each cluster runs a `clustermesh-apiserver` behind a LoadBalancer address
  from its own pool (not shared: each side has to reach the other's).
  KVStoreMesh caches the remote state locally, so agents never talk across
  the tunnel themselves.
- The mesh's TLS material is SOPS-encrypted in git, like other secrets.

### Global services

```yaml
metadata:
  annotations:
    service.cilium.io/global: "true"
    service.cilium.io/affinity: local
```

A Service with the same name and namespace in both clusters, marked
global, gets the endpoints of both. With affinity `local`, traffic stays on
the local site while it has ready endpoints and goes to the other site when
it has none. So when an app scales to 0 on wsl-01 and up on wsl-02,
everything that addresses it (ingress, Home Assistant reaching Frigate or
MQTT) follows it without a change.

Network policy: a selector without a cluster label matches pods in every
cluster unless `policy-default-local-cluster` is set (check the default for
the installed Cilium version). Policies for cross-site traffic name the
cluster with `io.cilium.k8s.policy.cluster`.

## Apps

| Tier | Apps | On a move |
| --- | --- | --- |
| Warm | Mealie, Home Assistant, Firefly, Grafana, storefront API | switchover: database primary and PVC data move |
| Moves, state per site | Frigate, mosquitto | only config moves; each site keeps its own state |
| Stateless | sites | scale up there, down here |
| Cold | Immich | stays down until its home site is back |
| Site 2 only | media stack (prowlarr, qbittorrent, radarr, recyclarr, sonarr) | does not move: down while wsl-02 is down. `bin/site-failover` refuses it (`sites` in `bin/site-failover-apps.json`) |
| Site 2 only, database standby at site 1 | ski planner ([ski-planner.md](../apps/ski-planner.md)) | does not move: down while wsl-02 is down |
| Pinned | zwave-js-ui (Z-Stick) | down while wsl-01 is down. Home Assistant runs without Z-Wave on wsl-02; accepted |
| Not placed | monitoring (Prometheus, Thanos, Alertmanager), the OpenClaw gateway, the browser tool (playwright-mcp, beside the MCP gateway and the fetch proxy of the main agent) | each site runs its own monitoring and watches the other |

Vaultwarden isn't in use and isn't planned for.

**Frigate.** On wsl-02 it detects on the RTX 3080 through a Windows-side
detector service: the same `zmq` pattern as the Coral on wsl-01
([coral-detector.md](coral-detector.md)), with an ONNX model on the GPU.
Role `windows_coral_detector` grows a backend option (Coral or ONNX on
GPU). Passing the GPU into the cluster isn't an option, because Talos
nodes running as Docker containers can't load the NVIDIA support a pod
would need. The detector endpoint and model settings come from per-site
cluster settings. Frigate keeps its own database and recordings on each
site: copying the database across and back would lose track of the
recordings that stay on wsl-01. Old footage stays on wsl-01, and footage
from a failover stays on wsl-02 until its retention removes it.

**mosquitto.** Moves with nothing copied: clients republish their state
and Home Assistant discovery when they reconnect. Its address is a shared
VIP, so LAN clients don't change. Anything that still points at
`10.10.91.142` by IP moves to a hostname first.

## Switching an app

Every movable app is deployed on both clusters from the shared
`kubernetes/apps`. Which site serves it is one variable per app.

- **Git holds the default.** Manifests use substitutions with defaults,
  for example `replicas: ${MEALIE_REPLICAS:=1}`, and each cluster's
  `cluster-settings` sets its side: 1 on the home site, 0 on the standby.
- **A runtime ConfigMap holds the override.** The `cluster-apps` patch in
  `kubernetes/clusters/<cluster>/apps.yaml` adds a third source to every
  app's `postBuild.substituteFrom`: ConfigMap `site-overrides`, `optional:
  true`. Later sources win, so a value there overrides `cluster-settings`.
  Nothing in git creates it; `task failover` does.
- Flux still applies everything. The override only changes one of its
  inputs, so this stays within the repo's rule that Flux is the only thing
  that mutates the cluster.
- **CNPG** uses the same mechanism. Each warm app's Postgres runs in CNPG's
  distributed topology: one cluster per site, `spec.replica.primary` names
  the site that's primary, and the standby replays the primary's WAL from
  S3 (`kubernetes/components/cnpg-standby`; streaming over the mesh can come
  later). The override sets `primary` and the promotion token on both sides.
- An alert fires when a `site-overrides` ConfigMap has existed for more
  than 24 hours, so a failover can't quietly become the new normal.
- Making a move permanent is an ordinary PR to `cluster-settings`, then
  deleting the override.

### Planned switchover

```mermaid
sequenceDiagram
    participant T as task failover
    participant O as old site
    participant N as new site
    T->>N: preflight: replica lag, last PVC restore, capacity
    T->>O: site-overrides: APP_REPLICAS=0, reconcile
    O-->>T: app stopped
    T->>O: final kopiur snapshot
    T->>N: restore PVCs from it
    T->>O: site-overrides: primary=new site, reconcile
    O-->>T: demoted, demotionToken
    T->>N: site-overrides: primary=new site, promotionToken, APP_REPLICAS=1, reconcile
    N-->>T: Postgres primary, app Ready
    Note over O,N: global service sends traffic to the new site
    T->>N: health check on the app's own name
```

Failback is the same run in the other direction. Clearing both overrides
returns an app to its git default.

The commands `task failover` runs (`kubectl apply` of the ConfigMap, `flux
reconcile`) need only the two clusters' API servers. From the workstation
or either site's runner, nothing on GitHub has to be up.

### Running one: `task failover`

`bin/site-failover` runs the sequence above for one app. The apps it knows,
and their variables, deployments, Postgres cluster and PVCs, are in
`bin/site-failover-apps.json`.

```bash
# Run from homelab-wsl's distro. homelab-wsl-02's API is reached over SSH.
export FAILOVER_SSH_HOMELAB_WSL_02="<user>@10.10.91.112 -p 2222"
task failover:status APP=mealie
task failover APP=mealie TO=homelab-wsl-02          # asks for the app name
task failover APP=mealie TO=homelab-wsl             # failback
task failover:clear APP=mealie                      # only once git matches
```

- **Overrides.** It writes only the app's keys (`<P>_REPLICAS`,
  `<P>_PG_PRIMARY`, `<P>_PG_PROMOTION_TOKEN`, `<P>_BACKUP_SUSPEND`) to
  `flux-system/site-overrides`, as server-side apply field manager
  `site-failover-<app>`. Two apps' overrides can't overwrite each other.
  `clear` removes an app's keys, and deletes the ConfigMap once it's empty.
- **PVCs.** It takes a one-off kopiur `Snapshot` on the old site and a
  `Restore` on the new one, from the old site's repository (the read-only
  peer `ClusterRepository`, named after the site), as an exact mirror. A
  `transfer_only` PVC's snapshot is deleted afterwards: it isn't backed up
  (the transcriber's audio).
- **Postgres.** The old site is demoted first. The new site is promoted
  with the demotion token, so it replays to the old primary's last LSN: RPO 0.
  The old site then follows the new one, with no rebuild.
- **What it doesn't move: public traffic.** Internal names are router DNS
  records (`infrastructure/terraform/environments/prod/mikrotik/dns-sites.tf`).
  Public names go through homelab-wsl's cloudflared and public ingress, and
  homelab-wsl-02 has neither yet. A public app (Mealie) runs on wsl-02 during
  a drill but isn't reachable from outside until there's a mesh global
  service or a tunnel per site.
- **Making a move permanent:** a PR to both `cluster-settings` with the
  same values (no token), then `task failover:clear`. Clearing first would
  put the app back on git's defaults.
- **Weekly standby restore.** `kopiur-system/standby-restore` (a CronJob on
  both sites, Sundays 05:15) restores the other site's newest snapshot of
  each warm app's PVC into this site's copy, wherever the app is off here.
  A StatefulSet's PVC (Home Assistant's) doesn't exist on the standby until it
  has run there, so the restore creates it and the StatefulSet adopts it.
  It skips an app with `site-overrides` here (a switchover under way). It
  keeps the standby current and is the standing restore drill: a failure is
  `KubeJobFailed`, and no success for 8 days is `StandbyRestoreDrillStale`.
  A restore drill removes its Restore when it ends, after it writes the
  result of the PVC into the ConfigMap `kopiur-system/standby-restore-results`.
  A timed-out drill is a failed drill: its row has the phase `TimedOut`.
  Its Restore is deleted while it may still run, so the standby PVC can stay
  half written until the next good drill. That is safe: the restore gate is
  not met (3) until then, and a switchover makes its own Restore of the PVC.
  If that ConfigMap is lost, Flux makes it again empty, and the restore
  evidence is Unknown until the next drill. On the owner's go, run the drill
  once by hand:
  `kubectl -n kopiur-system create job --from=cronjob/standby-restore standby-restore-manual`.
- **Fix forward: `--no-rollback`.** By default a failed PVC copy starts the
  app again on the old site. With `--no-rollback` it stays stopped there; fix
  the cause and run the same switchover again (it stops, copies and starts as
  before). The tool refuses up front if a target PVC is missing on the new site
  (an app not deployed there), before anything stops.
- **Unplanned: `--promote`.** For when the old site is dead. First set
  `site_leases.<app>` to the dead site (a PR to `dns-sites.tf`); the tool
  refuses until the router says so. Then run `task failover APP=<app>
  TO=<site> -- --promote`. It never contacts the old site. It restores the
  PVCs from the old site's newest kopiur snapshot (S3) and promotes without a
  token, which loses whatever wasn't archived yet. The fencing section below
  covers the return.

### Unplanned failure

```mermaid
sequenceDiagram
    participant R as sce-rtr01
    participant B as wsl-02
    participant H as owner
    Note over R: wsl-01 dies
    R->>R: wg-site1 BGP session drops after 9s
    R->>B: shared VIPs now route to wsl-02
    Note over B: stateless and state-per-site apps: scale up via override
    B->>H: alert: wsl-01 down
    H->>B: task failover --promote (warm apps, one at a time)
    Note over B: Postgres promoted without a token, loses up to the replica lag
```

Traffic moves on its own; it can't split anything, because only one site
runs a given app. Promoting a database without the old primary's token is
the one decision that can cause split brain if wsl-01 is in fact alive, so
it stays manual. When wsl-01 returns, its old primaries must be rebuilt as
replicas from wsl-02 before anything fails back.

### Fencing: one writer per app (site leases)

The split-brain case: wsl-02 was promoted while wsl-01 was dead, and wsl-01
comes back. Its etcd still says it's the primary (`<P>_PG_PRIMARY` from git,
`<P>_REPLICAS=1`), so its Postgres starts as a primary on the old timeline,
and the app starts writing to it before anyone can intervene. Both sites
would then accept writes.

A planned switchover can't split: the old primary demotes itself before the
new one is promoted with its token. Only an unplanned promote can, and the
**site lease** guards against exactly that. Each warm app has one: the site
fenced from writing it, or `none`.

- **Where it lives: the router**, as a static DNS TXT record
  `<app>.lease.tnwks.local` → `none`, `homelab-wsl` or `homelab-wsl-02`
  (Terraform, `site_leases` in
  `infrastructure/terraform/environments/prod/mikrotik/dns-sites.tf`).
  - Why not S3: both sites share a house, so they lose power together. After
    an outage the router and LAN are back within a minute, while the internet
    may not be. A lease that needs S3 would keep Home Assistant off until the
    ISP returns.
  - Reading it needs no credentials: any pod does a DNS TXT lookup.
  - `tnwks.local` has no match-subdomain entry, so the record can't be
    shadowed (RouterOS checks those first).
- **Who changes it: a PR, before the promote.** Set the dead site in
  `site_leases`, merge, and let the MikroTik workflow apply it.
  `bin/site-failover --promote` checks the lease and refuses to promote
  until it fences the old site, so the fence is always in place first. If
  GitHub is down, edit the TXT record on the router by hand, then make the
  same change in git (or the next apply reverts it). Planned switchovers
  never touch the lease.
- **App gate.** Each warm app's pod has an initContainer that waits while
  the lease names its own site (`${CLUSTER_NAME}`), and while the lease can't
  be read (router down, or no record yet), so it fails closed. A fenced site
  that comes back starts its apps, and they wait there instead of writing.
  `<P>_LEASE_GATE: "off"` (`site-overrides`) is the escape hatch.
- **Database fence.** A CronJob on each site checks every minute: if the
  lease names this site and its `<app>-pg` believes it's the primary, it
  sets `cnpg.io/fencedInstances: '["*"]'` on that Cluster, and the Job fails,
  so KubeJobFailed fires. That stops writers that don't go through the app,
  such as finance-sync's CronJobs. Afterwards: rebuild the fenced site's
  Cluster as a replica of the new primary (delete the Cluster and its PVC,
  bump `CNPG_SERVER_NAME`), then set the lease back to `none`.
- **What it doesn't cover.** A stateless app has nothing to split. A site
  that's alive but can't reach the router has no LAN either, so nobody can
  write to it.

## Getting wsl-01 onto Cilium

Done on 2026-11-06, in place, with no app moved away: Cilium installed next
to Flannel in migration mode on its own pod range (`10.46.0.0/16`), each
node enrolled by a `CiliumNodeConfig` and an agent restart, every pod
recycled clients first (cloudflared and ingress, then coredns, then the
rest, Home Assistant last), then the full datapath (kube-proxy replacement,
BPF masquerade, policy enforcement) and Flannel removed. Rehearsed first on a
copy of the cluster (research note 2026-11-06-flannel-to-cilium-rehearsal).
After the switch to kube-proxy replacement, processes holding DNS or API
connections from before it (ingress-nginx's resolver, reflector) needed a
restart.

## Risks

- The routed network carries all LAN to cluster traffic through the router
  and a tunnel, where today it's a port forward on the host.
- wsl-02's wifi carries the mesh, replication and, during a failover, the
  cameras.
- More moving parts per site: WireGuard, FRR, BGP, the mesh API server.
  Each needs an alert.
- Both sites still share the house's power, router and internet.

## Spike plan

A throwaway pair of clusters on wsl-01, built like the 2026-11-04 Cilium
test (state in `/tmp`, `homelab-wsl` untouched), plus a WireGuard peer and
BGP session on the router added by a Terraform PR the owner approves:

1. Two Talos-in-Docker clusters on separate Docker networks with routed
   gateway mode under Docker 28; nodes reach each other's nodes and pods.
2. FRR in the distro peering with the Cilium nodes and with the router over
   WireGuard; the router learns pod CIDRs and a VIP.
3. Cluster Mesh up; a global service with affinity `local` moves to the
   other cluster when its pods scale to 0, and back.
4. The shared VIP: router prefers cluster 1, fails over in under 10
   seconds when its session drops.
5. Path MTU through the tunnel; no stalls on large transfers.
6. A CNPG replica cluster streaming across the mesh; planned switchover
   with the demotion and promotion tokens through `site-overrides`.
7. Router CPU with 100 Mbps pushed through the tunnel.
8. Connmark return routing: a LAN client on the VIP and a pod pulling an
   RTSP stream from the camera VLAN at the same time.

## Open questions

- Cilium's BGP control plane in Talos-in-Docker nodes: any capability it
  needs beyond the 2026-11-04 overrides?
- The same address on both clusters' LB IPAM pools for shared services:
  confirm Cilium allows it with no L2 announcement on either side.
- RouterOS 7.25 BGP: per-session local preference through routing
  filters, and hold timers as low as 9 seconds.
