# Ansible

Ansible configures what sits below Kubernetes: the Windows host under each
WSL cluster, its WSL distro, the RouterOS router's post-bootstrap checks, and
the Talos cluster bootstrap. Everything is in `infrastructure/ansible/`.

## Layout

```
infrastructure/ansible/
├── ansible.cfg          # paths resolve against this file; the taskfiles set ANSIBLE_CONFIG
├── pyproject.toml       # the pinned ansible-core (+ ansible-lint), locked in uv.lock
├── requirements.yml     # the pinned collections
├── inventory/
│   ├── hosts.yml        # every host, in groups
│   ├── known_hosts      # pinned SSH host keys
│   ├── group_vars/      # all/ (connection, talos_clusters), windows_hosts, wsl_distros, mikrotik
│   └── host_vars/       # per host; secrets in <host>/secrets.sops.yml
├── playbooks/
│   ├── 01-06-*.yml      # Talos cluster bootstrap, upgrade and node memory (on the controller)
│   ├── windows-host.yml # the Windows hosts
│   ├── wsl-distro.yml   # the WSL distros
│   ├── wsl-qmd.yml      # opt-in: QMD on a WSL distro
│   ├── mikrotik-bootstrap.yml
│   └── library/         # tnwks_win_scheduled_task
├── roles/               # one per piece of host config, windows_* and wsl_*; each
│                        # carries its scripts and units in files/ and templates/
└── scripts/             # the few things Ansible can't do from inside WSL (README)
```

## Controller

One ansible-core for every playbook, from `pyproject.toml` and `uv.lock`, run
through `uv run --locked`. The taskfiles do that through the `ANSIBLE` var
(`{{.ANSIBLE}} ansible-playbook ...`) and set `ANSIBLE_CONFIG`, so a
workstation and a CI runner run the same versions.

```bash
task ansible:init   # once per clone: the uv environment and the collections
task ansible:hosts  # the inventory as a tree
task ansible:ping   # reach every Windows host and WSL distro
task ansible:lint   # syntax-check every playbook, ansible-lint
```

Collections go to `~/.ansible/collections-tnwks-ops` (`collections_path`), away
from anything another Ansible on the machine uses.

## Inventory

One inventory, `inventory/hosts.yml`; choose hosts with `--limit`, never with
another inventory file.

| Group           | Hosts                                                         | Connection                         |
| --------------- | ------------------------------------------------------------- | ---------------------------------- |
| `windows_hosts` | Windows hosts under a WSL cluster, by Windows computer name   | OpenSSH, PowerShell, key in SOPS   |
| `wsl_distros`   | the WSL distro on each, `<computer>-<distro>`                 | local from a workstation           |
| `mikrotik`      | RouterOS devices                                              | REST from the controller           |
| `site_<name>`   | one Windows host plus its distro (`site_wsl`, `site_wsl02`)   |                                    |

The Windows host's inventory name is its computer name because that is also
the `instance` label of its windows_exporter metrics.

Talos nodes aren't inventory hosts (they have no SSH). The bootstrap
playbooks run on the controller and read the cluster named by
`-e talos_target=<wsl|ms-01>` from `talos_clusters` in
`group_vars/all/talos.yml`.

Secrets are SOPS files in `host_vars/<host>/secrets.sops.yml`, decrypted by the
`community.sops.sops` vars plugin (`vars_plugins_enabled`). SSH checks host
keys against `inventory/known_hosts` (`group_vars/all/connection.yml`); after a
host key changes, compare `ssh-keyscan` with the key file on the host before
re-pinning.

| Site         | Windows host      | Distro                   | CI runner (`ci_runner`)                          |
| ------------ | ----------------- | ------------------------ | ------------------------------------------------ |
| `site_wsl`   | `DESKTOP-HKE05KI` | `DESKTOP-HKE05KI-ubuntu` | `tnwks-ansible-homelab-wsl`                      |
| `site_wsl02` | `WSL-02`          | `WSL-02-ubuntu`          | `tnwks-ansible-homelab-wsl` (over the LAN, jump) |

### Adding a second Windows host

