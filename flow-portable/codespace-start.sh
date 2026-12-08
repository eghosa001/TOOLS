#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/flow-encrypted-export"
chmod 700 "$HOME/flow-encrypted-export"
# Only the encrypted export directory is served. GitHub port must remain private.
if ! pgrep -u "$(id -u)" -f 'python3 -m http.server 8765' >/dev/null; then
  nohup python3 -m http.server 8765 --bind 0.0.0.0 --directory "$HOME/flow-encrypted-export" >"$HOME/.flow-export-http.log" 2>&1 </dev/null &
fi
# Start one interactive terminal on the private desktop.
if ! pgrep -u "$(id -u)" -f '[x]term.*Flow account registration' >/dev/null; then
  DISPLAY=:1 nohup xterm -T 'Flow account registration' -fa Monospace -fs 14 -geometry 75x24 -hold -e bash "$root/codespace-enroll.sh" >"$HOME/.flow-enroll.log" 2>&1 </dev/null &
fi
