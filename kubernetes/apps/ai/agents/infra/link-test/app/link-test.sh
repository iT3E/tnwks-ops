#!/bin/sh
# link-test: exit check 2 of tnwks-ops PR 3043 (effort 0017) on the share of
# infra, as one Job, because the agent has no exec in the cluster. It makes
# the link DREAMS.md on the share and runs the link check, which must report
# status=link path=DREAMS.md and end with exit 1. It removes the link and runs
# the check again, which must report status=ok and end with exit 0. It writes
# nothing else, and it refuses to start unless the share is empty, so it can
# not change a file of infra.
# Each step logs "link-test step=<n> result=<ok|fail> ...". The last line is
# "link-test result=PASS" or "link-test result=FAIL".
set -u
SHARE=${LINK_TEST_SHARE:-/share}
CHECK=${LINK_TEST_CHECK:-/scripts/workspace-link-check.sh}
LINK=$SHARE/DREAMS.md
MADE=no
FAILED=no

log() { echo "link-test $*"; }
step() {
  if [ "$2" = ok ]; then
    log "step=$1 result=ok $3"
  else
    log "step=$1 result=fail $3"
    FAILED=yes
  fi
}
cleanup() {
  if [ "$MADE" = yes ] && [ -L "$LINK" ]; then
    rm -f "$LINK" && log "cleanup removed DREAMS.md"
  fi
}
trap cleanup EXIT
trap 'exit 1' TERM INT

if [ ! -d "$SHARE" ] || [ -L "$SHARE" ]; then
  step 0 fail reason=no-share
  log result=FAIL
  exit 2
fi
n=$(ls -A "$SHARE" | wc -l)
if [ "$n" -ne 0 ]; then
  step 0 fail "reason=share-not-empty entries=$n"
  log result=FAIL
  exit 3
fi
step 0 ok share=empty

ln -s /nonexistent/link-test-0017 "$LINK" || { step 1 fail reason=ln; log result=FAIL; exit 1; }
MADE=yes
step 1 ok "DREAMS.md -> /nonexistent/link-test-0017"

out=$(LINK_CHECK_SHARE="$SHARE" LINK_CHECK_NAME=infra sh "$CHECK" 2>&1)
rc=$?
printf '%s\n' "$out"
if [ "$rc" -eq 1 ] && printf '%s\n' "$out" | grep -qx 'workspace-link-check share=infra status=link path=DREAMS.md'; then
  step 2 ok "rc=1 status=link path=DREAMS.md"
else
  step 2 fail "rc=$rc"
fi

[ -L "$LINK" ] && rm -f "$LINK"
MADE=no
if [ -e "$LINK" ] || [ -L "$LINK" ]; then
  step 3 fail "DREAMS.md is still there"
else
  step 3 ok "removed DREAMS.md"
fi

out=$(LINK_CHECK_SHARE="$SHARE" LINK_CHECK_NAME=infra sh "$CHECK" 2>&1)
rc=$?
printf '%s\n' "$out"
if [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -qx 'workspace-link-check share=infra status=ok'; then
  step 4 ok "rc=0 status=ok"
else
  step 4 fail "rc=$rc"
fi

n=$(ls -A "$SHARE" | wc -l)
if [ "$n" -eq 0 ]; then step 5 ok share=empty; else step 5 fail "entries=$n"; fi
if [ "$FAILED" = no ]; then
  log result=PASS
  exit 0
fi
log result=FAIL
exit 1
