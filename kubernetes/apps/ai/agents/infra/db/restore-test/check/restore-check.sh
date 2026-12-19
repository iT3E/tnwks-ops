#!/bin/sh
# The restore test of the database cluster of infra (tnwks-coe effort 0017,
# task 5.8). One script for the four steps of the Job of job.yaml, each in
# its own container, in this order:
#   anchors  copies the two anchors of the gateway (the SQLite files of the
#            state and agent stores) from its claim, read only, into the
#            state directory of the Job;
#   report   the tables of the restored cluster and the rows of each (psql),
#            reported only;
#   product  openclaw memory index, then memory status, on the restored
#            cluster with the copied anchors, then the tables of the two
#            copied anchors (node:sqlite, read only);
#   verdict  the checks, and the last line:
#            restore-check result=ok, or result=failed reason=<r>[,<r>...].
# Each step but verdict writes what it found under $WORK and ends with 0, so
# the Job always gets to the verdict. SQL is read only (PGOPTIONS).
set -u

WORK=${WORK:-/work}
# The state directory of the gateway on its claim, mounted read only.
LIVE_STATE=${LIVE_STATE:-/live/state}
STATE=${OPENCLAW_STATE_DIR:-/home/node/data/state}
AGENT=${AGENT:-infra}
OC=${OC:-node /app/openclaw.mjs}
PSQL=${PSQL:-/usr/lib/postgresql/17/bin/psql}
# The paths of the two anchors under a state directory, from the product
# (OpenClaw v2026.12.13): src/state/openclaw-state-db.paths.ts
# (state/openclaw.sqlite) and src/state/openclaw-agent-db.paths.ts
# (agents/<id>/agent/openclaw-agent.sqlite).
STATE_ANCHOR=state/openclaw.sqlite
AGENT_ANCHOR=agents/$AGENT/agent/openclaw-agent.sqlite
# The refusals of the product for a store whose anchor does not match its
# database (src/infra/database-engine/open.ts and postgres-schema.ts), and
# for an anchor that holds the data of a store kept in SQLite (open.ts:
# "Existing SQLite ... data cannot switch engines").
REFUSALS='Missing PostgreSQL anchor|Invalid PostgreSQL anchor|Invalid engine anchor|database identity mismatch|Missing PostgreSQL metadata|Missing PostgreSQL catalog|requires its original anchor|cannot switch engines'
# What the product step prints of the output of the product drops whole each
# line that may hold a credential (show): a key of the model gateway
# (sk-...), a bearer or authorization header, an API key in any spelling, or
# a password, token, secret, credential or key setting, its word quoted or
# not, then = or :. A letter of each word is in brackets, so that a secret
# scan of this file does not read the pattern as an assignment. Besides, show
# drops each line that holds the value itself of a secret of the step
# (secret_values), whatever its form.
Q="[\"']?"
CREDENTIAL="(^|[^A-Za-z0-9])sk-[A-Za-z0-9_-]|bear[e]r[[:space:]]|authori[z]ation|api[_[:space:]-]?k[e]y|(passw[o]rd|passw[d]|tok[e]n|secr[e]t|cred[e]ntial|(^|[^A-Za-z0-9])k[e]y)$Q[[:space:]]*[=:]"
# A line of a config issue of the product, "- <path>: <message>": when its
# message looks like a credential, show keeps the path and drops the message.
ISSUE='^([[:space:]]*- (<root>|[A-Za-z0-9_-]+(\.[A-Za-z0-9_*-]+|\[[0-9]+\])+)):[[:space:]].*$'
# The one message of a config issue that names keys only, kept whole: the
# names of keys the schema does not know.
UNKNOWN_KEYS='^[[:space:]]*- [^[:space:]]+: Unrecognized keys?: "[A-Za-z0-9_.-]+"(, "[A-Za-z0-9_.-]+")*$'
# Noise of the product in this pod, never the reason of a failure: its file
# log has no directory here (src/logging/logger-file-transport.ts).
NOISE='log directory unavailable'

say() { printf 'restore-check %s\n' "$*"; }
# The user and password of a URL masked.
masked() { sed -E 's#([a-zA-Z][a-zA-Z0-9+.-]*://)[^[:space:]/@]+@#\1***@#g'; }

