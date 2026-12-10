#!/bin/sh
# The archive step: an init container runs it at each start of the agent pod,
# before doctor and the product. The Recreate strategy stopped the old pod,
# so no process holds the state. It makes one archive of the state directory,
# named with the release of the image that starts and the time, reads it back
# against its checksum, and keeps each archive for 14 days. The first archive
# with the name of a release holds the state from before that release. A
# failed step stops the start of the pod.
set -eu

STATE=${ARCHIVE_STATE_DIR:-/home/node/data/state}
DEST=${ARCHIVE_DEST:-/home/node/data/archives/start}
KEEP_DAYS=14

mkdir -p "$DEST"
chmod 0700 "$DEST"

release=$(node /app/openclaw.mjs --version 2>/dev/null | grep -oE '[0-9]{4}\.[0-9]+\.[0-9]+' | head -n 1 || true)
[ -n "$release" ] || release=unknown
name="openclaw-state-$release-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"

# The cache is not state: it comes back on its own.
set -- --exclude=./.cache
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

find "$DEST" -maxdepth 1 -type f \( -name 'openclaw-state-*.tar.gz' -o -name 'openclaw-state-*.tar.gz.sha256' \) -mtime +"$KEEP_DAYS" \
  -printf 'archive-state removed=%f\n' -delete
find "$DEST" -maxdepth 1 -type f -name '*.partial' -delete
