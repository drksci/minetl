#!/bin/bash
# The edition run on the owner's iMac (docs/minetl/ARCHITECTURE.md section 6.1): the dedicated clone is moved to
# origin/main and the ingest Job runs from it. `minetl job ingest` itself refuses to publish from any other branch,
# a dirty tree, or a commit that is not origin/main.
set -euo pipefail
export PATH=$HOME/.local/bin:$HOME/.local/mdbtools-env/bin:$PATH
export PROJ_DIR=$HOME/.local/mdbtools-env PROJ_DATA=$HOME/.local/mdbtools-env/share/proj
export GDAL_CONFIG=$HOME/.local/mdbtools-env/bin/gdal-config DYLD_FALLBACK_LIBRARY_PATH=$HOME/.local/mdbtools-env/lib
export HF_TOKEN=$(cat "$HOME/.config/minetl/hf_token")
cd "${MINETL_CLONE:-$HOME/minetl-runs/minetl}"
git fetch --quiet origin main
git checkout --quiet main
git merge --quiet --ff-only origin/main
exec uv run minetl job ingest --home "${MINETL_HOME:-$HOME/minetl-runs/home}" --init "$@"
