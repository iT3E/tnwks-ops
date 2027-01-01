# Security platform runbook

What to do when an alert of the security platform fires. The registry, the
rules and the board are in [`security/README.md`](../../security/README.md);
this page is the operator's side. Each alert of the platform links to its
own section here (`runbook_url`).

## Rules for every step

- **Read only, unless the step says "owner approval".** The read-only steps
  are `get`, `describe`, `logs`, a Loki or Prometheus query in Grafana, a
  look at the board, and a read of git. Each other step waits for a yes of
  the owner at that time. A read on a Windows host (a service, a scheduled
  task, an agent, a log or a file there) is not in that list, so it waits
  for the owner too.
- **The cluster of each read.** The `kubectl` reads in the namespace
  `security` are for the cluster of site 2, homelab-wsl-02, where the parts
  of the platform run. Trivy Operator runs on both clusters: for it, read
  the cluster in the label `k8s_cluster` of the alert, homelab-wsl or
  homelab-wsl-02.
- **A fix goes through git.** Change the file in a pull request, and Flux
  applies the merge. Don't edit, patch or scale an object on the cluster by
  hand: Flux puts it back at its next reconcile, and git no longer says what
  runs.
- **A finding stays out of public text.** The ops repository is public. A
  check that fails, a finding, a value of a result or a weakness goes in no
  file, commit message, issue, pull request or comment. The board and the
  stream `findings` in Loki are where a finding is read.
