#!/bin/sh
# Step 5 of the move of the finance agent (Design Doc of effort 0007, section
# 4.3.2): the snapshot of the agent database of finance after the rename, with
# `backup sqlite create` and `verify` of the product. It runs in the rename
# pod after its doctor step and before its gateway starts, so no gateway holds
# the state.
#
# The product stages in a directory whose every ancestor only its own user
# or root may change (or is sticky). The root of a local-path volume and a
# disk emptyDir are open to each user and not sticky, so the repository is
# made in /stage, a Memory emptyDir (a tmpfs, mode 1777), and then copied to
# move-snapshot/ at the root of the volume, where the snapshot of step 6 and
# the hand-over read it.
#
# Once: when move-snapshot/ is there (a restart of the pod), it changes
# nothing. It prints counts and names of steps only.
set -u
DATA=${1:-/home/node/data}
STAGE=${2:-/stage}
OUT="$DATA/move-snapshot"
if [ -e "$OUT" ]; then
  echo "move-db-snapshot result=ok state=done-before"
  exit 0
fi
oc() { OPENCLAW_STATE_DIR="$DATA/state" node /app/openclaw.mjs "$@" > /dev/null 2>&1; }
umask 077
rm -rf "$STAGE/move-snapshot" "$STAGE/move-verify"
mkdir -p "$STAGE/move-verify"
if ! oc backup sqlite create --agent finance --repository "$STAGE/move-snapshot"; then
  echo "move-db-snapshot result=failed reason=create"
  exit 1
fi
set -- "$STAGE"/move-snapshot/*/
if [ "$#" -ne 1 ] || [ ! -d "$1" ]; then
  echo "move-db-snapshot result=failed reason=snapshots-$#"
  exit 1
fi
if ! oc backup sqlite verify "${1%/}" --scratch "$STAGE/move-verify"; then
  echo "move-db-snapshot result=failed reason=verify"
  exit 1
fi
if ! cp -a "$STAGE/move-snapshot" "$OUT.part" || ! mv "$OUT.part" "$OUT"; then
  rm -rf "$OUT.part"
  echo "move-db-snapshot result=failed reason=copy"
  exit 1
fi
rm -rf "$STAGE/move-snapshot" "$STAGE/move-verify"
files=$(find "$OUT" -type f | wc -l)
echo "move-db-snapshot result=ok snapshots=1 files=$files"
