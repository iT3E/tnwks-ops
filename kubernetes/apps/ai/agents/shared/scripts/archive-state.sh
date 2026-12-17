#!/bin/sh
# The archive step: an init container runs it at each start of the agent pod,
# before doctor and the product. The Recreate strategy stopped the old pod,
# so no process holds the state. It makes one archive of the state directory,
# named with the release of the image that starts and the time, and reads it
# back against its checksum. The first archive with the name of a release
# holds the state from before that release. A failed step stops the start of
# the pod.
#
# It keeps a count of archives, not the archives of a number of days: the pod
# can start several times in a day, and each archive is a full copy of the
# state. It keeps
# - the newest ARCHIVE_KEEP_LAST archives (5);
# - the first archive of each of the newest ARCHIVE_KEEP_RELEASES releases
#   (3), the state from before each of these releases;
# - each archive with a pin, a file <archive>.keep next to it. A person or a
#   step that needs one archive for longer writes the pin (the archive from
#   before the port of the databases, effort 0017 phase 4), and removes it
#   when the archive can go.
# It removes each other archive with its checksum.
set -eu

STATE=${ARCHIVE_STATE_DIR:-/home/node/data/state}
DEST=${ARCHIVE_DEST:-/home/node/data/archives/start}
KEEP_LAST=${ARCHIVE_KEEP_LAST:-5}
KEEP_RELEASES=${ARCHIVE_KEEP_RELEASES:-3}

case "$KEEP_LAST" in
  '' | *[!0-9]* | 0*)
    echo "archive-state: ARCHIVE_KEEP_LAST is not a whole number from 1: $KEEP_LAST" >&2
    exit 1
    ;;
esac
case "$KEEP_RELEASES" in
  '' | *[!0-9]*)
    echo "archive-state: ARCHIVE_KEEP_RELEASES is not a whole number: $KEEP_RELEASES" >&2
    exit 1
    ;;
esac

mkdir -p "$DEST"
chmod 0700 "$DEST"

release=$(node /app/openclaw.mjs --version 2>/dev/null | grep -oE '[0-9]{4}\.[0-9]+\.[0-9]+' | head -n 1 || true)
[ -n "$release" ] || release=unknown
name="openclaw-state-$release-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"

# The cache is not state: it comes back on its own.
set -- --exclude=./.cache
# The copies of a database that Doctor keeps before it migrates it
# (<database>.pre-startup-migration-<id>.bak, and on PostgreSQL the directory
# <database>.pre-startup-migration-<id>.postgres.bak) are not new state: each
# holds the database as the archive of the start that made it already holds
# it (this step runs before doctor), and each is as large as its database.
# The daily backup (daily-backup.sh) still holds them.
set -- "$@" --exclude='*.pre-startup-migration-*'
# The copies of the databases that the port of effort 0017 (phase 4) keeps,
# recovery/database-port/<id>, one for each family: the SQLite files from
# before the port. The archive of the start of the port already holds that
# state (this step runs before port; its pin keeps it), and the copies are
# as large as the databases were. The daily backup still holds them.
set -- "$@" --exclude=./recovery/database-port
# The share of an agent (effort 0017) is not state of this claim: its sandbox
# writes it, and it has a backup of its own (its SnapshotPolicy). So the
# archive stays on the file system of the state (the share is an NFS mount
# under it), and skips each name of ARCHIVE_SKIP: the workspace directories
# that are shares, relative to the state directory (workspace-infra for
# infra), also in a container that does not mount the share. The move of an
# agent to its share sets it (phase 3); until then it is empty.
for skip in ${ARCHIVE_SKIP:-}; do
  case "$skip" in
    /* | *..* | .*)
      echo "archive-state: ARCHIVE_SKIP names a path out of the state: $skip" >&2
      exit 1
      ;;
  esac
  set -- "$@" "--exclude=./$skip"
done
tar -czf "$DEST/$name.partial" --one-file-system "$@" -C "$STATE" .
mv "$DEST/$name.partial" "$DEST/$name"
(cd "$DEST" && sha256sum "$name" > "$name.sha256")

# Read it back.
(cd "$DEST" && sha256sum -c "$name.sha256" > /dev/null)
tar -tzf "$DEST/$name" > /dev/null
echo "archive-state result=ok release=$release name=$name bytes=$(wc -c < "$DEST/$name")"

# The retention. Each name is openclaw-state-<release>-<time>.tar.gz, and
# <time> sorts as text.
list=$(find "$DEST" -maxdepth 1 -type f -name 'openclaw-state-*.tar.gz' -printf '%f\n' |
  awk '{ s = $0; sub(/\.tar\.gz$/, "", s); n = split(s, p, "-"); print p[n], p[n - 1], $0 }' |
  LC_ALL=C sort)
keep=$(printf '%s\n' "$list" | awk -v last="$KEEP_LAST" -v releases="$KEEP_RELEASES" '
  NF == 3 {
    n++
    name[n] = $3
    if (!($2 in first)) { first[$2] = n; m++; order[m] = $2 }
  }
  END {
    for (i = n - last + 1; i <= n; i++) if (i >= 1) print name[i]
    for (j = m - releases + 1; j <= m; j++) if (j >= 1) print name[first[order[j]]]
  }')
printf '%s\n' "$list" | while read -r _ _ old; do
  if [ -z "$old" ] || [ -e "$DEST/$old.keep" ] || printf '%s\n' "$keep" | grep -qxF "$old"; then
    continue
  fi
  rm -f "$DEST/$old" "$DEST/$old.sha256"
  echo "archive-state removed=$old"
done
# A checksum with no archive, and a partial archive of a start that stopped.
find "$DEST" -maxdepth 1 -type f -name 'openclaw-state-*.tar.gz.sha256' | while read -r f; do
  if [ ! -e "${f%.sha256}" ]; then
    rm -f "$f"
  fi
done
find "$DEST" -maxdepth 1 -type f -name '*.partial' -delete