- **The list of accepted findings is the owner's.** It is an encrypted
  Secret (`kubernetes/apps/security/accepted-findings/app/accepted.sops.yaml`).
  Only the owner opens it, changes it and merges the change
  ([`security/README.md`](../../security/README.md#accepted-findings)). An
  agent can draft a line for the owner, outside the repository.
- **Each alert has severity `warning`**, except `WazuhActiveResponseChannel`
  (`critical`) and `WazuhFinding` (`warning` or `critical`, as the level of
  the finding). Each one goes to the default Telegram route of
  Alertmanager. The message links to its section here (`runbook_url`), and
  each rule of Prometheus also links to the board of the site
  (`dashboard_url`).
- **Logs in Loki.** The parts of the platform run in the namespace
  `security` of homelab-wsl-02, and their logs are in its Loki:
  `{namespace="security", app="security-converter"}` (the converter),
  `app="prowler"` (the Prowler runs), `app="api-checks"`, `app="trivy-operator"`
  and `app="trivy-scan-job"`, `app="aws-credentials"` (the refresher) and
  `app="trail-copy"`. Trivy Operator also runs on homelab-wsl, and its logs
  there (`app="trivy-operator"`, `app="trivy-scan-job"`) are in the Loki of
  homelab-wsl. The Vector aggregator of each cluster is
  `{namespace="monitoring", app="vector-aggregator"}`. The security streams
  have the label `security_stream` (`k8s-audit`, `routeros`, `findings`;
  `kubernetes/apps/monitoring/vector/README.md`, "The security streams").

## The alerts

24 alerts cover the platform:

- the 3 rules that `security/generate.py` writes from the registry
  (`SecurityResultLate`, `SecurityHostUnreachable`,
  `SecurityAcceptedFindingExpired`);
- the 10 rules of the group `homelab.security` in `observability/rules.py`;
- 5 rules of the group `homelab.capacity` in `observability/rules.py` for
  the room of site 2, where the platform runs (`LokiSecurityIngestAbovePlan`,
  `NodeContainerMemoryNearLimit`, `WslDriveSpaceLow`,
  `WazuhIndexerVolumeNearFull`, `WazuhIndexStatsFailing`);
- `WazuhFinding`, which the two findings monitors of the Wazuh indexer send
  to the Alertmanager of site 2
  (`kubernetes/apps/security/wazuh-settings/app/scripts/monitors.py`);
- the 4 rules of the settings of the Wazuh indexer, in
  `kubernetes/apps/security/wazuh-settings/app/alerts.yaml`
  (`WazuhActiveResponseChannel`, `WazuhActiveResponseChannelCountStale`,
  `WazuhIndicesOffPolicy`, `WazuhIndicesCountStale`);
- `PeerSiteUnreachable`, in
  `kubernetes/apps/monitoring/kube-prometheus-stack/app/peer-rules.yaml`,
  which `SecurityHostUnreachable` holds.

The generated rule tests (`promtool test rules`, the `rule-tests` job) are
the proof of each expression of the first 18. The cases of
`observability/rule-tests/wazuh-settings.yaml` are the proof of the 4 rules
of the settings, and `security/tests/test_wazuh_findings_monitors.py` checks
the text that the monitors send. The text of an alert names no
check, finding or value ([`security/README.md`](../../security/README.md#the-text-of-an-alert)).

### SecurityResultLate

**What it means.** The newest result of a source for a system is older than
`late_after` of the source, or the source serves no time. The safeguards
that rest on it show "No evidence" on the board. The labels name the system
and the source. The limit of each source is in
`security/registry/sources.yaml` ([`security/README.md`](../../security/README.md#the-cycle-of-each-source)).
While `SecurityHostUnreachable` fires, Alertmanager holds the late alerts of
the systems behind that site. While `SecurityWazuhReadFailing` fires, it
holds the late alerts of the source `wazuh`.

**First reads.**

1. The tab Sources of the board: the age of the last result of each source
   for each system, and the sources that are late.
2. The last run of the source:

   ```sh
   kubectl -n security get cronjob,job,pod
   kubectl -n security get jobs -l app.kubernetes.io/managed-by=trivy-operator
   ```

   For Prowler, the log of the run in Loki
   (`kubernetes/apps/security/prowler/README.md`, "Read a run"). For the
   host check and Wazuh, the task or the agent on the host (owner
   approval: a read on a Windows host). For a stream,
   the newest line of its `security_stream` in Loki.
3. The log of the converter, `{namespace="security", app="security-converter"}`.
   It serves the time of each source from Loki and from the files of
   results (`security/converter/README.md`, "When the converter serves no
   time").

**The fix.** The section of the source that says why a run fails:
`kubernetes/apps/security/prowler/README.md` ("When a run fails"),
`kubernetes/apps/security/trivy-operator/README.md` ("When a scan fails"),
`kubernetes/apps/security/api-checks/README.md`, and for the audit stream
`kubernetes/apps/monitoring/vector/README.md` ("The audit reader"). A change
of a source goes through git. A run by hand before the next schedule is
owner approval.

**When it ends.** When the source reports again: the rule reads the newest
sample of 10 minutes.

**Who decides.** The reads are open. The owner decides a run by hand, and
merges each fix.

### SecurityHostUnreachable

**What it means.** homelab-wsl-02 can not scrape `windows_exporter` on the
host of the other site for 5 minutes. That site is away (its power or its
link), the link between the sites is down, or the exporter on that host
stopped. While it fires, Alertmanager holds the `SecurityResultLate` alerts
with the same `behind_site`, and `PeerSiteUnreachable` of that site
(`alertmanager.yml`). So a loss of the other site gives one alert.

**First reads.**

1. The board `Sites` (`tnwks-sites`): whether the other site reports.
2. In the Prometheus of homelab-wsl-02: `up{job="windows-exporter-security"}`.
3. Whether a planned window of a host is open: the window of the move of a
   distro raises this alert after 5 minutes
   ([`docs/wsl/windows-ansible.md`](../wsl/windows-ansible.md), "Alerts
   during the window").

**The fix.** If the site is away, its power or its link comes back first.
If the site is up, the owner reads the service `windows_exporter` on its
host, and the firewall rule `windows_exporter (Prometheus)`, which admits
the address of site 2 (`windows_monitoring_remote_extra` in the host_vars
of that host); a read on the host is owner approval. A
change of either is an apply of the Windows play (owner approval,
[`docs/wsl/windows-ansible.md`](../wsl/windows-ansible.md)).

**When it ends.** 20 minutes after the first scrape that passes
(`keep_firing_for`), so the results of the systems behind the site come
back before the hold ends: the time of a Wazuh agent comes with the next
snapshot of the manager and the next cycle of the converter. The held
alerts then show if their cause is still there. `PeerSiteUnreachable` of
that site is held for those 20 minutes too.

**Who decides.** The owner: the power and the link of a site, and each
apply on a host.

### SecurityAcceptedFindingExpired

**What it means.** An accepted finding of the system has passed its end
date. The alert counts by system, so it names no check.

**First reads.** The tab Accepted findings of the board: the count past
their end date, by system.

**The fix.** The owner reads the line in the encrypted list. The owner sets
a new end date with a reason, or removes the line and fixes the cause of the
finding ([`security/README.md`](../../security/README.md#accepted-findings)).

**When it ends.** In the cycle of the converter after Flux applies the
merged list.

**Who decides.** The owner only.

### SecurityAcceptedListUnread

**What it means.** The security converter gets no entry from the list of
accepted findings, for 30 minutes
(`homelab_security_converter_accepted_list_read` at 0). The board shows no
accepted finding, and the rule of Trivy Operator mutes none. With no list
at all the value is 1, and no alert fires.

**First reads.** The log of the converter,
`{namespace="security", app="security-converter"}`. It names the line and
the kind of the fault, and no text of the file.

**The fix.** The owner fixes that line of the list
(`security/converter/README.md`, "The form that the converter reads" and "A
file that gives no entry").

**When it ends.** In the cycle after the list is fixed.

**Who decides.** The owner only.

### SecurityAcceptedEntriesSkipped

**What it means.** Entries of the list do not fit, for one hour
(`homelab_security_converter_accepted_skipped_entries` above 0). The
converter skips them, so their findings show as fails on the board.

**First reads.** The log of the converter,
`{namespace="security", app="security-converter"}`. It names each entry by
its number, and why.

**The fix.** The owner fixes those entries (`security/converter/README.md`,
"An entry that the converter skips"). The Prowler runs skip the entries
that are not in the form, and take an entry whose source or system is not
in the registry.

**When it ends.** In the cycle after the list is fixed.

**Who decides.** The owner only.

### SecurityWazuhReadFailing

**What it means.** The security converter on homelab-wsl-02 can not read
the Wazuh indexer, for 15 minutes
(`homelab_security_converter_wazuh_query_success{query="results"}` at 0).
It serves no result and no time of `wazuh` for any system, so the board
shows no evidence for them. While it fires, Alertmanager holds
`SecurityResultLate` of the source `wazuh` (`alertmanager.yml`), so a
failed read gives one alert. It fires before those late alerts.

**First reads.**

1. The log of the converter, `{namespace="security", app="security-converter"}`.
   It says the kind of the fault and the status, and never an answer of the
   indexer.
2. The pods of the indexer and their log
   (`kubernetes/apps/security/wazuh/README.md`).
3. `security/converter/README.md`, "When the converter serves no result":
   a refusal, an answer that does not fit, a bound or the deadline, the
   password or the CA file.

**The fix.** Through git: the indexer, the account `tnwks-converter`, or the
converter. A restart of a pod is owner approval.

**When it ends.** In the cycle after a read passes. The late alerts of
`wazuh` end in the same cycle, as the converter serves the time again.

**Who decides.** The reads are open. The owner merges each fix and approves
a restart.

### SecurityWazuhValuesUnknown

**What it means.** For 30 minutes, documents of the Wazuh state have a value
that is not one of the pinned release:

- an SCA result that is not `Passed`, `Failed` or `Not applicable`
  (`homelab_security_converter_wazuh_sca_other_results` above 0). The check
  of such a document has no result, so its line shows no evidence;
- a severity of a vulnerability that is not `Critical`, `High`, `Medium`,
  `Low` or `-`
  (`homelab_security_converter_wazuh_vulnerability_other_severities` above
  0). Such a vulnerability counts as high, so the line `vulnerabilities`
  fails.

**First reads.** The log of the converter,
`{namespace="security", app="security-converter"}`: one line says which
state has the new values, and not the values. The release of the manager
and of the agents (`kubernetes/apps/security/wazuh/README.md`).

**The fix.** Through git: the converter takes the new values of the release
(`security/converter/README.md`, "The Wazuh source"), with their source
upstream.

**When it ends.** In the cycle after the converter reads the new values.

**Who decides.** The owner merges the change.

### SecurityFindingNew

**What it means.** A check of high or critical severity on the system fails,
and one of these is true: it has more failed resources than at each time of
the day before; it had none one hour before; or it had no result in the day
before (a new check, or one that comes back after more than a day). Only
high and critical alert; the other severities are on the board. A check that
fails again after less than one hour at 0 does not alert again.

It compares one value for each check (the labels `k8s_cluster`, `source`,
`check`, `system` and `standby`, from the record
`homelab:security_check_result_high:max`), so a new pod of a source, or a
change of the severity of a check, is not a new result. Each site fires it
for its own results. On homelab-wsl, a result of the host check has the
label `standby`, and alerts only while homelab-wsl-02 does not scrape its
host. On the first day of a source, each system with a check of high or
critical severity that fails alerts one time.

**First reads.**

1. The tab Systems of the board: the failing safeguards of the system.
2. The detail of the source. For Prowler and the API checks, the stream
   `findings` in Loki, `{security_stream="findings", system="<system>"}`.
   For Trivy Operator:

   ```sh
   kubectl get clustercompliancereport k8s-cis-1.23 -o yaml
   kubectl -n <namespace> get vulnerabilityreports
   ```

A line of the stream `findings` with the check `tnwks-canary`, or the
control 5.1.8 of Trivy Operator while `app/canary.yaml` is in its resources,
is the test finding of the canary
([`security/README.md`](../../security/README.md#the-canary)): no fix.

**The fix.** Fix the cause through git, or the owner accepts the finding in
the encrypted list with a reason and an end date
([`security/README.md`](../../security/README.md#accepted-findings)). The
finding stays out of the text of the pull request.

**When it ends.** After one hour.

**Who decides.** The owner: whether a finding is fixed or accepted.

### SecurityImagesNotScanned

**What it means.** Images that run on a cluster with Trivy Operator have had
no vulnerability report for 36 hours (the `late_after` of `trivy`). A report
counts for a running image when it has its digest, or the same namespace,
container and image reference
(`kubernetes/apps/security/trivy-operator/README.md`, "The digest of a
report"). While one image has no report, the check `image-vulnerabilities`
of the cluster keeps a fail, and shows "no evidence" in place of a pass.
Each site fires it for its own cluster.

**First reads.** The scan jobs and the log of the operator:

```sh
kubectl -n security get jobs -l app.kubernetes.io/managed-by=trivy-operator
```

The log of the operator is `{namespace="security", app="trivy-operator"}`
in Loki.

`kubernetes/apps/security/trivy-operator/README.md`, "When a scan fails",
has the usual causes.

**The fix.** Add the registry to the network policy of the scan jobs, or
move the image to a public registry. For an image that no scan can read, the
owner adds an entry to the accepted list, an object in the form
`{"source": "trivy", "check": "images-not-scanned", "system": "<the cluster>", "reason": "<why>", "until": "YYYY-MM-DD"}`.
It mutes the alert of that cluster until its end, and
`SecurityAcceptedFindingExpired` tells the owner at the end. The entry also
mutes a new image with no report on the cluster, so keep the end near.

**When it ends.** When each running image has a report. Its 36 hours start
again at the end of an entry, and each time the count of images with no
report is 0 for one evaluation.

**Who decides.** The owner: each entry of the accepted list.

### SecurityImagesScannedByTag

**What it means.** For 7 days, containers on a cluster with Trivy Operator
have run an image that no report has, and the report of their reference
counts for them (`homelab:security_trivy_containers_by_reference:count`
above 0). The tag was pushed again after the node pulled it, so the report
is of the image that the tag points to now, not of the image that runs
(`kubernetes/apps/security/trivy-operator/README.md`, "The digest of a
report"). Each site fires it for its own cluster.

**First reads.** The board, tab Sources, "Images scanned by tag only", has
the count.

**The fix.** Restart the workload, so that it pulls the image of the tag
(owner approval), or pin a digest in its pod spec through git. To keep a tag
that moves, the owner adds an entry to the accepted list in the form
`{"source": "trivy", "check": "images-scanned-by-tag", "system": "<the cluster>", "reason": "<why>", "until": "YYYY-MM-DD"}`.
It mutes the alert of that cluster until its end.

**When it ends.** When the count is 0.

**Who decides.** The owner: a restart, and each entry of the accepted list.

### SecurityCertificateExpiring

**What it means.** A certificate for IAM Roles Anywhere of the namespace
`security` on homelab-wsl-02 ends within 30 days. The AWS sessions of one
tool of the platform come from it, and stop when it ends. The refresher
writes the end of each certificate to the renew time of its Lease, and the
rule reads `kube_lease_renew_time`. The label `lease` names the Lease.

**First reads.**

```sh
kubectl -n security get lease
kubectl -n security get cronjob aws-credentials
kubectl -n security get job
```

The log of the refresher is `{namespace="security", app="aws-credentials"}`.

**The fix.** Make a new certificate for the same CN, put it in its SOPS
Secret, and merge (`kubernetes/apps/security/aws-credentials/README.md`,
"When a certificate ends").

**When it ends.** At the next run of the refresher after the merge.

**Who decides.** The owner: the certificate and its Secret.

### SecurityTokenExpiring

**What it means.** An API token of a Prowler run ends within 30 days. The
daily run of that provider reads with the token, and fails when it ends. The
owner writes the end date of each token to the renew time of its Lease
(`kubernetes/apps/security/prowler/app/lease-*-token.yaml`). A Lease that
nobody set has a date in the past, so the alert fires at once.

**First reads.** `kubectl -n security get lease`, and the date in the file
of the Lease in git.

**The fix.** Make a new token, put it in its SOPS Secret, write its end date
to the Lease, and merge them in one pull request
(`kubernetes/apps/security/prowler/README.md`, "When a token ends"). Change
the date in git only: Flux puts back an edit of the Lease.

**When it ends.** When the Lease has the new date.

**Who decides.** The owner: the token and its Secret.

### SecurityAuditLinesRefused

**What it means.** The sink `loki_security_audit` of a Vector aggregator
dropped a request that Loki refused, and Vector does not send it again. It
fires at the first refused request and holds for 15 minutes after the last
one. Loki refuses a line that is older than 7 days, or more than one hour
older than the newest line of its stream. A request that got no answer is
not in this alert: Vector sends it again.

**First reads.**

1. The log of the aggregator of the cluster in the label `k8s_cluster`,
   `{namespace="monitoring", app="vector-aggregator"}`: the answer of Loki.
2. The number of lines, in Prometheus:
   `vector_component_discarded_events_total{component_id="loki_security_audit"}`.
3. `kubernetes/apps/monitoring/vector/README.md`, "The audit reader": how
   the reader sends the audit files of the node.

**The fix.** The repository has no procedure for this case. The owner
decides, from the answer of Loki.

**When it ends.** 15 minutes after the last refused request.

**Who decides.** The owner.

### LokiSecurityIngestAbovePlan

**What it means.** The Loki of homelab-wsl-02 took in more than twice the
planned bytes of its 90-day streams in a day, before compression. The plan
is 1.2 GB a day (`SECURITY_INGEST_PLAN_GB` in `observability/rules.py`,
with its parts in the comment there), so the alert fires above 2.4 GB in 24
hours, for one hour.

**First reads.**

1. The board `Observability` (`tnwks-observability`).
2. The stream that grew, in Loki:
   `sum by (security_stream, k8s_cluster) (bytes_over_time({security_stream=~".+"}[1d]))`.
3. In Prometheus:
   `sum by (k8s_cluster) (increase(loki_distributor_bytes_received_total{retention_hours="2160"}[1d]))`.

**The fix.** Lower the volume of that stream at its source, or its
retention. The repository has no step for either; the owner decides.

**When it ends.** When the bytes of the last 24 hours are under twice the
plan.

**Who decides.** The owner.

### NodeContainerMemoryNearLimit

**What it means.** A worker of homelab-wsl-02 is near the memory limit of its
node container for 15 minutes: worker 1, where the parts of the platform run,
past 90% of 22 GiB, or worker 2 past 95% of 13 GiB. The limits are
`memory_nodes` and `memory_workers` of `talos_clusters` in the Ansible
inventory, and `CAPACITY_NODES` in `observability/rules.py`.
The scheduler does not see it, because the node reports the memory of the
whole WSL VM. This alert warns; it stops nothing.

**First reads.** The read-only steps of "Room on site 1" in
[`docs/operations/observability-operations.md`](../operations/observability-operations.md)
hold for these nodes too (put in the node that the alert names):

```sh
kubectl get --raw /api/v1/nodes/homelab-wsl-02-worker-1/proxy/stats/summary
kubectl top pod -A --sort-by=memory
kubectl get pod -A -o wide
```

**The fix.** With the go of the owner, move or shrink one pod: lower its
replicas, or move it with a node selector to another worker that has room.
More memory for the node is a size in `memory_nodes`, within the memory of
the WSL VM, and the rule then needs that size too.

**When it ends.** When the working set is under 90%.

**Who decides.** The owner.

### WslDriveSpaceLow

**What it means.** The drive under the WSL disk of the Windows host of site
2 has had less than 100 GB free for 15 minutes (`CAPACITY_DRIVE_FLOOR_GB`
in `observability/rules.py`). The disk file of the distro holds the
cluster and the stores of the platform, and WSL stops when that drive is
full. Site 1 evaluates the rule, as it scrapes both Windows hosts.

**First reads.**

1. The board `Hosts` (`tnwks-hosts`): the free space of the drive.
2. In the Prometheus of site 1:
   `min by (instance, volume) (windows_logical_disk_free_bytes{volume="C:"})`.
3. The stores of the cluster of site 2, the largest first:

   ```sh
   kubectl get pvc -A
   ```

   and in its Prometheus,
   `sort_desc(max by (namespace, persistentvolumeclaim) (kubelet_volume_stats_used_bytes))`.

**The fix.** The stores of the cluster delete at a set age: lower the age
of the largest one through git, or free space on the drive. The disk file
of WSL does not give back space that the distro freed until it is
compacted. On a host in the phase `done` of the move, the compaction is
the task of SYSTEM `tnwks-vhdx-compact-system`, run on demand
([`docs/wsl/windows-ansible.md`](../wsl/windows-ansible.md), "The start
tasks of the account that owns the distro"). Before the phase `done`, it
is the older task `tnwks-vhdx-compact` of the same role
(`windows_wsl_maintenance`). Each runs `wsl --shutdown`, which ends each
running distribution of the account that owns the distro and its WSL VM,
so the cluster of site 2 and the platform stop for the run, not only the
distro. The compaction is owner approval.

**When it ends.** When the drive has 100 GB free again.

**Who decides.** The owner: the age of a store, the space on the drive, and
each compaction.

### WazuhIndexerVolumeNearFull

**What it means.** The indices of the Wazuh indexer on homelab-wsl-02 have
taken more than 80% of the request of its claim for an hour
(`WAZUH_INDEXER_SHARE` and `WAZUH_INDEXER_CLAIM` in `observability/rules.py`).
The request is 30 GiB (`kubernetes/apps/security/wazuh/ks.yaml`). The bytes
are those of the index stats that the security converter reads each 5
minutes, with the replicas
([`security/converter/README.md`](../../security/converter/README.md),
"The Wazuh source"), and not the whole volume: the write log of each shard
is not in them. The converter reads the indices of Wazuh only (`wazuh-*`,
`.ds-wazuh-*`, `.wazuh-*`), so the system indices of the indexer
(`.opendistro*`, `.plugins*`, `top_queries-*`) are not counted. The class
`local-path` enforces no size, so the indexer goes on writing past the
claim. It stops writes only at its flood stage, 95% of the disk of the WSL
VM (the nodes' /var). The Windows drive under it usually fills first, and
WslDriveSpaceLow covers that. At the flood stage events drop (Design Doc
0004, section 7, rows 10 and 14).

The alert reads the index stats only. While
`homelab_security_converter_wazuh_query_success{query="index-stats"}` is 0,
the converter serves no size, and this alert can not fire.
`WazuhIndexStatsFailing` warns in that case.

**First reads.**

1. In the Prometheus of site 2, the largest indices first:
   `sort_desc(homelab_security_wazuh_index_size_bytes)`.
2. The share of the claim:
   `sum(homelab_security_wazuh_index_size_bytes) / max(kube_persistentvolumeclaim_resource_requests_storage_bytes{namespace="security",persistentvolumeclaim="wazuh-indexer-wazuh-indexer-0"})`.
3. The growth of a day:
   `sum(homelab_security_wazuh_index_size_bytes) - sum(homelab_security_wazuh_index_size_bytes offset 1d)`.

**The fix.** Each stream of host events, findings and metrics deletes at
its age, by the policies of tnwks
([`kubernetes/apps/security/wazuh/README.md`](../../kubernetes/apps/security/wazuh/README.md)).
Lower the age of the stream that grew, or raise the claim, in a pull
request. A lower age deletes data, so its merge is the owner's (R4). The
content of the feed is held twice while the indexer rebuilds it, so a
rebuild can raise the share for a while.

**When it ends.** When the indices take 80% of the claim or less.

**Who decides.** The owner: each age and the size of the claim.

### WazuhIndexStatsFailing

**What it means.** The read of the index stats of the Wazuh source of the
security converter has failed in each cycle for an hour, while the read of
the results passes. The converter serves no size of the indices, so
`WazuhIndexerVolumeNearFull` can not fire. When the read of the results
fails too, `SecurityWazuhReadFailing` fires, and this alert stays quiet.

**First reads.**

1. The log of the converter in the Loki of site 2:
   `{namespace="security", app="security-converter"} |~ "size of the indices|index stats"`.
   It names the kind of the fault, never a value.
2. In the Prometheus of site 2:
   `homelab_security_converter_wazuh_query_success{query="index-stats"}`.
3. The causes that
   [`security/converter/README.md`](../../security/converter/README.md),
   "When the converter serves no result", lists for the index stats: a
   failed read, or a shard of the stats that failed. A right of the user
   `tnwks-converter` on the index stats that changed is a fix in
   `kubernetes/apps/security/wazuh-settings/app/config/accounts.json`.

**The fix.** Through git, for the cause that the log names.

**When it ends.** In the cycle after a read of the index stats passes.

**Who decides.** The owner, for a change of the rights of the user.

### WazuhFinding

**What it means.** The Wazuh indexer on homelab-wsl-02 has a new finding of
level `high` or `critical` in its findings streams
(`wazuh-findings-v5-*`) in the last 24 hours. Two monitors of the indexer,
one for each level, search each minute and group the findings by the ID of
the Wazuh rule and the name of the agent. Each one sends one alert to the
Alertmanager of site 2 for a rule and an agent that are new in its search,
and not again while they stay in it. The search goes back 24 hours by the
`@timestamp` of the finding, the time the engine received its event, so it
also takes a finding that the indexer wrote late. The level gives the
severity: `high` is `warning`, and `critical` is `critical`. The label
`rule_agent` has the rule ID and the agent name, with a comma between them,
and the label `cluster` the site. The agent name is the system: its line in
`security/registry/systems.yaml` names it as `wazuh_agent`. A finding with
no agent name has the agent `none`. The alert carries no other field of the
finding.

Each new rule and agent stays its own alert in a run with many: the indexer
sets `plugins.alerting.max_actionable_alert_count` to `-1` (no bound) as a
node setting, in the patch of the StatefulSet `wazuh-indexer` in
`kubernetes/apps/security/wazuh/ks.yaml`. With the default of 50, a run with
more alerts would send one message with all the keys. Alertmanager bounds
the messages: it groups the WazuhFinding alerts by `alertname` and sends a
group at most each 5 minutes (`group_interval`), and the Telegram message
prints 8 alerts of a group and the total. A persistent or transient cluster
setting that `admin` writes overrides the node setting: read
`GET _cluster/settings` when one run sends one message with many keys.

The monitor sends no end time, so Alertmanager resolves the alert after its
resolve timeout (5 minutes, the default). While a `critical` WazuhFinding is
active, the inhibit rule of Alertmanager (a `critical` alert holds a
`warning` alert with the same `alertname` and `namespace`) holds each
`high` one. The monitor sends only new findings, so it does not send that
`high` finding again: read it on the dashboard. Step 2 of the settings of the
indexer writes the monitors from git when `notifications-enabled` is `true`
([`kubernetes/apps/security/wazuh/README.md`](../../kubernetes/apps/security/wazuh/README.md),
"Findings notifications").

**First reads.**

1. In the Wazuh dashboard of site 2 (`wazuh.<internal domain>`, the Wazuh
   reader group), the findings of the 24 hours before the alert, with
   `wazuh.rule.id` and `wazuh.agent.name` of the label `rule_agent`: the
   host and the text of the finding. The time of the finding can be up to
   24 hours before the alert, when the indexer wrote it late.
2. The rule of that ID in the ruleset of the pinned release: what it
   detects.
3. For an agent of a Windows host or a distro, the state of that host in
   git (`infrastructure/ansible`) and on the board.

**The fix.** Fix the cause through git, in the role or the setting that
the finding names. A step on a host waits for the owner (see "Rules for
every step"). A change of a rule of Wazuh is a change of the manager in
git. The finding stays out of the text of the pull request.

**When it ends.** 5 minutes after Alertmanager gets it. A rule and an agent
send a new alert only after a search with no finding of them. So a later
finding of the same rule and agent, while an earlier one is still in the
24 hours of the search, sends no alert: read it on the dashboard.

**Who decides.** The owner: whether a finding is fixed, and each step on a
host.

### WazuhActiveResponseChannel

**What it means.** The Wazuh indexer on homelab-wsl-02 has an
active-response notification channel
(`homelab_security_wazuh_active_response_channels` above 0). The design runs
no active response: the indexer allows webhook channels only and sets the
cap of active-response channels to zero
([`kubernetes/apps/security/wazuh/README.md`](../../kubernetes/apps/security/wazuh/README.md),
"Findings notifications"). So the indexer runs a setting that is not the
one of git, or someone made the channel. The severity is `critical`. Step 2
counts the channels before and after it writes the findings monitors, and
stops with no write when the count is above 0, so the Job fails too
(`KubeJobFailed`). That run writes no count of the indices, so
`WazuhIndicesCountStale` follows after about a day.

**First reads.**

1. The log of step 2 in the Loki of site 2,
   `{namespace="security", app="wazuh-settings"}`: the line with the count.
2. In git, the settings of the indexer: the patch of the StatefulSet
   `wazuh-indexer` in `kubernetes/apps/security/wazuh/ks.yaml`
   (`plugins.notifications.max_active_responses`,
   `opensearch.notifications.core.allowed_config_types`), and the startup
   hook `kubernetes/apps/security/wazuh/app/config/indexer-notifications.sh`.
3. `flux get kustomizations -A | grep wazuh` and
   `kubectl -n security get statefulset wazuh-indexer -o yaml`: whether the
   indexer runs the settings of git.
4. The list of channels of the indexer, in the Wazuh dashboard, by the
   owner as the Wazuh administrator: the channel, and who made it.

**The fix.** Owner approval: the owner deletes the channel, and reads how
it came. When the indexer does not run the settings of git, fix that
through git. Treat a channel that nobody made as a security event.

**When it ends.** At the next count of 0: the daily run of step 2 (08:22
UTC), or a new Job after a merge. To count again at once, the owner
deletes the failed Job, and Flux makes it again.

**Who decides.** The owner: the delete of the channel, and each restart.

### WazuhActiveResponseChannelCountStale

**What it means.** For 15 minutes, the converter serves no count of the
active-response channels, or the count is more than 26 hours old
(`homelab_security_wazuh_active_response_channels_timestamp_seconds`). Step
2 writes `wazuh-settings/channels.json` at each run, daily and after a
merge ([`security/converter/README.md`](../../security/converter/README.md),
"The count file of the Wazuh settings"). So the runs of the last day did
not count, or the converter does not read the file. When the count is
missing, `WazuhActiveResponseChannel` can not fire. A stale count is still
served, and the alert reads it.

**First reads.**

1. The Jobs of step 2:
   `kubectl -n security get jobs -l app.kubernetes.io/name=wazuh-settings`,
   and `kubectl -n security get cronjob wazuh-settings`.
2. The log of step 2, `{namespace="security", app="wazuh-settings"}`: a run
   that stopped before the count. Step 2 counts the channels after the
   policies and the moves, so a stop at the login, a policy write, a move
   or the wait for the channel leaves no count.
3. The log of the converter,
   `{namespace="security", app="security-converter"}`, for the count file.
4. `flux get kustomizations -A | grep wazuh-settings`.

**The fix.** Through git, for the cause that the log names. To run step 2
again after a failure, the owner deletes the failed Job, and Flux makes it
again.

**When it ends.** In the cycle of the converter after a run of step 2
writes the count.

**Who decides.** The owner: each delete of a Job, and each fix.

### WazuhIndicesOffPolicy

**What it means.** An index of a Wazuh stream on homelab-wsl-02 has a
policy ID that is not the policy of tnwks of its stream, or has no policy
(`homelab_security_wazuh_indices_off_policy` above 0, from
`wazuh-settings/indices.json`). The age of the data of that index is not
the age of git
([`kubernetes/apps/security/wazuh/README.md`](../../kubernetes/apps/security/wazuh/README.md),
"Retention"). Step 2 moves each index to its policy at each run. A move
can miss: a kill or a crash during a move, a move that did not apply in
time, or a run that moved nothing in the hour before a certificate
renews. An index on the policy of tnwks that stopped at a failed step of
ISM does not count here: it shows in
`homelab_security_wazuh_indices_failed`, and the run of step 2 fails, so
`KubeJobFailed` fires (see the note below).

**First reads.**

1. In the Prometheus of site 2, the stream:
   `homelab_security_wazuh_indices_off_policy > 0`, with
   `homelab_security_wazuh_indices_no_policy` and
   `homelab_security_wazuh_indices_failed`.
2. The log of the last run of step 2,
   `{namespace="security", app="wazuh-settings"}`: the moves (`applied`,
   `pending` or `skipped`).
3. "What step 2 does" in the Wazuh README.

**The fix.** A missed move needs no fix: the next daily run (08:22 UTC)
moves the index again.

**When it ends.** At the next count of 0, in the cycle of the converter
after the run.

**Who decides.** The owner: each age.

**A note on a failed step.** When `KubeJobFailed` fires for a Job of step
2 and `homelab_security_wazuh_indices_failed` is above 0, an index stopped
at a failed step of ISM. Fix the cause through git, then the owner, as
`admin`, retries each failed index (the Wazuh README, "What step 2 does").
Step 2 does not retry. The owner decides each retry.

### WazuhIndicesCountStale

**What it means.** For 15 minutes, the converter serves no count of the
indices off their policy, or the count is more than 26 hours old
(`homelab_security_wazuh_indices_timestamp_seconds`). Step 2 writes
`wazuh-settings/indices.json` at each run, daily and after a merge
([`security/converter/README.md`](../../security/converter/README.md),
"The count file of the Wazuh settings"). So the runs of the last day did
not count, or the converter does not read the file. When the count is
missing, `WazuhIndicesOffPolicy` can not fire. A stale count is still
served, and the alert reads it.

**First reads.**

1. The Jobs of step 2:
   `kubectl -n security get jobs -l app.kubernetes.io/name=wazuh-settings`,
   and `kubectl -n security get cronjob wazuh-settings`.
2. The log of step 2, `{namespace="security", app="wazuh-settings"}`: a run
   that stopped before the count. Step 2 counts the indices last, so a stop
   at the login, a policy write or the findings monitors leaves no count.
   An active-response channel stops the run there
   (`WazuhActiveResponseChannel`).
3. The log of the converter,
   `{namespace="security", app="security-converter"}`, for the count file.
4. `flux get kustomizations -A | grep wazuh-settings`.

**The fix.** Through git, for the cause that the log names. To run step 2
again after a failure, the owner deletes the failed Job, and Flux makes it
again.

**When it ends.** In the cycle of the converter after a run of step 2
writes the count.

**Who decides.** The owner: each delete of a Job, and each fix.

### PeerSiteUnreachable

**What it means.** The Prometheus of the other WSL site has not answered
the `peer-federate` job of this site for 10 minutes
(`up{job="peer-federate"} == 0`). The other site is down, or its LAN bridge
(port 9090) or its Prometheus is. A site that is down can not send its own
alerts; healthchecks.io covers that case too. While `SecurityHostUnreachable`
fires for the same site, Alertmanager holds this alert. It also holds it
while `LanServiceUnreachable` fires for port 9090 of the same site: the probe
takes the same path, and names the address
([`docs/wsl/lan-exposure.md`](../wsl/lan-exposure.md#lanserviceunreachable)).

**First reads.**

1. The board `Sites` (`tnwks-sites`).
2. `up{job="peer-federate"}` in the Prometheus of this site.
3. Whether a planned window of a host is open
   ([`docs/wsl/windows-ansible.md`](../wsl/windows-ansible.md), "Alerts
   during the window").
4. If the other site is up: "A reader can not reach Prometheus" in
   [`docs/operations/observability-operations.md`](../operations/observability-operations.md).

**The fix.** The repository has no procedure past those reads: the power
and the link of a site, and its LAN bridge, are the owner's.

**When it ends.** At the first federation scrape that passes.

**Who decides.** The owner.
