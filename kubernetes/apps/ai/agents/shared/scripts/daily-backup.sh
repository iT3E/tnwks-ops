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
# 3. on a gateway that sets PORTED (infra, effort 0017), checks that the
#    archive holds the anchor of each store of the database, and keeps the
#    marks of the port beside it (below).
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

# The archive directory on the state volume (BACKUP_ARCHIVES only for the
# tests of this script).
ARCHIVES=${BACKUP_ARCHIVES:-/home/node/data/archives}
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
# The database of the gateway (effort 0017, finding a of task 5.8). On
# PostgreSQL the state keeps one small SQLite file for each store, its anchor:
# state/openclaw.sqlite and agents/<agent>/agent/openclaw-agent.sqlite, each
# naming the schema of its store. A database that comes back from its own
# backup opens only with them. The backup command puts each anchor in the
# archive at its own path, with the export of its store next to it
# (<store>.postgres/; OpenClaw 2026.12.14, src/infra/backup-sqlite-snapshot.ts).
# The two marks of the port, PORTED and PROGRESS (database-port.sh), sit
# beside the state, outside the archive. A gateway that sets PORTED gets,
# after each archive and before its line result=ok:
# - the check (anchor_check): the store of the state and the store of each
#   agent of BACKUP_AGENTS (the agents of the config, split by spaces; the
#   backup command archives the stores of the agents of the config, OpenClaw
#   2026.12.14 src/commands/backup-shared.ts:574) are in the archive, and with
#   the mark PORTED there each is an anchor of PostgreSQL with a schema. One
#   line for each store. Another agent store on the volume that is not in the
#   archive (an agent that left the config) logs result=leftover, and one of
#   another agent in the archive logs extra=yes; neither fails the check.
# - the marks that exist, copied into openclaw-backup-<day>.marks.tar beside
#   the archive, and removed with it.
# A failed check or copy fails the day (exit 1: the container starts again
# once, and AgentDailyArchiveFailed fires), but keeps the archive as
# openclaw-backup-<day>.unchecked.tar.gz. The start that follows finds it and
# does not make the backup of that day again: its export of the database is
# as large as the database, and a check that fails each time would make it
# at each start. The next day runs again. The last KEEP unchecked archives
# stay, apart from the last KEEP checked ones.
# Empty, the default, does neither.
PORTED=${PORTED:-}
PROGRESS=${PROGRESS:-}
STATE_DIR=${OPENCLAW_STATE_DIR:-}
STATE_DIR=${STATE_DIR%/}
AGENTS_LIST=${BACKUP_AGENTS:-}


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

# store_entries ARCHIVE OUT: the stores of the state in the archive, one line
# each, "<path in the state> <name in the archive>". The archive names a file
# <root>/payload/posix/<its absolute path>
# (src/infra/backup-archive-path-policy.ts).
store_entries() {
  tar -tzf "$1" > "$2.all" || return 1
  awk -v p="/payload/posix$STATE_DIR/" '
    { i = index($0, p); if (i == 0) next; rel = substr($0, i + length(p)) }
    rel == "state/openclaw.sqlite" || rel ~ /^agents\/[^\/]+\/agent\/openclaw-agent\.sqlite$/ { print rel, $0 }
  ' "$2.all" > "$2" || return 1
  rm -f "$2.all"
}

# store_extract ARCHIVE ENTRIES DIR: the stores of ENTRIES out of the archive,
# each to DIR/<its path in the state>.
store_extract() {
  cut -d ' ' -f 2- "$2" > "$3/.names" || return 1
  mkdir "$3/.x" || return 1
  tar -xzf "$1" -C "$3/.x" -T "$3/.names" || return 1
  while read -r rel entry; do
    mkdir -p "$3/${rel%/*}" || return 1
    mv "$3/.x/$entry" "$3/$rel" || return 1
  done < "$2"
  rm -rf "$3/.x" "$3/.names"
}

# The engine of a store file: "engine=postgres schema=<schema>" for an anchor
# (the table openclaw_engine_anchor, src/infra/database-engine/
# port-command.worker.ts), "engine=sqlite" for a store with tables of its own.
# store_engine FILE DIR reads a copy in DIR, so SQLite puts no side file next
# to FILE.
ANCHOR_JS='
const { DatabaseSync } = require("node:sqlite");
let line = "engine=unreadable";
try {
  const db = new DatabaseSync(process.argv[1]);
  const table = db
    .prepare("SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?")
    .get("table", "openclaw_engine_anchor");
  if (!table) {
    line = "engine=sqlite";
  } else {
    const rows = db.prepare("SELECT engine, schema FROM openclaw_engine_anchor").all();
    line = rows.length === 1
      ? `engine=${rows[0].engine} schema=${rows[0].schema}`
      : `engine=unknown rows=${rows.length}`;
  }
  db.close();
} catch {}
console.log(line);
'
store_engine() {
  rm -f "$2"/probe.sqlite*
  if cp "$1" "$2/probe.sqlite"; then
    node -e "$ANCHOR_JS" "$2/probe.sqlite" 2> /dev/null || echo "engine=unreadable"
  else
    echo "engine=unreadable"
  fi
  rm -f "$2"/probe.sqlite*
}

