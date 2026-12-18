#!/bin/sh
# The backup container of the agent pod. Once a day (UTC) it:
#
# 1. runs the backup command of the product with its check, and writes the
#    archive to the archive directory, which is outside the workspace, so no
#    sandbox gets it. It keeps the last 2: the nightly Kopia snapshot of
#    the state volume (app/backup.yaml, S3) holds the older days, and two
#    days on the volume still give each archive a snapshot when one night
#    is missed.
# 2. checks the instruction files of the workspace: it makes a SHA-256 of
#    AGENTS.md, SOUL.md, USER.md, IDENTITY.md and each file under skills/,
#    compares the list with the list of the day before (in the archive
#    directory), and logs each file that is new, changed or gone. An alert
#    reads these lines, and one more fires when no `instruction-check
#    result=` line came in 26 hours.
#
# The backup command must see the gateway process, so the pod shares one
# PID namespace (app/deployment.yaml). A failed backup ends the container,
# so the restart shows on the pod.
#
# The workspace becomes a share that the sandbox writes (effort 0017, Design
# Doc section 4.1.4). So the check hashes only regular files that are not
# links, each with a time limit (HASH_TIMEOUT seconds): a link, a FIFO or a
# large file there can not take the hash out of the workspace or stop the
# loop. A file that it can not hash in time is left out of the list, so it
# shows as gone, and a line `instruction-check skipped=<file>` says why.
set -eu

ARCHIVES=/home/node/data/archives
DAILY="$ARCHIVES/daily"
LISTS="$ARCHIVES/instruction-files"
# The workspaces whose instruction files the check hashes: the workspace of
# each agent of the gateway, split by spaces. The deployment sets it, and a
# test checks it against the agents of the product config. No default: a
# missing or wrong path fails the check loudly instead of hashing nothing.
WORKSPACES=${INSTRUCTION_WORKSPACES:-}
KEEP=2
HASH_TIMEOUT=${HASH_TIMEOUT:-60}
# The backup of the day includes the workspace of each agent by default
# (OpenClaw v2026.12.1, docs/cli/backup.md). A workspace that is a share has a
# backup of its own (its SnapshotPolicy, effort 0017), so BACKUP_NO_WORKSPACE=1
# passes --no-include-workspace. The flag drops the workspaces of every agent
# of the gateway, not of one agent: a gateway sets it only when all of its
# workspaces are shares (infra at phase 3, household at phase 7). Empty, the
# default, keeps them.
BACKUP_NO_WORKSPACE=${BACKUP_NO_WORKSPACE:-}
case "$BACKUP_NO_WORKSPACE" in
  "" | 1) ;;
  *)
    echo "daily-backup: BACKUP_NO_WORKSPACE is 1 or empty, not: $BACKUP_NO_WORKSPACE" >&2
    exit 2
    ;;
esac


