# Backups

What the homelab backs up, where it goes, how it authenticates, and how to get
it back. The scenario playbooks that use these backups are in
[`disaster-recovery.md`](disaster-recovery.md).

## At a glance

| What | Tool | When | Where | Kept | RPO |
| --- | --- | --- | --- | --- | --- |
| Postgres (every app database) | CloudNativePG barman-cloud plugin | WAL continuously, base backup 01:00 | S3 `cnpg/<cluster>/` | 30 days, point-in-time | minutes |
| App config PVCs (list below) | kopiur (Kopia) | nightly 02:00-03:00 | S3 `kopiur/` | 3 latest, 7 daily, 4 weekly, 6 monthly | 24 h |
| Agent platform PVCs (list below) | kopiur (Kopia), repository `agents` | daily, by each policy | S3 `kopiur-agents/` | 3 latest, 7 daily, 4 weekly, 6 monthly | 24 h |
| Finance agent PVC (list below, not yet applied) | kopiur (Kopia), repository `agents-finance` | daily | S3 `kopiur-finance/` | 3 latest, 7 daily, 4 weekly, 6 monthly | 24 h |
| Main agent PVC (list below, no backup yet) | kopiur (Kopia), repository `agents-main` (not in git yet) | daily | Its own prefix | 3 latest, 7 daily, 4 weekly, 6 monthly | 24 h |
| UniFi controller | controller auto-backup (`.unf`), `unifi-gdrive-copy` → nfs-server `/gdrive-sync` → `tnwks-gdrive-sync` | 02:00, 02:15, copied 02:30 | controller PVC + host folder `tnwks-backups\nfs-gdrive-sync\unifi`, synced with Google Drive | 14 on the controller, 30 on the export, 30 in the folder | 24 h |
| Aruba SW03 config | `tnwks-aruba-backup` | 02:45, saved when changed | host folder `tnwks-backups\aruba`, synced with Google Drive | 60 versions | 24 h |
| Everything declarative | git | every merge | GitHub | full history | 0 |
| Terraform state | Terraform Cloud | every apply | TFC workspaces | TFC history | 0 |

S3 is `tnwks-homelab-backups-654654262098` in the prod AWS account,
`us-west-2` (`infrastructure/terraform/modules/aws/s3_backups.tf`).

## Decisions

- **AWS S3 in the prod account** for anything in the cluster. It is off the
  desktop, already managed by Terraform, and both tools treat S3 as their
  reference backend. Cost is cents a month at this size.
