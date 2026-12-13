#!/usr/bin/env bash
# Assemble the static site under dist/<base>/ so request paths map straight to files
# when it is served at https://<host>/<base>/ (Cloudflare Workers Static Assets or any
# static host). Data is copied in, resolving the site/data symlink.
set -euo pipefail
BASE="${AMA_BASE_PATH:-dossier-ama}"
rm -rf dist
mkdir -p "dist/$BASE/data"
# the app: every html, css and js file directly under site/; data comes from data/gold below
cp site/*.html site/*.css site/*.js "dist/$BASE/"
cp -R data/gold "dist/$BASE/data/gold"       # the UI reads gold only; silver/bronze stay in the repo
find dist -type f | wc -l
du -sh dist
