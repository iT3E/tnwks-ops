# photo-archive

The write-once archive of the household photo libraries, on homelab-wsl-02.
Each account holder requests a Google Takeout of Photos, as zip files of 4 GB,
to a `Takeout` folder in Drive. A nightly Job copies each new zip file from
Drive to an S3 bucket in Deep Archive, where Object Lock keeps it for a year.
The buckets, the roles and their policies are Terraform:
`infrastructure/terraform/modules/aws/photo-archive`.

This file is the contract of the namespace: its parts, its Secrets, the
settings it reads, the metrics it sends, and what must exist before a cluster
lists it.

## The parts

| File | What it is |
| --- | --- |
| `namespace.yaml` | The namespace `photo-archive`: Pod Security `restricted`, and `default-deny` for each pod, ingress and egress. Each app brings its own policy, DNS included |
| `archive-credentials/` | The refresher of the AWS sessions, each 30 minutes: three certificates for IAM Roles Anywhere, three 4-hour sessions in Secrets |
| `archive-credentials/app/cronjob.yaml` | `SESSIONS` has one entry for each certificate. The script is the one of the security refresher, `kubernetes/apps/security/aws-credentials/app/scripts/refresh.py` (its contract is that README, its tests `security/tests/test_aws_credentials.py`). It reads its entries from `SESSIONS`, so it is shared, not copied |
| `archive-credentials/app/secret-sts.yaml` | The three session Secrets. Flux only creates them, and the refresher owns their data |
| `archive-credentials/app/lease.yaml` | One Lease for each certificate. Its renew time is the end of the certificate |
| `archive-credentials/app/rbac.yaml` | The refresher may patch those three Secrets and three Leases, by name |
| `archive-credentials/app/networkpolicy.yaml` | Out: DNS, `rolesanywhere.amazonaws.com` for the helper, `rolesanywhere.us-west-2.amazonaws.com` for the session, and the API server |
| `archive-seed/` | The seed Job, each night at 23:00 local time |
| `archive-seed/app/cronjob.yaml` | Its schedule, settings, image and volumes |
| `archive-seed/app/scripts/seed.py` | The rules of a night ("A night", below), with the Python standard library and rclone. It never prints a credential. Tests: `observability/tests/test_photo_archive_seed.py` |
| `archive-seed/app/networkpolicy.yaml` | Out: DNS, the Drive API hosts, the two buckets, and the Pushgateway ("The network") |

`observability/tests/test_photo_archive_credentials.py` checks that the
manifests of the refresher name the same Secrets, Leases and certificates.

Both Flux Kustomizations are of the "ask first" class
(`kubernetes/apps/flux-system/admission/classlist.py`): the namespace and the
Role of the refresher are kinds that a child outside the class can not apply.
So their SOPS files take the rule `kubernetes/.*\.sops\.ya?ml` of
`.sops.yaml`, with the Flux class keys.

## The sessions

| Job | Secret (namespace `photo-archive`) | Role of the session | What the role can do |
| --- | --- | --- | --- |
| `archive-seed` | `photo-archive-upload-sts` | upload | List the archive bucket, put objects under its prefixes, put the done records under `seed-records/` of the inventory bucket. No read of an object |
| `archive-extend` (WS3) | `photo-archive-extend-sts` | extend | List the object versions, and set retention |
| `archive-audit` (WS3) | `photo-archive-audit-sts` | audit | Read the inventory bucket |

Each Secret has the four keys of `kubernetes/apps/security/aws-credentials/README.md`:
`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` and
`AWS_REGION` (`us-west-2`), and the annotations `security.tnwks.us/expires`
and `security.tnwks.us/certificate-not-after` (the annotation names of the
shared script). Before the first refresh the keys hold `pending`.

A Job mounts its Secret as files and reads them again for each rclone
process: a night is longer than one session.

| Certificate Secret (`kubernetes.io/tls`, keys `tls.crt` and `tls.key`) | File | Lease |
| --- | --- | --- |
| `photo-archive-upload-certificate` | `archive-credentials/app/secret-certificate-upload.sops.yaml` | `photo-archive-upload-certificate` |
| `photo-archive-extend-certificate` | `archive-credentials/app/secret-certificate-extend.sops.yaml` | `photo-archive-extend-certificate` |
| `photo-archive-audit-certificate` | `archive-credentials/app/secret-certificate-audit.sops.yaml` | `photo-archive-audit-certificate` |

## The settings

From `kubernetes/clusters/wsl-02/cluster-settings.yaml`. WS1 gives the new
ones as outputs of `environments/prod/aws`:

| Setting | Used by |
| --- | --- |
| `PHOTO_ARCHIVE_BUCKET` | The seed Job and its network policy |
| `PHOTO_ARCHIVE_INVENTORY_BUCKET` | The seed Job (done records) and its network policy |
| `RA_PHOTO_ARCHIVE_UPLOAD_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_UPLOAD_ROLE_ARN` | The refresher, entry `upload` |
| `RA_PHOTO_ARCHIVE_EXTEND_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_EXTEND_ROLE_ARN` | The refresher, entry `extend` |
| `RA_PHOTO_ARCHIVE_AUDIT_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_AUDIT_ROLE_ARN` | The refresher, entry `audit` |
| `RA_TRUST_ANCHOR_ARN` (exists) | The refresher |
| `TIMEZONE` (exists) | The schedule of the seed Job, and its night window |
| `CLUSTER_NAME` (exists) | The network policies |

The seed Job has its own settings in `archive-seed/app/cronjob.yaml`:

| Setting | Value | When it changes |
| --- | --- | --- |
| `SOURCES` | Two neutral user keys, each with the rclone remote of its `Takeout` folder: `archive-drive:Takeout` in the Drive of the account of the token, and `archive-drive,shared_with_me:Takeout`, the folder that the other account shares with it | A new source |
| `PILOT_EXPORT` | Empty | Phase 2: the timestamp of the test export (as in its file names, `YYYYMMDDTHHMMSSZ`). It goes under `pilot/`. Empty again in phase 3, when the upload role loses `pilot/` |
| `SEED_FROM` | Empty: nothing goes under `takeout/` | Phase 4: the timestamp of the first scheduled export. Each export with an older timestamp stays in Drive and is not copied |
| `WINDOW_START`, `WINDOW_END` | `23:00`, `07:00` | No copy starts outside them |
| `BWLIMIT_KIB`, `RATE_MARGIN` | `1190`, `1.2` | The cap of the design, and the margin of the clock |
| `QUIET_HOURS` | `24` | An export is whole after this long with no new part |
| `SIZE_RATIO` | `0.5` | A later export of more than this part of the seed waits |

## The Drive token

The Secret `photo-archive-drive` has one key, `rclone.conf`: an rclone config
with one remote, `archive-drive`, of type `drive`, scope `drive.readonly`,
with the client ID and secret of the household's own OAuth app (published
for its own use, so the grant does not end each week), and the token of
`rclone authorize`:

```ini
[archive-drive]
type = drive
scope = drive.readonly
client_id = (redacted: the OAuth app)
client_secret = (redacted: the OAuth app)
token = (redacted: the JSON of rclone authorize)
```

`rclone authorize "drive" "<client_id>" "<client_secret>"` on the workstation
signs in, in the browser, as the account of the token. The JSON it prints is
the token. The file goes to SOPS as `archive-seed/app/secret-drive.sops.yaml`:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: photo-archive-drive
  namespace: photo-archive
type: Opaque
stringData:
  rclone.conf: |
    (the config above)
```

Only the seed Job mounts it, at `/drive`. rclone saves each new access token
in its config, so the script copies the file to the scratch volume of the pod
at its start. The refresh token in the Secret does not change.

The other account shares its `Takeout` folder with the account of the token,
as Viewer. It is then in "Shared with me" of the account of the token, and the same token reads it
with the connection string `archive-drive,shared_with_me:Takeout` (the form of
`--drive-shared-with-me`). The first export of the other account in phase 4
shows that Takeout
writes into the shared folder.

## A night

`archive-seed` starts at 23:00 in `${TIMEZONE}`. A run that site 2 missed
while it slept does not start in the day (`startingDeadlineSeconds: 1800`),
and `activeDeadlineSeconds: 30600` stops the pod by 08:00 at the latest. The
script (`archive-seed/app/scripts/seed.py`):

1. Lists the `Takeout` folder of each source, and groups its zip files into
   exports by the timestamp in their names. The parts of one export come in
   series, `takeout-<timestamp>-NNN.zip` and `takeout-<timestamp>-K-NNN.zip`.
   An export is **whole** when each series runs from 001 with no gap, and no
   part came for `QUIET_HOURS` (by the modtimes of the listing).
2. Takes an export only when its timestamp is `PILOT_EXPORT` (to `pilot/`), or
   is at or after `SEED_FROM` (to `takeout/`). It copies whole exports only.
3. Reads the index of each zip of a whole export, with
   `rclone cat --offset --count`: the last 64 KiB of the zip and its central
   directory, and never a member. An export with no entry under
   `Takeout/Google Photos/` is not a Photos export: it is skipped (reason
   `not_photos`).
4. Counts the media files by extension (`.MP` too), unique by CRC-32 and size
   across the whole export, and the items: the `.MP` video of a motion photo
   counts with its photo of the same name in the same folder.
5. Skips a later export of a user key that is more than `SIZE_RATIO` of the
   size of that user's seed export (reason `size`). It waits for the owner.
6. Lists the prefix of each user key in the archive bucket, and copies each
   zip that is not there, oldest export first. Before each zip it reads the
   clock: the zip starts only if it ends by 07:00 at the rate of the zip
   before, with a margin of 20 %. The first zip of a night uses the cap. A
   failed zip stops the night, and the next night tries it again.
7. Writes the done record of each export with each zip in the bucket.
8. Pushes its metrics.

Each zip is one new rclone process, with the session read from the Secret
files into its environment. The S3 remote is environment variables
(`RCLONE_CONFIG_S3_*`, `env_auth`), so no file holds an AWS credential:

```text
rclone copy <source> s3:<bucket>/<prefix>/<user key>/<export date>/ --include /<zip>
  --bwlimit 1190k --s3-chunk-size 512M --s3-upload-concurrency 1
  --s3-storage-class DEEP_ARCHIVE --size-only --immutable --s3-no-head
  --s3-no-check-bucket --retries 1
