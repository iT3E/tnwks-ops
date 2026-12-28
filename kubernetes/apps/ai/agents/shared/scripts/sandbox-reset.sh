#!/bin/sh
# sandbox-reset: re-creates an OpenShell sandbox in one run (tnwks-coe effort
# 0017, Design Doc section 4.1.3, R14 and R16 of the owner, OQ-032).
#
# Usage: sandbox-reset.sh reset NAME   delete the sandbox NAME when it exists,
#                                      then create it again with the name and
#                                      the arguments of OpenClaw
#        sandbox-reset.sh delete NAME  delete only; refused for a protected
#                                      sandbox (PROTECTED below)
#        sandbox-reset.sh check NAME   exit 0 when NAME was made from this image
#                                      and policy, 3 when it was not or is not
#                                      there; it changes nothing
#
# reset uses the create arguments of OpenClaw v2026.12.14 (createArgs in
# extensions/openshell/src/backend.ts lines 759 to 780). OpenClaw then finds
# the sandbox with sandbox get, its managed roots are not empty, and it does
# not seed it. A protected sandbox is re-created only with reset: a bare
# delete would leave no sandbox, and OpenClaw would then create one and seed
# it over the share. The init container sandbox-reset of the infra gateway
# runs reset once (share-move.sh reset). NAME has the form oc-<16 base36>.
#
# The creation source. OpenClaw refuses to use a sandbox with no annotation
# openclaw.ai/creation-source=v1:<sha256>. The hash says what the sandbox was
# made from: the image reference and the bytes of the policy file, as
# withOpenShellCreationSource computes it (creation-source.ts at v2026.12.14;
# the image reference only, as no agent uses a rootfs archive). OpenClaw takes
# a policy file only when no agent and no other user can write it; so does
# this script. observability/tests/test_agent_sandbox_source.py pins the
# formula to the version of OpenClaw in the agent image.
#
# check reads that annotation from the sandbox gateway. No process in a sandbox
# can change it, so the right value proves the image and the policy. When the
# gateway does not answer, check ends with 2.
# Environment: OPENSHELL_GATEWAY_ENDPOINT; for reset also OPENSHELL_FROM,
#   OPENSHELL_POLICY and OPENSHELL_PROVIDERS (names split by spaces, may be
#   empty).
set -eu

# The protected sandboxes: infra, then coordinator, finance and health of the
# household (the pod of each is default--NAME).
PROTECTED='oc-1xq4os1q6gv2p7xa oc-1mby7fbturlgxujj oc-5acepqz0eukpja2x oc-25avgnm0dieobjqf'
ANNOTATION=openclaw.ai/creation-source

die() {
  echo "sandbox-reset: $*" >&2
  exit 2
}
# source_of IMAGE POLICY: v1:<sha256 of ["image:IMAGE","sha256:<of POLICY>"]>.
source_of() {
  printf '%s\n' "$1" | grep -Eqx '[A-Za-z0-9._/:@-]+' || die "refused: the image $1 is no plain image reference"
  case "$1" in
    /* | .* | *.tar | *.tar.gz | *.tgz) die "refused: $1 is a local source, not an image reference" ;;
  esac
  real=$(realpath -e "$2") || die "refused: the policy file $2 can not be read"
  set -- "$1" "$2" "$(stat -c '%h %a %u %F' "$real")"
  case "$3" in
    '1 '*' regular file' | '1 '*' regular empty file') ;;
    *) die "refused: the policy file $2 is not a file with one name" ;;
  esac
  trusted "$real" file
  dir=$real
  while [ "$dir" != / ]; do
    dir=$(dirname "$dir")
    trusted "$dir" folder
  done
  sum=$(sha256sum < "$real") || die "refused: the policy file $2 can not be read"
  sum=$(printf '["image:%s","sha256:%s"]' "$1" "${sum%% *}" | sha256sum)
  printf 'v1:%s\n' "${sum%% *}"
}
# trusted PATH KIND: of root or of this user, and no other user can write it.
# A folder with the sticky bit may be open.
trusted() {
  owner=$(stat -c %u "$1")
  mode=0$(stat -c %a "$1")
  [ "$owner" = 0 ] || [ "$owner" = "$(id -u)" ] || die "refused: $1 is of another user"
  if [ $((mode & 022)) -ne 0 ] && { [ "$2" = file ] || [ $((mode & 01000)) -eq 0 ]; }; then
    die "refused: another user can write $1"
  fi
}
not_found() { printf '%s\n' "$1" | grep -qi 'sandbox not found'; }

[ "$#" -eq 2 ] || die "usage: sandbox-reset.sh reset|delete|check NAME (no default name)"
mode=$1
name=$2
case "$mode" in
  reset | delete | check) ;;
  *) die "usage: sandbox-reset.sh reset|delete|check NAME (no default name)" ;;
esac
printf '%s\n' "$name" | grep -Eqx 'oc-[0-9a-z]{16}' || die "refused: $name is not oc-<16 base36>"
if [ "$mode" = delete ]; then
  case " $PROTECTED " in
    *" $name "*) die "refused: a bare delete of $name, a protected sandbox; leave it as it is and see AgentSandboxToolsFailing in docs/apps/agent-platform-runbook.md" ;;
  esac
fi

endpoint=${OPENSHELL_GATEWAY_ENDPOINT:?not set}
os() { openshell --gateway-endpoint "$endpoint" "$@"; }

if [ "$mode" != delete ]; then
  # Each input of the create is read before the delete, so a missing one
  # never leaves the sandbox deleted.
  from=${OPENSHELL_FROM:?not set}
  policy=${OPENSHELL_POLICY:?not set}
  providers=${OPENSHELL_PROVIDERS:-}
  [ -f "$policy" ] && [ -r "$policy" ] || die "refused: the policy file $policy can not be read"
  source=$(source_of "$from" "$policy")
  # The annotation of the sandbox now. The CLI prints indented JSON, so four
  # spaces are a key of the object annotations (or of labels, whose values
  # have no colon).
  now() {
    printf '%s\n' "$out" | sed -n "s|^    \"$ANNOTATION\": \"\(v1:[0-9a-f]*\)\".*|\1|p" | head -n 1
  }
  if [ "$mode" = check ]; then
    if out=$(os sandbox get "$name" --output json 2>&1); then
      if [ "$(now)" = "$source" ]; then
        echo "sandbox-reset: check $name result=ok source=$source"
        exit 0
      fi
      echo "sandbox-reset: check $name result=other-source"
      exit 3
    fi
    not_found "$out" || die "check $name: the sandbox gateway gives no answer: $out"
    echo "sandbox-reset: check $name result=missing"
    exit 3
  fi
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
set -- sandbox create --name "$name" --from "$from" --policy "$policy" --annotation "$ANNOTATION=$source" \
  --no-auto-providers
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
out=$(os sandbox get "$name" --output json)
[ "$(now)" = "$source" ] || die "$name has no annotation $ANNOTATION=$source after its create"
echo "sandbox-reset: $name created again, branch $branch"
