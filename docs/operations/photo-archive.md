# Photo archive

A write-once copy of the two household photo libraries in AWS, as Google
Takeout zip files in S3 Deep Archive, that nobody can change or delete for
one year once its lock is on (design effort 0009). This page is its runbook:
the owner's steps in Google, a new certificate, the drill, a full restore,
and what to do when an alert fires.

## Privacy

This section is the privacy policy of the household's Google OAuth app, the
one that reads the Takeout exports from Drive. Its consent screen links here.

- **What the archive holds.** The Takeout exports of Google Photos of the
  household's own accounts: the photos and videos, and the JSON files that
  Google writes next to them (dates, places, album names, descriptions). The
  Job reads only the `Takeout` folders and the quota of Drive. No other data
  of a Google account is read, kept or sent anywhere.
- **What the app can do.** It asks for `drive.readonly`: it can read the
  files of Drive, and it can not change, share or delete any of them. A Job
  on the household's own server lists the `Takeout` folder, reads each new
  export zip, and copies it as it is to the archive. It keeps no copy of a
  zip on a disk.
- **Where the data goes.** Only to one private S3 bucket of the household's
  own AWS account, in `us-west-2`, encrypted at rest. Nothing goes to any
  other place, person or service. Google keeps its own copy as before.
- **Who can read it.** Only the owner of the household's AWS account,
  through one restore role whose certificate stays in the owner's password
  manager. The Jobs on the server can put a file, and can not read one back.
  No credential on the server can read, change or delete a photo.
- **How long it stays.** Each file is locked for one year, and the lock is
  renewed each six months while the archive runs. When the archive stops,
  the owner can delete each file once its lock ends.