# anchor_check ARCHIVE: the check of PORTED above. Its last line is
# "daily-backup anchors result=ok stores=<n> ported=<yes|no>" or
# "daily-backup anchors result=failed reason=<reason>[,<reason>...]".
anchor_check() (
  if [ -z "$STATE_DIR" ]; then
    echo "daily-backup anchors result=failed reason=no-state-dir"
    exit 1
  fi
  if [ -z "$AGENTS_LIST" ]; then
    echo "daily-backup anchors result=failed reason=no-agents"
    exit 1
  fi
  for a in $AGENTS_LIST; do
    case "$a" in
      *[!A-Za-z0-9_-]*)
        echo "daily-backup anchors result=failed reason=bad-agent"
        exit 1
        ;;
    esac
  done
  x=$(mktemp -d)
  trap 'rm -rf "$x"' EXIT
  ported=no
  if [ -e "$PORTED" ]; then ported=yes; fi
  if ! store_entries "$1" "$x/entries"; then
    echo "daily-backup anchors result=failed reason=list"
    exit 1
  fi
  # The stores that the check needs: the state, and the store of each agent
  # of the config.
  printf '%s\n' state/openclaw.sqlite > "$x/required"
  for a in $AGENTS_LIST; do
    printf 'agents/%s/agent/openclaw-agent.sqlite\n' "$a" >> "$x/required"
  done
  bad=
  n=0
  while read -r rel; do
    if awk -v r="$rel" '$1 == r { found = 1 } END { exit !found }' "$x/entries"; then
      n=$((n + 1))
    elif [ "$ported" = yes ] || [ -f "$STATE_DIR/$rel" ]; then
      echo "daily-backup anchor=$rel result=missing"
      bad="${bad:+$bad,}missing-$rel"
    fi
  done < "$x/required"
  # An agent store on the volume that the check does not need and that is not
  # in the archive: the product archives only the agents of the config.
  for f in "$STATE_DIR"/agents/*/agent/openclaw-agent.sqlite; do
    if [ ! -f "$f" ] || [ -L "$f" ]; then continue; fi
    rel=${f#"$STATE_DIR"/}
    if grep -qxF -- "$rel" "$x/required"; then continue; fi
    if ! awk -v r="$rel" '$1 == r { found = 1 } END { exit !found }' "$x/entries"; then
      echo "daily-backup anchor=$rel result=leftover"
    fi
  done
  if [ "$ported" = yes ]; then
    if [ "$n" -eq 0 ]; then bad="${bad:+$bad,}no-store"; fi
    mkdir "$x/s"
    if ! store_extract "$1" "$x/entries" "$x/s"; then
      echo "daily-backup anchors result=failed reason=extract"
      exit 1
    fi
    while read -r rel _; do
      engine=$(store_engine "$x/s/$rel" "$x")
      if grep -qxF -- "$rel" "$x/required"; then
        echo "daily-backup anchor=$rel bytes=$(wc -c < "$x/s/$rel") $engine"
        case "$engine" in
          "engine=postgres schema="?*) ;;
          *) bad="${bad:+$bad,}not-postgres-$rel" ;;
        esac
      else
        echo "daily-backup anchor=$rel bytes=$(wc -c < "$x/s/$rel") $engine extra=yes"
      fi
    done < "$x/entries"
  else
    while read -r rel _; do
      extra=
      if ! grep -qxF -- "$rel" "$x/required"; then extra=" extra=yes"; fi
      echo "daily-backup anchor=$rel in-archive=yes$extra"
    done < "$x/entries"
  fi
  if [ -n "$bad" ]; then
    echo "daily-backup anchors result=failed reason=$bad"
    exit 1
  fi
  echo "daily-backup anchors result=ok stores=$n ported=$ported"
)

# marks_copy OUT: the marks of the port that exist (PORTED, PROGRESS), by
# their names, in the tar OUT.
marks_copy() (
  x=$(mktemp -d)
  trap 'rm -rf "$x"' EXIT
  names=
  for m in "$PORTED" "$PROGRESS"; do
    if [ -n "$m" ] && [ -f "$m" ] && [ ! -L "$m" ]; then
      cp -p "$m" "$x/" || exit 1
      names="$names ${m##*/}"
    fi
  done
  if [ -z "$names" ]; then
    echo "daily-backup marks=none"
    exit 0
  fi
  # shellcheck disable=SC2086 # the names of the marks, with no space in them
  (cd "$x" && tar -cf "$1.partial" $names) || exit 1
  mv "$1.partial" "$1" || exit 1
  # shellcheck disable=SC2086
  echo "daily-backup marks=$(echo $names | tr ' ' ',') file=${1##*/}"
)