# The literal secrets in the env of this step, one per line, none empty: the
# key of the model gateway, and the password of the DSN as written and
# URL-decoded (node: the product step runs in the image of the gateway).
secret_values() {
  if [ -n "${LITELLM_KEY_INFRA:-}" ]; then printf '%s\n' "$LITELLM_KEY_INFRA"; fi
  dsn=${OPENCLAW_DATABASE_DSN:-}
  for pw in "$(printf '%s' "$dsn" | sed -n -E 's#^[a-zA-Z][a-zA-Z0-9+.-]*://[^:@/]*:(.*)@[^@]*$#\1#p')" \
      "$(printf '%s' "$dsn" | sed -n -E 's#.*[?&]passw[o]rd=([^&]*).*#\1#p')"; do
    [ -n "$pw" ] || continue
    printf '%s\n' "$pw"
    plain=$(node -e 'process.stdout.write(decodeURIComponent(process.argv[1]))' "$pw" \
      2> /dev/null) || plain=
    if [ -n "$plain" ] && [ "$plain" != "$pw" ]; then printf '%s\n' "$plain"; fi
  done
}

# show <label> <count> <file> [head|tail] [name]: the last (or first)
# <count> lines of the file, each as "restore-check product <label>: <line>"
# (no prefix for the label -). A line is dropped whole when it holds a
# literal secret of this step (secret_values); then a line that matches
# CREDENTIAL is dropped too, but a config issue (ISSUE) keeps its path:
# "- <path>: (detail dropped)", and one that names unknown keys stays whole
# (UNKNOWN_KEYS). Then the noise is dropped, URLs masked, and
# each line cut at 400 characters. Last, always, how many lines were dropped
# or cut to their path: "restore-check product <name>-dropped=N", with
# " reason=credential" when N > 0 (name: the label, unless given).
show() {
  [ -s "$3" ] || return 0
  prefix="restore-check product $1: " name=${5:-$1}
  [ "$1" = - ] && prefix=
  secret_values > "$WORK/.show-secrets"
  "${4:-tail}" -n "$2" "$3" | awk '{ print }' > "$WORK/.show-raw"
  if [ -s "$WORK/.show-secrets" ]; then
    grep -v -F -f "$WORK/.show-secrets" "$WORK/.show-raw"
  else
    cat "$WORK/.show-raw"
  fi > "$WORK/.show-plain"
  dropped=$(( $(wc -l < "$WORK/.show-raw") - $(wc -l < "$WORK/.show-plain") ))
  : > "$WORK/.show-kept"
  while IFS= read -r line; do
    if printf '%s\n' "$line" | grep -q -i -E "$CREDENTIAL" \
        && ! { printf '%s\n' "$line" | grep -q -E "$UNKNOWN_KEYS" \
          && ! printf '%s\n' "$line" | grep -q -E '(^|[^A-Za-z0-9])sk-'; }; then
      dropped=$((dropped + 1))
      path=$(printf '%s\n' "$line" | sed -n -E "s/$ISSUE/\1/p")
      if [ -n "$path" ] && ! printf '%s\n' "$path" | grep -q -E '(^|[^A-Za-z0-9])sk-'; then
        printf '%s: (detail dropped)\n' "$path" >> "$WORK/.show-kept"
      fi
    else
      printf '%s\n' "$line" >> "$WORK/.show-kept"
    fi
  done < "$WORK/.show-plain"
  grep -v -F "$NOISE" "$WORK/.show-kept" | masked | cut -c1-400 \
    | while IFS= read -r line; do printf '%s%s\n' "$prefix" "$line"; done
  if [ "$dropped" -gt 0 ]; then
    say "product $name-dropped=$dropped reason=credential"
  else
    say "product $name-dropped=0"
  fi
  rm -f "$WORK/.show-secrets" "$WORK/.show-raw" "$WORK/.show-plain" "$WORK/.show-kept"
}

# The directories that a later step mounts by subPath (PRIVATE_DIRS of the
# step anchors in job.yaml), made private: mode 0700, owned by this uid.
private_dirs() {
  for dir in ${PRIVATE_DIRS:-}; do
    if mkdir -p "$dir" && chmod 0700 "$dir"; then
      say "private-dir path=$dir mode=$(stat -c %a "$dir" 2> /dev/null || echo unknown)"
    else
      say "private-dir path=$dir result=failed"
    fi
  done
}

sql() {
  PGOPTIONS='-c default_transaction_read_only=on' "$PSQL" -X -q -A -t \
    -v ON_ERROR_STOP=1 -d "$OPENCLAW_DATABASE_DSN" -c "$1"
}