- **How to revoke the grant.** In the Google account that gave the consent,
  open [Third-party apps and services](https://myaccount.google.com/connections),
  choose the household's app, and select **Delete all connections**. The Job
  then reads nothing, and its alert fires. A household member who shared a
  folder with that account can also stop the share in Drive.

Questions go to the owner of this repository.

## The parts

| Part | Where | What |
| --- | --- | --- |
| Buckets, bucket policy, the four roles | [`modules/aws/photo-archive`](../../infrastructure/terraform/modules/aws/photo-archive/README.md) | The archive bucket (Object Lock, Deep Archive), the inventory bucket, and the roles upload, extend, audit and restore. The prefixes and the CNs of the certificates |
| The Jobs on homelab-wsl-02 | [`kubernetes/apps/photo-archive`](../../kubernetes/apps/photo-archive/README.md) | The refresher of the sessions, the nightly seed Job, the extension and the audit. The Drive token, the done records and the metrics |
| The restore and drill tool | [`bin/photo-archive-restore`](../../bin/photo-archive-restore) | Run from the workstation, with the restore role. Tests: `observability/tests/test_photo_archive_restore.py` |
| The AWS profile of the tool | `task aws:photo-archive-restore-profile` (`.taskfiles/AwsTasks.yml`) | The profile `tnwks-photo-archive-restore`, with `credential_process` through `aws_signing_helper` |
| The restore certificate | The owner's password manager | CN `owner-photo-archive-restore`: the `.pem` and the `.key`. Never git, never a cluster |
| The Google OAuth app and its token | Google Cloud console, and the SOPS Secret `photo-archive-drive` | Read access to Drive for the seed Job |

The prefixes of the archive bucket, as the tool takes them:

| Prefix | What |
| --- | --- |
| `pilot/<user key>/<export date>/` | The test export of phase 2. Its lifecycle rule removes it after 30 days |
| `takeout/<user key>/<export date>/` | Each export of each account. A full restore takes one of these at a time |
| `immich/<user key>/`, `immich-db/` | Only if the feed goes through Immich |

User keys are neutral (`adult1`, `adult2`). The export date is the date of
the timestamp in the zip names (UTC).

## The Google OAuth app (owner, once)

The seed Job reads Drive as one account of the household, with the
household's own OAuth app. The owner makes it in the console, signed in as
that account:

1. In the [Google Cloud console](https://console.cloud.google.com/), create
   a project with a neutral name.
2. **APIs and Services > Library**: enable the **Google Drive API**.
3. **Google Auth Platform** (the old "OAuth consent screen"), **Get
   started**: an app name with no personal name, the support and contact
   address, and **Audience: External**.
4. **Branding**: the privacy policy link is this page,
   `https://github.com/iT3E/tnwks-ops/blob/main/docs/operations/photo-archive.md#privacy`.
5. **Data access > Add or remove scopes**: add
   `https://www.googleapis.com/auth/drive.readonly`, and nothing else.
6. **Clients > Create client**: application type **Desktop app**. Keep the
   client ID and the client secret in the password manager.
7. **Audience > Publish app**: the status goes from **Testing** to **In
   production**. In Testing, Google ends each grant after 7 days; in
   production it does not, so the seed Job runs for months on one consent.

The app is not sent for verification. `drive.readonly` is a restricted
scope, so at each consent Google shows **"Google hasn't verified this app"**:
choose **Advanced**, then **Go to (the app name) (unsafe)**. An unverified
app can have at most 100 users; it has the household's accounts only.

**Why not Terraform.** The only API for consent screens and OAuth clients
was the IAP OAuth Admin API (`google_iap_brand`, `google_iap_client` in the
Terraform provider). It made Internal consent screens and IAP web clients
only, never an External screen or a Desktop client, and Google shut it down
in March 2026. Nothing else can make them, so these steps stay in the
console. A person gives each consent anyway (charter R4).

## The Drive token

**A first token, or a new one.** The owner makes it on the workstation, with
the client of the app. The client secret goes in by a prompt, so it is not
in the shell history:

```bash
umask 077
T=$(mktemp -d)
read -r  -p 'client ID: ' CLIENT_ID
read -rs -p 'client secret: ' CLIENT_SECRET; echo
rclone config create archive-drive drive scope=drive.readonly \
  client_id="$CLIENT_ID" client_secret="$CLIENT_SECRET" --config "$T/rclone.conf"
unset CLIENT_SECRET
# The browser opens: sign in as the account of the token, then
# Advanced > Go to (the app name) (unsafe) > Continue.
rclone --config "$T/rclone.conf" lsd archive-drive:Takeout | wc -l
rclone --config "$T/rclone.conf" lsd archive-drive,shared_with_me: | wc -l
```

The two counts show that the token reads the `Takeout` folder of its own
account and the folder that the other account shares with it. Do not paste
the listing anywhere.

When Google asks for a new consent (a revoked grant, a changed password, an
account security event), make a new token for the same remote and config:

```bash
rclone config reconnect archive-drive: --config "$T/rclone.conf"
```

(with a `$T/rclone.conf` made from the old one, or a new `config create` as
above).

**Into SOPS.** The owner leaves `$T/rclone.conf` (mode 600) and tells the
lead its path. The lead puts it into the Secret from the repository root,
with no plain copy in the tree, and prints no part of it:

```bash
value=$(python3 -I -c 'import json,sys; print(json.dumps(open(sys.argv[1]).read()))' "$T/rclone.conf")
sops --set "[\"stringData\"][\"rclone.conf\"] $value" \
  kubernetes/apps/photo-archive/archive-seed/app/secret-drive.sops.yaml
unset value
# Check by counts only:
sops -d --extract '["stringData"]["rclone.conf"]' \
  kubernetes/apps/photo-archive/archive-seed/app/secret-drive.sops.yaml | grep -c -E '^(token|scope) = '
```

The last line prints `2`. Then a pull request, and the owner deletes `$T`
(`rm -rf "$T"`). The form of the Secret is in the
[app README](../../kubernetes/apps/photo-archive/README.md#the-drive-token).

## An export, its notice, and its delete in Drive

1. Each account holder requests a Takeout of Google Photos only, as zip
   files of 4 GB, to Drive (the first one is a scheduled export, every two
   months for one year). The other account's export lands in its own
   `Takeout` folder, which it shares with the account of the token.
2. The seed Job copies each whole export over the nights that follow, and
   writes its done record. `photo_archive_export_done` goes to 1.
3. Alertmanager sends the owner the **safe to delete** notice for that
   export. Before the delete, compare the `items` of the done record with
   the count of Photos on the [Google Dashboard](https://myaccount.google.com/dashboard)
   of that account: a difference is 0, or the owner names its kind.
4. Each account holder deletes their own export from their own Drive: the
   `takeout-<timestamp>-*.zip` files of that timestamp only, then empties
   the Drive trash (trashed files still use the quota). The owner tells the
   other account holder when their export is safe to delete.

An export that waits in Drive 7 days after its notice, or a Drive at 90 % of
its quota, raises an alert.

## A new certificate

Each certificate lasts 365 days, and its alert fires 30 days before its end.
For the three certificates of the Jobs, follow
[the app README](../../kubernetes/apps/photo-archive/README.md#when-a-certificate-ends).
For the restore certificate, on the workstation:

```bash
T=$(mktemp -d)
infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh owner-photo-archive-restore "$T" 365
# Put $T/owner-photo-archive-restore.pem and .key into the password manager,
# in place of the old pair. Then:
rm -rf "$T"
```

The key is made in `$T` and never leaves it but to the password manager. To
end a certificate's access at once, remove its CN from the list of its role
in `infrastructure/terraform/environments/prod/aws/main.tf` and merge.

## The drill

A drill restores one prefix and imports it into a **test user** of the
Immich of site 2 (`https://immich.internal.tnwks.us`), never into a real
user. It spans two days: S3 restores an object from Deep Archive in 12 hours
at most at Standard, 48 at Bulk. A drill of the pilot costs cents.

**Once, on the workstation.** The AWS CLI and `aws_signing_helper` (`task
init`), and immich-go at the version the tool pins (`IMMICH_GO_VERSION`).
When it is missing or another version, `import` stops before anything else
and prints how to get it: a download from the immich-go release, a
`sha256sum -c` of the pinned checksum, and an install to `~/.local/bin`.

**The steps.**

1. **The test user.** As an Immich admin: **Administration > Users > Create
   user**, a neutral name such as `drill`, a neutral address, not an admin.
   Sign in as it, then **Account settings > API keys > New API key**, with
   all permissions. Keep the key in a file of the drill directory below.
2. **The certificate.** Make a directory for the drill, and copy
   `owner-photo-archive-restore.pem` and `owner-photo-archive-restore.key`
   from the password manager into it:

   ```bash
   umask 077
   D=$(mktemp -d)
   # the .pem and .key into $D, the API key into $D/immich-key
   task aws:photo-archive-restore-profile CERT_DIR="$D"
   ```

   The task writes the profile `tnwks-photo-archive-restore` and prints the
   name of the archive bucket. Give it to the tool as `--bucket`, or export
   `PHOTO_ARCHIVE_BUCKET` in this shell. The tool passes the profile to each
   `aws` call as `--profile`; it does not touch `AWS_PROFILE`.
3. **Plan.** The objects, the cost at each tier, and the disk:

   ```bash
   P=pilot/adult1/2026-11-30/          # the prefix of the drill
   bin/photo-archive-restore plan "$P" --target "$D/restore"
   ```

   It fails if the target has not the room for the zips, with 2 % and 1 GiB
   to spare.
4. **Request.** A drill uses Standard, for 7 days:

   ```bash
   bin/photo-archive-restore request "$P" --target "$D/restore" --tier Standard --days 7
   ```

   It asks only for the objects that have no restore and none on its way,
   so a second run asks for nothing.
5. **Wait**, up to 12 hours. `status` exits 0 when each object is ready:

   ```bash
   bin/photo-archive-restore status "$P"
   ```

6. **Download.** Each ready object goes to `$D/restore/<key>`, and the tool
   checks its size and its ETag (the MD5, or the MD5 of the part MD5s of a
   multipart upload). A file that is not right is not kept. A second run
   fetches only what is not on the disk yet:

   ```bash
   bin/photo-archive-restore download "$P" --target "$D/restore"
   ```

7. **Dry run.** immich-go reads the zips and says what it would do, and the
   tool writes a first record with the counts of the zips:

   ```bash
   bin/photo-archive-restore import "$P" --target "$D/restore" --api-key-file "$D/immich-key" --dry-run-only
   ```

   The tool refuses an admin's key, and a test user that already holds
   assets. Read the end of the dry run: the counts of files, of JSON files
   matched, and of albums.
8. **Import.** The same command without `--dry-run-only`. It runs the dry
   run again, asks, then imports all the zips of each export in one run,
   and writes the drill record from Immich after it.
9. **Look.** Sign in as the test user. Check the timeline (photos at their
   taken dates, not at today), the albums, a motion photo (it plays), and a
   video.
10. **The record again**, an hour later, when Immich has read the metadata
    of each file:

    ```bash
    bin/photo-archive-restore record "$P" --target "$D/restore" --api-key-file "$D/immich-key"
    ```

11. **The record into the effort README.** Paste
    `$D/restore/drill/drill-<date>.md` into the effort README. It holds
    counts only: no name of a file, an album or a person.
12. **Clean up.** As an admin, delete the test user and its assets
    (**Administration > Users > Delete**, and delete it now, not after the
    grace period). Then `rm -rf "$D"`: the zips, the certificate, the API
    key and the logs. The profile stays in `~/.aws/config`; with no files
    behind it, it gets no session.

**What the import does.** immich-go `upload from-google-photos` with the
flags that keep everything (the tool's `IMMICH_GO_FLAGS`):
`--include-unmatched` (files with no JSON), `--include-trashed`,
`--include-untitled-albums`, `--include-archived`, `--include-partner`,
`--sync-albums`, `--takeout-tag`, `--people-tag`, `--session-tag`,
`--on-errors=continue`, and `--pause-immich-jobs=false` (a test user's key
can not pause the jobs of the server). The API key goes to immich-go in its
environment (`IMMICH_GO_UPLOAD_API_KEY`), never on a command line, and the
tool masks it in each line it prints or logs. The logs of immich-go stay in
`$D/restore/drill/`.

**The drill record.** `drill-<date>.json` and `.md`:

| Field | What |
| --- | --- |
| `prefix`, `exports` | What was restored: the prefix, and the timestamps of its exports |
| `restore` | The tier, the days, the objects and bytes verified, how they were checked, when they were asked and downloaded |
| `zips` | The zips and their bytes; `media_files`, `unique_media`, `motion_videos` and `items` by the rules of the seed Job (so `items` is the count of the done record); `dated_sidecars` and `years`, from the `photoTakenTime` of each JSON file; `album_folders` and `album_media` |
| `immich_before`, `immich_after` | The test user's assets (images, videos), albums and the assets in them, the assets dated before the export, and their years |
| `immich_go` | Its version and flags, and its exit code |
| `checks` | `items_imported` (the items of the zips against the assets the import added), `albums` (each album folder is an album), `dates` (each asset is dated before the export) |
| `verdict` | `pass`, `check` (a difference: the owner looks, and names its kind), or `dry-run` |

A `check` is not a failure by itself. A count by Immich can differ for a
known kind (a motion photo that Immich stores as one asset with a hidden
video, a file Immich refuses, the years of items near midnight on 31
December in another time zone). Name each kind in the effort README.

## A full restore

Only when the libraries are lost at Google. It is the drill, one prefix at a
time, in batches: nothing restores the whole archive at once.

**Choose the tier.** Bulk, unless the time matters: within 48 hours, about
74 USD for both libraries (about 800 GB), most of it the egress of 0.09 USD
for each GB after the first 100 GB of the month. Standard: within 12 hours,
about 14 USD more. `plan` gives the figure of each prefix. The account has a
budget of 50 USD a month: restore one account in one month and the other in
the next, and each month stays under it (at 100 % its service control policy
stops new S3 buckets, not a restore).

**Grow the disk first.** All the zips of one export must be on one disk at
the same time: Takeout can put a photo in one zip and its JSON file in
another, so an import of part of an export loses dates. One account is
about 400 GB of zips, and Immich needs about as much again for its library.
The workstation has not the room, so a full restore runs on the site 2
distro, after its disk grows:

1. Grow the virtual disk of the site 2 distro (1007 GB, 806 GB free on
   2026-11-29), and raise `size` of the Immich library PVC in git, by a pull
   request, for the room of the import.
2. On that host, the same steps as the drill: the certificate into a
   temporary directory of the owner's user, the profile task, the tool, then
   `rm -rf` of the directory.

**Batches by prefix.** For each `takeout/<user key>/<export date>/`, oldest
first: `plan`, `request --tier Bulk --days 14` (the restored copy must last
until its download ends), `status`, `download`, `import` into the real user
of that account (the drill's test user is for drills only: here the
`--allow-existing` flag lets the counts compare by difference), the checks,
then delete those zips before the next batch. The JSON record of each batch
shows what came back.

## At 2am

Nothing in the archive is urgent. Google still holds both libraries, the
locked objects stay locked whatever fails, and each Job takes up again on
its next run. Leave it until the morning, then:

| What fires | What it means | What to do |
| --- | --- | --- |
| The seed has had no success for 3 nights | Site 2 slept, the Drive grant ended, or a session expired | `kubectl -n photo-archive logs` of the last `archive-seed` Job. A grant: a new token (above). A session: the refresher and its certificate |
| An export waits in Drive 7 days after its notice, or Drive at 90 % | Drive fills up, and phone backup can stop | Delete the export after its notice (above) |
| `photo_archive_lock_days_min` under 150 | The extension Job did not run, or failed on a version | Its logs, and a fix by a pull request. The lock still has months left: a run outside the schedule is the owner's decision |
| `photo_archive_keys_outside_prefixes` or `photo_archive_delete_markers` above 0 | A key outside the neutral prefixes, or a delete marker | Read the inventory. A locked object can not go before its lock ends: note it, and let it end |
| A change of the bucket policy or the lock settings (the trail) | A Terraform apply, or someone else | Match it to a merge. If none matches, it is an incident: the owner's account |
| A certificate ends in 30 days | Its role stops then | A new certificate (above) |

## The yearly drill

Phase 6 of the design: each year, the owner runs the drill on one export,
the accounts in turn. Take the newest scheduled export (new items only, a
few GB), not a seed export of about 400 GB. Paste its record into the
effort README, with the date, the prefix and the verdict. Before it, check
the [immich-go releases](https://github.com/simulot/immich-go/releases) for
the version that suits the Immich of site 2, and bump `IMMICH_GO_VERSION` and
`IMMICH_GO_SHA256` in the tool together, from the release's `checksums.txt`.
