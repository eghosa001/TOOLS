#!/usr/bin/env bash
# Idempotent runtime bootstrap. Does not sign in or generate videos.
set -euo pipefail
umask 077
root="${FLOW_HOME:-$HOME/flow-portable}"
mkdir -p "$root" "$root/profiles" "$root/jobs" "$root/downloads"
chmod 700 "$root" "$root/profiles" "$root/jobs" "$root/downloads"
export NODE_PATH="$(npm root -g)${NODE_PATH:+:$NODE_PATH}"
if ! node -e 'require("playwright")' >/dev/null 2>&1; then
  mkdir -p "$root/runtime"
  npm install --prefix "$root/runtime" --no-audit --no-fund playwright@1.63.0
  export NODE_PATH="$root/runtime/node_modules:$NODE_PATH"
fi
# Avoid repeated downloads in provider images with a preinstalled browser.
if ! node -e 'const fs=require("fs");const {chromium}=require("playwright");process.exit(fs.existsSync(chromium.executablePath())?0:1)'; then
  node "$(node -p 'require.resolve("playwright/cli")')" install chromium
fi
node "$(dirname "$(realpath "$0")")/runtime-check.cjs"
printf 'Runtime ready. Private profile directory: %s\n' "$root/profiles"
