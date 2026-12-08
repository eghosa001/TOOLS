#!/usr/bin/env bash
set -euo pipefail
umask 077
export FLOW_HOME=${FLOW_HOME:-$HOME/flow-portable}
mkdir -p "$FLOW_HOME/jobs" "$FLOW_HOME/vault" "$FLOW_HOME/downloads"
exec node "$(dirname "$0")/mcp-server.cjs"
