# photo-archive

The write-once archive of the household photo libraries, on homelab-wsl-02.
Each account holder requests a Google Takeout of Photos, as zip files of 4 GB,
to a `Takeout` folder in Drive. A nightly Job copies each new zip file from
Drive to an S3 bucket in Deep Archive, where Object Lock keeps it for a year.
A Job each six months extends the locks, and a Job each week checks the
archive from its S3 Inventory. The buckets, the roles and their policies are
Terraform: `infrastructure/terraform/modules/aws/photo-archive`.

This file is the contract of the namespace: its parts, its Secrets, the
settings it reads, the metrics it sends, its alerts, and what must exist
before a cluster lists it.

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
| `archive-extend/` | The extension of the locks, on 1 January and 1 July at 03:00 local time ("The extension") |
| `archive-extend/app/scripts/extend.py` | The loop over the object versions, and the cap test of phase 2. Tests: `observability/tests/test_photo_archive_extend.py` |
| `archive-extend/app/networkpolicy.yaml` | Out: DNS, the archive bucket, and the Pushgateway |
| `archive-audit/` | The audit, each Monday at 06:00 local time ("The audit") |
| `archive-audit/app/scripts/audit.py` | The newest S3 Inventory and the done records, to the lock, prefix and count gauges. Tests: `observability/tests/test_photo_archive_audit.py` |
| `archive-audit/app/networkpolicy.yaml` | Out: DNS, the inventory bucket, and the Pushgateway |
| `lib/archive_s3.py` | The parts that the extension and the audit share: the session from the Secret files, a small S3 client (Signature Version 4 with the Python standard library, in the form of `kubernetes/apps/security/trail-copy`), and the push to the Pushgateway. Each `kustomization.yaml` puts it next to its script |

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
| `archive-extend` | `photo-archive-extend-sts` | extend | List the object versions, and read and set retention under the archive prefixes (not `pilot/` since phase 3) |
| `archive-audit` | `photo-archive-audit-sts` | audit | Read the inventory bucket |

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
| `PHOTO_ARCHIVE_BUCKET` | The seed and extension Jobs and their network policies; the audit Job (the inventory path); the Loki rule of `kubernetes/apps/security/trail-copy/rules` |
| `PHOTO_ARCHIVE_INVENTORY_BUCKET` | The seed Job (done records), the audit Job, and their network policies |
| `RA_PHOTO_ARCHIVE_UPLOAD_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_UPLOAD_ROLE_ARN` | The refresher, entry `upload` |
| `RA_PHOTO_ARCHIVE_EXTEND_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_EXTEND_ROLE_ARN` | The refresher, entry `extend` |
| `RA_PHOTO_ARCHIVE_AUDIT_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_AUDIT_ROLE_ARN` | The refresher, entry `audit` |
| `RA_TRUST_ANCHOR_ARN` (exists) | The refresher |
| `TIMEZONE` (exists) | The schedules of the three Jobs, and the night window of the seed |
| `CLUSTER_NAME` (exists) | The network policies |

The seed Job has its own settings in `archive-seed/app/cronjob.yaml`:

| Setting | Value | When it changes |
| --- | --- | --- |
| `SOURCES` | Two neutral user keys, each with the rclone remote of its `Takeout` folder: `archive-drive:Takeout` in the Drive of the account of the token, and `archive-drive,shared_with_me:Takeout`, the folder that the other account shares with it | A new source |
| `PILOT_EXPORT` | Empty | Phase 2: the timestamp of the test export (as in its file names, `YYYYMMDDTHHMMSSZ`). It went under `pilot/`. Empty again since phase 3, when the upload role lost `pilot/` |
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
   clock: the zip starts only if it ends by 07:00 at the last measured rate,
   with a margin of 20 %. A night starts at the cap. A copied zip measures
   the rate only when it is at least 300 s of transfer at the cap (about
   349 MiB; a smaller zip measures the start of rclone, not the link), and
   the rate is never more than the cap. A failed zip stops the night, and
   the next night tries it again.
7. Writes the done record of each export with each zip in the bucket.
8. Pushes its metrics.

Each zip is one new rclone process, with the session read from the Secret
files into its environment. The S3 remote is environment variables
(`RCLONE_CONFIG_S3_*`, `env_auth`), so no file holds an AWS credential:

```text
rclone copy <source> s3:<bucket>/<prefix>/<user key>/<export date>/ --include /<zip>
  --bwlimit 1190k --s3-chunk-size 512M --s3-upload-concurrency 1
  --s3-storage-class DEEP_ARCHIVE --size-only --immutable --s3-no-head
  --s3-no-check-bucket --multi-thread-streams 0 --retries 1
```

