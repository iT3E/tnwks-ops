#!/bin/sh
# Step 8 of the move of the finance agent (Design Doc of effort 0007, section
# 4.3.2): the hand-over of the renamed finance state into the household
# state. The household agent is at zero replicas (step 7), and its state was
# saved and tested after the stop.
#
#   handover.sh <household data dir> <scratch claim> <answer shape file>
#
# It builds the new parts in move-new-<time>/ of the household volume first:
# - the agent database of finance, from the one database snapshot of step 5
#   in the scratch claim (move-snapshot/<id>/), with `backup sqlite verify`
#   and `backup sqlite restore` of the product;
# - the workspace of finance, a copy of state/workspace of the scratch claim,
#   with the answer shape of the household (the answer shape file) at the end
#   of its AGENTS.md, once;
# - the old seed of the vault (vault/ of the scratch claim), when it is there.
# Only when all are built does it move the parts of the test entry finance
# aside, to move-aside-<time>/ outside the state, and the new parts in, with
# renames. A failure before the renames removes move-new-<time>/, so the
# volume is as it was.
#
# One line, with no name below the top level and no content:
# `handover result=ok workspace-files=<n> vault-notes=<n|none> aside=<dir>`
# or `handover result=failed reason=<kind>`.
set -eu
umask 077
DATA=${1:-/home/node/data}
MOVE=${2:-/move}
SHAPE=${3:-/handover/finance-answer-shape.md}
reason=start
work=""
trap 'rc=$?; if [ "$rc" -ne 0 ]; then if [ -n "$work" ]; then rm -rf "$work"; fi; echo "handover result=failed reason=$reason"; fi' EXIT
oc() { OPENCLAW_STATE_DIR=/tmp/handover-cli node /app/openclaw.mjs "$@" > /dev/null 2>&1; }
mkdir -p /tmp/handover-cli /tmp/handover-verify
chmod 0700 /tmp/handover-cli /tmp/handover-verify

reason=no-household-state
test -d "$DATA/state"
reason=done-before
if ls -d "$DATA"/move-aside-* > /dev/null 2>&1; then exit 1; fi
reason=no-workspace
test -d "$MOVE/state/workspace"
reason=snapshots
n=$(find "$MOVE/move-snapshot" -mindepth 2 -maxdepth 2 -name manifest.json | wc -l)
test "$n" -eq 1
snap=$(dirname "$(find "$MOVE/move-snapshot" -mindepth 2 -maxdepth 2 -name manifest.json)")
reason=snapshot-agent
grep -qE '"agentId"[[:space:]]*:[[:space:]]*"finance"' "$snap/manifest.json"
reason=no-shape
grep -q 'household-answer-shape: start' "$SHAPE"

stamp=$(date -u +%Y%m%dT%H%M%SZ)
work="$DATA/move-new-$stamp"
mkdir -m 0700 "$work" "$work/agent-finance" "$work/agent-finance/agent"
reason=verify
oc backup sqlite verify "$snap" --scratch /tmp/handover-verify
reason=restore
oc backup sqlite restore "$snap" --target "$work/agent-finance/agent/openclaw-agent.sqlite"
reason=workspace
cp -a "$MOVE/state/workspace" "$work/workspace-finance"
chmod 0700 "$work/workspace-finance"
if ! grep -q 'household-answer-shape: start' "$work/workspace-finance/AGENTS.md" 2> /dev/null; then
  if [ -s "$work/workspace-finance/AGENTS.md" ]; then printf '\n' >> "$work/workspace-finance/AGENTS.md"; fi
  cat "$SHAPE" >> "$work/workspace-finance/AGENTS.md"
fi
notes=none
if [ -d "$MOVE/vault" ]; then
  reason=vault
  cp -a "$MOVE/vault" "$work/vault-finance"
  notes=$(find "$work/vault-finance" -type f -name '*.md' | wc -l)
fi
files=$(find "$work/workspace-finance" -type f | wc -l)

# The renames: the test entry aside, the new parts in.
reason=rename
aside="$DATA/move-aside-$stamp"
mkdir -m 0700 "$aside"
if [ -d "$DATA/state/agents/finance" ]; then mv "$DATA/state/agents/finance" "$aside/agent-finance"; fi
if [ -d "$DATA/state/workspace-finance" ]; then mv "$DATA/state/workspace-finance" "$aside/workspace-finance"; fi
if [ -d "$DATA/vault-finance" ]; then mv "$DATA/vault-finance" "$aside/vault-finance"; fi
mkdir -p "$DATA/state/agents"
mv "$work/agent-finance" "$DATA/state/agents/finance"
mv "$work/workspace-finance" "$DATA/state/workspace-finance"
if [ -d "$work/vault-finance" ]; then mv "$work/vault-finance" "$DATA/vault-finance"; fi
rmdir "$work"
work=""
echo "handover result=ok workspace-files=$files vault-notes=$notes aside=move-aside-$stamp"
