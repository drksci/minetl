#!/bin/bash
# The edition scheduler on the owner's iMac, started by launchd every minute
# (ops/launchd/space.drksci.minetl-edition.plist; docs/minetl/ARCHITECTURE.md section 6.1). It holds the lock, asks
# `minetl job due` whether there is work, runs minetl-edition.sh, records the run and keeps the newest 30 logs.
# With nothing to do it is one `git fetch`, one `git ls-remote` and one Hub listing. Nobody starts an edition by hand.
set -uo pipefail

# Copies stdin to stdout, and each line with its UTC time to the file named; starts the atlas job when the edition is
# published (a no-op where it is not installed).
timeline() {
  perl -MPOSIX -e '
    open(my $t, ">>", $ARGV[0]) or die; select((select($t), $| = 1)[0]); $| = 1;
    while (my $l = <STDIN>) {
      print $l; print $t strftime("%H:%M:%SZ ", gmtime), $l;
      system("launchctl kickstart gui/$</space.drksci.prospect-atlas >/dev/null 2>&1 &") if $l =~ /^published \S+ \(current\)/;
    }' "$1"
}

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
  # The log keeps the run's lines as they are (record-run reads them); a timeline beside it has each line with the
  # time it was written, unbuffered, so a run's stages can be timed (docs/COSTS.md). The moment the edition is
  # published, the atlas job is started rather than left to its next tick (prospect atlas/ops).
  PYTHONUNBUFFERED=1 MINETL_HOME=$HOME/minetl-runs/home-edition "$clone/scripts/minetl-edition.sh" 2>&1 |
    timeline "$logs/edition-$stamp.timeline" >>"$log"
  code=${PIPESTATUS[0]}
  uv run --quiet --frozen minetl job record-run --state "$state" --log "$log" --exit-code "$code" >>"$log" 2>&1
  ls -1 "$logs"/edition-2*.log | sort -r | tail -n +31 | while read -r old; do rm -f "$old" "${old%.log}.timeline"; done
  echo "$stamp trigger=$trigger exit=$code log=$(basename "$log")"
}

main "$@"