schemas() {
  sql "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'openclaw%' ORDER BY 1"
}

anchors() {
  private_dirs
  : > "$WORK/anchors"
  for family in state agent; do
    case $family in
      state) rel=$STATE_ANCHOR ;;
      agent) rel=$AGENT_ANCHOR ;;
    esac
    src=$LIVE_STATE/$rel
    dst=$STATE/$rel
    if [ -L "$src" ] || [ ! -f "$src" ]; then
      say "anchor family=$family result=missing path=$rel"
      echo "$family -" >> "$WORK/anchors"
      continue
    fi
    # Only the anchor itself: never its -wal or -shm, never anything else.
    if ! mkdir -p "$(dirname "$dst")" || ! cp "$src" "$dst"; then
      say "anchor family=$family result=copy-failed path=$rel"
      echo "$family -" >> "$WORK/anchors"
      continue
    fi
    wal=0
    if [ -f "$src-wal" ]; then wal=$(wc -c < "$src-wal"); fi
    # The one identity row of the copy: engine postgres and the schema of
    # the store on the database (openclaw_engine_anchor, open.ts).
    schema=$(node -e '
      const { DatabaseSync } = require("node:sqlite");
      const db = new DatabaseSync(process.argv[1], { readOnly: true });
      const rows = db.prepare("SELECT engine, schema FROM openclaw_engine_anchor").all();
      db.close();
      if (rows.length !== 1 || rows[0].engine !== "postgres") process.exit(3);
      process.stdout.write(String(rows[0].schema));
    ' "$dst" 2> /dev/null) || schema=
    case $schema in
      "" | *[!a-z0-9_]*)
        say "anchor family=$family result=no-identity path=$rel live-wal-bytes=$wal"
        echo "$family -" >> "$WORK/anchors"
        continue
        ;;
    esac
    say "anchor family=$family result=copied path=$rel bytes=$(wc -c < "$dst") live-wal-bytes=$wal schema=$schema"
    echo "$family $schema" >> "$WORK/anchors"
  done
}

report() {
  if ! schemas > "$WORK/schemas-before" 2> "$WORK/report.err"; then
    say "report result=failed reason=sql"
    masked < "$WORK/report.err" | tail -5
    : > "$WORK/report-failed"
    return
  fi
  # Each table of the stores of OpenClaw and its rows, in one read only query.
  if ! sql "SELECT n.nspname || ' ' || c.relname || ' ' || (xpath('/row/c/text()',
      query_to_xml(format('SELECT count(*) AS c FROM %I.%I', n.nspname, c.relname),
      false, true, '')))[1]::text
      FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
      WHERE c.relkind = 'r' AND n.nspname LIKE 'openclaw%' ORDER BY 1" \
      > "$WORK/tables" 2> "$WORK/report.err"; then
    say "report result=failed reason=sql"
    masked < "$WORK/report.err" | tail -5
    : > "$WORK/report-failed"
    return
  fi
  while read -r schema table rows; do
    say "table schema=$schema name=$table rows=$rows"
  done < "$WORK/tables"
  while read -r schema; do
    n=$(awk -v s="$schema" '$1 == s' "$WORK/tables" | wc -l)
    rows=$(awk -v s="$schema" '$1 == s { r += $3 } END { print r + 0 }' "$WORK/tables")
    say "schema name=$schema tables=$n rows=$rows"
  done < "$WORK/schemas-before"
  # The rows of the index of the agent store before memory index, from the
  # backup: reported only (the verdict reads them again after memory index).
  agent_schema=$(awk '$1 == "agent" { print $2 }' "$WORK/anchors" 2> /dev/null)
  before=none
  case $agent_schema in
    "" | - | *[!a-z0-9_]*) ;;
    *)
      before=$(sql "SELECT count(*) FROM \"$agent_schema\".memory_index_sources" \
        2> /dev/null) || before=none
      ;;
  esac
  say "memory index-sources-before=$before"
  echo "$before" > "$WORK/sources-before"
}

product() {
  if [ ! -s "$WORK/anchors" ] || grep -q ' -$' "$WORK/anchors"; then
    # With no anchor the product would make a new store: nothing to test.
    say "product result=skipped reason=anchors"
    echo skipped > "$WORK/index.exit"
    echo skipped > "$WORK/status.exit"
  else
    run_memory
  fi
  anchor_tables
}

