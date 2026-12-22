#!/bin/bash
# The edition scheduler on the owner's iMac, started by launchd every minute
# (ops/launchd/space.drksci.minetl-edition.plist; docs/minetl/ARCHITECTURE.md section 6.1). It holds the lock, asks
# `minetl job due` whether there is work, runs minetl-edition.sh, records the run and keeps the newest 30 logs.
# With nothing to do it is one `git fetch`, one `git ls-remote` and one Hub listing. Nobody starts an edition by hand.
set -uo pipefail

main() {
  export PATH=$HOME/.local/bin:$HOME/.local/mdbtools-env/bin:$PATH
  export HF_TOKEN=${HF_TOKEN:-$(cat "$HOME/.config/minetl/hf_token" 2>/dev/null)}
  clone=${MINETL_CLONE:-$HOME/minetl-runs/minetl}
  state=$HOME/minetl-runs/edition-state
  logs=$HOME/minetl-runs/logs
  lock=$state/lock
  mkdir -p "$state" "$logs"

  # one scheduler at a time; a lock whose owner is no longer this script is stale
  if ! mkdir "$lock" 2>/dev/null; then
    local pid
    pid=$(cat "$lock/pid" 2>/dev/null)
    if [ -z "$pid" ]; then
      [ -n "$(find "$lock" -maxdepth 0 -mmin +5)" ] || exit 0 # just taken, pid not yet written
    elif /bin/ps -ww -p "$pid" -o command= 2>/dev/null | grep -q minetl-edition-cron; then
      exit 0
    fi
    rm -rf "$lock"
    mkdir "$lock" 2>/dev/null || exit 0
  fi
  echo $$ >"$lock/pid"
  trap 'rm -rf "$lock"' EXIT

  # a publishing Job someone else started (this home or another) uses the same clone and the same lease
  if ps -axwwo command= | grep '[m]inetl job ingest' | grep -vE -- '--no-publish|--limit' >/dev/null; then
    exit 0
  fi

  cd "$clone" || exit 1
  # kept at main even when no run is due, so a fix to this script or to `job due` arrives with its merge
  git fetch --quiet origin main && git merge --quiet --ff-only origin/main
  local trigger
  trigger=$(uv run --quiet --frozen minetl job due --state "$state") || exit 1
  [ -n "$trigger" ] || exit 0

  local stamp log code
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  log=$logs/edition-$stamp.log
  echo "edition run $stamp trigger=$trigger" >"$log"
  MINETL_HOME=$HOME/minetl-runs/home-edition "$clone/scripts/minetl-edition.sh" >>"$log" 2>&1
  code=$?
  uv run --quiet --frozen minetl job record-run --state "$state" --log "$log" --exit-code "$code" >>"$log" 2>&1
  ls -1 "$logs"/edition-2*.log | sort -r | tail -n +31 | while read -r old; do rm -f "$old"; done
  echo "$stamp trigger=$trigger exit=$code log=$(basename "$log")"
}

main "$@"