- **Google Drive** for single-file artefacts produced outside the cluster: the
  UniFi `.unf` and the switch config. The distro writes them to a host folder,
  `C:\ProgramData\tnwks-backups`, and Google Drive for desktop in the owner's
  session syncs that folder with Google Drive ([below](#the-host-folder-of-the-backups)). The
  distro runs as its own standard Windows account, which can not open the
  owner's Drive, so the folder is the hand-off. Drive handles a few files well and a Kopia repository
  (thousands of small blobs over WSL's drvfs) badly, so it is never a
  repository target.
- **barman-cloud for Postgres**, the CloudNativePG plugin (bjw-s runs the same).
  Continuous WAL archiving gives point-in-time recovery; a nightly file copy of
  a live database would not even be consistent.
- **kopiur for PVCs**, the Kopia operator onedr0p and bjw-s moved to from
  VolSync + restic. Client-side encryption (`KOPIA_PASSWORD`), deduplication,
  GFS retention, and a `Restore` CR. It is alpha (`v1alpha1`), so the CRDs may
  change between releases: read its changelog before Renovate bumps.
- **`copyMethod: Direct`.** local-path has no CSI snapshots, so the mover reads
  the live PVC read-only on the app's node. That is crash-consistent, which is
  fine for config directories. Databases never go through kopiur.
- **IAM Roles Anywhere, no IAM user.** See [Credentials](#credentials).
- **Daily, small, incremental.** The home uplink peaked at 7.7 Mbit/s over a
  week (median 0.4), so everything has to be small. It is: Postgres is about
  350 MB (base backup well under that compressed), the kopiur set about 100 MB
  before deduplication, and every later run uploads only changes.
  The one steady stream is WAL: Home Assistant's recorder writes about 1.5 GB a
  day uncompressed, so the Cluster sets `wal_compression: zstd` and the plugin
  compresses segments with zstd before upload. Spread over the day that is a
  small fraction of the uplink.
- **Versioning as the undo window.** The bucket keeps deleted and overwritten
  objects for 30 days, and the backup role can't touch bucket settings. A
  leaked session (or a bad retention change) can't destroy history.

## What is backed up

### Postgres

Every app has its own CNPG cluster (`kubernetes/components/cnpg-cluster`, an
`<app>-db` Flux Kustomization). Each archives WAL and takes a daily base
backup to `s3://<bucket>/cnpg/<app>/<site>/`, from its own ObjectStore; an app
with a standby on the other WSL site (`cnpg-standby`) has a replica there that
re-archives under that site's name. Anything in a CNPG cluster is covered by
barman-cloud; there is nothing per-database to configure.

The shared `databases/postgres` cluster is retired on homelab-wsl (all its
databases were imported into the apps' own clusters first). Its last base
backup (2026-11-07 01:00 UTC) and WAL stay under `cnpg/homelab-wsl/`.

### PVCs (kopiur)

`kubernetes/apps/kopiur-system/kopiur/policies/`, one file per PVC:

| App | PVC | Why |
| --- | --- | --- |
| Home Assistant | `home-automation/config-home-assistant-0` | `.storage` (integrations, device and entity registries, auth), and the house content: packages, dashboards, our own cards and integrations, which are live on the volume only (git has the state of their first copy). Recorder history is in Postgres; `configuration.yaml` is in git |
| Mealie | `production/mealie-config` | Recipe images and the app's secrets. Recipes are in Postgres |
| UniFi | `networking/config-unifi-0` | Includes the controller's `.unf` auto-backups. The MongoDB PVC is skipped: a `.unf` restore is the supported path |
| changedetection | `production/config-changedetection-0` | Watch list and history |
| Firefly III | `production/firefly-upload` | Transaction attachments (none yet). The ledger is in Postgres; the Passport keypair and `APP_KEY` are in git (SOPS) |
| Transcriber | `production/transcriber-audio` | Clip audio (~7 MB per hour of speech, kept 90 days). Transcripts are in Postgres; the models download again. Runs on homelab-wsl-02, so its snapshots are in that site's repository (`kopiur-homelab-wsl-02/`) |
| Valheim | `selfhosted/valheim-data` | World ZIP archives staged in `offsite/` at :10 from Valheim's :05 backup. Snapshots run on homelab-wsl-02 every hour at :20. Kopia keeps 24 hourly, 7 daily, 4 weekly and 6 monthly snapshots |
| finance-sync | `production/finance-sync-state` | The rollback copy, on homelab-wsl only: the state the jobs feeding Firefly kept as files until 2026-11-02. It now lives in Postgres (`finance-sync-pg`), so failover and the standby restore don't copy this PVC (`docs/apps/finance-sync.md`) |

The mover must run as the app's user (`mover.securityContext`): kopia fails
the snapshot on any file it can't read. Home Assistant and changedetection are
568 (their private files use 0600), Firefly 33 (www-data), the others (including
finance-sync) 1000.

To add one: copy a policy file, change the name, namespace, PVC and user, add the
namespace to `allowedNamespaces` in `repository/clusterrepository.yaml` if it is
new, and list the file in `policies/kustomization.yaml`.

The agent platform keeps its policies with each app instead, in its own trust
domain's directory, since only homelab-wsl runs it
(`docs/apps/agent-platform.md`, "The pilot agent"). They write to the
repository of the agent trust domains (ClusterRepository `agents`, prefix
`kopiur-agents/`), which has its own password and its own role, not to the
shared one (`docs/apps/agent-platform.md`, "Backups of the agent trust
domains"):

| App | PVC | Policy | Why |
| --- | --- | --- | --- |
| Pilot agent (removed 2026-12-09) | `agents-pilot/agent-state` | `agent-state-v2` | The state of the product (sessions, workspace) and its archives. Mover user 1000 |
| Pilot Signal daemon (removed 2026-12-09) | `agents-pilot/signal-state` | `signal-state` | The keys of the test Signal account and the archive of each start. Mover user 65532 |
| Finance agent | `agents-finance/agent-state` | `agent-state`, in the repository `agents-finance` | The state of the finance agent and its archives. Mover user 1000. In git, not applied until the volume is ([the finance repository](#the-finance-repository)) |
| Old vault of infra | `agents-infra/vault-ro` | `vault`, in the repository `agents-infra` | The notes of infra from before they moved into its workspace, read through a read-only claim (an NFS volume, `copyMethod: Direct`). Mover user 1000, the uid of the export. It stays until the owner deletes the export ([agent-platform.md](../apps/agent-platform.md#the-vault-shares)) |
| Main agent | `agents-main/agent-state` | `agent-state`, in the repository `agents-main` | The state of the main agent and its archives. Mover user 1000. The volume is applied at step 1 of its cutover; the policy is in git and not applied until the repository `agents-main` is `Ready`, which comes in the steps of [the finance repository](#the-finance-repository) |

The snapshots of the pilot agent from before the move (policy `agent-state`)
stay in the shared repository until they are deleted; the runbook restores
one of them (`docs/apps/agent-platform-runbook.md`, "A snapshot from before
the move").

The pilot was removed on 2026-12-09: Flux pruned its policies
`agent-state-v2` and `signal-state` with the namespace. Their snapshots stay
in the repository `agents` (`deletion.onPolicyDelete: Retain`, the default) until
someone deletes them.

Those namespaces are `restricted` and deny by default, so the policy sets the
mover's `podSecurityContext` too, and the namespace has a `backup-mover`
policy that lets the movers reach S3 and the API server.

### Deliberately not backed up

| What | Why |
| --- | --- |
| Immich (library, Postgres, model cache) | Not needed |
| Frigate media and config | Config is in git; recordings aren't wanted |
| Vaultwarden `/config` | Not in use. Its database is in Postgres anyway |
| zwave-js-ui | No Z-Wave network is configured (the store has no `settings.json`, so no network keys). Add it the day a network exists: losing the keys means re-pairing every device |
| Mosquitto | Retained messages rebuild as devices publish |
| Grafana PVC | Dashboards are in git, its database is in Postgres |
| Prometheus, Loki, Tempo, Alertmanager | Telemetry |
| Media stack (sonarr, radarr, prowlarr, recyclarr, qbittorrent, jellyfin, ombi, wizarr) | Rebuildable; revisit if re-configuring them ever hurts |
| Plausible ClickHouse | Analytics events; acceptable loss |
| Obsidian CouchDB | Sync relay; the vault lives on the devices |
| peloton-to-garmin, Valkey, `nfs-server-data` | Re-auth, cache, built from git |
| Windows host, the WSL disk image | Out of scope for now |
| MS-01 cluster | Down. Its Postgres Cluster shares the barman config (its own `serverName`) |

## Credentials

```
cert CN homelab-wsl-backups  (Secret kopiur-system/aws-backup-certificate, SOPS)
  -> CronJob kopiur-system/aws-backup-credentials, every 30 min
     aws_signing_helper credential-process -> Roles Anywhere (prod, us-west-2)
  -> role tnwks-rolesanywhere-backups: S3 object read/write on the bucket only
  -> 4-hour STS session -> Secret aws-backup-sts in databases/ and kopiur-system/
       databases: the barman-cloud ObjectStore reads it on each upload
       kopiur-system: the ClusterRepository; kopiur projects a fresh copy into
       the app namespace before every mover run
```

The repository of the agent trust domains has a chain of its own, beside
this one (`kubernetes/apps/kopiur-system/agents-repository/`):

```
cert CN homelab-wsl-agent-backups  (Secret kopiur-system/aws-backup-certificate-agents, SOPS)
  -> CronJob kopiur-system/aws-backup-credentials-agents, every 30 min (:15, :45)
  -> role tnwks-rolesanywhere-backups-agents: list, read and write kopiur-agents/ only
  -> 4-hour STS session -> Secret aws-backup-sts-agents in kopiur-system/
       the repository of the agent trust domains; kopiur projects a fresh copy
       into the namespace of the trust domain before every mover run
```

The finance trust domain has a third chain, the same way
(`kubernetes/apps/kopiur-system/agents-finance-repository/`): one repository
for each trust domain.

```
cert CN homelab-wsl-agents-finance-backups  (Secret kopiur-system/aws-backup-certificate-agents-finance, SOPS)
  -> CronJob kopiur-system/aws-backup-credentials-agents-finance, every 30 min (:05, :35)
  -> role tnwks-rolesanywhere-backups-agents-finance: list, read and write kopiur-finance/ only
  -> 4-hour STS session -> Secret aws-backup-sts-agents-finance in kopiur-system/
       the repository agents-finance; kopiur projects a fresh copy into
       agents-finance before every mover run
```

- Same trust anchor and CA as the SOPS workstation certificates
  (`environments/prod/aws/rolesanywhere/`), separate role and profile
  (`modules/aws/rolesanywhere.tf`). The role trusts only CN
  `homelab-wsl-backups`; removing it from
  `rolesanywhere_backups_common_names` and applying revokes the cluster
  immediately. The role of the agents repository trusts only CN
  `homelab-wsl-agent-backups` and is an entry of
  `rolesanywhere_backups_prefixed` (`environments/prod/aws/main.tf`); its
  profile and role ARNs reach the CronJob as `RA_AGENT_BACKUPS_PROFILE_ARN`
  and `RA_AGENT_BACKUPS_ROLE_ARN` in `kubernetes/clusters/wsl/cluster-settings.yaml`.
  Without those two keys the refresher stops at its start (`missing env`) and
  `KubeJobFailed` fires.
- A refresher outage leaves the last session valid for up to 4 hours. A
  failed run raises `KubeJobFailed`.
- In the namespaces of the agent platform (label
  `agents.home.arpa/trust-domain`) an admission rule refuses each ConfigMap
  write of a mover, whose roles otherwise reach every ConfigMap there
  (`docs/apps/agent-platform.md`, "The backup mover and ConfigMaps"). The
  mover still gets the projected copy above.
- **The certificate expires 2027-11-02.** Renew before then:

  ```bash
  T=$(mktemp -d)
  infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh homelab-wsl-backups "$T" 365
  # put $T/homelab-wsl-backups.pem / .key into tls.crt / tls.key:
  sops kubernetes/apps/kopiur-system/aws-backup-credentials/app/secret-certificate.sops.yaml
  rm -rf "$T"
  ```

  The certificate of the agents repository goes in with no value on the
  screen (`sops --set` takes each file as a JSON string), one year after it
  was issued:

  ```bash
  T=$(mktemp -d)
  F=kubernetes/apps/kopiur-system/agents-repository/app/secret-certificate.sops.yaml
  infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh homelab-wsl-agent-backups "$T" 365
  bin/sops --set "[\"stringData\"][\"tls.crt\"] $(jq -Rs . < "$T/homelab-wsl-agent-backups.pem")" "$F"
  bin/sops --set "[\"stringData\"][\"tls.key\"] $(jq -Rs . < "$T/homelab-wsl-agent-backups.key")" "$F"
  rm -rf "$T"
  ```

- **`KOPIA_PASSWORD`** (`kopiur-system/kopiur-repository`, SOPS) encrypts every
  kopiur snapshot. Without it the `kopiur/` data is unreadable, so it belongs on
  the off-site key media with the age key ([BCP](disaster-recovery.md#off-site-keys)).
  The agents repository has its own `KOPIA_PASSWORD`
  (`kopiur-system/kopiur-repository-agents`, SOPS): without it the
  `kopiur-agents/` data is unreadable. It is made once, straight into the
  encrypted file, and never shown:

  ```bash
  bin/sops --set "[\"stringData\"][\"KOPIA_PASSWORD\"] \"$(openssl rand -hex 32)\"" \
    kubernetes/apps/kopiur-system/agents-repository/app/secret-password.sops.yaml
  ```

  Its off-site copy is that encrypted file, copied as it is to the kit next to
  the age key that opens it. Set the value only before the repository is
  created: Kopia creates the repository with it.
- After a fresh install the STS Secrets hold placeholders until the first
  refresh. Run one now instead of waiting:

  ```bash
  kubectl -n kopiur-system create job --from=cronjob/aws-backup-credentials sts-now
  # the agents repository
  kubectl -n kopiur-system create job --from=cronjob/aws-backup-credentials-agents sts-agents-now
  ```

  If kopiur already tried with the placeholders, the ClusterRepository sits in
  `Failed` with "The AWS Access Key Id you provided does not exist". Delete its
  failed discovery Job (`kubectl -n kopiur-system delete job s3-discovery`) and
  it re-bootstraps; then delete any `Pending` Snapshots and create new ones.
  Barman retries WAL on its own.

### The finance repository

One repository for each trust domain: the finance trust domain gets its own
role, prefix, certificate, password and refresher
(`kubernetes/apps/kopiur-system/agents-finance-repository/`). The prefix is
`kopiur-finance/`, not `kopiur-agents-finance/`: the list deny of the bucket
policy for `agents` matches each prefix that starts with `kopiur-agents`, so
it would refuse the list of the finance role. The Terraform module refuses
such a pair.

Set it up in this order, one merge for each step. The repository never
bootstraps with the placeholder session, and no policy comes before its
grant:

1. **The role.** The entry `agents-finance` of
   `rolesanywhere_backups_prefixed` (`environments/prod/aws/main.tf`): the
   role, the profile, and the two deny statements of the bucket policy for
   `kopiur-finance/`. The apply runs in the Deploy run of the merge, with
   no stop of its own: the merge is the approval
   (`.github/workflows/terraform.yaml`).
2. **The certificate and the password, before the merge of step 3.** The two
   SOPS files went into git with the placeholder `pending`, encrypted to the
   age recipients of `.sops.yaml` only. Add the KMS recipient first, then
   the values, with no value on the screen:

   ```bash
   D=kubernetes/apps/kopiur-system/agents-finance-repository/app
   bin/sops updatekeys -y "$D/secret-certificate.sops.yaml"
   bin/sops updatekeys -y "$D/secret-password.sops.yaml"
   T=$(mktemp -d)
   infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh homelab-wsl-agents-finance-backups "$T" 365
   bin/sops --set "[\"stringData\"][\"tls.crt\"] $(jq -Rs . < "$T/homelab-wsl-agents-finance-backups.pem")" "$D/secret-certificate.sops.yaml"
   bin/sops --set "[\"stringData\"][\"tls.key\"] $(jq -Rs . < "$T/homelab-wsl-agents-finance-backups.key")" "$D/secret-certificate.sops.yaml"
   rm -rf "$T"
   bin/sops --set "[\"stringData\"][\"KOPIA_PASSWORD\"] \"$(openssl rand -hex 32)\"" "$D/secret-password.sops.yaml"
   # The password check: "ok" for 64 hex characters (the pattern above),
   # "not ok" for the placeholder or anything else. No value is shown.
   bin/sops -d --extract '["stringData"]["KOPIA_PASSWORD"]' "$D/secret-password.sops.yaml" \
     | tr -d '\n' | awk '{ v = v $0 } END { print (v ~ /^[0-9a-f]+$/ && length(v) == 64) ? "ok" : "not ok" }'
   ```

   Copy `secret-password.sops.yaml` as it is to the off-site kit, next to
   the age key that opens it ([BCP](disaster-recovery.md#off-site-keys)).
3. **The session.** The two keys `RA_AGENTS_FINANCE_BACKUPS_PROFILE_ARN` and
   `RA_AGENTS_FINANCE_BACKUPS_ROLE_ARN` in
   `kubernetes/clusters/wsl/cluster-settings.yaml`, from the outputs
   `rolesanywhere_backups_prefixed_profile_arns` and
   `rolesanywhere_backups_prefixed_role_arns` for `agents-finance`, and the
   line of `agents-finance-repository/ks.yaml` in
   `kubernetes/clusters/wsl/apps/kustomization.yaml`. After the merge, run
   the refresher once:

   ```bash
   kubectl -n kopiur-system create job --from=cronjob/aws-backup-credentials-agents-finance sts-agents-finance-now
   kubectl -n kopiur-system get job sts-agents-finance-now   # 1/1
   kubectl -n kopiur-system get secret aws-backup-sts-agents-finance -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
   ```

4. **The repository, only when the password check prints `ok`.** Kopia
   creates the repository with the password it finds at its first
   bootstrap, the placeholder too, and a new password does not change an
   existing repository. So run the check of step 2 again on the branch of
   this step, right before its merge:

   ```bash
   D=kubernetes/apps/kopiur-system/agents-finance-repository/app
   bin/sops -d --extract '["stringData"]["KOPIA_PASSWORD"]' "$D/secret-password.sops.yaml" \
     | tr -d '\n' | awk '{ v = v $0 } END { print (v ~ /^[0-9a-f]+$/ && length(v) == 64) ? "ok" : "not ok" }'
   ```

   On `not ok`, stop: set the password (step 2) first. On `ok`, list
   `clusterrepository.yaml` in
   `agents-finance-repository/app/kustomization.yaml`. It grants
   `agents-finance`. Then `kubectl get clusterrepository agents-finance`
   shows `Ready`. (The certificate needs no check of its own: with the
   placeholder, the refresh of step 3 fails.)
5. **The policy, after the volume.** At the cutover of the finance agent,
   list `pvc.yaml` with the inbox pod first, so the volume is made on the
   node of the agent, then `backup.yaml` in the next pull request
   (`kubernetes/apps/ai/agents/finance/agent/app/kustomization.yaml`; steps 1
   and 2 of [The cutover of the finance agent](../apps/agent-platform-runbook.md#the-cutover-of-the-finance-agent)).
   The first snapshot runs at once (`runOnCreate`):
   `kubectl -n agents-finance get snapshots`.

The way back is the same steps in the reverse order: the policy first (its
delete needs the grant, see
[Move a trust domain to another repository](../apps/agent-platform.md#move-a-trust-domain-to-another-repository)),
then the repository, then the credentials, then the role. The snapshots stay
in `kopiur-finance/` after the policy and the repository go. Without the role
entry the bucket policy no longer keeps that prefix to one role.

The certificate is renewed as the one of the agents repository above, with
the CN `homelab-wsl-agents-finance-backups` and the file
`agents-finance-repository/app/secret-certificate.sops.yaml`.

### The main repository

The main trust domain gets its own repository in the same steps as
[the finance repository](#the-finance-repository), one merge for each
step, with these names. The household and infra trust domains get theirs
the same way, with the names of the last two columns:

| Part | Finance | Main | Household | Infra |
| --- | --- | --- | --- | --- |
| Entry of `rolesanywhere_backups_prefixed` | `agents-finance` | `agents-main` | `agents-household` | `agents-infra` |
| Prefix | `kopiur-finance/` | `kopiur-main/` (not `kopiur-agents-main/`, for the reason above) | `kopiur-household/` | `kopiur-infra/` |
| Extra prefixes (`extra_prefixes`) | none | none | `cnpg-household/`, the CloudNativePG archive of the household gateway | `cnpg-infra/`, the CloudNativePG archive of the infra gateway |
| List with no prefix (`allow_head_bucket`) | no | no | yes, for the HeadBucket check of barman-cloud | yes, for the HeadBucket check of barman-cloud |
| Certificate CN | `homelab-wsl-agents-finance-backups` | `homelab-wsl-agents-main-backups` | `homelab-wsl-agents-household-backups` | `homelab-wsl-agents-infra-backups` |
| Role | `tnwks-rolesanywhere-backups-agents-finance` | `tnwks-rolesanywhere-backups-agents-main` | `tnwks-rolesanywhere-backups-agents-household` | `tnwks-rolesanywhere-backups-agents-infra` |
| Directory | `kopiur-system/agents-finance-repository/` | `kopiur-system/agents-main-repository/` | `kopiur-system/agents-household-repository/` | `kopiur-system/agents-infra-repository/` |
| Keys of `cluster-settings.yaml` | `RA_AGENTS_FINANCE_BACKUPS_PROFILE_ARN`, `RA_AGENTS_FINANCE_BACKUPS_ROLE_ARN` | `RA_AGENTS_MAIN_BACKUPS_PROFILE_ARN`, `RA_AGENTS_MAIN_BACKUPS_ROLE_ARN` | `RA_AGENTS_HOUSEHOLD_BACKUPS_PROFILE_ARN`, `RA_AGENTS_HOUSEHOLD_BACKUPS_ROLE_ARN` | `RA_AGENTS_INFRA_BACKUPS_PROFILE_ARN`, `RA_AGENTS_INFRA_BACKUPS_ROLE_ARN` |
| ClusterRepository and its grant | `agents-finance`, grants `agents-finance` | `agents-main`, grants `agents-main` | `agents-household`, grants `agents-household` | `agents-infra`, grants `agents-infra` |
| The policy after the repository | `finance/agent/app/backup.yaml` | `main/agent/app/backup.yaml` | `household/agent/app/backup.yaml` | `infra/agent/app/backup.yaml` |

Step 1, the role, is in `environments/prod/aws/main.tf`. The other steps
follow it, in the order of the finance repository.

An entry can give its role more prefixes of the same trust domain in
`extra_prefixes`: the same role, certificate and session, and on an exclusive
entry the same bucket policy for each prefix. The infra entry holds
`cnpg-infra/`, where the CloudNativePG cluster of the infra gateway archives
its base backups and WAL (effort 0017 WS4), and the household entry holds
`cnpg-household/` for the cluster of the household gateway. The shared backup
role, which writes `cnpg/`, and the site roles do not reach them.

barman-cloud checks the bucket with HeadBucket before each archive and
backup. S3 authorizes that call as `s3:ListBucket` with no `s3:prefix` key,
which the list statement of the own prefixes does not match, so the infra
and household entries also set `allow_head_bucket`: its role may list with no prefix (IAM
condition `Null` on `s3:prefix`). The accepted residual: that role can list
the key names, not the data, across the bucket, those under the exclusive
prefixes too. It is the residual already accepted for the shared backup role
and for the Kopia names, which are content addressed. The CloudNativePG names
show the cluster name and the times of its base backups and WAL. The finance
and main entries do not set it and render the same policy as before.

## Checking backups

```bash
# Postgres: last base backup, WAL archiving
kubectl -n databases get backups
kubectl cnpg status postgres -n databases     # "Continuous Backup status"
# kopiur
kubectl get snapshotpolicies,snapshots -A
# STS session expiry
kubectl -n databases get secret aws-backup-sts -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
kubectl -n kopiur-system get secret aws-backup-sts-agents -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
kubectl -n kopiur-system get secret aws-backup-sts-agents-finance -o jsonpath='{.metadata.annotations.backups\.tnwks\.us/expires}'
kubectl get clusterrepositories
# Desktop timers (copy of the gdrive-sync export, switch config), in the site 1 distro
systemctl list-timers 'tnwks-*.timer'
systemctl show -p Result -p ExecMainExitTimestamp tnwks-gdrive-sync tnwks-aruba-backup
journalctl -u tnwks-gdrive-sync -u tnwks-aruba-backup -n 20
ls -lt /mnt/c/ProgramData/tnwks-backups/aruba | head -3
# The writer on the site that runs UniFi
kubectl -n networking get cronjob unifi-gdrive-copy
```

Alerts: `PostgresBackupStale` (no base backup in 30 h, per CNPG cluster), `PostgresWALArchivingStalled` (archiving failing for 15 min),
`LastFailedArchiveTime` (cnpg rules); kopiur's own PrometheusRule (failed or
stale snapshots; `KopiurBackupStale` is patched in the HelmRelease to skip a
policy whose schedule is suspended on a standby site, from the collector's
`homelab_app_backup_scheduled`); `KubeJobFailed` for the credentials CronJobs
(each refresher). `DesktopBackupStale` for the two desktop timers: no run
that wrote a folder of the host folder of the backups succeeded for 36 h
([below](#the-host-folder-of-the-backups)).

## Restoring

Untested backups don't count. Run a restore drill after any change to this
setup and at least once a year ([BCP](disaster-recovery.md#drills)).

### Postgres

Each app has a cluster of its own, `<app>-pg`, from the
[`cnpg-cluster`](../../kubernetes/components/cnpg-cluster/README.md)
component. A recovery makes a new Cluster from the object store. It can't
overwrite a running one, and it takes all data of that app back to one time.

Restore when the data itself is wrong (a bad delete, a failed migration): the
standby on the other site holds the same wrong data. After the loss of a site
or a disk, promote the standby instead
([multi-site](../wsl/multi-site.md)).

The steps below are for an app on homelab-wsl with a standby
([`cnpg-standby`](../../kubernetes/components/cnpg-standby/README.md)), with
the names of Mealie as the example. Mealie itself runs on homelab-wsl-02 since
2026-12-31: for it, swap the two sites in each step (the paths `clusters/wsl`
and `clusters/wsl-02`, and the names `homelab-wsl` and `homelab-wsl-02`).

1. Open a pull request that adds this patch to
   `kubernetes/clusters/wsl/apps/production/kustomization.yaml`:

   ```yaml
   patches:
     - patch: |-
         apiVersion: kustomize.toolkit.fluxcd.io/v1
         kind: Kustomization
         metadata:
           name: mealie-db
           namespace: flux-system
         spec:
           postBuild:
             substitute:
               CNPG_SERVER_NAME: homelab-wsl-g2   # the new archive folder
           patches:
             - target:
                 kind: Cluster
               patch: |-
                 - op: replace
                   path: /spec/bootstrap/recovery/source
                   value: before-restore
                 - op: add
                   path: /spec/bootstrap/recovery/recoveryTarget
                   value:
                     targetTime: "2026-12-22 04:32:00+00"   # with the offset
                 - op: add
                   path: /spec/externalClusters/-
                   value:
                     name: before-restore
                     plugin:
                       name: barman-cloud.cloudnative-pg.io
                       parameters:
                         barmanObjectName: mealie-pg
                         serverName: homelab-wsl   # the old archive folder
   ```

   - `CNPG_SERVER_NAME` names a new archive folder. barman refuses to archive
     a new timeline into a folder that has data, which protects the old
     backups. Set it only here. In the cluster settings or the site overrides
     it reaches the database of every app on the site, and in the `ks.yaml`
     of the app it reaches both sites.
   - The entry `before-restore` is needed. The entry of the site itself
     follows `CNPG_SERVER_NAME` to the new, empty folder.
   - The archive must hold a transaction later than the target time. If the
     old database still runs, run `select pg_current_xact_id()` and then
     `select pg_switch_wal()` on it first.
   - For a failed upgrade of the app, pin the earlier version of the app in the
     same pull request.
2. In the same pull request, set `CNPG_PEER_SERVER_NAME: homelab-wsl-g2` for
   `mealie-db` in `kubernetes/clusters/wsl-02/apps/kustomization.yaml`, by a
   patch of the same form with only the `postBuild` part.
3. When the checks are green, delete the Cluster on homelab-wsl (its PVC goes
   with it) and merge at once. If Flux makes the Cluster from the old manifest
   before it has the merge, delete it again. The new one takes the newest base
   backup from before the target time and replays WAL up to it. The role
   passwords come back with the data.
4. Check the data, then take a base backup. The daily one runs only at 01:30,
   and the standby can't start without one in the new folder:

   ```yaml
   apiVersion: postgresql.cnpg.io/v1
   kind: Backup
   metadata:
     name: mealie-pg-after-restore
     namespace: databases
   spec:
     cluster:
       name: mealie-pg
     method: plugin
     pluginConfiguration:
       name: barman-cloud.cloudnative-pg.io
   ```

5. On homelab-wsl-02, delete the standby Cluster. Flux makes it again from the
   new folder. Don't promote the old standby: it holds the data from after the
   target time.
6. Later, remove `spec.patches` from the patch and keep both server names.
   `bootstrap` only matters when a Cluster is created.

An app without a standby has `bootstrap.initdb` and no `externalClusters`.
There the patch replaces `/spec/bootstrap` with a `recovery` that has
`source`, `database`, `owner` and `secret` as in the test restore below,
and adds `/spec/externalClusters` as a list with the `before-restore` entry.

These steps for the real cluster are rendered from git but not drilled. The
drills ran the recovery itself, on a copy.

#### A test restore

Make a second Cluster next to the real one. It has no `plugins` section, so it
archives no WAL and can't write into the archive of the app:

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: mealie-pg-restore
  namespace: databases
spec:
  instances: 1
  imageName: ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie # as mealie-pg runs
  affinity:
    nodeSelector:
      kubernetes.io/hostname: homelab-wsl-worker-1
  storage:
    size: 1Gi
    storageClass: local-path-ext4
  monitoring:
    enablePodMonitor: false # a copy with no backup fires PostgresBackupStale
  postgresql:
    parameters:
      max_connections: "20" # not lower than on the real cluster
  bootstrap:
    recovery:
      source: mealie-pg
      database: mealie
      owner: mealie
      secret:
        name: postgres-mealie
      recoveryTarget:
        targetTime: "2026-12-22 04:32:00+00"
  externalClusters:
    - name: mealie-pg
      plugin:
        name: barman-cloud.cloudnative-pg.io
        parameters:
          barmanObjectName: mealie-pg
          serverName: homelab-wsl # always set: the default is the local name
```

- Give it a folder and a Flux Kustomization of its own under
  `kubernetes/apps/databases/`, listed only in
  `kubernetes/clusters/wsl/apps/kustomization.yaml`, and run
  `classlist.py write` ([Flux admission](flux-admission.md)). Pull request 3317
  has the exact files. homelab-wsl doesn't apply
  `kubernetes/apps/databases/cloudnative-pg/cluster/`.
- Pin it to `homelab-wsl-worker-1`: `local-path-ext4` exists only on that
  node, and a pod on worker-2 leaves the PVC unprovisionable. The same applies
  to a recovery of a real Cluster on a rebuilt cluster if its PVC is gone.
- Count something on the real database first, set the target time just after
  the count, and compare it on the copy. Then remove the folder and its line.

| Drill | What | Result |
| --- | --- | --- |
| 2026-11-02 | The shared cluster, retired since, to the latest WAL | All nine databases, in 80 seconds |
| 2026-12-22 | `mealie-pg` to 04:32 UTC | 69 recipes, as counted before. Healthy within three minutes of the start |

### A PVC (kopiur)

Scale the app to zero, then restore the newest snapshot into the existing PVC:

```yaml
apiVersion: kopiur.home-operations.com/v1alpha1
kind: Restore
metadata:
  name: home-assistant-restore
  namespace: home-automation
spec:
  source:
    fromPolicy:
      name: home-assistant        # newest snapshot of this policy (offset: 1 = the one before)
  target:
    pvcRef:
      name: config-home-assistant-0
  credentialProjection:
    enabled: true
  options:
    enableFileDeletion: true      # exact mirror; omit for an additive restore
  mover:
    securityContext:
      runAsUser: 568 # the app's user, as in its SnapshotPolicy (Home Assistant: 568)
      runAsGroup: 568
```

`kubectl get snapshots -n <ns>` lists what exists; `source.snapshotRef.name`
picks a specific one. Scale the app back up when the Restore's phase is
`Completed` (`Ready=True`, reason `RestoreSucceeded`). Then delete the
Restore (`kubectl -n <ns> delete restore <name>`): it does nothing more, and
the PVC stays, since kopiur gives a restore target no owner reference.
`bin/site-failover` removes each Restore that it makes once it completes.
On a rebuilt cluster, the PVCs are new and empty: do the same once the app has
created its PVC.

For Valheim, restore the snapshot into `valheim-data` (additive, no
`enableFileDeletion`): the ZIPs come back in `offsite/`. The game's `/config`
is the volume root, so the world is in `worlds_local/` and Valheim's own ZIPs
in `backups/`; the `valheim-stage-archives` job copies those to `offsite/`,
the only path the snapshots keep. To load an archive, stop the server and
extract its `config/worlds_local/` over `worlds_local/`. The `seed-world` init
container does this on a start with no world, from `seed/worlds.zip` or the
newest `offsite/worlds-20261221-*.zip`. Never mount a part of a PVC with
`subPath` on these [Talos-in-Docker workers](../../talos/wsl/README.md): the
kubelet resolves it in its own filesystem, which a kubelet restart empties.
On 2026-12-22 that gave Valheim an empty world.

The volumes of the agent platform restore from the repository `agents`, by
the steps in `docs/apps/agent-platform-runbook.md` ("Restore the state of an
agent"), which also restore a snapshot taken before the move.

### UniFi

Upload the newest `.unf` (the host folder `tnwks-backups\nfs-gdrive-sync\unifi`,
its copy in Google Drive, older copies in Drive `Backup/nfs-gdrive-sync/unifi` and
`Backup/unifi`, or the controller's
`/config/data/backup/autobackup`) under Settings, System, Backups, Restore. It
keeps the APs' device keys, so nothing needs re-adopting. Without a `.unf`, see
"The controller database is lost" in [`../network/unifi.md`](../network/unifi.md).

### Aruba SW03

The files in the host folder `tnwks-backups\aruba` (and its copy in Google Drive;
older ones in Drive `Backup/aruba`) are `show running-config` output. To restore,
paste the relevant sections in config mode, or copy the file to the switch as
its startup config over TFTP/SCP and reload. The `enable secret` is masked in
the file and has to be set again.

## Into Google Drive: the gdrive-sync drop box

Backups bound for the desktop's Google Drive go through one NFS export, so
nothing in the clusters ever touches the Drive or the host folder:

1. **Writers** (cluster jobs on either site) write to nfs-server's `/gdrive-sync`
   export (`10.5.0.3:/gdrive-sync`, host network on homelab-wsl's worker-1). Only
   the six cluster nodes may write, and every client is squashed to uid/gid 1000,
   the owner of the `0700` export root. Today: `networking/unifi-gdrive-copy`
   (02:15, on the site that runs UniFi), the newest `.unf` into `unifi/`.
2. **The desktop** (`tnwks-gdrive-sync.timer`, 02:30, role `wsl_backups`) mounts
   the export read-only and only the host folder
   `C:\ProgramData\tnwks-backups\nfs-gdrive-sync`, both inside the unit's own
   mount namespace, copies files it doesn't have yet (never rewriting one), and
   keeps the newest 30 per subfolder. The mounts go away with the run. Google
   Drive for desktop syncs the folder with Google Drive
   ([below](#the-host-folder-of-the-backups)).

Adding a writer: a job (or CronJob) with an `nfs:` volume on
`10.5.0.3:/gdrive-sync`, its own subfolder, umask 077. The node it runs on must
be in the export's client list (`storage/nfs-server` ConfigMap). Add the
subfolder to `backups_gdrive_subdirs` (role `windows_backups`) in the same
change: the distro may make no folder on the host, so the copy fails, and
copies nothing of that subfolder, until the Windows play makes it.

## The host folder of the backups

The site 1 distro runs as its own standard Windows account (D19), which can
not open the Google Drive of the owner's session (`G:`). So the two timers
write to a host folder, and Google Drive for desktop, signed in as the owner,
syncs that folder with Google Drive. Role `windows_backups` (in `windows-host.yml`, only on
the host whose distro has the timers) makes it:

| Folder | Written by | Rules |
| --- | --- | --- |
| `C:\ProgramData\tnwks-backups` | nobody (the play) | SYSTEM and the Administrators full control; the owner's account may change and delete all of it (Modify, with no change of rules or owner); the account of the distro reads; Users nothing |
| `...\aruba` | `tnwks-aruba-backup`, as `wsl_distro_user`, through `/mnt/c` | as above, and the account of the distro makes and changes files (no folder, no link) |
| `...\nfs-gdrive-sync` | nobody (the play) | as the top folder |
| `...\nfs-gdrive-sync\unifi` | `tnwks-gdrive-sync`, as root, in its own mount | as `aruba` |

The switch config holds the admin password hash and the SNMP community, so
Users get no rule: no other account on the host, the account of the host
server of the main agent included, can read the folder. The owner's account
is `backups_owner_account` in the host vars of site 1, which names
`wsl_move_present_account` (encrypted host vars), the account that owned the
distro before its move. It is its own variable, so a change of the move
switches never takes the rights from the owner. The rules come from the module
`tnwks_win_dir_acl` (`editor`, `reader`, `writer`, `readers: none`). The owner's
account has Modify on each folder of the tree, since "Sync with Google Drive"
syncs both ways and Drive for desktop refuses a folder that it can not write.
A file or folder that it adds in the top folder or in `nfs-gdrive-sync` takes
the owner Administrators and the rules of its folder at the next run of the
play; the owner's account keeps Modify on it through those rules.

**The owner's one step** (his own Google sign-in, so only he does it), after
the Windows play gives his account Modify on the folder: on the site 1 host,
signed in to Windows as himself, open Google Drive for desktop, then Settings
(the gear), Preferences, "Folders from your computer", "Add folder", and pick
`C:\ProgramData\tnwks-backups` (type the path in the address bar of the
picker: `ProgramData` is hidden). Choose "Sync with Google Drive", then Done
and Save. If the folder is in that list already, remove it, and add it
again in the same way. The folder then shows in Google Drive under "Computers", the name of this
computer, `tnwks-backups`.

**Check it:**

1. After the next 02:30 and 02:45 runs, in the site 1 distro:
   `systemctl show -p Result tnwks-gdrive-sync tnwks-aruba-backup` gives
   `Result=success` for each, and the journal says `saved` or `unchanged`
   (Aruba) and `N new file(s)` (gdrive-sync).
2. `ls -lt /mnt/c/ProgramData/tnwks-backups/aruba /mnt/c/ProgramData/tnwks-backups/nfs-gdrive-sync/unifi`
   lists a `sw03-*.cfg` and the newest `.unf` files.
3. In Google Drive on the web, "Computers", this computer, `tnwks-backups`
   holds the same files, with a time after the run.

**Deletes go both ways.** The owner's account may change and delete the
copies in the folder, and the sync takes each change to the other side: a
file deleted on the host is deleted in Google Drive, and a file deleted in
Google Drive on the web is deleted on the host. A file deleted in Google
Drive, by the sync or on the web, stays in the Google Drive trash for 30
days, and can come back from there
([Google Drive Help](https://support.google.com/drive/answer/2375102)). The next
run of each timer writes the folder as it wants it: `tnwks-gdrive-sync`
copies a file again that the export still has, and `tnwks-aruba-backup`
saves the config again when the newest file left is not the same. A folder
of a backup that is deleted is made again by the next run of the Windows
play; until then the timer that writes to it fails. To remove a copy, delete
it on the host or in Google Drive, or let the rotation do it.

**The alert.** After each run that succeeds, each timer writes
`.last-success` in each folder it wrote (`aruba`, `nfs-gdrive-sync\unifi`).
The SYSTEM task `tnwks-backup-status` (role `windows_backups`, each hour and
at boot) reads when each of those files was written and writes
`tnwks_backup_last_success_timestamp_seconds{backup="<folder>"}` (0 for
none) to the textfile collector of windows_exporter. `DesktopBackupStale`
fires when that is over 36 hours ago (one missed daily run and half a day
more), and when a series that the last 7 days had is gone while
windows_exporter is up (the status file or task is gone). The script and the
task are in `C:\ProgramData\tnwks-backup-status`, outside the folder that
Drive backs up.

- **After the apply that adds it**, no folder has a `.last-success` yet, so
  the alert fires from the first status run until the first good run of each
  unit. Start each unit once by hand after the apply (a write on the host:
  `sudo systemctl start tnwks-gdrive-sync tnwks-aruba-backup` in the site 1
  distro), and the next status run, within the hour, clears it.
- **What it does not see.** `tnwks-gdrive-sync` succeeds when the export has
  nothing new, so a writer of the export that stalls (the UniFi copy,
  `unifi-gdrive-copy`) does not fire this alert: `KubeJobFailed` covers a
  failed CronJob, and the newest `.unf` in `nfs-gdrive-sync\unifi` shows its
  date.

The older copies stay where they were, in `G:\My Drive\Backup` (`aruba`,
`nfs-gdrive-sync\unifi`, `unifi`). Nothing removes them.

