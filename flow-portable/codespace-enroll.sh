#!/usr/bin/env bash
set -euo pipefail
umask 077
export GFLOW_CLI_HOME="$HOME/.flow-signin-profiles"
export GFLOW_CLI_TELEMETRY=0 DO_NOT_TRACK=1
export PATH="$HOME/.flow-signin-venv/bin:$PATH"
printf 'Private Google Flow account registration\nUse the official Google page only. Never enter passwords in this terminal.\n'
for account in account0 account1; do
  printf '\nRegister %s\n' "$account"
  read -r -p 'Press Enter to open Google Chrome, or type SKIP: ' response
  if [[ "$response" == SKIP ]]; then continue; fi
  gflow auth login --profile "$account" --browser chrome
  gflow auth status --profile "$account"
done
gflow auth list
printf '\nConfirm all Chrome windows for these accounts are closed.\n'
read -r -p 'Type EXPORT to encrypt the saved profiles: ' confirm
[[ "$confirm" == EXPORT ]] || exit 0
out="$HOME/flow-encrypted-export/flow-profiles-$(date -u +%Y%m%dT%H%M%SZ).tar.age"
tmp="$out.partial"
trap 'rm -f "$tmp"' EXIT
# age provides authenticated encryption and prompts on the private terminal.
tar --exclude='Singleton*' --exclude='DevToolsActivePort' --exclude='Cache' --exclude='Code Cache' --exclude='GPUCache' -C "$GFLOW_CLI_HOME" -cf - . | age -p -o "$tmp"
mv "$tmp" "$out"
printf '\nEncrypted backup ready at the PRIVATE port 8765. Keep your encryption passphrase separate.\nDo not commit or share raw profiles.\n'