It is `copy` with a filter for one name, and not `copyto`: `copyto` reads the
destination key (a HEAD) before the copy, which the upload role can not do.
`copy` lists the destination folder instead. The trailing slash keeps rclone
from a HEAD of the folder name, and `--no-modtime` keeps each listing of the
bucket from a HEAD of each object. `--retries 1`: a retry of a whole zip
could run past 07:00, so the next night takes it.

`--multi-thread-streams 0`: above 256 MiB rclone otherwise copies with its
multi-thread code, which reads the new object back (a HEAD) after the upload
whatever `--s3-no-head` says. The upload role gets a 403 there, and the zip
fails although it is complete in the bucket. Without it the S3 backend does
the multipart upload itself, one 512 MiB part at a time, and does no HEAD. It
still checks the upload: each part goes with its MD5 (S3 refuses a part that
does not match), and the ETag that CompleteMultipartUpload returns must be
the MD5 of the parts' MD5s (`multipart upload corrupted` if not). The bucket
uses SSE-S3, so that ETag is an MD5.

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
| `photo_archive_drive_export_bytes{user_key,export}` | `photo-archive-seed` | The bytes of each export that is still in Drive, by its date. With `photo_archive_export_done`, the notice that an export can go |
| `photo_archive_seed_uploaded_bytes{user_key}`, `photo_archive_seed_uploaded_files{user_key}` | `photo-archive-seed` | What the run copied |
| `photo_archive_seed_zips_left{user_key}` | `photo-archive-seed` | The zips of the admitted exports that are not in the bucket yet |
| `photo_archive_seed_skipped_exports{user_key,export,reason}` | `photo-archive-seed` | 1 for each export that is skipped: `not_photos`, `size`, or `bad_index` (a zip index that can not be read) |

The extension Job, in `photo-archive-extend` and its success group:

| Metric | Group | Value |
| --- | --- | --- |
| `photo_archive_extend_last_success` | `photo-archive-extend/result/success` | The time of the last run with no failure |
| `photo_archive_extend_versions` | `photo-archive-extend` | The object versions it saw, delete markers not counted |
| `photo_archive_extend_set` | `photo-archive-extend` | The versions whose retention it set |
| `photo_archive_extend_later` | `photo-archive-extend` | The versions whose lock already ended at or after the target: left as they are |
| `photo_archive_extend_unlocked` | `photo-archive-extend` | The versions with no retention: left for the default retention |
| `photo_archive_extend_failed` | `photo-archive-extend` | The versions whose request failed, and one for each prefix whose list failed |
| `photo_archive_extend_retain_until_seconds` | `photo-archive-extend` | The target date of the run |
| `photo_archive_cap_test_short_set`, `photo_archive_cap_test_long_refused`, `photo_archive_cap_test_passed`, `photo_archive_cap_test_time_seconds` | `photo-archive-extend/mode/cap-test` | The cap test ("The cap test"): 1 when 1 day was accepted, when 500 days was refused, when both; and its time |

The audit Job, in `photo-archive-audit` and its success group. Each lock and
count is of the versions outside `pilot/`:

| Metric | Value |
| --- | --- |
| `photo_archive_audit_last_success` | The time of the last run that ended well (group `photo-archive-audit/result/success`) |
| `photo_archive_inventory_present` | 1 when the inventory bucket has a report, else 0 (the first report comes up to 48 hours after its setup) |
| `photo_archive_inventory_age_seconds` | The age of the newest report |
| `photo_archive_inventory_versions` | The object versions, delete markers not counted |
| `photo_archive_locked_versions`, `photo_archive_unlocked_versions` | The versions with a COMPLIANCE retention, and the versions with none (or another mode) |
| `photo_archive_lock_days_min`, `photo_archive_lock_days_max` | The fewest and the most days left on a lock. Only when a locked version exists |
| `photo_archive_delete_markers` | The delete markers |
| `photo_archive_keys_outside_prefixes` | The keys, `pilot/` too, that are not `takeout/<user key>/<YYYY-MM-DD>/<name>`, `immich/<user key>/...`, `immich-db/...` or `pilot/...`, with a user key of `USER_KEYS` |
| `photo_archive_archived_exports{user_key}`, `photo_archive_archived_zips{user_key}`, `photo_archive_archived_bytes{user_key}` | The exports under `takeout/` in the report, their zips and bytes (current versions) |
| `photo_archive_recorded_exports{user_key}` | The done records under `takeout/` |
| `photo_archive_records_missing{user_key}` | The exports with zips and no record, and no new zip for `RECORD_GRACE_DAYS`; and the records, older than the report, whose zips are not all in it |
| `photo_archive_default_retention_days` | `DEFAULT_RETENTION_DAYS` of the CronJob: 0 until phase 3, then 365 |

