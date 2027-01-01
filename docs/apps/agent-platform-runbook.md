# Agent platform runbook

What to do when an alert of the agent platform fires, when an agent does
not answer on its channel, a sandbox does not start, web search does not
work or memory search finds nothing, how to restore the
state of an agent, how the finance agent moves from the host, how the
infra agent starts, how the household agent starts, how the finance agent
moves into the household, a draft of the move of the main agent, how to stop the workflow agent fast, how to move a trust
domain to Bedrock by hand, and what to do at a limit of the Claude plan. The
parts and their config are in [`agent-platform.md`](agent-platform.md); this
page is the operator's side. Each alert of the platform links to its own
section here (`runbook_url`).

## Rules for every step

- **Read only, unless the step says "owner approval".** The read-only steps
  are `get`, `describe`, `logs`, a Loki or Prometheus query in Grafana, and a
  read of git. Each other step waits for a yes of the owner at that time.
- **A fix goes through git.** Change the manifest in a pull request, and Flux
  applies the merge. Don't edit, patch or scale an object on the cluster by
  hand: Flux puts it back at its next reconcile, and git no longer says what
  runs.
- **A restart of an agent pod is a delete of the pod** (owner approval), not
  `kubectl rollout restart`. That command sets an annotation on the pod
  template, Flux removes it at its next reconcile, and the pod starts one
  more time. **The exception** is a gateway whose agents work on shares (mode
  remote of OpenShell). There a new pod must not start while the old gateway
  still runs, so never delete that pod by hand. The restart, also with owner
  approval, is
  `kubectl -n agents-<name> rollout restart deployment/agent --field-manager=flux-client-side-apply`.
  With that field manager Flux leaves the annotation alone. The reasons are in
  "The switch of the household onto its shares".
- **Each alert has severity `warning`** and goes to the default Telegram
  route of Alertmanager. The message of each rule of the platform links to
  the board of the site and to its section here. The rules of the backup
  operator have no runbook link: find their sections here by the name of the
  alert.