```

It is `copy` with a filter for one name, and not `copyto`: `copyto` reads the
destination key (a HEAD) before the copy, which the upload role can not do.
`copy` lists the destination folder instead. The trailing slash keeps rclone
from a HEAD of the folder name, and `--no-modtime` keeps each listing of the
bucket from a HEAD of each object. `--retries 1`: a retry of a whole zip
could run past 07:00, so the next night takes it.

The key of a zip is `<prefix>/<user key>/<export date>/<zip name>`, with the
export date from its timestamp (UTC).

## The done record

`seed-records/<user key>/<export date>.json` in the inventory bucket, written
when each zip of a whole export is in the archive bucket. It has the counts
and no name of a photo:

| Field | Value |
| --- | --- |
| `user_key`, `export`, `export_date`, `prefix` | The export, and its folder in the archive bucket |
| `zips`, `bytes`, `zip_names` | Its zip files |
| `series` | For each series (`NNN`, `1-NNN`, ...): `zips`, `bytes`, `media_files` |
| `media_files` | Each media file in the indexes |
| `unique_media` | The media files, unique by CRC-32 and size |
| `motion_videos` | The unique `.MP` files that have their photo |
| `items` | `unique_media` less `motion_videos`: the count to compare with the Dashboard |
| `written` | The time of the record |

The Job lists `seed-records/<user key>/` to know which records exist: the
upload role may list and put under `seed-records/` of the inventory bucket.
If a list fails, the Job writes the record of each whole export again that
night, which gives the same record.

## Metrics

Pushed to the Pushgateway of this site (`kubernetes/apps/monitoring/pushgateway`),
in two groups. A PUT replaces a group, so a series of an export that left
Drive goes with the next push. The ServiceMonitor keeps the `photo_archive_`
gauges of a `photo-archive-<job>` group, with the labels `user_key`, `prefix`,
`export` and `reason`.

| Metric | Group | Value |
| --- | --- | --- |
| `photo_archive_seed_last_success` | `photo-archive-seed/result/success` | The time of the last run that ended well. A failed run does not push it |
| `photo_archive_export_done{user_key,prefix,export}` | `photo-archive-seed` | 1 when each zip of the export is in the bucket with its record, else 0. `export` is the export date. An export in the bucket that left Drive stays 1 |
| `photo_archive_newest_export_seconds{user_key}` | `photo-archive-seed` | The timestamp of the newest done export under `takeout/` |
| `photo_archive_drive_used_ratio` | `photo-archive-seed` | The part of the Drive quota of the token's account in use (`rclone about`: total less free, over total) |
| `photo_archive_drive_waiting_bytes{user_key}` | `photo-archive-seed` | The bytes of the Takeout zip files in the folder of each source |
| `photo_archive_seed_uploaded_bytes{user_key}`, `photo_archive_seed_uploaded_files{user_key}` | `photo-archive-seed` | What the run copied |
| `photo_archive_seed_zips_left{user_key}` | `photo-archive-seed` | The zips of the admitted exports that are not in the bucket yet |
| `photo_archive_seed_skipped_exports{user_key,export,reason}` | `photo-archive-seed` | 1 for each export that is skipped: `not_photos`, `size`, or `bad_index` (a zip index that can not be read) |

The alerts on them are WS3 (`observability/rules.py`).

## The network

`archive-seed/app/networkpolicy.yaml`, on top of `default-deny`:

| To | Why |
| --- | --- |
| DNS of this cluster | Through Cilium's DNS proxy, for the host names below |
| `www.googleapis.com` | The Drive API: lists, range reads, downloads, the quota |
| `oauth2.googleapis.com` | An access token from the refresh token |
| `*.googleusercontent.com` | The content hosts of Drive, where a download can be sent. The pilot confirms if a download uses them; if not, the line goes |
| `${PHOTO_ARCHIVE_BUCKET}.s3.us-west-2.amazonaws.com`, `${PHOTO_ARCHIVE_INVENTORY_BUCKET}.s3.us-west-2.amazonaws.com` | The two buckets, virtual-hosted |
| The Pushgateway pods in `monitoring`, port 9091 | The metrics |

No API server (the pod has no token), and no IAM Roles Anywhere: the
refresher has the certificates. The Pushgateway's own policy lets the seed
pods in.

The pod: non-root, a read-only root file system, no capabilities, and the
resources of the design (request 100m and 640 MiB, limits 1 CPU and 1 GiB:
one part of 512 MiB in memory). rclone comes from its own image, pinned by
digest, which an init container copies into a scratch volume; its binary is
static, so it runs in the Python image. No zip touches a disk.

## Before the merge that lists it

The pull request that lists the namespace on homelab-wsl-02 adds these lines
to `kubernetes/clusters/wsl-02/apps/kustomization.yaml`:

```yaml
  - ../../../apps/photo-archive/namespace.yaml
  - ../../../apps/photo-archive/archive-credentials/ks.yaml
  - ../../../apps/photo-archive/archive-seed/ks.yaml
  - ../../../apps/monitoring/pushgateway/ks.yaml
