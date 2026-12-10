#!/bin/sh
# The OpenShell CLI with the gateway of agents-infra, as OpenClaw calls it,
# for reads only. It uses the client certificate of agents-infra, which
# reaches each sandbox there, the sandbox of infra too, so it runs only:
#   sandbox list
#   sandbox get NAME [--output json]
#   sandbox create --help
# and refuses each other command. Delete and create go through
# sandbox-reset.sh, which checks the name.
set -eu
ok=no
if [ "$#" -eq 2 ] && [ "$1" = sandbox ] && [ "$2" = list ]; then ok=yes; fi
if [ "$#" -eq 3 ] && [ "$1" = sandbox ] && [ "$2" = create ] && [ "$3" = --help ]; then ok=yes; fi
if [ "$1" = sandbox ] && [ "${2:-}" = get ] && [ "$#" -eq 3 ]; then ok=yes; fi
if [ "$1" = sandbox ] && [ "${2:-}" = get ] && [ "$#" -eq 5 ] && [ "$4" = --output ] && [ "$5" = json ]; then ok=yes; fi
if [ "$ok" != yes ]; then
  echo "os.sh: refused: $*. Reads only; delete with sh /scratch/sandbox-reset.sh delete NAME" >&2
  exit 2
fi
exec openshell --gateway-endpoint "$OPENSHELL_GATEWAY_ENDPOINT" "$@"
