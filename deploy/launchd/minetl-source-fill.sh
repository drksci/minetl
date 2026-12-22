#!/bin/bash
# The hourly source fill on the owner's iMac (space.drksci.minetl-source-fill.plist). Code and catalogue come from
# a checkout of main of its own; the command takes its own lock.
set -eu

export PATH=$HOME/.local/bin:$HOME/.local/mdbtools-env/bin:$PATH
base=$HOME/minetl-runs/source
code=$base/code
log=$base/logs/fill.log

mkdir -p "$base/logs" "$base/work"
if [ -f "$log" ] && [ "$(stat -f %z "$log")" -gt 10485760 ]; then
  mv -f "$log" "$log.1"
fi
exec >>"$log" 2>&1

export MINETL_STAGING=$base/staging
export PYTHONPATH=$code/src
export PYTHONUNBUFFERED=1
cd "$code"
echo "fill $(date -u +%Y-%m-%dT%H:%M:%SZ)"
exec "$HOME/minetl-runs/rebuild/.venv/bin/python" -m minetl.runner fill \
  --store "file://$base/store" --work "$base/work" --catalog "$code/catalog"