- **Logs in Loki.** `{namespace="agents-workflows", app="workflow-providers"}`
  (the providers job), `app="workflow-run"` (the run jobs),
  `app="run-receiver"`, `{namespace="agents-<name>", app="platform-checks"}`,
  `{namespace="agents-pilot", app="agent"}` (the init, `backup` and
  `sandbox-start` containers of the pilot's agent pod; never its `agent`
  container), `{namespace="ai", app="model-bridge"}`, and
  `{namespace="monitoring", app="agent-heartbeat-check"}`.
  [`agent-platform.md`](agent-platform.md#logs) has what ships and what
  doesn't.

## The alerts

28 alerts cover the platform: the 21 rules of
`kubernetes/apps/ai/agents/monitoring/app/` (19 in `prometheusrule.yaml`, 2
in `heartbeat-prometheusrule.yaml`), the 2 rules of the model gateway in
`kubernetes/apps/ai/litellm/app/prometheusrule.yaml`, and the 5 rules of the
backup operator (the kopiur chart) that match the snapshot policy, the
snapshots and the restores of a state volume. The other rules of the backup
operator are about its repository and its controller, and `backups.md`
covers them. Each of the 23 rules in `kubernetes/apps/ai/` opens the AI
board in Grafana (`tnwks-ai`), for the site whose Prometheus raised it
(`observability/tests/test_alert_links.py`). No alert of the platform has
fired live yet; the rule tests (`observability/tests/test_hand_written_rules.py`)
are the proof of each expression.

### AgentPlatformWorkloadNotReady

**What it means.** A Deployment or StatefulSet of a trust domain, of the
sandbox controller, or the model gateway (`litellm`) or the model bridge in
`ai`, has had fewer ready pods than wanted for 10 minutes. A workload scaled
to zero by a merge does not fire.

**First checks.**

```sh
kubectl -n <namespace> get deploy,sts,pods
kubectl -n <namespace> describe pod <pod>
kubectl -n <namespace> logs <pod> -c archive      # the agent pod: the archive step
kubectl -n <namespace> logs <pod> -c agent        # the agent pod: the state migration
kubectl -n flux-system get kustomizations | grep -E 'agents|litellm|model-bridge'
```

**Seen so far.**

- A start of the pilot's agent pod failed on a lock of its state volume and
  passed after a few restarts. The `Recreate` strategy keeps one writer, so
  the lock clears.
- A `subPath` of a `local-path` volume comes out owned by root on this
  cluster, and the archive step fails with a permission error. The pod
  mounts each volume at its root for this reason.
- After a restart of the host, the sandbox gateway stops each sandbox it had.
  The agent pod stays ready; the `sandbox-start` container starts each one
  within a minute (`sandbox-start name=<name> result=ok`). It logs nothing
  when no sandbox is stopped, so an empty log is normal.

**Fix.**

- A failed `archive` init container: the state volume is full or not
  writable. Read the line, fix the cause in git.
- **A new model key never ships with an OpenClaw update.** The auth-keys step
  can write a key only to a database that the gateway has migrated. Merge the
  update first, wait for a ready pod, then change the key.
- **The gateway does not start after an update.** It migrates the state itself
  at the start, and exits with code 78 when it can not. Revert the update in a
  pull request (owner approval). If the pod still fails, the state moved to
  the new format: [restore after a failed update](#after-a-failed-update).
  When the log of the gateway asks for `openclaw doctor --fix`, that is a manual
  repair: a pull request adds the old `doctor` init container for one start
  (`git log -S'name: doctor'` on `deployment.yaml` finds it), and a second one
  removes it. On PostgreSQL it takes 20 minutes or more.
- An image that does not pull, or a bad config: revert the last merge that
  touched the workload.

### AgentPlatformCronJobFailed

**What it means.** The last run of a CronJob in a trust domain failed, and no
run passed since: the providers job, the sweep, or a daily check
(`platform-check-isolation`, `platform-check-probe`, and in `agents-finance`
`platform-check-firefly-probe`, `platform-check-firefly-dns` and
`platform-check-mcp-gateway-probe`). It resolves at the next
good run. The chart rule `KubeJobFailed` fires for the same Job and keeps
firing while the failed Job is kept (26 hours after it ended), so Alertmanager drops it for these Jobs
and for the run jobs; it stays in the Alertmanager UI. Read this alert for
the state of now.

**First checks.**

```sh
kubectl -n <namespace> get cronjob <cronjob>
kubectl -n <namespace> get jobs --sort-by=.metadata.creationTimestamp
kubectl -n <namespace> logs job/<job>      # while the pod is there
```

The pod GC of this cluster deletes an ended pod within seconds, so the log is
often in Loki only. A run of the providers job logs one line:
`workflow-providers result=ok`, or
`workflow-providers result=failed step=<step> name=<name>`.

**The link check of a share (effort 0017).** `workspace-link-check` in
`agents-infra` fails when MEMORY.md, DREAMS.md or `memory/` of the share of
the agent is a link, or `memory/` holds one: the gateway could read
or write the file that the link names. Its log has a line for each link,
`workspace-link-check share=<share> status=link path=<path>`, or
`status=failed reason=<reason>` when it could not read the share. The check
only reports. Look at the link before 03:00, remove it in the share, and run
the check again:

```sh
kubectl -n agents-infra create job --from=cronjob/workspace-link-check link-check-now
kubectl -n agents-infra logs -f job/link-check-now   # while the pod is there, then in Loki (above)
```

The household has one check for each of its three shares:
`workspace-link-check-coordinator`, `-finance` and `-health` in
`agents-household`.

**The household gateway does not start: sandbox-guard (effort 0017).** The init
container `sandbox-guard` of the household gateway stops the start with
`sandbox-guard result=failed reason=<reason>`:

```sh
kubectl -n agents-household logs deploy/agent -c sandbox-guard
```

`read`, or `deadline` with `step=read`: the sandbox gateway did not answer. One
that is down or hangs ends with `reason=deadline seconds=300 step=read`, as the
guard has 5 minutes for all of its work. Look at `openshell-0` in
`agents-household`; the kubelet runs the guard again. With `deadline`, `step`
names where the guard stopped: `read`, `delete`, `confirm` or `record`. `delete` and
`delete-not-confirmed`: a sandbox of another image is still there. Do not take
the guard out to start the gateway: mode mirror would empty the share of that
sandbox. `record`: the state volume can not be written. The other reasons name
a config that the guard does not know. In mode remote the guard has its own
reasons: "The guard of mode remote stopped the start".

**The way back of the storage of the household shares (effort 0017).** The
storage pull request holds the guard and the admission policies. Revert it only
when both hold:

1. The household runs in mode mirror (`openshell` in
   `household/agent/config/openclaw.json`), and that gateway has started.
2. The guard of that start logged this line, so no sandbox of the new image is
   left:

   ```text
   sandbox-guard result=ok mode=mirror other-image-sandboxes=0
   ```

Never revert it in one merge with the revert of the switch: the guard would be
gone before it could delete the sandboxes of the new image, and mode mirror
would empty their shares.

What the revert leaves behind:

- The claim `nfs-agents-household-health` in `storage`, with the notes of
  health. Flux does not delete it (`prune: disabled`). It has no export then,
  so nothing can mount it over NFS. If the storage comes back, the same claim
  is used again, with its files.
- The notes of the coordinator and finance, in the exports of their vaults.
- The record `.tnwks-mirror-start` on the state volume. It does no harm.

To remove the claim of health later, a person does this by hand, after the
revert is live:

1. Check that nobody needs the notes any more, or that a copy of them was
   restored and read.
2. Check that no pod uses the claim: `Used By` must be `<none>`.

   ```sh
   kubectl -n storage describe pvc nfs-agents-household-health
   ```

3. Delete it. This deletes the folder with the notes, and there is no undo:

   ```sh
   kubectl -n storage delete pvc nfs-agents-household-health
   ```

**The claims of the retired vaults (effort 0017, WS10).** Flux never deletes
the five claims in `storage` that hold files of the agents (`prune:
disabled` in `storage/nfs-server/app/pvc.yaml`). So a pull request of WS10
that takes a claim out of that file leaves the claim and its files, and a
person must delete it by hand. The owner decides when. Keep this order:

1. Merge the pull request that removes the claim and its mount in the NFS
   server, and wait until it is live.
2. Delete the claim by hand, in the steps above, with its own name.

In the other order Flux creates a new empty claim.

| Claim | After the switch of the household |
| --- | --- |
| `nfs-vault-infra` | The old vault of infra. Retired with WS10: delete it by hand |
| `nfs-vault-main` | The live share of the coordinator. Never delete it with the vault servers |
| `nfs-vault-finance` | The live share of finance. Never delete it with the vault servers |
| `nfs-agents-infra`, `nfs-agents-household-health` | The live shares of infra and health. Not a vault |

**Seen so far.** On 2026-11-13 the providers job passed its first run and
failed each run after it, at its lint step: the lint of the sandbox CLI
refuses a profile that is already in the store. No provider got a new token,
the token ended one hour after the last good run, and a review got 401 from
GitHub. The alert of that day was one more line in a `KubeJobFailed` group
that already fired, so nobody saw it. The fix (`0a3961f8`) removed the lint
and logs the step of each failure. This alert came after it, and it resolves
at the next good run, so a new failure shows.

On 2026-11-15 at 04:48 UTC it fired for the first time live, for
`agents-finance/platform-check-probe`: the probe's create failed with
`sandbox already exists`. The sandbox gateway of `agents-finance` (OpenShell
0.1.8) had answered the delete of the probe of 2026-11-14 with success and
left its Sandbox record `default--platform-probe`: its log has `Deleting
sandbox from Kubernetes` and no `Sandbox deleted from Kubernetes`. The
gateway then forgot the sandbox, so the delete before the next create could
not remove it. The record stayed `SandboxSuspended` with no pod after its
`sleep 3600` ended. The probe of `agents-main` that minute deleted its record
as usual. The fix (the change that adds this entry) removes such a record
before the create, and fails a run that leaves its own record.

**Fix.**

- The step names the part: `gateway` (the sandbox gateway of
  `agents-workflows`), `profile-*` (a provider profile in
  `app/providers/`), `provider-*` (the store of the gateway), `github-token`
  (the App, its key or its installation).
- Fix the cause in git, then watch at least two runs in a row before
  anything depends on the job: the job of 2026-11-13 passed its first run
  only.
- A run now, after the fix (owner approval):
  `kubectl -n agents-workflows create job --from=cronjob/workflow-providers providers-now`.
- For the providers job, fix it within the hour: a run token lives one hour
  from the last good run.
- **The probe, `sandbox already exists` or `sandbox removed` failed.** The
  probe's lines in Loki
  (`{namespace="<namespace>", app="platform-checks"}`) say what it did:
  `leftover sandbox` is `none` or `removed: default--platform-probe, made
  <time>` (it deletes only that record, with the labels of OpenShell for
  this probe); `sandbox removed` is `gone`, or `left after the gateway
  delete; removed: ...` when the gateway left the record again. That second
  case fails the run, and the record is gone for the next run. The Sandbox
  record owns its workspace volume claim (2Gi), two Services and a
  NetworkPolicy, so its delete removes them too: the leftover of
  2026-11-14 still holds them. Read only:
  `kubectl -n <namespace> get sandboxes.agents.x-k8s.io` and the log of the
  gateway (`kubectl -n <namespace> logs openshell-0`, the lines
  `Deleting sandbox from Kubernetes` and `Sandbox deleted from Kubernetes`).
  A run now (owner approval):
  `kubectl -n <namespace> create job --from=cronjob/platform-check-probe probe-now`.
  Follow-up: the gateway fault (a delete that answers success and removes
  no record, logged at debug level only, OpenShell 0.1.8) has no upstream
  report yet.
- **The gateway probe** (`platform-check-mcp-gateway-probe`,
  [mcp-gateway.md](mcp-gateway.md#the-probe)). Its lines in Loki
  (`{namespace="agents-finance", app="platform-checks"}`) name each check.
  A 401 for the probe key or the key with no tool: the value of the key in
  `secret-mcp-gateway-probe.sops.yaml` and its hash in the gateway's config
  differ. Until the owner's values step, the checks with a key print
  `skipped: the key is pending` and pass; that is not a fault, and the
  values step ends it. The checks with no key and with an unknown key, and
  the straight connection to the MCP server, always run. A
  `connected` for the straight connection: the policy of the MCP server
  lets in more than the gateway; fix it before the next run. Only
  `blocked: TimeoutError` passes there, as at the servers below.
  `agents-main` has the same probe for its vault route only, with the key
  `main-probe` (no Secret yet, so its key checks print `skipped`). In each
  namespace, `other vault server` with `connected`, or `other vault: probe
  key` with anything but a 401, is a path across the two trust domains
  (R6): the policy of that vault server or the keys of that route are
  wrong; fix it before the next run. Both probes also try the read servers
  of main straight (`cluster-mcp in agents-main, direct from a pod that is
  not the gateway`, and the same for `flux-mcp`, `terraform-mcp` and `github-mcp`),
  and the copies of the cluster and Flux servers at site 2
  (`cluster-mcp-site2` and `flux-mcp-site2`, over Cluster Mesh).
  Only `blocked: TimeoutError` passes there, and at `vault server` and
  `other vault server` too. `connected`: the policy of that server lets in
  more than the gateway; fix it before the next run. `refused`: the
  Service had no ready pod (the server was down or rolling) or the port is
  closed, so the check proved nothing; look at the server pod (for a copy
  at site 2, the pod at site 2). While a copy at site 2 has no ready pod
  (a loss of site 2, a drill of site 2, a rollout there), the probes of
  both domains fail on that row, the probe of finance too, though finance
  never calls the copy. That failure is expected for as long as the copy is
  down; the next run after the copy is back passes.
  `unresolved`: the Service of that server is gone; find out why.

### WorkflowProvidersStale

**What it means.** The providers job of `agents-workflows` has had no good
run in 35 minutes, or its CronJob is gone. Two runs in a row failed or did
not run (suspended, not applied, an image that does not pull). The token of
the reviewer lives one hour from its last good run, so about 25 minutes are
left before a review gets 401.

**First checks.**

```sh
kubectl -n agents-workflows get cronjob workflow-providers -o wide
kubectl -n agents-workflows get jobs -l app.kubernetes.io/name=workflow-providers
kubectl -n flux-system get kustomization agents-workflows-run-receiver
```

Then the last run in Loki, as for
[AgentPlatformCronJobFailed](#agentplatformcronjobfailed).

**Seen so far.** The outage of 2026-11-13 above. It fires as expected when
the job is suspended on purpose ([stop the workflow agent](#stop-the-workflow-agent-fast)).

**Fix.** As for [AgentPlatformCronJobFailed](#agentplatformcronjobfailed).
Each run gets the newest token at its start and keeps it for its whole
life. That token ends one hour after the providers run that made it. So a
run fails when its token ends before the run does: a new run, and also a run
in flight that started late in that hour.

### WorkflowAppDrift

**What it means.** The GitHub App of the reviewer, or its installation, has
more permissions than the list in git (`GITHUB_APP_PERMISSIONS` in
`workflows/run-receiver/app/providers.yaml`). The providers job logs
`app-drift result=drift detail=<names>` each run, and still scopes each
token to the list, so this is not an outage. It resolves 20 minutes after
the last such line.

The reviewer and the merge check share this App (`GITHUB_APP_ID` and
`MERGE_CHECK_GITHUB_APP_ID` the same): the drift check of each compares the
App with the union of the two lists, and its line names the other provider
(`shared=`). A line with no `shared=` means the two IDs are not written the
same way, or a list does not parse or asks for more than the image allows.

**First checks.** In Loki:
`{namespace="agents-workflows", app="workflow-providers"} |= "app-drift"`.
The `detail=` names each extra permission, for example
`extra:app:administration` or `extra:installation:repository_selection`.

**Seen so far.** Never. At 10:35 UTC on 2026-11-14 the gauge held
`app-drift result=ok`.

**Fix.** Either the owner sets the App back in its settings (and accepts the
change on the installation), or a pull request changes the list in git
(owner approval). A permission less than the list (`missing:...`) fails the
job before any token, and shows as
[AgentPlatformCronJobFailed](#agentplatformcronjobfailed).

### MainGithubTokenStale

**What it means.** The token job of the App of main (`github-token` in
`agents-main`) has had no good run in 35 minutes, or its CronJob is gone.
It runs twice an hour, so the last run failed or did not run (suspended,
not applied, an image that does not pull). The token in the Secret `github-mcp-app-token` lives
one hour from its last good run, so about 25 minutes are left before a call
of the code host server gets 401.

**First checks.**

```sh
kubectl -n agents-main get cronjob github-token -o wide
kubectl -n agents-main get jobs -l app.kubernetes.io/name=github-token
kubectl -n flux-system get kustomization agents-main-github-token
```

Then the last run in Loki: `{namespace="agents-main", app="github-token"}`.
Its one line names the step that failed
([github-token.md](github-token.md), "A run").

**Seen so far.** Never.

**Fix.** As for [AgentPlatformCronJobFailed](#agentplatformcronjobfailed).
After a fix, run it now:
`kubectl -n agents-main create job --from=cronjob/github-token github-token-now`.
If the key of the App was deleted at the code host, the owner puts a new
one in with `bin/main-app-key --replace` ([github-token.md](github-token.md),
"The key").

### MainGithubAppDrift

**What it means.** The App of main, or its installation, has more
permissions than the design (`GITHUB_APP_INSTALLED` in
`main/github-token/app/cronjob.yaml`), or more repositories than the ops
repository. The token job logs `github-token result=drift what=<what>` each
run and still asks for a narrow token, so this is not an outage. It
resolves 40 minutes after the last such line.

**First checks.** In Loki:
`{namespace="agents-main", app="github-token"} |= "result=drift"`. The
`what=` is `permissions` or `repositories`.

**Seen so far.** Never.

**Fix.** Either the owner sets the App back in its settings (and accepts the
change on the installation), or a pull request changes
`GITHUB_APP_INSTALLED` (owner approval). An installation with less than the
token asks for fails the job before any token, and shows as
[MainGithubTokenStale](#maingithubtokenstale) and
[AgentPlatformCronJobFailed](#agentplatformcronjobfailed).

### InfraGithubTokenStale

**What it means.** The token job of the App of infra (`github-token` in
`agents-infra`) has had no good run in 35 minutes, or its CronJob is gone.
Its two containers write the token of the code host server
(`github-mcp-app-token`) and the read token of the write guard
(`github-guard-token`). Each lives one hour from its last good run, so
about 25 minutes are left before a GitHub call of infra gets 401.

**First checks.**

```sh
kubectl -n agents-infra get cronjob github-token -o wide
kubectl -n agents-infra get jobs -l app.kubernetes.io/name=github-token
kubectl -n flux-system get kustomization agents-infra-github-token
```

Then the last run in Loki: `{namespace="agents-infra", app="github-token"}`.
Each container logs one line, which names the step that failed
([github-token.md](github-token.md), "The job of infra").

**Seen so far.** Never.

**Fix.** As for [MainGithubTokenStale](#maingithubtokenstale), in
`agents-infra`. The key of the App of infra is the owner's: a new key goes
into `infra/github-token/app/secret.sops.yaml` by the owner, or by the lead
with a scripted SOPS step on the owner's word.

### InfraGithubAppDrift

**What it means.** The App of infra, or its installation, has more
permissions than its ceiling (`GITHUB_APP_INSTALLED` in
`infra/github-token/app/cronjob.yaml`). The ceiling is the set the owner
installed the App with (Design Doc of effort 0007, section 4.2.8), so a
normal run logs no drift, and this alert means a real change of the App.
The job still asks for narrow tokens, so this is not an outage.

**First checks.** In Loki:
`{namespace="agents-infra", app="github-token"} |= "result=drift"`.

**Seen so far.** Never.

**Fix.** Tell the owner. Either he sets the App back in its settings, or a
pull request changes `GITHUB_APP_INSTALLED` with his word.

### AgentPlatformCheckStale

**What it means.** A daily check of a trust domain (the isolation check at
04:17, the sandbox probe at 04:47, the probe of the gateway of tools in
`agents-main` and `agents-finance`, and the two checks of the finance app
in `agents-finance`), or the daily key check of the model gateway in `ai`
(`litellm-key-check`, 05:41), has not passed in 26 hours, or never passed
once a run was due. For the key check, two alerts fire for one cause, as
for the checks of a trust domain, where `AgentPlatformCronJobFailed` pairs
with this one. After a failed run of the key check, `KubeJobFailed` fires while the failed Job is
kept (26 hours after it ended). From 26 hours after the last success, this
alert fires as well, until a run passes: about 22 hours of two alerts when
the next run passes. With the CronJob suspended or its runs stopped,
this alert fires alone once the failed Job is gone.

**First checks.**

```sh
kubectl -n <namespace> get cronjob <cronjob>       # SUSPEND, LAST SCHEDULE
kubectl -n <namespace> get jobs --sort-by=.metadata.creationTimestamp
```

The log of the last run is in Loki,
`{namespace="<namespace>", app="platform-checks"}`, or for the key check
`{namespace="ai", app="litellm-key-check"}` (one line for each model name,
never the key; [`litellm.md`](litellm.md)).

**Seen so far.** Not fired. The probe had two fixes in its first days: it
finds its pods through the Sandbox record (`175976a6`), and the workload pod
of a sandbox has no DNS egress (`25f1bb2b`).

**Fix.** A failed isolation check is a finding, not a fault of the check:
read which rule let a request through before you change the check. Fix the
policy or the check in git. At the gateway of another trust domain only
`blocked: TimeoutError` passes, since a policy drop is silent. `connected`:
that gateway's policy lets this domain in. `refused`: that gateway had no
ready pod or its port is closed, so the run proved nothing; look at the
gateway pod. `unresolved`: the Service of that gateway is gone; find out
why.

### AgentRunSandboxTooOld

**What it means.** A run sandbox of a workflow agent (`default--run-*`) in
`agents-workflows` is older than 80 minutes. The run job deletes its own
sandbox at its end (also on an error and on SIGTERM), and the sweep deletes
each run sandbox older than one hour every 15 minutes, so both failed.

**First checks.**

```sh
kubectl -n agents-workflows get sandboxes.agents.x-k8s.io
kubectl -n agents-workflows get cronjob workflow-sweep
kubectl -n agents-workflows get jobs -l app.kubernetes.io/name=workflow-sweep
kubectl -n agents-workflows get jobs -l app.kubernetes.io/name=workflow-run
```

The log of the sweep is in Loki,
`{namespace="agents-workflows", app="workflow-sweep"}`.

**Seen so far.** Never. The stopped-run drill below is the test of this path.

**A record with no pod.** This alert reads pods, so it does not see a
Sandbox record that the gateway left with no pod (OpenShell 0.1.8 can answer
a delete with success and forget the sandbox). The run receiver checks the
record of each run after its end. A record that stays is one line in its
log, and the Job annotation `workflow-agents/sandbox-record` says
`left: <sandbox>`:

```text
{namespace="agents-workflows", app="run-receiver"} |= "Sandbox record"
```

The sweep removes the record after one hour and fails once
(AgentPlatformCronJobFailed), with an `ERROR sweep:` line that names the
sandbox.

**Fix.** The route that deletes a sandbox through the sandbox gateway is the
sweep: it deletes each run sandbox older than one hour, by its name and
label, so the gateway's record goes too. The gateway takes calls only from
pods of its namespace, so there is no route from a workstation, and a delete
of the Sandbox object leaves the record of the gateway. Fix the sweep in git
first if its last run failed. Then run it now (owner approval):
`kubectl -n agents-workflows create job --from=cronjob/workflow-sweep sweep-now`.
Its log is in Loki, `{namespace="agents-workflows", app="workflow-sweep"}`.

### AgentWorkflowRunFailed

**What it means.** A run job of a workflow agent failed, for 2 hours from its
start. The caller tries again with a new key (at most 3 attempts), so an
alert can come with a review that passed later.

**First checks.**

```sh
kubectl -n agents-workflows get jobs -l app.kubernetes.io/name=workflow-run
kubectl -n agents-workflows get job <job> -o jsonpath='{.metadata.annotations.workflow-agents/result}'
```

The run log is in Loki, `{namespace="agents-workflows", app="workflow-run"}`.
The exit code of the run job says where it stopped: 1 the agent answered
with an error, 2 the environment is not complete, 3 the sandbox did not
start or answer, 4 no answer in time, 5 the pod was stopped, 6 the sandbox
was not deleted (the README of iT3E/tnwks-workflow-agents).

**Seen so far.**

- 2026-11-14, 02:29 UTC: a run failed with a 502 in 32 seconds at the limit
  of the Claude plan. See [the plan limit](#at-a-limit-of-the-claude-plan).
- 2026-11-13: a review got 401 from GitHub, because the providers job had
  not renewed the token (above).
- 2026-11-13 and 2026-11-14: the pod GC took a run pod seconds after its end
  (it keeps only the newest ended pod of the cluster), before the receiver
  read the result line. The answer was `succeeded` with
  `"output_kept": false`. Release 0.1.4 (`f1a7f9c7`) follows the log of each
  run while it runs. `output_kept: false` now means only that the receiver
  was down for the whole end of a run.

**Fix.** A failure of the agent or of a provider: fix it in git. A plan
limit: nothing to fix on the platform. The run itself is not run again by
hand; the caller retries with a new key.

### MergeCheckStale

**What it means.** The schedule of the merge check (`merge-check-schedule`
in `agents-workflows`) has had no good run in 15 minutes, never passed, or
is gone. Each good run posts or keeps the `Merge gate` run of each open head
of the infra agent App ([the merge check](merge-check.md)), so a head pushed
in that time can have no gate. In phase 1 a head with no gate
passes the write guard (it refuses only a green gate whose record is
missing or stale), and the owner label still gates each merge, so nothing
merges by itself meanwhile. It fires 5 minutes after the 15 (the `for`), so one long run does not page.

**First checks.**

```sh
kubectl -n agents-workflows get cronjob merge-check-schedule -o wide
kubectl -n agents-workflows get jobs -l app.kubernetes.io/name=workflow-schedule
kubectl -n agents-workflows get jobs -l workflow-agents/agent=merge-check
```

The result line of each schedule run is in Loki:
`{namespace="agents-workflows", app="workflow-schedule"} |= "merge-check-schedule result="`.
`result=failed status=failed` is a run that ended with an error: its
answer is the annotation `workflow-agents/result` of its `run-*` Job, and
[AgentWorkflowRunFailed](#agentworkflowrunfailed) fires with it. A run
whose pod waits in `CreateContainerConfigError` misses the Secret
`write-guard-terms` of `agents-workflows`, the byte copy of the Secret of the
write guard in `run-receiver/app/secret-merge-check.sops.yaml`
([the merge check](merge-check.md#the-privacy-terms)): check that the
Kustomization `agents-workflows-run-receiver` applied it.
`step=config` is a schedule pod with no token of the run receiver.

**Seen so far.** Never: the merge check is new (effort 0011, phase 1).

**Fix.** As the line says. A head error (`N head(s) had an error`) sends
those heads to the owner and the next slot tries again. For a fault of the
run receiver or the sandbox gateway, see
[AgentPlatformWorkloadNotReady](#agentplatformworkloadnotready).

### WorkflowModelUseHigh

**What it means.** The key of the workflow agents (alias
`agents-workflows`) used more than 5 million input and output tokens in 24
hours. The merge check makes about 440 model calls a month and asks the
model once for each head that changed; the Renovate reviewer adds its
reviews. The name runs on the Claude plan through the model bridge, so this
is use of the plan, not money, until a person moves the name to Bedrock.

**First checks.** The Model calls tab of the AI board, for
`agents-workflows`. Then the result lines of the merge check in Loki
(`{namespace="agents-workflows", app="workflow-schedule"}`): the same head
asked again on each run is a loop. A `Merge check` run that fails to post makes
each later run keep the answer, not ask again.

**Seen so far.** Never.

**Fix.** To stop the merge check, suspend its schedule in git
(`suspend: true` in `workflows/run-receiver/app/merge-check-schedule.yaml`);
heads keep their last gate. To stop the Renovate reviewer, see
[stop the workflow agent fast](#stop-the-workflow-agent-fast).

### AgentDailyArchiveFailed

**What it means.** The `backup` container of an agent pod started again in
the last 2 hours after an exit code from 1 to 127: the daily archive of the
product failed (`daily-backup.sh` ends with exit 1). A stop of the node does
not count: the kubelet stops the container with SIGTERM (exit 143, reason
`Error`), or the node goes down with it (exit 255, reason `Unknown`). The
rule reads the exit code
(`kube_pod_container_status_last_terminated_exitcode`), because the reason
`Error` is the same for exit 1 and exit 143.

**First checks.**

```sh
kubectl -n <namespace> logs <pod> -c backup --previous
kubectl -n <namespace> logs <pod> -c backup
```

The line `daily-backup result=failed day=<day>` comes after the error of the
backup command. On infra, `daily-backup result=failed day=<day> reason=anchors`
(or `reason=marks`) comes after a failed check of the anchors of the archive:
its `daily-backup anchors result=failed reason=<reasons>` line names them,
and the archive of the day stays as `openclaw-backup-<day>.unchecked.tar.gz`,
which the start that follows does not make again
([The anchors of the database in the daily backup](#the-anchors-of-the-database-in-the-daily-backup-effort-0017)).

**Seen so far.** The first daily backup failed with
`GatewayLockNamespaceError`: the command must see the gateway process, so the
pod shares one PID namespace (`f19083dc`). The first full run passed on
2026-11-12. The first backup of the main agent (2026-11-19) failed with
`Cannot capture required config file /home/node/config/telegram-groups.json:
file identity could not be pinned`: the command refuses an include file
that is a link, and each file of a projected volume is one. The backup
container of main now runs on a copy of the config with regular files. A
new include in the config of an agent needs its file in that copy too
(`observability/tests/test_main_agent_backup.py` checks it). On 2026-11-21
the rule of that time (reason `Error`) fired for the three agent pods after a
planned stop of the node: the container ended with exit 143 at the stop, and
no archive failed. The rule now reads the exit code.

**Fix.** Fix the cause in git. The container tries again when it starts; a
day with no archive leaves the archives of the 6 days before and the
nightly snapshot.

### CalendarRenderFailed

**What it means.** The daily gateway probe of the household
(`platform-check-mcp-gateway-probe` in `agents-household`) called
`list_events` on the route `household-calendar` with the literal placeholder
of the family calendar ID, and the rule G-1 did not refuse it (tnwks-coe
effort 0014). So the gateway runs with the placeholder: its init container
`render` found no usable ID in the Secret `mcp-gateway-calendar-id` (`ai`)
and kept the placeholder, and the route refuses each call of the calendar.
No other route changes, and the call of the probe reached nothing (G-4
refused it). It also fires when the probe got no answer of a guard (a 401,
the gateway down). The proxy `calendar-mcp` does not keep the placeholder:
on a bad ID its new pod stops in its init container (KubePodNotReady).

**First checks.** In Loki: `{namespace="ai"} |= "calendar-render"` gives the
reason of render (`missing`, `empty`, `placeholder` or `invalid`; the line
never holds the ID), and the row `household-calendar` of the probe in
`{namespace="agents-household"} |= "household-calendar"` gives its answer.
Then the Secret: key `FAMILY_CALENDAR_ID`, file `calendar-id.sops.yaml` next
to the kustomization of the app (made by the owner). The pod annotation
`calendar.home.arpa/id-secret` is `present` once the kustomization lists it.

A calendar call that fails with `Calendar API: 403 accessNotConfigured` comes
from the backend `calendar-api` of the proxy: the Google Calendar API is not
enabled in the Google Cloud project of the OAuth client of the dedicated
account. The owner enables it in the Google Cloud console (APIs & Services,
Library, Google Calendar API, Enable). The log of `calendar-api` has one line
per call, the tool and the outcome only:
`{namespace="agents-household", container="calendar-api"} |= "calendar-api"`.

**Fix.** Fix the value with `./bin/sops edit` on the file. Reloader starts
the pod again when the Secret changes; or restart the Deployment. The alert
clears at the next run of the probe.

### AgentInstructionFileChanged

**What it means.** An instruction file of the workspace of a personal agent
(`AGENTS.md`, `SOUL.md`, `USER.md`, `IDENTITY.md`, or a file under `skills/`)
is new, changed or gone since the day before. The agent can write these
files, so a change it was not asked for can be an instruction it took from
what it read. It fires for 20 minutes after the line.

**First checks.** In Loki:
`{namespace="<namespace>", app="agent"} |= "instruction-check"`. One line for
each file: `instruction-check file=<name> change=new|changed|gone`.

**Seen so far.** On 2026-11-13 at 00:05 UTC the check named a change of
`AGENTS.md` of the pilot, from the day before. The first list had no file:
the product makes the workspace at the first turn.

**Fix.** Ask the user of the agent if they asked for the change. If not,
treat it as an instruction the agent took from what it read. Never use a
snapshot restore here: a kopiur Restore puts last night's copy over the live
volume, with the start archives and the evidence of the change.

1. **Read the change.** Owner approval, by the owner, while the pod runs.
   The file and the archive hold private text, and an archive holds
   credentials, so they stay in the owner's terminal: no Job (its log goes
   to Loki), no issue, no pull request. `<file>` is the name in the alert
   line, under the workspace: `AGENTS.md`, `SOUL.md`, `USER.md`,
   `IDENTITY.md` or `skills/<path>`.
   ```sh
   kubectl -n agents-pilot exec deploy/agent -c backup -- \
     cat /home/node/data/state/workspace/<file>
   kubectl -n agents-pilot exec deploy/agent -c backup -- \
     tar -xzOf /home/node/data/archives/daily/openclaw-backup-<day before>.tar.gz \
     --wildcards '*/state/workspace/<file>'
   ```
   The daily archive of the day of the alert already holds the change: the
   check runs after the backup of that day. The archive of the day before
   holds the file before the change.
2. **Stop the agent.** Owner approval: a pull request sets `replicas: 0`.
3. **Restore the archive of the day before.** Owner approval:
   [the restore Job](#the-restore-job) `agent-restore` with
   `ARCHIVE=daily/openclaw-backup-<day before>.tar.gz`. The state goes back
   to that day, and the state of now stays in `state.before-restore-<time>`.
   The Job refuses an archive of another release than its image
   (`restore result=failed reason=release archive=<release> image=<release>`):
   this happens when an update came after the day before. Then the next pull
   request removes that Job and adds `agent-restore-2` with the image of the
   release of the archive (its tag and digest are in the history of
   `deployment.yaml`). The agent keeps its own image: its gateway moves the
   restored state to its release at the start, as at an update.
4. **Start the agent.** Owner approval: a pull request removes the Job and
   sets `replicas: 1`.

Not tested.

### AgentInstructionCheckStale

**What it means.** No `instruction-check result=` line of the pilot's agent
pod in 26 hours, once its `backup` container has run for 26 hours. The check
is blind: either the backup container did not reach the check, or its lines
do not reach the log store.

**First checks.**

```sh
kubectl -n agents-pilot logs deploy/agent -c backup
kubectl -n monitoring get ds vector-agent-platform
kubectl -n monitoring logs ds/vector-agent-platform --tail=50
```

In Loki, `{namespace="agents-pilot", app="agent"}` for the last day: no line
at all is the log path, not the check.

**Seen so far.** On 2026-11-14 the platform log agent sent nothing after its
first rollout: Vector 0.61 reads a sink address with no scheme as `https`,
and the aggregator listens in plain HTTP/2. No line arrived, so each alert
that reads a line was blind. The fix (`da491ff7`) names `http://`, and a CI
test (`observability/tests/test_vector_sinks.py`) now opens each `vector`
sink of the configs against a real source.

**Fix.** A backup that waits for a gateway that is not ready logs nothing:
see [AgentPlatformWorkloadNotReady](#agentplatformworkloadnotready). A log
path fault: fix the config of the platform log agent in git.

### AgentMemoryIndexFailed

**What it means.** The newest `memory-index result=` line of the pilot's
agent pod says `failed`: at the last start of the pod, the `memory-index`
init container could not bring the memory index up to date. The pod runs,
but an index that was stale stays stale: each memory search returns `stale`
and no result, until a start that ends with `memory-index result=ok`
([agent-platform.md](agent-platform.md), "The index at each start"). The
alert clears at that start. A new pod that has not run the step yet does
not fire on the line of the pod before, and with no pod (`replicas: 0`)
nothing fires. The rule reads 15 days of samples (the retention of
Prometheus on homelab-wsl), so a pod that runs more than 15 days after a
failed start stops firing then.

**First checks.**

```sh
kubectl -n agents-pilot logs deploy/agent -c memory-index
kubectl -n agents-pilot get pods -l app.kubernetes.io/name=agent
kubectl -n ai get deploy litellm
kubectl -n ai logs deploy/litellm --since=1h
```

The step prints nothing of the output of the product's CLI, so the cause is
on the path of the embeddings: the model gateway, or the model server of the
host behind it, did not answer, or the step ran over its limit of 180
seconds (a full rebuild of a large index).

**Seen so far.** Not fired yet. The starts of the pod on 2026-11-15 logged
`memory-index result=ok`.

**Fix.** When the model gateway and the model server of the host answer
again, start the pod again (owner approval):
`kubectl -n agents-pilot delete pod -l app.kubernetes.io/name=agent`.
For a gateway whose agents work on shares, use the restart command of the rules
at the top instead. The
step runs at the start, and the alert clears with `memory-index result=ok`.
If the step fails again while both answer, it ran over its limit: a pull
request raises `LIMIT_SECONDS` in
`kubernetes/apps/ai/agents/shared/scripts/memory-index.sh`, and
the change of the script starts the pod again.

### AgentAutomationsSyncFailed

**What it means.** The newest `automations-sync result=` line of an agent
pod says `failed`: the `automations-sync` container could not make the
scheduled jobs of the product equal to `automations.json` of the config
([agent-platform.md](agent-platform.md), "Scheduled jobs"). A pass runs at
the start of the pod and then each hour, and the ok line of a later pass
clears the alert. The jobs stay as they were: a list that does not parse
changes nothing. With no line for 3 hours (no pod), it stops firing.

**First checks.**

```sh
kubectl -n agents-finance logs deploy/agent -c automations-sync --tail=20
kubectl -n agents-finance get pods -l app.kubernetes.io/name=agent
```

The `reason=` of the last pass:

- `bad-list`: `automations.json` does not parse, has no `jobs` list, or an
  entry has a bad or missing field (`key`, `cron`, `message`, `enabled`)
  or a key twice. Nothing changed.
- `job`: an add, a turn on or off, or a remove failed; the line of each
  such job names its key. A failed add also has a code:
  - `add-superseded`: the gateway was still publishing the model runtime
    of its agents after its start, through five tries in 30 seconds. The
    next pass tries again.
  - `add-invalid`: the gateway refused the params of the job.
  - `add-timeout`: no answer in 60 seconds.
  - `add-gateway`: no gateway to call.
  - `add-output`: an answer that does not parse.
  - `add-other`: any other error.
- `list`: the gateway did not answer the list of jobs.
- `connect`: the gateway did not answer for 10 minutes after the start.
- `no-zone` or `no-chat`: the container has no `TZ` or no
  `TELEGRAM_ALLOW_FROM`. Nothing changed; the line comes again each hour,
  so the alert stays on until the fix.

The script prints nothing of the output of the product's CLI (it can hold
the chat id and the message).

**Seen so far.** Not fired yet.

**Fix.** `bad-list`, `no-zone`, `no-chat`: a pull request fixes the list or
the env, and the change starts the pod again. `job`, `list`, `connect`:
check the agent container (`kubectl -n agents-finance logs deploy/agent -c
agent --tail=50` shows the gateway, not chat content in its first lines);
the next pass runs within the hour. A failed pass leaves each job as it
was, so to stop the jobs while the fault lasts, stop them in a chat
([Turn off the scheduled jobs](#turn-off-the-scheduled-jobs)).

### AgentSessionCheckFailed

**What it means.** The newest `session-check result=` line of a trust
domain says `failed`, for 5 minutes. The session check runs in the
`automations-sync` container of an agent pod whose config has `homes.json`
(the household), after each pass of the sync. It writes the Home overrides
of `homes.json`, then compares the live settings with git
([agent-platform.md](agent-platform.md), "Scheduled jobs"). A failed check
comes again after a minute, then twice as long each time, and an ok check
clears the alert.

**First checks.**

```sh
kubectl -n agents-household logs deploy/agent -c automations-sync --tail=20
kubectl -n agents-household exec deploy/agent -c automations-sync -- sh /scripts/automations-sync.sh session-check
```

The second command runs one check now. The `reason=` and `agent=` of the
line:

- `override`: a session of that agent that is not a Home has a
  communication override (`overrides=` counts them).
- `no-home`: a Home of `homes.json` has no override, or another value.
- `default-receive`: the live default receive differs from `openclaw.json`.
- `sends` or `visibility`: the live `agentToAgent` or session visibility
  values differ from `openclaw.json`.
- `profiles`: an agent has a model profile that is not its own, or one from
  the shared store.
- `bad-homes`, `config`, `sessions`, `home`: `homes.json` does not parse,
  or a gateway call failed.

The line holds no session key and no value.

**Seen so far.** Not fired yet.

**Fix.** `override`: find the session with `sessions.list` for that agent,
with the archived ones (`node /app/openclaw.mjs gateway call sessions.list
--params '{"agentId":"<agent>","archived":"all"}' --json` in the agent
container), and clear its override with `sessions.patch` and
`"communication": null` (owner approval). `no-home`: the next check writes
it again from git. `sends`, `visibility`, `default-receive`: the live config
is not the config of git, so start the pod again (owner approval).
`profiles`: remove the other profile with the gateway offline. The auth-keys
step of the pod writes a profile only when its key changed. When a profile is
lost, remove its mark `auth-keys/litellm-<agent>` in the state directory, then
start the pod again: the step writes the profile, and each automation of that
agent needs a new sign-in.

### AgentSessionCheckStale

**What it means.** No `session-check result=` line from `agents-household`
in 2 hours, once its `automations-sync` container has run that long. The
check runs each hour, so one check is missing.

**First checks.**

```sh
kubectl -n agents-household logs deploy/agent -c automations-sync --tail=20
```

**Seen so far.** Not fired yet.

**Fix.** With no line at all, the container waits on the gateway (the
`automations-sync result=failed reason=connect` line), or its log does not
ship: check the pod label `logs.home.arpa/ship` and the Vector aggregator.
A sync that fails for `no-zone` or `no-chat` stops before the check: fix the
env.

### AgentBackupMoverConfigMapDenied

**What it means.** The admission policy `agents-backup-mover-configmaps`
(`kubernetes/apps/ai/agents/admission/`) refused a create, change or delete
of a ConfigMap by a backup mover ServiceAccount (`kopiur-mover`,
`kopiur-snapshot-replication-mover` or `kopiur-stream-mover`) in a namespace
of a trust domain. The write did not happen. At kopiur 0.10.20 a mover
writes no ConfigMap there ([agent-platform.md](agent-platform.md#the-backup-mover-and-configmaps)),
so there are two causes: a mover pod tried to change the config or the
scripts of an agent, which is the attack the policy is for, or a new release
of the backup operator writes a ConfigMap there. It fires for one to two
hours after each denial (`keep_firing_for: 1h`). A gap of more than an hour
in the scrape of the API server makes the series look new, and fires it once
with no denial: then the audit lines show none. The rule reads a counter of the API server that only
homelab-wsl keeps (`kubernetes/clusters/wsl/apps/kustomization.yaml`); the
other clusters run no agent.

**First checks.** In Grafana, Loki of the security streams, the audit lines
of the hour of the alert:

```logql
{security_stream="k8s-audit", k8s_cluster="homelab-wsl"} |= "configmaps" |= "kopiur" | json
  | objectRef_resource="configmaps" | responseStatus_code="422"
```

Each line names the namespace, the ConfigMap, the verb and the
ServiceAccount (`user_username`). Then, read only:

```sh
kubectl -n <namespace> get events --sort-by=.lastTimestamp
kubectl -n <namespace> get jobs
kubectl -n <namespace> get snapshotschedules.kopiur.home-operations.com
kubectl -n kopiur-system get helmrelease kopiur
```

The pod of a mover is gone seconds after it ends (the pod garbage
collection of this cluster, `terminated-pod-gc-threshold: 1` in
`talos/wsl/cluster-config.yaml`), so the audit lines and the events of the
namespace are the evidence: the events name the mover Job and its pod of
that time, and the audit lines name what it tried to write. Compare the
release of the backup operator that runs with the one in git
(`kubernetes/apps/kopiur-system/kopiur/app/helmrelease.yaml`). Events stay
about an hour on the cluster, so read them first.

**Seen so far.** Not fired yet. On 2026-11-15 the API server had counted no
denial of this policy since it was added on 2026-11-14
(`kubectl get --raw /metrics`). The other policy of the platform,
`workflow-run-jobs`, had 22 denials then; no alert reads it.

**Fix.**

1. **Stop the movers in that namespace.** Owner approval: a pull request
   sets `suspend: true` on its SnapshotSchedule (`backup.yaml` of the
   agent), so no new mover runs there while you look.
2. **A new release of the backup operator.** Its notes or its code name a
   ConfigMap write in the namespace of a snapshot: pin the operator back, or
   change the policy in
   `kubernetes/apps/ai/agents/admission/app/mover-configmaps.yaml` with that
   evidence, each by a pull request (owner approval).
3. **No such release.** Treat it as an attack on the config of the agent:
   the mover ran code that the operator does not run. Keep the snapshots
   suspended, and give the audit lines and the events to the owner, who
   decides the next step. The refused write changed nothing, so the agent
   keeps running on the config in git.
4. Set `suspend: false` again by a pull request when the cause is clear.

Not tested.

### AgentBackupRepositoryNotReady

**What it means.** A backup repository of the agent trust domains
(ClusterRepository `agents`, or `agents-finance`: the label `name`) has been
`Pending` or `Initializing` for an hour. It never got `Ready`, so no snapshot of a trust domain runs, and the
policies have no failure to show. `Failed` or `Degraded` is the chart rule
`KopiurRepositoryNotReady` instead.

**First checks.**

```sh
kubectl get clusterrepository agents -o yaml          # the Ready condition
kubectl -n kopiur-system get cronjob aws-backup-credentials-agents
kubectl -n kopiur-system get secret aws-backup-sts-agents -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
kubectl -n kopiur-system get jobs | grep agents
# for agents-finance: the same, with the names of that repository
kubectl get clusterrepository agents-finance -o yaml
kubectl -n kopiur-system get cronjob aws-backup-credentials-agents-finance
kubectl -n kopiur-system get secret aws-backup-sts-agents-finance -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
```

**Seen so far.** Never.

**Fix.** A session that is not there or has expired: run the refresher once
(`docs/operations/backups.md`, "Credentials"). A `suspend: true` on the
repository: remove it by a pull request. Anything else: the condition
message and the log of the discovery Job.

### ModelBridgeRateLimited

**What it means.** The model bridge logged an `engine_error` line with the
kind `rate_limit` in the last 20 minutes, for a trust domain: the limit of
the Claude plan stopped a call. The calls of that domain fail until the
limit resets.

**First checks.** In Loki:
`{namespace="ai", app="model-bridge"} |= "engine_error"`, and the `call`
lines of the same minutes (status 429 from release 0.2.3).

**Seen so far.** 2026-11-14, 02:29 to about 05:30 UTC: the 5-hour limit of
the plan. See [the plan limit](#at-a-limit-of-the-claude-plan).

**Fix.** [At a limit of the Claude plan](#at-a-limit-of-the-claude-plan).

### ModelPlanNearLimit

**What it means.** The newest `plan_limit` line of the model bridge says
that a window of the Claude plan is near its limit (`allowed_warning`: the
warning of the vendor) or at it (`rejected`), and the window did not reset
since. The label `window` names it: `five_hour`, `seven_day`, or a week
window of one model family (`seven_day_opus`, `seven_day_sonnet`). The calls
still work while it is near; at the limit the calls of each trust domain stop
until the reset, and `ModelBridgeRateLimited` fires too. It warns in the
chat and does not page.

**First checks.** Read only.

1. The AI board, tab "Limits and security": the use of the window, the time
   to its reset, and the tokens of each trust domain (which domain uses the
   plan).
2. In Loki, the lines of the last hours:
   `{namespace="ai", app="model-bridge"} |= "plan_limit"` for the readings,
   and `|= "\"event\":\"call\""` for the calls of each trust domain.
3. The scheduled work of the agents in those hours (the Checks tab of the
   board, and the runs of `agents-workflows`).

**Seen so far.** Never. The series start with bridge 0.3.0.

**Fix.** Nothing breaks while the window is only near its limit. When the
reset is near, wait. When it is far, the owner can slow the work that uses
the plan (a scheduled job or a workflow run that loops) until the reset.
When the limit stops calls, see
[At a limit of the Claude plan](#at-a-limit-of-the-claude-plan). An alert
that fires often on the week window is a sign that the plan is too small
for the work: that is a decision of the owner.

### ModelPlanPaceHigh

**What it means.** At the speed of its use since the week window of the Claude
plan started, the window passes 100% before it resets. Nothing fails yet. It
can not fire in the first two days of a window or under half of the limit.

**First checks.** Read only.

1. The board AI Usage, tab "Tokens": which trust domain uses the plan
   ("Weighted tokens by trust domain"), and the share of rebuilt conversations
   ("Input written by rebuilds").
2. The tab "Conversations": the conversations with the most new context and the
   most output.
3. The tab "Workflow agents": a workflow agent that asks the model on each run.

**Fix.** Stop or shorten the work that uses it, or accept that the calls stop
until the reset. The alert resolves when the use falls under the pace.

### AgentToolCallsFailing

**What it means.** More than a quarter of the tool calls of one agent failed in
the last hour, and more than 20 of them. The label `job` names the agent.

**First checks.** Read only.

1. The board AI Usage, tab "Tool calls": the tool and the reason.
   `tool_result_error` is an error that the tool answered,
   `tool_preparation` a call that never started, and `other` a call that was
   stopped or refused by an approval.
2. The failed spans in Tempo, with the text of the error:
   `{resource.service.name="openclaw-agents-<name>" && name="openclaw.tool.execution" && status=error}`.
3. When one MCP server fails, its pod and its log.

**Fix.** Repair the tool or its server. The alert resolves when the share of an
hour is under a quarter.

### AgentTurnNotEnded

**What it means.** A personal agent took a message on a channel (the label
`openclaw_channel`, for example `telegram`) and has not ended its turn for
30 minutes. The product counts each message in, and each message whose turn
ended: completed, skipped (a group message that needs no reply, a
duplicate) or error. The alert fires while the first count stays higher for
30 minutes. The product counts the end when the turn ends: after the model
run, the tools, and the streamed parts of the reply that the turn waits for.
So the alert catches a turn that never ends (a model call, a tool or the
send of a streamed part that hangs, or a turn that waits in the queue of the
session), and the person who wrote gets no answer. It does not catch a final
reply that the channel sends after the turn ended and that then hangs or
fails: that message counts as ended. It does not catch a channel whose
poll stops either: no message reaches the agent, so there is no gap.
`AgentChannelFailing` catches those two cases from the error lines of the
channel. A send
that fails with an error shows on the board ("Replies that failed"), but
only for a reply that is not streamed. A quiet evening has no
message, so it does not fire. A turn that ends in an error does not fire
it: the Messages tab of the AI board shows those ("Turns by outcome").

On webchat (the Control UI) the gap must hold for 2 hours, not 30 minutes:
a turn of the infra agent there often waits on CI or a rollout for an hour.
On 2026-12-17 it went pending on such turns with no lost count.

**First checks.** Read only.

1. The AI board, tab Messages: "Messages with no end" (the gap by trust
   domain and channel), "Stuck sessions" and "Turns by outcome".
2. The start lines of the channel and its errors, by their heads only:
   `kubectl -n agents-<name> logs deploy/agent -c agent --since=2h | grep -E '\[telegram\] (\[default\] starting|.*(timeout|failed|error))' | cut -c1-80`.
   Never copy the text after `Inbound message`, or the name in brackets
   after `starting provider`: they hold chat content and the name of the bot.
3. The flows of the pod to the chat service in Hubble (dropped or not
   answered).

**A count that is lost.** On one path the product records no end: a
refresh of the session that fails twice leaves the turn idle with no end.
The gap then stays at 1 until the pod restarts, and the alert fires with no
hang (and hides a real hang on that channel until the restart). A gap that
stays while newer messages of the same channel end is such a lost count:
delete the pod, with the go of the owner. For a gateway whose agents work on
shares, use the restart command of the rules at the top instead.

**Seen so far.** Not as this alert. On 2026-11-20 from 20:13 UTC both
agents logged timeouts to the chat service. The product started the
channel of finance again at 22:25. Main took two messages at about 22:00,
made its model calls, and sent nothing until its pod was deleted at 00:06
on 2026-11-21. That loss had no alert; this alert came after it. The
metrics of main were not on then, so the case was not replayed, and it is
not known if those turns ended: if the final replies hung after the turns
ended, this alert would not have fired.

**Fix.** Delete the agent pod (`kubectl -n agents-<name> delete pod -l
app.kubernetes.io/name=agent`), with the go of the owner: Flux starts it
again, and the channel starts in about two seconds. For a gateway whose agents
work on shares, use the restart command of the rules at the top instead. The messages of the
hung turn get no reply; tell the person who wrote. If it comes again, keep
the log heads of the minutes before it for the cause.

### AgentSandboxToolsFailing

**What it means.** An agent tried to run commands or read skills in its
sandbox (`exec`, `skills_read`), at least 3 of those calls failed in 15
minutes, no command completed in the sandbox in those 15 minutes, and this
went on for 10 minutes. The agent still takes messages and its turns end as
completed, because the model gets each error as a tool result, and its pod
stays ready. So AgentTurnNotEnded, the part state on the AI board and "Turns
that ended in an error" all stay green while the agent can not run a
command, read a skill or push a change. The passed tool calls do not count:
a Code Mode cell is an `exec` call of its own and passes when the command
in it fails. A completed command
(`openclaw_exec_duration_ms_milliseconds_count`, target sandbox) is the sign
that the sandbox works.

**First checks.** Read only.

1. Tempo, the failed calls with their class:
   `{resource.service.name="openclaw-agents-<name>" && name="openclaw.tool.execution" && status=error} | select(span.openclaw.toolName, span.openclaw.errorCategory, statusMessage)`.
   A sandbox fault shows on every command, with no `openclaw.exec` span
   after it: the command never started.
2. `{resource.service.name="openclaw-agents-<name>" && name="openclaw.exec"}`
   in the same minutes. A completed one means the sandbox works; then the
   failed calls are Code Mode cells with no command in them (a script that
   throws), and the alert ends 15 minutes after the next command completes.
3. The error text of a refused call is in the turn of the agent (its
   transcript), not in Loki: ask the owner or the agent for it.

**Seen so far.** On 2026-12-17 from about 04:00 UTC the OpenShell sandbox
of infra refused each command with "has no verified creation-source
provenance". Grafana stayed green: the turns ended as completed and the
metrics of infra read `job="undeclared"` (see AgentMetricsUndeclared). The
owner saw it in a chat; this alert came after it.

**Fix.** With the go of the owner. The refusal of a provenance fault ("has no
verified creation-source provenance") names `openclaw sandbox recreate`.

For an agent whose workspace is a share (infra, and coordinator, finance and
health of the household): do not reset, do
not recreate and do not delete the sandbox, also not with
`sandbox-reset.sh reset`. Leave the sandbox as it is and ask the owner. The
gateway tries again and again, and between a delete and a create it finds no
sandbox, makes one itself and seeds it over the share, which empties the share
first. No command is proved yet that makes a new sandbox for infra outside of
the start of its pod. Such a command needs all of this, in this order:

1. The gateway container does not run.
2. The sandbox pod is proved to have the share claim at /sandbox. If it has
   another claim, its files are only there: save them first.
3. A fresh snapshot or copy of the share.
4. One exact command that was shown to work.

For any other agent, follow the remedy that the refusal names: back up the
sandbox files, stop the gateway through its service owner, and recreate the
sandbox of the session. Then check that a call of `exec` passes.

### AgentMetricsUndeclared

**What it means.** An agent sends the metrics of the product under a
service name that the transform `agent_metrics` of Alloy does not declare
(`kubernetes/apps/monitoring/alloy/app/helmrelease.yaml`), so its series
read `job="undeclared"`. The AI board can not split them by trust domain,
and AgentTurnNotEnded and AgentSandboxToolsFailing, which match
`job=~"openclaw-agents-.+"`, do not see that agent.

**First checks.** Read only.

1. Tempo has the real name: the values of `resource.service.name` that
   start with `openclaw-agents-` in the last hour.
2. Compare them with the list of Alloy and with `DOMAINS` in
   `observability/tests/test_agent_metrics.py`.

**Seen so far.** Until 2026-12-17 the list named pilot, finance and main
after those agents had stopped or moved, so household and infra both read
undeclared and the alerts above did not see them.

**Fix.** Add the name of the agent to the list of Alloy and to `DOMAINS`
(and the series estimate of that test must stay under its gate), in one
PR. An agent that is gone needs no fix: its series go stale.

### AgentChannelFailing

**What it means.** The Telegram channel of main or finance (the label
`pod_namespace`) logged error lines of one pattern (the label `pattern`) in
the last 30 minutes. The log of the agent container does not ship: the
platform agent of Vector reads it on the node and counts the lines of four
fixed patterns, from the source of the product (OpenClaw 2026.11.3). Only
the count leaves the node ([agent-platform.md](agent-platform.md), "Logs").

- `send_failed`: a call to send or edit a message in the chat failed after
  its retries, or hung until its timeout (60 seconds for a text), or the
  final reply (or a block of it) or its final delivery failed, also before
  the call to the chat API. One line fires the alert: a reply, or a part of
  it, did not reach the chat. One failure can give two lines (the call and
  the reply), which does not change the alert. A send of the message tool
  counts too. The typing cue does not.
- `poll_stall` and `poll_restart`: the channel saw no completed poll for 2
  minutes, or its poll ended and starts again after a wait (30 seconds,
  then longer). The product starts the poll again by itself, so it takes 3
  lines of one pattern in 30 minutes: the poll stopped, and two restarts
  did not bring it back. No message reaches the agent while the poll is
  down.
- `channel_restart`: the health monitor of the product started the channel
  again (it was stuck, or its connection was quiet, for 25 to 30 minutes),
  the restart failed, or the monitor hit its limit of restarts in an hour.

The alert ends 30 minutes after the last line. It does not catch a reply
that the chat service took and did not show, or a fault that the product
does not log.

- **False counts.** A false count needs the words of a pattern in a line
  that the product writes. At the default level the product does not log
  the text of a message in (only its length), so a member can not type a
  pattern into the log. An error text that holds content (of a tool, for
  example) could still hold one. With verbose logging on, the text of each
  message in is in the log, and a member could add counts at will.
- **True counts that a member can cause.** A member who blocks the bot, or
  deletes a message that the agent still edits, makes a send or an edit
  fail. Each gives one `send_failed` line, so one such act fires the
  warning, and doing it again keeps it firing. That is acceptable for a
  warning, which only asks for a read.
- **Lines that can be missed.** A line that the agent writes while the
  platform Vector restarts (a change of its config, a restart of the node)
  can be missed: the new Vector pod is a new series, it reads the lines of
  the gap from its checkpoint at once, and `increase()` does not count the
  first sample of a series.
- **Not seen live yet.** No line of the four patterns has been seen on this
  cluster yet. The forms come from the source of the release and from the
  live line `[telegram] outbound send ok`. The first real fault is the
  first proof.

**First checks.** Read only.

1. The count by agent and pattern, in Grafana Explore on the Prometheus of
   homelab-wsl:
   `sum by (pod_namespace, pattern) (increase(homelab_agent_channel_error_lines_total[2h]))`.
2. The heads of the lines on the pod, and nothing after them:
   `kubectl -n agents-<name> logs deploy/agent -c agent --since=2h | grep -oE '(send|edit)[A-Za-z]* failed|(fallback delivery|final reply|block reply) failed|Polling stall detected|isolated polling ingress (failed|stopped|restart requested); restarting|health-monitor: (restarting|restart failed|hit)' | sort | uniq -c`.
   This also shows the typing cue (`sendChatAction failed`), which the
   count leaves out.
   The text after these heads can hold a chat ID or chat content: do not
   copy it into an issue or a pull request. A `Forbidden` send or a
   `message to edit not found` edit can be an act of a member (the bot
   blocked, a message deleted); the owner reads that text on the pod.
3. `AgentTurnNotEnded` and the Messages tab of the AI board: did messages
   come in, and did their turns end.
4. The flows of the pod to the chat service in Hubble (dropped or not
   answered).

**Seen so far.** Not as this alert. On 2026-11-20 both agents logged
timeouts to the chat service from 20:13 to 20:21 UTC, the health monitor
started the channel of finance again at 22:25, and main sent nothing for
two messages ([AgentTurnNotEnded](#agentturnnotended)). That restart of
finance is the kind of line that `channel_restart` counts. The count came
after that night, so it was not replayed.

**Fix.** A short break of the chat service ends by itself: the product
retries, and the alert ends 30 minutes after the last line. Tell the person
who wrote that a reply may be lost. If the lines go on for more than 30
minutes, or `channel_restart` comes again, delete the agent pod with the go
of the owner (`kubectl -n agents-<name> delete pod -l
app.kubernetes.io/name=agent`); the channel starts in about two seconds.
For a gateway whose agents work on shares, use the restart command of the rules
at the top instead.
If the flows to the chat service are dropped, the cause is the network,
not the agent: see the network rule of the namespace.

#### Code Mode bridge failures (no alert)

The same count holds two patterns of the gateway that no alert reads.
`mcp_namespace_invalid` is an MCP call from Code Mode that failed with
"MCP namespace tool result is missing its owned guest projection".
`code_mode_bridge` is any other failed request of the Code Mode bridge.

- **Known cause.** Each MCP call of a turn woken by the end of a
  background exec fails so: OpenClaw drops the MCP tools from that turn
  (openclaw#183589; openclaw#222305). The next turn that a message
  starts works again. From a release with openclaw#228831 that case
  returns a refusal to the agent and logs no failed request.
- **How often.** In Grafana Explore on the Prometheus of homelab-wsl:
  `sum by (pod_namespace, pattern) (increase(homelab_agent_channel_error_lines_total{pattern=~"mcp_namespace_invalid|code_mode_bridge"}[1d]))`.
- **One failure.** The agent container does not ship to Loki. Its session,
  tool call and time are in the file log of the gateway under
  `state/logs/` on the agent-state volume, or in
  `kubectl -n agents-<name> logs deploy/agent -c agent | grep 'Code Mode bridge request failed'`
  while the pod runs.

### AgentPluginRefusingTools

**What it means.** The host approval plugin of an agent (the label
`pod_namespace`; only main loads it today) logged its fixed line
`host-approval: refusing each tool call: <errors>` in the last hour. The
plugin then refuses each tool call of the agent: the vault and the read
routes too. The agent still chats, but it can do nothing for the person who
asks. The plugin fails closed, so nothing runs without the approver, and
the alert is a warning. The platform agent of Vector counts the line on the
node as the pattern `plugin_refuse` of the count of
[AgentChannelFailing](#agentchannelfailing). Only the count leaves the
node; the errors after the head of the line do not ship.

- **When it comes.** The values check of the pod runs the check of the
  plugin on the config before the gateway starts, and stops the start on a
  fault of the form ([the host approval plugin](#the-host-approval-plugin-main)).
  So this alert is for a fault at run time: a server entry that failed its
  check, a route name that does not resolve, or a check that failed.
- **One line for each fault.** The plugin logs the line once for each
  fault, not for each tool call. So the alert fires at once, and it ends
  one hour after the line, also when the fault is still there.
- **A line at the start that is not a fault.** When a route name does not
  resolve at the start of the pod (DNS not ready), the plugin logs the line
  once, tries again after 2, 5 and 10 seconds and then every 30 seconds,
  and loads when the name resolves. The count can not tell that case from
  a fault: read the log (step 2).
- **Finance.** Finance does not load the plugin, so it has no zero series
  of the pattern. If the line came there, its series would start at 1, and
  `increase()` does not see it: the alert can not fire for finance. When
  another agent loads the plugin, its zero series comes in the same change
  (`observability/tests/test_agent_channel_count.py` fails until it does).
- **False counts.** A false count needs the head of the line in another
  line that the product writes, such as an error text that holds content.
  A member can not cause the line itself.
- **Not seen live yet.** The live start line of main is
  `[plugins] host-approval: loaded, 9 read lines` since the go-live of the
  host server ([host-mcp.md](host-mcp.md#the-go-live)). The refuse line comes
  from the source of the plugin (agent image 0.5.0) and its lab.

**First checks.** Read only.

1. The count, in Grafana Explore on the Prometheus of homelab-wsl:
   `sum by (pod_namespace) (increase(homelab_agent_channel_error_lines_total{pattern="plugin_refuse"}[6h]))`.
2. The plugin lines on the pod, the heads only:
   `kubectl -n agents-main logs deploy/agent -c agent --since=6h | grep -oE 'host-approval: (loaded|refusing each tool call)' | uniq -c`.
   A `loaded` line after the last `refusing` line: the plugin loaded, and
   the agent has its tools again (the case of the start above). The
   errors after `refusing each tool call:` name keys and server entries of
   the config, not chat content. The owner reads them on the pod.
3. The values check of the last start:
   `kubectl -n agents-main logs deploy/agent -c values-check`.

**Fix.** With the go of the owner. A route name that did not resolve and
then loaded needs nothing. A fault of a server entry or of the form is a
fix of the config of the agent, in a pull request; the pod then starts
again with it. If the cause is outside the config (the gateway route, DNS),
delete the agent pod after the cause is fixed, so the plugin checks again
(`kubectl -n agents-main delete pod -l app.kubernetes.io/name=agent`).
For a gateway whose agents work on shares, use the restart command of the rules
at the top instead.

### AgentGatewayWriteIopsHigh

**What it means.** The agent container of the gateway pod of a trust domain
(the label `namespace`) wrote more than 300 times a second, as cAdvisor
counts it, for 30 minutes. The likely cause is the copy of mode mirror: the
OpenShell backend copies the whole workspace up to the sandbox and back on
each exec and each file tool call, under one lock that every session of the
agent shares. A workspace with many files keeps the gateway writing, and
each call of the agent waits for the copy. The agent is slow, not down, so
the alert is a warning.

- **The incident.** On 2026-12-08 the workspace of infra held about 20,000
  files (clones, scratch, old trees). Each call waited 20 to 90 seconds, and
  the gateway wrote up to about 3,900 times a second. The stopgap moved
  14,610 files out of the workspace, to about 5,300 files.
- **The threshold.** tnwks-coe effort 0017 (OBS-053): more than 300 for 30
  minutes parts the incident from a busy evening. Over the 24 hours to
  2026-12-08 14:46 UTC the rule would have fired three times, all in infra:
  from 12-07 23:33 to 12-08 02:18, from 03:16 to 05:25, and from 06:30 to
  07:41 UTC, the last in the hour after the stopgap.
- **Not counted.** The sandbox pod (`default--oc-...`) has a container named
  `agent` too; `pod=~"agent-.+"` leaves it out. The rule has no check of the
  file count: that needs a container in the gateway pod (effort 0017).

**First checks.** Read only.

1. The rate, in Grafana Explore on the Prometheus of the site:
   `sum by (namespace) (rate(container_fs_writes_total{namespace=~"agents-.+", pod=~"agent-.+", container="agent"}[5m]))`.
2. The file count and size of each workspace in the gateway pod:
   `kubectl -n <namespace> exec deploy/agent -c agent -- sh -c 'for w in /home/node/data/state/workspace*; do echo "$w $(find "$w" | wc -l) $(du -sh "$w" | cut -f1)"; done'`.
   Infra held about 20,000 files in the incident and about 5,300 after the
   stopgap.
3. The folders with the most files in a workspace:
   `kubectl -n <namespace> exec deploy/agent -c agent -- sh -c 'cd /home/node/data/state/workspace-<domain> && du -s --inodes * .[!.]* 2>/dev/null | sort -n | tail -10'`.

**Fix.** With the go of the owner. Move clones, virtual environments,
installs, extracted archives and scratch out of the workspace: the agent
keeps them in `/tmp` of the sandbox, which the copy does not take. Move a
folder out rather than delete it. The lasting fix, state storage without
the copy, is effort 0017 in tnwks-coe.

### AgentHeartbeatMissing

**What it means.** The daily `agent-heartbeat-check` (06:33 UTC) found no
completed heartbeat turn of an agent in Tempo in the last 26 hours, or could
not ask Tempo. It asks 3 times, 60 seconds apart, and a failed pod gets one
more try. It resolves at the next good run.

**First checks.** In Loki,
`{namespace="monitoring", app="agent-heartbeat-check"}`:
`result=missing service=<service>` is an agent that did not complete its
heartbeat, `result=error` is a check that could not ask Tempo. The check
has one line for each service, and the alert fires when one of them is not
`result=ok`. The namespace is the end of the service name
(`openclaw-agents-pilot` is `agents-pilot`, `openclaw-agents-finance` is
`agents-finance`, `openclaw-agents-main` is `agents-main`). Then, with that
namespace:

```sh
kubectl -n agents-pilot get pods
kubectl -n agents-pilot logs deploy/agent -c sandbox-start
kubectl -n agents-pilot get sandboxes.agents.x-k8s.io
```

**Seen so far.** Not fired. Its first scheduled run is 2026-11-15 at 06:33
UTC. A read-only run against Tempo before the merge found the heartbeat of
the pilot on 2026-11-13 and on 2026-11-14.

**Fix.** An agent pod that is ready and has no heartbeat: a stopped sandbox
(the `sandbox-start` lines), the model path (the bridge lines), or a channel
that stopped. Start the agent pod again (a delete of the pod, owner
approval), then revert the last update if it does not come back.

**The daily check is an automation job.** OpenClaw 2026.12.12 retired the
config key `agents.defaults.heartbeat`. The doctor of infra and of the
household kept the daily check of the platform as an automation job in the
state of the gateway (2026-12-16): an agent turn every 24 hours, in an
isolated session, with no delivery, and the same prompt (`date -u`). Its run
has `openclaw.trigger=cron`. Git does not name the job, and
`automations-sync` does not own it (it has no `flux:` key). Two settings of
the job can make a day pass with no turn. `skipIfScratchEmpty` ends the run
as ok, with no turn, when the scratch of the job is there and empty (only
headings, empty lines or empty list items). `idleOnly` defers the run while
its agent is busy (the run keeps its slot and comes later).

On 2026-12-17 infra had no such job (Tempo had no cron run of infra in 48
hours). Its daily check is now the job "Sandbox heartbeat" (05:00 UTC, an
isolated turn that runs `echo sandbox-heartbeat-ok`, no delivery), and
SERVICES names infra. The product writes each `openclaw.exec` as a trace of
its own, not under its run, so the check matches a completed run with a
completed sandbox command that starts within 10 minutes after it
(RUN_SECONDS). Before that change no agent could pass the check. The
household is not in SERVICES: its scheduled jobs run no sandbox command.

The job, with its scratch and its last runs:

```sh
kubectl -n agents-infra exec deploy/agent -c agent -- node /app/openclaw.mjs automations list --json
```

### AgentHeartbeatCheckStale

**What it means.** The heartbeat check itself was not scheduled in 26 hours,
or its CronJob is gone.

**First checks.**

```sh
kubectl -n monitoring get cronjob agent-heartbeat-check
kubectl -n flux-system get kustomization agents-monitoring
```

**Seen so far.** Never.

**Fix.** A suspended CronJob, or one that Flux did not apply: fix it in
git.

### ModelGatewayCallsFailing

**What it means.** More than half of the model calls of the key of a trust
domain failed in the last 15 minutes, at least 3 of them, and this went on
for 20 minutes. It reads the series of the model gateway
([`litellm.md`](litellm.md#metrics)): the calls and the failed calls of the
key `agents-<name>`. The hold is longer than the window, so one turn with
its retries (about 3 minutes) does not fire it. The failures must go on
for about 5 minutes or more. The key of the metrics scrape and the key of
the transcriber are not a trust domain, and do not fire it.

**First checks.** The Model calls tab of the AI board, "Failed model calls
by status", for the key of the alert:

- 429: the limit of the Claude plan, if the name goes to the plan. The model
  bridge logs it too, and `ModelBridgeRateLimited` fires.
- 401 or 403: a key or a model list. Is the key of the agent the one in
  `litellm-key-<alias>`, and does `DECLARED` in `ensure_keys.py` list the
  name? The `ensure-keys` sidecar
  logs each key it made or changed (`kubectl -n ai logs deploy/litellm -c
  ensure-keys --tail=20`).
- 5xx: the model bridge, Bedrock or the vendor. The log of the gateway is in
  Loki, `{namespace="ai", app="litellm"}`, and the bridge has its own
  (`{namespace="ai", app="model-bridge"}`).

**Seen so far.** Not fired. The promtool cases in
`observability/rule-tests/litellm.yaml` prove that one turn with its retries
does not fire it, that failures for 20 minutes fire it, and that a quiet
trust domain, a domain whose failures are a quarter and the scrape key do
not.

**Fix.** By the status. [At a limit of the Claude
plan](#at-a-limit-of-the-claude-plan) for a 429. A wrong key or model list:
fix `secret-key-<alias>.sops.yaml` or `DECLARED` by a pull request. The bridge or Bedrock down:
their own sections, or [move the trust domain](#move-a-trust-domain-to-bedrock-by-hand)
when the plan is the fault and the owner says so.

### LiteLLMBedrockCertificateExpiring

**What it means.** The client certificate of IAM Roles Anywhere, which
gives the model gateway (`litellm`) its Bedrock credentials, expires on
2027-03-28. The rule fires from 2027-02-26, 30 days before. It does not read
the certificate: its expression is a fixed date
(`vector(time()) > 1803600000`). Without the certificate, each name of the
model gateway that goes to Bedrock fails: the summaries of the transcriber,
and each trust domain that was moved to Bedrock
([by hand](#move-a-trust-domain-to-bedrock-by-hand)).

**First checks.** The date is in [`litellm.md`](litellm.md#bedrock-credentials).
Do not decrypt the Secret to read it. The sidecar that exchanges the
certificate for credentials logs each refresh:

```sh
kubectl -n ai logs deploy/litellm -c aws-credentials --tail=20
```

**Seen so far.** Never. The promtool cases in
`observability/rule-tests/litellm.yaml` prove that it is quiet before the
date and fires from it.

**Fix.** The owner renews the certificate, as
[`litellm.md`](litellm.md#bedrock-credentials) says: new PEM files in
`app/secret-roles-anywhere.sops.yaml`. In the same change, move the date
in `app/prometheusrule.yaml` to 30 days before the new end, and the dates of
the cases in `observability/rule-tests/litellm.yaml` with it.

### KopiurLastBackupFailed

**What it means.** A rule of the kopiur chart: the last snapshot of a
SnapshotPolicy failed. On the platform the policies are `agent-state-v2` (and
`signal-state` when Signal is on) in `agents-pilot`. They write to the
repository of the agent trust domains, ClusterRepository `agents`
([`agent-platform.md`](agent-platform.md#backups-of-the-agent-trust-domains)).

**First checks.**

```sh
kubectl -n agents-pilot get snapshotpolicies,snapshots
kubectl -n agents-pilot describe snapshot <snapshot>
kubectl get clusterrepository agents
kubectl -n kopiur-system get cronjob aws-backup-credentials-agents
kubectl -n kopiur-system get pods -l app.kubernetes.io/name=aws-backup-credentials-agents
kubectl -n kopiur-system get secret aws-backup-sts-agents -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
```

**Seen so far.** The first snapshot of the pilot's state volume failed on
2026-11-12 at the connection to the repository: the mover reaches the
dual-stack name of the object store, and the network policy of the mover did
not allow it (`5e219085`). The first scheduled snapshot after the fix
passed the same day.

**Fix.** Fix the policy or the network rule in git. The schedule `H 2 * * *`
runs in local time, not in UTC. An S3 error of access names the session of
the agents repository: its refresher, its certificate, or the role kept to
`kopiur-agents/` (a policy of the agents repository that names another prefix
fails here by design). A repository in `Failed` after a session error: run the
refresher once (`docs/operations/backups.md`, "Credentials"). [`backups.md`](../operations/backups.md) has
the rest.

### KopiurBackupStale

**What it means.** A rule of the kopiur chart: no good snapshot of a policy
in 48 hours.

**First checks.** As for [KopiurLastBackupFailed](#kopiurlastbackupfailed),
and `kubectl -n agents-pilot get snapshotschedules`.

**Seen so far.** Never.

**Fix.** As for [KopiurLastBackupFailed](#kopiurlastbackupfailed).

### KopiurSnapshotFailed

**What it means.** A rule of the kopiur chart: a Snapshot of a policy is in
phase `Failed` for 10 minutes, and the policy has no good backup since.

**First checks.** As for [KopiurLastBackupFailed](#kopiurlastbackupfailed):
`kubectl -n agents-pilot describe snapshot <snapshot>` names the error.

**Seen so far.** The first snapshot of `agent-state`, on 2026-11-12 (see
KopiurLastBackupFailed).

**Fix.** As for [KopiurLastBackupFailed](#kopiurlastbackupfailed).

### KopiurBackupConsecutiveFailures

**What it means.** A rule of the kopiur chart: 3 or more snapshots of a
policy failed in a row, for 15 minutes. One fault repeats each night.

**First checks.** As for [KopiurLastBackupFailed](#kopiurlastbackupfailed),
on the newest Snapshots.

**Seen so far.** Never.

**Fix.** As for [KopiurLastBackupFailed](#kopiurlastbackupfailed). The days
since the last good snapshot have only the archives on the volume.

### KopiurRestoreFailed

**What it means.** A rule of the kopiur chart: a Restore is in phase
`Failed` for 10 minutes. On the platform it can come only from a restore of
this runbook ([after the loss of the volume](#after-the-loss-of-the-volume)).

**First checks.**

```sh
kubectl -n agents-pilot get restores
kubectl -n agents-pilot describe restore <restore>
```

The mover pod can be gone already (the pod GC), so its log is in Loki. A
mover has no name label: the read of 2026-11-14 found the snapshot mover of
`agent-state` under `{namespace="agents-pilot", app="unknown"}`.

**Seen so far.** Never. No restore has run on the platform.

**Fix.** Keep the agent at zero replicas. Fix the Restore in its pull request
(the snapshot, the mover user, the network rule of the mover), and remove the
failed Restore in the same pull request, as the restore steps say.

## An agent does not answer on its channel

The pod is ready, and a message to the agent gets no answer.
`AgentChannelFailing` fires when the Telegram channel of main or finance
logs a failed send, a poll that stops or a restart of the channel.
`AgentPluginRefusingTools` fires when the approval plugin of main refuses
each tool call: the agent answers, but does no tool call. A
channel that takes no message and logs no error has no alert;
`AgentHeartbeatMissing` fires on the next morning when the scheduled turn
did not complete.

1. **Read only.** The pod, the sandboxes and the model path:
   ```sh
   kubectl -n agents-pilot get pods
   kubectl -n agents-pilot logs deploy/agent -c sandbox-start --tail=20
   kubectl -n agents-pilot get sandboxes.agents.x-k8s.io
   ```
   In Loki, the `call` and `engine_error` lines of the bridge
   (`{namespace="ai", app="model-bridge"}`) for the minutes of the message.
   A plan limit is [its own case](#at-a-limit-of-the-claude-plan).
   The Messages tab of the AI board shows where the message stopped, by
   trust domain: no row in "Messages by channel" is the receive path of
   the channel; a row in "Turns that ended in an error" is the turn; a row
   in "Replies that failed" is the send path, with the class of the error.
   The series come once a minute, so wait one minute after the message.
   The start line of the gateway lists the plugins that loaded
   (`kubectl -n agents-pilot logs deploy/agent -c agent | grep 'http server listening'`):
   `brave, diagnostics-otel, memory-core, openshell, telegram`. A plugin
   that is missing there is missing from `plugins.allow` or its entry in
   `openclaw.json` ([agent-platform.md](agent-platform.md), "Plugins").
2. **Read only, by the owner.** The log of the `agent` container
   (`kubectl -n agents-pilot logs deploy/agent -c agent --since=30m`). It
   can hold chat content, so it never ships to Loki; the owner reads it, and
   nothing of it goes into an issue or a pull request.
3. **Start the pod again.** Owner approval: a delete of the pod
   (`kubectl -n agents-pilot delete pod -l app.kubernetes.io/name=agent`).
   For a gateway whose agents work on shares, use the restart command of the
   rules at the top instead. The archive step runs as at each start; a start took 32 to
   42 seconds on 2026-11-12.
4. **Revert the last update** if the agent still does not answer, in a pull
   request (owner approval).

## A sandbox does not start

A tool call of the agent fails with "sandbox is not ready", or a run of a
workflow agent ends with exit 3.

1. **Read only.**
   ```sh
   kubectl -n <namespace> get sandboxes.agents.x-k8s.io
   kubectl -n <namespace> get pods
   kubectl -n agent-sandbox-system get pods
   kubectl -n <namespace> logs deploy/agent -c sandbox-start --tail=20   # a personal agent
   ```
   Each sandbox of the product (`oc-`) should be `Ready`. The
   `sandbox-start` container starts a `Stopped` one within a minute
   (`sandbox-start name=<name> result=ok`); `result=failed` repeats each
   minute. No line at all is normal: it logs only when it starts a sandbox.
2. **Seen so far.** After a power cut restarted the host on 2026-11-12, the
   sandbox gateway left each sandbox of the pilot `Stopped`, and the product
   does not start a stopped one. The `sandbox-start` container
   (`fcce4f2a`) starts them; a sandbox stopped on purpose that day was back
   in 47 seconds.
3. **Fix.** A sandbox gateway or a sandbox controller that is not ready is
   [AgentPlatformWorkloadNotReady](#agentplatformworkloadnotready). Else
   read the `result=failed` lines and the events of the sandbox pods, and
   fix the cause in git.

## Web search does not work

The pilot's agent says that a web search failed, or that it has no search
tool. The parts are in [agent-platform.md](agent-platform.md), "Web
search". The tool runs in the gateway process of the agent pod. At this
release the product makes one request for each search, with no retry, and
a limit of 30 seconds. The model gets one of the errors below; the
gateway's log gets no line for a failed search. So the signs are the answer
in the chat and the `web_search` tool span of the turn in Tempo (service
`openclaw-agents-pilot`), which carries the error but no query and no
result.

| What the model gets | Cause |
| --- | --- |
| `provider_error: Search failed (HTTP 401)` or `(HTTP 403)`, "Check this search provider's credentials and access" | A wrong, revoked or expired key |
| `provider_error: Search failed (HTTP 429)`, "Check this search provider's quota or try again later" | The vendor's rate limit or the plan's quota. The key is shared with another deployment of the owner, and the vendor counts both |
| `provider_error: Search failed (HTTP 5xx)`, "Check this search provider's configuration and connection" | The vendor is down |
| `Search timed out after 30s` | No answer in 30 seconds: the vendor is slow, or the network policy drops the flow (below) |
| `web_search is unavailable. Enable or select a bundled or verified official search provider for sandboxed agents.` In the `agent` container's log: `[tools] dispatch_action failed: ... web_search is unavailable ...`. The tool span ends with an error in a few milliseconds, and no flow goes to the vendor | The Brave plugin loaded, but not as a verified official install. A sandboxed session (each session of the pilot) uses a search provider only when it is bundled or a verified official install, and a plugin from `plugins.load.paths` is neither. The `official-plugins` init container makes it one (below) |
| No `web_search` tool at all | The tool is not in the allow list of a sandboxed session, or the plugin did not load (below) |

(The messages come from `src/web-search/runtime-error.ts:36-70` and
`src/web-search/runtime.ts:568-573` of the product at 2026.11.3; the
sandbox filter is `src/plugins/web-provider-resolution-shared.ts:85-90`.)

1. **Read only.** The pod and its start:
   ```sh
   kubectl -n agents-pilot get pods -l app.kubernetes.io/name=agent
   kubectl -n agents-pilot get deploy agent -o jsonpath='{.spec.template.spec.containers[0].image}'
   ```
   The image must be 0.4.0 or later: earlier images load the Brave plugin
   from a path, and a sandboxed session refuses it.
2. **Read only.** The official plugins step of this start:
   ```sh
   kubectl -n agents-pilot logs deploy/agent -c official-plugins | grep '^official-plugins'
   ```
   `official-plugins id=brave version=<release> result=installed` is good:
   the step installs the plugin again from the image at each start.
   `result=failed` stops the start of the whole pod (below), and the lines
   above it are the product's installer.
3. **Read only, by the owner.** The start lines of the `agent` container
   (`kubectl -n agents-pilot logs deploy/agent -c agent | grep -E 'http server listening|plugins\]'`).
   - `http server listening (5 plugins: brave, ...)` means the plugin
     loaded. With no `brave` in that list, check the step above and the
     entries `plugins.entries.brave` and `plugins.allow` in `openclaw.json`.
   - A line `OpenClaw can't verify where this plugin came from. Review it
     with 'openclaw plugins inspect brave'` means the plugin loaded from a
     path, not as a verified official install: a sandboxed session refuses
     it. Take its path out of `plugins.load.paths`. The same line for
     `openshell` is expected: the sandbox backend loads from a path, and
     needs no trust.
   - `WEB_SEARCH_PROVIDER_INVALID_AUTODETECT` means the provider `brave`
     is set but no plugin gives it: the plugin did not load.
   - The check of trust, in the `agent` container:
     `openclaw plugins inspect brave --json` must show `"origin": "global"`,
     `"trustedOfficialInstall": true` and `"reason": "trusted-official"`.
     `openclaw sandbox explain` is not this check: it shows the tool policy
     (the names a sandbox allows, with `web_search` in it), not whether the
     provider behind the tool is trusted. So it shows `web_search` as
     allowed while each call fails.
4. **Read only.** The allow list of a sandboxed session: each session of
   the pilot is sandboxed, and the product leaves `web_search` out of one
   by default. It must be in `tools.sandbox.tools.alsoAllow`, and
   `tools.web.search.enabled` must be `true`:
   ```sh
   cm=$(kubectl -n agents-pilot get deploy agent \
     -o jsonpath='{.spec.template.spec.volumes[?(@.name=="config")].configMap.name}')
   kubectl -n agents-pilot get configmap "$cm" -o jsonpath='{.data.openclaw\.json}' | jq '.tools'
   ```
5. **Read only.** The network path: a dropped flow to the vendor shows in
   Hubble, through a read-only port-forward to `hubble-relay` in
   `kube-system`:
   ```sh
   hubble observe --namespace agents-pilot --to-fqdn api.search.brave.com --since 30m
   hubble observe --namespace agents-pilot --verdict DROPPED --since 30m
   ```
   A search makes one flow from the agent pod to `api.search.brave.com:443`,
   `FORWARDED`. A `DROPPED` flow means that the rule of
   `pilot/agent/app/networkpolicy.yaml` does not match. A flow from any
   other pod of the namespace must stay `DROPPED`.
6. **Fix, through a merge.**
   - **A wrong or revoked key:** the owner makes a new key at the vendor,
     puts it in `kubernetes/apps/ai/agents/pilot/agent/app/secret-search.sops.yaml`
     (`sops <file>`) in a pull request, and changes the other deployment
     that shares the key too. The merge changes the Secret, and Reloader
     starts the pod again.
   - **A rate limit or the vendor down:** wait. Nothing in the cluster
     changes it.
   - **The allow list, the plugin or the network rule:** a pull request
     that puts back the lines of [agent-platform.md](agent-platform.md),
     "Web search".
   - **Not a verified official install:** the image at 0.4.0 or later, the
     `official-plugins` init container, and no Brave path
     in `plugins.load.paths`.
7. **Turn search off,** through a merge: set `tools.web.search.enabled` to
   `false` in `openclaw.json` and take `web_search` out of
   `tools.sandbox.tools.alsoAllow`. The change of the config starts the pod
   again. Then the agent has no search tool, and nothing goes to the
   vendor.

## The official plugins step fails

The pod of an agent (pilot or finance) does not start: its
`official-plugins` init container failed, and
`AgentPlatformWorkloadNotReady` fires after 10 minutes. The
step installs the Brave plugin from the image at each start
([agent-platform.md](agent-platform.md), "Web search"). It stops the whole
pod on purpose, and does not let the gateway start without it, for two
reasons:

- The step also checks the state volume for plugins that the image did not
  put there: an install record of another plugin, or any file in
  `state/extensions`. Such a plugin would run in the
  gateway, with the secrets of the agent. A start that goes on would run
  it.
- With no plugin, `doctor` tries to install it from the npm registry. The
  pod has no route there, so `doctor` waits for its timeouts and records an
  unfinished upgrade of the plugin.

1. **Read only.** The line of the step:
   ```sh
   kubectl -n agents-pilot logs deploy/agent -c official-plugins | grep '^official-plugins'
   ```
   - `result=failed reason=an install record of another plugin: <id>` or
     `reason=files in .../extensions`: something wrote a plugin to the
     state volume. Treat it as a security event: keep the pod down, take a
     copy of the volume for the review, and find the writer before a
     restore.
   - `id=brave ... result=failed`: the install itself failed. The lines
     above it are the product's installer. The step runs with
     `OPENCLAW_DEBUG=1`, so the CLI of the product prints the cause:
     `[openclaw] Reason: <text>` and a stack, after
     `[openclaw] The CLI command failed.` (a pod from before 2026-11-17
     printed that line only). The step has no secret, so the reason holds
     none. In Loki, for finance:
     `{namespace="agents-finance"} |= "official-plugins" |~ "Reason|result="`.
     An image of a bad build fails the same step in CI, so look at the
     release first.

   **Seen so far.** 2026-11-17, finance, 09:41 to 09:43 UTC: one merge gave
   two rollouts (see [agent-platform.md](agent-platform.md), "A start of
   the agent pod"). The first new pod was stopped during its
   `official-plugins` step, before the installer printed a line. The step
   of the next pod failed four times, each in about 5 seconds, with no
   reason in the log, and passed on its fifth run at 09:43:39. The cause of
   the four failures is not known. The product serializes plugin installs
   with a lease in the state database (`plugins.lifecycle.lease`), but its
   CLI waits for a held lease (up to 10 minutes in release 2026.11.3), so a
   lease alone does not explain a failure in 5 seconds. Since that day a
   merge gives one rollout, and the next failure prints its reason.
2. **Fix.**
   - **A failed install:** revert the image pin to the last release that
     started, through a merge.
   - **A plugin that the image did not put there:** do not revert the
     image; an image before 0.4.0 has no step and would start with that
     plugin. Restore the state from a backup taken before the write
     ([Restore the state of an agent](#restore-the-state-of-an-agent)),
     with owner approval.
   - Turning web search off does not skip the step.

## Memory search finds nothing

A memory search of the pilot returns `stale: true` and no result, or only
old results. The index did not come up to date at the last start of the
pod, because its embedding call failed: the model gateway, or the model
server of the host behind it, did not answer, or the step ran over its
limit. The step's line is `memory-index result=failed`, and the alert is
[AgentMemoryIndexFailed](#agentmemoryindexfailed), which has the checks and
the fix. How the step works is in [agent-platform.md](agent-platform.md),
"The index at each start".

## Turn off the scheduled jobs

The scheduled jobs of an agent (finance today) come from
`agent/config/automations.json` through the `automations-sync` container
([agent-platform.md](agent-platform.md), "Scheduled jobs"). They live in the
state database of the product. A revert of the sidecar, or of the list, in
one step leaves each job on: with no list the sync prints
`automations-sync result=none` and changes nothing, and with no sidecar
nothing changes the jobs. So turn them off first, then take parts out.

1. **One job, now, with no merge.** The owner stops it in a chat. It stays
   off at each pass (`automations-sync key=<key> result=ok state=stopped`)
   until git changes its `enabled` from `false` to `true`.
2. **Each job, through git.** A pull request sets `"enabled": false` on
   each entry of `automations.json` (the jobs stay, off), or sets the file
   to `{"jobs": []}` (the sync removes each `flux:` job). Both keep the file
   valid JSON: a list that does not parse changes nothing and ends
   `automations-sync result=failed reason=bad-list`.
3. **After the merge.** The ConfigMap gets a new name, so the pod starts
   again (about 2 minutes), and the pass at the start applies the list.
   **Read only:**
   ```sh
   kubectl -n agents-finance logs deploy/agent -c automations-sync --tail=20
   ```
   - With `false`: `automations-sync key=<key> result=ok state=off` for
     each job, then `automations-sync result=ok jobs=<n>`.
   - With `{"jobs": []}`: `automations-sync key=<key> result=removed` for
     each job, then `automations-sync result=ok jobs=0`.
   - `automations-sync key=<key> result=failed`, or a pass line with
     `result=failed`: the job is not off yet. See
     [AgentAutomationsSyncFailed](#agentautomationssyncfailed); the next
     pass runs within the hour.
4. **Only then,** if the goal is to take the sidecar or the list out, a
   second pull request does it. A job that is off stays off in the state,
   and a removed job is gone.

To turn a job on again: `"enabled": true` in git, in a pull request. When
the job was `false` in git, the next pass turns it on
(`state=on`). With `replicas: 0` (the way back of the cutover) no job runs,
because no gateway runs, but the jobs stay in the state as they are and run
again at the next start of the pod: turn them off first if they must not.

## Restore the state of an agent

The state volume of an agent holds `state/` (the product, with its workspace)
and `archives/` (`start/` from the archive step at each start, kept 14 days;
`daily/` from the daily backup, the last 2). Kopiur copies the whole volume
each night. An archive holds credentials: it never leaves the volume or the
snapshot.

The daily archive of infra holds no workspace (`BACKUP_NO_WORKSPACE=1`
in its backup container, since task 5.11 of effort 0017): the workspace of
infra is its share, and its only backup is the snapshots of the
SnapshotPolicy `workspace` (`infra/workspace-backup/`). A restore of the
state of infra does not bring the workspace back; that is a Restore of a
snapshot of the share, as in
[The restore test of the infra workspace share](#the-restore-test-of-the-infra-workspace-share).
The daily archives of the other agents still hold their workspaces.

Since phase 4 the stores of infra are in its database, and the state keeps
only their anchors. The daily archive holds the anchors, the backup container
checks them each day and keeps the marks of the port beside the archive:
[The anchors of the database in the daily backup](#the-anchors-of-the-database-in-the-daily-backup-effort-0017).

Two cases, each step marked with its test. The owner runs a restore; each
step that changes the cluster is a pull request with owner approval.

**The Signal daemon is off today.** When it is on, its volume `signal-state`
has its own start archive and snapshot policy, and its restore needs steps
of its own, which this page does not have yet: an old copy of a Signal
account can stop to work after new messages.

**The result of a Job or a Restore.** The pod GC of this cluster deletes an
ended pod within seconds, so `kubectl logs job/<name>` often fails. Read the
state of the object: `kubectl -n agents-pilot get job <name>` shows
`1/1` when the script ended with exit 0 (it runs with `set -eu`, so each
failed command fails the Job), and `kubectl -n agents-pilot get restores`
shows the phase. Then read the lines in Loki. Job pods ship through the
shared log agent on this cluster (`VECTOR_AGENT_POD_SELECTOR` in
`kubernetes/clusters/wsl/cluster-settings.yaml`), with the `app` label from
`app.kubernetes.io/name`: each run of the restore Job, whatever its name,
is `{namespace="agents-pilot", app="agent-restore"}`. On 2026-11-14 Loki held the
lines of the Job pods of the checks in `agents-pilot`; the restore Job
itself has not run.

### The restore Job

One Job does the restore inside the volume, with the agent at zero
replicas: it checks the archive, moves the state of now aside to
`state.before-restore-<time>`, and puts the restored state in place. It has
no `${...}`, because Flux substitutes those in this directory.

**Not for a gateway on PostgreSQL (infra since phase 4).**
`openclaw backup restore` always imports the export of each store into NEW
schemas and writes new anchors for them
(`src/commands/backup-restore.ts:143-262`, OpenClaw 2026.12.14).
`--postgres-connection-env` only replaces the connection that the archive
holds (`src/snapshot/database-backup.ts:53`). Without it, the restore
connects through the archive's DSN SecretRef (`OPENCLAW_DATABASE_DSN`), and
this Job does not set that variable. With a DSN, the live database would get
a second copy of each store, and the gateway would open the copy. Do not run
it for infra.
Bring the database back from its own backup
(the recovery of `openclaw-infra-pg`, as in
[The restore test of the database](#the-restore-test-of-the-database-effort-0017-task-58)),
then the anchors from the daily archive with
[Restore the anchors](#the-anchors-of-the-database-in-the-daily-backup-effort-0017). The import of the whole archive
is described there too, and is not tested for infra.

Add it as `kubernetes/apps/ai/agents/pilot/agent/app/restore-job.yaml`, with
the image and the `nodeSelector` of `deployment.yaml`, the archive in
`ARCHIVE`, and the file in the `kustomization.yaml` of the directory.

- **`ARCHIVE=list`** changes nothing: it lists the archives with their sizes
  and times, for the steps that pick one.
- **`ARCHIVE=daily/newest`** takes the newest daily archive on the volume,
  and logs its name (`restore archive=<name>`). Use it only when the volume
  holds a snapshot and nothing newer, as after the populator form below.
- **One name for each run.** A Job cannot run again, and its template
  cannot change: Flux fails with "field is immutable", and no Kustomization here
  sets `force`. So each run gets its own name: `agent-restore-list` for a
  list, `agent-restore` for the restore, `agent-restore-2` for a retry. The
  pull request that adds one removes the one before. The label
  `app.kubernetes.io/name: agent-restore` stays the same, so one Loki query
  finds each run.

```yaml
---
# A one-time restore of the state volume (docs/apps/agent-platform-runbook.md).
# Remove it in the pull request that starts the agent again.
apiVersion: batch/v1
kind: Job
metadata:
  # One name for each run: agent-restore-list, agent-restore, agent-restore-2.
  name: agent-restore
spec:
  backoffLimit: 0
  template:
    metadata:
      labels:
        app.kubernetes.io/name: agent-restore
    spec:
      restartPolicy: Never
      automountServiceAccountToken: false
      enableServiceLinks: false
      nodeSelector: {}   # the nodeSelector of deployment.yaml
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
        runAsGroup: 1000
        fsGroup: 1000
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: restore
          image: ghcr.io/it3e/tnwks-agent-image:<the tag and digest of deployment.yaml>
          env:
            # start/openclaw-state-<release>-<time>.tar.gz, or
            # daily/openclaw-backup-<day>.tar.gz, daily/newest, or list
            - name: ARCHIVE
              value: daily/openclaw-backup-YYYY-MM-DD.tar.gz
            - name: OPENCLAW_OFFLINE
              value: "1"
          command: ["sh", "-c"]
          args:
            - |
              set -eu
              DATA=/home/node/data
              if [ "$ARCHIVE" = daily/newest ]; then
                ARCHIVE=daily/$(cd "$DATA/archives/daily" && ls openclaw-backup-*.tar.gz | tail -n 1)
                echo "restore archive=$ARCHIVE"
              fi
              A="$DATA/archives/$ARCHIVE"
              stamp=$(date -u +%Y%m%dT%H%M%SZ)
              stage="$DATA/restore-$stamp"
              if [ "$ARCHIVE" = list ]; then
                ls -l --time-style=+%Y-%m-%dT%H:%MZ "$DATA/archives/start" "$DATA/archives/daily"
                exit 0
              fi
              test -f "$A"
              case "$ARCHIVE" in
                start/*)
                  (cd "$(dirname "$A")" && sha256sum -c "$(basename "$A").sha256")
                  mkdir -m 0700 "$stage"
                  tar -xzf "$A" -C "$stage"
                  new="$stage"
                  ;;
                daily/*)
                  made=$(tar -xzOf "$A" --wildcards '*/manifest.json' | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>console.log(JSON.parse(s).runtimeVersion))')
                  here=$(node /app/openclaw.mjs --version | grep -oE '[0-9]{4}\.[0-9]+\.[0-9]+' | head -n 1)
                  if [ "$made" != "$here" ]; then
                    echo "restore result=failed reason=release archive=$made image=$here"
                    exit 1
                  fi
                  node /app/openclaw.mjs backup restore "$A" --target "$stage"
                  new=$(find "$stage" -type d -path '*/payload/posix/home/node/data/state' | head -n 1)
                  test -n "$new"
                  ;;
                *)
                  echo "restore result=failed reason=archive"
                  exit 1
                  ;;
              esac
              if [ -d "$DATA/state" ]; then mv "$DATA/state" "$DATA/state.before-restore-$stamp"; fi
              mv "$new" "$DATA/state"
              chmod 0700 "$DATA/state"
              rm -rf "$stage"
              echo "restore result=ok archive=$ARCHIVE kept=state.before-restore-$stamp"
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: data
              mountPath: /home/node/data
            - name: tmp
              mountPath: /tmp
      volumes:
        - name: data
          persistentVolumeClaim:
            claimName: agent-state
        - name: tmp
          emptyDir: {}
```

- A start archive is a plain copy of `state/`; the Job checks its checksum
  file, then unpacks it.
- A daily archive is the backup format of the product. The Job refuses it
  when the image is not the release that made it (`runtimeVersion` in the
  archive's manifest): the product refuses to run older code on state that
  a newer release wrote, and its docs say to restore with the matching
  release. `openclaw backup restore` checks the archive and unpacks it into
  a new directory; the product asks for `openclaw doctor` after, which the
  `doctor` init container runs at the next start.
- The state that was there stays in `state.before-restore-<time>`, on the
  same volume, until a later step removes it.

**Tested on 2026-11-14, locally:** the script ran in the agent image 0.2.0
(OpenClaw 2026.11.3), as uid 1000 with a read-only root, on a scratch Docker
volume. It put back the start archive and the daily archive (the file
changed after the archive came back to its old text), and it failed on an
archive that is not there. `ARCHIVE=list` listed the archives.
`ARCHIVE=daily/newest` took the newest of two daily archives, and with no
daily archive it failed with exit 1 and changed nothing. A daily
archive with another release in its manifest failed with
`restore result=failed reason=release` and left the state as it was. The
`tar -xzOf` read of one file of a daily archive (in
[AgentInstructionFileChanged](#agentinstructionfilechanged)) printed the
file. Not tested: the Job on the cluster.

### After the loss of the volume

The node or its disk is gone, or the volume is empty or broken. The newest
daily archive from before the fault is in a good snapshot. None of these
steps is tested.

The backup container makes the daily archive of a UTC day in the first hour
of that day, or at the first start of the pod that day: it checks once an
hour (`agent/config/scripts/daily-backup.sh`). The snapshot runs each day
between 02:00 and 03:00 local time, at a minute that kopiur derives from the
schedule object (`H 2 * * *`; 10:30 UTC for `agent-state`, read
`kubectl -n agents-pilot get snapshots` for `agent-state-v2`). So the snapshot
of a day holds the daily archive of that day when the pod ran.

1. **Read the state of the backups and of the volume.** Read only.
   ```sh
   kubectl -n agents-pilot get snapshots --sort-by=.metadata.creationTimestamp
   kubectl get clusterrepository agents
   kubectl -n agents-pilot get pvc agent-state
   kubectl get pv "$(kubectl -n agents-pilot get pvc agent-state -o jsonpath='{.spec.volumeName}')" \
     -o jsonpath='{.spec.nodeAffinity.required.nodeSelectorTerms[0].matchExpressions[0].values}'
   kubectl get nodes
   ```
   Pick the snapshot by its name, from before the fault, with phase
   `Succeeded`. Not the newest by default: the schedule runs each day
   during an outage too, so the newest can be a copy of an empty or broken
   volume. The read of 2026-11-14 showed one snapshot each day, each
   `Succeeded` from 2026-11-12.
   These are the snapshots of the policy `agent-state-v2`, in the repository
   `agents`. The snapshots from before the move (policy `agent-state`) are in
   the shared repository `s3` and have no Snapshot object any more: kopiur
   deleted the objects with the old policy and kept the snapshots. Restore
   one by [the steps for a snapshot from before the move](#a-snapshot-from-before-the-move).
2. **Decide the node and the volume first.** This decides each step after
   it. A `local-path` volume lives on one node (its PV has a node affinity,
   and the class binds at the first pod: `WaitForFirstConsumer`). The agent
   and the restore Job run only on the node of their `nodeSelector`. A
   Restore has no node setting for its mover
   (`kubectl explain restores.spec.mover`), so its mover can bind a new
   volume on any node. The PV and the class have the reclaim policy
   `Delete`: a delete of the PVC deletes the PV, and the provisioner wipes
   its directory on the node.
   Tell the cases apart by what the cluster shows, never by a guess. Take
   the name of the PV from `spec.volumeName` of the PVC (step 1).
   - **A: the PV is there, and its node is up** (the data is broken):
     `kubectl get pv <volumeName>` shows the PV, and
     `kubectl get node <node of the PV>` shows `Ready`. The `pvcRef` form,
     into the volume that is there.
   - **B: the PV is gone, and the node is up:** `kubectl get pv <volumeName>`
     answers `NotFound`, and `kubectl -n agents-pilot get pvc agent-state`
     shows `Lost`. The populator form. The stop
     pull request (step 3) takes `pvc.yaml` out of the `kustomization.yaml`
     of the directory, so Flux deletes the PVC through git: the
     Kustomization `agents-pilot-agent` has `prune: true`, and the PVC has
     no annotation that turns pruning off (read on 2026-11-14: only the
     usual `kubernetes.io/pvc-protection` finalizer, which waits until no
     pod uses the volume). No hand delete: Flux would make the PVC again at
     once, with no `dataSourceRef`.
   - **C: the node is gone for good:** the PV is there, its node is
     `NotReady` or missing in `kubectl get nodes`, and the owner says that
     the node does not come back. As B, and the stop pull request also
     changes the `nodeSelector` of `deployment.yaml` to a node that is there.
     A node that is only down still holds the data newer than the snapshot,
     so for it, wait for the node.

   **Before any stop pull request that takes `pvc.yaml` out of
   `kustomization.yaml`, set each PV that `kubectl get pv` still shows for
   this claim to `Retain` (owner approval):
   `kubectl patch pv <volumeName> -p '{"spec":{"persistentVolumeReclaimPolicy":"Retain"}}'`.**
   Then the prune of the PVC cannot wipe the directory, also when a case
   was misread or a node comes back. A retained PV stays `Released`. Remove
   it only after the restored agent passes step 7 (owner approval): set it
   back to `Delete` with the same command, and the provisioner removes the
   PV and its directory; for a node that is gone, `kubectl delete pv
   <volumeName>` removes the object. This last part follows from how
   Kubernetes and the provisioner treat a reclaim policy, and is not tested
   on this cluster.
3. **Stop the agent and the snapshots.** Owner approval. One pull request
   sets `replicas: 0` in `pilot/agent/app/deployment.yaml`, and
   `suspend: true` in the SnapshotSchedule `agent-state-v2` of `backup.yaml`, so
   no new snapshot copies the broken volume. For B and C it also takes
   `./pvc.yaml` out of `kustomization.yaml`, and for C it changes the
   `nodeSelector`. After the merge, wait until
   `kubectl -n agents-pilot get pods -l app.kubernetes.io/name=agent` shows
   no pod, and for B and C until `kubectl -n agents-pilot get pvc` shows no
   `agent-state`. In C the PVC can stay `Terminating`: the old agent pod on
   the dead node stays `Terminating` while its Node object exists, and the
   `kubernetes.io/pvc-protection` finalizer holds the PVC for it. Then remove
   the dead node (`kubectl delete node <node>`, owner approval) or force the
   delete of the old pod
   (`kubectl -n agents-pilot delete pod <pod> --grace-period=0 --force`,
   owner approval). This follows from how Kubernetes treats a pod on a lost
   node, and is not tested on this cluster.
4. **Restore the snapshot.** Owner approval. A pull request adds a kopiur
   `Restore` to `pilot/agent/app/` (the form is in
   [`backups.md`](../operations/backups.md#a-pvc-kopiur)), with
   `source.snapshotRef.name` set to the snapshot of step 1,
   `credentialProjection.enabled: true`, and the `podSecurityContext` and
   `securityContext` of the mover in `backup.yaml` (uid 1000, the restricted
   level).
   - **A, the `pvcRef` form.** First a pull request adds the restore Job as
     `agent-restore-list` with `ARCHIVE=list`. If the archives read back,
     skip the Restore: step 5 uses the newest daily archive from before the
     fault, from that list. Else the next pull request removes the list Job
     and adds the Restore with `target.pvcRef.name: agent-state` and no
     `enableFileDeletion`. That option makes an exact mirror, and it deletes
     each file the snapshot does not have, the start archives made since the
     snapshot too. With no file deletion, `state/` comes out as a mix of the
     snapshot and the broken files. That does no harm: step 5 moves all of
     `state/` aside and puts the archive in its place.
   - **B and C, the populator form.** `target.populator: {}`, and in the same
     pull request `pvc.yaml` goes back into `kustomization.yaml` with
     `dataSourceRef: {apiGroup: kopiur.home-operations.com, kind: Restore, name: <the Restore>}`.
     The same pull request adds the restore Job as `agent-restore-list` with
     `ARCHIVE=list`: it is the first pod of the new volume, so its
     `nodeSelector` puts the volume on the node of the agent, and its list
     shows what the snapshot holds once the volume is filled.

   Wait for the phase `Completed` of the Restore
   (`kubectl -n agents-pilot get restores`). `KopiurRestoreFailed` fires on
   a failed one. Once it is `Completed`, the pull request of step 5 removes
   it: it does nothing more, and the volume stays, since kopiur gives a
   restore target no owner reference.

   #### A snapshot from before the move

   `kubectl -n agents-pilot get snapshots.kopiur.home-operations.com` can show
   the snapshots from before the move as `Discovered` objects (they came while
   `s3` allowed `agents-pilot` again for the delete of the old policy,
   [`agent-platform.md`](agent-platform.md#move-a-trust-domain-to-another-repository)).
   Their `status.snapshot` holds the identity and the snapshot ID to use below.

   The shared repository `s3` does not allow `agents-pilot` after the move, so the
   pull request of this step also adds `agents-pilot` back to
   `allowedNamespaces` in
   `kubernetes/apps/kopiur-system/kopiur/repository/clusterrepository.yaml`,
   and the Restore names the repository and the kopia identity of the old
   policy instead of `source.snapshotRef`. The identity is fixed by the
   `identityDefaults` of `s3` (host: the namespace; user: the namespace, a
   dash and the policy name) and the source path of the PVC, as the old
   Snapshot objects showed it:

   ```yaml
   spec:
     repository:
       kind: ClusterRepository
       name: s3
     source:
       identity:
         username: agents-pilot-agent-state
         hostname: agents-pilot
         sourcePath: /pvc/agent-state
         # One of the three:
         asOf: "2026-11-14T12:00:00Z"   # the newest snapshot at or before this time
         # offset: 0                    # 0 the newest, 1 the one before
         # snapshotID: <ID>             # from the list kept at the move
   ```

   `asOf` with a time from before the fault is the usual pick. A
   `snapshotID` comes from the list that the owner kept at the move
   (`kubectl -n agents-pilot get snapshots.kopiur.home-operations.com
   -o custom-columns=NAME:.metadata.name,PHASE:.status.phase,END:.status.timing.endTime,ID:.status.snapshot.kopiaSnapshotID`,
   run before the merge). For that restore the mover gets the session and
   the password of the shared repository, which reach every snapshot of the
   household apps. So the pull request of step 6 removes `agents-pilot` from
   that list again, and no snapshot schedule of the pilot names `s3`. Not
   tested.
5. **Restore the daily archive.** Owner approval. The snapshot copies the
   live files of a running pod, so its database can be torn; the daily
   archive in it is the consistent copy. A pull request removes the list
   Job and the Restore (if step 4 made one), and adds
   [the restore Job](#the-restore-job) as `agent-restore`, with
   the image of the release that made the archive. For A,
   `ARCHIVE=daily/openclaw-backup-<the newest day from before the fault>.tar.gz`,
   from the list. For B and C, the same name from the list after the fill,
   or `ARCHIVE=daily/newest`: the new volume holds the snapshot and nothing
   newer. Wait until `kubectl -n agents-pilot get job agent-restore` shows
   `1/1`, then read `restore result=ok` in Loki
   (`{namespace="agents-pilot", app="agent-restore"}`). The script was tested
   locally (above). After a refused archive, a retry is `agent-restore-2`.
   If the snapshot ran while a daily backup was in work, `daily/newest` can
   take a part-written archive: the Job then fails with no change, and the
   retry names the archive of the day before.
6. **Start the agent and the snapshots.** Owner approval. A pull request
   removes the Job, sets `replicas: 1`, and removes
   `suspend: true` from the SnapshotSchedule `agent-state-v2`. After a
   snapshot from before the move, it also removes `agents-pilot` from the
   `allowedNamespaces` of `s3` again. For B and C, keep `dataSourceRef` in `pvc.yaml`: the
   field cannot change on a PVC that exists, so a removal fails the apply.
   The `archive` init container makes an archive of the restored state, and
   `doctor` checks it.
7. **Check.** Read only: the pod is ready, the `sandbox-start` lines, an
   answer on the test channel (the owner), and the next
   `instruction-check result=` line. The restored state goes back to the
   time of the archive; the product says so in its warnings (approvals and
   the state of each channel go back too).
8. **Remove the old state.** Owner approval, later: the
   `state.before-restore-<time>` directory, by a Job in a pull request as
   above, with a name of its own.

### After a failed update

An update of the agent image moved the state to a new format, and the agent
does not run. The way back is the release before, with the state from before
the update. The first start archive with the name of the failed release holds
that state: the archive step ran before the `doctor` of the new release. The
newest archive is the wrong one: a later start made it from the changed
state. None of these steps is tested on the cluster.

1. **Find the archive.** Read only. In Loki,
   `{namespace="agents-pilot", app="agent"} |= "archive-state result=ok"`:
   each line names the release and the file
   (`release=<release> name=openclaw-state-<release>-<time>.tar.gz`). Take the
   first line with the failed release. Loki holds these lines only from
   2026-11-14, when the logs of the agent pod started to ship. With no line,
   use the name: the file name holds the release and the UTC time of the
   start, so the earliest name with the failed release is the one. List the
   names after step 2 with [the restore Job](#the-restore-job) as
   `agent-restore-list` and `ARCHIVE=list` (owner approval), in Loki under
   `app="agent-restore"`.
2. **Stop the agent and set the image back.** Owner approval. One pull
   request sets `replicas: 0` and reverts the image in `deployment.yaml` to
   the release before (a revert of the Renovate merge, with
   `replicas: 0` on top). Wait until no agent pod is there.
3. **Restore the archive.** Owner approval. A pull request removes the list
   Job, if there is one, and adds [the restore Job](#the-restore-job) as
   `agent-restore` with
   `ARCHIVE=start/openclaw-state-<failed release>-<time>.tar.gz`, and the
   image of the release before. A start archive has no release check. Wait
   until `kubectl -n agents-pilot get job agent-restore` shows `1/1`, then
   read `restore result=ok` in Loki. The script was tested locally (above).
4. **Start the agent.** Owner approval. A pull request removes the Job and
   sets `replicas: 1`. The start makes a new archive with the name of the
   release before.
5. **Check, and keep Renovate off that release.** Read only: as step 7
   above. The update comes back as a new Renovate pull request; hold it
   until the cause is known.
6. **Remove the old state.** As step 8 above.

## The infra agent

The infra agent ([The infra agent](agent-platform.md#the-infra-agent)) is
in git at zero replicas. These steps start it. Each merge is a pull request
with the go of the owner, and nothing is changed on the cluster by hand.

### Before the start

1. **The owner reads the rights of the App** of the code host (task 5.4)
   and says they are read only. Then the pull request of the code host
   server of infra merges. Check: the Kustomizations
   `agents-infra-github-token` and `agents-infra-github-mcp` are Ready, a
   run of the CronJob `github-token` in `agents-infra` passed, and the pod
   `github-mcp` is ready.
2. **The owner makes the bot of infra** in Telegram (task 5.6), and puts
   its token into `TELEGRAM_BOT_TOKEN` of
   `kubernetes/apps/ai/agents/infra/agent/app/secret.sops.yaml` with
   `sops edit`. Nobody else sees the value.

### The start

1. One pull request sets the Deployment `agent` to one replica and adds the
   backup policy of the state volume. The volume binds on
   `homelab-wsl-worker-2` with the first pod.
2. Check:
   - The init steps pass, and their logs show no value.
   - The pod is ready, and the bot answers a message of the owner.
   - A host read of the list runs with no prompt. A host write asks the
     owner on the bot of infra (the last case of SPK-08).
3. Then the infra tools leave the config of main, and the main agent goes
   to zero replicas (task 5.8). The routes `main-*` stay until the removal
   of `agents-main`.

### The move onto the share (effort 0017, phase 3)

1. Before the merge (task 5.4): the revert pull request of phase 3 (task
   5.2) is open and green, and the share is empty. Run
   `kubectl -n storage exec deploy/nfs-server -c nfs-server -- ls -A /agents-infra`.
   It prints nothing, or only `.tnwks-copy-in` with no files. This is
   narrower than what `copy-in` accepts, on purpose. Any other line
   stops the merge.
2. Before the merge, the owner runs
   `flux suspend kustomization agents-infra-agent -n flux-system`. The
   namespace label comes from the Kustomization `cluster-apps`, and
   `agents-infra-agent` (the Deployment) does not depend on it. If
   `sandbox-reset` made the new sandbox before the label is on, the new
   sandbox pod would miss the share, but the marker would still be written:
   the move would not run again, and the sandbox and the gateway would
   write two trees. In the suspend, a sandbox pod that is made again before
   the label is on comes back on its old local claim. One that is made
   after the label is on gets the empty share (the policy of
   `agents-admission`), and the old gateway, still in mode mirror,
   uploads the host workspace into it. After the resume, `copy-in` then
   stops with `share-not-empty`, and infra stays in Init: no data is
   lost, but the share must be emptied by hand. So keep that window short,
   and resume right after the checks of step 3. Only the owner suspends and
   resumes a Kustomization; an agent never does. A later pull request that
   adds `cluster-apps` to `dependsOn` of `infra/agent/ks.yaml` could
   replace this hand step, at the choice of the owner.
3. Merge the pull request. Then run
   `flux reconcile source git flux-system -n flux-system` and
   `flux reconcile kustomization cluster-apps -n flux-system --with-source`.
   Check: `kubectl get ns agents-infra --show-labels` shows
   `agents.home.arpa/workspace-share=true`, and
   `flux get kustomization agents-admission -n flux-system` is Ready (the
   label acts only through its policies). If not, stop here, with
   `agents-infra-agent` still suspended.
4. Right after step 3, run again
   `kubectl -n storage exec deploy/nfs-server -c nfs-server -- ls -A /agents-infra`.
   If it prints anything, stop, with `agents-infra-agent` still suspended:
   a sandbox pod got the share in the window of step 2, and the share is
   emptied by hand before the resume. If it prints nothing, run
   `flux resume kustomization agents-infra-agent -n flux-system` at once.
   This changes the Deployment `agent` (strategy Recreate). The new pod runs `copy-in` and `sandbox-reset`
   after `archive`, then the other init steps. Infra is down for about 5 to
   10 minutes.
5. Check:
   - `flux get kustomization agents-infra-agent -n flux-system` is Ready
     at the merge commit.
   - The log of `copy-in` ends with `result=ok`, and the log of
     `sandbox-reset` with `result=ok sandbox=oc-1xq4os1q6gv2p7xa`.
   - The new sandbox pod `default--oc-1xq4os1q6gv2p7xa` mounts the claim
     `workspace-share` at /sandbox.
   - The marker `.tnwks-workspace-moved` is in the root of the share. A
     later start of the pod logs `result=skipped reason=marker` for both.
6. A failed step leaves the pod in Init, and infra is down. The log names
   the reason (`no-mount`, `unreadable`, `share-not-empty`, `clash`,
   `sandbox-reset`). Fix the cause and delete the pod, or merge the revert
   pull request and run its hand steps. Never delete the marker: with it
   gone, `copy-in` stops on a share that is not empty.

The sandbox of infra is re-created only with `sandbox-reset.sh reset` (a
delete and a create in one run, OQ-032), in the start of its pod, while the
gateway container does not run. For coordinator, finance and health of the
household only the init container sandbox-guard does it ("The switch of the
household onto its shares"). The script refuses
a bare `delete` of each of the four today. Never run
`openclaw sandbox recreate`, and never delete the sandbox or its Sandbox
object alone: OpenClaw would then create a sandbox and seed it over the
share (R14 of the owner).

### Phase 4: the database of infra (effort 0017)

The PR of phase 4 (task 5.6 of the Execution Plan, owner ruling R17) moves
the stores of the families `state` and `agent` of infra from SQLite
to its database cluster `openclaw-infra-pg` (`../../db`). The merge rolls
the gateway pod.

1. Before the merge: the way back, the revert pull request with
   `port-back` (task 5.2), is open and green, and the backups of the
   cluster run (WS4).
2. The DSN is the env variable `OPENCLAW_DATABASE_DSN` from the key `uri` of
   the Secret `openclaw-infra-pg-app`, a required key, in each container of
   the pod that runs OpenClaw with the gateway key: `policy-check` (a patch
   in `infra/agent/app/kustomization.yaml`; the Component does not change),
   `archive`, `recover-lock`, `port`, `official-plugins`, `auth-keys`,
   `memory-index`, the gateway container and `backup`. Without the Secret
   the pod does not start. No other gateway and never the sandbox gets it.
   `policy-check` reads the port key `openclaw-port.json` (a second patch in
   the same file; R17 point 10 as amended at 17:30 UTC): with no family
   override its empty state directory `/tmp/state` stays on SQLite, so it
   makes no store in the database (the lab asserts no table). It keeps the
   DSN, which the SecretRef of the port key names.
3. The init step `port` (`shared/scripts/database-port.sh`) runs after
   `recover-lock` and before `doctor`. It skips when the marker
   `/home/node/data/.tnwks-database-ported` is there. Else it copies
   `openclaw-port.json` (the gateway config with the connection and no
   override) to `/tmp/port`, runs `openclaw doctor --fix` on the copy, and for
   each family runs `openclaw database port --family <family> --to postgres --dry-run`
   and then the port. After each family it adds the family to the progress
   mark `/home/node/data/.tnwks-database-port`, so a new start ports only the
   families that are not there. Then the `database` key of the copy must equal
   the one of `openclaw.json`, with the keys sorted. Last, it logs a
   `--to sqlite --dry-run` of each family and writes the marker. It keeps
   the progress mark, because `port-back` reads it.
4. Check at the first rollout:
   `kubectl -n agents-infra logs deployment/agent -c policy-check` ends with
   `policy-check result=ok`, and
   `kubectl -n agents-infra logs deployment/agent -c port` ends with
   `port: result=ok families=state,agent back=ok`. Then run the owner
   checks of task 5.7 (the body of the PR of phase 4).

`recover-lock` runs before `port`. Until the marker `.tnwks-database-ported`
exists it reads the port key `openclaw-port.json` (the connection, no family
override), and the gateway key after it. On the SQLite stores of before the
port, the product refuses the gateway key with `PostgreSQL Gateway recovery
requires its original anchor`, and `shared/scripts/recover-lock.sh` reads
that refusal as no lock. The first line of its log says which key it read:
`recover-lock config=port` or `recover-lock config=gateway`. The wrapper is on
infra only; a separate pull request makes the shared script fail on such a
refusal, for every gateway.

`port: result=warn families=state,agent back=failed` means a dry run of the
way back failed: the gateway runs on the database, but check the way back
before anything else. This warn and start is the decision of the owner of
2026-12-16, 09:35 UTC: the data is on the database already, so a failed step
would only keep the gateway down. `port: result=failed reason=<reason>` keeps the pod in
Init and writes no marker. The reasons: `doctor`, `dry-run-<family>`,
`port-<family>`, `config-differs`, `bad-progress`, `unreadable`, `config` and
`mark`. A failure before the first port changes no store. The way back is
the revert pull request of task 5.2: its `port-back` ports the families in
the progress mark back to SQLite.

A stop of the pod after the port of a family published but before its line
went into the progress mark makes the next start port that family again. The
product then refuses, and `port` stops with `reason=port-<family>` or
`reason=dry-run-<family>`. Then:

1. Read why: `kubectl -n agents-infra logs <pod> -c port`, and the run before
   it with `--previous`. Look for `family=<family> dry-run=ok` with no
   `family=<family> to=postgres result=ok` after it, and for the message of
   the product.
2. If the message says that the database already holds the family, its data
   moved and only its line is missing. Add the line from a debug container
   of the pod that mounts the volume `state` at `/home/node/data`
   (`kubectl debug` with `--custom`):
   `printf '<family>\n' >> /home/node/data/.tnwks-database-port`. The next
   start applies its override again and skips it.
3. In any other case, do not change the marks. Keep the pod in Init and take
   the way back (the revert pull request of task 5.2), which ports back only
   the families in the progress mark.

The message of the product for a family that is already on the database is
not verified yet.

### Phase 6: the database of household (effort 0017)

The PR of phase 6 (WS7 of the Execution Plan, owner ruling R17) moves the
stores of the families `state` and `agent` of the three household agents
(`coordinator`, `finance` and `health`) from SQLite to the database
cluster of household, `openclaw-household-pg` (`household/db`). It is phase 4
of infra, with the same shared script `database-port.sh`, the same two
config files and the same two marks; the merge rolls the gateway pod of
`agents-household` (never the sandbox gateway).

1. Before the merge: the way back, the pull request on the branch
   `agent/effort-0017-ws7-port-back` with `port-back`, is open and green,
   and the cluster archives its WAL and has a recent backup.
2. The DSN is `OPENCLAW_DATABASE_DSN` from the key `uri` of the Secret
   `openclaw-household-pg-app`, a required key, in `archive`, `recover-lock`,
   `port`, `official-plugins`, `auth-keys`, `memory-index`, the
   gateway container and `backup`.
3. Not on infra: `policy-check` gets no DSN (R17 point 10 names infra only).
   A patch in `household/agent/app/kustomization.yaml` points it at the port
   key `openclaw-port.json`, so its empty state directory `/tmp/state` stays
   on SQLite. `automations-sync`, which infra does not have, reads the port
   key with no DSN for the same reason.
4. The init step `port` runs after `recover-lock` and before `doctor`, as on
   infra, and `recover-lock` reads the port key until the marker
   `.tnwks-database-ported` is on agent-state. `archive` keeps the copy of the
   SQLite stores from before the port in `/home/node/data/archives/start`.
5. The daily backup checks the anchors with the marks of `port` for the
   three agents (`BACKUP_AGENTS`) and stages its scratch in
   `/home/node/data/archives/scratch`. It keeps the workspaces:
   `BACKUP_NO_WORKSPACE` comes with phase 7.

After the merge:

1. `flux get kustomization agents-household-agent -n flux-system` is Ready at
   the merge commit.
2. `kubectl -n agents-household rollout status deployment/agent --timeout=30m`.
3. `kubectl -n agents-household logs deployment/agent -c port` has
   `family=state back-dry-run=ok` and `family=agent back-dry-run=ok` and
   ends with `port: result=ok families=state,agent back=ok`, and
   `kubectl -n agents-household logs deployment/agent -c policy-check` ends
   with `policy-check result=ok`.
4. A chat message to each household agent gets an answer.

`back=failed` is a warning and the pod starts, as on infra. A
`result=failed` keeps the pod in Init; read the reasons and the steps for a
family that is already on the database in the section of phase 4, with
`agents-household` for `agents-infra`. The way back is the pull request on
`agent/effort-0017-ws7-port-back`.

### The anchors of the database in the daily backup (effort 0017)

On PostgreSQL the state of infra keeps one small SQLite file for each store,
its anchor: `state/openclaw.sqlite` and
`agents/infra/agent/openclaw-agent.sqlite` under `/home/node/data/state`
(8 KB each). Each names the schema of its store, and the product opens a
store only through its anchor. A database that comes back from its own
backup (a recovery of `openclaw-infra-pg`, as in the restore test below)
opens only with the anchors of its schemas. The restore test of task 5.8
passed with the live anchors (its ruling); a real restore takes them from
the daily archive, with the step below.

The daily archive holds them. The backup command of the product puts the
anchor of each store at its own path in the archive, and the export of the
store next to it (`<store>.postgres/` with `anchor.sqlite`, `database.sqlite`
and `manifest.json`; OpenClaw 2026.12.14,
`src/infra/backup-sqlite-snapshot.ts`). The two marks of the port
(`/home/node/data/.tnwks-database-ported` and `.tnwks-database-port`) sit
beside the state, outside the archive: the backup container keeps a copy of
them in `daily/openclaw-backup-<day>.marks.tar`, removed with its archive.
The nightly snapshot of the volume (SnapshotPolicy `agent-state`) holds
them all too, with the archives.

After each archive the backup container checks it (`PORTED` and
`PROGRESS` in its command, `anchor_check` of
`shared/scripts/daily-backup.sh`). A good day logs, in
`{namespace="agents-infra", app="agent"} |= "daily-backup"`:

```
daily-backup anchor=state/openclaw.sqlite bytes=8192 engine=postgres schema=openclaw_state_<id>
daily-backup anchor=agents/infra/agent/openclaw-agent.sqlite bytes=8192 engine=postgres schema=openclaw_agent_<id>
daily-backup anchors result=ok stores=2 ported=yes
daily-backup marks=.tnwks-database-ported,.tnwks-database-port file=openclaw-backup-<day>.marks.tar
daily-backup result=ok day=<day> bytes=<bytes>
```

The schemas are the ones of the live anchors (`--anchor-engine` below reads
one). The check needs the store of the state and the store of each agent of
`BACKUP_AGENTS` in the command (the agents of `openclaw.json`, whose stores
the backup command archives; a test pins the list). Another agent store on
the volume that is not in the archive (an agent that left the config) logs
`daily-backup anchor=<path> result=leftover`, and a store of another agent
in the archive logs its line with `extra=yes`; neither fails the check.

`daily-backup anchors result=failed reason=<reasons>` fails the day:
`daily-backup result=failed day=<day> reason=anchors kept=openclaw-backup-<day>.unchecked.tar.gz`,
exit 1, so the container starts again once and
[AgentDailyArchiveFailed](#agentdailyarchivefailed) fires. The archive stays
under that name: the restore steps below can read it, and the count of the
last 2 archives does not see it. The start that follows logs
`daily-backup result=skipped day=<day> reason=unchecked file=<file>` and does
not make the backup of that day again (its export of the database is as
large as the database). The next day runs again; the last 2 unchecked
archives stay. On disk: the archive of 2026-12-19 is 4.24 GB (0.65 GB
before the port), so 2 checked, 2 unchecked and 1 in progress are about
21 GB, against the 10Gi request of the claim `agent-state` (local-path does
not enforce it). To run the day again after a fix, move its unchecked archive
out of `daily/` and start the pod again (owner approval). A failed copy of
the marks is the same with `reason=marks`. The reasons:
`missing-<path>` (a store that the check needs is not in the archive),
`not-postgres-<path>` (with the marker there, a store in the archive is not
an anchor of PostgreSQL with a schema, so a restore would bring back a
SQLite store), `no-agents` and `bad-agent` (`BACKUP_AGENTS` is empty or not a
list of agent ids), `no-store`, `list`, `extract` and `no-state-dir`. Before the
marker (or after the way back) the check only finds each store in the list
of the archive (`in-archive=yes`, `ported=no`).

**Restore the anchors.** When the database came back from its backup and the
state has no anchors, or anchors of other schemas. Owner approval; the
gateway must not run while the files change: work while the pod is in Init,
or from a Job as [the restore Job](#the-restore-job) with the ConfigMap of
the scripts at `/scripts` while the Deployment is at 0 replicas.

1. Pick the archive: the newest `daily/openclaw-backup-<day>.tar.gz` from
   before the fault whose day logged `daily-backup anchors result=ok` with
   the schemas `openclaw_state_<id>` and `openclaw_agent_<id>` that the
   restored database has.
2. Take the anchors out, with the agent image, the volume `state` at
   `/home/node/data` and the scripts at `/scripts` (a debug container of the
   pod with `kubectl debug --custom`, as in step 2 of the port above):

   ```sh
   OPENCLAW_STATE_DIR=/home/node/data/state sh /scripts/daily-backup.sh --anchor-restore \
     /home/node/data/archives/daily/openclaw-backup-<day>.tar.gz /home/node/data/anchors-<time>
   ```

   It puts each store of the state in the archive into the new directory
   (`anchors-<time>/state/openclaw.sqlite`,
   `anchors-<time>/agents/infra/agent/openclaw-agent.sqlite`) and the marks of
   its `.marks.tar` into `anchors-<time>/marks/`, and never writes the state.
   Each `anchor-restore anchor=<path> bytes=<n> engine=postgres schema=<schema>`
   line must name a schema of the restored database; `anchor-restore
   result=ok dir=<dir>` ends it.
   `sh /scripts/daily-backup.sh --anchor-engine <file>` prints the engine
   and schema of one file, a live anchor too (it reads a copy).
3. Put them in place, each live file with its `-wal` and `-shm` moved aside
   first:

   ```sh
   S=/home/node/data/state; N=/home/node/data/anchors-<time>; T=<time>
   for f in state/openclaw.sqlite agents/infra/agent/openclaw-agent.sqlite; do
     for s in "" -wal -shm; do
       if [ -e "$S/$f$s" ]; then mv "$S/$f$s" "$S/$f$s.before-restore-$T"; fi
     done
     mkdir -p "$S/${f%/*}" && cp -p "$N/$f" "$S/$f"
   done
   ```

   Then each mark that is missing, from `$N/marks/` to `/home/node/data/`
   with `cp -p`. Without the marker `port` runs again at the next start.
4. Delete the pod (or set the replicas back). At the next start
   `recover-lock` and `doctor` open the restored database through the
   anchors; then check it as the restore test below does (memory status
   with the files of `memory_index_sources`).
5. Remove `anchors-<time>` and the `.before-restore-<time>` files once the
   gateway runs.

The whole archive is another path: `openclaw backup restore` always imports
the exports into new schemas and writes new anchors for them, and
`--postgres-connection-env` only replaces the connection of the archive
(`src/commands/backup-restore.ts:143-262`). It is not tested here.

**Tested:** the script tests (`observability/tests/test_agent_backup_anchors.py`)
and, in the lab of phase 4 (`test_infra_native_browser_port.py`, the ported lab
database), one day of the backup container with the real backup command,
its check, and step 2 out of that archive: the schemas of the anchors that
came out equal those of the live ones. **Not tested:** steps 3 and 4 on the
cluster.

### The restore test of the database (effort 0017, task 5.8)

The restore test is not on main: it ran, passed and was removed (the last run
below; to run it again, the steps at the end of this section). It lived in
`kubernetes/apps/ai/agents/infra/db/restore-test`, its tests in
`observability/tests/test_infra_database_restore_test.py`. It restores
the last base backup of `openclaw-infra-pg` and its WAL archive, to the end of
the archive, into a new cluster in `agents-infra`, `openclaw-infra-pg-restore`,
and the Job `openclaw-infra-pg-restore-check` checks it. The restore cluster
reads the archive (ObjectStore `openclaw-infra-pg`, serverName
`openclaw-infra-pg`) and writes nothing to the bucket: it has no plugins
section, no backup section and no ScheduledBackup. The test never touches the
live cluster, its Secret, its network policy, the gateway pod or its config,
and has no network path to the live cluster; the row counts are reported, not
compared.

**Last run: 2026-12-19, about 18:59Z, `restore-check result=ok`**, with the
files of 0acd1d9c (agent image 0.27.1, OpenClaw 2026.12.14):

```
restore-check private-dir path=... mode=700
restore-check product dir-modes tmp=700 data=700
restore-check product memory-index-exit=0 memory-status-exit=0
restore-check product status-flat-dropped=0
restore-check memory files=1156 chunks=16398 ... sources=memory index-sources-before=1155 index-sources=1156
restore-check result=ok
```

The runs before it failed with `memory-status`; the one of 2026-12-19 at about
18:05Z showed why: the product refused the open roots of the emptyDirs above
its state and temp directories (step 3 below), which 0acd1d9c fixed.

The Job runs four steps of `check/restore-check.sh`:

1. `anchors` copies the two anchors of the gateway, read only, from its claim
   `agent-state` (on the node of the gateway, where its local volume is): the
   SQLite files `state/openclaw.sqlite` and
   `agents/infra/agent/openclaw-agent.sqlite` under its state directory (the
   paths of OpenClaw 2026.12.13), nothing else. An anchor holds the identity
   of its store and the name of its schema on the database. The design says
   never to restore with the live anchors; the owner accepted this copy for
   the test: the identities have not changed since the port, so they match
   a restore to the end of the archive. A copy taken while the gateway
   writes its anchor can be torn, or behind its `-wal` (the step logs
   `live-wal-bytes`): the step then reads no identity, logs
   `result=no-identity`, and the verdict fails closed (`anchor-<family>`).
   The fix is to run the Job again: delete it, and Flux makes it again at
   the next reconcile of `agents-infra-db-restore-check`.
2. `report` lists each table of the stores on the restored cluster and its
   rows (`restore-check table ...` and `restore-check schema ...`), and the
   rows of `memory_index_sources` of the agent store before memory index
   (`restore-check memory index-sources-before=...`).
3. `product` runs `openclaw memory index --agent infra`, then `memory status
   --json`, with the env of the step `memory-index` of the gateway, on the
   copied anchors and the restored cluster, then lists the tables of each
   copied anchor (`restore-check anchor-tables ...`). It prints the last
   lines of the error output of memory status
   (`restore-check product status-err: ...`), the only place where the
   reason of a failed memory status is; the last lines of memory index when
   it fails (`index-err`); and the head of the JSON of memory status when it
   holds no entry for the agent (`status-json`). It drops whole each line
   that holds the value of `LITELLM_KEY_INFRA` or the password of the DSN
   (as written and URL-decoded), or that may hold another credential: an
   `sk-` key, a bearer or authorization header, an API key, or a password,
   token, secret, credential or key setting, quoted or not; of a config
   issue (`- <path>: <message>`) it keeps the path, `- <path>: (detail
   dropped)`. It always says how many (`status-err-dropped=N`, also 0), and
   drops the warning of the log directory of the product. Its
   `/home/node/data` and `/tmp` are subPath directories that the step
   `anchors` made 0700 (`PRIVATE_DIRS`; it logs `restore-check private-dir
   ...`, the product step `dir-modes`): the root of an emptyDir is 0777 with
   no sticky bit, and the product refuses such a directory above its temp
   root or the staging root of its SQLite snapshots
   (`$XDG_CACHE_HOME/openclaw`). memory status then fails with `Invalid
   config ... Directory "/home/node/data" is writable by group or others and
   has no sticky bit`, while memory index passes (the run of 2026-12-19).
4. `verdict` ends with `restore-check result=ok` or
   `restore-check result=failed reason=<reasons>`.

On the database, `memory status` names the anchor of the agent store as its
store (`Store: .../openclaw-agent.sqlite`), the same path as a store kept in
SQLite: the path tells neither. The verdict tells them apart in two ways.
First, each copied anchor must hold no table but its identity,
`openclaw_engine_anchor`, after memory index and memory status: a store kept
in SQLite has its tables in that file. Second, the files of memory status
must equal the rows of `memory_index_sources` of the sources that memory
status counts, in the schema of the copied anchor, read after memory index
(memory status counts that table: `manager-status-state.ts` of OpenClaw
2026.12.13).

| Reason | Meaning |
| --- | --- |
| `anchor-<family>` | the anchor is missing, a link, or has no PostgreSQL identity |
| `no-schema-<family>`, `no-tables-<family>` | the schema of the anchor, or its tables, is not on the restored cluster |
| `memory-index`, `memory-status` | the command failed or timed out |
| `anchor-refused` | the product refused an anchor |
| `new-namespace` | a schema appeared: the product made a new store |
| `indexed-none`, `index-error` | memory status shows no indexed file, or an error |
| `store-path` | memory status names another store than the copied anchor |
| `anchor-not-bare-<family>` | the copied anchor holds another table than its identity, or cannot be read |
| `index-not-on-database` | no row of the index in the schema of the anchor |
| `status-db-mismatch` | the files of memory status are not the rows of the index in the schema of the anchor |
| `sql` | a query on the restored cluster failed |

To run it again:

1. On a branch from main, put back the files of the last run and list the
   test again:
   `git checkout 0acd1d9c301090cccf92daea18d2b1d4963e41ba -- kubernetes/apps/ai/agents/infra/db/restore-test observability/tests/test_infra_database_restore_test.py`,
   add `- ./db/restore-test/ks.yaml` after `- ./db/ks.yaml` in
   `kubernetes/apps/ai/agents/infra/kustomization.yaml`, and run
   `python3 kubernetes/apps/flux-system/admission/classlist.py write`: it puts
   `agents-infra-db-restore-test` and `agents-infra-db-restore-check` back in
   `kubernetes/apps/flux-system/admission/app/policy.yaml` and in the
   generated lists of `kubernetes/clusters/wsl/apps.yaml`. Bring the pins up
   to the gateway of the day: the render tests compare the image of the
   steps `anchors` and `product`, the node selector and the env of the step
   `product` with the gateway, and the image of `report` and `verdict` with
   the image catalog of `openclaw-infra-pg`. Check the paths of the anchors
   and the refusals in `restore-check.sh` against the source of the OpenClaw
   version of the image.
2. Merge it. `agents-infra-db-restore-test` is Ready when the restored
   cluster runs as a primary; then `agents-infra-db-restore-check` makes the
   Job.
3. Read `kubectl -n agents-infra logs job/openclaw-infra-pg-restore-check -c verdict`;
   `-c report`, `-c product` and `-c anchors` hold the rest. The cluster
   deletes a finished pod within about a minute
   (`terminated-pod-gc-threshold=1`), so after that read Loki: the Vector
   agent of the cluster ships the log of each Job pod,
   `{app="openclaw-infra-pg-restore-check"} | json | kubernetes_container_name="verdict"`.
   The pod of the restored cluster ships too (`logs.home.arpa/ship` by
   `inheritedMetadata`):
   `{namespace="agents-infra"} | json | kubernetes_pod_name=~"openclaw-infra-pg-restore-[0-9]+"`.
   Its error lines can quote the text of a statement, with the data in it:
   the label goes with the restore cluster in the pull request that removes
   the test. To run the check again, delete the Job
   (`kubectl -n agents-infra delete job openclaw-infra-pg-restore-check`):
   Flux makes it again at the next reconcile of
   `agents-infra-db-restore-check`. When an edit changes the template of the
   Job, Flux replaces it by itself (`kustomize.toolkit.fluxcd.io/force:
   enabled`), and the new Job runs: while the test is listed, a Renovate
   bump of one of its images, an edit of `restore-check.sh`, or an edit of
   the config files of the gateway that it copies (`openclaw.json`,
   `policy.jsonc`, `sandbox-policy.yaml`) runs the check again.
4. A good run looks like the last run above: `private-dir ... mode=700` for
   both directories, `dir-modes tmp=700 data=700`,
   `memory-index-exit=0 memory-status-exit=0`, every `-dropped=` count 0, the
   files of memory status equal to `index-sources` (one more than
   `index-sources-before` or equal, after the notes of the day), and
   `restore-check result=ok`. A failure names its reasons (the table above).
5. Remove it again as after the last run: the line
   `./db/restore-test/ks.yaml`, the directory, the test file, and
   `classlist.py write`. `cluster-apps` prunes the two Kustomizations, and
   each prunes what it applied: the Cluster and the two policies, the Job and
   its two ConfigMaps. The operator owns what it made for the Cluster (its
   pod, its PVC, its Services, its PodDisruptionBudget, its ServiceAccount
   and its Secrets), so they go with it; the PVC is on `local-path`
   (`reclaimPolicy: Delete`), so its volume and its folder on the node go too.

### The way back

Set the Deployment back to zero replicas in git. The volume and its
backups stay. To take the whole agent out, remove `./agent/ks.yaml` from
`kubernetes/apps/ai/agents/infra/kustomization.yaml`: Flux then prunes the
Deployment, the volume, the Secret and the policies.

## The household agent

The household agent ([The household agent](agent-platform.md#the-household-agent))
is in git at zero replicas. Its sandbox gateway, fetch proxy, checks and
stub finance server run. These steps start it on the test bots. Each merge
is a pull request with the go of the owner, and nothing is changed on the
cluster by hand.

### Before the start

1. **The main agent runs no pod** (task 5.8), or the owner decided
   another order: the household pod and the main pod share the memory of
   worker 2. Read the working set of the node in Prometheus first.
2. **The checks of the household pass**: `kubectl -n agents-household get
   jobs` shows the last `platform-check-isolation`,
   `platform-check-mcp-gateway-probe` and `platform-check-probe` at `1/1`.
   In Loki, `{namespace="agents-household", app="platform-checks"}` has
   only `"ok": true` rows.
3. **The values of now are in `agent-secret`**: the gateway token, the
   model and MCP keys of the three agents, the coordinator's bot token (the
   test bot of the pilot), and the Telegram id and sign-in of adult1.
   The values check names a missing one (`key=<name>`) and stops the start.

### The start

1. One pull request sets the Deployment `agent` to one replica. The volume
   `agent-state` binds on `homelab-wsl-worker-2` with the first pod.
2. Check, each from the log of its step
   (`kubectl -n agents-household logs deploy/agent -c <step>`), with no
   value in any line:
   - `values-check` and `policy-check` pass;
   - `auth-keys result=done`;
   - `memory-index result=ok`;
   - in `automations-sync`, a pass of the sync and `session-check
     result=ok`.
3. The pod is ready, and the coordinator answers a message of adult1 on
   the test bot.
4. The working set of the pod at idle is within its memory request. Above
   it goes to the owner.
5. Then, one pull request each: the backup policy of the state volume
   (`agent/app/backup.yaml`, on the repository `agents-household`), after
   the volume is bound; the first heartbeat in Tempo, then
   `openclaw-agents-household` in `SERVICES` of the heartbeat check.

### The restore test

After the first nightly snapshot of the state is `Succeeded`, the template
`household/agent/restore-test/` runs once, in the form of step 5 of
[The exit check](#the-exit-check) of finance, with the owner's go:

```sh
kubectl -n agents-household get snapshots.kopiur.home-operations.com | grep '^agent-state-'
```

**The first change** lists `./agent/restore-test/ks.yaml` in
`household/kustomization.yaml`, with that name in place of
`agent-state-SET-ME` in `restore/restore.yaml`.
`test_household_restore_test.py` fails while the placeholder is listed.

**Pass.** `kubectl -n agents-household get job agent-restore-check` is
`1/1`, and in Loki, `{namespace="agents-household",
app="agent-restore-check"}` has `restore-check result=ok`. The lines hold
counts, sizes, times and the top-level names only. The check reads the
newest start archive (its checksum) and the newest daily archive (gzip),
and finds the directory of each agent of the household config
(`coordinator`, `finance`, `health`) under `state/agents/`
(`restore-check agent-directories=3`). A failure is
`restore-check result=failed reason=<list>`. A failed Job fires
`KubeJobFailed`; a failed or stuck Restore fires `KopiurRestoreFailed`.

**The cleanup** is two pull requests, as for finance: first the line out
of the list with no other edit, and when the Restore, the Job and the
scratch volume are gone, the name back to its placeholder.

### The way back

Set the Deployment back to zero replicas in git. The volume and its
backups stay. The stub finance server, its route and the checks stay too;
the key of `household-finance` goes back to the routes of finance only at
the move of finance.

## The move of the finance agent into the household

The finance agent leaves `agents-finance` and runs as the entry `finance`
of the household gateway, with its sessions, memory and vault (Design Doc
of effort 0007 in tnwks-coe, sections 4.2.4, 4.2.6 and 4.3.2). The method
is the one that SPK-06 of that effort tested: the rename of the agent id
runs on a copy of the finance state, in a gateway whose roster holds only
`finance`, and the renamed state crosses to `agents-household` through the
finance backup repository.

The cluster deletes the pod of a finished Job within seconds, so `kubectl logs`
of a Job below works only while it runs. After that read its log in Loki, as
in "The result of a Job or a Restore".

The parts are templates in git:
`kubernetes/apps/ai/agents/finance/move/` and
`kubernetes/apps/ai/agents/household/move/`. Each step lists its files in
one pull request, and step 13 takes them out. `test_finance_move.py` checks
the templates, and its lab runs the scripts of steps 2 to 11 on a
synthetic finance state with the agent image.

**Rules of the move.**

- Each change goes through a pull request and Flux. A "command" is a
  runbook command in a pod (`kubectl exec`), run by the owner or on his
  word. The count script runs from git on stdin, so no pod changes for it.
- The counts, the names that the scan prints and each result line go into
  the private run log of the move, never into a pull request, a commit, an
  issue or a comment. They are finance data (R6).
- The host gateway and its bots are not part of the move. No step stops or
  changes them.
- Each run pull request that lists a `ks.yaml` of the move also runs
  `python3 kubernetes/apps/flux-system/admission/classlist.py write`, so
  the admission policy knows the new Flux Kustomizations
  (`agents-finance-move`, `agents-household-move`,
  `agents-household-move-jobs`).
- Wait for Flux after a merge: no `flux reconcile`, no annotation.

**The time without the household agents.** Each step is its own pull
request: CI on its head takes about 13 minutes, so plan about 25 minutes
for each step with the merge and the Flux sync. From step 7 to step 9 the
household gateway is at zero replicas, so both adults lose the
coordinator, finance and health: three pull requests, the snapshot and the
restore test of the household state, the hand-over Job and the start of
the household pod with the index rebuild of finance, about 1 h 45 to
2 h 15. The old finance agent is off from step 3, so finance is away from
step 3 to step 13, about 5 to 6 hours. Step 1 runs before, while the
finance agent runs, about 1 hour. Start step 3 so that steps 7 to 9 fall
in the night (Pacific time), and tell the adults before step 7 that the
household is silent for about 2 hours.

**The coordinator while finance is away.** From step 3 to step 9 the
coordinator sends to `health` only (`agentToAgent.send: ["health"]`), so
it can not reach the test entry of finance on the stub. A send to finance
is a tool error, and the coordinator tells the adult that it could not
reach finance. Control 2 of `test_household_agent.py` allows that send
list only while the old finance agent is at zero and the finance entry
has the stub route. From step 7 to step 9 the household pod is at zero,
and its bot does not answer.

**Departures from section 4.3.2 of the Design Doc.**

- Step 2 is a command, not a Job: the count needs the gateway of the
  finance agent (the session and message counts come from its RPC), and a
  CLI of the product in another pod must not open a live state. The script
  comes from git on stdin, and each CLI call gets a scratch state.
- Step 8 is a Job from git, not a command, so its every write is reviewed
  and runs once (a second run refuses).
- Steps 3 and 7 take a fresh snapshot after the stop, with a second
  schedule of the state policy of the agent (`runOnCreate`), in place of
  the newest nightly snapshot.

### Before the move

1. **The scan (task 7.1).** One pull request lists
   `./move/ks.yaml` in `finance/kustomization.yaml` and
   `./scan-job.yaml` in `finance/move/app/kustomization.yaml`, with
   `classlist.py write` (the Flux Kustomization `agents-finance-move`). The Job
   mounts the volume of the finance agent read only, while the agent runs.
   Read:

   ```sh
   kubectl -n agents-finance logs job/move-scan
   ```

   Each `move-scan file=<path> kind=<script|note|other> words=<...>` line
   names a file of the workspace and the words it names (`firefly-proxy`,
   `8081`, `/api/v1`), never a line of it. Write the names into the run log
   only. Each `kind=script` file changes to read a file: an MCP read tool
   returns the data, the agent writes it into a workspace file, and the
   script reads that file (Design Doc, section 4.2.4). A script that needs
   more data than a tool result holds goes to the owner before the move. A
   `note` that names the read path is history: it stays. The next pull
   request takes the Job and the line out again, with `classlist.py
   write`.
2. **The dry run of the hand-over** ([below](#the-dry-run-of-the-hand-over)).
   It passes before step 1.
3. **The household is healthy.** Its pod is ready, its last
   `session-check result=ok` is less than one hour old, and its restore
   test passed ([The restore test](#the-restore-test)).
4. **The plan of the finance bot.** In the household config the
   Telegram account `finance` is off (`enabled: false`), and the two jobs
   of finance in `household/agent/config/automations.json` are
   `enabled: false`. They stay off until step 13. A job of an agent
   announces through the account of its agent binding when it names no
   account ("the remembered session account, then the agent's channel
   binding, then the channel's configured default account", OpenClaw
   docs, `automation/cron-jobs/delivery.md` at 2026.11.12). The binding of
   `finance` is the account `finance`, so a job that runs while that
   account is off can not deliver. The old finance agent and its bot are at
   zero from step 3, so at no time do two gateways poll the finance bot.
5. **The step 9 pull request is ready and green**, as a draft
   ([Step 9](#step-9-the-household-config-of-the-real-finance-agent)).
6. **The owner knows the evening**, and the adults know that the household
   agents stop for about 2 hours in the night.

### The dry run of the hand-over

It tests the grant, the Restore by identity into `agents-household`, the
claim on the node of the household volume, and the check Job, on the
newest nightly snapshot of the finance agent. It writes nothing in
`agents-finance`, and the household volume stays as it is.

1. **The grant.** One pull request adds `agents-household` to the
   `allowedNamespaces` of
   `kopiur-system/agents-finance-repository/app/clusterrepository.yaml`.
   Check: `kubectl get clusterrepository agents-finance` stays `Ready`.
2. **The Restore and the check.** One pull request lists
   `./move/ks.yaml` in `household/kustomization.yaml`, sets the identity in
   `household/move/restore/restore.yaml` to
   `username: agents-finance-agent-state` and `sourcePath: /pvc/agent-state`,
   lists `./check-job.yaml` in `household/move/jobs/kustomization.yaml`, and
   sets `AGENT` in it to `main` (the database of the old agent has the
   default id). Run `classlist.py write` for the two Flux Kustomizations.
   Before the merge, read `kubectl top nodes`: the
   `volume.kubernetes.io/selected-node` annotation of
   `household/move/restore/pvc.yaml` picks the node of the scratch claim, so
   set it to the worker that stays under its memory limit (the move itself
   uses `homelab-wsl-worker-2`, the node of the household volume). Check:

   ```sh
   kubectl -n agents-household get restore finance-move      # Completed
   kubectl -n agents-household get pvc finance-move -o jsonpath='{.spec.volumeName}'
   kubectl get pv <that volume> -o jsonpath='{.spec.nodeAffinity}'   # the node of the annotation
   kubectl -n agents-household logs job/move-check
   ```

   Pass: `move-check result=ok`, the volume on the node of the annotation,
   and the workspace and vault counts in the run log.
3. **The cleanup**, two pull requests: first the line `./move/ks.yaml` out
   of `household/kustomization.yaml` and `./check-job.yaml` out of the list
   of the jobs, with `classlist.py write` (Flux deletes the Restore, the
   claim, its volume and the Jobs); then the placeholders, `AGENT: SET-ME`
   and the node `homelab-wsl-worker-2` back. The grant stays for the
   move.

   Check: `kubectl -n agents-household get pvc` shows no `finance-move`.

### The steps

The numbers are those of section 4.3.2 of the Design Doc.

**Step 1: the restore tests.** The restore tests of the finance state
(`finance/agent/restore-test/`) and of the finance share
(`finance/vault-backup/restore-test/`) run on the newest snapshots of the
day, each in the two-change form of its own section. Both pass.

**Step 2: the count of the finance state.** A command in the agent
container of the finance pod (the env of the gateway and the state). The
script gives each CLI call a scratch state, so nothing of it lands in the
state of the gateway. The vault notes are those of the vault seed in the
volume, which the move copies; the finance share does not move (finance
reads it through `fin_vault` before and after):

```sh
kubectl -n agents-finance exec -i deploy/agent -c agent -- \
  sh -s -- main /home/node/data/state/workspace /home/node/data/vault \
  < kubernetes/apps/ai/agents/finance/move/scripts/count.sh
```

The lines go into the run log: `move-count agent=main sessions=<n>
messages=<n>`, one line for each kind of session key, the notes, the
personal files and the vault notes, and the hits of six fixed words. The
last line is `move-count result=ok`. The count runs on the live gateway,
so no adult uses finance from this step on.

Each CLI call of the count is read only, and runs up to three times, 10
seconds apart: a gateway that has just started can refuse a call for a
moment. A count that still fails ends with `move-count result=failed
reason=<kind> cause=<word>`, where the cause is one fixed word (`timeout`,
`unreachable`, `auth`, `owner`, `not-found`, `shape` or `other`), and prints
no line of a set as ok. Run it again once after 2 minutes. A second failure
stops the move at that step: the way back applies before step 12. The same
rule holds at steps 5 and 11. The first memory search indexes the corpus in
the scratch state of the count, so the first run of a step takes a few
minutes.

**Step 3: the finance agent stops.** One pull request sets `replicas: 0`
in `finance/agent/app/deployment.yaml`, sets the send list of the
coordinator in `household/agent/config/openclaw.json` to `["health"]` (the
household restarts once), and lists `./move/ks.yaml` in
`finance/kustomization.yaml` with `./state-now.yaml` in
`finance/move/app/kustomization.yaml` (one snapshot of the state after the
stop). Check: no finance agent pod, and

```sh
kubectl -n agents-finance get snapshots.kopiur.home-operations.com \
  -o custom-columns=NAME:.metadata.name,PHASE:.status.phase,END:.status.timing.endTime | tail -3
```

shows a `Succeeded` snapshot that ended after the stop. Write its name and
time into the run log.

**Step 4: the copy.** One pull request lists `./pvc.yaml` and
`./copy-job.yaml`. Check: `kubectl -n agents-finance logs job/move-copy`
is `move-copy result=ok files=<n> bytes=<n> vault-notes=<n|none>`. The
volume of the finance agent stays as it is: the Job mounts it read only.

**Step 5: the rename.** One pull request takes `./copy-job.yaml` out and
lists `./rename.yaml`. Its doctor step renames the sessions of the default
id to `finance`, and its db-snapshot step takes the snapshot of the agent
database. Check:

```sh
kubectl -n agents-finance logs deploy/move-rename -c doctor | grep -ci 'migrated legacy main session'
kubectl -n agents-finance exec deploy/move-rename -c gateway -- sh -c \
  'OPENCLAW_GATEWAY_TOKEN=$(cat /tmp/gw/token) node /app/openclaw.mjs agents list --json'
```

One rename line for each session, and `finance` alone with no
`admissionRefusal`. Then the count, with the hits off (the index is stale
until the household rebuilds it, and the pod has no network):

```sh
kubectl -n agents-finance exec -i deploy/move-rename -c gateway -- sh -c \
  'OPENCLAW_GATEWAY_TOKEN=$(cat /tmp/gw/token) MOVE_COUNT_HITS=skip sh -s -- finance /home/node/data/state/workspace /home/node/data/vault' \
  < kubernetes/apps/ai/agents/finance/move/scripts/count.sh
```

Each line but the agent id and the hits equals step 2. The
snapshot of the agent database is a step of the pod, after the doctor step
and before the gateway (`finance/move/scripts/db-snapshot.sh`): `backup
sqlite create` and `verify`, staged in a Memory emptyDir and copied to
`move-snapshot/` of the scratch volume, once. Check:

```sh
kubectl -n agents-finance logs deploy/move-rename -c db-snapshot
```

Pass: `move-db-snapshot result=ok snapshots=1 files=<n>` (after a restart
of the pod, `state=done-before`).

**Step 6: the snapshot and the Restore.** One pull request takes
`./rename.yaml` out and lists `./snapshot.yaml` (with `./pvc.yaml`). When
its snapshot is `Succeeded`,
one pull request lists `./move/ks.yaml` in `household/kustomization.yaml`,
with the identity `username: agents-finance-agent-state-move` and
`sourcePath: /pvc/agent-state-move`, and `./check-job.yaml` with
`AGENT: finance`. Check: the Restore `Completed`, the claim on
`homelab-wsl-worker-2`, and `move-check result=ok` with
`move-snapshots=1`.

**Step 7: the household stops.** Both adults lose the household agents
from here. One pull request sets `replicas: 0` in
`household/agent/app/deployment.yaml` and lists `./state-now.yaml` in
`household/move/restore/kustomization.yaml`. When its snapshot is
`Succeeded`, the restore test of the household state runs on it
([The restore test](#the-restore-test)). Pass: `restore-check
result=ok`. Write the name of the snapshot into the run log: it is the
way back. The cleanup of that restore test comes after step 13.

**The storage check, before steps 7 and 8, and at step 10.** OpenClaw 2026.11.13
rolls a turn or a write back when its storage worker drops for a moment
("The database connection was lost"). Count those lines, never read them.
The logs of the household agent container are not in Loki, so its half of
the check runs on the live pod, before the pull request of step 7:

```sh
kubectl -n agents-household logs deploy/agent -c agent --since=6h | grep -c "database connection was lost"
```

The finance half runs before step 8, in Loki over the hours since step 3
(the pods of steps 3 and 5 are gone by then):

```logql
sum(count_over_time({namespace="agents-finance"} |= "database connection was lost" [6h]))
```

At step 10, count in the household pod:

```sh
kubectl -n agents-household logs deploy/agent -c agent --since=1h | grep -c "database connection was lost"
```

Zero: go on. More than zero: wait 5 minutes, count again, and go on only
when no new line came; otherwise stop and take the way back.

**Step 8: the hand-over.** One pull request lists `./handover-job.yaml` in
`household/move/jobs/kustomization.yaml`. Check:

```sh
kubectl -n agents-household logs job/move-handover
```

Pass: `handover result=ok workspace-files=<n> vault-notes=<n|none>
aside=move-aside-<time>`. The Job verifies the database snapshot and
restores it under `state/agents/finance/agent/`, copies the workspace to
`state/workspace-finance/` and the old seed of the vault to
`vault-finance/`, and adds the answer shape of the household
(`household/move/finance-answer-shape.md`) to the end of `AGENTS.md` of the
workspace, once. Then it moves the parts of the test entry to
`move-aside-<time>/`, outside the state, and the new parts in. A failure
before the renames leaves the volume as it was, and a second run refuses
(`reason=done-before`).

The answer shape is the one rule that the move adds to the instructions of
finance: the approval plugin of the household replaces each reply to the
coordinator that is not one JSON object with `answer`, `kind` and
`sources`. Nothing else of the instructions changes.

#### Step 9: the household config of the real finance agent

One pull request, ready before the evening, merged at this step:

- `household/agent/config/openclaw.json`: `fin_firefly` points at the route
  `finance` (`/finance/mcp`) in place of `household-finance-stub`; a new
  server entry `fin_vault` at the route `finance-vault` with
  `MCP_KEY_FINANCE`, with the tool filters of the finance config; the
  entry `finance` gets `memory.search.extraPaths` for
  `/home/node/data/vault-finance` (the vault seed of step 8); the send list of the
  coordinator is `["finance", "health"]` again; the Telegram account
  `finance` stays `enabled: false`.
- `kubernetes/apps/ai/mcp-gateway/app/config/config.yaml`: the hash of the
  key of the client `household-finance` on the routes `finance` and
  `finance-vault` (the shared services; through the lead).
- `household/agent/app/deployment.yaml`: the values check finds the key
  hash on the route `finance-vault`. The household pod mounts no NFS share
  (the owner's choice of 2026-12-01): finance reads its share through
  `fin_vault` only.
- `replicas: 1` in `household/agent/app/deployment.yaml`.

Check: the pod is ready; `values-check`, `policy-check` and `auth-keys
result=done` pass; `memory-index result=ok`; and

```sh
kubectl -n agents-household exec deploy/agent -c agent -- node /app/openclaw.mjs agents list --json
```

shows `coordinator`, `finance` and `health`, with no `admissionRefusal`.

**Step 10: the jobs and the index.** The sync container makes the two jobs
of finance from `automations.json`, off
(`automations-sync key=weekday-check agent=finance result=ok state=off`,
the same for `weekly-review`). The heartbeat (OQ-032): the household has
one heartbeat job, of its system agent; the old job "Proactive check
(main)" of finance was a global item and does not move. Read
`automations list --all --json` in the sync container: no job of
`finance` other than the two of git. The memory index of finance was
rebuilt by the `memory-index` step at the start of step 9. Then the
storage check (above step 8).

**Step 11: the counts and the finance side checks.** First the count, before
any test turn:

```sh
kubectl -n agents-household exec -i deploy/agent -c agent -- \
  sh -s -- finance /home/node/data/state/workspace-finance /home/node/data/vault-finance \
  < kubernetes/apps/ai/agents/finance/move/scripts/count.sh
```

Each line but the agent id and the hits equals step 2. The hits of a word
may be lower than at step 2, never higher: the old agent also searched the
finance share, which the memory search of the household does not cover
(Known limits, below). A kind of session key that
step 2 did not have (such as the Home of finance, which the sync makes)
is the one allowed difference: its sessions are new, with no message of
the old agent. Then the finance side checks of the Design Doc, section
4.1.3: the session check (`session-check result=ok` in the sync log), the
policy check of the pod start, and the plugin cases of controls 5 and 9
on the real finance entry (a write in an adult's direct chat in the web
app asks with `allow-once` and `deny` only; a write that the coordinator
asks for is refused; an outward send of the coordinator after a finance
answer asks). The diff of the two counts and each check result go to the
owner with the request for step 12.

**Step 12: the owner's go**, the point of no return. His words go into the
run log.

**Step 13: the finance bot and the cleanup.** One pull request sets the
account `finance` to `enabled: true` and both jobs of finance to
`enabled: true`, and takes `openclaw-agents-finance` out of `SERVICES` of
the heartbeat check (the old pod sends no heartbeat). `SERVICES` is then
empty until the household and infra have a heartbeat run in Tempo, and the
check logs `heartbeat-check result=ok services=0`. Check: the bot
answers adult1, `automations show <id>` of each job shows the account
`finance`, and `AgentChannelFailing` stays quiet. Then the cleanup, one
pull request each, in this order:

1. `./move/ks.yaml` out of `household/kustomization.yaml` (Flux deletes the
   Restore, the claim and the Jobs), and out of `finance/kustomization.yaml`
   (Flux deletes the scratch volume, the snapshot policy of the move and the
   two schedules; kopiur keeps their snapshots). The same pull request takes the
   skip of the three Flux Kustomizations of the move (`MOVE`) out of
   `observability/tests/test_ai_inventory.py`: it holds only while the
   parts of the move are listed.
2. When `kubectl -n agents-household get restores,pvc` shows no part of
   the move, `agents-household` out of the `allowedNamespaces` of the
   finance repository, and the templates back to their placeholders.
3. The restore test of the household state of step 7, out of its list and
   back to its placeholder.
4. The stub finance server of the test entry: `./finance-stub/ks.yaml` out
   of `household/kustomization.yaml` with its directory, the route
   `household-finance-stub` out of the config of the MCP gateway (the
   gateway pod starts again), its egress rule out of the policy of the
   gateway, and its row out of the inventory.

The folder `move-aside-<time>/` of the household volume holds the test
entry; it goes with the restore test of step 14, once that passes.

**Step 14: the first turn.** An adult writes to finance on its bot, in
their direct chat. Pass: an answer with no error. Then the restore test of
the household state on the next nightly snapshot.

### The way back before step 12

1. Revert the pull request of step 9 (the household config of the test
   entry, the household at zero).
2. Restore the household snapshot of step 7 into the household volume, by
   [Restore the state of an agent](#restore-the-state-of-an-agent), with
   the household at zero. That also drops the restored finance state.
3. Revert the pull request of step 3, so that the finance agent and its bot
   start again on their volume. Steps 4 to 11 never wrote that volume.

The turns in the household from step 9 to step 12 are lost: they are the
checks of step 11. The finance bot is off in the household until step 13,
so no adult used finance there.

### The exit path after step 12

A gateway with one agent under the id `finance` (SPK-06, condition 2),
from a filtered copy: `backup sqlite create --agent finance` in the
household, the folder `workspace-finance` and the folder `vault-finance`.
Never a whole archive of the household, which holds all three agents. The
finance pod, its volume and its backups stay at zero replicas for the exit
window of 30 days after step 14; the old database there still has the
default id, so the exit path starts from the household copy, not from it.

### Known limits after the move

- **The memory search of finance covers its share** since the switch of effort
  0017: the share is its workspace, and the root entry of its corpus is
  `**/*.md`. The seed at `/home/node/data/vault-finance` is not in the corpus
  any more. The household pod mounts the three shares, so it no longer starts
  while the NFS server is away.

## The cutover of the finance agent

The finance agent moves from the host to `agents-finance`. Five merges and
four steps of the owner on the host, each with a check and a stop point. The
files are in `kubernetes/apps/ai/agents/finance/agent/app/`, and each merge
adds or removes lines in its `kustomization.yaml` (its comment has the same
order). The rules of this page hold: each merge is a pull request with the
go of the owner, and nothing is changed on the cluster by hand.

Three facts set the order:

- **One bot polls from one place.** Telegram gives the updates of a bot to
  one poller. Two gateways with the same token fight (`409 Conflict`), and
  each loses messages. So the host stops the finance bot before the pod
  starts. A message sent between the two waits at Telegram, up to 24 hours,
  and the pod gets it when it starts.
- **The volume binds on the node of its first pod** (local-path waits for
  the first consumer). The agent runs on `homelab-wsl-worker-2`. A backup
  mover that came first would make the volume on any worker. So the inbox
  (`state-inbox.yaml`, with the node of the agent) comes before the policy.
- **The copy holds the finance agent only, with no credential** (R6). A
  backup archive of the product holds each agent of the host and its
  credentials, so the owner makes the copy by hand, from the files of the
  finance agent.

### The order of the merges

| Step | The change | What the merge applies | The check | The way back |
| --- | --- | --- | --- | --- |
| 1 | List `pvc.yaml` and `state-inbox.yaml` | The volume `agent-state` and the inbox pod, on the node of the agent. No product code, no secret, no network | `kubectl -n agents-finance get pvc agent-state` is `Bound`; `kubectl get pv <its volume> -o jsonpath='{.spec.nodeAffinity}'` names `homelab-wsl-worker-2`; `kubectl -n agents-finance logs deploy/agent-state-inbox` is `state-inbox result=ready` | Take the inbox out. The volume stays: it has `kustomize.toolkit.fluxcd.io/prune: disabled` |
| 2 | List `backup.yaml` | The snapshot policy and schedule to the repository `agents-finance`. The first snapshot runs at once, of the empty volume | `kubectl -n agents-finance get snapshots.kopiur.home-operations.com`: one `Succeeded`. No `KopiurSnapshotFailed` | None needed: the policy stays with the volume |
| 3 | The owner puts the values in `secret.sops.yaml`, in the key list of the model gateway and the hash of the finance key in the config of the MCP gateway ([Before the cutover](#before-the-cutover)) | The key `agents-finance` at the model gateway, and the hash of the client `finance` at the MCP gateway. The Secret file is not listed yet, so nothing in `agents-finance` | `kubectl -n ai logs deploy/litellm -c ensure-keys` has `agents-finance: created` (or `updated`) `(models: agents-finance, agents-finance-embeddings)`; `kubectl -n ai get deploy mcp-gateway` is ready after its roll | Revert. The key stays at the model gateway until it is removed in the admin UI |
| Host | The owner stops the finance bot on the host, makes the copy and the seed of the vault, and puts both archives in the volume ([The copy of the state](#the-copy-of-the-state)) | Nothing in git | The checksum and the counts of the copy | Turn the bot on again on the host |
| 4 | Out `state-inbox.yaml`; in `restore-job.yaml` (with `ARCHIVE` and `VAULT` set), `secret.sops.yaml`, `secret-search.sops.yaml` and `deployment.yaml` (still `replicas: 0`) | The Job checks each member of the two archives, then puts the copy in place as `state/` and the vault in `vault/`. The two Secrets and the Deployment at zero: no pod | `kubectl -n agents-finance get job agent-restore` is `1/1`; in Loki, `{namespace="agents-finance", app="agent-restore"}` has `restore result=ok archive=start/<name> files=<n> vault-notes=<m>`, with the two counts of the owner. A refused archive is `restore result=failed reason=<kind>` (for example `member-type archive=state kinds=link` or `too-large archive=vault`), and a failed unpack is `reason=unpack` or `reason=vault-unpack`: fix the copy on the host and run again as `agent-restore-2`; the volume is as it was | Revert step 4, then turn the bot on again on the host. The copy stays in `archives/start/` |
| 5 | Out `restore-job.yaml`; `replicas: 1` in `deployment.yaml` | The agent pod starts and polls the bot | [The cutover](#the-cutover) | [The way back](#the-way-back) |

After step 5: the restore test of the state (the template
`finance/agent/restore-test/`, with the first nightly snapshot that holds
the state), and `openclaw-agents-finance` in `SERVICES` of
`agents/monitoring/app/heartbeat-check.yaml` after its first heartbeat in
Tempo, so the check never fails on a heartbeat that has not come yet.

Between the steps no alert fires: the Deployment at zero has no pod that is
not ready (with replicas 1 and a value that is still `pending`, the
`values-check` step stops the start with `values-check result=failed
key=<name> reason=placeholder`, and AgentPlatformWorkloadNotReady fires
after 10 minutes), the inbox is ready when it runs, the restore Job ends with exit 0
(a failed Job is `KubeJobFailed`, and that is a real fault), and the alerts
of the backup container and of the heartbeat need a pod or a service in
`SERVICES` first.

### Before the cutover

The values are the owner's (R4), and none of them goes through an agent or a
session. Each goes in with `sops <file>` in place of `pending` (the file has
five placeholders now), in a pull request. The Secret is not applied until
step 4, so a merge of the values starts nothing.

| Key of `agent-secret` | The value |
| --- | --- |
| `OPENCLAW_GATEWAY_TOKEN` | A new random value: `openssl rand -hex 32` |
| `LITELLM_API_KEY` | A new key: `sk-agents-finance-` and `openssl rand -hex 24`. The same value goes in `kubernetes/apps/ai/litellm/app/secret-key-agents-finance.sops.yaml`, data key `key`. That file is in git, so it gets the new value. `DECLARED` in `ensure_keys.py` holds the models of the alias `agents-finance`: `["agents-finance", "agents-finance-embeddings"]` ([litellm.md](litellm.md#keys-of-the-agent-platform)) |
| `TELEGRAM_BOT_TOKEN` | The token of the finance bot, the one the host uses now |
| `TELEGRAM_ALLOW_FROM` | The numeric Telegram user id of the owner, as on the host |
| `MCP_GATEWAY_KEY` | A new random value: `openssl rand -hex 32`. Its hash goes in the config of the MCP gateway, for the client `finance`, in the same pull request ([mcp-gateway.md](mcp-gateway.md#the-steps-of-the-owner)); the `values-check` step of the pod stops the start with `reason=hash` when the two differ |

Then the token of the finance app for its proxy, if it is not in yet:
[agent-platform.md](agent-platform.md#the-steps-of-the-owner-for-the-finance-app),
step 1. The check of each value prints only `ok` or `not ok` (`not ok` for
the placeholder):

```bash
F=kubernetes/apps/ai/agents/finance/agent/app/secret.sops.yaml
for k in OPENCLAW_GATEWAY_TOKEN LITELLM_API_KEY TELEGRAM_BOT_TOKEN TELEGRAM_ALLOW_FROM MCP_GATEWAY_KEY; do
  printf '%s ' "$k"
  bin/sops -d --extract "[\"stringData\"][\"$k\"]" "$F" \
    | awk '{ v = v $0 } END { print (length(v) > 0 && v != "pending") ? "ok" : "not ok" }'
done
```

Before step 5 the owner also decides the open points that the plan lists
for this step: the model path of finance records (the raw terms page and
the settings of the plan, D65), and the risk of web search, write access to
the finance app and finance data in one session
([agent-platform.md](agent-platform.md#the-finance-app)).

### The inventory of a move

Before the copy, list what the agent has on the host, and for each item
where it goes on the platform:

- the workspace: the instruction files, the memory, the skills and the
  scripts (the copy, below);
- the vault or another folder the agent reads (the seed, below);
- the channel account and its token, and each other credential (new values
  in the Secrets, never a copy);
- the MCP servers and the tools of the config (the config in git);
- **the scheduled jobs of the product**: they live in the state database of
  the host gateway, not in a file of the workspace, so the copy does not
  hold them. List them with `openclaw cron list --all --json` (the
  schedule, the zone, the session, the delivery and the message of each),
  turn them off on the host at step 1 of [The cutover](#the-cutover), and
  declare them in git
  ([agent-platform.md](agent-platform.md), "Scheduled jobs"). The finance
  move missed them at first.

### The copy of the state

The owner, on the host, after the finance bot is off (step 1 of
[The cutover](#the-cutover)), so nothing writes the files during the copy.
The copy holds the **workspace of the finance agent only** (the owner's
decision of 2026-11-17): its instruction
files (`AGENTS.md`, `SOUL.md`, `USER.md`, `IDENTITY.md`, `TOOLS.md`), its
memory (`MEMORY.md`, `memory/`), its skills and its scripts. The pod makes
the rest at its first start.

Left out, each on purpose:

- The other agents of the host: their directories under `agents/`, their
  workspaces, their sessions and memory.
- Each credential: `credentials/`, `.env`, `secrets.json`, the shared
  database `state/openclaw.sqlite` (it holds the shared auth profiles), and
  the token file of the finance app that the scripts read today.
- The database of the finance agent, `agents/<id>/agent/openclaw-agent.sqlite`.
  It holds the chat history, and also the auth profiles of that agent, so a
  credential of the host. The chat history stays on the host. What the agent
  must keep is in its memory files.
- `openclaw.json`: the config of the pod is in git.
- The memory index: the `memory-index` step of the pod builds it again,
  with the embeddings of finance.
- `.git` of the workspace, and logs.
- What the real run of 2026-11-17 left out too: backup files (`*.bak`,
  `*.orig`, `*~`), caches (`__pycache__/`, `.cache/`, `node_modules/`), and
  zone marker files (`*:Zone.Identifier`, which Windows writes next to a
  downloaded file).

The copy holds no database of the product, so it needs no release match:
the host stays on its release for the copy.

The steps, in one shell on the host. `<id>` is the id of the finance agent
on the host, `V` the folder of the finance vault:

```bash
# 1. The workspace of the finance agent.
openclaw agents list --json      # the "workspace" of the agent <id>
WS=<that path>
STAGE=$(mktemp -d)
mkdir -m 0700 "$STAGE/state" "$STAGE/state/workspace"
tar -C "$WS" --exclude=./.git --exclude='*.bak' --exclude='*.orig' --exclude='*~' \
  --exclude=__pycache__ --exclude=.cache --exclude=node_modules --exclude='*:Zone.Identifier' \
  -cf - . | tar -C "$STAGE/state/workspace" -xf -
```

2. **Change the files in the copy, not on the host.** The first check of
   the instruction files on the pod lists the files as they come in
   (`instruction-check result=first`), so a change made here never fires
   `AgentInstructionFileChanged`.
   - **The scripts.** Each script that calls the finance app: the base URL
     becomes `http://firefly-proxy.agents-finance.svc.cluster.local:8081`,
     the read port of the proxy (the paths stay `/api/v1/...`). Take out
     the read of the token file and the `Authorization` header: the proxy
     sets the token. A script only reads; the read port refuses each write.
   - **The instruction files** (`AGENTS.md`, `TOOLS.md`, a skill). Each line
     that names the address of the app or the token file changes to:
     - read data in a script through the read port above, with `python3`;
     - keep each script in a file of the workspace and run it as one
       command alone, `python3 <file>.py`: no `cd <dir> &&` before it, no
       `;` after it, no `sh -c`, and no pipe into `python3`. The exec tool
       refuses those forms ("complex interpreter invocation detected"; see
       "How a script runs" in [agent-platform.md](agent-platform.md));
     - make each create or update with the `firefly__` tools, never with a
       script;
     - never delete (the MCP gateway, the tools and the proxy refuse it);
     - read and test rules (`firefly__get_rule*`, `firefly__test_rule*`),
       and never write one (the owner's decision: rule writes stay
       refused): propose a new or changed rule in the chat, and the owner
       adds it in the app (a rule can delete a transaction);
     - update a split transaction with `firefly__update_transaction` and the
       `transaction_journal_id` of each split (an update that leaves out a
       split deletes it).
   - Then **no file that steers the agent** names the old address or the
     token file: the scripts, the instruction files and the skills, and
     the operative lines of the memory file (a rule or a step it follows).
     A line of history in the memory file or a daily memory file (what was
     done, on a date) can keep the old name: add a note that it is
     history, for example "(before the move to the platform)". The rule
     was "no file names them", and the real run showed that history lines
     name them too. Each command lists the files that still name them;
     read each one:

     ```bash
     grep -rIl '<the old address of the app>' "$STAGE/state"
     grep -rIl '<the name of the token file>' "$STAGE/state"
     ```

```bash
# 3. No secret, no link out of the copy.
betterleaks dir --redact --no-banner "$STAGE/state"   # no finding (see below)
find "$STAGE/state" -type l                           # prints nothing
find "$STAGE/state" \( -name '.env' -o -name '*.sqlite*' -o -iname '*token*' -o -iname '*credential*' \)   # prints nothing

# The scan reports each finding, redacted, and exits 1. Read each one: a
# real secret goes out of the copy or is changed; a value that only looks
# like one (an example, a hash) can stay. Run it again until the findings
# left are the ones you read.

# 4. The archive, in the form of a start archive (the restore Job reads it).
release=$(openclaw --version | grep -oE '[0-9]{4}\.[0-9]+\.[0-9]+' | head -n 1)
name=openclaw-state-$release-$(date -u +%Y%m%dT%H%M%SZ).tar.gz
tar -czf "$STAGE/$name" -C "$STAGE/state" .
(cd "$STAGE" && sha256sum "$name" > "$name.sha256")
find "$STAGE/state/workspace" -type f | wc -l       # the count of the copy: write it down

# 5. Into the volume, through the inbox (step 1 of the merges).
tar -C "$STAGE" -cf - "$name" "$name.sha256" \
  | kubectl -n agents-finance exec -i deploy/agent-state-inbox -- tar -C /home/node/data/archives/start -xf -
kubectl -n agents-finance exec deploy/agent-state-inbox -- \
  sh -c "cd /home/node/data/archives/start && sha256sum -c $name.sha256"   # <name>: OK

# 6. The seed of the vault. The notes can hold a secret (a password or a
#    key written in a note): read each finding, and take the note out or
#    change it in the vault folder first. The agent reads each note.
betterleaks dir --redact --no-banner "$V"
vault=vault-$(date -u +%Y%m%dT%H%M%SZ).tar
tar -C "$V" --exclude=.obsidian --exclude=.trash --exclude=.git -cf "$STAGE/$vault" .
tar -tf "$STAGE/$vault" | grep -c '\.md$'       # the count of notes: write it down
tar -C "$STAGE" -cf - "$vault" \
  | kubectl -n agents-finance exec -i deploy/agent-state-inbox -- tar -C /home/node/data/archives/seed -xf -
```

The restore Job of step 4 checks each member of both archives before it
writes a file: only plain files and directories, no link, no device, no
absolute path, no `..`, no setuid or setgid bit, at most 20000 members and
2 GiB in all for each archive, and in the copy of the state, nothing outside
`./workspace/`. So a link or a stray file that the checks on the host
missed stops the Job, with the kind of the member in its line and never its
name. Then it unpacks both archives into `restore-<time>/` and puts them in
place only when both are out; a failed unpack removes that directory, so
the volume is as it was.

7. Give the names of the two archives (not their content) to the pull
   request of step 4, as the values of `ARCHIVE` (`start/<name>`) and
   `VAULT` (`<vault>`) in `restore-job.yaml`.
8. After the exit check, remove `$STAGE` on the host. It is a copy of the
   workspace, and the host keeps the original.

### The cutover

Each step has a stop point: at a failed check, stop and take
[The way back](#the-way-back) from that step.

1. **The host stops the finance agent.** The owner, on the host: turn off
   the Telegram account of the finance bot in the config of the host
   gateway (`channels.telegram.accounts.<account>.enabled` to `false`), and
   turn off the scheduled jobs of the finance agent (`openclaw cron list
   --all`, then `openclaw cron disable <id>` for each). At the release of
   the host the gateway applies the account change live, with no restart
   (the real run of 2026-11-17). Check: `openclaw channels status --probe`
   shows the finance account not running, and a message to the finance bot
   gets no answer. Start the host gateway again only if the channel state
   still shows the account as running: the other agents of the host stop
   for that restart. From here the finance agent is off until step 4.
2. **The copy** ([The copy of the state](#the-copy-of-the-state)). Check:
   the checksum is `OK`, and the two counts are written down.
3. **Merge step 4.** Checks: as in the table. Stop point: the restore Job
   fails. It refuses before it writes, so the volume is as it was.
4. **Merge step 5.** Checks, read only:
   - `kubectl -n agents-finance get pods -l app.kubernetes.io/name=agent`:
     `3/3` and `Running`, no restart.
   - In Loki, `{namespace="agents-finance", app="agent"}`:
     `archive-state result=ok`, `official-plugins id=brave ... result=installed`,
     `memory-index result=ok`, and `sandbox-start` with no `result=failed`.
   - No `409 Conflict` of Telegram: the host does not poll any more.
5. **The first message.** The owner writes to the finance bot: a question
   that the memory answers (for example: what do you know about how we
   work). The answer comes from the pod, and it knows the memory of the
   host.

### The exit check

The exit check of phase 5, as the plan asks: the restore test passes, the
check between domains passes, and one chat turn, one tool call and a read
of the vault work. The lead reads; the owner makes the turns.

**Steps.**

1. **One tool call.** The owner asks for the summary of this month. The
   session calls `firefly__get_summary`. The MCP gateway logs the call
   with its client: `kubectl -n ai logs deploy/mcp-gateway | grep '"client":"finance"'`
   shows `"gen_ai.tool.name":"get_summary"` and `"http.status":200`. The
   proxy logs it too:
   `kubectl -n agents-finance logs deploy/firefly-proxy | grep 'firefly-proxy port=8080'`
   shows `refused=0` and `status=200`.
2. **A read of the vault.** The owner asks for a fact that only a note of
   the vault holds. The answer names it.
3. **The scheduled checks** of `agents-finance`, on their next runs:
   `platform-check-isolation` (04:17), `platform-check-probe` (04:47),
   `platform-check-firefly-probe` (05:17), `platform-check-firefly-dns`
   (05:27) and `platform-check-mcp-gateway-probe` (05:37, with no
   `skipped` line) pass: `kubectl -n agents-finance get jobs`.
4. **The backups.** The first nightly snapshot with the state is
   `Succeeded`, and the daily archive of the backup container is in the log
   (`daily-backup result=ok`) with `instruction-check result=first`.
5. **The restore test**, with that snapshot (the template
   `finance/agent/restore-test/`, owner's go): the check Job, at the path of
   the agent pod, passes (`restore-check result=ok`). Three counts, each
   in its own way:
   - `vault-notes` **equals** the `vault-notes` of the restore Job of step
     4 (no tool of the agent writes the vault). The reader compares them:
     the count is not in git.
   - `workspace-files` and `copy-files`: the files of the workspace now,
     and the plain files of the copy of the cutover. The agent adds files,
     so the first is most often higher. `copy-files-missing` counts the
     files of the copy that are not in the workspace any more (no name):
     the agent may delete a file it no longer needs, so it is a count to
     read, not a failure. A high count is a finding.
   - `bytes` is **close to** the size that the snapshot records:
     `kubectl -n agents-finance get snapshots.kopiur.home-operations.com <name> -o jsonpath='{.status.stats.sizeBytes}'`.
     The snapshot records the total logical size, and `bytes` is the sum
     of the plain files, so the two can differ. A difference is a finding
     to read, not a failed check.

   A failed check Job fires `KubeJobFailed` (`agents-finance`,
   `agent-restore-check`); a failed or stuck Restore fires
   `KopiurRestoreFailed`. The cleanup is two pull requests. The first
   takes `./agent/restore-test/ks.yaml` out of the list again, with no
   other edit; Flux then removes the Restore, the check Job and the
   scratch volume. Check: `kubectl -n agents-finance get restore,job,pvc`
   shows no `agent-state-restore-test` and no `agent-restore-check`. The
   second sets the name of the snapshot back to its placeholder. Not both
   in one: Flux applies the placeholder to the Restore of the child
   Kustomization while the parent prunes it, and the deletion then waits
   for the health check of the child (60 minutes), with the copy on the
   scratch volume until then.
6. **The heartbeat.** The first heartbeat of `openclaw-agents-finance` is
   in Tempo; then the pull request that adds it to `SERVICES`.

**Pass.** Each step above passed, and no alert of `agents-finance` fired
from step 1 of the merges to here, but the ones named in a step.

**Record in the evidence:** the pull request and the head of each step, the
names of the archive, the Job, the snapshot and the restore test, the log
lines above, and the two counts.

**Cleanup.**

- The cleanup pull request of the restore test.
- On the host, after the way back is closed (the owner decides when; the
  daily archives of the pod go back 7 days): take the finance agent out of
  the host config, delete the token of the finance bot and the token file
  of the app from the host, and revoke that old token of the app in the app
  (the proxy has its own). Then the host holds no credential of finance.

### The way back

The way back takes out only what must go: the agent and the inbox. The
volume, its backup policy, its snapshots and the copy in `archives/start/`
stay; they hold no credential of the host. Flux never prunes the volume
(`kustomize.toolkit.fluxcd.io/prune: disabled` on `pvc.yaml`). To remove it
for real, one pull request takes the annotation out, and the next one takes
the file and `backup.yaml` out: Flux then deletes the claim, and the reclaim
policy wipes the volume on the node. The snapshots stay in the repository of
finance until their retention ends.

- **Before step 5:** a pull request takes out the files of step 4 (the
  restore Job, the two Secrets, the Deployment) and the inbox, if it is
  still in. Then turn the finance bot on again on the host. Nothing of the
  host changed.
- **After step 5:** a pull request sets `replicas: 0`; the pod stops and
  stops the polling. The scheduled jobs then do not run, but they stay on
  in the state of the agent; turn them off first
  ([Turn off the scheduled jobs](#turn-off-the-scheduled-jobs)) if the pod
  may start again. Then turn the bot on again on the host, with the state
  of the day of the cutover. The memory written on the platform since then
  is not on the host. To keep it, copy the workspace out before the pull
  request, read only:

  ```bash
  kubectl -n agents-finance exec deploy/agent -c backup -- \
    tar -C /home/node/data/state/workspace -cf - . > finance-workspace-back.tar
  ```

  and merge by hand the files the owner wants (the scripts there use the
  read port, so keep the scripts of the host).

### Who does what, in order

| # | Step | Who | Blocks |
| --- | --- | --- | --- |
| 1 | The MCP gateway merged and ready ([mcp-gateway.md](mcp-gateway.md)) | Lead writes, owner merges | Step 3 |
| 2 | Merges 1 and 2 (volume, inbox, backup policy) and their checks | Lead | Step 4 |
| 3 | The values of `agent-secret` (with `MCP_GATEWAY_KEY` and its hash at the MCP gateway) and the LiteLLM key file of the alias, and the token of the finance app | Owner (R4) | Step 4 |
| 4 | The model path of finance records (D65), and the risk of web search, writes and finance data in one session | Owner (gate) | Step 5 |
| 5 | The go of the cutover, for a time with no other change | Owner (gate) | The host steps |
| 6 | The host: the finance bot off, the copy of the workspace, the vault | Owner (host) | Step 4 |
| 7 | The pull requests of steps 4 and 5 (the name of the archive from the owner), and their checks | Lead writes, owner merges | The exit check |
| 8 | The first message, the tool call and the vault read | Owner | The exit check |
| 9 | The checks, the backups, the restore test, the heartbeat entry | Lead (the restore test with the owner's go) | The exit check |
| 10 | The host cleanup, after the way back closes | Owner (host) | None |

## The switch of the household onto its shares (effort 0017)

The switch pull request moves the coordinator, finance and health in one step
to mode remote of OpenShell. After it the workspace of each agent is its share
(agent-platform.md, "The household shares"). `openclaw sandbox recreate` is
forbidden for each of the three, always: OpenClaw then makes the sandbox itself
and seeds it over the share. Only the start of the pod makes a sandbox again.

**Before the merge.** Each of these must hold:

1. The scripts pull request (3361) and the storage pull request (3360) are
   merged and rolled out, and the household gateway started once after that:
   its `sandbox-guard` logged `result=ok mode=mirror`. With no record of that
   start, `copy-in` stops with `no-mirror-record-and-not-done`.
2. The log of the Job `household-share-check-2` has no `step=clash` and a
   whole result for each agent: its last line is
   `household-share-check result=complete`. Read it for `git_at_root=yes` too
   (next paragraph).

   `kubectl logs` works only while the Job runs: the cluster deletes its pod
   within seconds after the end. So run the Job again and follow it (owner
   approval, as the first command deletes the ended Job; Flux makes it again
   with the same name, and it writes nothing):

   ```sh
   kubectl -n agents-household delete job household-share-check-2 --ignore-not-found
   flux reconcile ks agents-household-share-check &
   until kubectl -n agents-household logs -f job/household-share-check-2 > share-check.log; do :; done
   tail -n 1 share-check.log
   ```

   Errors come until the pod runs. When they go on after
   `kubectl -n agents-household get job household-share-check-2` shows that the
   Job ended, stop the loop with Ctrl-C and begin again. The file names household files:
   keep it out of git and of a chat, and delete it after the switch. By its
   config the log agent of the cluster also ships this log to Loki, where the
   owner can look for `{namespace="agents-household", app="household-share-check"}`.
   That was not checked.
3. The restore test of the notes passed. Before the switch it covers notes
   only, and the share of health is empty.
4. Four fresh snapshots of the same day, all succeeded: one of each of the three
   shares, and one of the volume `agent-state` of the household gateway. That
   volume holds the old workspaces, their `.git` and the files that the scripts
   keep, and its last nightly snapshot can be almost a day old. On the day of the
   switch the infra agent opens the pull request that makes them: the one commit
   of the branch `agent/effort-0017-pre-switch-snapshots-4`, on a new branch from
   main. The owner merges it. The check:

   ```sh
   kubectl -n agents-household get snapshots.kopiur.home-operations.com agent-state-pre-switch-1 workspace-coordinator-pre-switch-1 workspace-finance-pre-switch-1 workspace-health-pre-switch-1 -o custom-columns=NAME:.metadata.name,PHASE:.status.phase,PINNED:.status.pinned,END:.status.timing.endTime,ID:.status.snapshot.kopiaSnapshotID,BYTES:.status.stats.sizeBytes
   ```

   It must show four lines, each with `Succeeded`, `true`, an end time (UTC) of
   that day and an ID. If one failed, describe that snapshot. A second run needs
   new names, for example with `-2` at the end: in its pull request, and in this
   check too. The snapshot
   of `agent-state` is read while the gateway runs, so its files are not all
   from one moment. The archives on that volume are the consistent copy of the
   databases.

**The history in a `.git` is not moved.** The `.git` in the root of an old
workspace is not copied. It stays in the old place,
`/home/node/data/state/workspace-<agent>/.git` on the state volume. After the
switch that folder is the only live copy of the history, as the daily backup of
the gateway then leaves out the workspaces, and the snapshots are of the shares.
So nobody deletes an old workspace folder before the owner has saved that
history or has given it up. The way back leaves out a `.git` that was made in the
root of a share: it stays on the share.

**What the start does.** `copy-in` checks all three agents, then copies.
`sandbox-guard` makes each sandbox again on its share and proves it. Then the
gateway starts. The good lines:

```sh
kubectl -n agents-household logs deploy/agent -c copy-in
kubectl -n agents-household logs deploy/agent -c sandbox-guard
```

```text
share-move: in-place agent=<agent> result=ok new=<n> replaced=<n>
sandbox-guard result=ok mode=remote proved=3
```

**How long it takes.** The gateway is down for all of this time. `copy-in` has no
limit of its own. The guard has 40 minutes for all three agents. One wait for a
sandbox to get Ready takes 4 minutes from the first answer of the sandbox
gateway, and up to 5 with the last look at it. An
agent can have two of them, before and after its one reset. A stop that needs a
person waits 10 minutes on top of the 40, so one try can take 50 minutes, and
longer with the keep file. After a stop the kubelet runs the guard again, with
the same times.

**What looks like a failure and is not.** The alert
`AgentPlatformWorkloadNotReady` fires when the pod is not ready for 10 minutes,
and the Deployment says `ProgressDeadlineExceeded` after 600 seconds. Neither
stops the start or takes anything back. Only the logs of the two steps say
whether it goes on.

**After the start:**

1. Restore one snapshot of each share into a scratch folder and compare it.
2. The infra agent makes the pull request of the way back at once (below).
3. Each agent gets a first message, as its own files can still name the old
   tools:

   ```text
   Your workspace has moved to a share, and your notes are now in it, in its
   root. Read and write them with your normal file tools, and find them with
   your memory search. The vault tools (coord_vault and fin_vault) and their
   paths are gone. Look for those names in your own files, for example in
   AGENTS.md and in memory/, and correct each place to the path in your
   workspace. Do not move, rename or delete a note for this. Then tell me what
   you changed, and which note you could not find.
   ```

   Health had no vault tools. It gets the same message, and will find nothing
   to correct.

**Never delete a running gateway pod by hand.** The new pod starts at once, and
its guard works on the sandboxes while the old gateway can still run, for up to
345 seconds. Do not scale to zero either: git says `replicas: 1`, so Flux puts it
back at its next run. That is at most 30 minutes away, and comes at once after a
merge to main, so it can come while the old pod still stops. The safe restart is
this one:

```sh
kubectl -n agents-household rollout restart deployment/agent --field-manager=flux-client-side-apply
kubectl -n agents-household get pods -w
```

The strategy of the Deployment is `Recreate`, so it waits until the old pod is
gone before it makes the new one. **Never leave out the field manager.** Without
it Flux removes the annotation of the restart at its next run. All three agents
then restart a second time, and when that run comes while the old pod still
stops, the new pod can start beside the old gateway. No agent suspends a
Kustomization for this. After a stop of `copy-in`,
`copy-back` or the guard no gateway runs, and the kubelet runs the step again by
itself: nothing has to be deleted.

**Compare before each way back and before each plain revert.** Both delete the
sandboxes. A file that is in a sandbox and not on the share is then lost. So
run this for each of the three first; it changes nothing:

```sh
kubectl -n agents-household exec deploy/agent -c backup -- \
  sh /scripts/sandbox-guard.sh compare finance=oc-5acepqz0eukpja2x
```

The other two are `coordinator=oc-1mby7fbturlgxujj` and
`health=oc-25avgnm0dieobjqf`. `result=same` (exit 0): go on. `result=differs`
(exit 3): run it once more, as an agent at work changes files; when it still
differs, save the files first (next section). Exit 1 is no answer: do not go
on. When the gateway is down, run it in `-c sandbox-guard`, as below. After a
start that failed at the share proof this step is not optional: the guard of
mode mirror deletes the sandboxes with no question.

**The way back.** Right after the switch merges, the infra agent makes the pull
request of the way back with the commands below. It stays a draft with green
checks, and is merged only when the owner asks for it by name. So in trouble
there is one pull request to merge, after the compare. The commands are for the
case that it is not there or does not fit any more.

Never merge the branch `agent/effort-0017-household-switch-back` itself: that
conflicts, and leaves mode remote on in the files that do not conflict. The way
back is the difference between the last commit of the switch and that branch,
on a new branch from main. Nobody deletes that branch before the vault servers
are retired (WS10). In a full clone, with both blocks in the same shell:

```sh
switch= back=
git fetch origin main && git fetch origin refs/pull/3367/head && switch=$(git rev-parse FETCH_HEAD)
git fetch origin agent/effort-0017-household-switch-back && back=$(git rev-parse FETCH_HEAD)
echo "switch $switch, way back $back"
```

The two hashes must be the ones in the text of pull request 3367. Then:

```sh
(
  set -eu
  cd "$(git rev-parse --show-toplevel)"
  git diff --cached --quiet || { echo 'STOP: there are staged changes'; exit 1; }
  [ -n "${switch:-}" ] && [ -n "${back:-}" ] || { echo 'STOP: a fetch above failed, or the first block did not run in this shell'; exit 1; }
  git merge-base --is-ancestor "$switch" "$back" || { echo 'STOP: the way back branch does not have the last commit of the switch'; exit 1; }
  git switch --no-track -c "agent/household-way-back-$(date -u +%Y%m%d-%H%M)" origin/main
  git diff --binary "$switch" "$back" > /tmp/household-way-back.patch
  git apply --index --3way /tmp/household-way-back.patch
  git commit -m 'feat(agents): the way back of the household switch'
  git push origin HEAD
)
```

Keep the brackets: with them nothing runs after a step that failed. At `STOP`
nothing was changed, and the line names the cause:

- **Staged changes.** They would go into the pull request. Commit them on a
  branch of their own or unstage them, then run the block again.
- **A fetch failed.** Read its error, and run the first block again.
- **The way back branch does not have the last commit of the switch.** It must
  first take it in: ask the infra agent. Never go around this check. The
  difference would hold the reverse of newer changes of main, and `git apply`
  would put the household back on an older image with no error.

When `git apply` names a conflict, main has changed the same lines since. Then
stop and ask the infra agent.

After the merge the start does this:

1. `sandbox-guard` in mode mirror deletes the three sandboxes, waits until each
   is gone, and logs
   `sandbox-guard result=ok mode=mirror other-image-sandboxes=0`.
2. `copy-back` copies the workspace files from the shares to the old
   workspaces. The notes stay on the shares. Each file that it replaces is kept
   in a new folder under `/home/node/data/state/.tnwks-replaced/`. New files
   that are not proved to be workspace files stay on the share, and their names
   are in `/home/node/data/.tnwks-share-move/<agent>/left`.
3. The gateway starts. If one step fails, it does not start.

Then the coordinator and finance each get this message, as copy-back also
brings the files that they corrected after the switch:

```text
Your workspace is on the state volume again, and the notes are not in it any
more. Read and write them with your vault tools, which are there again
(coord_vault or fin_vault). Your own files, for example AGENTS.md and memory/,
can still say that the notes are in your workspace. Look for those places and
correct them. Do not copy notes into your workspace. Then tell me what you
changed.
```

Health has no vault tools. It gets only the news that its workspace is on the
state volume again, and that its new files can still be on the share (the list
`left` of step 2).

**A plain revert** of the switch is safe for the shares too: the guard of mode
mirror is from the storage pull request and stays. But it copies nothing back,
so each agent starts with its workspace from before the switch. The later work
is on the shares.

**The way back after a plain revert** can still bring the later work. It takes
the files of the share, and keeps and names each newer file that it replaces.
The commands above do not fit then, and the parked pull request does not either.
One new pull request first takes the revert back and then applies the
difference. Both must land in one merge, else the switch itself runs in
between. Do the first block above, then this one, with the hash of the revert on
main in place of `REVERT_COMMIT`:

```sh
(
  set -eu
  cd "$(git rev-parse --show-toplevel)"
  git diff --cached --quiet || { echo 'STOP: there are staged changes'; exit 1; }
  [ -n "${switch:-}" ] && [ -n "${back:-}" ] || { echo 'STOP: a fetch above failed, or the first block did not run in this shell'; exit 1; }
  git merge-base --is-ancestor "$switch" "$back" || { echo 'STOP: the way back branch does not have the last commit of the switch'; exit 1; }
  revert=REVERT_COMMIT
  git switch --no-track -c "agent/household-way-back-after-revert-$(date -u +%Y%m%d-%H%M)" origin/main
  git revert --no-edit "$revert"
  git diff --binary "$switch" "$back" > /tmp/household-way-back.patch
  git apply --index --3way /tmp/household-way-back.patch
  git commit -m 'feat(agents): the way back of the household switch after its revert'
  git push origin HEAD
)
```

The rules for `STOP` and for a conflict are the same as above.

Never revert the storage pull request in the same merge.

**A second switch** after a way back or a plain revert is no special case.
Copied paths are no clash. A file that changed in the old workspace since the
last copy goes to the share, and the one that it replaces is kept under
`.tnwks-replaced`. A file that did not change leaves the share alone.

### copy-in stopped the start

The gateway does not run and the three sandboxes are as they were. A stop in
the check of `copy-in` wrote nothing. A stop in the copy itself is safe to run
again. The kubelet runs the step again by itself, within 5 minutes, so nobody
deletes the pod. To change a path, use the pod of "Work on a volume while the
gateway is down".

Never remove a note. A bad name is **renamed**. Only a pipe, a socket or a
device may be removed.

| Reason | What it means | What to do |
| --- | --- | --- |
| `clash` | The same path is on both sides, and it is no path of an earlier copy. The line `clash share=<kind> workspace=<kind> PATH` names it | Rename the path in the **old workspace**, file or folder. Rename nothing on the share: the path there can be a note, and after a rename there the copy can leave out a file that did not change, with no word in the log |
| `name-with-a-newline-or-backslash` | The line `refused on the share` or `refused on the workspace` names it. On a share it can be a note | Rename it, on the side that the line names |
| `special-file` | A pipe, socket or device, in the same kind of line | Look at what it is, then remove it |
| `reserved-name` | A path in the root of the old workspace begins with `.tnwks-` or `.openshell-initialized` | Rename it |
| `folder-at-a-reserved-name` | A folder has a name that the scripts write. The line has its path | Look at what is in it, then rename the folder |
| `no-folder-at-a-reserved-name` | A file or a link is in the place of a folder of the scripts. The line has its path | Look at what it is, then rename it |
| `no-mirror-record-and-not-done` | The guard of mode mirror never ran, or not after the last way back | Is the storage pull request rolled out? If not, revert the switch, let the gateway start once, and merge the switch again. If it is, use "The way back": its guard writes the record again. `copy-back` then skips each agent whose copy never ended, so a person copies the newer files of that agent from the share |
| `way-back-not-finished` | The last way back stopped halfway | It must end first: make the pull request of "The way back" again, with its commands, and merge it |
| `no-mount` | The share of the agent is not mounted, or it is another export | The NFS server (`nfs-server` in `storage`), the claim and the volume of the agent |
| `unreadable`, `unreadable-share`, `not-writable` | The share can not be read or written | The same, then the link check `workspace-link-check-<agent>` |
| `unreadable-workspace` | The old workspace is not there, is a link, or has a file that can not be read | Look at the folder and its modes on the volume `agent-state` |
| `unreadable-list`, `list` | A list in `/home/node/data/.tnwks-share-move/<agent>/` can not be read or written | The volume `agent-state`: is it full? Never delete a list: it says what is a note |
| `no-space` | The share has too little space for the files | Make the volume of the share larger, by a pull request |
| `no-space-for-the-kept-files`, `keep` | The volume `agent-state` has too little space for the files that are kept, or can not be written | Free space there, the old archives first. These must stay: the old workspaces, `.tnwks-replaced`, `.tnwks-share-move`, and each archive with a `.keep` file next to it |
| `copy-differs` | A copied file is not the same as its source | Wait for the next try. If it stays, the NFS server |
| `copy` | A file could not be written on the share | The NFS server, the space and the modes of the share |
| `link-in-the-way` | A folder on the share became a link after the check | Find out who made it, then rename the link |

### copy-back stopped the way back

Nothing on the shares is changed: `copy-back` mounts them read only. The three
sandboxes are already deleted at this point, and their files are on the shares.
The gateway does not run. The kubelet runs the step again by itself, and a run
that stopped halfway goes on where it was. The rules for a path are the same as
for `copy-in`: rename, never remove a note.

| Reason | What it means | What to do |
| --- | --- | --- |
| `no-mirror-record` | The guard of mode mirror did not write its record | The log of `sandbox-guard`, before this step |
| `no-mount` | The share is not mounted, or it is another export | The NFS server (`nfs-server` in `storage`), the claim `workspace-share-<agent>-ro` and its volume |
| `unreadable-share` | A file on the share can not be read | The same, then the modes of the file |
| `unreadable-workspace` | The old workspace is not there, is a link, or has a file that can not be read | Look at the folder and its modes on the volume `agent-state` |
| `unreadable-list`, `list` | A list in `/home/node/data/.tnwks-share-move/<agent>/` can not be read or written | The volume `agent-state`: is it full? Never delete a list |
| `no-space` | The volume `agent-state` has too little space for the files | Free space there, the old archives first. These must stay: the old workspaces, `.tnwks-replaced`, `.tnwks-share-move`, and each archive with a `.keep` file next to it |
| `name-with-a-newline` | The line `refused on the share` or `refused on the workspace` names it | Rename it, on the side that the line names |
| `special-file` | A pipe, socket or device, in the same kind of line | Look at what it is, then remove it |
| `folder-at-a-reserved-name` | A folder has a name that the scripts write. The line has its path | Look at what is in it, then rename the folder |
| `no-folder-at-a-reserved-name` | A file or a link is in the place of a folder of the scripts. The line has its path | Look at what it is, then rename it |
| `copy-differs` | A copied file is not the same as its source | Wait for the next try. If it stays, the NFS server |
| `copy`, `keep` | A file could not be written, or not be moved to the kept folder | The space and the modes on the volume `agent-state` |
| `link-in-the-way` | A folder of the old workspace became a link after the check | Find out who made it, then rename the link |

Two lines are no stop: `result=skipped reason=done`, the way back of this agent
ended before, and `result=skipped reason=the-move-never-ended`, there is
nothing to bring back.

### Work on a volume while the gateway is down

While the pod is in Init no container has the volumes open for a person. This
pod mounts one claim at `/files`. For the old workspaces: the claim
`agent-state`, user and group 1000, and the path
`/files/state/workspace-<agent>`. For a share: the claim
`workspace-share-<agent>`, and user and group 10001. Delete the pod after the
work.

```sh
kubectl -n agents-household apply -f - <<'YAML'
apiVersion: v1
kind: Pod
metadata:
  name: work-on-volume
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    runAsGroup: 1000
    seccompProfile: {type: RuntimeDefault}
  containers:
    - name: work
      image: docker.io/library/python:3.13-slim@sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90
      command: ["sleep", "3600"]
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities: {drop: ["ALL"]}
      volumeMounts:
        - {name: files, mountPath: /files}
  volumes:
    - name: files
      persistentVolumeClaim: {claimName: agent-state}
YAML
kubectl -n agents-household wait --for=condition=Ready pod/work-on-volume
kubectl -n agents-household exec -it work-on-volume -- sh
kubectl -n agents-household delete pod work-on-volume
```

### The guard of mode remote stopped the start

`sandbox-guard` of the household gateway logged
`result=failed reason=<reason> agent=<agent> ... state="<state>"`. The gateway
does not run, and nothing was deleted because of a wrong or a missing answer. The
kubelet runs the guard again by itself.

| Reason | What it means | What to do |
| --- | --- | --- |
| `not-on-its-share` | The proof file was not in the sandbox: it has another claim, and its files can be only there | Save, delete, start again (below) |
| `no-answer` | The sandbox is Ready but does not answer | Wait for the next try of the kubelet. If it stays, save, delete, start again |
| `not-ready` | The sandbox did not get Ready in 4 minutes | Look at its pod and at `openshell-0`. If it stays, save from its claim, delete, start again |
| `state-file` | The state of the guard for this agent can not be read | Compare. When it is the same, or saved: move `/home/node/data/.tnwks-share-move/<agent>/sandbox` to another name, then start again |
| `read` | The sandbox gateway did not answer, or not with the JSON of that sandbox. Nothing was changed | `openshell-0` in `agents-household`. The next start tries again |
| `deadline` | The time was over: 40 minutes, or 5 in mode mirror. `step` names where: `read`, `delete`, `confirm`, `reset`, `proof` or `record` | The next start tries again. If it stays, `openshell-0` |
| `share-not-mounted` | The share of the agent is not mounted | The NFS server (`nfs-server` in `storage`), then the link check of the agent |
| `share-of-another-export`, `no-export` | The mount of the agent has another export than `GUARD_EXPORTS` says, or the agent is not in it | The claim and the volume of the agent, and `GUARD_EXPORTS` in the manifest. Correct it by a pull request, never by hand |
| `proof-write`, `proof-word` | The share takes no file, or the guard got no random word | The NFS server and the space on the share. A folder in the root of the share with a name that begins with `.tnwks-share-proof-`: rename it |
| `copy-not-done` | `copy-in` never ended for this agent | The log of `copy-in` |
| `reset`, `no-second-reset`, `gone-after-its-create` | The new sandbox was not made, or is not right | The log lines before it, `openshell-0`, and the admission policies. The next start tries again |
| `changed-since-its-proof` | A sandbox changed while the guard worked on another one | Did a person or a second pod work on it? The next start tries again |
| `state-write`, `record`, `hold-file` | The state volume or `/tmp` can not be written | The volume `agent-state`: is it full? |
| `config`, `mode-unknown`, `bad-pair`, `image-of-mode-mirror-in-mode-remote`, `image-of-mode-remote-in-mode-mirror` | The config or the manifest is wrong. Nothing was changed | Revert the pull request that changed it |
| `clock` | The container can not read its clock | The node |
| `delete`, `delete-not-confirmed` | In mode mirror, or in the delete command: a sandbox is still there | `openshell-0`. Do not take the guard out to start the gateway |
| `delete-refused`, `no-guard-waits`, `the-gateway-runs`, `not-a-sandbox-of-this-guard` | The delete command of step 3 does not run here: no guard waits, the gateway runs, the name is wrong, or the mode is not remote | Only use it in the container of a guard that waits |
| `compare-share`, `compare-no-answer` | The compare command could not read the share, or the sandbox gave no answer | Nothing is proved: do not go on. Try again, then save from the claim |

The first four wait 10 minutes for a person, then the kubelet runs the guard
again.

**1. Hold the guard.**

```sh
kubectl -n agents-household exec -it deploy/agent -c sandbox-guard -- sh
touch /tmp/sandbox-guard.keep
sh /scripts/sandbox-guard.sh compare finance=oc-5acepqz0eukpja2x
```

The compare lists each file that is not on the share, or not the same there.
With `result=same` there is nothing to save.

**2. Save the files.** What to save: all files under `/sandbox` that are not on
the share. Take the whole folder. The archive has private data: keep it on your
own machine, never in git or a chat, and delete it when all is back.

First see which claim the sandbox has:

```sh
kubectl -n agents-household get pod default--oc-5acepqz0eukpja2x \
  -o jsonpath='{.spec.volumes[?(@.name=="workspace")].persistentVolumeClaim.claimName}'
```

`workspace-share-<agent>` is the share itself: nothing to save. Any other claim:

- The pod of the sandbox runs:

  ```sh
  kubectl -n agents-household exec default--oc-5acepqz0eukpja2x -c agent -- \
    tar -C /sandbox -cf - . > finance-sandbox.tar
  tar -tf finance-sandbox.tar | wc -l
  ```

- It does not run: read its claim (`workspace-default--oc-5acepqz0eukpja2x`)
  with a pod of its own, then delete that pod:

  ```sh
  kubectl -n agents-household apply -f - <<'YAML'
  apiVersion: v1
  kind: Pod
  metadata:
    name: save-sandbox
  spec:
    restartPolicy: Never
    automountServiceAccountToken: false
    securityContext:
      runAsNonRoot: true
      runAsUser: 10001
      runAsGroup: 10001
      seccompProfile: {type: RuntimeDefault}
    containers:
      - name: save
        image: docker.io/library/python:3.13-slim@sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90
        command: ["sleep", "3600"]
        securityContext:
          allowPrivilegeEscalation: false
          readOnlyRootFilesystem: true
          capabilities: {drop: ["ALL"]}
        volumeMounts:
          - {name: files, mountPath: /files, readOnly: true}
    volumes:
      - name: files
        persistentVolumeClaim: {claimName: workspace-default--oc-5acepqz0eukpja2x, readOnly: true}
  YAML
  kubectl -n agents-household wait --for=condition=Ready pod/save-sandbox
  kubectl -n agents-household exec save-sandbox -- tar -C /files -cf - . > finance-sandbox.tar
  kubectl -n agents-household delete pod save-sandbox
  ```

Do not go on before the archive has the files that the compare named.

**3. Delete the sandbox**, in the shell of step 1. The claim of the sandbox goes
with it. The command runs only while the guard waits and the gateway is down.
A bare `sandbox-reset.sh delete` refuses these names.

```sh
sh /scripts/sandbox-guard.sh delete finance=oc-5acepqz0eukpja2x
rm -f /tmp/sandbox-guard.hold
```

**4. Start again.** The guard ends, the kubelet runs it again, it makes the
sandbox on the share and proves it. Wait for
`result=ok mode=remote proved=3`.

**5. Bring the files back** into a new folder of the workspace, never over the
files that are there. The agent or a person then takes what is needed:

```sh
kubectl -n agents-household exec -i deploy/agent -c agent -- sh -c \
  'd=/home/node/data/state/workspace-finance/recovered && mkdir "$d" && tar -C "$d" -xf -' < finance-sandbox.tar
```

A sandbox that a person deletes or makes by hand while the gateway runs is not
covered by the guard: OpenClaw can then make one itself and seed it over the
share. That is a residual risk of the design.

The steps of this section were tested with a stand-in for OpenShell, not on the
cluster: that a person gets a shell in an init container that waits, the save
from a claim, and the delete there are to be seen at their first use.

## The seed of the finance share

The first notes of the finance share, from the copy of the vault on the
state volume of the finance agent, with the go of the owner. What the Job
does and its lines are in
[agent-platform.md](agent-platform.md#the-seed-of-the-finance-share). The
copy on the state volume stays as it is, and nothing reads the share before
the agent mounts it (step D of task 3.36), so a seed that goes wrong costs
no note.

Before: the claims `vault-rw` and `vault-ro` of `agents-finance` are
`Bound`, `kubectl -n flux-system get kustomization agents-finance-agent
agents-finance-vault-share` shows each `Ready`, and the agent pod runs.
Ask the owner not to make a note through the vault route while the seed
runs: a note in the share stops the Job (`share-not-empty`, or `rename` if
it lands in the minutes of the copy).

| Step | Change | What it does | Check | Way back |
| --- | --- | --- | --- | --- |
| 1 | In: the folder `kubernetes/apps/ai/agents/finance/vault-seed/` and its line `./vault-seed/ks.yaml` in the `kustomization.yaml` of `finance`, with `SKIP` and `TAKE` empty | The scan, the finding lines, and the copy if there is no finding | `kubectl -n agents-finance get job vault-seed`; in Loki, `{namespace="agents-finance", app="vault-seed"} \|= "result="` | Revert step 1. Flux deletes the Job; a folder `.seed-incoming-*` of a stopped copy goes at the next run |
| 2 | Only with `reason=findings`: the ids of the owner in `SKIP` or `TAKE`, and the name `vault-seed-2` (then `-3`) | The same, with his decisions | The same, with the new name | Revert step 2 |
| 3 | Out: `./vault-seed/ks.yaml` from that list | Flux deletes the Kustomization, the Job and its ConfigMap. The notes stay in the share | `kubectl -n flux-system get kustomization agents-finance-vault-seed` is not found | n/a: the Job did its one run |

**The findings, step 2.** Only the owner reads the finding lines:
`{namespace="agents-finance", app="vault-seed"} |= "finding"` in Grafana.
Each line has the id, the rule, the line and the relative path of the file,
and never the value. The lead reads only the line `report=ok findings=<n>
undecided=<n>` and the result line. For each finding the owner says one of:

- **skip**: the file stays out of the share. Its id goes in `SKIP`.
- **take**: the file goes as it is (a false hit, or a value he accepts in
  the vault). Its id goes in `TAKE`.
- **change it first**: he takes the value out of the note through the
  finance agent, which writes its copy. The file changes, so its id
  changes, and the next run shows the new state.

The owner gives the ids, never a name, and the pull request holds the ids
only. A finding in `.obsidian`, `.trash` or `.git` shows
`decision=left-out-...` and needs no decision, since that file never moves.
An id that is not a finding of the run (the note changed) fails the run
with `stale-decision`: read the lines of that run, and decide again.

**The pass rule, step 1 or 2.** The Job is `1/1`, and the result line is
`vault-seed result=ok` with:

- `source-notes` the same as `vault-notes` in the result line of the restore
  Job of the cutover, or more by the notes that the agent made since (the
  owner says so);
- `files` plus the four `left-out-*` counts the same as `source-files` (the
  Job checks this too, and fails with `verify` if not);
- `left-out-findings` the count of the ids in `SKIP`, and `taken-findings`
  the count in `TAKE`;
- `links=0 other=0`: the restore Job let no link in, so another count means
  the copy on the state volume changed in a way to look at.

With `reason=source-missing`, `source-empty` or `nothing-to-copy`, the Job
found no notes in `vault/` of the state volume (it mounts the volume at its
root and reads that folder only). Do not change the path to make it pass:
check with the owner where the restore Job of the cutover put the vault
(`vault-notes` in its result line), then fix the Job.

Then step 3, and then the mount of the agent (step D).

**The way back.** Before step D nothing reads the share, so a wrong seed
harms no note: the copy on the state volume is the original. To empty the
share again, its files must go on the claim of the share in `storage`; the
vault server has no delete tool. That is a cleanup Job in the same form, or
the owner on the NFS server, and it is not in git today. A failure with
`rename` leaves a part of the copy in the share: empty it the same way
before a second run.

## The seed of the infra share

The first notes of the infra share: the infra notes of the Obsidian vault
of the owner, a copy (the vault on his devices stays as it is). The Job is
the seed Job of finance in `agents-infra`, so its lines, decisions, pass
rule and way back are those of
[the seed of the finance share](#the-seed-of-the-finance-share), with
`agents-infra` for `agents-finance`. The agent mounts the share before the
seed and lists the six read tools only, so the share stays empty until the
Job fills it.

Before: the claims `vault-rw` and `vault-ro` of `agents-infra` are
`Bound`, `kubectl -n flux-system get kustomization agents-infra-agent
agents-infra-vault-share agents-infra-vault-server` shows each `Ready`, the
share is empty, and the agent pod runs.

**Step 0, the owner: the infra notes on the state volume.** The owner
picks the infra notes of the vault (a folder of them, or a list), and puts
a copy of them in a folder `V` on the host, in the layout they keep in the
share. No Job checks this copy, so check the folder first: plain files and
directories only, no setuid or setgid bit (each command prints nothing).
The scan of the Job runs on it again:

```bash
find "$V" ! -type f ! -type d
find "$V" -perm /6000
kubectl -n agents-infra exec deploy/agent -c agent -- mkdir -p /home/node/data/vault
tar -C "$V" --exclude=.obsidian --exclude=.trash --exclude=.git -cf - . \
  | kubectl -n agents-infra exec -i deploy/agent -c agent -- tar -C /home/node/data/vault --no-same-owner -xf -
kubectl -n agents-infra exec deploy/agent -c agent -- sh -c 'find /home/node/data/vault -type f -name "*.md" | wc -l'
```

The count is `source-notes` of the pass rule. The nightly snapshot of the
state holds this copy too.

| Step | Change | What it does | Check | Way back |
| --- | --- | --- | --- | --- |
| 1 | In: the line `./vault-seed/ks.yaml` in the `kustomization.yaml` of `infra`, with `SKIP` and `TAKE` empty | The scan, the finding lines, and the copy if there is no finding | `kubectl -n agents-infra get job vault-seed`; in Loki, `{namespace="agents-infra", app="vault-seed"} \|= "result="` | Revert step 1 |
| 2 | Only with `reason=findings`: the ids of the owner in `SKIP` or `TAKE`, and the name `vault-seed-2` (then `-3`) | The same, with his decisions | The same, with the new name | Revert step 2 |
| 3 | Out: `./vault-seed/ks.yaml` from that list. In: the three write tools of the vault (`write_file`, `edit_file`, `create_directory`) in the config and the policy of the agent | Flux deletes the Kustomization, the Job and its ConfigMap. The notes stay in the share, and the agent may write them through the vault server | `kubectl -n flux-system get kustomization agents-infra-vault-seed` is not found; the agent lists nine vault tools | n/a: the Job did its one run |

After step 3, the folder `vault/` on the state volume is not read by
anything: the owner may delete it with
`kubectl -n agents-infra exec deploy/agent -c agent -- rm -rf /home/node/data/vault`.

## The seed of the share of the coordinator

The first notes of the share of the coordinator (the export `/vault-main`,
route `coordinator-vault`): the whole Obsidian vault of the owner, a copy
(the vault on his devices stays as it is). The Job is the seed Job of
finance in `agents-household`, so its lines, decisions, pass rule and way
back are those of [the seed of the finance share](#the-seed-of-the-finance-share),
with `agents-household` for `agents-finance`. The coordinator
(`coord_vault`) lists the six read tools only until the seed, so the share
stays empty until the Job fills it.

Before: the claims `vault-rw` and `vault-ro` of `agents-household` are
`Bound`, `kubectl -n flux-system get kustomization agents-household-agent
agents-household-vault-share` shows each `Ready`, the share is empty, and
the agent pod runs.

**Step 0, the owner: the vault on the state volume.** On the desktop distro,
with the kubeconfig of the cluster. The distro runs as the Windows account
`tnwks-wsl`, which reads the vault folder; on 2026-12-05 it also got
traverse and read-attributes (no list, no inheritance) on the two folders
above it (the profile folder and its `Obsidian` folder), so that `/mnt/c`
reaches it. The share holds
2 GiB, so check the size first. No Job checks this copy, so check the
folder first: plain files and directories only, no setuid or setgid bit
(each `find` prints nothing). The scan of the Job runs on it again:

```bash
V=/mnt/c/Users/mh/Obsidian/tnwks
du -sh --exclude=.obsidian --exclude=.trash --exclude=.git "$V"
find "$V" ! -type f ! -type d
find "$V" -perm /6000
kubectl -n agents-household exec deploy/agent -c agent -- mkdir -p /home/node/data/vault
tar -C "$V" --exclude=.obsidian --exclude=.trash --exclude=.git -cf - . \
  | kubectl -n agents-household exec -i deploy/agent -c agent -- tar -C /home/node/data/vault --no-same-owner -xf -
kubectl -n agents-household exec deploy/agent -c agent -- sh -c 'find /home/node/data/vault -type f -name "*.md" | wc -l'
```

The count is `source-notes` of the pass rule (177 on 2026-12-05, 434
files). The nightly snapshot of the state holds this copy too. A scan of
the copy before step 1 (`betterleaks dir` with the config of this
repository) gives the finding ids of the Job ahead of its run, so the owner
can decide them in the pull request of step 1.

| Step | Change | What it does | Check | Way back |
| --- | --- | --- | --- | --- |
| 1 | In: the line `./vault-seed/ks.yaml` in the `kustomization.yaml` of `household`, with the owner's decisions in `SKIP` and `TAKE` | The scan, the finding lines, and the copy when each finding has a decision | `kubectl -n agents-household get job vault-seed`; in Loki, `{namespace="agents-household", app="vault-seed"} \|= "result="` | Revert step 1 |
| 2 | Only with `reason=findings`: the ids of the owner in `SKIP` or `TAKE`, and the name `vault-seed-2` (then `-3`) | The same, with his decisions | The same, with the new name | Revert step 2 |
| 3 | Out: `./vault-seed/ks.yaml` from that list. In: the three write tools of the vault (`write_file`, `edit_file`, `create_directory`) in the `toolFilter` of `coord_vault` | Flux deletes the Kustomization, the Job and its ConfigMap. The notes stay in the share, and the coordinator may write them through the vault server | `kubectl -n flux-system get kustomization agents-household-vault-seed` is not found | Revert step 3 |

After step 3, the folder `vault/` on the state volume is not read by
anything: the owner may delete it with
`kubectl -n agents-household exec deploy/agent -c agent -- rm -rf /home/node/data/vault`.

## The restore test of the finance share

The proof that a nightly snapshot of the finance share comes back whole:
the template `kubernetes/apps/ai/agents/finance/vault-backup/restore-test/`,
in the form of the restore test of the state volume. Three pull
requests: the run and the cleanup with the owner's go, then the placeholder.

**The first change** lists `./vault-backup/restore-test/ks.yaml` in
`finance/kustomization.yaml`, with the name of the newest `Succeeded`
snapshot of the policy `vault` in `restore/restore.yaml` and as `SNAPSHOT`
in `check/job.yaml` (the same name; a test holds the two equal):

```sh
kubectl -n agents-finance get snapshots.kopiur.home-operations.com | grep '^vault-'
```

Then Flux:

1. Makes the scratch claim `vault-restore-test` (the default class,
   `local-path`, 2 GiB, on the node of the restore mover), and the
   Restore `vault-restore-test` fills it from the snapshot. It reads the
   repository `agents-finance` only. The share, its claims `vault-rw` and
   `vault-ro`, the vault server and the agent keep running and do not
   change.
2. When the Restore is `Completed`, runs the Job `vault-restore-check`. It
   mounts the scratch claim and the live share (`vault-ro`), both read
   only, and compares them by relative path and SHA-256 of each file. It
   has no network, no token and no Secret, and keeps its lists in memory.

**Pass.** `kubectl -n agents-finance get job vault-restore-check` is `1/1`,
and in Loki, `{namespace="agents-finance", app="vault-restore-check"}` has
`vault-restore-check result=ok files=<n> notes=<m> bytes=<b>`. The line
`side=restored` and the line `side=live` have the same counts, and the
line `compare` has `only-live=0 only-restored=0 same-dirs=yes
same-links=yes`. The lines hold flags and counts only, never a name. The
count of the share is not in git: the Job reads it from the share at run
time.

**A failure** is `result=failed reason=<list>`:

| Reason | Meaning |
| --- | --- |
| `snapshot-name` | `SNAPSHOT` is not `vault-` and 14 digits of a real time. Nothing was read |
| `empty`, `no-notes` | The restore holds no file, or no note |
| `files`, `notes`, `bytes` | A count of the restore is not the count of the share |
| `content` | A file of one side is not in the other with the same path and the same SHA-256 |
| `dirs`, `links` | The folders or the links are not the same |
| `unreadable`, `live-unreadable` | uid 1000 can not read a path of the restore, or of the share |
| `share-changed` | Added to the others when a file of the share changed after the time in the name of the snapshot (`live-newer=<n>`): a write through the vault route, not a fault of the restore. Run the test again after the next nightly snapshot: the second change, then a new first change with the new name |

A failed Job fires `KubeJobFailed` (`agents-finance`,
`vault-restore-check`); a failed or stuck Restore fires
`KopiurRestoreFailed`.

**The second change**, after the result is read and recorded, takes the
line `./vault-backup/restore-test/ks.yaml` out of `finance/kustomization.yaml`,
with no other edit. Flux prunes the two Kustomizations, and with them the
Restore (and its copy of the credentials), the Job and the scratch claim;
the reclaim policy `Delete` of the class wipes its folder on the node. The
restored notes must not stay behind. Check: `kubectl -n agents-finance get
restore,job,pvc` shows no `vault-restore-test` and no
`vault-restore-check`, and `kubectl -n flux-system get kustomization
agents-finance-vault-restore-test` is not found.

**The third change**, only after that check, sets the name back to
`vault-SET-ME` in both files, so the directory is a template again. Not in
the second change: Flux then applies the placeholder to the Restore of the
child Kustomization while the parent prunes it. The Restore waits for a
snapshot that is not there, and the deletion waits for the health check of
the child (45 minutes), with the copy on the scratch claim until then. The
cleanup of the run of 2026-11-20 did both in one change and met this.

**The run of 2026-11-20.** The Restore of the nightly snapshot of
2026-11-19 was `Completed` at 04:51 UTC, and the Job printed `result=ok`
at 04:52: the same files, notes, bytes, folders and links on both sides,
nothing unreadable, and no file of the share newer than the snapshot. The
next change took the test out of the list.

## The restore test of the infra workspace share

The proof that a nightly snapshot of the workspace share of infra (the
policy `workspace`, effort 0017) comes back whole: the template
`kubernetes/apps/ai/agents/infra/workspace-backup/restore-test/`, in the
form of [The restore test of the finance share](#the-restore-test-of-the-finance-share).
Three pull requests, in the same order as there: the run, the cleanup, then
the placeholder.

**The first change** lists `./workspace-backup/restore-test/ks.yaml` in
`infra/kustomization.yaml`, with the name of the newest `Succeeded`
snapshot of the policy `workspace` in `restore/restore.yaml` and as
`SNAPSHOT` in `check/job.yaml` (the same name; a test holds the two
equal). The infra agent can not list snapshots, so it reads them from
Prometheus:

```promql
kopiur_resource_phase{namespace="agents-infra", kind="Snapshot", policy="workspace", phase="Succeeded"} == 1
```

The same change adds the two Kustomizations to the class lists of the Flux
admission policy (`classlist.py write`). Then Flux:

1. Makes the scratch claim `workspace-restore-test` (the default class,
   `local-path`, 2 GiB, on the node of the restore mover), and the
   Restore `workspace-restore-test` fills it from the snapshot, as uid
   10001. It reads the repository `agents-infra` only. The share, its
   claims `workspace-share` and `workspace-share-ro`, the sandbox and the
   agent keep running and do not change.
2. When the Restore is `Completed`, runs the Job `workspace-restore-check`.
   It mounts the scratch claim and the live share (`workspace-share-ro`),
   both read only. It has no network, no token and no Secret, and keeps
   its lists in memory.

**What the check compares.** The share is live: the agent and its sandbox
write to it all day. So the check compares only the files of the share
whose change time (ctime) is at or before the time in the name of the
snapshot: each one must be in the restore with the same relative path and
the same SHA-256. A file changed, added or deleted after the snapshot is
counted, not failed. The ctime, not the mtime: a copy keeps the mtime of
its source, and only the ctime tells a change on the share. The same holds
for the folders, and for the links with their targets: each one older than
the snapshot must be in the restore. A folder of the share that uid 10001
can not read or search fails the test whatever its age: it hides its files
from the comparison, and the chmod that closes it moves its ctime past the
snapshot. sha256sum must read each file it lists, on both sides; on the
share, each file still older than the snapshot after the hash must have
its line (`unhashed=0`). Below a cache folder of the share nothing is
compared: a folder that holds a regular file `CACHEDIR.TAG` (not a link) of
at least 43 bytes that starts with
`Signature: 8a477f597d28d172789f06886806bc55` (the cachedir spec), and
whose ctime is at or before the snapshot. kopia skips the inside of such a
folder by default (`ignoreCacheDirectories`; `fs/ignorefs/ignorefs.go`,
`fs/localfs/local_fs_os.go` and `internal/cachedir/cachedir.go` in kopia
v0.23.1, the version kopiur 0.10.20 pins) and restores the folder empty, so
the check compares the folder itself and nothing in it. A tag written after
the snapshot does not count: kopia did not skip that folder, and the tag
must not hide a fault of the restore. The same holds for a tag older than
the snapshot that a tool rewrote or changed after it (its ctime is newer):
the check then compares that folder, whose files kopia skipped, and fails
with `content` and `dirs`, without `share-changed`, because the folder itself did not
change. `cache-dirs=` is then below the count of the tool caches expected
on the share. If it is, run the test again after the next nightly
snapshot, which is newer than the tag: this is the one case where a second
run helps without `share-changed`. The root of the share is never a cache
folder for the check. `cache-dirs=<n>` should match the tool caches expected
on the share: anything that can write to the share can hide a folder from
the backup with a tag, and the check then does not compare it. A
`.kopiaignore` file is not modelled: one on the share makes the check fail
on a correct backup (the safe direction).

**Pass.** `kubectl -n agents-infra get job workspace-restore-check` is
`1/1`, and in Loki, `{namespace="agents-infra", app="workspace-restore-check"}`
has `workspace-restore-check result=ok files=<n> notes=<m> bytes=<b>`, and
the line `compare` has `missing=0 missing-dirs=0 missing-links=0`. The line `side=live` gives
`older=` (the files compared), `newer=` (the files changed after the
snapshot) and `cache-dirs=` (the cache folders whose inside it skips). A failure has its reasons in the line `result=failed`:

| Reason | Meaning |
| --- | --- |
| `snapshot-name` | `SNAPSHOT` is not `workspace-` and 14 digits of a real time. Nothing was read |
| `no-restore`, `no-share` | A mount is not there |
| `empty`, `no-notes` | The restore holds no file, or no note |
| `nothing-to-compare` | No file of the share is older than the snapshot, so the test proves nothing |
| `content` | A file of the share older than the snapshot is not in the restore with the same path and the same SHA-256 (`missing=<n>`) |
| `dirs`, `links` | A folder, or a link with its target, of the share older than the snapshot is not in the restore (`missing-dirs=<n>`, `missing-links=<n>`) |
| `hash` | sha256sum could not read a file of the restore (`hashed=` of the restore below its `files=`), or a file of the share still older than the snapshot after the hash (`unhashed=<n>`) |
| `unreadable`, `live-unreadable` | uid 10001 can not read a path of the restore, or a file of the share older than the snapshot, or can not read or search a folder of the share of any age (`closed-dirs=<n>`): such a folder hides its files from the comparison |
| `work-full` | A list of the check could not be written to its memory volume (`sizeLimit` of the Job). The comparison did not finish |
| `share-changed` | Added to the others only when a missing file, folder or link sits under a folder of the share (not its root) that changed after the snapshot (`moved=<n>`): a folder renamed after the snapshot moves its old files to new paths, and they show as missing. Run the test again after the next nightly snapshot. Without it, `content`, `dirs` or `links` is a fault of the restore, and a second run does not help, unless `cache-dirs=` is below the expected count (a cache tag rewritten after the snapshot, see above). A second run that fails with the same `missing=` is a fault of the restore too, not a reason for a third |

A failed Job fires `KubeJobFailed` (`agents-infra`,
`workspace-restore-check`); a failed or stuck Restore fires
`KopiurRestoreFailed`.

**The second change**, after the result is read and recorded, takes the
line `./workspace-backup/restore-test/ks.yaml` out of
`infra/kustomization.yaml`, and reverses the class lists of the
admission policy, with no other edit. Flux prunes the two Kustomizations,
and with them the Restore (and its copy of the credentials), the Job and
the scratch claim; the reclaim policy `Delete` of the class wipes its
folder on the node. The restored workspace must not stay behind. Check:
`kubectl -n agents-infra get restore,job,pvc` shows no
`workspace-restore-test` and no `workspace-restore-check`, and
`kubectl -n flux-system get kustomization agents-infra-workspace-restore-test`
is not found.

**The third change**, only after that check, sets the name back to
`workspace-SET-ME` in both files, so the directory is a template again.
Not in the second change, for the reason in the finance section.

**The run of 2026-12-15.** The Restore of the snapshot
`workspace-20261214102500` was `Completed`, and the Job failed with
`content,dirs`: `missing=13 changed=0 moved=0 missing-dirs=4`. All
restored files were hashed and matched the share. The 13 files and 4
folders were the inside of three tool cache folders of the share with a
`CACHEDIR.TAG`: kopia skipped them by
default and restored the three folders empty. The backup was right; the
check did not know the rule yet. The second change took the test out of the
list (tnwks-ops 3097); the third set the name back to `workspace-SET-ME` and
taught the check the rule (`cache-dirs=`).

## The restore test of the household notes

The proof that a nightly snapshot of the share of the coordinator
(`/vault-main`), of finance (`/vault-finance`) and of health
(`/agents-household-health`) comes back whole (effort 0017, task 6.5): `kubernetes/apps/ai/agents/household/workspace-backup/restore-test/`,
in the form of [The restore test of the infra workspace share](#the-restore-test-of-the-infra-workspace-share).
The three agents run in one change. Two pull requests: the run, then the
cleanup. There is no third one for placeholders, as there is for infra.

**The runs.** 2026-12-28, before the switch: the coordinator and finance passed.
2026-12-31, after the switch, on the nightly snapshots of 2026-12-30: the
coordinator, finance and health all passed. In the second run a pass means that
no compared file was different, and that at least half of the restored files
outside `.openclaw` and at least one note were the same on the share.

**The names of the snapshots.** They are `workspace-coordinator-`,
`workspace-finance-` and `workspace-health-` with 14 digits, the time in UTC. The infra agent can not
list the snapshots of this namespace. The log of the controller of kopiur
names each one:

```sh
kubectl -n kopiur-system logs deploy/kopiur-controller --since=3h | grep -E 'name=workspace-(coordinator|finance|health)-[0-9]{14}'
```

`created mover Job for backup` is the start and `what="run finished"` the end
of a run. The log does not say that the run succeeded. The Restore does: a
snapshot that is not there or failed never gives a `Completed` Restore.

**The days of a snapshot.** The policies keep 7 daily snapshots
(`workspace-backup/app/backup.yaml`). The nightly run on the seventh day after
a snapshot deletes it, unless it is also the weekly or the monthly one. Read
the result before that run. Sooner is better: a file that an agent changes
after the snapshot is not compared.

**The first change** lists `./workspace-backup/restore-test/ks.yaml` in
`household/kustomization.yaml`, with the name of each snapshot in
`restore/<agent>.yaml` and as `SNAPSHOT` in `check/<agent>.yaml`, and adds the
two Kustomizations to the class lists (`classlist.py write`). The files still
hold the names of the last run: replace all six. No test sees an old name. Then
Flux:

1. Makes the scratch claims `workspace-<agent>-restore-test` (2 GiB each), and
   a Restore of the same name fills each one, as uid 10001. It reads the
   repository `agents-household` only.
2. When all Restores are `Completed`, runs the Jobs
   `workspace-<agent>-restore-check`. Each mounts its scratch claim and its
   live share (`workspace-share-<agent>-ro`), both read only, with no network,
   no token and no Secret. If one Restore fails, no check runs.

The scratch claims are of the default class `local-path`, in `/var` of the
worker, not on drive E: (`local-path-bulk`). The class does not enforce the 2
GiB. The cleanup deletes the claims and their folders.

Do not paste the status or the mover log of a failed Restore anywhere: kopiur
copies the end of the error output of kopia into `status.logTail`, and that
can hold the name of a note.

Do not update the image of the household gateway between this change and the
second one. The check Jobs use the same image line, and Flux can not update a
finished Job: the Kustomization of the check then goes red. The verdict stays
in the Job.

The shares, their claims, the sandboxes and the gateway do not change and
do not restart.

**What the check compares** is the same as for infra: only the files, folders
and links of the share whose change time (ctime) is at or before the
time in the name of the snapshot. A file changed, added or deleted after it
is counted (`newer=`, `only-restored=`), not failed.

**The verdict** is in the state of the Job, which stays until the cleanup:

```sh
kubectl -n agents-household get job \
  workspace-coordinator-restore-check workspace-finance-restore-check workspace-health-restore-check \
  -o custom-columns='NAME:.metadata.name,STATE:.status.conditions[*].type,WHY:.status.conditions[*].message'
```

`Complete` is a pass. On `Failed` the message holds the exit code:

| Exit code | Meaning |
| --- | --- |
| 10 | The restore is not the share, or a side has a path that uid 10001 can not read, or the test proves nothing: the restore is empty or has no note, or no file was compared (`nothing-to-compare`) |
| 11 | The check could not run or finish: the name of the snapshot, a mount, the memory volume, or a share that dropped out during the check, even for a moment (`share-lost`) |
| 12 | Only entries below a folder that changed after the snapshot are missing (a folder renamed after it). Run the test again on the next nightly snapshot. A second 12 in a row, on that snapshot, is a fault of the restore |
| 13 | No fault was found, but too little was compared (`few-compared`): fewer than half of the restored files outside `.openclaw`, or no note, are the same on the share. Run the test again on a newer snapshot, soon after the nightly run |
| other | A crash of the script or of the pod |

A cache folder tag (`CACHEDIR.TAG`) that is written again after the snapshot can give a false 10; see the infra section.

A Job stopped by its deadline has the reason `DeadlineExceeded`. The reasons
and the counts are in Loki, `{namespace="agents-household", app="workspace-<agent>-restore-check"}`,
with the reasons of the table in the infra section and `agent=` in the
result line. The infra agent can not read the logs of the household in Loki:
it reads the state of the Job, and that is enough. A pass means that at least
half of the restored files outside `.openclaw`, and at least one note, are the
same on the share. It says nothing about the files counted in `newer=`.

**The second change**, after the result is read and recorded, takes the line
out of `household/kustomization.yaml` and runs `classlist.py write`. It changes
nothing in `restore/` and `check/`: the names of the snapshots stay there until
the next run replaces them. Flux
prunes the Restores, the Jobs and the scratch claims, and the restored notes
go with them. Check: `kubectl -n agents-household get restore,job,pvc` shows
no `restore-test` and no `restore-check` of a workspace.

## The cutover of the main agent

**Draft.** The main agent moves from the host to `agents-main` (phase 6 of
the platform, milestone M7a). It follows [The cutover of the finance
agent](#the-cutover-of-the-finance-agent): the same files, the same order
of merges, the same checks and the same rules. This section names only what
is different. The files are in `kubernetes/apps/ai/agents/main/agent/`.

The differences from finance:

- **One Telegram account first, Signal later.** The main agent moves with
  one Telegram account: the direct chat of the owner and one group (D108).
  Telegram moves first. Signal moves later, with its own go of the owner,
  its own steps and its own exit check ([The Signal move](#the-signal-move)).
  Until then the host keeps the Signal number, and the main agent on the
  platform has Telegram only. WhatsApp does not move (D103).
- **The group.** A Telegram chat id is a key of the config of the product,
  and the product puts an env value in a value only, not in a key. So the
  config includes `telegram-groups.json`, and that file comes from the
  Secret `agent-telegram-groups` of the owner, beside the ConfigMap in the
  volume `config`. The file is one JSON object with one key, the chat id of
  the group, and the settings of that group as on the host:
  `{"<chat id>": {"requireMention": false}}`. The values check stops the
  start on any other form (`reason=form`), so there is no `"*"` entry: the
  host has one, with `requireMention: true`, and it lets the bot answer in
  any group it is added to. No chat id is in git.
- **Who may write to the bot.** The host account of main has `dmPolicy:
  pairing`. The copy holds the workspace only, so no pairing of the host
  moves. The platform has `dmPolicy: allowlist` with the owner's id
  (`TELEGRAM_ALLOW_FROM`), as the product docs advise for a bot of one
  owner. In the group, the senders are the same list: the config sets no
  `groupAllowFrom`, so the product uses `allowFrom`.
- **Settings as on the host:** `historyLimit: 15` and `streaming.mode:
  partial` on the account.
- **Thinking level:** `thinkingDefault: high`, by the owner's word of
  2026-11-20. The host has `off`. The model of the platform does not take
  `off`, so the product used `low` and wrote `Thinking level "off" is not
  supported` in each run. Proof after a change: the start line `agent
  model: litellm/agents-main (thinking=high, ...)`, and no such line in the
  next scheduled run.
- **Not as on the host:** the heartbeat is off on the host, and the pod
  has the daily heartbeat of the platform (one short turn a day, which the
  heartbeat check of the platform reads).
- **The tools of the first step of M7a.** Built-in tools of the product
  only (the plan of the platform, the proposal of task 6.14): files, code
  and the shell in the sandbox, web search with the key of main, web fetch
  through the fetch proxy of main ([Web fetch of the main
  agent](agent-platform.md#web-fetch-of-the-main-agent)), a look at
  an image (the model reads it), memory search on the workspace, and the
  `message` tool (D16), which can reach only the chats of the bot: the
  direct chat of the owner and the group. No finance app (D69), no vault
  (task 3.37), no new image (the model gateway has no image route), and no
  scheduled job: the Monday job moves with its skill at the Signal step
  (D110). The read tools of M7b come after it, through the MCP gateway
  ([The read step of M7b (main)](#the-read-step-of-m7b-main)).
- **The owner's decisions of 2026-11-19 for the first step:** the
  `progress_card` tool is in the sandbox list, and each session of main
  sees the other sessions of main, as on the host (`tools.sessions.visibility`
  and `agents.defaults.sandbox.sessionToolsVisibility`, both `all`): text of
  the direct chat can show in an answer in the group. Web fetch comes
  through an egress proxy pod of its own, a later change. The tool that
  writes skills is a later step.
- **Gaps of the first step**, each a later step: voice notes (the host has
  a speech to text command that the image does not have); messages to the
  other agents of the host (`tools.agentToAgent`; on the platform each
  trust domain has one agent); the memory plugins of the host
  (`active-memory`, `memory-wiki`, dreaming: task 3.37); the ACP plugin;
  and each skill of the workspace that needs a tool that this step does not
  have.
- **Messages between agents stop.** On the host the main agent and the
  finance agent can send messages to each other. On the platform they
  can not (Design Doc, section 4.1.3, the owner's decision of 2026-11-10).
  The owner tells the household before the cutover.
- **A repository of its own.** The backup policy of step 2 uses the
  ClusterRepository `agents-main` ([the finance
  repository](../operations/backups.md#the-finance-repository), with the
  names of main).

### The test run beside the host

The owner's decision of 2026-11-19: before any cutover, the main agent on
the platform runs beside the main agent on the host for a time. Telegram
gives the updates of a bot to one poller, so the two can not share a bot:
the pod gets the **test bot of the pilot**, by the owner's decision of
2026-11-19 ("move it"), and the host keeps its bot, its Signal number and
its scheduled jobs. Nothing changes on the host. The pilot's Telegram
channel goes off in the same change ([The pilot
agent](agent-platform.md#the-pilot-agent)), so the bot has one poller.

What is different from the steps below in the test run:

- **No host step.** The host agent is not stopped. The copy of the
  workspace was made while it ran, with a check that no file of the copy
  changed in that time (the run of 2026-11-19: none did).
- **The copy** leaves out more than the copy of finance: the scratch folder
  `tmp/` of the workspace (about 1.1 GB; the pod keeps an archive of the
  state for each start and seven daily archives, so a copy with it fills the
  10 GiB volume in about a week), files over 50 MB, the Python
  environments, and each link. Each finding of the secret scan was made
  blank in the copy only. The copy of `AGENTS.md` has one more section,
  which says that this is a test copy and what it does not have yet. The
  run of 2026-11-19: 1300 files, about 100 MB.
- **Step 4b moves the test bot** (below): its token goes into the Secret
  of main, in place of the placeholder, and the channel of the pilot goes
  off. Main stays at zero replicas in that change. Step 5 comes after the
  lead saw that the pilot polls no more.
- **The two workspaces go apart** from the time of the copy. Before the
  real cutover the owner decides what moves: a new copy of the host
  workspace in place of the one of the test run, or the one of the test
  run.
- **The real cutover** follows the steps below, later, with its own go of
  the owner.

### The order of the merges

| Step | The change | What the merge applies | The check | The way back |
| --- | --- | --- | --- | --- |
| 1 | List `pvc.yaml` and `state-inbox.yaml` | The volume `agent-state` and the inbox pod, on the node of the agent pods. No product code, no secret, no network | `kubectl -n agents-main get pvc agent-state` is `Bound`; `kubectl get pv <its volume> -o jsonpath='{.spec.nodeAffinity}'` names the node of the agent; `kubectl -n agents-main logs deploy/agent-state-inbox` is `state-inbox result=ready` | Take the inbox out. The volume stays: it has `kustomize.toolkit.fluxcd.io/prune: disabled` |
| Repo | The repository `agents-main` ([the steps](../operations/backups.md#the-finance-repository), with the names of main) | Four merges, as for finance | `kubectl get clusterrepository agents-main` is `Ready` | The same steps in the reverse order |
| 2 | List `backup.yaml` | The snapshot policy and schedule to the repository `agents-main` | `kubectl -n agents-main get snapshots.kopiur.home-operations.com`: one `Succeeded`. No `KopiurSnapshotFailed` | None needed: the policy stays with the volume |
| 2b | The entry `agents-main-embeddings` of the model gateway | The model gateway pod rolls. No key lists the entry yet | `kubectl -n ai get deploy litellm` is ready; its log has no config error | Revert |
| 3a | List `networkpolicy.yaml` and `deployment.yaml` at `replicas: 0`, with the config | The network policy, the two ConfigMaps and the Deployment at zero: no pod, so nothing reads a Secret | `kubectl -n agents-main get deploy agent` is `0/0`; `kubectl -n agents-main get cnp agent` exists | Revert |
| 3b | The owner's values: the three Secret files, not listed yet, and the entry `agents-main` in the key list of the model gateway ([Before the cutover](#before-the-cutover-main)) | The key `agents-main` at the model gateway. Nothing in `agents-main` | `kubectl -n ai logs deploy/litellm -c ensure-keys` has `agents-main: created` (or `updated`) `(models: agents-main, agents-main-embeddings)` | Revert. The key stays at the model gateway until it is removed in the admin UI |
| 3c | The fetch proxy, after 3a and before 5: `main/fetch-proxy/`, the rule to it in the agent's network policy, the ConfigMap `agent-fetch-proxy` and `tools.web.fetch` in the config | The proxy pod, its Service and its policy. The agent's policy, its config and a new pod template. At zero replicas no agent pod starts, and step 5 starts it with the proxy env; at one, the agent pod rolls once. The restore Job of step 4 does not change | `kubectl -n agents-main get deploy fetch-proxy` is `1/1`; `kubectl -n agents-main get cnp fetch-proxy agent` exist; `kubectl -n agents-main logs deploy/fetch-proxy` has no `[error]` line | Revert. The agent then has no web fetch |
| Host | The owner stops the Telegram account of the main agent on the host and its scheduled jobs, makes the copy of the main agent, and puts it in the volume | Nothing in git | The checksum and the count of the copy | Turn the account and the jobs on again on the host |
| 4 | Out `state-inbox.yaml`; in the three Secrets and `restore-job.yaml` (with `ARCHIVE` set; `VAULT` empty) | The Job checks each member of the archive, then puts the copy in place as `state/`. The Secrets. No pod | `kubectl -n agents-main get job agent-restore` is `1/1`; in Loki, `{namespace="agents-main", app="agent-restore"}` has `restore result=ok archive=start/<name> files=<n> vault-notes=none`, with the count of the owner (`none`: no vault archive) | Revert step 4, then turn the account on again on the host. The copy stays in `archives/start/` |
| 4b | The move of the test bot: `TELEGRAM_BOT_TOKEN` in `main/agent/app/secret.sops.yaml` holds the token of the pilot's test bot, and `channels.telegram.enabled: false` in `pilot/agent/config/openclaw.json` | The Secret `agent-secret` of main (no pod reads it: main is at `0/0`). The pilot pod starts again once, with no Telegram account | `kubectl -n agents-pilot get deploy agent` is `1/1` with the new pod; `kubectl -n agents-pilot logs deploy/agent -c agent \| grep -c '\[telegram\]'` is `0`, and its line `http server listening` names no `telegram`; `kubectl -n agents-main get deploy agent` stays `0/0` | Main at `0/0` first, then revert: the pilot polls the bot again |
| 5 | Out `restore-job.yaml`; `replicas: 1` in `deployment.yaml` | The agent pod starts and polls the bot | [The cutover](#the-cutover-on-telegram) | [The way back](#the-way-back-of-the-main-agent) |

After step 5: the restore test of the state (a template
`main/agent/restore-test/`, made from the one of finance, with no vault
count), and `openclaw-agents-main` in `SERVICES` of
`agents/monitoring/app/heartbeat-check.yaml` after its first heartbeat in
Tempo.

### Before the cutover (main)

The values are the owner's (R4), and none of them goes through an agent or
a session. He makes each file in a pull request: a Secret in plain YAML at
the path below, then `sops -e -i <file>` (the rule of `kubernetes/` in
`.sops.yaml`), or `sops <file>` to put a value in place of `pending` in a
file that exists. The files are not listed until step 4, so the merge
starts nothing. The pod checks each value at its start (`values-check`).

**The run of 2026-11-19.** The owner gave the making of the three files and
of the key entry to the lead. One script made them: two new random values,
and the user id and the group id of the Telegram account, read from the
config of the host by their key paths. No value was printed, and none is in
another file. Two values are not as the table says, for [the test run
beside the host](#the-test-run-beside-the-host):

- `TELEGRAM_BOT_TOKEN` was the placeholder `pending` until step 4b, which
  put in the token of the pilot's test bot (a script copied it from the
  Secret of the pilot, with no value printed; the user id was the same in
  both files already). The token of the host never goes to the pod while
  the host uses it.
- `BRAVE_API_KEY` is the search key of the host, by the owner's decision. The
  pilot uses the same key, so it is not a key of main alone. A key of main
  alone is a later step.

| File, Secret | Key | The value |
| --- | --- | --- |
| `secret.sops.yaml`, `agent-secret` | `OPENCLAW_GATEWAY_TOKEN` | A new random value: `openssl rand -hex 32` |
| | `LITELLM_API_KEY` | A new key: `sk-agents-main-` and `openssl rand -hex 24`. The same value goes in `kubernetes/apps/ai/litellm/app/secret-key-agents-main.sops.yaml`, data key `key`. That file is in git, so it gets the new value. `DECLARED` in `ensure_keys.py` holds the models of the alias `agents-main`: `["agents-main", "agents-main-embeddings"]` ([litellm.md](litellm.md#keys-of-the-agent-platform)) |
| | `TELEGRAM_BOT_TOKEN` | The token of the Telegram account of the main agent, the one the host uses now |
| | `TELEGRAM_ALLOW_FROM` | The numeric Telegram user id of the owner, as on the host |
| `secret-search.sops.yaml`, `agent-search-secret` | `BRAVE_API_KEY` | A search key of main, of its own (D64), never the key of another trust domain |
| `secret-telegram-groups.sops.yaml`, `agent-telegram-groups` | `telegram-groups.json` | One JSON object with one key: the numeric chat id of the group (it starts with `-`), with the settings of that group on the host: `{"<chat id>": {"requireMention": false}}` |

The check of each value prints only `ok` or `not ok`, as for finance:

```bash
F=kubernetes/apps/ai/agents/main/agent/app/secret.sops.yaml
for k in OPENCLAW_GATEWAY_TOKEN LITELLM_API_KEY TELEGRAM_BOT_TOKEN TELEGRAM_ALLOW_FROM; do
  printf '%s ' "$k"
  bin/sops -d --extract "[\"stringData\"][\"$k\"]" "$F" \
    | awk '{ v = v $0 } END { print (length(v) > 0 && v != "pending") ? "ok" : "not ok" }'
done
```

Before step 5 the owner also decides the open points of M7a in the plan
(D112, the rows of D3 for main), and he tells the household that messages
between the main agent and the finance agent stop.

### The copy of the main agent

As [The inventory of a move](#the-inventory-of-a-move) and [The copy of the
state](#the-copy-of-the-state) of finance, with these changes:

- The copy holds the **workspace of the main agent only**: not the finance
  agent, not the reviewer, and no other agent of the host (R6).
- No seed of a vault, unless the inventory finds a folder that the main
  agent reads. Then the owner decides if it comes as a seed, as for finance
  (D71).
- No step for the finance app. Each instruction file, script or skill that
  names a tool that the main agent does not get on the platform changes in
  the copy, not on the host, as in step 2 of the finance copy. The rule for
  a script holds: one file, run as `python3 <file>.py`.
- The scheduled jobs of the main agent are in the inventory, and they go
  off on the host at the host step of the cutover. None runs on the
  platform until the Signal step (the Monday job, D110).
- The Signal account state stays on the host. It is not in this copy.

### The cutover on Telegram

As [The cutover](#the-cutover) of finance, with these changes:

1. **The host stops the bot.** The owner turns off the Telegram account of
   the main agent in the config of the host gateway, and its scheduled
   jobs. The Signal channel of the host stays on. Check: the account is not
   running, and a message to the bot gets no answer.
2. **The copy.** Check: the checksum is `OK`, and the count is written down.
3. **Merge step 4.** Stop point: the restore Job fails.
4. **Merge step 5.** Checks, read only: the pod is ready with no restart,
   the start lines of the pod have no `result=failed`, and Telegram has no
   `409 Conflict`.
5. **The first messages**, by the owner: in the direct chat, a question
   that the memory answers; in the group, the same, with no mention of the
   bot (`requireMention: false`).

### The exit check on Telegram

1. **One turn in each chat** with a tool call: a web search and a web
   fetch of a public page in the direct chat, and in the group a `message`
   sent to the direct chat of the owner (D16). The log of the fetch proxy
   has one line for the fetch, with the host and `"code":200`
   ([The fetch proxy](#the-fetch-proxy-main)).
2. **The scheduled checks** of `agents-main` pass on their next runs:
   `platform-check-isolation` and `platform-check-probe`.
3. **The backups.** The first nightly snapshot with the state is
   `Succeeded`, and the daily archive of the backup container is in the
   log with `instruction-check result=first`.
4. **The restore test** with that snapshot (owner's go), as for finance,
   with no vault count.
5. **The heartbeat.** The first heartbeat of `openclaw-agents-main` is in
   Tempo; then the pull request that adds it to `SERVICES`. The first one
   came at 2026-11-19 15:05 UTC (`openclaw.run`, `trigger=heartbeat`,
   `outcome=completed`). The product puts the heartbeat at a fixed time of
   day, from the device identity in the agent's state and the agent id, so
   it comes at about 15:05 UTC each day, and the check of 06:33 UTC finds
   the one of the day before in its 26 hours.

**Pass.** Each step passed, and no alert of `agents-main` fired from step 1
of the merges, but the ones named in a step.

### The Signal move

**Waits for the owner**, with its own go, after the main agent runs on
Telegram. It needs three things first:

1. **The test of the Signal copy** (Design Doc, section 11, and the Signal
   half of pilot condition C5): with a test number, does the copy of the
   account on the host still work after the daemon on the platform handled
   messages? The pilot has not run it: the pilot has no test Signal number
   yet.
2. **The notice to the household:** a time when Signal can be down.
3. **The Signal daemon of main:** the daemon of the pilot
   (`pilot/signal-daemon/`) as `main/signal-daemon/`, with its volume, its
   backup policy in the repository `agents-main`, and a network policy that
   lets in the agent pod of main only.

**No way back, unless the test says so.** The Design Doc says: the first
message on the platform is the point of no return, unless the test showed
that the old copy works. If the test shows that the copy on the host stops
working, the way back after the first message is a new link of the account
by the owner, and the members who use Signal get no message until then.
The Telegram channel still works in that time.

The steps, in short (each one waits for the test and the go):

1. The host stops its Signal channel.
2. The owner copies the account state of the host into the volume of the
   daemon. How is open: the daemon has no inbox and no restore step yet.
3. A merge turns on the daemon, the Signal channel of the agent, its plugin,
   the rule to the daemon in the network policy of the agent, and the two
   Signal keys.
4. **The exit check on Signal:** one turn on Signal, and the evidence
   records the result of the test of the copy.

### The fetch proxy (main)

The way of a web fetch and its walls are in [Web fetch of the main
agent](agent-platform.md#web-fetch-of-the-main-agent). When a fetch fails,
read the log of the proxy:
`kubectl -n agents-main logs deploy/fetch-proxy --since=1h`. Each line is
one request, as JSON.

| The line | What it means | What to do |
| --- | --- | --- |
| `"code":200` | The proxy connected to the site. A failure after that is the site's answer, or TLS | Nothing on the proxy |
| `"code":403` with an IP address, another port, a name with no dot, or a method that is not `CONNECT` | The proxy refused it by design: only a host name on port 443, over HTTPS | None. A `http://` URL fails; the agent can try `https://` |
| `"code":503` with `"flags":"DF"` | The name has no public IPv4 address: it resolves inside (a private, shared, link-local or loopback range), has IPv6 only, or does not resolve | None, when it resolves inside. Check the name with a public DNS tool |
| `"code":503` with `"flags":"UF"` or `"UT"` | The site did not answer on port 443 | None on the proxy |
| No line | The request did not reach the proxy: the product refused the URL first (its log has `blocked URL fetch`), the host is in `NO_PROXY`, or the proxy pod is down | `kubectl -n agents-main get pods -l app.kubernetes.io/name=fetch-proxy` |

**The rehearsal on the cluster** (the rows of section 4.2.7 of the design).
The lab test covers the config in Docker; these rows cover the network
policies of Cilium, the DNS of the cluster, the restricted level and a turn
of the model. Each one runs after step 5, and none changes the live proxy.

| Rehearsal | Pass rule |
| --- | --- |
| A public page through the agent | In a chat turn, `web_fetch` of a public page answers. The log of the proxy has one line with its host, and no line has its path or query |
| A name that resolves inside | A fetch of a public name that resolves to a pod, node or LAN address fails. The target gets no connection |
| A redirect to an inside address | A public page that redirects to an inside name fails at the second hop. The target gets no connection |
| A port but 443, and plain HTTP | A fetch of a site on port 8443 and of an `http://` page each fail. The log of the proxy has a 403 for each that reaches it |
| The agent pod has no other path out | A direct connection from the agent pod to a public address on 443 that its policy does not name gets no answer |
| The second wall | A separate test pod runs the proxy config with no address filter, under a copy of the egress rules of the proxy's network policy that selects the test pod only. The test pod has a label of its own, never `app.kubernetes.io/name: fetch-proxy` (the Service and the agent would then reach it), and no agent pod reaches it. A fetch through it of a name that resolves inside gets no connection. The live proxy does not change: never edit or restart it for this row. Remove the test pod and its policy after |
| The direct paths | A chat turn, a web search and a model call each answer, and none of them is a line in the log of the proxy |
| The pod | The proxy pod is ready at the restricted level, with no restart for one day |

The proxy holds no state. A restart loses only its log
(`kubectl -n agents-main rollout restart deploy/fetch-proxy`, an owner
approval, as each live change). To stop web fetch fast, a pull request sets
`replicas: 0` in `main/fetch-proxy/app/deployment.yaml`: each fetch then
fails, and the rest of the agent works.

### The read step of M7b (main)

The cluster, Flux and Terraform servers of main go live in one pull
request: their pods, their routes on the MCP gateway with the hash of
the key of the main agent (the key of its vault route), and their server
entries in the config of the agent
([mcp-gateway.md](mcp-gateway.md), "The read servers of main"). The code
host server is one more pull request, when its read credential is there.

**Before the push** (the lead, on the branch, from the repo root):

```bash
bin/main-mcp-key
```

The key of main exists since its vault step, so it prints
`secret.sops.yaml key=MCP_GATEWAY_KEY kept ok`, then
`config.yaml route=main-vault unchanged ok` and one line
`config.yaml route=<route> set ok` for each read route. It never prints
the value or the hash, and it leaves the Secret file as it is. Commit
`kubernetes/apps/ai/mcp-gateway/app/config/config.yaml`. On the branch of
the code host server, run it again: it sets the hash on the new route.
Without it, a test fails
(`test_the_route_takes_the_main_key_only_and_sets_no_credential`): the
read routes would answer the agent with a 401.

**After the merge.** The new config of the agent and the new gateway
config roll the agent pod once (Flux applies the pod template with both
ConfigMaps at once). The new gateway config also rolls the gateway pod and
the finance agent pod, which mounts the same file. Each read below takes no chat content: the access log of the
gateway has the route, the method, the tool name, the status and the
client, never the arguments or the result.

| Read | Pass rule |
| --- | --- |
| `kubectl -n flux-system get kustomizations agents-main-cluster-mcp agents-main-flux-mcp agents-main-terraform-mcp agents-main-read-access` | Each `Ready` |
| `kubectl -n agents-main get deploy cluster-mcp flux-mcp terraform-mcp agent` | Each ready, with no restart |
| `kubectl -n agents-main logs deploy/agent -c values-check` | `values-check result=ok` |
| The owner asks the agent, in his chat, for one read of each server: the namespaces of the cluster, the state of the Flux Kustomizations, the latest version of a provider | The agent answers each one |
| `kubectl -n ai logs deploy/mcp-gateway --since=30m \| jq -c 'select(.client == "main") \| [.route, ."mcp.method.name", ."gen_ai.tool.name", ."http.status"]'` | For each of `default/main-cluster`, `default/main-flux` and `default/main-terraform`: a `tools/list` and at least one `tools/call` with a kept tool name, status 200. No 401 or 403 for the client `main`. The 405 of the stream at each start is noise ([mcp-gateway.md](mcp-gateway.md), "Logs and metrics") |
| `sum by (k8s_cluster, route, status) (increase(agentgateway_requests_total{route=~"default/main-(cluster\|flux\|terraform)"}[1h]))`, through thanos-query | A 200 series for each route, on site 1. No 5xx series |
| The board ([observability-operations.md](../operations/observability-operations.md)): the rows of the parts of main | Cluster, Flux and Terraform MCP server healthy. The code host MCP server has no row until its step |
| The next run of the gateway probe of main (`kubectl -n agents-main get jobs -l app.kubernetes.io/component=mcp-gateway-probe`) | Complete. It covers the vault route only, with its own key |

#### The copies at site 2

The cluster and Flux servers of main have copies at site 2 behind the
gateway of site 1 ([mcp-gateway.md](mcp-gateway.md), "Site 2"). After the
merge, each read below takes no chat content.

| Read | Pass rule |
| --- | --- |
| At site 2: `kubectl -n flux-system get kustomizations agents-main-site2-services agents-main-read-access-site2 agents-main-cluster-mcp-site2 agents-main-flux-mcp-site2` | Each `Ready` |
| At site 2: `kubectl -n agents-main get deploy cluster-mcp-site2 flux-mcp-site2` | Each ready, with no restart |
| At site 1: `kubectl -n agents-main get endpointslices -l kubernetes.io/service-name=cluster-mcp-site2` and the same for `flux-mcp-site2` | No endpoint of site 1: the Service has no local backend |
| The owner asks the agent for the HelmRelease `monitoring/security-loki-proxy` and for the Flux Kustomization `flux-system/security-loki-proxy`, which only the app list of site 2 holds | Each is found through the copy (`cluster2` on `main-cluster-site2`, `flux2` on `main-flux-site2`) and not found through site 1 (`cluster` on `main-cluster`, `flux` on `main-flux`) |
| At site 1: the access log of the gateway, as for the read step above | `default/main-cluster-site2` and `default/main-flux-site2`: a `tools/list` and a `tools/call` with a kept tool name, status 200 |
| The next runs of the gateway probes of finance and of main | `cluster-mcp-site2` and `flux-mcp-site2`: `blocked: TimeoutError` |

#### The code host server of main

It is deployed, not live for use, until its live rows pass
([mcp-gateway.md](mcp-gateway.md), "The read servers of main"). Its
token is an installation token of the App of the main agent, which the
token job writes into the Secret `github-mcp-app-token` each 30 minutes
([github-token.md](github-token.md)).

- **When the job of the App fails,** `AgentPlatformCronJobFailed` fires, and
  `MainGithubTokenStale` after one missed run. The
  token in the Secret stays valid for at least 30 minutes after the last
  good run, and then each call of the agent gets a 401 from the code host:
  the agent sees a failed read. The pod stays up and ready (its health
  check does not use the token). Run the job by hand
  ([github-token.md](github-token.md), "A run") after the fix.
- **The gap:** no probe uses the token, and no alert fires on the status
  of the route. The lab did not run with an expired token, so whether the
  gateway counts such a call as a 200 (an error inside the answer of the
  tool) or as an error status is not known.

**The rehearsal rows** of the design that the lab did not cover (section
4.2.6, "Not tested"): the DNS rules of Cilium and the reach of each pod
(a pod of another namespace gets no connection to a server; only the
gateway does), and the slowest read under 30 s. A read that gets a `504`
at the gateway brings the step back to the owner.

**The way back** is one revert of the squash commit: the servers, their
routes and hashes, the read bindings and the three server entries go out
together. The key of main and its vault route stay, and the agent pod
starts again with its vault tools.

### The host approval plugin (main)

The agent image 0.5.0 has the host approval plugin of task 6.22 in
`/opt/openclaw/local-plugins/host-approval` (the README of
iT3E/tnwks-agent-image, "The host approval plugin"). The config of main
loads it (`plugins.load.paths`, `plugins.entries.host-approval`), with the
approval form that the plugin checks at its load:

| Key | Value |
| --- | --- |
| `approvals.plugin` | `enabled`, `mode: "targets"`, one target: the direct chat of `${TELEGRAM_ALLOW_FROM}` on the channel `telegram` |
| `channels.telegram.execApprovals` | `enabled`, the approvers `${TELEGRAM_ALLOW_FROM}` only |
| `commands.allowFrom` | `telegram`: the allow list of the channel (the same members), and `"*"`: an empty list |
| `commands.ownerAllowFrom` | `telegram:${TELEGRAM_ALLOW_FROM}`, as before |
| `tools.deny` | Also `openclaw`, `plugins`, `terminal` and `portal` |

The approver is `TELEGRAM_ALLOW_FROM`, the one sender of the allow list of
main. No new value comes into the Secret.

**A fault of that form stops each tool of main.** The plugin then refuses
each tool call of the agent, the vault and the read routes too, and logs
`host-approval: refusing each tool call: <errors>`. So the values check
of the pod runs the code of the plugin in the image on the config, with the
values of the env, and stops the start before the gateway:
`values-check result=failed key=host-approval reason=form`. It also stops
the start when `TELEGRAM_ALLOW_FROM` is not one chat ID
(`key=TELEGRAM_ALLOW_FROM reason=form`).

**The host tool.** The plugin names the route `main-host` and the env var
`MCP_HOST_KEY`. Since the go-live of the host server
([host-mcp.md](host-mcp.md#the-go-live)) both exist, and the read list
has the nine lines of the design. With no key, the plugin gives no
connection: the agent has no host tool, and each other tool works. The key of the host route is a key of its
own: the plugin refuses each call when another server entry of the config
carries its key, and the read routes carry `MCP_GATEWAY_KEY`. A lab with
the config of the branch proved each of these: the plugin loaded, the
vault and the three read routes answered, a host tool was unknown, a
missing `commands.allowFrom` made the plugin refuse each call, and a key
with no route left the other tools working.

**After the merge:**

| Read | Pass rule |
| --- | --- |
| `kubectl -n agents-main logs deploy/agent -c values-check` | `values-check result=ok` |
| `kubectl -n agents-main logs deploy/agent -c agent \| grep -c 'host-approval: loaded, 9 read lines'` | 1 for each start of the pod. No line `host-approval: refusing each tool call` ([AgentPluginRefusingTools](#agentpluginrefusingtools) counts it at run time) |
| The owner asks the agent for one read of the vault and of each read server | The agent answers each one |

**The way back** is one revert of the squash commit: the image 0.4.1 and
the config with no plugin. The host server goes first
([host-mcp.md](host-mcp.md#the-way-back)).

### The browser of main

The main agent and its route `main-browser` are gone. The server stays for
finance and health, on the route `household-browser`
([playwright-mcp.md](playwright-mcp.md)).

**After the merge:**

| Read | Pass rule |
| --- | --- |
| `kubectl -n ai get deploy playwright-mcp` | 1 of 1 ready, the image with the digest of git |
| The next run of `platform-check-mcp-gateway-probe` in `agents-household` | The line `playwright-mcp in ai, direct from a pod that is not the gateway` with `"ok": true` |
| The next run of `platform-check-mcp-gateway-probe` in `agents-household` | The four lines that start with `browser:` with `"ok": true`, among them `browser: probe key: lists the 21 tools of the rule` with `"got": "same"` |

**The way back** is one revert of the squash commit.

### The way back of the main agent

- **Telegram, before step 5:** a pull request takes out the files of step 4
  and the inbox, if it is still in. Then the owner turns the account on
  again on the host.
- **Telegram, after step 5:** as for finance: set `replicas: 0`, then the
  owner turns the account on again on the host, with the state of the day of the cutover. The memory written on
  the platform since then is not on the host; copy it out first, read only,
  as for finance.
- **Signal:** see [The Signal move](#the-signal-move).

The volume, its backup policy and its snapshots stay, as for finance.

### Who does what, in order (main)

| # | Step | Who | Blocks |
| --- | --- | --- | --- |
| 1 | Merge 1 (volume, inbox) and its check | Lead writes, owner merges | Step 4 |
| 2 | The repository `agents-main`: the role (Terraform apply), the certificate and the password (SOPS values), the session, the repository | Lead writes; the merge of the role is the approval of its apply; the owner makes the values, or gives them to the lead as for finance | Merge 2 |
| 3 | Merge 2 (backup policy) and its check | Lead writes, owner merges | Step 4 |
| 4 | Merges 2b (the embeddings entry), 3a (the pod at zero) and 3c (the fetch proxy), and their checks | Lead writes, owner merges | Step 4 of the merges |
| 5 | The rows of D3 for main and D112; then the values of the three Secrets and the LiteLLM key file of the alias (step 3b) | Owner (gate, then R4) | Step 4 of the merges |
| 6 | The notice to the household: messages between the agents stop | Owner | Step 7 |
| 7 | The go of the cutover on Telegram, for a time with no other change | Owner (gate) | The host steps |
| 8 | The host: the Telegram account off, the scheduled jobs off, the copy | Owner (host) | Merge 4 |
| 9 | The pull requests of steps 4 and 5, and their checks | Lead writes, owner merges | The exit check |
| 10 | The first messages and the tool calls, in the direct chat and the group | Owner | The exit check |
| 11 | The checks, the backups, the restore test, the heartbeat entry | Lead (the restore test with the owner's go) | The exit check |
| 12 | The test of the Signal copy, the notice of a Signal down time, and the go of the Signal move | Owner (gate) | The Signal move |
| 13 | The host cleanup, after the way back of each channel closes | Owner (host) | None |

## Stop the workflow agent fast

The Renovate reviewer has three parts that let it act: the App at GitHub, the
receiver that makes its runs, and the providers job that gives a run its
tokens. The route that holds is a pull request; the steps before it act at
once. None is tested yet.

1. **Suspend the App installation.** The owner, in the browser, in seconds:
   the settings of the installed App on the account (Installed GitHub Apps,
   Configure), Suspend. GitHub's docs ("Suspending a GitHub App
   installation"): a suspended App "cannot access resources owned by that
   installation account". A run cannot comment, and no new token works.
   - The receiver still makes a run for each call until step 3 lands, and
     each run can spend the plan for up to 40 minutes
     (`activeDeadlineSeconds: 2400`) before it fails at GitHub.
   - The providers job fails at `github-token` each 15 minutes. So
     [AgentPlatformCronJobFailed](#agentplatformcronjobfailed) fires and
     stays firing for the whole stop, and
     [WorkflowProvidersStale](#workflowprovidersstale) fires after 35
     minutes. Both are expected.
2. **End the runs in flight.** Owner approval, with no pull request, so it
   can come before step 3 merges. First read the result of each run job
   (`kubectl -n agents-workflows get jobs -l app.kubernetes.io/name=workflow-run`),
   then `kubectl -n agents-workflows delete job <job>`. The pod gets SIGTERM
   and deletes its sandbox in its grace period of 90 seconds; the Job and its
   kept answer go with it.
3. **Stop the receiver and the providers job.** Owner approval. One pull
   request:
   - `replicas: 0` in `workflows/run-receiver/app/deployment.yaml`: no new
     run. A caller gets no answer.
   - `suspend: true` in the CronJob of `workflows/run-receiver/app/providers.yaml`:
     no new token, and no more failed runs.
   - Leave the sweep on: it deletes each run sandbox that is left.
   - For the merge check, `suspend: true` in
     `workflows/run-receiver/app/merge-check-schedule.yaml` too: no new run.
     A head keeps its last `Merge gate` run, and
     [MergeCheckStale](#mergecheckstale) fires as expected.

   The time: the checks of a pull request of this repository took about 15
   minutes on 2026-11-14, and Flux applies a merge within about a minute
   (the git source polls each minute, and a webhook receiver is there).
   `AgentPlatformWorkloadNotReady` does not fire for a workload scaled to
   zero by a merge. Repeat step 2 for any run that started before the merge.
4. **The way back.** First the owner resumes the App installation. Then
   revert the pull request: the first providers run after the revert then
   gets a token. Check two good runs in a row before the first review.

**Proposal, not approved: a hand step before the merge.** The owner can
decide to stop the receiver by hand while the pull request of step 3 waits
for its checks: `flux suspend kustomization agents-workflows-run-receiver`,
then `kubectl -n agents-workflows scale deploy/run-receiver --replicas=0`.
This is a live change outside git, which R3 of the charter does not allow
as a normal step, so it is not part of the steps above. Git catches up when
the pull request of step 3 merges and the owner runs
`flux resume kustomization agents-workflows-run-receiver`: Flux then applies
`replicas: 0` from git. A resume before that merge starts the receiver
again.

## Move a trust domain to Bedrock by hand

Only a person moves a trust domain from the Claude plan to Bedrock: the
config of the model gateway has no fallback, so nothing moves by itself. The
owner decides each move.

1. **Check the Bedrock path.** Read only: `LiteLLMBedrockCertificateExpiring`
   is not firing. Owner approval: the owner runs "Test a name" of
   [`litellm.md`](litellm.md#test-a-name) for a name already on Bedrock, if
   one is. That test reads the master key of the model gateway from a
   Secret, and it makes a call that Bedrock bills.
2. **Move the name.** Owner approval. One pull request changes the one line
   of the trust domain in `router_settings.model_group_alias` of
   `kubernetes/apps/ai/litellm/app/configmap.yaml`, for example
   `agents-pilot: claude-opus-bedrock` for the pilot alone. A move of the
   main agent (`agents-main`) also moves the finance agent
   (`agents-finance`), in the same pull request.
   [`litellm.md`](litellm.md#moving-a-name-and-back) has the rule.
3. **After the merge.** Reloader starts LiteLLM again, and calls to every
   model fail for the time of one start. A conversation goes on with its
   history; on Bedrock each call is billed by token, and there is no spend
   limit on the agent keys yet.
4. **The way back.** A revert of that merge, at the reset of the plan or
   when the owner decides.

**Tested on 2026-11-13:** the pilot's name moved to Bedrock by one line
(`9ee367b9`, 00:00 UTC) and back to the bridge by one line (`74e6356e`,
00:57 UTC), and the pilot ran its turns on Bedrock between the two.

## At a limit of the Claude plan

One plan is one budget for the owner's own sessions, the build sessions, and
each trust domain on the bridge. At its limit the calls of each of them fail
at the same time, until the limit resets. Nothing moves to Bedrock by itself.
From bridge 0.3.0, `ModelPlanNearLimit` warns before the limit, and the tab
"Limits and security" of the AI board shows the use of each window and its
reset time.

1. **Confirm.** Read only. `ModelBridgeRateLimited` names the trust domain.
   In Loki, `{namespace="ai", app="model-bridge"} |= "engine_error"` shows
   `kind` `rate_limit`. From release 0.2.3 the caller gets HTTP 429 with the
   error type `rate_limit_error`, and the `call` lines show 429. Release
   0.2.3 sends a `retry-after` only when the engine gives the reset time. No
   call has gone through 0.2.3 at a real limit yet.
2. **What fails.** A workflow run fails, and its caller tries again with a
   new key at most 3 times; at a limit each attempt fails, so expect
   `AgentWorkflowRunFailed`. The model gateway sends each call to the bridge
   one time (`1e7d81c2`); the Anthropic SDK of the caller tries 2 more times
   and the reviewer's framework up to 6 attempts. So one model call reaches
   the bridge 18 times at most in one run, and up to 54 times for one review
   when the caller makes its 3 attempts. A personal agent answers the chat
   with an error.
3. **Decide.** The owner: wait for the reset, use less of the plan (the
   build sessions too), or [move a trust domain to Bedrock](#move-a-trust-domain-to-bedrock-by-hand).
   Nothing here is a fix in git.
4. **After the reset.** A review that failed comes back with the next push
   of its pull request, or a new attempt of the caller. Read the next
   `call` lines with status 200.

**Seen so far.** 2026-11-14, from 02:29 to about 05:30 UTC: the 5-hour limit
of the plan, on the bridge before 0.2.3. That bridge logged an
`engine_error` of the kind `rate_limit`, then one of the kind `success`, and
a `call` line with status 200. The caller got an error of the type
`api_error` with the text "the engine ended the turn with an error
(success)", and the run of the review failed with a 502 in 32 seconds. From
release 0.2.3 (`04d7b4a3`) the bridge logs one `engine_error` of the kind
`rate_limit`, the caller gets a 429 `rate_limit_error`, and the `call` line
logs 429. The gateway's one attempt (`1e7d81c2`) keeps its retries from
multiplying.

## Drill: a run job stopped in the middle

A proposal for the readiness of the workflow agents: a run job that stops
in the middle leaves no run sandbox behind, and a Sandbox record that stays
is seen and removed. It is not run yet. Each step that changes the cluster
needs the owner's yes at that time, and the drill runs only when the owner
has approved it. These steps are for run receiver 0.2.0 and later.

**Why.** The run job deletes its sandbox at its end and on SIGTERM; the sweep
deletes a run sandbox older than one hour; the receiver checks the Sandbox
record of each run 60 s after its end. None of these has run on the cluster
for a stopped job.

**When.** Not near a run of the providers job (:07, :22, :37, :52), of the
sweep (:00, :15, :30, :45) or of the daily checks (04:17, 04:47), so each
step is one cause. A start at :09 to :12, :24 to :27, :39 to :42 or :54 to
:57 leaves the run and its record check clear of them. A real review needs
a Renovate pull request at a head with no review yet, and one model call;
at a limit of the plan, wait.

**Steps.**

1. Read only: `kubectl -n agents-workflows get sandboxes.agents.x-k8s.io`
   shows no run sandbox, and no alert of the platform's own rules
   (`kubernetes/apps/ai/agents/monitoring/app/prometheusrule.yaml`, such as
   `AgentRunSandboxTooOld`, `AgentWorkflowRunFailed`,
   `AgentPlatformCronJobFailed` and `AgentPlatformWorkloadNotReady`) fires.
   A chart alert `KubeJobFailed` for a failed Job kept from before the drill
   can fire; note its Job names so a new one is clear. Start a watch
   that prints the run pod, the Sandbox records and the pods of each
   sandbox as they change, and follows the log of the run pod (`get` and
   `logs -f` only).
2. Owner approval: start one run with one call to the receiver, with no
   retry (a real review, with the token in the shell of the owner and never
   on the screen).
3. Read only: wait for the line `INFO run_job: sandbox <name> is ready after
   N s` in the log of the run pod. The input goes to the agent right after
   it, and a review takes 15 to 50 s, so the stop comes 2 to 5 s after that
   line.
4. **Case A, a stop with SIGTERM.** Owner approval:
   `kubectl -n agents-workflows delete pod <run pod> --wait=false`. Pass:
   - the run job logs exit 5 and `sandbox <name> deleted`, and its result
     line says `failed`, `"error": "the run job was stopped"` and
     `"sandbox_deleted": true`;
   - the call gets `502` with that result, and the Job keeps it in the
     annotation `workflow-agents/result`;
   - within 90 s, `get sandboxes.agents.x-k8s.io` shows no run sandbox and
     no sandbox pod is left;
   - about 60 to 70 s after the end of the Job, the annotation
     `workflow-agents/sandbox-record` of the Job says `gone`, and the
     receiver logs no `Sandbox record` line.
   A value `left: <sandbox>` with one `ERROR run_receiver: run <job>: the
   Sandbox record of <sandbox> is still there` line is the fault of the
   gateway that answers a delete with success and keeps the record: case B
   then applies to it.
5. **Case B, a stop with no time to clean.** Owner approval, on a second
   run: `kubectl -n agents-workflows delete pod <run pod> --grace-period=0 --force`.
   The pod object goes at once. The kubelet still sends SIGTERM and gives
   the container about 2 s before it kills it, which is too short for the
   delete of the sandbox in most cases; if the run job logs `sandbox <name>
   deleted`, the case did not leave a sandbox, and its pass is that of case
   A. Pass:
   - the Job fails with no result line; the receiver keeps `failed` with
     `"output_kept": false`;
   - about 60 to 70 s after the end of the Job, the annotation
     `workflow-agents/sandbox-record` says `left: <sandbox>`, found by the
     prefix of the run key, and the receiver logs one ERROR line for it;
   - the sandbox and its pods stay at first (the agent can still post its
     comment);
   - the first sweep after the record is one hour old (within 75 minutes of
     its start) deletes it: the sweep log says `<sandbox> deleted: its
     Sandbox record is gone`, or, if the gateway kept the record, `the
     gateway answered the delete and left the Sandbox record; removed
     through the API` (a delete under the admission policy
     `workflow-sweep-deletes`, and one failed sweep);
   - `AgentRunSandboxTooOld` does not fire.
6. Read only, after each case: no run sandbox in
   `get sandboxes.agents.x-k8s.io`, no sandbox pod, and the lines above in
   Loki: `{namespace="agents-workflows", app="workflow-run"}`,
   `{namespace="agents-workflows", app="run-receiver"} |= "Sandbox record"`
   and `{namespace="agents-workflows", app="workflow-sweep"}`.
7. Record the times, the commands and each pass or fail in the readiness
   checklist of the platform.

**Alerts during the drill.** `AgentWorkflowRunFailed` fires for each
stopped run and clears 2 hours after the start of its Job. The chart rule
`KubeJobFailed` fires for each failed run Job for as long as the Job stays
(7 days). In case B, if the sweep removed the record through the API, its
Job fails: `AgentPlatformCronJobFailed` fires and clears at the next good
sweep, and `KubeJobFailed` fires for the failed sweep Job for as long as it
is kept (26 hours after it ended).

**Rollback.** Nothing to roll back: the drill makes runs and deletes them.
If a sandbox stays past 80 minutes, the alert fires and its section above
applies.