## Alerts

`observability/rules.py` (group `homelab.photo-archive`, with a test for each
in `observability/generated/rule-tests*.yaml`), on the Prometheus of
homelab-wsl-02. The times of the last good run come from the status of each
CronJob (kube-state-metrics), which a restart of the Pushgateway does not
lose. Each one goes to the owner, on the board Databases & Backups.

| Alert | When | Design |
| --- | --- | --- |
| `PhotoArchiveSeedStale` | No good night of `archive-seed` for 74 hours (3 nights), while zips wait or the seed can not tell | Section 6: a pod that stops, a night that site 2 slept, the Drive grant |
| `PhotoArchiveExportSafeToDelete` (info) | An export is done and still in Drive: the notice, once a day (the route in `kubernetes/apps/monitoring/alertmanager/app/config/alertmanager.yml`) | 4.1, callout 6 |
| `PhotoArchiveExportNotDeleted` | That export is still in Drive 7 days after its notice | Section 6: Drive fills up |
| `PhotoArchiveDriveFull` | The Drive that the seed Job reads is more than 90% full | Section 6: Drive fills up |
| `PhotoArchiveExportSkipped` | The seed skips an export for its size, or for a zip index it can not read | Section 6: a full export |
| `PhotoArchiveExtendFailed` | The last extension failed for a version or a list | Section 6: the extension fails |
| `PhotoArchiveExtendStale` | No good run of `archive-extend` for 190 days | The same |
| `PhotoArchiveLockShort` | A lock has less than 150 days left | Section 1, G2 |
| `PhotoArchiveLockTooLong` | A lock has more than 400 days left | Section 7, row 3 |
| `PhotoArchiveKeysOutsidePrefixes` | A key is outside the prefixes | Section 6: a wrong file or prefix |
| `PhotoArchiveDeleteMarkers` | A delete marker outside `pilot/` | Section 7, row 1 |
| `PhotoArchiveVersionsUnlocked` | A version with no COMPLIANCE lock, once `photo_archive_default_retention_days` is above 0 (phase 3) | 9, phase 4 |
| `PhotoArchiveAuditStale` | No good run of `archive-audit` for 9 days | Section 8 |
| `PhotoArchiveInventoryStale` | The newest inventory is more than 9 days old, or there is none 9 days after the audit CronJob came | Section 8 |
| `PhotoArchiveRecordsMissing` | Exports and done records that do not match | 4.4 |
| `PhotoArchiveNewestExportOld` | No new export of a user key done for 70 days | Section 1, the last upload of new items |
| `PhotoArchiveCapTestFailed` | The cap test did not pass | Section 7, row 2 |
| `PhotoArchiveCertificateExpiring` | A certificate of the three Leases ends within 30 days | Section 6: a certificate ends |
| `PhotoArchiveBucketSettingsChanged` (Loki) | The trail has `PutBucketPolicy`, `DeleteBucketPolicy`, `PutBucketLifecycle`, `DeleteBucketLifecycle`, `PutBucketVersioning` or `PutBucketObjectLockConfiguration` on the archive bucket, in the last 3 hours | Section 7, row 3 |

The last one is a rule of the Loki ruler on the security stream `cloudtrail`
(`kubernetes/apps/security/trail-copy/rules/`, listed on homelab-wsl-02 with
the trail copy). CloudTrail writes `PutBucketLifecycleConfiguration` as
`PutBucketLifecycle` and `PutObjectLockConfiguration` as
`PutBucketObjectLockConfiguration`; the rule takes both names. The first
apply of the module fires it once, for each setting it makes. A failed Job of
each CronJob also fires `KubeJobFailed`, as each Job does.

## The extension

`archive-extend` runs on 1 January and 1 July at 03:00 in `${TIMEZONE}`. A run
that site 2 missed starts when it wakes, within a day
(`startingDeadlineSeconds: 86400`). In `MODE` `extend`, for each prefix of
`PREFIXES` (`takeout/`, `immich/`, `immich-db/`: the script refuses `pilot/`,
where a COMPLIANCE lock would outlive the lifecycle rule of the pilot):

1. It lists each object version (ListObjectVersions), and skips each delete
   marker.
2. It reads the retention of each version (GetObjectRetention).
3. A date at or after the date of the run plus `RETAIN_DAYS` (365) stays. A run
   never shortens a lock; S3 refuses that in COMPLIANCE mode anyway.