```

and runs `classlist.py write` for the lists of the admission policy and of
`apps.yaml`. Merge it only when each of these exists:

1. **WS1 applied:** the two buckets, the roles upload, extend and audit, and
   their profiles on the shared trust anchor, each with the CN of its
   certificate in its allowlist.
2. **The cluster settings:** the settings of "The settings" in
   `kubernetes/clusters/wsl-02/cluster-settings.yaml`, from the outputs of
   `environments/prod/aws`.
3. **The certificates:** the owner makes three certificates of 365 days with
   the script of the backups, and puts each in its file, encrypted from the
   start (`sops <file>`, the form of
   `kubernetes/apps/security/aws-credentials/README.md`, step 3, with the
   names of "The sessions" and `namespace: photo-archive`):

   ```bash
   T=$(mktemp -d)
   for job in upload extend audit; do
     infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh "homelab-wsl-02-photo-archive-$job" "$T" 365
   done
   sops kubernetes/apps/photo-archive/archive-credentials/app/secret-certificate-upload.sops.yaml
   sops kubernetes/apps/photo-archive/archive-credentials/app/secret-certificate-extend.sops.yaml
   sops kubernetes/apps/photo-archive/archive-credentials/app/secret-certificate-audit.sops.yaml
   rm -rf "$T"
   ```

   The CNs are the ones WS1 allows. Each file then goes under `resources` in
   `archive-credentials/app/kustomization.yaml` (the lines there).
4. **The Drive token:** the OAuth app, `rclone authorize`, and
   `archive-seed/app/secret-drive.sops.yaml` ("The Drive token"), named under
   `resources` in `archive-seed/app/kustomization.yaml`.
5. **The share:** the `Takeout` folder of the other account is shared with
   the account of the token, as Viewer.
6. **`PILOT_EXPORT`** holds the timestamp of the test export, and
   `SEED_FROM` is still empty.

If it merges early:

- With no certificate Secret, the refresher's pod can not start
  (`CreateContainerConfigError`), each Job fails at `activeDeadlineSeconds`,
  and `KubeJobFailed` fires. The session Secrets keep `pending`.
- With `pending` in the session, or no Drive Secret, the seed Job fails each
  night (`KubeJobFailed`), and copies nothing.
- With no bucket settings, Flux leaves `${PHOTO_ARCHIVE_BUCKET}` empty: the
  network policy names no bucket, and each S3 request fails.

After the merge, the first refresh comes within 30 minutes, and the first
night at 23:00. To see them:

```bash
kubectl -n photo-archive get cronjob,job
kubectl -n photo-archive get secret photo-archive-upload-sts photo-archive-extend-sts photo-archive-audit-sts \
  -o custom-columns='NAME:.metadata.name,EXPIRES:.metadata.annotations.security\.tnwks\.us/expires'
kubectl -n photo-archive logs job/<archive-seed-...>
```

## When a certificate ends

A certificate lasts one year. The refresher writes its end to the renew time
of its Lease, as for the security certificates, and the alert of its end is
WS3. To renew, make a new certificate for the same CN, put it in its file with
`sops <file>`, and merge. To end the access of a certificate at once, remove
its CN from the allowlist of its role in Terraform and apply.

## The way back

Remove the lines of the namespace from
`kubernetes/clusters/wsl-02/apps/kustomization.yaml`. Flux removes the Jobs
and the Secrets; the namespace itself stays
(`kustomize.toolkit.fluxcd.io/prune: disabled`). The bucket keeps what it has.