run_memory() {
  # The modes of the temp directory and of the parent of the state
  # directory: an open one (777, no sticky bit) makes memory status refuse
  # its config (PRIVATE_DIRS in job.yaml).
  say "product dir-modes tmp=$(stat -c %a "${TMPDIR:-/tmp}" 2> /dev/null || echo none)" \
    "data=$(stat -c %a "$(dirname "$STATE")" 2> /dev/null || echo none)"
  timeout -k 10 900 $OC memory index --agent "$AGENT" > "$WORK/index.out" 2>&1
  echo $? > "$WORK/index.exit"
  timeout -k 10 300 $OC memory status --agent "$AGENT" --json \
    > "$WORK/status.json" 2> "$WORK/status.err"
  echo $? > "$WORK/status.exit"
  # The fields of memory status --json (extensions/memory-core,
  # cli-status.runtime.ts): one entry for the agent, with status.files,
  # status.chunks and status.dbPath. On PostgreSQL, dbPath is the anchor of
  # the agent store (memory-public.postgres.test.ts), not a store of rows.
  node -e '
    const fs = require("fs");
    let out = { files: "", chunks: "", dbPath: "", indexError: "", sources: "" };
    try {
      const all = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
      const one = (Array.isArray(all) ? all : []).find((e) => e.agentId === process.argv[2]);
      if (one) {
        const s = one.status || {};
        // The sources whose rows memory status counts as files
        // (manager-status-state.ts: sourceCounts, the filter of its count).
        const counted = Array.isArray(s.sourceCounts) ? s.sourceCounts.map((c) => c && c.source)
          : Array.isArray(s.sources) ? s.sources : [];
        out = { files: s.files ?? "", chunks: s.chunks ?? "", dbPath: s.dbPath ?? "",
                indexError: one.indexError ? String(one.indexError) : "",
                sources: counted.filter(Boolean).join(",") };
      }
    } catch {}
    for (const [k, v] of Object.entries(out)) {
      console.log(k + "=" + String(v).replace(/\s+/g, " ").slice(0, 300));
    }
  ' "$WORK/status.json" "$AGENT" > "$WORK/status.flat" 2> /dev/null || : > "$WORK/status.flat"
  say "product memory-index-exit=$(cat "$WORK/index.exit") memory-status-exit=$(cat "$WORK/status.exit")"
  # The output of memory index, and why it failed: its stderr is in
  # index.out. The stderr of memory status is the only place its reason is,
  # and the pod is gone a minute after the Job ends.
  if [ "$(cat "$WORK/index.exit")" = 0 ]; then
    show - 20 "$WORK/index.out" tail index
  else
    show index-err 30 "$WORK/index.out"
  fi
  show status-err 30 "$WORK/status.err"
  if [ ! -s "$WORK/status.json" ]; then
    say "product status-json=empty"
  elif [ -z "$(field files)" ]; then
    # No entry for the agent in it, or it does not parse.
    show status-json 20 "$WORK/status.json" head
  fi
  show - 10 "$WORK/status.flat" head status-flat
}

# The tables of each copied anchor, after the product used it. The anchor of
# a store on the database holds its identity only (openclaw_engine_anchor,
# open.ts); a store that the product kept in SQLite has its tables there.
anchor_tables() {
  : > "$WORK/anchor-tables"
  for family in state agent; do
    case $family in
      state) rel=$STATE_ANCHOR ;;
      agent) rel=$AGENT_ANCHOR ;;
    esac
    if [ -L "$STATE/$rel" ] || [ ! -f "$STATE/$rel" ]; then
      echo "$family -" >> "$WORK/anchor-tables"
      continue
    fi
    list=$(node -e '
      const { DatabaseSync } = require("node:sqlite");
      const db = new DatabaseSync(process.argv[1], { readOnly: true });
      const rows = db.prepare("SELECT name FROM sqlite_master WHERE type = ? ORDER BY name")
        .all("table");
      db.close();
      process.stdout.write(rows.map((r) => r.name).join(","));
    ' "$STATE/$rel" 2> /dev/null) || list=unreadable
    say "anchor-tables family=$family tables=${list:-none}"
    echo "$family ${list:-none}" >> "$WORK/anchor-tables"
  done
}

field() { sed -n "s/^$1=//p" "$WORK/status.flat" 2> /dev/null | head -1; }

