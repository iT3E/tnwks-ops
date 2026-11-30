# Windows patching (wsl-01, wsl-02)

**Status: being built.** [The brakes](#the-brakes) and the restart alert
are built on both hosts (site 2 first). Slice 2 of effort 0008 of the CoE,
whose Design Doc replaces the earlier design from [Approval](#approval) on,
builds [the arm](#the-arm) (the rule files, the plan, the patch workflow and
its environments, the patch alerts) and [the window on the
host](#the-window-on-the-host) (the executor and its SYSTEM tasks). A host
has no request until an arm stages one. The rest depends on the second WSL
cluster (`homelab-wsl-02` on `WSL-02`) and the multi-site design in
[multi-site.md](../wsl/multi-site.md): Cluster Mesh, the routed network and
`task failover`. See [Dependencies](#dependencies) and
[Build order](#build-order).

Windows Update on the two hosts under the WSL clusters is driven from this
repo. Windows never installs or reboots on its own. Every patch is approved
per host in git, installed by Ansible from the **other** site's runner in a
window the owner armed, and wrapped in a pre and post procedure that fails
the host's key apps over to the other site first and back afterwards.

## Goals

- Windows does nothing by itself: no automatic install, no automatic reboot,
  no driver updates, no surprise feature updates, no Store app updates
  (WSL included).
- Every update is approved explicitly: a KB list per host, merged to `main`.
- A host goes down only in a window the owner armed, one host at a time.
- Key apps keep running: the warm tier fails over to the other site before
  the host is touched and fails back after it passes its checks.
- `WSL-02` patches first. `DESKTOP-HKE05KI` gets the same KBs only after
  `WSL-02` soaked clean.
- Every step is gated by checks. A failed check stops the run, and key
  apps stay on whichever site is healthy.

## Today (2026-11-04)

| Host | Windows | Update policy | What happens |
| --- | --- | --- | --- |
| `DESKTOP-HKE05KI` (wsl-01) | 11 Pro 25H2 (26200) | none | Active hours 14:00 to 08:00, so Windows treats 08:00 to 14:00 as free time. It rebooted at about 08:30 the morning after Patch Tuesday in September and October, taking the whole cluster down mid-morning. |
| `WSL-02` (wsl-02) | 11 Pro 25H2 (26200.9711) since 2026-11-05 | none | Was 23H2 (22631.6199, out of servicing since 2025-11-11); moved to 25H2 by hand on 2026-11-05 with Windows Update's offered feature update, only that update (no drivers). Active hours 02:00 to 20:00. |

A Store update of the WSL app also took wsl-01's distro down for 38 hours on
2026-07-25 (`Watch-TnwksWsl.ps1` exists because of it).

## How it fits together

```text
nightly          patch-scan (runner on the other site)
                   searches each host, opens or updates a PR per host
                   that lists the new KBs in host_vars/<host>/patches.yml
                      |
owner            reviews, edits, merges            <- approval 1: which KBs
                      |
evening          arm job, GitHub Environment       <- approval 2: go tonight
                 patch-<host> with a required
                 reviewer
                      |
window           windows-patch.yml on the other site's runner
                   0 plan  1 preflight  2 failover  3 drain
                   4 install  5 verify host  6 restore site  7 failback
                      |
soak (wsl-02)    72h clean, then patch-scan opens the promotion PR
                 for DESKTOP-HKE05KI with the same KBs
```

The runner always sits on the other site. A run on the host's own cluster
would kill itself when the host reboots. This is the cross-site `ci_runner`
from [ansible.md](ansible.md): the site that patches `DESKTOP-HKE05KI` is
`site_wsl02`, and the reverse.

## Pieces (proposed)

| Path | What |
| --- | --- |
| `infrastructure/ansible/roles/windows_updates` (tag `updates`) | the brake policy below, the textfile metrics, part of `windows-host.yml` so the nightly drift check covers it |
| `infrastructure/ansible/roles/windows_monitoring` | turns on windows_exporter's `update` collector (pending updates) |
| `infrastructure/ansible/inventory/host_vars/<host>/patches.yml` | the approval record for one host |
| `infrastructure/ansible/playbooks/windows-patch.yml` | the runbook below, one tag per phase |
| `.github/workflows/windows-patch-scan.yaml` | nightly search, approval PRs, promotion PRs |
| `.github/workflows/windows-patch.yaml` | arm, then the window run |
| GitHub Environments `patch-DESKTOP-HKE05KI`, `patch-WSL-02` | required reviewer: the owner |
| `.taskfiles/` `windows-patch:scan`, `windows-patch:run` | the same playbook from the workstation, break-glass only |
| `kubernetes/.../addons/alerts/windows-patching.yaml` | the alerts in [Monitoring](#monitoring-and-alerts) |

## The brakes

**Built for both hosts**, site 2 first. Role
`windows_updates` (tag `updates`) writes these keys on each host with
`windows_updates_brake: true` in its host_vars. They are the only thing that
stops Windows from patching itself, so drift on them fails the nightly check
like any other managed setting. The way back is the switch off and an
apply: the role then removes each of these values by name (never a whole
key) and skips the guard and the check below. A host that never had the
brake has none of them, so the role changes nothing there.

| Key (under `HKLM\SOFTWARE\Policies\Microsoft\...`) | Value | Why |
| --- | --- | --- |
| `Windows\WindowsUpdate\AU\NoAutoUpdate` | `1` | no automatic download, install or reboot; the Windows Update API still works for Ansible |
| `Windows\WindowsUpdate\ExcludeWUDriversInQualityUpdate` | `1` | drivers never come through Windows Update. A NIC driver update resets the Ethernet advanced properties `windows_host_settings` checks |
| `Windows\WindowsUpdate\TargetReleaseVersion` / `TargetReleaseVersionInfo` / `ProductVersion` | `1` / `25H2` / `Windows 11` | a feature update happens only when this pin changes in a PR |
| `WindowsStore\AutoDownload` | `2` | no Store app updates, which is how WSL updated itself in July |
| `Windows Defender\Signature Updates\SignatureUpdateInterval` | `4` | Defender checks for definitions every 4 hours on its own schedule. Microsoft's pages disagree on the default (8 hours or none), so the value is explicit |

Not set: `NoAutoRebootWithLoggedOnUsers`. Microsoft says it needs
`AUOptions=4` and "doesn't work exactly as per description", so with
`NoAutoUpdate=1` it does nothing.

The guard: a deadline or a maintenance window overrides `NoAutoUpdate`. The
role removes every value under `Windows\WindowsUpdate` and its `AU` key whose
name starts with `ConfigureDeadline`, `SetComplianceDeadline` or
`MaintenanceWindow` (the names in `WindowsUpdate.admx` of 25H2). A value with
one of those prefixes that device management writes
(`HKLM\SOFTWARE\Microsoft\PolicyManager\current\device\Update`) fails
the check, since Ansible doesn't own that key.

The check: the role reads each value back, and reads the setting the update
agent itself uses, `Microsoft.Update.AutoUpdate`'s
`Settings.NotificationLevel`, as SYSTEM (the SSH session gets no answer from
it). Anything but `1` (disabled) fails the host, in check mode too, so the
nightly drift check reports a brake that doesn't hold. The update agent reads
a policy written to the registry on its own time, so an apply polls the level
for up to 5 minutes (`windows_updates_level_wait_seconds`) with no service
restart, no `gpupdate` and no scan. A first apply that fails with "each
value of the brake is in place, but the update agent still reports
notification level N" means the agent has not read the policy yet; the
nightly check shows when it has. A failure that lists values is drift.

Exceptions, on purpose: Defender security intelligence (definitions) keeps
updating itself. It needs no reboot and blocking it only weakens the host.
Whether definitions keep flowing with `NoAutoUpdate=1` is not proven yet;
the host check's `defender-signatures` check fails at 7 days.

Spike these before trusting them (see [Open questions](#open-questions)):
whether 25H2's update orchestrator honours `NoAutoUpdate`, whether
`AutoDownload` works on Pro, and how WSL 3.x is updated now. The
`WindowsHostRestarted` alert (built, below) and
`WindowsUnapprovedUpdateInstalled` catch a brake that doesn't hold.

## The arm

Slice 2 of effort 0008 (its Design Doc, section 4.1.4 and Appendices B, C,
E and F). The owner approves the exact list of each window, for one host
and one date; a SYSTEM task on the host runs the window at the host's start
time and writes the result. Host keys are neutral: `site1` and `site2`
(`windows_patch_host_key` in `group_vars/site_*.yml`).

| Piece | Where |
| --- | --- |
| The rule of each host: classes, minimum age or soak, cap, extra KBs, the exact WSL release | `infrastructure/ansible/inventory/patch-rules/<key>.yml`. A rule is the owner's decision |
| The blocked list (`windows_patch_blocked`: `kb`, `reason`, `until` as a quoted date, 14 days at most) and the start time (`windows_patch_start_local`, `HH:MM`) | The encrypted host variables of each host, never a public file |
| The plan, the request and the check summary | `infrastructure/ansible/scripts/windows-patch-plan.py`, tests in `observability/tests/test_windows_patch_plan.py` |
| The modes on the host | `infrastructure/ansible/playbooks/windows-patch.yml` |
| The workflow | `.github/workflows/windows-patch.yaml`, by hand from `main` only |
| The environments `patch-site1`, `patch-site2` | Terraform, `infrastructure/terraform/environments/prod/github/main.tf`: the owner as the one reviewer, no admin bypass, protected branches only |
| The alerts and the inhibit | `addons/alerts/windows-patching.yaml` and `alertmanager.yml` ([below](#patch-alerts)) |

The modes of the workflow (inputs `mode`, `host`, and for an arm `date`,
`session` on site 1, `dry_run`):

| Mode | Jobs | What it does |
| --- | --- | --- |
| `check` | resolve, check | Reads the staged request, the window-open marker and the last result. Prints counts, states and the approver. No approval |
| `arm` | resolve, plan, gate, apply | The plan task searches the host as SYSTEM, the rule selects the list, and the summary prints its KB numbers, counts and digest. The owner reads it and approves in `patch-<key>`. The arm checks the plan (the printed digest, less than 24 hours old, the start not passed), the host (no open window, no request that can still start, no pending restart in the keys of Component Based Servicing and Windows Update: a remote logon can not create the Windows Update system info object) and the other hosts (below), writes the request file, and applies the role `windows_patch`, which sets the trigger at the host's clock time of the start. If a step fails once the request is in place, the cancel of the role removes the request and the trigger: a failed arm starts no window |
| `arm-check` | resolve, arm-check | The plan, then the checks of the arm in the same job: the host, the other hosts, the plan and the request, which it writes on the runner only. It ends before the first write to the host: no request and no trigger. The summary prints the plan, then "arm check: passed, nothing staged". No approval: the approver it checks is the actor, and the run id this run. Its job runs in `ansible-hosts-check-<site group>`, the check group of `ansible-hosts.yaml`, so it replaces a pending hosts check of the site, or a pending hosts check replaces it. Run it before an arm, to find a failure that the arm would hit |
| `cancel` | resolve, gate, apply | After the approval: the cancel of the role `windows_patch` (`tasks_from: cancel.yml`). It removes the request only if its window did not start, and the trigger goes with it |
| `restore` | resolve, gate, apply | After the approval: the restore of the role (`tasks_from: restore.yml`), one start of its SYSTEM restore task. It ends 0 (restored), 3 (refused: a window holds the lock, or its task runs) or 1 (failed); the summary prints the code. Nothing runs the executor over SSH |

The gate is a job of its own on a hosted runner, outside the concurrency
group. Only the apply job after it joins `ansible-hosts-apply-<site group>`,
the apply group of `ansible-hosts.yaml`, so no hosts apply runs on the host
during an arm, a cancel or a restore. GitHub keeps one running and one
pending job per group, and a job that queues cancels the pending one. So,
after the approval, the gate refuses the run while an Ansible Hosts run of
`main` (a push or a dispatch) has its plan, its apply gate or the apply of
that site still to end: the arm never replaces a pending apply of `main`.
The run fails with "an Ansible Hosts apply of `<site group>` is queued,
waiting or running"; run it again after that apply ends, in a new run with
a new approval. Two races stay:

- A hosts apply that queues after the check, while the arm job is pending
  behind a running job, cancels the arm job. The owner sees the job
  "cancelled". The arm staged nothing (the job never started), and he arms
  again in a new run, with a new approval: a re-run of the old one refuses
  the old approval.
- A hosts apply that queues in the seconds between the check and the arm
  job, and is still pending when the arm job queues, is the one cancelled.
  Its change is applied by the next apply of `main` (a push, or a dispatch
  apply).

The arm
refuses a date more than 7 days ahead. A dry run (`dry_run`) stops after the
download and ends `dry-run`, with no outage and no failure alert. A plan
with no update and no WSL change arms only a dry run ("dry run, empty
list"): the window opens and closes its marker and installs nothing, so the
executor is tested when the host offers nothing to install. A real arm of
an empty plan is refused. Only the owner approves an arm, a cancel or a restore, with
his own login; the gate checks that the approval is his, and the job after
it checks that the approval is of the same run attempt, so "Re-run failed
jobs" asks for a new approval.

One host takes updates at a time. The arm reads each other host the way the
plan reads the host that it soaks after: its window-open marker, its staged
request, and whether the window of that request started. It refuses while
another host has a window open, or a request that can still start whose
span (the start to the hard end of the marker, 6 hours) overlaps this one.
So the arm needs every other host with a key reachable from the runner: a
site 2 arm fails while the site 1 host is unreachable, a dry arm too. The
owner sees the apply job red, with "Windows patch arm failed" in the run
summary and "This arm staged no request". The task that failed ("The other
hosts") is in the encrypted log. The way on is to make the other host
reachable again, then arm again. There is no override: an arm that can not
read the other host does not know whether that host has a window armed.

The check summary leaves the window state out on the day before, the day of
and the day after the window date of the staged request: next to the public
time of the run it would show the start time (R1). The encrypted log has
it. The run summary never holds a time, a host
name, a title or a blocked update; the full output is an artifact encrypted
to the owner's age key.

## The window on the host

**Built, with no request staged.** Role `windows_patch` (tag `patch`, both
hosts) copies the executor `Invoke-TnwksPatchWindow.ps1` to
`C:\ProgramData\tnwks-patch` (SYSTEM and the Administrators only), checks its
SHA-256 on the host, writes its `config.json` and its drain list
`drain.json`, and registers five SYSTEM tasks:

| Task | Trigger | What |
| --- | --- | --- |
| `tnwks-patch-window` | none, and disabled, until a valid request is staged; then one start at its `not_before_local`, until its `start_deadline_local` | the precheck, the download, the install, the drain, the WSL MSI, the first restart |
| `tnwks-patch-resume` | each boot | only while the window-open marker exists: waits for the update work, restarts while Windows needs it (at most `max_boots`), the check, the restore |
| `tnwks-patch-plan` | none | the search of the offered updates into `state\offered.json`; it installs nothing |
| `tnwks-patch-status` | each day and at boot | the count of installs in no approved list (the Defender client apart), a request that expired with no start, the textfile |
| `tnwks-patch-restore` | none | the restore mode: enables the drained tasks and starts the keepalive task |

The request is `state\request.json`, staged only by the arm of the workflow
with the owner's approval. Its local times carry the UTC offset of the host,
and its digest is the digest of the plan script (the lines of the list, in
its order). The executor refuses, with no change, a request
for another host, with a window id that a window used, past its start
deadline, or whose list does not match its digest. It installs only the
updates of the request, by update ID and revision through the Windows Update
Agent, and the WSL MSI only with the SHA-256 of the request. A dry run stops
after the download (a dry run with an empty list has none: no search, no
download), and keeps the marker at least 3 minutes, so the textfile
shows the open window to more than one scrape. After the hard end of the
marker, the executor starts no install, no drain and no restart: it restores
and ends the window failed. A window that ends writes `state\last-result.json`; one
that ends done also writes `state\last-done.json`, the installed list that
the soak of the other host reads.

The window-open marker (`state\window.open`) exists from the precheck to the
end of the restore. While it is there, `windows-host.yml` ends for that host
before any role, and `wsl-distro.yml` for the distro of that host. Both fail
it after the hard end of the marker. Each
role that changes a task of the drain list holds that change too (option
`hold_marker` of `tnwks_win_scheduled_task`, and the handlers of the LAN
bridge and the UDP relays), so no apply enables a drained task while a window
is open. WSL stops through the stop task of the account that owns the distro
and starts again through the keepalive task: nothing starts it from the
elevated session. Each apply of `windows_wsl_move` stops before any write
unless the installed WSL is `wsl.version` or `wsl.previous` of the rule file
of the host. The series of the textfile `tnwks_windows_patch.prom` are
in Appendix E of the Design Doc; it holds counts and states only.

The workflow calls the role through `tasks_from`: `plan.yml` (the offered
list), `status.yml` (read only, the check mode), `cancel.yml` (removes a
request whose window did not start) and `restore.yml` (starts the restore
task). The restore mode refuses while a window holds its lock or its task
runs, and between the boots of a window: from the restart to 10 minutes after
the next boot.

## Approval

### The patch file

One file per host, `host_vars/<host>/patches.yml`:

```yaml
windows_patches:
  # Approval 1: the update IDs Ansible may install. Nothing else installs.
  approved:
    - KB5127648        # 2026-11 cumulative update (25H2)
    - KB5127690        # .NET
  # Never install, even if it shows up again. Add a KB here when it's
  # rolled back.
  blocked: []
  # Feature release this host is pinned to (the brake writes it).
  target_release: 25H2
  # WSL version to install with `wsl --update` in the window, if newer
  # than what's on the host.
  wsl_version: 3.0.3.0
  # Earliest start for the next window, local time. The window run does
  # nothing before it.
  window_not_before: 2026-11-14T03:00:00-08:00
  # Ring: the KBs here must have soaked on these hosts first.
  after: [WSL-02]
```

### Nightly scan

`windows-patch-scan.yaml` runs once a night on each site's runner against
the other site's host. It runs `ansible.windows.win_updates` with
`state: searched` (changes nothing) and, for each host:

- **New updates:** opens or updates one PR, `patch(<host>): approve
  <yyyy-mm> updates`, that adds them to `approved` with their titles as
  comments and sets the next `window_not_before` (the Saturday after Patch
  Tuesday for `WSL-02`, a week later for `DESKTOP-HKE05KI`). Merging the PR
  is approval 1. Remove lines from the PR to approve part of it.
- **Promotion:** when a KB has been installed on every host in `after` for
  72 hours with no `WindowsPatchRunFailed`, no unplanned reboot and no new
  critical alert on that site, it opens the PR that approves the same KB
  for the host. Different feature releases get different KBs, which is one
  reason both hosts must sit on the same `target_release`.
- **Drivers and firmware:** never proposed. A driver update is a pinned
  version in the repo, its own PR, applied in a window like a KB.
- **Feature updates:** never proposed. Moving `target_release` is its own
  PR, patched on `WSL-02` first.

The Actions logs are public. The PR body carries only KB numbers and
titles, which are public anyway.

### Arming the window

Approval 2 is a tap in GitHub, made the evening before:

1. `windows-patch.yaml` has an `arm` job (manual dispatch, or scheduled the
   evening before `window_not_before`) that targets the environment
   `patch-<host>`. The job waits for the owner's approval in the GitHub app
   and then succeeds, which records a successful deployment to that
   environment.
2. The window run at `window_not_before` (a cron in UTC; 03:00 local moves
   an hour with DST, accept 02:30 to 03:30) patches only if the latest
   deployment to `patch-<host>` succeeded in the last 24 hours at the
   commit it's running from. No arm, no patching; a stale arm doesn't count.
3. `workflow_dispatch` with `now: true` skips the wait for a daytime window.
   It still goes through the environment approval.

Both workflows share one `concurrency` group, `windows-patching`, so the two
hosts are never in a window at the same time.

## Runbook

`windows-patch.yml`, one tag per phase. Each phase starts with its gates; a
failed gate stops the run and leaves the state described in
[If a phase fails](#if-a-phase-fails). The run writes a step summary with
pass/fail per phase and KB numbers only.

### 0. Plan (changes nothing)

- Read `patches.yml`. Search the host. Work out `approved` minus installed
  minus `blocked`. If that's empty and `wsl_version` is current, stop with
  "nothing to do": no failover, no reboot.
- Check the arm (above).
- Take the shared lock: the apply job joins `ansible-hosts-apply-<site
  group>`, the apply group of `ansible-hosts.yaml`, after the gate checks
  that no hosts apply of the site is queued or running ([The arm](#the-arm)).
  The arm checks that the other host is not mid-window.

### 1. Preflight gates (changes nothing)

Both sites:

- The other site, which takes the load, is healthy: Talos nodes Ready, Flux
  Kustomizations and HelmReleases Ready, no critical alert firing, its
  runner up (it's running this job), enough free memory for the apps that
  will fail over onto it.
- The mesh is healthy: `cilium clustermesh status` shows both clusters
  connected, and the other site's BGP session on the router is up, so the
  shared VIPs move when this host goes down.

The host being patched:

- Nothing critical firing that would hide a problem the patch causes.
- `windows-check` reports `changed=0`: start from a known host.
- Free space: at least 20 GB on `C:` for update staging, and the WSL disk's
  drive below its warning.
- Note a reboot that's already pending (`windows_exporter`'s `update`
  collector, `RebootRequired` key) in the summary.

Every key app (see [What happens to each app](#what-happens-to-each-app)):

- Its standby is healthy: the CNPG replica cluster on the other site
  streaming over the mesh with lag under 1 minute, and its last weekly PVC
  restore drill verified less than 8 days ago.
- Last barman base backup succeeded in the last 24 hours.

Snapshot, written as a run artifact (age-encrypted like the Ansible log)
for the post checks to compare against: OS build, installed KBs,
`wsl --version`, driver versions, scheduled task and service states, the
pods that are already not Ready, the Talos node list.

### 2. Fail over key apps

- Silence alerts for the patched site in the surviving site's Alertmanager
  (host instance and that cluster's targets, for the window plus 30
  minutes), and pause that site's healthchecks.io checks
  ([external-monitoring.md](external-monitoring.md)).
- Post the outage notice: Z-Wave is down for the window, everything else
  moves.
- For each app that moves ([below](#what-happens-to-each-app)), one at a
  time, run `task failover APP=<app> TO=<other site>`, the planned
  switchover in [multi-site.md](../wsl/multi-site.md#planned-switchover):
  1. set `<APP>_REPLICAS=0` in the patched site's `site-overrides`
     ConfigMap and reconcile; the app stops;
  2. warm apps: take a final kopiur snapshot of its PVCs and restore it on
     the other site, so the restore is current instead of up to a week old;
  3. warm apps: hand the CNPG primary over (the old side demotes and gives
     its demotion token, the other side promotes with it). With the app
     stopped there are no writes in flight, so nothing is lost;
  4. set the app's replicas and primary in the other site's
     `site-overrides` and reconcile; Flux starts it there;
  5. check it: the app answers on its own name, its pods are Ready, its
     database is primary there. Its global service already sends traffic
     to the other site, and the shared VIP moves on its own when the host
     goes down, so no DNS changes.
- Frigate and mosquitto move the same way without the data steps: each
  site keeps its own Frigate database and recordings, and Frigate on
  `WSL-02` detects on the GPU detector service.

A patch run is a **planned switchover**, which the "failover is manual"
decision allows: both sites are reachable, the old side is stopped before
the new side is promoted, and a human armed it. The split-brain risk that
rules out automatic failover comes from guessing whether a site is dead,
and nothing here guesses.

The switch needs only the two clusters' API servers: no pull request, no
DNS change, nothing on GitHub in the path once the run has started. The
overrides are runtime state, and an alert fires if one outlives the window
by a day.

### 3. Drain the host

- Pause every host task that calls `wsl.exe`: `tnwks-wsl-watchdog`,
  `tnwks-usb-attach`, `tnwks-lan-bridge-sync`. Otherwise the watchdog
  starts WSL again five minutes in. On a host with `wsl_start_unelevated`
  on, pause also `tnwks-wsl-keepalive`, `tnwks-lan-bridge-ip`, the UDP
  relays (`tnwks-udp-relay*`) and `tnwks-wsl-service`: the service task
  starts the keepalive again about five minutes into a drain, and the
  keepalive starts WSL. The list is step 2 of the start step in
  [windows-ansible.md](../wsl/windows-ansible.md#the-start-step-site-2-first).
- On a host with `wsl_start_unelevated` on, the elevated SSH session of
  the window runs only `wsl --shutdown`, `wsl --list`, `wsl --version` and
  `wsl --update`. Any other `wsl` command in it can create the WSL VM or
  start a process in the distro with elevation
  ([the rule](../wsl/windows-ansible.md#start-wsl-with-no-elevation)).
- Stop what's left on the cluster cleanly: cold-tier apps and zwave-js-ui
  scale to 0, then the Talos nodes shut down (worker-2, worker-1, control
  plane). The distro's BGP sessions drop with them, and the router sends
  the shared VIPs to the other site.
- `wsl --shutdown`, and confirm `wsl --list --running` is empty.
- Write `tnwks_windows_patch_window_open 1` to the host's textfile
  collector.

### 4. Install

- `win_updates` with `accept_list` set to the approved KBs that aren't
  installed, `reject_list` set to `blocked`, `reboot: true`, a
  `reboot_timeout` of an hour. Repeat until nothing approved is pending,
  since a servicing stack update can take a second reboot.
- `wsl --update` to `wsl_version` if it's newer than what's on the host.
- A KB that fails to install: stop. Don't retry in the same window.

### 5. Verify the host (gates)

- **A feature update removes the OpenSSH Server capability.** Seen on WSL-02's
  23H2 -> 25H2 (2026-11-05): `sshd` was gone afterwards, while
  `sshd_config`, `administrators_authorized_keys`, the `tnwks-sshd (WSL)`
  firewall rule, windows_exporter, smartctl_exporter and every tnwks
  scheduled task survived. The distro (and its 2222 bridge) came back on its
  own. Ansible can't reach the host until the sshd bootstrap runs again
  (`Install-TnwksWindowsSshd.ps1`, elevated: UAC on the host), so a feature
  update needs that step or a host-side self-heal; cumulative updates
  haven't shown it.
- SSH answers, the build is what the KBs promise, every approved KB is in
  `Get-HotFix`, no reboot pending, no install failures in the
  WindowsUpdateClient events since the window opened.
- `windows-check` reports `changed=0` again, including the check-only
  NIC, Wi-Fi and power settings, which updates like to reset.
- Services and tasks match the snapshot (windows_exporter,
  smartctl_exporter, the Coral detector services, the UDP relays).

### 6. Restore the site

- Unpause the tasks from phase 3. The watchdog brings WSL and the distro
  back; confirm `systemd` is running and, on `DESKTOP-HKE05KI`, the
  OpenClaw gateway unit is active. On a host with `wsl_start_unelevated`
  on, the keepalive task starts WSL with no elevation (start it with
  `Start-ScheduledTask -TaskName tnwks-wsl-keepalive` rather than wait),
  and nothing in the elevated SSH session starts the distro. Check it as
  in step 5 of the start step: `readlink /proc/1/ns/mnt /proc/self/ns/mnt`
  prints two equal lines. Run it in the distro from a window with no
  elevation (`wsl -d Ubuntu -u root -e readlink ...`), or over SSH to the
  distro itself, never from the elevated SSH session of the host.
- The distro's WireGuard tunnel to the router is up again and its BGP
  sessions are established. Until the LAN bridge is retired, run its sync
  too: the WSL IP can change on reboot.
- Talos nodes Ready, Flux Ready, no pod Not Ready that wasn't in the
  snapshot.
- Hardware on wsl-01: Z-Stick attached over usbip and zwave-js-ui
  connected; Coral detector service answering with normal inference
  times. On `WSL-02`: the GPU detector service answering.
- Exporters up (`up{job="windows-exporter"}`, `smartctl-exporter`).
- The replica clusters on this site catch up over the mesh: they're the
  standby for the apps that just moved away.
- Write `tnwks_windows_patch_window_open 0` and the success timestamp.

### 7. Fail back

- Wait an hour after phase 6 passed (`failback_hold`, set to `manual` to
  keep the apps on the other site until someone runs `task failover`).
- For each app moved in phase 2, the same switchover in reverse, with the
  same checks, once its replica on the home site has lag under 1 minute.
  Failback ends with both sites' overrides for the app deleted, so it runs
  on its git default again.
- Frigate on wsl-01: every camera reporting FPS above 0 on the Coral.
- Expire the silence, resume healthchecks.io, post the all-clear.

### 8. Soak and promote

- 72 hours for `WSL-02`. The nightly scan promotes its KBs to
  `DESKTOP-HKE05KI` (above).
- `DESKTOP-HKE05KI` has nothing after it; its run ends at phase 7.

### If a phase fails

| Fails in | State it leaves | Then |
| --- | --- | --- |
| 0, 1 | nothing changed | fix the cause; re-arm |
| The arm, reading the other host | nothing changed: no request staged | make the other host reachable again, then re-arm. No override |
| 2 | some apps moved, host untouched | the failed app goes back to its home site (both sides are up); the others stay or go back, owner's call |
| 3 | apps on the other site, host partly drained | unpause the tasks, start WSL; fail back |
| 4, 5 | apps on the other site, host patched or half patched | apps stay on the other site. Page. Roll back the KB (below) or fix forward, then rerun from phase 5 |
| 6 | host fine, its cluster isn't | apps stay on the other site; fix the cluster, rerun from 6 |
| 7 | some apps back, some not | the run is safe to repeat; it only moves apps not yet home |

The point of failing over first: a bad patch costs the patched site, and
key apps carry on at the other one until it's fixed.

## What happens to each app

Tiers as in [multi-site.md](../wsl/multi-site.md#apps).

| Tier | When its home host is patched |
| --- | --- |
| Warm (Mealie, Home Assistant, Firefly, storefront API) | planned switchover to the other site in phase 2, back in phase 7. Home Assistant runs without Z-Wave meanwhile |
| Moves, state per site (Frigate, mosquitto) | scaled over in phase 2 without the data steps, back in phase 7. Frigate detects on the RTX 3080 on `WSL-02` |
| Stateless (sites) | scaled over in phase 2, back in phase 7 |
| Cold (media stack, Immich) | stops with the host in phase 3, starts with it in phase 6 |
| Pinned (zwave-js-ui: Z-Stick) | down for the window, announced in phase 2; accepted |
| Not placed (monitoring, the OpenClaw gateway and the browser tool on wsl-01) | down for the window. The other site's Prometheus watches the patched site |

When `WSL-02` is patched, its own apps (wsl-02-primary, mostly cold) stop
with it, and the replicas it holds for wsl-01 pause and catch up
afterwards. Nothing on wsl-01 moves.

## Monitoring and alerts

Rules live on both clusters' Prometheus (each watches the other), because a
host's own cluster is down while it reboots.

| Series | From |
| --- | --- |
| pending updates | windows_exporter `update` collector (exact metric names to confirm after enabling it) |
| `tnwks_windows_patch_window_open` | textfile, written by phases 3 and 6 |
| `tnwks_windows_patch_last_success_timestamp_seconds` | textfile, phase 6 |
| `tnwks_windows_unapproved_updates` | textfile, the nightly drift check: installed updates in neither `approved` nor the host's history at adoption |

| Alert | Fires when |
| --- | --- |
| `WindowsHostRestarted` (built, `addons/alerts/windows-patching.yaml`, critical like `WindowsHostDown`) | the host booted less than an hour ago, and no patch window was open in the hour before. From the site that watches the host, as the patch alerts below: a site 1 restart shows on site 2 at once |
| `WindowsUnapprovedUpdateInstalled` | `tnwks_windows_unapproved_updates > 0` |
| `WindowsPatchRunFailed` | the window run failed (the workflow writes it) |
| `WindowsRebootPendingOutsideWindow` | a reboot is pending and no window is open, for 1 hour |
| `WindowsSecurityUpdatesUnapproved` | a security update has been available and unapproved for 21 days |

### Patch alerts

From slice 2, in `addons/alerts/windows-patching.yaml`. They read the
`tnwks_windows_patch_*` series that the executor writes through the textfile
collector of the host. Each site watches the host of the other site, as the
cluster of a host is down in its window (task 3.1 of effort 0008):

- homelab-wsl scrapes both hosts (job `windows-exporter`) and raises the
  alerts of the site 2 host.
- homelab-wsl-02 keeps the patch series and the boot time of the site 1 host
  in its job `windows-exporter-security` (the target with `behind_site`),
  and raises the alerts of the site 1 host. It keeps no such series of its
  own host.
- Each site records `homelab:windows_patch_watch:up` for each host whose
  boot time it keeps, only while it loads the rule file. homelab-wsl
  federates the one of site 2, and holds its own alerts about the site 1
  host while that heartbeat had a sample of 1 in the last 5 minutes. So one
  event gives one alert, from site 2. When site 2 stops (its Prometheus, its
  scrape of the host, or its rules), site 1 alerts on its own host again
  within about 5 minutes.
- `WindowsHostRestarted`, `WindowsPatchWindowFailed` and
  `WindowsPatchUnapprovedInstall` wait 2 minutes before they fire: after a
  boot of its own host, site 1 may start with no sample from before, and its
  first federation scrape brings the heartbeat inside that time.
- `WindowsPatchWindowOpen` never holds: on each site it is the source of the
  inhibit of that site's Alertmanager.
- Each boot of a window stops the exporter of the host, so site 2 raises
  `SecurityHostUnreachable` for the site 1 host, and that alert keeps firing
  20 minutes after the host answers again. `WindowsPatchWindowRecent` (the
  window was open in the last 25 minutes, to the null receiver) holds it for
  the same `instance` and `k8s_cluster`, so it does not page after the
  window. A host that stays away pages 25 minutes after its last sample of
  an open window.

| Alert | Fires when | Severity |
| --- | --- | --- |
| `WindowsPatchWindowOpen` | A window is open on the host (the marker). To the null receiver; Alertmanager holds `LanServiceUnreachable` and `PeerSiteUnreachable` of that site while it fires (`equal: k8s_cluster`) | none |
| `WindowsPatchWindowRecent` | A window was open on the host in the last 25 minutes. To the null receiver; Alertmanager holds `SecurityHostUnreachable` of that host while it fires (`equal: k8s_cluster, instance`) | none |
| `WindowsPatchWindowFailed` | The last window ended `failed` or `aborted`. Not `dry-run`, not `expired` | critical |
| `WindowsPatchWindowLong` | A window is open for more than 4 hours | critical |
| `WindowsPatchUnapprovedInstall` | An update installed in the last 35 days is in no approved list (the Defender client's own installs apart) | warning |
| `WindowsRebootPendingOutsideWindow` | A restart is pending for 6 hours and no window is open | warning |

A boot leaves no sample while the host starts, so "a window is open" reads
the last hour of the series, and a 0 from the host ends it at once.

### WindowsPatchWindowFailed

Run the `check` mode of the patch workflow for the host: it prints the state
and the counts of the last window. The window log on the host
(`C:\ProgramData\tnwks-patch\state\`, one set for each window id) says
which phase stopped. A window that failed after the drain can leave the WSL
start tasks disabled: run the `restore` mode (it needs the owner's
approval). An `aborted` window changed nothing: fix the cause (a pending
restart, no download) and arm again. A restore keeps the state `failed`, so
the alert holds until the next arm is staged (the state `armed`) or the next
window writes another state: after the restore, silence it until that arm.
An arm after an `aborted` window inside its start hour needs no cancel: the
arm takes a request whose window started as over.

### WindowsPatchWindowLong

Run the `check` mode. While the marker is valid, the host play ends for the
host. If the window is still at work (boots, the restore), wait for its
result. If it is stuck, or the check shows that the hard end passed, run the
`restore` mode; the restore refuses while the executor holds its lock. With
no path to the host, a person at the host is the way back.

### WindowsPatchUnapprovedInstall

An update installed that no approved list holds: the brake did not hold, or
somebody installed it by hand. Read the update history of the host as in
[When WindowsHostRestarted fires](#when-windowshostrestarted-fires), step 3,
and run the check of the brake. Keep the update numbers out of this public
repository.

### WindowsRebootPendingOutsideWindow

A restart waits: the plan refuses, and the precheck of a window stops on
it. Restart the host with the owner's go (R4), then arm again.

### When WindowsHostRestarted fires

Every restart of a Windows host outside a patch window fires it for an
hour (the boots of an armed window do not), so first tell why the host
restarted. Each step is a read: through the controller (an
`ansible.windows.win_powershell` task with `changed_when: false`), or at the
host.

1. **The boot time.** The Grafana board of the hosts shows
   `windows_system_boot_time_timestamp`. One update restart can be two or
   three boots a few minutes apart: wait for the last one.
2. **The restart events**, in the System log around the boot time:
   `Get-WinEvent -FilterHashtable @{LogName='System'; Id=1074,6005,6006,6008,41; StartTime=<boot time - 1h>}`.
   1074 names the process and the reason of a restart that was asked for;
   6006 is a clean stop, 6008 and Kernel-Power 41 a stop with no clean
   shutdown (a power loss, a crash). An update restart does not always log
   1074, so do not rule an update out on that alone.
3. **The update history**, the same window:
   `Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WindowsUpdateClient'; StartTime=<boot time - 1d>}`
   (19 installed, 20 failed, 43 install started, 44 download started), and
   `Get-HotFix | Sort-Object InstalledOn`.

A planned restart is one a person or a run made: a restart by hand, a
rehearsal step, or the second boot of a host that came up with half its
memory. Silence it before it starts, in the Alertmanager of the site that
watches the host (site 2 for the site 1 host, site 1 for the site 2 host):
`alertname="WindowsHostRestarted",instance="<host>"` for an hour. A power
loss shows 41 or 6008 with no update events, often on both hosts at once.

If an update installed and restarted the host by itself, the brake did not
hold:

- Record the time, the update numbers from the history, and the events. They
  are the proof for or against the brake, kept with the effort, not in this
  public repo.
- Run the check of the brake: `task wsl-host:windows-check -- --tags updates --limit <host>`.
  A drifted value or a level other than `1` fails it with the reason.
- Leave the update installed unless it breaks the host; a rollback is its
  own step ([Rollback](#rollback)).
- If the brake itself causes harm, the way back is the switch off
  (`windows_updates_brake: false`) and an apply, in a pull request.

## Rollback

- Cumulative update: `DISM /Online /Remove-Package /PackageName:<LCU
  package>`. `wusa /uninstall` doesn't work on the combined servicing
  stack plus cumulative packages. Then add the KB to `blocked`.
- Feature update: `DISM /Online /Initiate-OSUninstall` works for 10 days
  after the upgrade. Move `target_release` back in the same PR.
- WSL: `wsl --update` can't go back. Reinstall the previous MSIX from the
  WSL GitHub release, then pin `wsl_version`.

## Dependencies

Patching with failover needs these from the second-cluster project:

- Cross-site Ansible: sshd on each host's LAN address for the other host,
  `wsl_ci_access` widened, `ci_runner` pointing at the other site.
- Runners on both clusters.
- The multi-site network and mesh ([multi-site.md](../wsl/multi-site.md)):
  WireGuard and BGP to the router, Cluster Mesh, global services, the
  shared VIPs. wsl-01 has to be on Cilium for this.
- Per-app CNPG clusters with replica clusters on the other site, weekly
  kopiur restores, `site-overrides` in both clusters' Flux, and `task
  failover` with its first Mealie drill.
- The GPU detector service on `WSL-02`, before Frigate can move.
- Cross-site monitoring: each cluster's Prometheus watches the other.

Until `task failover` exists, the window run can patch with `failover:
none`, which takes every app down for the window. That's acceptable for
`WSL-02`, which runs nothing critical, and for wsl-01 only when the owner
chooses it.

## Build order

1. `WSL-02` to 25H2 now, before its cluster exists: it's out of servicing,
   and a feature update costs nothing on an empty host. It also puts both
   hosts on the same KBs.
2. Role `windows_updates` (the brakes) and the `update` collector on both
   hosts, plus `WindowsHostRestarted` and
   `WindowsUnapprovedUpdateInstalled`. Watch one Patch Tuesday to prove the
   brakes hold. Built: the role (both hosts, site 2 first) and
   `WindowsHostRestarted`.
3. `patches.yml` and the nightly scan opening approval PRs.
4. `windows-patch.yml` phases 0, 1, 3 to 6 with `failover: none`, the arm
   and the lock. First runs on `WSL-02`.
5. Phases 2 and 7 once `task failover` and its drill are done. The first
   wsl-01 window doubles as the second failover drill; record the RTO in
   [disaster-recovery.md](disaster-recovery.md).
6. Promotion PRs.

## Open questions

- Does 25H2's update orchestrator honour `NoAutoUpdate`, or does it still
  install and schedule reboots? Watch one cycle with the alerts on.
- Does `WindowsStore\AutoDownload` work on Pro? How is WSL 3.x updated:
  Store, Windows Update or inbox?
- `win_updates` over SSH: does it need `become`, and how does
  `accept_list` treat combined SSU plus LCU packages?
- Arm check: confirm a GitHub Environment approval leaves a deployment the
  window run can read with `deployments: read`.
- How long is a window? Set the silence and the outage notice from the
  Mealie drill's RTO times the number of key apps.
- Notifications: the OpenClaw gateway is down while wsl-01 patches, so the
  workflow has to notify on its own (GitHub, or a bot token in the CI
  secrets).
