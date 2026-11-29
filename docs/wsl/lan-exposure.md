# Exposing WSL cluster services to the LAN

The `homelab-wsl` cluster runs as Talos-in-Docker inside WSL2 on the Windows
desktop (`10.10.91.142`, VLAN 910). Cilium (LB IPAM + L2 announcements; MetalLB until 2026-11-06) advertises VIPs on the docker
bridge `10.5.0.0/24`, which only the WSL distro can reach. LAN traffic gets to
them through a chain of forwarders on the desktop:

```
LAN device
  -> router DNS: *.internal.tnwks.us -> 10.10.91.142 (the Windows host)
  -> Windows: netsh portproxy (TCP) or tnwks-udp-relay (UDP) -> <wsl-ip>:port
  -> WSL: socat (tnwks-lan-bridge@<name>) -> LoadBalancer VIP:port
  -> the cluster Service
```

Why each hop exists:

- **Router DNS:** the LAN cannot route `10.5.0.0/24` (it lives behind WSL and
  Hyper-V), and clients should use names, not raw IPs. The router has one
  static record, `internal.tnwks.us` with `match-subdomain`, pointing at the
  Windows host (generated into `environments/prod/mikrotik/locals.tf`).
- **Windows forwarders:** WSL2's default NAT networking does not accept
  inbound LAN traffic. `netsh interface portproxy` forwards TCP to the WSL
  VM's address; it is TCP-only, so UDP services get a small relay
  (`Start-TnwksUdpRelay.ps1`), one Scheduled Task per port.
- **socat in WSL:** the LoadBalancer VIPs live on the docker bridge, so a user-space
  bridge on the WSL host forwards from its eth0 to the VIP.

The WSL VM gets a new address on every WSL restart and Windows reboot. The
TCP side re-derives it in `Sync-TnwksLanBridge.ps1`, which the Scheduled Task
`tnwks-lan-bridge-sync` runs at logon and 15 seconds after each
Hyper-V VmSwitch EventID 232 (VM NIC connected). That event is written to the
**System** log; the `Microsoft-Windows-Hyper-V-VmSwitch-Operational` log never
receives it, so a trigger on that log never fires. The task runs as the
desktop user from `C:\ProgramData\tnwks-lan-bridge` and logs to `sync.log`
there. The UDP relays re-resolve it every 60 seconds.

> **Not taken:** WSL2 *mirrored* networking (`networkingMode=mirrored` in
> `.wslconfig`) would share the host's addresses and make most of this
> unnecessary. It is unvalidated with Talos-in-Docker's bridge networking, so
> the default NAT mode stays.

## What is exposed

| Service | VIP | Port | Windows side | WSL bridge |
| --- | --- | --- | --- | --- |
| `ingress-nginx-internal-controller` | 10.5.0.200 | 80, 443/TCP | portproxy | `http`, `https` |
| `mosquitto` | 10.5.0.203 | 1883/TCP | portproxy | `mqtt` |
| `flow-collector-netflow` | 10.5.0.204 | 2055/UDP | `tnwks-udp-relay`, from the LAN | `netflow` |
| `vector-aggregator` | 10.5.0.205 | 6001/UDP | `tnwks-udp-relay-syslog`, from the router only | `syslog` |
| `unifi-inform` | 10.5.0.206 | 8080/TCP | portproxy LAN 8080 -> WSL 18080, firewall scoped to `10.10.90.0/24` | `unifi-inform` (listens on 18080: Docker holds 8080) |
| `frigate-rtsp-peer` (go2rtc) | 10.5.0.207 | 8554/TCP | portproxy, firewall scoped to WSL-02 (`10.10.91.112`) | `rtsp` |
| `litellm-peer` | 10.5.0.208 | 4000/TCP | portproxy, firewall scoped to WSL-02 (`10.10.91.112`) | `litellm` |
| `prometheus-peer` | 10.5.0.209 (homelab-wsl-02: 10.6.0.209) | 9090/TCP | portproxy, firewall scoped to the other site's Windows host | `prometheus` (both sites) |
| `k8s-gateway` | 10.5.0.201 | 53/UDP | not exposed: the router answers DNS | (`dns`, unused) |
| `ingress-nginx-controller` (public) | 10.5.0.202 | 80, 443 | never exposed: fronted by cloudflared | — |

The Windows host's own monitoring agents (windows_exporter `:9182`,
smartctl_exporter `:9633`) are scraped by the cluster from inside the WSL NAT
subnet, and their firewall rules accept only that subnet, not the LAN. They are
installed and kept in line by the Ansible role `windows_monitoring`
(`task wsl-host:monitoring`; `task wsl-host:monitoring-check` reports drift
without changing anything, see [windows-ansible.md](windows-ansible.md)).