# anchor_restore ARCHIVE DIR: the restore step of the runbook. The stores of
# the state in the archive (on PostgreSQL, its anchors) to DIR/<path in the
# state>, and the marks of its .marks.tar to DIR/marks, with a line for each.
# DIR must be new. It never writes the state.
anchor_restore() (
  if [ -z "$STATE_DIR" ]; then
    echo "anchor-restore result=failed reason=no-state-dir"
    exit 1
  fi
  if ! mkdir -m 0700 "$2"; then
    echo "anchor-restore result=failed reason=target"
    exit 1
  fi
  if ! store_entries "$1" "$2/.entries" || [ ! -s "$2/.entries" ]; then
    echo "anchor-restore result=failed reason=no-store"
    exit 1
  fi
  if ! store_extract "$1" "$2/.entries" "$2"; then
    echo "anchor-restore result=failed reason=extract"
    exit 1
  fi
  mkdir "$2/.probe"
  while read -r rel _; do
    echo "anchor-restore anchor=$rel bytes=$(wc -c < "$2/$rel") $(store_engine "$2/$rel" "$2/.probe")"
  done < "$2/.entries"
  rm -rf "$2/.probe" "$2/.entries"
  m=${1%.tar.gz}.marks.tar
  if [ -f "$m" ]; then
    if ! mkdir -m 0700 "$2/marks" || ! tar -xf "$m" -C "$2/marks"; then
      echo "anchor-restore result=failed reason=marks"
      exit 1
    fi
    echo "anchor-restore marks=$(cd "$2/marks" && ls -A | tr '\n' ',' | sed 's/,$//')"
  else
    echo "anchor-restore marks=none"
  fi
  echo "anchor-restore result=ok dir=$2"
)

# prune SUFFIX: the last KEEP of DAILY/openclaw-backup-<day>SUFFIX stay (a
# glob expands in sorted order, oldest first), each with its marks.
prune() {
  set -- "$DAILY"/openclaw-backup-????-??-??"$1"
  while [ "$#" -gt "$KEEP" ]; do
    rm -f "$1" "${1%.tar.gz}.marks.tar"
    echo "daily-backup removed=${1##*/}"
    shift
  done
}

# backup_day DAY: the backup of the day, its check and the marks, then the
# list of the instruction files. It returns 1 when the backup fails (the
# archive removed) or when the check or the copy of the marks fails (the
# archive kept as openclaw-backup-<day>.unchecked.tar.gz).
backup_day() {
  today=$1
  out="$DAILY/openclaw-backup-$today.tar.gz"
  marks="${out%.tar.gz}.marks.tar"
  unchecked="${out%.tar.gz}.unchecked.tar.gz"
  if ! backup_create "$out"; then
    echo "daily-backup result=failed day=$today"
    rm -f "$out"
    return 1
  fi
  reason=
  if [ -n "$PORTED" ]; then
    if ! anchor_check "$out"; then
      reason=anchors
    elif ! marks_copy "$marks"; then
      reason=marks
      rm -f "$marks" "$marks.partial"
    fi
  fi
  if [ -n "$reason" ]; then
    if mv "$out" "$unchecked"; then
      kept=${unchecked##*/}
    else
      rm -f "$out"
      kept=none
    fi
    echo "daily-backup result=failed day=$today reason=$reason kept=$kept"
    prune .unchecked.tar.gz
    instruction_check "$today"
    return 1
  fi
  echo "daily-backup result=ok day=$today bytes=$(wc -c < "$out")"
  prune .tar.gz
  instruction_check "$today"
}

# day_pending DAY: true when DAY has no archive yet, checked or unchecked, so
# a failed check does not make the backup of the day again at the next start
# (a line the first time it skips).
noted=
day_pending() {
  if [ -f "$DAILY/openclaw-backup-$1.tar.gz" ]; then return 1; fi
  if [ -f "$DAILY/openclaw-backup-$1.unchecked.tar.gz" ]; then
    if [ "$noted" != "$1" ]; then
      echo "daily-backup result=skipped day=$1 reason=unchecked file=openclaw-backup-$1.unchecked.tar.gz"
      noted=$1
    fi
    return 1
  fi
  return 0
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

# The tests of the anchors, and the restore step of the runbook, run one
# function each (observability/tests/test_agent_backup_anchors.py).
if [ "${1:-}" = "--anchor-check" ]; then
  anchor_check "$2"
  exit 0
fi
if [ "${1:-}" = "--anchor-restore" ]; then
  anchor_restore "$2" "$3"
  exit 0
fi
if [ "${1:-}" = "--anchor-engine" ]; then
  x=$(mktemp -d)
  store_engine "$2" "$x"
  rm -rf "$x"
  exit 0
fi

mkdir -p "$DAILY" "$LISTS"
chmod 0700 "$DAILY" "$LISTS"

# One day of the loop below, without the wait on the gateway: the tests, and
# the lab of phase 4 on the ported database (test_infra_native_browser.py).
if [ "${1:-}" = "--backup-day" ]; then
  day=$(date -u +%Y-%m-%d)
  if day_pending "$day"; then
    backup_day "$day" || exit 1
  fi
  exit 0
fi

while true; do
  today=$(date -u +%Y-%m-%d)
  if day_pending "$today"; then
    # The backup command reads the state while the gateway owns it, so it runs
    # once the gateway in the agent container is ready (same pod, same
    # loopback, same PID namespace).
    until gateway_ready; do
      sleep 10
    done
    backup_day "$today" || exit 1
  fi
  sleep 3600
done