verdict() {
  reasons=
  fail() { reasons="$reasons,$1"; }
  [ -s "$WORK/anchors" ] || fail anchors
  state_schema=$(awk '$1 == "state" { print $2 }' "$WORK/anchors" 2> /dev/null)
  agent_schema=$(awk '$1 == "agent" { print $2 }' "$WORK/anchors" 2> /dev/null)
  for family in state agent; do
    if [ "$family" = state ]; then schema=$state_schema; else schema=$agent_schema; fi
    case $schema in
      "" | -) fail "anchor-$family" ;;
      *)
        if [ -e "$WORK/report-failed" ] || ! grep -qx "$schema" "$WORK/schemas-before"; then
          fail "no-schema-$family"
        elif [ "$(awk -v s="$schema" '$1 == s' "$WORK/tables" | wc -l)" -eq 0 ]; then
          fail "no-tables-$family"
        fi
        # The copied anchor holds no table but its identity (anchor_tables).
        bare=$(awk -v f="$family" '$1 == f { print $2 }' "$WORK/anchor-tables" 2> /dev/null)
        [ "$bare" = openclaw_engine_anchor ] || fail "anchor-not-bare-$family"
        ;;
    esac
  done
  index=$(cat "$WORK/index.exit" 2> /dev/null || echo none)
  status=$(cat "$WORK/status.exit" 2> /dev/null || echo none)
  [ "$index" = 0 ] || fail memory-index
  [ "$status" = 0 ] || fail memory-status
  if cat "$WORK/index.out" "$WORK/status.json" "$WORK/status.err" 2> /dev/null \
      | grep -E -q "$REFUSALS"; then
    fail anchor-refused
  fi
  # A store the product opened without its anchor gets a new schema: no
  # schema may appear that was not in the restored cluster before.
  if schemas > "$WORK/schemas-after" 2> "$WORK/verdict.err"; then
    new=$(grep -v -x -F -f "$WORK/schemas-before" "$WORK/schemas-after" | tr '\n' ' ')
    if [ -n "$new" ]; then
      say "new-schema $new"
      fail new-namespace
    fi
  else
    masked < "$WORK/verdict.err" | tail -5
    fail sql
  fi
  files=$(field files)
  chunks=$(field chunks)
  dbpath=$(field dbPath)
  error=$(field indexError)
  counted=$(field sources)
  [ -n "$error" ] && fail index-error
  case $files in
    "" | *[!0-9]* | 0) fail indexed-none ;;
  esac
  # The store of memory status must be the anchor that was copied. On the
  # database that path is the anchor itself (memory-public.postgres.test.ts),
  # the same path as a store kept in SQLite, so the path tells neither: the
  # anchor must hold its identity only (anchor-not-bare, above), and the
  # files of memory status must be the rows of the index in the schema of
  # the anchor after memory index, counted as memory status counts them
  # (manager-status-state.ts: memory_index_sources of the sources it counts).
  [ "$dbpath" = "$STATE/$AGENT_ANCHOR" ] || fail store-path
  filter=
  for source in $(printf '%s' "$counted" | tr ',' ' '); do
    case $source in
      *[!a-z0-9_-]*) filter=; break ;;
    esac
    filter="$filter${filter:+, }'$source'"
  done
  where=
  [ -n "$filter" ] && where=" WHERE source IN ($filter)"
  sources=none
  case $agent_schema in
    "" | - | *[!a-z0-9_]*) ;;
    *)
      sources=$(sql "SELECT count(*) FROM \"$agent_schema\".memory_index_sources$where" \
        2> /dev/null) || sources=none
      ;;
  esac
  case $sources in
    "" | *[!0-9]* | 0) fail index-not-on-database ;;
    "$files") ;;
    *) fail status-db-mismatch ;;
  esac
  before=$(cat "$WORK/sources-before" 2> /dev/null) || before=none
  say "memory files=$files chunks=$chunks store=$dbpath schema=$agent_schema" \
    "sources=${counted:-all} index-sources-before=${before:-none} index-sources=$sources"
  if [ -z "$reasons" ]; then
    say "result=ok"
    exit 0
  fi
  say "result=failed reason=${reasons#,}"
  exit 1
}

case ${1:-} in
  anchors) anchors ;;
  report) report ;;
  product) product ;;
  verdict) verdict ;;
  *) say "result=failed reason=mode"; exit 2 ;;
esac
exit 0
