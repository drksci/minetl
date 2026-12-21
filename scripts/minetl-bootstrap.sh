#!/usr/bin/env bash
# Run on the owner's Mac. Reads the Hugging Face write token from the macOS Keychain (service `minetl`, account
# `HF_TOKEN`) inside this script, and passes it to Jobs by name with `--secrets HF_TOKEN`: the value is never printed,
# never in an argument list, a file or the repository (ARCHITECTURE 8.1).
#
#   scripts/minetl-bootstrap.sh init       create the repositories, the ops bucket and the collection if absent
#   scripts/minetl-bootstrap.sh local      a sampled run here (LIMIT rows a table, default 200): publishes nothing
#   scripts/minetl-bootstrap.sh bundle     upload the code bundle to minetl-ops/bundle/
#   scripts/minetl-bootstrap.sh run        bundle, then one Job run on Hugging Face, logs streamed
#   scripts/minetl-bootstrap.sh schedule   bundle, then create the weekly scheduled Job
#
# Rotating the token is: change the Keychain item, run `schedule` again.
set -euo pipefail
cd "$(dirname "$0")/.."

BUCKET=drksci/minetl-ops
IMAGE=python:3.13-slim
FLAVOR=cpu-basic          # the cheapest CPU flavour (hf jobs hardware)
SCHEDULE='@weekly'
JOB_NAME=minetl-ingest

HF_TOKEN="$(security find-generic-password -s minetl -a HF_TOKEN -w)"
export HF_TOKEN

# What the Job runs: mdbtools from Debian, the bundle from the mounted ops bucket, then the one entry point.
JOB_COMMAND='set -euo pipefail
apt-get update -qq && apt-get install -y -qq --no-install-recommends mdbtools >/dev/null
pip install -q uv
mkdir /app && tar xzf /ops/bundle/minetl.tgz -C /app && cd /app
uv run --frozen minetl job ingest --home /tmp/minetl-home'

bundle() {
  # the bundle is what a Hub Job publishes from, so it is cut only from a clean main at origin/main (ARCHITECTURE 6.1)
  uv run --quiet python -c 'import sys; from pathlib import Path; from minetl.jobs.source_tree import publish_refusal; w = publish_refusal(Path.cwd()); w and sys.exit(f"refusing to bundle: {w}")'
  local tmp
  tmp="$(mktemp -d)"
  tar czf "$tmp/minetl.tgz" --exclude='__pycache__' src/minetl catalog pyproject.toml uv.lock README.md
  hf buckets cp "$tmp/minetl.tgz" "hf://buckets/$BUCKET/bundle/minetl.tgz" >/dev/null
  rm -rf "$tmp"
  echo "bundle uploaded to $BUCKET/bundle/minetl.tgz"
}

case "${1:-}" in
  init) uv run minetl job ingest --help >/dev/null; uv run python -c "
from huggingface_hub import HfApi
from minetl.publish.config import load_config
from minetl.services.hf import ensure_estate
c = load_config('catalog/minetl/publish.yaml')
print('collection', ensure_estate(HfApi(), datasets=c.datasets, ops_bucket=c.ops_bucket, namespace='drksci'))" ;;
  local) uv run minetl job ingest --limit "${LIMIT:-200}" --home "${MINETL_HOME:-$(mktemp -d)}" ;;
  bundle) bundle ;;
  run) bundle; hf jobs run --flavor "$FLAVOR" --secrets HF_TOKEN --timeout 2h --name "$JOB_NAME" \
         -v "hf://buckets/$BUCKET:/ops:ro" "$IMAGE" bash -c "$JOB_COMMAND" ;;
  schedule) bundle; hf jobs scheduled run "$SCHEDULE" --flavor "$FLAVOR" --secrets HF_TOKEN --timeout 2h \
         --name "$JOB_NAME" -v "hf://buckets/$BUCKET:/ops:ro" "$IMAGE" bash -c "$JOB_COMMAND" ;;
  *) sed -n '2,12p' "$0"; exit 2 ;;
esac
