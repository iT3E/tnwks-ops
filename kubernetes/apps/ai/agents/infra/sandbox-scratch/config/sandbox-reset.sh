#!/bin/sh
# sandbox-reset, the draft of effort 0017 (task 5.0; it moves to the phase 3
# PR, task 5.3, with its pin test).
#
# It deletes the OpenShell sandbox NAME and creates it again with the name and
# the arguments that OpenClaw v2026.12.1 uses (createArgs in
# extensions/openshell/src/backend.ts). OpenClaw then finds the sandbox with
# sandbox get, its managed roots are not empty, and it does not seed.
#
# Usage: sandbox-reset.sh NAME          delete NAME, then create it again
#        sandbox-reset.sh delete NAME   delete NAME only (cleanup, control)
#   NAME is required and has the form oc-<16 base36>. There is no default
#   name, and the sandbox of infra is refused, in both modes. This is the
#   only delete in the runbook: os.sh refuses delete.
# Environment: OPENSHELL_GATEWAY_ENDPOINT; to create also OPENSHELL_FROM,
#   OPENSHELL_POLICY and OPENSHELL_PROVIDERS (names split by spaces, may be
#   empty).
set -eu

# The sandbox of infra (pod default--oc-1xq4os1q6gv2p7xa).
INFRA_SANDBOX=oc-1xq4os1q6gv2p7xa

die() {
  echo "sandbox-reset: $*" >&2
  exit 2
}
not_found() { printf '%s\n' "$1" | grep -qi 'sandbox not found'; }

mode=reset
if [ "$#" -eq 2 ] && [ "$1" = delete ]; then
  mode=delete
  shift
fi
[ "$#" -eq 1 ] || die "usage: sandbox-reset.sh [delete] NAME (no default name)"
name=$1
[ "$name" != "$INFRA_SANDBOX" ] || die "refused: $name is the sandbox of infra"
printf '%s\n' "$name" | grep -Eqx 'oc-[0-9a-z]{16}' || die "refused: $name is not oc-<16 base36>"

endpoint=${OPENSHELL_GATEWAY_ENDPOINT:?not set}

os() { openshell --gateway-endpoint "$endpoint" "$@"; }

# 1. Delete the old sandbox, then wait for the gateway to drop it (120 s).
if out=$(os sandbox get "$name" --output json 2>&1); then
  echo "sandbox-reset: deleting $name"
  os sandbox delete "$name"
elif not_found "$out"; then
  echo "sandbox-reset: $name does not exist"
else
  die "sandbox get failed: $out"
fi
gone=no
for _ in $(seq 1 60); do
  if out=$(os sandbox get "$name" --output json 2>&1); then
    sleep 2
  else
    gone=yes
    break
  fi
done
[ "$gone" = yes ] || die "$name is still there after 120 s"
not_found "$out" || die "sandbox get failed: $out"
if [ "$mode" = delete ]; then
  echo "sandbox-reset: $name deleted"
  exit 0
fi

from=${OPENSHELL_FROM:?not set}
policy=${OPENSHELL_POLICY:?not set}
providers=${OPENSHELL_PROVIDERS:-}

# 2. The last arguments, chosen as OpenClaw does
# (supportsDetachedSandboxCreation): a CLI whose sandbox create --help has a
# --detach line takes --detach -- sleep infinity, any other -- true.
if os sandbox create --help | grep -Eq '^[[:space:]]*--detach([[:space:]]|$)'; then
  branch=detach
else
  branch=true
fi

# 3. Create it again, with the arguments in the order of OpenClaw.
set -- sandbox create --name "$name" --from "$from" --policy "$policy" --no-auto-providers
for p in $providers; do
  set -- "$@" --provider "$p"
done
if [ "$branch" = detach ]; then
  set -- "$@" --detach -- sleep infinity
else
  set -- "$@" -- true
fi
echo "sandbox-reset: branch $branch: openshell $*"
os "$@"
os sandbox get "$name" --output json
echo "sandbox-reset: $name created again, branch $branch"