4. An earlier date gets that date, in COMPLIANCE mode (PutObjectRetention,
   with Content-MD5). The bucket policy refuses more than 400 days.
5. A version with no retention stays as it is: the lock goes on by the merge
   of the default retention (phase 3), never by this Job. After phase 3 the
   audit alerts on such a version.

A failed request counts as a failed version, and the run goes on with the
next. A run with a failure ends with exit code 1, and does not push its last
success. To run it again, a pull request moves the schedule for one run, or
the next run takes it: each lock has six months of slack.

## The cap test

Phase 2 only, before the default retention (design section 7, row 2): the
extension role on one `pilot/` version must get 1 day in GOVERNANCE mode, and
must be refused 500 days by the bucket policy. GOVERNANCE, so that a wrong
policy leaves a lock that an administrator can remove.

It runs from git, never by hand:

1. A pull request sets, in `archive-extend/app/cronjob.yaml`, `MODE` to
   `cap-test`, `CAP_TEST_KEY` to the key of the pilot zip (or leaves it empty
   for the first version under `pilot/`; it must have no retention yet), and
   the schedule to a time in the next hour or two (for example
   `"30 14 12 12 *"`).
2. After the run, the log of the Job has the two lines and the result:

   ```text
   cap test: pilot/adult1/<date>/<zip> (<version>): 1 day in GOVERNANCE mode: accepted
   cap test: pilot/adult1/<date>/<zip> (<version>): 500 days: refused (403 AccessDenied)
   cap test: passed
   ```

   and `photo_archive_cap_test_passed` is 1. A failure ends the Job with exit
   code 1 and fires `PhotoArchiveCapTestFailed`.
3. A second pull request sets `MODE` back to `extend`, `CAP_TEST_KEY` to empty,
   and the schedule back to `"0 3 1 1,7 *"`. The pilot's one day ends by
   itself.

## The audit

`archive-audit` runs each Monday at 06:00 in `${TIMEZONE}`. The audit role
reads the inventory bucket only, so the Job sees the archive through S3
Inventory (weekly, all versions, CSV, with the lock fields):

1. It takes the newest dated folder under
   `inventory/<archive bucket>/weekly-all-versions/` that has a
   `manifest.json`, and reads the CSV.gz files that it names. With none yet, it
   pushes `photo_archive_inventory_present 0` and the counts of the done
   records, and ends well.
2. From the rows, it counts the gauges of "Metrics". Keys come URL-encoded in
   the CSV; the script decodes them.
3. It reads each done record under `seed-records/`, of the prefix `takeout/`
   (a record of the pilot stays after the pilot's lifecycle rule removed its
   zips), and compares them with the exports in the report.

Its settings in `archive-audit/app/cronjob.yaml`: `USER_KEYS` (`adult1,adult2`,
as the `SOURCES` of the seed), `INVENTORY_NAME` (`weekly-all-versions`, the
name in the module), `RECORD_GRACE_DAYS` (7), and `DEFAULT_RETENTION_DAYS`:
365 since the pull request of phase 3 (0 before), with `default_retention_days`
of the module. That pull request also took `pilot/` from the upload and
extension roles (`pilot_open = false`). The lock and count gauges leave
`pilot/` out, so the pilot, which has no lock, does not fire
`PhotoArchiveVersionsUnlocked`.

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
  - ../../../apps/photo-archive/archive-extend/ks.yaml
  - ../../../apps/photo-archive/archive-audit/ks.yaml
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
- With no bucket settings, the strict substitution of Flux stops the build
  of each Kustomization that names `${PHOTO_ARCHIVE_BUCKET}`, and its objects
  do not change. The Loki rule of the trail has a default that names no bucket.
- With `pending` in the session of the extend or audit role, the Job fails
  (`KubeJobFailed`), and `PhotoArchiveAuditStale` fires after 9 days.
- Before the first inventory report, the audit pushes
  `photo_archive_inventory_present 0` and ends well.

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
of its Lease, as for the security certificates, and
`PhotoArchiveCertificateExpiring` fires 30 days before it. To renew, make a new certificate for the same CN, put it in its file with
`sops <file>`, and merge. To end the access of a certificate at once, remove
its CN from the allowlist of its role in Terraform and apply.

## The way back

Remove the lines of the namespace from
`kubernetes/clusters/wsl-02/apps/kustomization.yaml`. Flux removes the Jobs
and the Secrets; the namespace itself stays
(`kustomize.toolkit.fluxcd.io/prune: disabled`). The bucket keeps what it has.