The router's exports to the desktop:

- **NetFlow v9** (`/ip traffic-flow`) to `10.10.91.142:2055` for
  `monitoring/flow-collector`.
- **Syslog** (`/system logging action remotevector`) to `10.10.91.142:6001`
  over UDP for `monitoring/vector-aggregator`, which writes to Loki as
  `{job="routeros"}`. UDP rather than TCP because RouterOS writes TCP syslog
  with no message framing (no newline, no octet count), which no receiver
  can split reliably.

## Setup

Both tasks are idempotent and run from WSL. The Windows halves are Ansible
roles in `playbooks/windows-host.yml`, over the host's OpenSSH server
([windows-ansible.md](windows-ansible.md)); preview them with
`task wsl-host:windows-check -- --tags lan-bridge,udp-relay`.

```bash
task wsl-host:lan-bridge   # socat units (WSL) + the Windows TCP half
task wsl-host:udp-relays   # Windows UDP relays for 2055 and 6001
```

- `wsl-host:lan-bridge` runs `playbooks/wsl-distro.yml --tags lan-bridge` (role
  `wsl_lan_bridge`: socat, `/usr/local/bin/tnwks-lan-bridge`, the
  `tnwks-lan-bridge@.service` template, one instance per entry in
  `wsl_lan_bridge_instances`), then the Windows role `windows_lan_bridge`.
  That role copies `Sync-TnwksLanBridge.ps1` to
  `C:\ProgramData\tnwks-lan-bridge`, writes `ports.json` there from
  `lan_bridge_tcp_ports`, owns the firewall rules `tnwks-lan-bridge-<port>`
  (and removes those of `lan_bridge_retired_tcp_ports`), and registers the
  `tnwks-lan-bridge-sync` task (desktop user, S4U). When the script or the
  port list changes it runs the task once.
