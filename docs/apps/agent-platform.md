# Agent platform

The parts that run AI agents on homelab-wsl, each in its own trust domain.
A trust domain is one namespace with its own sandbox gateway, secrets and
network policies; code that an agent runs goes into a sandbox of its own
domain. Manifests: `kubernetes/apps/ai/agents/`. Only homelab-wsl lists them
(`kubernetes/clusters/wsl/apps/kustomization.yaml`); no other cluster gets
these parts.

| Part | Namespace | Manifests |
| --- | --- | --- |
| Sandbox controller (Agent Sandbox) | `agent-sandbox-system` | `sandbox-controller/` |
| Trust domain of the main personal agent | `agents-main` | `main/` |
| The fetch proxy of the main agent ([Web fetch of the main agent](#web-fetch-of-the-main-agent)) | `agents-main` | `main/fetch-proxy/` |
| Trust domain of the finance agent | `agents-finance` | `finance/` |
| Trust domain of the infra agent of the owner, and its tool servers ([The infra agent](#the-infra-agent)) | `agents-infra` | `infra/` |
| The lab: a disposable gateway for POC tests of patched OpenClaw builds, at site 2 only ([The lab](#the-lab)) | `agents-lab` | `lab/` |
| Trust domain of the household agent: the coordinator, finance and health ([The household agent](#the-household-agent)) | `agents-household` | `household/` |
| Trust domain of the workflow agents, and their run receiver | `agents-workflows` | `workflows/` |
| Model bridge, next to the model gateway | `ai` | `../model-bridge/` |
| Alert rules of the platform, and the heartbeat check | `monitoring` | `monitoring/` |

## Trust domains

Each trust domain directory has a `namespace.yaml` and a `kustomization.yaml`
that lists its apps. The namespace of each app comes from `targetNamespace`
in its `ks.yaml`, so the namespace (`agents-<name>`) differs from the
directory name.

- **Pod Security:** each namespace enforces the `restricted` level.
- **Default deny:** a `NetworkPolicy` denies ingress and egress for every pod
  but the supervisor pods of sandboxes (label `openshell.ai/managed-by`). The
  sandbox gateway gives each sandbox its own policies when it makes it: the
  workload pod (label `openshell.ai/boundary-role: workload`) gets no egress,
  DNS included, and its supervisor carries the egress that the sandbox policy
  approves.
- **DNS:** a `CiliumNetworkPolicy` lets the pods of the trust domain (the
  gateway, the agent, the checks) resolve names through Cilium's DNS proxy,
  so a policy here can allow a host name (`toFQDNs`). It selects no pod of a
  sandbox (`openshell.ai/managed-by` or `openshell.ai/boundary-role`): a
  sandbox resolves names through its own resolver, which its supervisor
  answers by the sandbox policy, and the supervisor resolves through its own
  egress policy. Nor a pod with the label `agents.home.arpa/dns`: it has a
  rule of its own for the names it needs only
  ([The finance app](#the-finance-app)).
- Each app adds its own allow rules next to its manifests.
- The label `agents.home.arpa/trust-domain` names the trust domain of a
  namespace.

## Sandbox gateways

Each trust domain runs its own [OpenShell](https://github.com/NVIDIA/OpenShell)
gateway (`<name>/sandbox-gateway/`), so no trust domain can list, reach or
use the sandboxes and providers of another. It makes the sandboxes of its
domain in its own namespace, through the sandbox controller.

| What a caller in the trust domain uses | Value |
| --- | --- |
| Gateway address | `https://openshell.agents-<name>.svc.cluster.local:8080` |
| Client certificate | Secret `openshell-client-tls` in the same namespace: `ca.crt`, `tls.crt`, `tls.key` |
| Server name in the certificate | `openshell.agents-<name>.svc.cluster.local` (also the short forms) |

- **Chart:** `oci://quay.io/ai-openshell/charts/openshell`, from an
  `OCIRepository` in each namespace. The gateway, supervisor and sandbox
  images follow the chart version and come from `quay.io/ai-openshell`.
  The copies move in one Renovate PR. Before 0.1.10 the chart was
  `oci://ghcr.io/nvidia/openshell/helm-chart`. From 0.1.10 the gateway
  mints GitHub App tokens (the github-app provider).
- **Workload image of infra:** `ghcr.io/it3e/tnwks-sandbox-image`, by tag
  and digest at `plugins.entries.openshell.config.from` of
  `infra/agent/config/openclaw.json`: python slim with git, pytest, PyYAML,
  ruff, kustomize and kubeconform (its README holds the contract). Renovate
  moves the pin and automerges it, as our other images
  ([renovate.md](../operations/renovate.md)). The other trust domains keep
  `python:3.13-slim`.
- **Certificates:** cert-manager (`certManager.enabled`) makes a certificate
  authority for each gateway (a self-signed `Issuer`, then a CA `Issuer`),
  the server certificate and the client certificate, valid for a year and
  renewed 30 days before they end. The chart's hook makes only the signing
  key of the sandbox tokens. The key that encrypts provider credentials is a
  Secret the chart makes once and keeps (`helm.sh/resource-policy: keep`).
- **Telemetry:** off (`server.telemetryEnabled: false`); the chart's default
  sends it from the gateway and the sandbox supervisors.
- **Storage:** the gateway's SQLite database (1 GiB) and each sandbox
  workspace (2 GiB) are on `${STORAGE_CLASS_DEFAULT}`.
- **Network policy:** `sandbox-gateway` lets only pods of its own namespace
  reach port 8080: the callers of the trust domain and the supervisors of its
  sandboxes. The listener accepts a connection with no client certificate and
  checks each call, and a service that a sandbox exposes through the gateway
  needs no certificate, so this policy is what keeps other trust domains out.
  The gateway reaches the API server and the pods of its own namespace.

## Sandbox controller

[Agent Sandbox](https://github.com/kubernetes-sigs/agent-sandbox) makes the
pods of a `Sandbox` record (`agents.x-k8s.io/v1beta1`). One controller serves
the cluster.

- Upstream publishes its chart in the repository only (`helm/`), so a Flux
  `GitRepository` reads it at the release tag, and the HelmRelease builds the
  chart again for each new tag (`reconcileStrategy: Revision`, since the
  chart version doesn't move with the release).
- The CRDs come from the chart's `crds/`. Helm leaves those alone on an
  upgrade, so the HelmRelease sets `upgrade.crds: CreateReplace`.
- The controller image is pinned by tag and digest. The tag must match the
  `GitRepository` tag: Renovate opens one PR for each, and both are patch
  updates that merge when CI is green.
- The chart puts its version and `image.tag` in two labels (`helm.sh/chart`,
  `app.kubernetes.io/version`). Neither value is a valid label value here:
  Flux gives the chart the version `0.1.4+<commit>` for each tag, and the tag
  holds the digest. A `postRenderers` patch in the HelmRelease removes both
  labels; no selector uses them.
- The namespace has the `restricted` Pod Security level and a policy that
  denies by default. The controller reaches the API server and DNS only.

## Network policy and the Cluster Mesh

The two WSL clusters are one Cilium Cluster Mesh, and a policy selector with
no cluster label can match pods of the other cluster
([`docs/wsl/multi-site.md`](../wsl/multi-site.md#global-services)). Every
policy here that names a peer also names this cluster
(`io.cilium.k8s.policy.cluster: ${CLUSTER_NAME}`). The policies that the
charts make have no cluster label; they stay local because Cilium 1.19 sets
`clustermesh.policyDefaultLocalCluster: true` by default, and the Cilium
HelmRelease (`kubernetes/apps/kube-system/cilium/app/helmrelease.yaml`) does
not change it.

## The backup mover and ConfigMaps

The mover roles of kopiur give `get` and `patch` on each ConfigMap of the
namespace where a mover runs. In a trust domain that reaches the config and
the scripts of the agent pod: the kubelet updates a mounted ConfigMap in the
running pod, and each later start of the pod reads it.
At kopiur 0.11.7 a mover writes a ConfigMap only for the result of a
repository bootstrap or discovery run, and those runs go in `kopiur-system`.
A snapshot or a restore writes none.

So the admission rule `agents-backup-mover-configmaps`
(`kubernetes/apps/ai/agents/admission/`) refuses each create, change or
delete of a ConfigMap by a mover ServiceAccount (`kopiur-mover`,
`kopiur-snapshot-replication-mover`, `kopiur-stream-mover`) in a namespace
with the label `agents.home.arpa/trust-domain`. Reads, and the status writes
of the mover, are not affected. A namespaced `Repository` in a trust domain
would bootstrap there and need a change of the rule.

What the rule does not change: the mover still gets the credentials that
kopiur projects before each run. Those are the session and the password of the
repository of the agent trust domains, which reach `kopiur-agents/` only
([Backups of the agent trust domains](#backups-of-the-agent-trust-domains)).

A refusal fires `AgentBackupMoverConfigMapDenied` ([Alerts](#alerts)). The
API server counts the refusals of a policy
(`apiserver_validating_admission_policy_check_total`), and the scrape of the
API server on homelab-wsl keeps the series of this policy with
`enforcement_action="deny"` and no other
(`kubernetes/clusters/wsl/apps/kustomization.yaml`).

To check: `kubectl get validatingadmissionpolicy agents-backup-mover-configmaps`,
and after the next snapshot of a trust domain,
`kubectl -n agents-pilot get snapshots.kopiur.home-operations.com` shows the
newest one `Succeeded`.

## The workspace share of a sandbox

Effort 0017 moves the workspace of each agent onto its NFS share. Two cluster-wide policies in `kubernetes/apps/ai/agents/admission/app/workspace-share.yaml` (Kustomization agents-admission) do it when a sandbox pod is made, with no change to OpenShell or OpenClaw:

- MutatingAdmissionPolicy `agents-sandbox-workspace-share`: a pod with the label `openshell.ai/boundary-role: workload` whose volume `workspace` is a claim gets the claim `workspace-share` of its namespace in that volume, which OpenShell mounts at /sandbox.
- ValidatingAdmissionPolicy `agents-sandbox-workspace-guard`: refuses such a pod when its volume `workspace` is anything else, so a sandbox never starts on a new, empty claim. Both policies fail closed.

Both bindings select the namespaces with the label `agents.home.arpa/workspace-share: "true"`. Only `agents-infra` has it, since phase 3 ([The move of infra onto its share](#the-move-of-infra-onto-its-share)); each other agent gets it in its own phase, and removing it is the way back. The policies act on a pod CREATE only, so a running sandbox keeps its volume, and the next sandbox pod that is made gets the share. agents-household has three agents in one namespace and policies of its own ([The household shares](#the-household-shares)), so it never gets the label. A workload pod with no volume `workspace` passes both policies. OpenShell still makes the claim of each sandbox (`workspace-default--<sandbox>`): once the share is mounted no pod uses that claim, so it stays empty, and Pending, as local-path binds a claim at its first pod. `observability/tests/test_agent_workspace_admission.py` pins the policies and runs their cases on a throwaway API server in Docker (`kubernetes/apps/ai/agents/admission/tests/run.sh`): the mutation; the refusal of a workspace that is not a claim, and of any workspace when the mutation is gone; and a pod that is not a workload pod, or is in a namespace with no label, left alone.

## The household shares

The three household agents get one share each (effort 0017): the coordinator `/vault-main` and finance `/vault-finance`, both in place, and health `/agents-household-health`. The claims in `agents-household` are `workspace-share-<agent>` to write and `workspace-share-<agent>-ro` to read (`household/workspace-share/`). Since the switch each share is the workspace of its agent: the sandbox has it at `/sandbox`, and the gateway at `/home/node/data/state/workspace-<agent>`. The notes are in the workspace, so the agents have no vault tools, and the memory search of each has one entry, the root of its workspace.

Mode mirror of OpenShell empties the workspace of a sandbox before its upload. So the policies in `admission/app/household-share.yaml` pick the claim by the pod name and the image of the workload pod:

| Image of the pod | Name of the pod | Result |
| --- | --- | --- |
| `ghcr.io/it3e/tnwks-sandbox-image` at the digest of the policy (mode remote) | One of the three agents | The volume `workspace` is the share of that agent |
| The same image and digest | Any other | Refused |
| The same image at any other digest, or with a tag only | Any | Refused, so a new digest with the old policy still live fails closed |
| Any other image, as `python:3.13-slim` (mode mirror) | Any | Left as it is. Refused when it names a claim of a share |

- The image counts in each container, and in each init container that mounts the workspace: a mix is refused. A pod of the sandbox image with no volume `workspace` is refused too.
- The bindings select the namespace by its name, so no label has to come in time. The policies of infra do not change.
- The policies see the image, not the mode. `observability/tests/test_household_shares.py` holds the two together in each gateway config, with the digest of the policy.
- The policies act when a pod is made. A gateway in mode mirror that finds a running sandbox on a share uses it again, and would empty the share. The init container `sandbox-guard` (`shared/scripts/sandbox-guard.sh`) covers this at each start of the household gateway. In mode mirror it deletes each of the three sandboxes that is not proved to come from the image of the config, and waits until it is gone. The proof is the annotation `openclaw.ai/creation-source`.
- The guard stops the start when it can not read a sandbox, when a delete is not confirmed, or when it can not write its record. So the household gateway now needs its sandbox gateway to start: the guard has one deadline of 5 minutes for all of its work, then the kubelet runs it again. After the deadline it deletes nothing more. The log line is `sandbox-guard result=failed reason=<reason>`, and at the deadline `reason=deadline seconds=300 step=<step>`.
- After each start in mode mirror the guard writes the UTC time to `/home/node/data/.tnwks-mirror-start`. The move to the shares needs it, so the guard must have passed once before the switch.
- Mode mirror never meets a share at a workspace path of the gateway container: `observability/tests/test_agent_sandbox_guard.py` checks the rendered manifest and both configs.
- In mode remote `copy-in` (`share-move.sh in-place`) runs first and copies the old workspaces beside the notes, once. Then the guard proves for each agent that the mount is the export of that agent, and that its sandbox comes from the image of the config and is on that share: it writes a random word to the share through its own mount and reads it through the sandbox. It starts a stopped sandbox and makes a missing one. It never deletes a sandbox that can hold work because of a wrong or a missing answer. The gateway starts only with three proved sandboxes. The states and the steps for a person are in the runbook ("The switch of the household onto its shares").
- The household pod needs the NFS server to start and to run. A gateway that is down for one agent is down for all three.
- The sandbox image `ghcr.io/it3e/tnwks-sandbox-image:0.1.0` has the same base as the image of mode mirror, by digest. It adds git, ca-certificates, pytest, PyYAML, ruff, kustomize and kubeconform. The sandbox policy of the household does not change and has no network rule, so none of them reaches a host.
- The two routes `coordinator-vault` and `finance-vault` keep the keys of the household for a way back, until the vault servers are retired.
- The guard runs at a start only. A sandbox that a person makes again by hand while the gateway runs is not covered.
- Each share has a link check (`workspace-link-check-<agent>`) and a nightly snapshot (SnapshotPolicy `workspace-<agent>`, `household/workspace-backup/`) to the repository `agents-household`.
- The Job `household-share-check-2` (`household/share-check/`) compares each old workspace with its share once, and writes nothing. Its log names files. The cluster deletes its pod within seconds after the end, so the log must be followed while the Job runs: the commands are in the runbook ("The switch of the household onto its shares", condition 2). A clash is a line `step=clash`, not a failure. After 45 minutes the script ends itself and says which agents it did not finish (`reason=time-limit`). A Job with the reason `DeadlineExceeded` has no whole result: run it again with the same commands.

## The move of infra onto its share

Phase 3 of effort 0017 (task 5.3 of the Execution Plan, R16 of the owner) makes the share `10.5.0.3:/agents-infra` (claim `workspace-share`) the workspace of infra: /sandbox in its sandbox, and `/home/node/data/state/workspace-infra` in its gateway.

- The namespace `agents-infra` has the label `agents.home.arpa/workspace-share: "true"`, so the next sandbox pod of infra gets the share. The label comes with the Kustomization `cluster-apps`, and the Deployment with `agents-infra-agent`, which does not depend on it. So the owner suspends `agents-infra-agent` before the merge, and resumes it right after the label is on and a second check shows the share still empty: a sandbox pod made after the label is on gets the share, and the old gateway in mode mirror would fill it ([runbook](agent-platform-runbook.md#the-infra-agent)).
- The gateway runs two init steps of `shared/scripts/share-move.sh` after `archive`. `copy-in` merges the notes of the vault (/vault) and the workspace of the state volume into the root of the share, and writes the OpenShell sentinel `.openshell-initialized`. It copies only into an empty share, or into one with its own mark `.tnwks-copy-in`; a name in the root of both trees stops it before it writes. `sandbox-reset` runs `shared/scripts/sandbox-reset.sh reset oc-1xq4os1q6gv2p7xa`: it deletes the sandbox and creates it again with the create arguments of OpenClaw, so OpenClaw finds it and does not seed it. Then it writes the marker `.tnwks-workspace-moved`.
- Both steps skip when the marker is on the share, so they run at the first start of phase 3 only. `copy-in` writes its mark `.tnwks-copy-in` first. `sandbox-reset` writes the marker, syncs it to the server, and then removes the mark; a start that finds the marker removes a stray mark. The way back (task 5.2) removes both, after its copy succeeded. Each first checks that /share is the NFS mount of the export and lists it: a share that is not mounted or can not be read fails the step, and the pod does not start.
- `sandbox-reset.sh` takes `reset NAME` or `delete NAME`, and refuses a bare `delete` of the sandbox of infra. `reset` reads each input of the create, the policy file too, before it deletes. It uses the client certificate of the sandbox gateway that `prepare` copies, as `sandbox-start.sh` does: no Kubernetes rights.
- The config: OpenShell mode `remote` (the sandbox is the one copy, and the share is its disk), prune 0/0 (OpenClaw never prunes the sandbox), the memory index reads the whole workspace, and the vault MCP server and its tools are gone. `archive` skips `workspace-infra`; its backup is the backup of the share.
- The backup of the day (task 5.11, after the restore test of task 5.10): the backup container of infra runs `shared/scripts/daily-backup.sh` with `BACKUP_NO_WORKSPACE=1`, so its daily archive holds the state without the workspace. The workspace of infra is only in the kopiur snapshots of the share (SnapshotPolicy `workspace`, `infra/workspace-backup/`), and its restore path is the one of [the restore test of the infra workspace share](agent-platform-runbook.md#the-restore-test-of-the-infra-workspace-share). The flag drops the workspace of each agent of the gateway; infra has one. The other gateways keep the workspaces in their daily archives.
- The anchors of the database in the backup of the day (finding a of task 5.8): since phase 4 the state of infra keeps only the anchor of each store (the file that names its schema). The daily archive of the product holds each anchor at its own path, and the backup container of infra checks it after each archive (`PORTED` and `PROGRESS` in its command: one `daily-backup anchor=<path> ... engine=postgres schema=<schema>` line for each store, and a failed check fails the day once but keeps its archive as `openclaw-backup-<day>.unchecked.tar.gz`, which the next start does not make again; the stores it needs are the state and the agents of the config, `BACKUP_AGENTS`) and keeps the marks of the port beside it (`openclaw-backup-<day>.marks.tar`). The restore step is in the runbook: [The anchors of the database in the daily backup](agent-platform-runbook.md#the-anchors-of-the-database-in-the-daily-backup-effort-0017).

The way back is the revert pull request of task 5.2, with its hand steps ([runbook](agent-platform-runbook.md#the-infra-agent)).

## The database of the infra gateway

Phase 4 of effort 0017 (task 5.6 of the Execution Plan, R17 of the owner) puts the stores of the families `state` and `agent` of infra on its database cluster `openclaw-infra-pg` in `agents-infra`.

- The gateway key `openclaw.json` holds the `database` key: the connection from the env variable `OPENCLAW_DATABASE_DSN`, `schemaPrefix` `openclaw`, and `state` and `agent` on the engine `postgres`. The port key `openclaw-port.json` is the same config with the connection and no override.
- The init step `port` (`shared/scripts/database-port.sh`) runs once, after `recover-lock` and before `official-plugins`. It writes the progress mark `.tnwks-database-port` after each family and the marker `.tnwks-database-ported` at the end, both on agent-state, and keeps the progress mark for `port-back` of the way back.
- `OPENCLAW_DATABASE_DSN` comes from the key `uri` of the Secret `openclaw-infra-pg-app`, a required key, in each container of the pod that runs OpenClaw with the gateway key, `policy-check` included (a patch of the infra app). No other gateway and never the sandbox gets it.
- The network policy of the gateway pod allows egress to the pods of the cluster (`cnpg.io/cluster: openclaw-infra-pg`) on TCP 5432.

The steps and the checks are in the [runbook](agent-platform-runbook.md#phase-4-the-database-of-infra-effort-0017).

## NFS volumes and admission

The NFS server of the cluster (`kubernetes/apps/storage/nfs-server/`) checks
only the address of a client, and a kubelet mounts from the address of its
node. So a pod with an NFS volume in its spec, in a namespace where Pod
Security allows one, would reach each export that its node reaches. That
matters once a trust domain has an export of its own for its vault. Two
admission rules
(`kubernetes/apps/storage/nfs-server/admission/nfsvolumes.yaml`, homelab-wsl
only) list what is allowed:

| Rule | What it lets in |
| --- | --- |
| `nfs-pod-volumes` | A pod with an NFS volume only for a listed namespace, server and exact path: the sites (`production`) and the sites runner (`tools`) on `/export`, and the copy of the network backups (`networking`) on `/gdrive-sync`. The pseudo root, the path of a vault, a variant of a path and another name of the server are not listed |
| `nfs-persistent-volumes` | A PersistentVolume with an NFS source only as a listed volume of a share, with its server, path, read-only flag and the one claim it binds to. Two for each share: read and write for its vault server, read only for its agent and its backup mover. A volume that is being deleted may lose finalizers with no row, and nothing else may change |

For now the bindings are `Audit` and `Warn`: a pod or a volume off the list
is let in, with an audit annotation and a warning. A later change turns them
to `Deny`, after a read of the audit lines shows that no user of today is off
the list. Admission sees the API only: a privileged container can still mount
with a system call, and a userspace NFS client needs no mount. The list of
clients of each export is the other control.

A new user of an NFS export goes on the list in the same pull request:
`observability/tests/test_nfs_admission.py` fails until it is. The rules run
on a throwaway API server in `admission/tests/run.sh`
(`uv run --project observability kubernetes/apps/storage/nfs-server/admission/tests/run.sh`),
and the same test file starts it in CI.

**Where a refusal shows.** The API server writes the annotation
`validation.policy.admission.k8s.io/validation_failure` into the audit line
of the request (each write is kept at `Metadata`, `talos/wsl/patches/audit-policy.yaml`),
and counts it in `apiserver_validating_admission_policy_check_total` with
`enforcement_action="audit"` or `"warn"`. A warning goes back to the client
only, so a pod that a controller makes shows none. In Grafana, Loki of the
security streams:

```logql
{security_stream="k8s-audit", k8s_cluster="homelab-wsl"}
  |= "validation.policy.admission.k8s.io/validation_failure" |= "nfs-"
```

The scrape of the API server keeps no series of these rules, so read the
counter on the API server itself (it starts again at zero when the API
server restarts):
`kubectl get --raw /metrics | grep 'policy="nfs-'`.

To check: `kubectl get validatingadmissionpolicy nfs-pod-volumes
nfs-persistent-volumes -o yaml` shows `status.observedGeneration` equal to
`metadata.generation` and no `status.typeChecking.expressionWarnings`, and
`kubectl get validatingadmissionpolicybinding nfs-pod-volumes
nfs-persistent-volumes` shows both.

## Backups of the agent trust domains

The snapshots of the trust domains go to a Kopia repository of their own, not
to the shared repository of the other apps
(`kubernetes/apps/kopiur-system/agents-repository/`, homelab-wsl only):

| Part | Value |
| --- | --- |
| ClusterRepository | `agents`, prefix `kopiur-agents/` of the backup bucket. `allowedNamespaces`: `kopiur-system` and the trust domains with a policy (`agents-pilot` now) |
| Password | `kopiur-system/kopiur-repository-agents` (SOPS), its own value, on the off-site media |
| S3 session | CronJob `aws-backup-credentials-agents`: certificate CN `homelab-wsl-agent-backups` to the role `tnwks-rolesanywhere-backups-agents`, which lists, reads and writes `kopiur-agents/` and nothing else (`rolesanywhere_backups_prefixed` in `environments/prod/aws/main.tf`). Secret `aws-backup-sts-agents` |
| Policies | `agents-pilot`: `agent-state-v2` (the agent) and `signal-state` (the Signal daemon), in `pilot/*/app/backup.yaml` |
| Finance | Its own repository: ClusterRepository `agents-finance`, prefix `kopiur-finance/`, password `kopiur-system/kopiur-repository-agents-finance`, role `tnwks-rolesanywhere-backups-agents-finance` (certificate CN `homelab-wsl-agents-finance-backups`), Secret `aws-backup-sts-agents-finance`, policy `agent-state` in `finance/agent/app/backup.yaml`. Set up in steps, and not all applied yet ([`backups.md`](../operations/backups.md#the-finance-repository)) |
| Main | Its own repository: ClusterRepository `agents-main`, prefix `kopiur-main/`, password `kopiur-system/kopiur-repository-agents-main`, role `tnwks-rolesanywhere-backups-agents-main` (certificate CN `homelab-wsl-agents-main-backups`), Secret `aws-backup-sts-agents-main`, policy `agent-state` in `main/agent/app/backup.yaml` ([`backups.md`](../operations/backups.md#the-main-repository)) |

kopiur copies this session and this password into the namespace of the trust
domain before each mover run. So a mover there, and anything that reads the
Secrets of that namespace, reaches the snapshots of the trust domains and no
other snapshot: not those of the household apps in `kopiur/`, and not the
password that decrypts them. The shared repository does not allow
`agents-pilot` once the move ends ([Move a trust domain to another
repository](#move-a-trust-domain-to-another-repository)).

One repository for each trust domain: a mover of one trust domain reaches
the snapshots of its own trust domain only. The repository `agents` holds the
pilot. Finance has its own (one more entry of `rolesanywhere_backups_prefixed`,
one more directory like `agents-repository/`, `agents-finance-repository/`),
and each later trust domain gets one the same way before its first policy.
No prefix may start with the name of another one (`kopiur-finance/`, not
`kopiur-agents-finance/`), as the list deny of the bucket policy matches the
start of a prefix.

The snapshots of the pilot agent from before the move (policy `agent-state`)
stay in the shared repository. The policy was replaced, not edited: kopiur
deleted its Snapshot objects with it and kept the snapshots
(`deletion.onPolicyDelete: Retain`, the default). The runbook restores one by
its kopia identity ("A snapshot from before the move").

### Move a trust domain to another repository

Two pull requests, in this order:

1. Replace each SnapshotPolicy of the namespace with one of a new name on the
   new repository, and keep the namespace in the `allowedNamespaces` of the
   old repository. Flux deletes the old policy; kopiur keeps its snapshots.
2. When `kubectl -n <namespace> get snapshotpolicies` no longer shows the old
   policy, remove the namespace from the `allowedNamespaces` of the old
   repository.

Not both in one pull request. A policy that names a ClusterRepository can
finish its delete only while its namespace is allowed there: the admission
webhook of kopiur (0.10.20) checks that list on every update of a
SnapshotPolicy, and the removal of the `policy-cleanup` finalizer is an
update. Without the grant the old policy stays `Terminating`, the controller
retries about once a minute, and the namespace gets `BlockedOnGrant` and
`KubeApiError` events. No alert fires and the new backups are not hit. The
pilot moved in one pull request on 2026-11-15, and its old policy stayed
`Terminating` until the grant came back.

Between the two pull requests, the change of the old repository makes it list
its snapshots again, and kopiur makes a `Discovered` Snapshot object in the
namespace for each snapshot of the old policy (forced `Retain`, owned by the
old repository). Step 2 does not remove them: kopiur expires a discovered
object by its age, its count or a snapshot that is gone, not by a lost grant.
They do no work and hold no data; they list the snapshots from before the
move. Deleting one never deletes its snapshot. They go when the old snapshots
are deleted.

The alerts of these backups: a failed run of the refresher is
`KubeJobFailed`; a repository in `Failed` or `Degraded` is
`KopiurRepositoryNotReady` (the chart, critical); a repository that stays
`Pending` or `Initializing` is `AgentBackupRepositoryNotReady` ([Alerts](#alerts));
a failed first snapshot is `KopiurSnapshotFailed` and `KopiurLastBackupFailed`.

To check: `kubectl get clusterrepository agents` is `Ready`, and
`kubectl -n agents-pilot get snapshotpolicies,snapshots.kopiur.home-operations.com`
shows the newest snapshot of `agent-state-v2` `Succeeded`.

## The vault shares

Each trust domain with a vault gets a share of its own: one NFSv4 export on
the NFS server of the cluster (`kubernetes/apps/storage/nfs-server/`), on a
claim of its own. Its vault server is the one writer, and its agent mounts it
read only. The parts come in steps; this table says what is there now.

| Part | Now |
| --- | --- |
| Claims of the shares | `storage/nfs-vault-main`, `storage/nfs-vault-finance` and `storage/nfs-vault-infra`, in the form of `nfs-gdrive-sync`, bound on the node of the server |
| Exports | `/vault-main` (`Export_Id` 3), `/vault-finance` (4) and `/vault-infra` (5): read and write for the three nodes of homelab-wsl only, each client squashed to uid and gid 1000, the owner of the root (mode 0700) |
| Volumes and claims in the trust domains | Two static PersistentVolumes for each share and their two claims, `vault-rw` and `vault-ro`, in `agents-main`, `agents-finance`, `agents-household` (on `/vault-main`) and `agents-infra` (`kubernetes/apps/ai/agents/<domain>/vault-share/`). Bound. The infra claims are mounted by no pod yet |
| The vault server of finance | `vault-server` in `agents-finance` (`kubernetes/apps/ai/agents/finance/vault-server/`): one pod on `vault-rw`, behind the route `finance-vault` of the central MCP gateway (below) |
| The backup of the finance share | The SnapshotPolicy `vault` in `agents-finance` (`kubernetes/apps/ai/agents/finance/vault-backup/`): each night, the claim `vault-ro` to the repository `agents-finance`, with the retention of the state volume |
| The restore test of the finance share | A template `kubernetes/apps/ai/agents/finance/vault-backup/restore-test/`, listed for one run: the Restore `vault-restore-test` of one `Succeeded` snapshot of the policy `vault` to the scratch claim `vault-restore-test`, then the Job `vault-restore-check`, which compares it with the live share (`vault-ro`, read only) by path and SHA-256 and logs flags and counts only. The second change takes it out of the list, and Flux deletes the Restore, the Job and the scratch claim ([the runbook](agent-platform-runbook.md#the-restore-test-of-the-finance-share)) |
| The backup of the main share | The SnapshotPolicy `vault` in `agents-main` (`kubernetes/apps/ai/agents/main/vault-backup/`), the same as for finance: each night, the claim `vault-ro` to the repository `agents-main`, with the retention of the state volume. The first run (`runOnCreate`) is of the empty share |
| The seed of the finance share | A one-time Job `vault-seed` in `agents-finance` (`kubernetes/apps/ai/agents/finance/vault-seed/`), which ran once on 2026-11-19 with `result=ok` and is not listed now ([The seed of the finance share](#the-seed-of-the-finance-share)) |
| The mount of the finance agent | The claim `vault-ro` at `/vault` in the agent pod (the product, its repair step and the index step), with `readOnly: true` on the claim and on each mount. `/vault` is the path of the vault server too, so a path from a memory search works in a vault tool call. The index reads `/vault` (`memory.search.extraPaths`, Markdown only) and polls (`CHOKIDAR_USEPOLLING`), because a write of the vault server gives no file event on this mount. The agent calls the nine tools as `vault__*` through the route `finance-vault`, with its key. Until the seed, the index also reads the copy on the state volume |
| Active memory of finance | The stock plugin `active-memory` of the product, with the settings of the host: the agent `main`, direct and group chats, query mode `recent`, prompt style `recall-heavy`, a limit of 25 s, summaries of 220 characters, its log on. Mode `always` (a recall on each eligible turn), on a model of its own: `claude-haiku-bridge-finance`, Claude Haiku 5.5 on the model bridge with the bridge key of finance; `claude-sonnet-bridge-finance` and the two `agents-finance-*-bedrock` names are there to switch to (`docs/apps/litellm.md`, "The recall models of the infra agent"). Its list of chat ids is not in git; the finance bot takes the direct chat of the owner only. An eligible reply waits for the recall, up to 25 s |
| Active memory of main | The same plugin with the same settings in the config of the main agent, on `claude-haiku-bridge-main` (the bridge key of main). It takes effect at the start of the agent, which has no pod yet |
| Active memory of the household | The same settings for the coordinator and the finance agent, mode `always`, and recall on `litellm/claude-haiku-bridge-main`: the household is one trust domain, so the one config of the plugin uses the bridge of the coordinator for both agents. `agents-household-haiku-bedrock` and `agents-household-sonnet-bedrock` are the backup, and both keys list all four names |
| Active memory of infra | Mode `always` on `claude-haiku-bridge-infra`, the direct chats of the infra agent only |
| The vault server of infra | `vault-server` in `agents-infra` (`kubernetes/apps/ai/agents/infra/vault-server/`): the pod of finance in the infra trust domain, on its own claim `vault-rw`, behind the route `infra-vault` of the central MCP gateway, with the key of the infra agent (client `infra`, the hash of the read routes of infra). The probe key of infra may list its tools and call none, as on each read route of infra. The infra agent calls it (the row below) |
| The mount of the infra agent | As main: the claim `vault-ro` of infra at `/vault` in the agent pod (the gateway, its repair, plugin and key steps, the lock step, the index step and the backup container), with `readOnly: true` on the claim and on each mount and no `subPath`. The index reads `/vault` (`memory.search.extraPaths`, Markdown only), and the gateway polls (`CHOKIDAR_USEPOLLING`). The vault tools go through the route `infra-vault` with `MCP_KEY_INFRA`: nine of the ten tools of the gateway rule (not `read_media_file`), the three write tools since the seed of the share on 2026-12-02 |
| The backup of the infra share | The SnapshotPolicy `vault` in `agents-infra` (`kubernetes/apps/ai/agents/infra/vault-backup/`), the same as for main: each night, the claim `vault-ro` to the repository `agents-infra`, with the retention of the state volume. The first run (`runOnCreate`) is of the empty share |
| The vault server of main | `vault-server` in `agents-main` (`kubernetes/apps/ai/agents/main/vault-server/`): the pod of finance in the main trust domain, on its own claim `vault-rw`, behind the route `main-vault` of the central MCP gateway, with the key of the main agent, which calls it (the row below) |
| The mount of the main agent | As finance: the claim `vault-ro` of main at `/vault` in the agent pod (the gateway, its repair step and the index step), with `readOnly: true` on the claim and on each mount and no `subPath`. The index reads `/vault` (`memory.search.extraPaths`, Markdown only) and polls (`CHOKIDAR_USEPOLLING`). The vault tools go through the route `main-vault` with `MCP_GATEWAY_KEY`: the six read tools only until the seed of the share, because the seed stops at a share that is not empty, and the step of the seed adds the three write tools (the gateway allows all nine). The values check of the pod stops the start when the SHA-256 of that key is not the hash of the client `main` |

Each share has two volumes, one for each claim:

| Volume | Claim | Mount | For |
| --- | --- | --- | --- |
| `nfs-vault-<domain>-rw` | `vault-rw` | `nfsvers=4.1,hard`, read and write | The vault server of the trust domain, the one writer: a write waits for the NFS server and does not end half done |
| `nfs-vault-<domain>-ro` | `vault-ro` | `nfsvers=4.1,soft,timeo=50,retrans=2,actimeo=3,ro`, read only | The agent pod (the index) and the backup mover: a read fails with an error about 30 seconds after the NFS server stops, and the chat goes on |

The mount options are the values of the rehearsal; the design leaves them
open. Each volume is on the list of the admission rule
`nfs-persistent-volumes`, with its server, path, read-only flag and claim,
and names its claim; each claim names its volume, with no storage class. So
a claim binds at once, with no pod and no provisioner, and the Flux
Kustomization `agents-<domain>-vault-share` (after `nfs-admission`) is
Ready when both claims are `Bound`. The reclaim policy is `Retain`, and the
files of a share are on its claim in `storage`, not on these objects: when
a volume or a claim goes out of git, Flux deletes it and the files stay.
The source and the claim of a volume can not change after it is made; a
change of either one is a new volume. The export lets each node of the site
write: the option `ro` of the volume of `vault-ro` makes each mount of it
read only, and the vault server is the one writer. The flag
`nfs.readOnly` of the volume does not: for a PersistentVolume the kubelet
takes the read-only flag from the pod (its claim or its mount), so a pod
that does not set it would get a mount that writes.

What is still not there: the change of the two admission rules to
`Deny`. The seed of the share of the coordinator runs from the
household ([The seed of the share of the coordinator](#the-seed-of-the-share-of-the-coordinator)).

The server checks the address of a client only, and a kubelet mounts from
the address of its node. So a pod address gets no access, and which pod may
mount which path is the work of the admission rules of NFS volumes
(`kubernetes/apps/storage/nfs-server/admission/`).

A change of the exports restarts the server (Reloader, and a new volume
changes the pod), and with `Recreate` the sites have no NFS server until the
new pod is up. The change of this step was rehearsed on a throwaway cluster
first. Merge such a change outside 02:00 to 02:45 local time (the copy of the
network backups at 02:15 and the copy of the distro at 02:30) and when no
build of the sites runs.

To check: `kubectl -n storage get pvc nfs-vault-main nfs-vault-finance
nfs-vault-infra` shows each `Bound`, `kubectl -n storage get pod -l app.kubernetes.io/name=nfs-server`
shows the new pod `Running` with no restart, and
`kubectl -n flux-system get kustomization nfs-server sites sites-runner` shows
each `Ready`. For the volumes and claims: `kubectl get pv nfs-vault-main-rw
nfs-vault-main-ro nfs-vault-finance-rw nfs-vault-finance-ro nfs-vault-infra-rw
nfs-vault-infra-ro` shows each `Bound` to its claim,
`kubectl -n agents-main get pvc vault-rw vault-ro` (and the same in
`agents-finance` and `agents-infra`) shows each `Bound`, and
`kubectl -n flux-system get kustomization agents-main-vault-share
agents-finance-vault-share agents-infra-vault-share` shows each `Ready`.

### The vault server

The vault server of a trust domain is the one writer of its share. It is
the image `ghcr.io/it3e/tnwks-vault-mcp` (the reference file server of the
MCP project, for the one directory `/vault`, over Streamable HTTP), in the
namespace of its trust domain. The owner chose its form at the gate of
Design Doc v3.42 (section 4.2.5 and section 11 of effort 0003).

| Part | Value |
| --- | --- |
| Pod | A Deployment of one replica, `Recreate`, uid and gid 1000 (the uid that the export squashes each client to), the `restricted` level, a read-only root, no service account token, no Secret, no DNS and no egress |
| Share | The claim `vault-rw` at `/vault`, a hard mount: a call waits while the NFS server is away |
| Probes | A readiness probe of `/healthz`, and no liveness probe |
| Memory | A request of 128Mi and a limit of 256Mi. The peak at 5 rounds of 20 calls at one time was 76.5 MiB with small notes and 184 MiB with notes of 1 MiB, with 12 processes |
| In | The central MCP gateway on port 8080, and the kubelet for the probe of `/healthz` |
| Route | `/finance-vault/mcp` on the central MCP gateway, with the key of the finance agent, and a time of 60 s for each call ([mcp-gateway.md](mcp-gateway.md)) |
| Tools | Nine: `read_text_file`, `read_multiple_files`, `list_directory`, `directory_tree`, `search_files`, `get_file_info`, `write_file`, `edit_file`, `create_directory`. The server has no delete tool, and the gateway refuses each other tool |

The server refuses a path outside `/vault`: `..`, an absolute path, and a
symlink that leads out, for a read and for a write. Through the gateway, a
body over 2 MiB gets a 413 and a bad JSON body a 400 from the gateway, and
the gateway drops an `Origin` header. Straight, the server answers an
`Origin` header with a 403 and any path but `/mcp` and `/healthz` with a
404; only the gateway and the kubelet reach it.

**With the NFS server away**, what a call gets depends on where it waits:

- A path that the node does not have in its cache waits in a file call that
  the server bounds: the call ends with the tool error `Filesystem call
  timed out after 15000 ms`, its write does not land, and the server stays
  ready.
- A note that the node has in its cache (a note read or written a short
  time before) waits in a file call that holds the whole process: the
  health path stops too, and the pod is not ready. The gateway answers that
  call with `504 request timeout` after 60 s, and each new call with an
  error at once. When the NFS server is back, the process goes on by itself
  with no restart, and the write lands, after the client got its error.

So a client that gets an error for a write reads the note again before it
tries again, and an edit with the old text fails on a note that changed.

**The costs that the owner accepted at the gate**, in plain words:

- **The stop with the NFS server away.** Each vault call and the health
  path of the server wait until the NFS server is back, for a note in the
  cache. An operator sees it as: the pod `vault-server` in `agents-finance`
  is `Running` and not ready, with no restart; the alert
  `AgentPlatformWorkloadNotReady` names `vault-server`; the gateway log has
  `"route":"default/finance-vault"` lines with status 504 or 500; and the
  NFS server in `storage` is not ready. Bring the NFS server back; do not
  restart the vault server, which drops the write that waits.
- **No liveness probe.** A process that stops for another reason (a fault
  of the server itself) never restarts by itself. Only the readiness alert
  tells, and a person deletes the pod.
- **Two writers for a short time.** A delete or an eviction of the pod is
  not a rollout: the ReplicaSet starts the new pod at once, while the old
  one still runs (`Recreate` keeps them apart in a rollout only). For that
  time two processes write the share: an edit on changed text fails, and a
  write of a whole file wins over the one before it. With the NFS server
  away, the new pod waits in `ContainerCreating`, and the old one stops
  after its grace time and drops the write that waits.
- **A leaked agent key also writes the vault.** The route takes the key of
  the finance agent, the same key as the finance app route. Whoever has
  that key can call the ten tools, writes included, from a pod that the
  network policy of the gateway lets in. A key of its own for the route is
  the stricter option, and only the owner makes it.
- **60 s.** The gateway waits 60 s for the vault server and for the finance
  app, not its default of 10 s. A hung call holds a turn of the finance
  agent up to 60 s.

### The seed of the finance share

The first notes of the finance share come from the copy of the vault on
the state volume of the finance agent (the folder `vault/` of the claim
`agent-state`, which the restore Job of the cutover made). One Job copies
them, one time, with the go of the owner (section 4.2.5 of the design). The
copy on the state volume stays as it is. The steps are in the runbook
([The seed of the finance share](agent-platform-runbook.md#the-seed-of-the-finance-share)).

| Part | Value |
| --- | --- |
| Where | `kubernetes/apps/ai/agents/finance/vault-seed/`: the Flux Kustomization `agents-finance-vault-seed` (after the share and the agent), the Job `vault-seed`, and the ConfigMap of its script `seed.mjs` and of the config of the secret scan |
| Pod | On the node of the agent pod, where the state volume is. uid and gid 1000, the `restricted` level, a read-only root in each container, no service account token, no Secret, no network (out of the DNS rule; only the default deny selects it) |
| From | The folder `vault/` of the claim `agent-state`. Each container mounts the claim read only at its root (`/state`), with no `subPath`: on this cluster a `subPath` of a `local-path` volume is an empty directory that the kubelet makes (below). Each step reads only `/state/vault` (the scan path and `SOURCE`). The volume is `ReadWriteOnce`, and pods of one node can share it: the Job runs beside the running agent, as the backup mover does |
| To | The claim `vault-rw` (the hard mount), which must be empty |
| Scan | The init container `scan`: the secret scanner of CI, the upstream image of betterleaks (MIT license) at the version of `.pre-commit-config.yaml`, by digest, with the config of this repository (`.betterleaks.toml`), on the whole source. With `--redact`, no value is in its report or its log, and it validates nothing against a vendor |
| Findings | The init container `report` gives each finding an id and logs one line for it (below). The id is the start of a SHA-256 of the rule, the line, the column and the whole file: it stays the same while the file does not change, and it says nothing of the file |
| Copy | The container `copy` copies only when each finding has a decision of the owner, and only into an empty share |

**A finding.** The line is `vault-seed finding id=<id> rule=<rule>
line=<n> decision=<decision> file="<relative path>"`, with the decision
`none`, `skip`, `take`, or `left-out-config` (or `-trash`, `-git`) for a
file that never goes to the share. The form is the one the design sets for
the scheduled scan of a share: the file name, never the content. The pod is
gone about 20 seconds after it ends, so the lines are in Loki, for its 14
days: `{namespace="agents-finance", app="vault-seed"} |= "finding"`. That is
the cost for R1: the names of the notes with a finding are in Loki for 14
days. The owner reads them; the decisions go to git as ids only, in the
lists `SKIP` (the file stays out of the share) and `TAKE` (it goes as it
is) of `job.yaml`. A file with one finding in `SKIP` stays out, whatever its
other findings say.

**The copy.** Plain files and folders only: a link and any other kind of
file stay out, and are counted. The config folder of the notes app
(`.obsidian`), the trash (`.trash`) and `.git` stay out at any depth. Files
get mode 0600 and folders 0700, owned by uid 1000 (the export squashes each
client to 1000, and the vault server and the agent read as 1000); each file
keeps its time. The copy goes to `.seed-incoming-<time>/` in the share,
is counted there, and then each top entry is renamed into place; a failure
before the renames removes that folder. A run that finds such a folder of
a stopped run removes it first.

**What the pod can read.** With the claim at its root, each step can read
the whole state volume: the workspace, the sessions and the config of the
agent too, not only the vault. That is the form of the restore Job and of
the backup mover. The steps read only `/state/vault`: the scan has that one
path, the report hashes only the files the scan names under it (and fails
on any other path), and the copy walks only that folder. The pod has no
network, no service account token and no Secret, and its only output is
its log lines and the files in the share, so nothing else of the volume
can leave it.

**One line at the end.** `vault-seed result=ok source-files=<n>
source-notes=<n> files=<n> notes=<n> bytes=<n> left-out-config=<n>
left-out-trash=<n> left-out-git=<n> left-out-findings=<n> taken-findings=<n>
links=<n> other=<n>`, or `vault-seed result=failed reason=<kind>`: `findings
undecided=<n>`, `share-not-empty`, `stale-decision count=<n>` (an id that is
not a finding of this run), `decision-form`, `decision-twice count=<n>`,
`source-missing` (no folder `vault/`), `source-empty` (no file in it),
`nothing-to-copy` (each file stays out), `copy`, `verify` or `rename`.
Counts only; no name. A seed of nothing is never `result=ok`. The
count `source-notes` is the one to compare with `vault-notes` of the restore
Job of the cutover.

**One run only.** A Job can not run again, so each run has its own name
(`vault-seed`, then `vault-seed-2`), as the restore Job does. The Job is in
git for its run: a pull request lists `vault-seed/ks.yaml` in
`kubernetes/apps/ai/agents/finance/kustomization.yaml`, and the next one
takes it out of that list, so Flux deletes the Kustomization, the Job and
its ConfigMap. The files stay in git, the form of the seeds of infra and of the share
of the coordinator. A run
on a share that has any file or folder (but a folder of a stopped run)
copies nothing and fails with `share-not-empty`, so a second run never
writes over a note.

### The seed of the infra share

The first notes of the infra share are the infra notes of the Obsidian
vault of the owner: a copy, and the vault on his devices stays as it is.
The Job is the seed Job of finance in `agents-infra`
(`kubernetes/apps/ai/agents/infra/vault-seed/`, the Flux Kustomization
`agents-infra-vault-seed`), with the same scan, finding lines, decisions,
copy and result line as [the seed of the finance share](#the-seed-of-the-finance-share),
in the namespace `agents-infra`. Its source is the folder `vault/` of the
state volume of the infra agent (`/home/node/data/vault` in the agent pod),
which the owner filled with the infra notes on 2026-12-02 (327 files, 100
notes). It ran once on 2026-12-02 and is not listed now. The steps are in the runbook
([The seed of the infra share](agent-platform-runbook.md#the-seed-of-the-infra-share)).

### The seed of the share of the coordinator

The first notes of the share of the coordinator (the export `/vault-main`,
which the route `coordinator-vault` serves) are the whole Obsidian vault of
the owner (his choice of 2026-12-05): a copy, and the vault on his devices
stays as it is. The cutover of the main agent moved its workspace only, so
the share stayed empty, and the coordinator found no note. The main agent
is legacy and runs no pod, so the seed runs from the household: the Job is
the seed Job of finance in `agents-household`
(`kubernetes/apps/ai/agents/household/vault-seed/`, the Flux Kustomization
`agents-household-vault-seed`), with the same scan, finding lines,
decisions, copy and result line as [the seed of the finance
share](#the-seed-of-the-finance-share). It writes the claim `vault-rw` of
the household, on the same export. Its source is the folder `vault/` of
the state volume of the household agent (`/home/node/data/vault` in the
agent pod), which the owner filled on 2026-12-05 (434 files, 177 notes).
The scan found four findings in three notes before the run, and the owner
took each one as it is (`TAKE`). Until the seed, the coordinator listed the
six read tools of `coord_vault` only, so no note of an agent stopped the
seed (`share-not-empty`). It ran once on 2026-12-06 with `result=ok`
(434 files, 177 notes, four findings taken) and is not listed now; the
coordinator calls the nine tools of the vault, and since 2026-12-06 `read_media_file`, the read of an image such as a screenshot (the finance agent of the household too, on `fin_vault`). Since the switch of effort 0017 neither agent calls a vault tool ("The household shares"). The vault server behind the route is still the one of
`agents-main`; it moves to the household with the removal of `agents-main`.
The steps are in the runbook
([The seed of the share of the coordinator](agent-platform-runbook.md#the-seed-of-the-share-of-the-coordinator)).

## The model path

Every model call of an agent goes to the model gateway (LiteLLM,
`http://litellm-app.ai.svc.cluster.local:4000`), with the key of its trust
domain, to the name of its trust domain. Nothing else in a trust domain
reaches a model.

```text
agent (key agents-<name>) -> model gateway, name agents-<name>
  -> claude-opus-bridge-<domain> -> model bridge (bridge key of the domain) -> Claude plan
  or, after a move by a person:
  -> claude-opus-bedrock -> Bedrock
```

| Trust domain | Name and key alias | Entry today | Bridge domain |
| --- | --- | --- | --- |
| `agents-main` | `agents-main` | `claude-opus-bridge-main` | `main` |
| `agents-lab` | `agents-lab` | `claude-haiku-bridge-infra`, the plan, not opus | none ([The lab](#the-lab)) |
| `agents-finance` | `agents-finance` | `claude-opus-bridge-finance` | `finance` |
| `agents-workflows` | `agents-workflows` | `claude-opus-bridge-workflows` | `workflows` |

- **One name, one line.** Each name points at one entry, on one line of the
  gateway config. A move between the plan and Bedrock is a change of that
  line, by a person, in a pull request, and a revert is the way back. The
  finance agent follows the main agent in the same pull request.
  `docs/apps/litellm.md` ("The agent platform") has the steps.
- **One attempt at the gateway.** The gateway sends a call to the bridge
  one time, with no retry of its own (a decision of the owner, 2026-11-14;
  `docs/apps/litellm.md`, "One attempt to the bridge"). The caller retries:
  the Anthropic SDK 2 times for a 429 or a 5xx, and an agent framework can
  retry on top of it (Strands retries a 429 up to 6 attempts in all, from
  4 s to 64 s apart).
  At the usage limit of the plan one model call of a workflow agent reaches
  the bridge 18 times at most in one run (3 by the SDK times 6 by Strands).
  Before this change it was 54. A caller that makes its 3 attempts for one
  review starts 3 runs, so one review can still reach 54 over the three.
- **No fallback.** The gateway config has none. Each key lists its one name,
  so a call to any other name, or a fallback in a request, gets 403. The
  config of each agent names its one model, with no fallback list.
- **Model:** Claude Opus through the bridge (`claude-opus-5-6` for infra
  and the household, `claude-opus-5-5` for workflows), and Claude Opus 5.5 on
  Bedrock (`us.anthropic.claude-opus-5-5`, Invoke API). The recall of
  active memory of infra, main and finance uses Claude Haiku 5.5 on the bridge
  (`claude-haiku-bridge-<domain>`), with Sonnet 5.5 and both on Bedrock to
  switch to (`docs/apps/litellm.md`, "The recall models of the infra agent").
- **Keys:** the agent's copy of its key is `LITELLM_API_KEY` in the Secret
  `agent-secret` of its namespace, which the agent config reads by an env
  SecretRef (`{"source": "env", "provider": "default", "id": "LITELLM_API_KEY"}`); the gateway's copy is in `litellm-key-<alias>`
  (`docs/apps/litellm.md`, "Keys of the agent platform"). No spend limit
  until the pilot has measured the use.

## The model bridge

The model bridge (`kubernetes/apps/ai/model-bridge/`, image from
[iT3E/tnwks-model-bridge](https://github.com/iT3E/tnwks-model-bridge)) takes
a Messages API call from the model gateway and runs it through the Claude
Agent SDK, with the sign-in of the plan. It belongs to no trust domain: it
runs in the namespace of the model gateway, which is its one caller, and
homelab-wsl lists it next to `agents/`.

- **Service:** `http://model-bridge.ai.svc.cluster.local:8080`, with
  `POST /v1/messages` and `GET /health`. The bridge listens on the address
  of its pod.
- **Callers:** each trust domain has its own bridge key, in the `x-api-key`
  header. The entry of the model gateway for a trust domain points at the
  bridge with that key, and the bridge keeps the conversations of each key
  apart.
- **Network policy:** in from the model gateway pods only (and the probes of
  the kubelet), out to `api.anthropic.com` only, with DNS through Cilium's
  DNS proxy.
- **Pod:** one replica, the `restricted` settings, a read-only root file
  system with an `emptyDir` on `/tmp`, a memory request of 1.5 GiB, and a
  memory limit of 4 GiB for at most 24 live conversations
  (`BRIDGE_MAX_CONVERSATIONS`).
- **Secrets**, one for each value: `model-bridge-oauth` with
  `CLAUDE_CODE_OAUTH_TOKEN` (the token of `claude setup-token`; it lives one
  year), and `model-bridge-key-<domain>` with `BRIDGE_KEY_MAIN`, `BRIDGE_KEY_FINANCE`,
  `BRIDGE_KEY_WORKFLOWS`, `BRIDGE_KEY_HEALTH` and `BRIDGE_KEY_INFRA` (32
  characters or more each, one for each trust domain, not starting with
  `sk-ant-`). The bridge does not start when two trust domains share a key.
  The model gateway gets the same keys for its entries, in
  `litellm-bridge-key-<domain>`: the keys of `health` and `infra` with the entries of the
  household and infra agents.
- **Stop:** a `preStop` sleep of 5 s, then SIGTERM. The bridge drains:
  `/health` answers 503, a new call gets a 503 that the
  SDK of the caller retries (the gateway does not), and the calls in work run to their end for up to
  `BRIDGE_DRAIN_SECONDS` (75 s). The grace period is 90 s. A rollout starts
  the new pod before it stops the old one (`maxSurge: 1`,
  `maxUnavailable: 0`).
- A restart ends each live conversation; the next call of a conversation
  goes in with its history as one text. A `rebuild` line in the log tells
  why a call matched no live conversation. The repository README has the
  contract and the log format.

### Plan use

All trust domains share one Claude plan, and the plan has limits: a five
hour window and a weekly window, and at times a weekly window for one model
family. From version 0.3.0 the bridge logs what the vendor tells it about
these limits, and the platform log agent of Vector
(`kubernetes/apps/monitoring/vector/agent-platform/config/vector.yaml`)
turns two kinds of line into series:

| Line of the bridge | Series | Labels |
| --- | --- | --- |
| `plan_limit`, one for each window | `homelab_model_bridge_plan_utilization_ratio` (the share used, 1 is the limit), `homelab_model_bridge_plan_reset_timestamp_seconds`, `homelab_model_bridge_plan_status` (0 `allowed`, 1 `allowed_warning`, 2 `rejected`), `homelab_model_bridge_plan_observed_timestamp_seconds` (the time of the line) | `window` |
| `call` with an answer | `homelab_model_bridge_tokens_total`, a counter | `domain`, `model`, `token` (`input`, `output`, `cache_read`, `cache_write`) |

- **How each call was served.** The label `mode` of
  `homelab_model_bridge_calls_total` and
  `homelab_model_bridge_cache_write_tokens_total` (labels `domain` and
  `mode`) is `matched` (the call went on in a live conversation), `new`,
  or `rebuilt`: the live conversation was gone or no longer fitted, so the
  whole context was written to the cache again. A rebuild is the most
  expensive kind of call. The source `mode_zero` holds these series at 0;
  they are at most 48 more.
- **The board AI Usage** shows the use by trust domain, tool, conversation and
  run; the board AI shows the health. The id of a conversation is only in the
  log lines, never a metric label, so those panels read Loki.
- **One plan, so no domain on the plan series.** The newest `plan_limit`
  line of any trust domain sets the value of its window. The domain of the
  line stays in Loki.
- **Lists of values.** `window` is `five_hour`, `seven_day`,
  `seven_day_opus`, `seven_day_sonnet`, `seven_day_overage_included` or
  `overage`; `domain` is `main`, `finance`, `workflows`, `health` or `infra`; `model` is the
  model of the bridge entries of the model gateway. Each other value reads
  `other`. A value that a line does not give, or that is out of range, is
  -1, and the records read it as unknown. So the series are at most 148 on
  the pod on the node of the bridge (four models: Opus 5.5 for
  workflows, Opus 5.6, and Haiku and Sonnet for the recall of active memory), and 80
  counters at 0 on each other pod. `observability/tests/test_plan_usage.py` keeps the lists equal to
  the entries of the model gateway, and runs the config in the pinned
  Vector, with its exporter as it is, to prove that the newest line wins,
  the counts add up, and the counter is there at 0 before the first call and
  still there with its count after two flush periods with no call.
- **When a line comes.** The bridge reads the limits on each answer, and
  logs a `plan_limit` line at the first answer after its start, when the use
  moves by a whole percent, when the status, the reset time or the warning
  threshold changes, and at most every 30 minutes while calls go on. With
  no call there is no line. A gauge carries the time of its line, so
  Prometheus shows it for 5 minutes after the line (its lookback), and the
  exporter of Vector drops it 1 to 2 minutes after the line (its flush
  period of 60 s).
- **The token counter lives as long as the pod.** A counter that the
  exporter drops starts again at the next call, and `increase()` counts a
  new series from its second sample: the first build lost tokens that way.
  So the source `token_zero` (`static_metrics`) adds 0 to each declared
  series (domain, model and kind) at the start of the pod and every 30
  seconds: the series is there at 0 before the first call, and the exporter
  never drops it. Each sample of the counter has the time it was counted,
  not the time of the line. Each of the 3 pods of the agent serves these 12
  series at 0; the pod on the node of the bridge counts. A value that reads
  `other` has no zero series and still lives only from its line to the
  flush period after it. A restart of the pod starts the counters again
  from 0, which `increase()` reads as a reset.
- **The records keep the reading.** `homelab:ai_plan_utilization_ratio`,
  `homelab:ai_plan_reset_timestamp_seconds`, `homelab:ai_plan_state` and
  `homelab:ai_plan_observed_timestamp_seconds` (`observability/rules.py`)
  read the newest reading of the last 8 days, of any pod of the agent. A
  reading counts until its window resets, or for 6 hours when the line gave
  no reset time. After the reset the use of the window is not known until
  the next call, and the panels say so.
- **Where it shows.** The tab "Limits and security" of the AI board starts
  with the five hour and the week use, the time to each reset, the state of
  each window, the use over time, the age of the last reading, and the
  tokens of each trust domain
  ([the AI board](../operations/observability-implementation.md#the-ai-board)).
  The alert `ModelPlanNearLimit` warns in the chat when a window is near
  its limit ([Alerts](#alerts)).
- **The model gateway counts too.** Its token series count by key. The
  bridge counts by trust domain, with the cache tokens apart, as the vendor
  gives them. The two do not have to be equal.

## The lab

The lab (`agents-lab`, `lab/`) is a disposable test gateway: one OpenClaw
gateway at site 2 (homelab-wsl-02) for POC tests of patched OpenClaw builds,
the Control UI and the PWA and agent tools, before a pull request upstream.
It is a trust domain of its own, not the old pilot, and holds nothing worth
keeping.

- **Where.** The app list of site 2 lists `lab/` and `sandbox-controller/`
  (the Agent Sandbox controller, the same as at site 1). The
  `kustomization.yaml` of this folder, which site 1 lists, does not list the
  lab. Its parts: the sandbox gateway (`lab/sandbox-gateway/`, OpenShell with
  values of its own) and the agent (`lab/agent/`): one Deployment, a 2 GiB
  state volume, the Service and the Ingress
  `lab-agents.internal.tnwks.us` (and `lab-agents` under the apex) on
  `nginx-internal`, behind the sign-in
  check of the group `admins`, as for the infra agent. The ui-proxy is a
  container of the agent pod, so the gateway trusts 127.0.0.1 only, with
  `gateway.auth.trustedProxy.allowLoopback` set (OpenClaw refuses a
  loopback proxy without it). That holds because the Service and the
  network policy open only the ui port 8080, never the gateway port 18789,
  the ui-proxy overwrites the user header and blanks the other identity
  headers, and the agent's commands run in the sandbox, not in the pod. The name
  has a router record on the shared VIP of site 2, as the other apps there,
  and the default wildcard certificate of the internal controller.
- **Off by default.** `replicas: 0` in git. A POC sets 1 in a pull request,
  and a pull request sets 0 again when it ends. `LabRunningTooLong` (site 2,
  `kube-prometheus-stack/addons/alerts/agents-lab.yaml`) fires when the lab
  has been above 0 for 72 hours. No uptime probe asks the name of the lab
  (`UNPROBED` in `observability/inventory.py`), because down is a normal
  state for it. The state volume is disposable: delete the
  claim while the lab is at 0 to start a POC on an empty one.
- **A POC image.** The baseline is the image of the infra agent. A POC puts
  the build of the POC on the one `image:` line of
  `lab/agent/app/deployment.yaml`, always by digest
  (`<image>:<tag>@sha256:<digest>`), in the pull request that sets 1
  replica, and the pull request that ends it puts the baseline back. A
  config change of the POC goes in `lab/agent/config/` in the same pull
  request.
- **Who merges.** An agent may merge a pull request that changes only
  `kubernetes/apps/ai/agents/lab/` (and its changelog fragment) when every
  check is green, the Merge gate included. `kubernetes/apps/ai/` is in the
  "ask first" class, so when the gate asks for the owner, the owner merges.
  A change outside the lab follows the rules of its own path.
- **What it never gets.** No chat channel and no tool server: no GitHub, git
  gate, host, Home Assistant, Terraform, cluster, Flux or vault tool, no web
  search or fetch and no browser. No workspace or vault share, no database,
  no backup policy or mover, no heartbeat check, and no key or Secret of
  another trust domain. The agent pod reaches DNS (two names), the model
  gateway (`LITELLM_URL` of site 2), the sandbox gateway of its own
  namespace and the sign-in server for its check, and nothing else; its
  sandboxes have no network (`lab/agent/config/sandbox-policy.yaml`). Its
  instructions are `lab/agent/config/AGENTS.md`, copied in on each start.
- **Its model.** The name `agents-lab` points at
  `claude-haiku-bridge-infra`, a small model on the plan that calls tools,
  never an opus entry. Its key `agents-lab` lists that name only and has a spend
  limit ([litellm.md](litellm.md#the-lab)).
- **Its Secret.** `agent-secret` in `agents-lab`
  (`lab/agent/app/secret.sops.yaml`, listed in its `kustomization.yaml`):
  `LITELLM_API_KEY` (the value of the key `agents-lab`), the gateway
  password `OPENCLAW_GATEWAY_TOKEN`, the sign-in email
  `OPENCLAW_UI_ALLOW_USER` and `identity-scopes.json` (that email with
  `["operator.admin"]`). The init container `values-check` stops the pod
  while a value is empty or `pending`.
- **The edge proxy lab.** `lab/edge-lab/` is a one-shot test of an edge proxy
  with an external sign-in check, on made-up users, groups and hosts. It shares
  only the namespace with the gateway: one Job
  (`edge-lab-envoy-gateway`), with a private etcd and kube-apiserver,
  oauth2-proxy with its sessions in Valkey, a fake issuer, an echo app and the
  test in one pod. The steps and
  their pass rules are at the top of `app/scripts/harness.py`. The pod has no
  token of the cluster, no volume that stays and no network rule of its own.
  Its containers share their processes, so that the test can read their memory
  and stop two of them. Envoy Gateway gets two Gateways there: the one Envoy
  container runs the first, and then the second, whose own policy refuses each
  request that no route policy lets in. The result is in Loki
  (`{namespace="agents-lab", app="edge-lab"} |= "EDGELAB"`): one line per
  step, then `result=PASS`, `FAIL` (the proxy misses a step) or `ERROR`.
  `ERROR`, or no last line, says that the test itself failed, and nothing
  about the proxy, unless its detail says that the proxy itself died. The
  pod stays 30 minutes after the end, for the logs of its other containers.
  A change of its files or of an image runs it again. It is the upgrade test
  of Envoy Gateway, and its control is the last run of the version that is
  live. An upgrade takes two runs: first the new CRDs (`app/crds/build.py`) with
  the live version, then the new CRDs with the new version. Only a run with
  exactly these inputs counts. To remove the lab, delete the folder and its
  line in `lab/kustomization.yaml`, and run `classlist.py write`: the generated
  class lists hold its entry too.
- **Read access.** The read servers of infra at site 2 read `agents-lab`
  (`infra/site2/read-access/app/lab-read.yaml`: the role view and the Cilium
  read) with no patch right, so the lab runs only as git says.

## The pilot agent

**Removed on 2026-12-09** (the owner's decision): Flux no longer applies
`pilot/`, and the namespace `agents-pilot` is gone with its agent pod, sandbox
gateway, Signal daemon and their volumes. Two things stay. The directory
`shared/scripts/` stays in git, because the pods of infra and
household load those scripts. The ClusterRepository `agents` keeps the
snapshots of the pilot and keeps `agents-pilot` in its `allowedNamespaces`, so
the deleted policies can finish their delete ("Move a trust domain to
another repository"); a later pull request removes that line. The text
below describes the pilot as it ran.

One personal agent in `agents-pilot` (`pilot/agent/`,
`pilot/signal-daemon/`), with no chat channel now: its test Telegram bot
moved to the main agent (below). The product is
OpenClaw, in the agent image
([iT3E/tnwks-agent-image](https://github.com/iT3E/tnwks-agent-image)), whose
README has the contract of the pod.

**Stopped since 2026-11-30.** The agent Deployment is at `replicas: 0`, to
free the memory of the second worker for the household and infra agent
domains (effort 0007). The state volume `agent-state`, its daily snapshots
(the mover copies the volume with no pod), the Secrets, the sandbox gateway
and its checks stay. The heartbeat check leaves `openclaw-agents-pilot` out
of `SERVICES`. The rows of the pilot agent on the AI board (its pod and its
result lines) read as stopped or unknown, and no alert reads them. To start
it again, set `replicas: 1`, and put the service back in `SERVICES` after
its first heartbeat.

**Telegram is off since 2026-11-19.** The owner moved the test bot of the
pilot to the main agent, for the test run of main beside the host
([the runbook](agent-platform-runbook.md#the-test-run-beside-the-host)).
Telegram gives the updates of a bot to one poller, so the change that put
the token in the Secret of main also set `channels.telegram.enabled` to
`false` in the pilot's `openclaw.json`. With it off, the gateway does not
load the Telegram plugin and starts no account
(`observability/tests/test_pilot_channel.py` starts the gateway of the
image with this config and checks it). The rest stays, so the way back is
one revert: the block of the channel, `telegram` in `plugins.allow`,
`commands.ownerAllowFrom`, the token in the pilot's Secret, and the rule to
the Telegram API in its network policy.

The pilot runs on for the platform: the daily heartbeat (it sends no
message to a channel), the backups and the nightly snapshot, the sandbox
gateway, the restore drills and the scheduled checks of `agents-pilot`,
none of which uses the channel. What it gives up: nobody can chat with it,
so a test of a chat turn, a tool call from a chat or an answer in a chat
runs on the main agent now, and the pilot answers no chat at a limit of
the Claude plan. A later step can take the token out of the pilot's Secret
and the Telegram rule out of its network policy (with the rule of the
policy test of main), once the main agent has its own bot.

**Signal is off for now.** The Signal daemon stays in the repository but out of `pilot/kustomization.yaml`, and
the config of the agent has no Signal channel. When the test Signal number
exists, one change turns it on: the daemon in the kustomization, the