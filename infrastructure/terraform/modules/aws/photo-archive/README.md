# The AWS parts of the photo archive

Called by `environments/prod/aws`, with the default provider: the prod
account, in us-west-2. A write-once copy of the two household photo
libraries, as Takeout zip files in Deep Archive, that nobody can change or
delete for one year once the lock is on (design effort 0009, issue #2708).

| What | Name | File |
| --- | --- | --- |
| The archive bucket: Object Lock on, versions on, SSE-S3, private, `BucketOwnerEnforced`. Since M3, a default retention of 365 days in COMPLIANCE mode | `tnwks-photo-archive-<prod account ID>` | `s3_archive.tf` |
| Its lifecycle: open multipart uploads go after 7 days. Under `pilot/`, current versions go after 30 days, noncurrent versions 1 day later, then the delete markers | | `s3_archive.tf` |
| Its bucket policy: the denies and the retention cap below | | `s3_archive.tf` |
| The inventory bucket: no lock, SSE-S3, private. `inventory/` goes after 90 days, `seed-records/` stays | `tnwks-photo-archive-inventory-<prod account ID>` | `s3_inventory.tf` |
| S3 Inventory of the archive bucket: weekly, CSV, all versions, into `inventory/` | `weekly-all-versions` | `s3_inventory.tf` |
| Four roles through IAM Roles Anywhere, each with its profile and its CN list, sessions of 4 hours | `tnwks-rolesanywhere-photo-archive-<role>`, profile `tnwks-ops-photo-archive-<role>` | `rolesanywhere.tf`, `iam_policies.tf` |

Both buckets carry the tag `tnwks:app = photo-archive`, for AWS Cost
Explorer once the tag is active as a cost allocation tag.

The inventory CSV of all versions always has the version ID, `IsLatest` and
the delete marker flag. The module adds the size, the dates, the storage
class, the ETag, the encryption, and the lock fields: retain-until date,
mode, legal hold and event hold. The first report can take 48 hours.

## The prefixes

| Bucket | Prefix | What |
| --- | --- | --- |
| archive | `takeout/<user key>/<export date>/` | The zip files of each export |
| archive | `immich/<user key>/`, `immich-db/` | A feed through Immich, if the rule of the feed chooses it |
| archive | `pilot/` | The pilot of phase 2. Its lifecycle rule removes it |
| inventory | `inventory/` | S3 Inventory |
| inventory | `seed-records/<user key>/` | The done record of each export |

User keys are neutral (`adult1`, `adult2`), never a name.

## The roles

| Role | Used by | Can | Can not |
| --- | --- | --- | --- |
| `upload` | The seed Job, homelab-wsl-02 | List the archive under its prefixes (`s3:prefix`). Put objects and multipart parts there (`PutObject`, `AbortMultipartUpload`, `ListMultipartUploadParts`). List, put and read `seed-records/` of the inventory bucket | Read an archive object (no `GetObject`). Set a retention or a legal hold: those need `PutObjectRetention` and `PutObjectLegalHold`, which it does not have |
| `extend` | The extension Job, homelab-wsl-02 | List the object versions of the archive. Read and set the retention of a version under the archive prefixes (`GetObjectRetention`, `PutObjectRetention`) | Read an object. Set more than 400 days, or an event hold (the bucket policy) |
| `audit` | The audit Job, homelab-wsl-02 | List and read the inventory bucket | Touch the archive bucket |
| `restore` | A drill or a restore, from the owner's workstation | List the archive and its versions. Restore an object from Deep Archive and read it (`RestoreObject`, `GetObject`, `GetObjectVersion`) | Write anything |

While `pilot_open` is true, `pilot/` is one of the prefixes of `upload` and
`extend`. False takes it from both.

## The bucket policy

It grants nothing. Each role gets its access from its own policy, and the
bucket policy refuses:

| Statement | To whom | What |
| --- | --- | --- |
| `DenyInsecureTransport` | Every principal | Each request over plain HTTP |
| `DenyArchiveRolesDeleteAndSettings` | The four roles, by `aws:PrincipalArn` | `DeleteObject` (so also a delete marker), `DeleteObjectVersion`, `PutObjectLegalHold`, `BypassGovernanceRetention`, `PutBucketPolicy`, `DeleteBucketPolicy`, `PutLifecycleConfiguration`, `PutBucketVersioning`, `PutBucketObjectLockConfiguration`, `DeleteBucket`, `PutBucketPublicAccessBlock`, `PutEncryptionConfiguration`, `PutInventoryConfiguration`, `PutBucketOwnershipControls`, `PutBucketAcl`, `PutObjectAcl`, `PutBucketTagging` |
| `DenyRetentionOverCap` | Every principal | `PutObject` and `PutObjectRetention` when `s3:object-lock-remaining-retention-days` is more than 400 |
| `DenyEventHold` | Every principal | `PutObject` and `PutObjectRetention` that set an event hold (`s3:object-lock-event-hold` = `ON`) |

It does not deny `PutObjectRetention` itself: the `extend` role sets the
retention of each version, and S3 never lets anyone shorten a Compliance
lock.

**The cap.** S3 computes `s3:object-lock-remaining-retention-days` from the
retain-until date of the request. A request with no retention has no value
for the key, so `NumericGreaterThan` is false and the deny does not apply:
an upload with no retention goes on. The cap holds on each request that sets
a retention, by any principal, the Terraform role too. A default retention
of the bucket is at most 365 days (the validation of
`default_retention_days`).

**The event hold.** While an event hold is on, S3 moves the retain-until
date on, past what the cap checks at the request (AWS docs, "Setting limits
on retention periods with a bucket policy"). The archive uses fixed dates
only, so no request may set a hold. A release (`OFF`) stays allowed.

The Terraform role and the root user can still change this policy. Each
change goes through a plan and the owner's merge, and the Loki rule on the
trail stream alerts on a change of the policy or of the lock settings.

## The ramp

| Phase | `default_retention_days` | `pilot_open` | What it means |
| --- | --- | --- | --- |
| 1, 2 | `null` | `true` | Object Lock is on, with no default. An object is locked only by a request that locks it. The pilot goes under `pilot/`, and its lifecycle rule removes it after 30 days |
| 3 (M3) | `365` | `false` | Each new object version gets 365 days in Compliance mode. `upload` and `extend` lose `pilot/` |

`environments/prod/aws` is in phase 3 since M3. A default retention applies
only to an object version written after it is set: the pilot keeps no lock,
and its lifecycle rule removes it 30 days after its upload.

**M3 is a one-way door.** After it, nobody can delete an object, or shorten
its lock, before the lock ends: not the owner, not the root user. Merge it only after the pilot restore passes. A precondition
refuses a default retention while `pilot_open` is true, so both change in
the same merge. Setting `default_retention_days` back to `null` stops new
locks, and the locks that exist stay.

The mode is always `COMPLIANCE`. The validation takes `null` or a whole
number from 1 to 365.

## The certificates

The four roles use the trust anchor and the CA of
`environments/prod/aws/rolesanywhere/`, in the form of the security
platform (`kubernetes/apps/security/aws-credentials/README.md`, "How it
started"). Each role trusts the CN that `environments/prod/aws/main.tf`
lists for it. The owner makes each certificate on the workstation, with
365 days. The key is made in the directory and stays there:

```bash
T=$(mktemp -d)
issue=infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh
$issue homelab-wsl-02-photo-archive-upload "$T" 365
$issue homelab-wsl-02-photo-archive-extend "$T" 365
$issue homelab-wsl-02-photo-archive-audit "$T" 365
$issue owner-photo-archive-restore "$T" 365
```

| CN | Where it goes |
| --- | --- |
| `homelab-wsl-02-photo-archive-upload` | A SOPS Secret of type `kubernetes.io/tls` in the namespace `photo-archive`, made with `sops <file>` (never a plain file first) |
| `homelab-wsl-02-photo-archive-extend` | The same, its own Secret |
| `homelab-wsl-02-photo-archive-audit` | The same, its own Secret |
| `owner-photo-archive-restore` | The owner's password manager only: the `.pem` and the `.key`. Never git, never a cluster |

Then `rm -rf "$T"`. For a drill, the restore certificate comes out of the
password manager into a temporary directory, and an AWS CLI profile reads
it through `aws_signing_helper credential-process`, with the outputs
`rolesanywhere_trust_anchor_arn`,
`rolesanywhere_photo_archive_restore_profile_arn` and
`rolesanywhere_photo_archive_restore_role_arn` (the form of
`task aws:ra-profile`). The runbook of the drill gives the steps.

The upload, extend and audit outputs go to the cluster settings of
homelab-wsl-02:

| Setting | Output of `environments/prod/aws` |
| --- | --- |
| `PHOTO_ARCHIVE_BUCKET` | `photo_archive_bucket` |
| `PHOTO_ARCHIVE_INVENTORY_BUCKET` | `photo_archive_inventory_bucket` |
| `RA_PHOTO_ARCHIVE_UPLOAD_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_UPLOAD_ROLE_ARN` | `rolesanywhere_photo_archive_upload_profile_arn`, `rolesanywhere_photo_archive_upload_role_arn` |
| `RA_PHOTO_ARCHIVE_EXTEND_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_EXTEND_ROLE_ARN` | `rolesanywhere_photo_archive_extend_profile_arn`, `rolesanywhere_photo_archive_extend_role_arn` |
| `RA_PHOTO_ARCHIVE_AUDIT_PROFILE_ARN`, `RA_PHOTO_ARCHIVE_AUDIT_ROLE_ARN` | `rolesanywhere_photo_archive_audit_profile_arn`, `rolesanywhere_photo_archive_audit_role_arn` |

To end a certificate's access at once, remove its CN from its list and
apply. An empty list removes the role and its profile; the bucket policy
still names the role, so a new role of that name gets the same denies.

## Cost

Storage in Deep Archive, the upload requests, two extension runs a year and
a weekly S3 Inventory: less than 5 USD a month with no restore. IAM, STS and
Roles Anywhere carry no charge. Deep Archive bills 180 days at least for
each object, so a pilot removed after 30 days still costs a few cents.

## The way back

Before M3 the archive holds no locked object, and the pilot goes after 30
days. Remove the module call and its outputs, and apply: the roles, the
profiles and the inventory configuration go. A bucket does not go while it
holds objects or versions. After M3 a locked version stays until its lock
ends, whatever the module says; Object Lock can never go off the bucket.
