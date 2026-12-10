#!/bin/sh
# The OpenShell CLI with the gateway of agents-infra, as OpenClaw calls it.
exec openshell --gateway-endpoint "$OPENSHELL_GATEWAY_ENDPOINT" "$@"
