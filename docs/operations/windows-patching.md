# Windows patching (wsl-01, wsl-02)

**Status: built.** The brakes, the arm, the window on the host, the patch
alerts and the watch of the site 1 host from site 2 are built for both
hosts (effort 0008 of the CoE, slices 1 to 3). The Design Doc of the effort
gives the intent; the code is the source of truth. What comes later is in
[Later](#later).

Windows Update on the two hosts under the WSL clusters is driven from this
repo. Windows never installs or restarts on its own. The owner approves the
exact list of each window, for one host and one date, in a GitHub
environment. A SYSTEM task on the host runs the window at the start time of
the host, through its own restarts, and writes the result. No app fails
over: the apps of the site stop for the outage of the window.

## Goals

- Windows does nothing by itself: no automatic install, no automatic reboot,
  no driver updates, no surprise feature updates, no Store app updates
  (WSL included).
- Every update is approved explicitly: the owner approves the exact list
  that the rule of the host selects, before the window is staged.
- A host goes down only in a window the owner armed, one host at a time.
- Site 2 patches first. Site 1 gets only the updates that a green site 2
  window installed, 72 hours or more before its own window.
- Every step is gated by checks. A failed check stops the window, and the
  window restores the WSL tasks of the host.

## Before the brakes (2026-11-04)

| Host | Windows | Update policy | What happens |
| --- | --- | --- | --- |
| `DESKTOP-HKE05KI` (wsl-01) | 11 Pro 25H2 (26200) | none | Active hours 14:00 to 08:00, so Windows treats 08:00 to 14:00 as free time. It rebooted at about 08:30 the morning after Patch Tuesday in September and October, taking the whole cluster down mid-morning. |
| `WSL-02` (wsl-02) | 11 Pro 25H2 (26200.9711) since 2026-11-05 | none | Was 23H2 (22631.6199, out of servicing since 2025-11-11); moved to 25H2 by hand on 2026-11-05 with Windows Update's offered feature update, only that update (no drivers). Active hours 02:00 to 20:00. |

A Store update of the WSL app also took wsl-01's distro down for 38 hours on
2026-07-25 (`Watch-TnwksWsl.ps1` exists because of it).

## How it fits together

```text
owner         Actions, "Windows Patch", mode arm-check, the host and date
                the plan and the reads of an arm; it stages nothing
                     |
owner         mode arm, the same inputs
                plan job: the plan task searches the host as SYSTEM, the
                rule file selects the exact list, the summary prints it
                     |
owner         approves in the environment patch-<key>    <- the approval
                     |
runner        arm job: writes state\request.json on the host and sets
                the one trigger of the task tnwks-patch-window
                     |
host, at the  tnwks-patch-window: precheck, download, install, drain,
start time      restart. tnwks-patch-resume after each boot: the check,
                the restore, the result
                     |
owner         mode check, the morning after: the state and the counts
                     |
soak          site 1 only: its rule takes only what a green site 2 window
                installed 72 hours or more before
```

Both hosts use the site 1 runner (`ci_runner` in `group_vars/site_wsl.yml`
and `group_vars/site_wsl02.yml`). The arm ends before the window starts, so
a site 1 window does not cut its own run. While a site 1 window has WSL
drained, that runner is down with its cluster, and no mode runs for either
host until the window restores site 1.

| Piece | Where |
| --- | --- |
| The brake | Role `windows_updates` (tag `updates`), [below](#the-brakes) |
| The rule of each host | `infrastructure/ansible/inventory/patch-rules/site1.yml`, `site2.yml` |
| The plan, the request, the check summary | `infrastructure/ansible/scripts/windows-patch-plan.py` |
| The modes | `.github/workflows/windows-patch.yaml`, which runs `infrastructure/ansible/playbooks/windows-patch.yml` |
| The window on the host | Role `windows_patch` (tag `patch`) and its executor `files/Invoke-TnwksPatchWindow.ps1` |
| The alerts and the inhibits | `kubernetes/apps/monitoring/kube-prometheus-stack/addons/alerts/windows-patching.yaml`, `kubernetes/apps/monitoring/alertmanager/app/config/alertmanager.yml` |
| The watch of the site 1 host from site 2 | Job `windows-exporter-security` in `kubernetes/clusters/wsl-02/apps/kustomization.yaml`, and the alerts file in `kubernetes/clusters/wsl-02/apps/monitoring-addons/kustomization.yaml` |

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
`WindowsHostRestarted` and `WindowsPatchUnapprovedInstall` alerts
([below](#patch-alerts)) catch a brake that doesn't hold.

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

**Built.** Role `windows_patch` (tag `patch`, both
hosts) copies the executor `Invoke-TnwksPatchWindow.ps1` to
`C:\ProgramData\tnwks-patch` (SYSTEM and the Administrators only), checks its
SHA-256 on the host, writes its `config.json` and its drain list
`drain.json`, and registers five SYSTEM tasks:

| Task | Trigger | What |
| --- | --- | --- |
| `tnwks-patch-window` | none, and disabled, until a valid request is staged; then one start at its `not_before_local`, until its `start_deadline_local` | the precheck, the download, the install, the drain, the WSL MSI, the first restart |
| `tnwks-patch-resume` | each boot | only while the window-open marker exists: waits for the update work, restarts while Windows needs it (at most `max_boots`), the check, the restore |
| `tnwks-patch-plan` | none | the search of the offered updates into `state\offered.json`; it installs nothing |
| `tnwks-patch-status` | each hour from 07:15, and 15 minutes after each boot; a missed run is not caught up | the count of installs in no approved list (the Defender client and the Store apart), a request that expired with no start, the textfile with the version of WSL. Each run reads the update history in well under a second. While a window is open (the marker), it does nothing |
| `tnwks-patch-restore` | none | the restore mode: enables the drained tasks and starts the keepalive task |

The window and the resume take the lock of the executor. A status run can
hold it for a moment, so they try again every 2 seconds, up to 2 minutes
(`windows_patch_lock_wait_seconds`), and log each wait, before they refuse.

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
in [Monitoring and alerts](#monitoring-and-alerts); it holds counts and
states only.

The playbook calls the role through `tasks_from` for `cancel.yml` (removes
a request whose window did not start) and `restore.yml` (starts the restore
task). The plan and the check modes read the host in the playbook itself:
no play calls the `plan.yml` and `status.yml` of the role. The restore mode refuses while a window holds its lock or its task
runs, and between the boots of a window: from the restart to 10 minutes after
the next boot.

## Run a window

### The modes

Each mode starts by hand from `main` (Actions, "Windows Patch", "Run
workflow"), for one host by its key, `site1` or `site2`. Each one is a job
of `.github/workflows/windows-patch.yaml` that runs
`infrastructure/ansible/playbooks/windows-patch.yml` with
`windows_patch_mode` set to the mode. The run summary holds counts, states,
KB numbers and the digest. The full output is the run artifact
`windows-patch-<mode>-log`, encrypted to the owner's age key:
`age -d -i ~/.config/sops/age/keys.txt windows-patch-<mode>.log.age`.

| Mode | When to use it | Approval | Code |
| --- | --- | --- | --- |
| `check` | Any time. It reads the staged request, whether a window is open, and the state and counts of the last window | None | The block "Check" of the playbook, then `windows-patch-plan.py check` |
| `arm-check` | Before each arm, with the same inputs. It finds a failure that the arm would hit, and stages nothing | None | The blocks "Plan" and "Arm" of the playbook, up to "The arm check stages nothing" |
| `arm` | To stage a window. The owner reads the plan in the summary, then approves | `patch-<key>` | The blocks "Plan" and "Arm" of the playbook, then the role `windows_patch` sets the trigger |
| `cancel` | To remove a staged request whose window did not start | `patch-<key>` | The block "Cancel" of the playbook, `roles/windows_patch/tasks/cancel.yml` |
| `restore` | After a window that left its marker on the host | `patch-<key>` | The block "Restore" of the playbook, `roles/windows_patch/tasks/restore.yml`, the executor in mode `restore` |

The other inputs: `date` (arm and arm-check: the local date of the window,
7 days ahead at most), `session` (site 1 only: `stop` or `end`, see [the
session rule](#the-session-rule-on-site-1)) and `dry_run`. The start time
of each host is its encrypted host variable `windows_patch_start_local`. A
window that has not started one hour after that time expires. The marker
of a window has a hard end 6 hours after the start.

### The order

1. **Site 2 first.** Run `arm-check` for `site2` with the window date. A
   failure ends with "Windows patch arm check failed" in the summary; the
   task that failed is in the encrypted log. Fix it before you arm.
2. Run `arm` for `site2` with the same inputs. Read the plan in the run
   summary: the KB numbers, the counts of what the rule left out, the WSL
   version and the digest. Approve the job "approve arm site2" in the
   environment `patch-site2` with your own login, less than 24 hours after
   the plan and before the start time. The arm job writes the request and
   the trigger, and its summary says "Windows patch armed".
3. Do not run `arm-check` while an arm waits for its approval. The arm
   check writes a new plan file on its host, in place of the plan that an
   arm of that host reads after the approval, and the arm then fails on
   the digest if the list changed.
4. The first window after a change of the executor is a dry run
   (`dry_run`). It stops after the download and ends `dry-run`, with no
   outage and no failure alert.
5. The window runs at the start time, with nobody at the keyboard. The
   morning after, run `check`: "Last window: <window id>: done", with the
   counts, the boots and the outage in minutes.
6. **Site 1 after a soak of 72 hours.** The rule of site 1 selects only
   the updates that a green (`done`) site 2 window installed, and only when
   that window ended 72 hours or more before the site 1 start. Give site 1
   a date at least 72 hours after the end of the site 2 window: an earlier
   date gives a plan with nothing soaked ("not soaked" in the summary), and
   an arm of an empty plan is refused. Then `arm-check` and `arm` for
   `site1`, as for site 2, with the session input.

One host takes updates at a time. The arm refuses while the other host has
a window open, or a request that can still start whose span (from the start
to the hard end) overlaps this one. So the arm reads the other host, and it
fails while the other host is unreachable. There is no override.

An arm, a cancel and a restore join the apply group of the site in
`ansible-hosts.yaml`. After the approval, the gate refuses the run while an
Ansible Hosts apply of that site is queued, waiting or running. Run it again
after that apply ends, in a new run with a new approval ([The
arm](#the-arm) has the details).

### The session rule on site 1

The site 1 host is also the owner's desktop. With `session: stop` (the
default), its window stops at the precheck while any user session is on
the host. A locked session counts as on, and so does a disconnected one.
Before a site 1 window, do one of these:

- Sign out of the host. Locking it is not enough.
- Arm with `session: end`. The window then does not read the sessions, and
  its restart ends them: save your work before the start time.

A window that stops on a session ends `aborted` with no change, and
`WindowsPatchWindowFailed` fires. Arm again. Site 2 has no session check:
its request holds no session, whatever the input. The code: the precheck of
the executor reads the sessions when `windows_patch_session_check` is on
(from `wsl_move_session_check`, on for the site 1 host only), and the plan
script keeps the session for `site1` only.

### Cancel a staged window

Run `cancel` for the host and approve it in `patch-<key>`. It removes
`state\request.json` if its window did not start, and the role then removes
the trigger of `tnwks-patch-window`. The summary shows "Request: removed"
(or "none was staged") and "Trigger of the window task: none". It changes
nothing, and fails, while a window is open, while the window task runs, or
once the window of the request has started.

A new arm refuses while a staged request can still start ("a request is
staged that can still start: cancel it first"). After a window ended, or
its request expired, no cancel is needed.

### Stop a window that runs

No mode stops a window that runs. The cancel refuses once the window
started. The restore refuses while the window task or the resume task runs
or holds the lock, and from a restart of the window to 10 minutes after
the next boot.

The window stops itself. After the hard end of its marker (6 hours after
the start), it starts no install, no drain and no restart: it restores the
tasks and ends `failed`. A window that needs more than 5 boots also
restores and ends `failed`.

To stop it sooner, a person at the host, in an elevated PowerShell:

1. Stop the task that runs: `Stop-ScheduledTask -TaskName tnwks-patch-window`,
   or after a boot of the window, `Stop-ScheduledTask -TaskName tnwks-patch-resume`.
2. Run `restore` for the host. It enables the drained tasks, starts WSL
   through the keepalive task, and ends the window `failed` ("ended by the
   restore mode").

On site 1 the runner is down while WSL is drained, so the workflow can not
run the restore. At the host, start the task that the restore mode starts:
`Start-ScheduledTask -TaskName tnwks-patch-restore`. Its result is the last
`restore` line in `C:\ProgramData\tnwks-patch\state\executor.log`.

An install that stopped halfway can leave a restart pending. Then
`WindowsRebootPendingOutsideWindow` fires after 6 hours, and the next
precheck stops on it: restart the host with the owner's go, then arm again.

### Restore after a failed window

A window that fails after its marker restores by itself: it enables the
drained tasks, starts the keepalive task, waits up to 10 minutes for WSL,
and removes the marker. So most failed windows need no restore. Run `check`
first:

- "Window open: no": the window restored itself, and a restore would find
  nothing to restore. Read the reason (below) and fix the cause. If the
  reason is "WSL did not come back", the fault is in WSL or the cluster,
  not in the window ([windows-ansible.md](../wsl/windows-ansible.md)).
- "Window open: yes" (a restore that failed keeps the marker), or "HARD END
  PASSED: run restore": run `restore` and approve it. It ends 0 (restored,
  or nothing to restore), 3 (refused: a window holds the lock or its task
  runs, or a restart of the window is under way) or 1 (failed). The summary
  prints the code. On 3, wait 10 minutes and run it again.
- "Window open: not shown near the window date": the summary leaves the
  window state out on the day before, the day of and the day after the
  window date. The encrypted log has it.

The reason of a failed or aborted window is in its window log on the host:
`C:\ProgramData\tnwks-patch\state\windows\<window id>\window.log` and
`state.json`, and in `state\executor.log`. The check mode does not read
them. Read them through the controller (a read, as in [When
WindowsHostRestarted fires](#when-windowshostrestarted-fires)) or at the
host. A bad update has its way back in [Rollback](#rollback).

### What else fires in a window

- The healthchecks.io checks of the site ([external-monitoring.md](external-monitoring.md)):
  `homelab-wsl` and `alert-delivery` for site 1, `homelab-wsl-02` and
  `alert-delivery-wsl-02` for site 2. They message Telegram during a real
  window, and again when the site is back. This is expected until a later
  workstream pauses them in a window. A dry run stops nothing, so it fires
  none of them.
- The scrape alerts of the host (`WindowsHostDown`, `SmartctlExporterDown`,
  `CoralDetectorDown`) are held while its window was open in the last 25
  minutes; a host that stays away pages 25 minutes after its last sample.

## What happens to the apps

No app fails over in a window. From the drain to the end of the restore,
the cluster of the patched host is down, with every app on it. The download
and the install run first, while WSL runs, so the outage is the drain, the
boots and the restore (`tnwks_windows_patch_outage_seconds`).

- A site 2 window stops the apps of site 2. Site 1 keeps running and
  watches the host.
- A site 1 window stops the apps of site 1, the site 1 runner and the
  workstation (the host restarts). Site 2 keeps running and raises the
  patch alerts of the site 1 host.

## Monitoring and alerts

The executor writes `tnwks_windows_patch.prom` through the textfile
collector of the host: counts and states, the titles of the installs that
the unapproved count holds, the Store installs apart, and the version of WSL.

| Series | Meaning |
| --- | --- |
| `tnwks_windows_patch_window_open` | 1 while the window-open marker exists |
| `tnwks_windows_patch_state` | The last state of the window, in the label `state`: `armed`, `prechecking`, `downloading`, `installing`, `draining`, `restarting`, `resuming`, `verifying`, `restoring`, `done`, `failed`, `aborted`, `dry-run` or `expired` |
| `tnwks_windows_patch_last_end_timestamp_seconds` | The end of the last window |
| `tnwks_windows_patch_last_done_timestamp_seconds` | The end of the last window that ended `done` |
| `tnwks_windows_patch_updates_approved`, `_installed`, `_failed`, `_skipped` | The counts of the last window |
| `tnwks_windows_patch_boots` | The boots of the last window |
| `tnwks_windows_patch_outage_seconds` | From the drain to the end of the restore of the last window |
| `tnwks_windows_patch_unapproved_installs` | Installs of the last 35 days in no approved list, apart from the Defender client and the Store |
| `tnwks_windows_patch_unapproved_install_info` | 1 for each title of those installs, in the label `title`: the first 10 distinct titles, newest first, 120 characters at most. No series while the count is 0 |
| `tnwks_windows_patch_store_installs` | Installs of the last 35 days from the Microsoft Store service, in no approved list. No alert |
| `tnwks_windows_patch_store_install_info` | 1 for each title of the Store installs, as `tnwks_windows_patch_unapproved_install_info` |
| `tnwks_windows_patch_wsl_version_info` | 1, with the installed version of WSL in the label `version` (the file version of `C:\Program Files\WSL\wslservice.exe`), or `none` with no WSL. No series when the read fails |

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
- `WindowsHostRestarted`, `WindowsPatchWindowFailed`,
  `WindowsPatchUnapprovedInstall` and `WindowsWslChangedOutsideWindow` wait
  2 minutes before they fire: after a boot of its own host, site 1 may start
  with no sample from before, and its first federation scrape brings the
  heartbeat inside that time.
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
| `WindowsHostRestarted` | The host booted less than an hour ago, and no window was open in the hour before ([below](#when-windowshostrestarted-fires)) | critical |
| `WindowsPatchWindowOpen` | A window is open on the host (the marker). To the null receiver; Alertmanager holds `LanServiceUnreachable` and `PeerSiteUnreachable` of that site while it fires (`equal: k8s_cluster`) | none |
| `WindowsPatchWindowRecent` | A window was open on the host in the last 25 minutes. To the null receiver; Alertmanager holds `SecurityHostUnreachable` of that host while it fires (`equal: k8s_cluster, instance`) | none |
| `WindowsPatchWindowFailed` | The last window ended `failed` or `aborted`. Not `dry-run`, not `expired` | critical |
| `WindowsPatchWindowLong` | A window is open for more than 4 hours | critical |
| `WindowsPatchUnapprovedInstall` | An update installed in the last 35 days is in no approved list (the Defender client's own installs and the Store installs apart) | warning |
| `WindowsWslChangedOutsideWindow` | The version of WSL changed, and no window was open in the last 2 hours ([below](#windowswslchangedoutsidewindow)) | warning |
| `WindowsRebootPendingOutsideWindow` | A restart is pending for 6 hours and no window is open | warning |

A boot leaves no sample while the host starts, so "a window is open" reads
the last hour of the series, and a 0 from the host ends it at once.

### WindowsPatchWindowFailed

The last window of the host ended `failed` or `aborted`. Run `check` for
the host: it prints the state and the counts of the last window. The reason
is in the window log on the host ([Restore after a failed
window](#restore-after-a-failed-window)).

- `aborted`: the window stopped before the outage, with no change to the
  host: the request was not valid, a restart was pending, WSL changed
  outside a window and the request names no WSL change ("WSL changed
  outside a window", [below](#windowswslchangedoutsidewindow)), the download
  failed, or on site 1 a user session was on ([the session
  rule](#the-session-rule-on-site-1)). Nothing to restore. Fix the cause
  and arm again. An arm after an `aborted` window inside its start hour
  needs no cancel: the arm takes a request whose window started as over.
- `failed`: the window stopped after its marker and restored the WSL tasks
  itself, unless that restore failed too. Follow [Restore after a failed
  window](#restore-after-a-failed-window).

A restore keeps the state `failed`, so the alert holds until the next arm
is staged (the state `armed`) or the next window writes another state:
after the restore, silence it until that arm.

### WindowsPatchWindowLong

Run `check` for the host. While the marker is valid, the host play ends for
the host. If the window is still at work (boots, the restore), wait for its
result: at the hard end, 6 hours after the start, it restores and ends
`failed` by itself. If it is stuck, or the check shows "HARD END PASSED",
follow [Stop a window that runs](#stop-a-window-that-runs). On site 1 the
runner is down while WSL is drained, so the way back is at the host. With
no path to the host, a person at the host is the way back.

### WindowsPatchUnapprovedInstall

An update installed that no approved list holds: the brake did not hold, or
somebody installed it by hand. The alert names the titles that the count
holds (the first 10 distinct titles, newest first). The same titles are in
the series `tnwks_windows_patch_unapproved_install_info` in Prometheus, and
in `unapproved_titles` of `C:\ProgramData\tnwks-patch\state\status.json` on
the host, which the hourly status task writes.

The count leaves out the installs from the Microsoft Store service: the
entries of the update history whose service ID is the one of the Store
(`windows_patch_store_service_id` of the role `windows_patch`). An entry with
no service ID, as Windows Update leaves it, counts. The status task counts
the Store installs apart: `tnwks_windows_patch_store_installs` and the titles
in `tnwks_windows_patch_store_install_info` in Prometheus, and
`store_installs` and `store_titles` in `status.json`. No alert reads them.
The Store policy of the brake (`AutoDownload` 2) turns off the automatic app
updates only; a program can still ask the Store to install a package, often
a framework that an app needs. The caller of each Store install is in the
log `Microsoft-Windows-Store/Operational` (`CallerApplicationId`). A Store
install that changes WSL fires `WindowsWslChangedOutsideWindow`.

Read the update history of the host as in
[When WindowsHostRestarted fires](#when-windowshostrestarted-fires), step 3,
and run the check of the brake. Keep the update numbers and the titles out of
this public repository.

### WindowsWslChangedOutsideWindow

The version of WSL on the host changed, and no patch window was open in the
last 2 hours. The alert names the new version and the one before. A window
changes WSL only with the MSI of its request; outside a window the Microsoft
Store (the package `MicrosoftCorporationII.WindowsSubsystemForLinux`) or a
hand install changed it. The new version runs from the next start of WSL,
so the next restart of the host or of WSL brings it to the cluster of that
site with no test.

The executor reads the version at each write of its textfile: the file
version of `C:\Program Files\WSL\wslservice.exe`, which the Store package
and the MSI both install. The status task writes it each hour, so a change
shows within the hour. If a window starts first, its precheck compares the
version with the one in the textfile: when it changed and the request names
no WSL change, the window ends `aborted` with the reason "WSL changed
outside a window", before its marker and with no outage, and the textfile
shows the change with no window open, so this alert fires too (and
`WindowsPatchWindowFailed`). A request with a WSL change goes on. The alert
compares the version now with the versions of the hour from 2 hours to 1
hour ago, so it resolves an hour after the change, and a first sample or a
restart of the exporter does not fire it.

A known limit: if the status run writes a new version and a window opens its
marker within about 2 minutes after (before the alert leaves pending), the
window holds the alert, and the precheck sees no change, as the textfile
already has the new version. The window then runs with the new WSL. The
plan of the next window shows the installed WSL version
(`wsl_installed_version` of the offered list).

1. Read the installs of WSL on the host: the Store package
   (`Get-AppxPackage -AllUsers MicrosoftCorporationII.WindowsSubsystemForLinux`)
   and the MSI (`Windows Subsystem for Linux` in the installed programs), and
   the caller of the Store install in `Microsoft-Windows-Store/Operational`.
2. Check that WSL and the cluster of that site run: `wsl --version` and the
   nodes of the site.
3. The owner decides: keep the new version and test it at the next window,
   or install the version of the last window again with its MSI in a window
   (the `wsl` part of a request). After a window that stopped on the change,
   arm again: the textfile now holds the new version, so the next window
   goes on.

### WindowsRebootPendingOutsideWindow

A restart waits: the arm refuses, and the precheck of a window stops on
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

No mode of the workflow removes an update. The way back from a bad update
is by hand, with the owner's go:

- Keep it off the other host: add it to the encrypted host variable
  `windows_patch_blocked` of that host (`kb`, `reason`, `until` as a quoted
  date, 14 days at most). The plan never selects a blocked update. Site 1
  takes nothing that site 2 did not install 72 hours before anyway.
- Cumulative update: `DISM /Online /Remove-Package /PackageName:<LCU
  package>`, at the host. `wusa /uninstall` doesn't work on the combined
  servicing stack plus cumulative packages.
- WSL: the rule file of the host names the release (`wsl.version`) and the
  one before it (`wsl.previous`), each with the SHA-256 of its MSI. To go
  back, make the previous release `wsl.version` in a pull request: the next
  window installs its MSI, which allows a downgrade. The WSL guard of
  `windows_wsl_move` accepts both releases of the rule file.
- Feature update: none is installed. The pin
  (`windows_updates_target_release`) and the excluded class `Upgrades` of
  the rule keep the host on 25H2.

## Later

- The failover of an app in a window, app by app, after its own drill.
- A pause of the healthchecks.io checks of a site in its window, an alert
  for a missed month, an alert before the end of 25H2, and a check of the
  age of the Defender platform.
- The move to 26H2, in a window of its own, after a self-heal of sshd and a
  test of the revert on site 2.

## Open questions

- Does 25H2's update orchestrator honour `NoAutoUpdate`, or does it still
  install and schedule reboots? The Patch Tuesday of 2026-12-08 is the
  proof, watched on both hosts with `WindowsHostRestarted` and
  `WindowsPatchUnapprovedInstall`.
- Does `WindowsStore\AutoDownload` work on Pro? How is WSL 3.x updated:
  Store, Windows Update or inbox? `WindowsWslChangedOutsideWindow` shows a
  change outside a window.