1. Bootstrap its sshd (`Install-TnwksWindowsSshd.ps1`, elevated, from that
   host's own distro: `scripts/invoke-elevated.sh`) and pin its host key in
   `inventory/known_hosts`. sshd listens on that host's vEthernet (WSL)
   address only, so another site's runner jumps through the distro's sshd:
   `ansible_ssh_common_args` with a `ProxyCommand` in its host_vars (see
   `host_vars/WSL-02/main.yml`), with the distro's sshd reachable on the LAN
   through the `2222` LAN-bridge port, limited to that runner's cluster host.
   The runner key goes in the distro's `wsl_ci_authorized_keys` with
   `permit_open` = the Windows sshd. CI can't add its own key, so the first
   time, authorize it from a workstation that can already log in:
   `task wsl-host:distro-apply -- --limit <distro> --tags ci-access`.
2. Add it to `windows_hosts`, its distro to `wsl_distros`, and a
   `site_<name>` group with both and its `ci_runner` in
   `inventory/hosts.yml` / `group_vars/site_<name>.yml`.
3. `host_vars/<host>/main.yml` (`ansible_host`, per-host role vars such as
   `coral_detector_devices`) and `host_vars/<host>/secrets.sops.yml`
   (`ansible_user`). A role's list left empty skips the role on that host
   (`coral_detector_devices`, `udp_relays`, `usb_attach_bound_devices`;
   distro: `wsl_lan_bridge_instances`, `wsl_usb_attach_devices`,
   `wsl_backups_timers`; the site tunnel and FRR take `wsl_site_routing_enabled`
   and the per-site settings in `roles/wsl_site_routing/defaults/main.yml`,
   [multi-site.md](../wsl/multi-site.md#stage-a-the-distros-as-border-routers)).
   The watchdog takes `wsl_watchdog_args`
   (`-SkipGateway -SkipUsb` without the OpenClaw gateway or the Z-Stick), the
   compaction task `vhdx_compact_vhdx` (the distro's disk). A host where
   nothing else keeps a `wsl.exe` client open needs `wsl_keepalive_enabled`
   and `-KeepAliveTask tnwks-wsl-keepalive`, or WSL stops the distro (and
   its cluster) seconds after the watchdog starts it.
4. The PR's Ansible Hosts check runs the site from its runner; merging applies it.

## Running playbooks

| What                         | Task                                                     |
| ---------------------------- | -------------------------------------------------------- |
| Windows host, drift          | `task wsl-host:windows-check` (`--check --diff`)         |
| Windows host, apply          | `task wsl-host:windows-apply`                            |
| WSL distro, drift / apply    | `task wsl-host:distro-check` / `distro-apply`            |
| both                         | `task wsl-host:check` / `apply`                          |
| one role                     | `task wsl-host:windows-check -- --tags monitoring`       |
| one site                     | `task wsl-host:check -- --limit site_wsl`                |
| Talos bootstrap              | `task bootstrap:wsl`, `task bootstrap:ms-01`             |
| RouterOS post-bootstrap      | `task mikrotik:bootstrap`                                |

Every role is idempotent, and `--check` after an apply reports `changed=0`.
See [windows-ansible.md](../wsl/windows-ansible.md) for the Windows roles,
check mode and the nightly drift check.

## CI

Two workflows:

- **`ansible.yaml`** (GitHub-hosted, no secrets): every PR touching
  `infrastructure/ansible/` syntax-checks each playbook and runs ansible-lint.
- **`ansible-hosts.yaml`**: the host playbooks (`windows-host.yml`,
  `wsl-distro.yml`) against each site, from the site's own self-hosted runner.

| Event          | Runs                                                         |
| -------------- | ------------------------------------------------------------ |
| PR (owner's)   | `--check --diff` of the PR head; summary posted on the PR    |
| push to `main` | apply                                                        |
| 12:30 UTC      | `--check`, counts written for the drift alerts               |
| dispatch       | check or apply (`task wsl-host:ci-check` for a check)        |

How a run goes:

1. **plan** (`ubuntu-26.04`, no secrets): reads the `site_*` groups and their
   `ci_runner` from the inventory, one matrix entry per site. It runs the
   controller play (downloads, the Coral libusb shim built in its pinned
   toolchain image)
   and uploads `~/.cache/tnwks-ops` as an artifact, so the runner needs no
   compiler.
2. **run** (`runs-on: <ci_runner>`, one apply and one check at a time per
   site, sites side by side; see **The queue** below): downloads that cache, restores the Galaxy collections from the
   Actions cache (keyed on `requirements.yml`), then `ansible-playbook
   windows-host.yml wsl-distro.yml --limit site_<name>,localhost --skip-tags
   aruba-credentials`. The controller play finds everything in place, and
   asserts the shim's SHA-256 (`coral_detector_shim_sha256`), so a different
   toolchain fails instead of replacing the DLL.

**The queue.** The run job has two concurrency groups per site:
`ansible-hosts-apply-<site>` for applies (push to `main`, dispatch apply)
and `ansible-hosts-check-<site>` for checks (PRs, the nightly drift run,
dispatch check or drift). GitHub keeps one running and one pending job per
group, and a job that queues cancels the pending one whatever
`cancel-in-progress` says (it is `false`, so a running job is never
cancelled). With one group for both, a PR check could cancel an apply of
`main` that waited behind another check; with two, a check only ever
replaces a check.

- **Two applies.** An apply that queues later replaces a pending one. Each
  applies its own commit of `main` (`github.sha`), and `main` only moves
  forward (the ruleset refuses a non-fast-forward push), so in the usual
  order the later push holds the earlier change. "Later" is the time it
  queued, not the age of its commit: a re-run of an old apply, a dispatch
  apply, or a push whose plan job ran long can cancel a pending apply of a
  newer commit, or run after it and apply an older commit. That was true
  with one group too. The fix, an apply that refuses a commit that is not
  the tip of `main`, is not part of this change; until then, after such a
  run, dispatch `apply` on `main`.
- **Two checks.** A check that queues later replaces a pending one, also of
  another PR: re-run the cancelled one.
- **A check beside an apply** on the same site can run. `--check` changes
  nothing on the host: its `check_mode: false` tasks only read or print what
  they would do, the handlers that start a scheduled task skip through
  `ShouldProcess` (WhatIf), Ansible's remote temp folders are per task, and
  the log artifact and PR comment are per run and per PR. A check that
  overlaps an apply can report the host halfway through the change; run it
  again after the apply. For the nightly drift run, dispatch `drift` to write
  fresh counts.

**Public logs.** The repo is public, and so are its Actions logs and PR
comments. The job log, job summary and PR comment carry only the per-host
recap counts and the names of changed and failed tasks
(`scripts/ci-report.py`); the job summary adds the ten slowest tasks and
their seconds (`ansible.posix.profile_tasks`, enabled in CI only). A host
with no recap line reads "did not run": ansible-playbook stops before
`wsl-distro.yml` when the play of `windows-host.yml` ends with a failure, so
a failed Windows host leaves its distro without a run that time. The
metrics count such a host as failed, and the run fails. The full
output, with the diffs and every task's time, is the run's
`ansible-<site>-log` artifact, encrypted to the owner's age key:

```bash
age -d -i ~/.config/sops/age/keys.txt ansible-site_wsl.log.age | less
```

**The runners.** `tnwks-ansible-<CLUSTER_NAME>`, one scale set per cluster
(`kubernetes/apps/tools/actions-runner-controller/ansible-runner`), separate
from `tnwks-ops-runner` (network devices). It scales 0–2, one runner per site
that names it, so a run's sites don't queue behind each other. A job that
finds both runners busy waits for one; that wait drops nothing. Queue and run
times per scale set are in Grafana's _ARC Autoscaling Runner Set Monitoring_
dashboard.
Its Secret holds:

- a CI SSH key: admin on the Windows hosts (`windows_sshd_authorized_keys`)
  and `wsl_distro_user` on the distros (`wsl_ci_authorized_keys`, from the
  cluster's Docker network only, no forwarding);
- the Ansible CI age key, a recipient only of `infrastructure/ansible`
  secrets (`.sops.yaml`). It can't read the Aruba credentials, which is why
  the runs skip `aruba-credentials`; that one file is applied from a
  workstation (`task wsl-host:backups`).

A runner pod reaches its site's Windows host at the vEthernet (WSL) address,
like Frigate reaches the Coral detector, and the distro at the Docker
network's gateway (`wsl_distro_ssh_host`). The distro's connection is local
only when the controller's hostname is the Windows host's
(`wsl_distro_windows_host`), so the same inventory works from a workstation
and from a pod.

**Which runner runs which site** is the site's `ci_runner`
(`group_vars/site_<name>.yml`). With a second WSL host, each site can name
the other cluster's runner, so a run never configures the host its own
runner lives on. Reaching another host's Windows sshd and distro then needs
them listening beyond their WSL network (`Install-TnwksWindowsSshd.ps1
-ListenAddress`, `wsl_distro_ssh_host`) and the runner's key allowed from
there (`wsl_ci_authorized_keys`).

Merging a change applies it. Read the PR's check summary first; the check
covers exactly what the apply will run.