- The portproxy entries are the one part Ansible doesn't write: they point at
  the WSL VM's address, so the script sets them at run time. It leaves an
  entry alone when it already points at the right address, and removes
  entries of retired ports. `2222` (the distro's own sshd on 22) and `18789`
  (the OpenClaw gateway) are bridge ports too, forwarded straight to the WSL
  service with no socat in between; their rules admit any address, like the
  hand-made rules they replaced.
- `wsl-host:udp-relays` runs the role `windows_udp_relay`: it copies
  `Start-TnwksUdpRelay.ps1` to `C:\ProgramData\tnwks-udp-relay`, scopes each
  inbound UDP firewall rule `tnwks-udp-relay-<port>` to its senders, and keeps
  one task per relay (`udp_relays`) running as the desktop user (WSL distros
  are per-user, so SYSTEM cannot see `Ubuntu`). A new script restarts both
  relays, which drops a few seconds of NetFlow and syslog.

Adding a service: give it a fixed VIP in `cluster-settings.yaml`, add a
`case` arm to `tnwks-lan-bridge.sh` and an instance to the role defaults,
then the port to `lan_bridge_tcp_ports` (TCP; `wsl_port` when the WSL side
must listen on a different port, `remote` to scope the firewall rule) or
`udp_relays` (UDP), and re-run the matching task.

## Checking it

```bash
systemctl status 'tnwks-lan-bridge@*'
ss -tlnu | grep -E ':(80|443|1883|2055|4000|6001|8554|9090|18080)\b'
```

```powershell
netsh interface portproxy show v4tov4
Get-ScheduledTask -TaskName 'tnwks-*'
Get-Content C:\ProgramData\tnwks-udp-relay\udp-relay-6001.log -Tail 5
```

## When something doesn't work

- **`NXDOMAIN` for `<app>.internal.tnwks.us`:** the router's static record is
  missing (`/ip dns static print where name~"internal"` on the router).
- **Timeout from the LAN on 80/443:** the portproxy points at a stale WSL
  address. `Start-ScheduledTask -TaskName tnwks-lan-bridge-sync`, or re-run
  `task wsl-host:lan-bridge`.
- **Connection refused on the Windows host:** a socat unit is down;
  `systemctl status tnwks-lan-bridge@https`.
- **502 from the ingress:** not a bridge problem; the Service has no
  endpoints (`kubectl -n <ns> get endpoints`).
- **No flows or no router logs:** check the relay log for that port
  (`udp-relay-2055.log`, `udp-relay-6001.log`), then the socat unit, then
  the VIP.

## LanServiceUnreachable

**What it means.** An address of the LAN bridge of a site has not answered
for 5 minutes, and the Windows host of that site still answers. Each site
probes the other one through the blackbox exporter (the job
`lan-bridge-probe`), from the LAN like any client: the portproxy, socat and
the ARP answer for the VIP. A probe from inside the broken cluster would
not use that path, because Cilium translates a VIP for a pod without ARP.
The labels name the site (`k8s_cluster`), the service and the address.

| Probed by | Site probed | Service | Port | Answer that passes |
| --- | --- | --- | --- | --- |
| homelab-wsl-02 | homelab-wsl | `ingress` | 443 | TLS handshake with the wildcard certificate |
| homelab-wsl-02 | homelab-wsl | `mqtt` | 1883 | any CONNACK to a CONNECT with no user (the broker answers) |
| homelab-wsl-02 | homelab-wsl | `prometheus` | 9090 | `GET /-/ready` 200 |
| homelab-wsl-02 | homelab-wsl | `litellm` | 4000 | `GET /health/liveliness` 200 |
| homelab-wsl-02 | homelab-wsl | `rtsp` | 8554 | any RTSP answer to `OPTIONS` |
| homelab-wsl | homelab-wsl-02 | `ingress` | 443 | TLS handshake with the wildcard certificate |
| homelab-wsl | homelab-wsl-02 | `prometheus` | 9090 | `GET /-/ready` 200 |

A plain TCP connect would pass while the VIP is dead: the portproxy and
socat accept the connection before they dial the VIP. So each probe needs
an answer of the service itself.

The rule is quiet while the Windows host of that site is away (its
windows_exporter missed more than a tenth of its scrapes in the last 20
minutes), and for 20 minutes after it comes back, while its cluster starts.
`WindowsHostDown` (homelab-wsl) and `SecurityHostUnreachable`
(homelab-wsl-02) report that outage, and Alertmanager holds this alert
behind them. While the probe of port 9090 fails, Alertmanager holds
`PeerSiteUnreachable` of the same site: the same path, one alert.

**First reads.** On the distro of the site that the alert names (bridge
`br-site1` on homelab-wsl, `br-site2` on homelab-wsl-02), with the
kubeconfig of that cluster:

1. The ARP state of the VIPs. A VIP that shows `FAILED` or `INCOMPLETE`
   gets no ARP answer:

   ```sh
   ip neigh show dev br-site1
   ```

2. The node that holds the lease of each VIP (one Lease per Service):

   ```sh
   kubectl -n kube-system get lease | grep cilium-l2announce
   ```

3. The L2 table of the Cilium agent on that node. Each VIP that the node
   holds a lease for must be in it:

   ```sh
   pod=$(kubectl -n kube-system get pod -l k8s-app=cilium \
     --field-selector spec.nodeName=<holder> -o name)
   kubectl -n kube-system exec "$pod" -c cilium-agent -- \
     cilium-dbg shell -- db/show l2-announce
   ```

4. If the ARP state is good, the bridge: `systemctl status
   'tnwks-lan-bridge@*'` on the distro, and the portproxy on the Windows
   host ("Checking it", above).
5. For `ingress` only: the certificate. The probe verifies the internal
   wildcard certificate, so an expired one fails it while the ingress
   answers. `BlackboxSslCertificateExpired` fires with it;
   `kubectl -n networking get certificate internal-tnwks-us-production`
   shows whether cert-manager renewed it.
6. If the host came back from a restart just before the alert: the host of
   homelab-wsl-02 sometimes boots with half of its memory
   (`windows_memory_physical_total_bytes` of that host shows half). Its
   nodes then do not all start, and the services stay down after the host
   returns. One more restart of that host clears it, with the owner's go.

**The fix.** For an L2 announcement that stopped answering: the agent holds
and renews the leases, but its L2 table is empty. A restart of the Cilium
agent on the holder node clears it, with the owner's go (a write to the
cluster):

```sh
kubectl -n kube-system delete "$pod"
```

The DaemonSet starts a new agent, which takes the leases again and answers
ARP within seconds. Read `ip neigh show dev br-site1` again after it.
Upstream, the fault matches cilium/cilium#48626. Cilium 1.20.5 carries the
fix of cilium/cilium#49645 (a deadlock between the stop of the announcer and
its leader events). From 1.20.5 the Lease of a Service is
`cilium-l2announce-<namespace>.<service>` (cilium/cilium#48138), so the
`grep` of step 2 still finds it.

**When it ends.** At the first probe that passes.

**Who decides.** The owner: each write to the cluster and each change on a
host.
