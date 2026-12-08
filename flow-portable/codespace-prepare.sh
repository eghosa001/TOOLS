#!/usr/bin/env bash
set -euo pipefail
umask 077
sudo apt-get update -qq
sudo apt-get install -y -qq age xterm wget ca-certificates
if ! command -v google-chrome >/dev/null; then
  tmp=$(mktemp --suffix=.deb)
  trap 'rm -f "$tmp"' EXIT
  wget -q https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb -O "$tmp"
  sudo apt-get install -y -qq "$tmp"
fi
python3 -m venv "$HOME/.flow-signin-venv"
"$HOME/.flow-signin-venv/bin/pip" -q install 'gflow-cli==0.115.0'
mkdir -p "$HOME/.flow-signin-profiles" "$HOME/flow-encrypted-export"
chmod 700 "$HOME/.flow-signin-profiles" "$HOME/flow-encrypted-export"
"$HOME/.flow-signin-venv/bin/gflow" auth --help
