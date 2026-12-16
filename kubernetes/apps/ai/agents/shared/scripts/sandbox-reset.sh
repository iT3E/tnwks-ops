#!/bin/sh
# sandbox-reset: re-creates an OpenShell sandbox in one run (tnwks-coe effort
# 0017, Design Doc section 4.1.3, R14 and R16 of the owner, OQ-032).
#
# Usage: sandbox-reset.sh reset NAME   delete the sandbox NAME when it exists,
#                                      then create it again with the name and
#                                      the arguments of OpenClaw
#        sandbox-reset.sh delete NAME  delete only; refused for the sandbox of
#                                      infra
#
# reset uses the create arguments of OpenClaw v2026.12.1 (createArgs in
# extensions/openshell/src/backend.ts lines 732 to 749). OpenClaw then finds
# the sandbox with sandbox get, its managed roots are not empty, and it does
# not seed it. The sandbox of infra is re-created only with reset: a bare
# delete would leave no sandbox, and OpenClaw would then create one and seed
# it over the share. The init steps sandbox-reset of phase 3 (share-move.sh)
# and sandbox-back of the way back (share-back.sh) of the infra gateway each
# run reset once. NAME has the form oc-<16 base36>.
# Environment: OPENSHELL_GATEWAY_ENDPOINT; for reset also OPENSHELL_FROM,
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

[ "$#" -eq 2 ] || die "usage: sandbox-reset.sh reset|delete NAME (no default name)"
mode=$1
name=$2
case "$mode" in
  reset | delete) ;;
  *) die "usage: sandbox-reset.sh reset|delete NAME (no default name)" ;;
esac
printf '%s\n' "$name" | grep -Eqx 'oc-[0-9a-z]{16}' || die "refused: $name is not oc-<16 base36>"
if [ "$mode" = delete ] && [ "$name" = "$INFRA_SANDBOX" ]; then
  die "refused: a bare delete of $name, the sandbox of infra; re-create it with reset"
fi

endpoint=${OPENSHELL_GATEWAY_ENDPOINT:?not set}
os() { openshell --gateway-endpoint "$endpoint" "$@"; }

if [ "$mode" = reset ]; then
  # Each input of the create is read before the delete, so a missing one
  # never leaves the sandbox deleted.
  from=${OPENSHELL_FROM:?not set}
  policy=${OPENSHELL_POLICY:?not set}
  providers=${OPENSHELL_PROVIDERS:-}
  [ -f "$policy" ] && [ -r "$policy" ] || die "refused: the policy file $policy can not be read"
  # The last arguments, chosen as OpenClaw does
  # (supportsDetachedSandboxCreation): a CLI whose sandbox create --help has
  # a --detach line takes --detach -- sleep infinity, any other -- true.
  if os sandbox create --help | grep -Eq '^[[:space:]]*--detach([[:space:]]|$)'; then
    branch=detach
  else
    branch=true
  fi
fi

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

# 2. Create it again, with the arguments in the order of OpenClaw.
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
os sandbox get "$name" --output json > /dev/null
echo "sandbox-reset: $name created again, branch $branch"