instruction_list() (
  # One line for each file: "<sha256>  <workspace>/<path in it>", sorted, the
  # workspace by the name of its directory. With no workspace, or one that
  # is not a directory, it logs a line `instruction-check missing=<path>`
  # and fails: the check then logs no result, so AgentInstructionCheckStale
  # fires.
  if [ -z "$WORKSPACES" ]; then
    echo "instruction-check missing=INSTRUCTION_WORKSPACES" >&2
    exit 3
  fi
  for ws in $WORKSPACES; do
    if [ ! -d "$ws" ]; then
      echo "instruction-check missing=$ws" >&2
      exit 3
    fi
  done
  for ws in $WORKSPACES; do
    name=${ws%/}
    name=${name##*/}
    cd "$ws"
    {
      for f in AGENTS.md SOUL.md USER.md IDENTITY.md; do
        if [ -f "$f" ] && [ ! -L "$f" ]; then printf '%s\n' "$f"; fi
      done
      if [ -d skills ] && [ ! -L skills ]; then timeout "$HASH_TIMEOUT" find skills -type f; fi
    } | LC_ALL=C sort | while IFS= read -r f; do
      # Again at the hash: the file can change after the list.
      if [ -f "$f" ] && [ ! -L "$f" ]; then
        if h=$(timeout "$HASH_TIMEOUT" sha256sum -- "$f"); then
          printf '%s  %s/%s\n' "${h%% *}" "$name" "$f"
        else
          echo "instruction-check skipped=$name/$f" >&2
        fi
      fi
    done
  done
)

instruction_check() {
  today="$1"
  new="$LISTS/$today.sha256"
  if ! instruction_list > "$new.partial"; then
    rm -f "$new.partial"
    return 0
  fi
  mv "$new.partial" "$new"
  count=$(wc -l < "$new")
  # The newest list before today's (a glob expands in sorted order).
  prev=""
  for f in "$LISTS"/????-??-??.sha256; do
    if [ -f "$f" ] && [ "${f##*/}" != "$today.sha256" ]; then prev=${f##*/}; fi
  done
  if [ -z "$prev" ]; then
    echo "instruction-check result=first files=$count"
  else
    # "<change> <file>" for each file that is new, changed or gone. A
    # sha256sum line is 64 hex digits, two spaces, then the file name.
    diff=$(awk '
      FNR == NR { old[substr($0, 67)] = $1; next }
      { cur[substr($0, 67)] = $1 }
      END {
        for (f in old) if (!(f in cur)) print "gone", f
        for (f in cur) if (!(f in old)) print "new", f; else if (old[f] != cur[f]) print "changed", f
      }' "$LISTS/$prev" "$new" | LC_ALL=C sort -k 2)
    changes=0
    if [ -n "$diff" ]; then
      changes=$(printf '%s\n' "$diff" | wc -l)
      printf '%s\n' "$diff" | while read -r change f; do
        echo "instruction-check file=$f change=$change"
      done
    fi
    echo "instruction-check result=ok files=$count changed=$changes since=${prev%.sha256}"
  fi
  # Keep the lists of the last 30 days.
  find "$LISTS" -maxdepth 1 -type f -name '*.sha256' -mtime +30 -delete
}

backup_create() {
  if [ "$BACKUP_NO_WORKSPACE" = 1 ]; then
    set -- "$@" --no-include-workspace
  fi
  node /app/openclaw.mjs backup create --verify --output "$@"
}

gateway_ready() {
  node -e "require('http').get('http://127.0.0.1:18789/readyz', r => process.exit(r.statusCode < 400 ? 0 : 1)).on('error', () => process.exit(1))"
}

# The test of the list runs only the list
# (observability/tests/test_agent_gateway_invariants.py).
if [ "${1:-}" = "--instruction-list" ]; then
  instruction_list
  exit 0
fi

# The test of the backup flags runs only the backup command, into the file of
# its argument.
if [ "${1:-}" = "--backup-create" ]; then
  backup_create "$2"
  exit 0
fi

mkdir -p "$DAILY" "$LISTS"
chmod 0700 "$DAILY" "$LISTS"

while true; do
  today=$(date -u +%Y-%m-%d)
  out="$DAILY/openclaw-backup-$today.tar.gz"
  if [ ! -f "$out" ]; then
    # The backup command reads the state while the gateway owns it, so it runs
    # once the gateway in the agent container is ready (same pod, same
    # loopback, same PID namespace).
    until gateway_ready; do
      sleep 10
    done
    if ! backup_create "$out"; then
      echo "daily-backup result=failed day=$today"
      rm -f "$out"
      exit 1
    fi
    echo "daily-backup result=ok day=$today bytes=$(wc -c < "$out")"
    # Keep the last KEEP (a glob expands in sorted order, oldest first).
    set -- "$DAILY"/openclaw-backup-????-??-??.tar.gz
    while [ "$#" -gt "$KEEP" ]; do
      rm -f "$1"
      echo "daily-backup removed=${1##*/}"
      shift
    done
    instruction_check "$today"
  fi
  sleep 3600
done
