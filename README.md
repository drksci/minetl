# AMA: Abandoned Mines Atlas

A harmonised open dataset of legacy mine sites in Australia (closed, abandoned or
rehabilitated), built from state and federal open data. The data lives in this
repository as Parquet; there is no database or server.

```
uv sync
uv run python -m ama.fetch && uv run python -m ama.pipeline && uv run python -m ama.gold
uv run python -c "import duckdb; print(duckdb.sql(\"select status, count(*) from 'data/gold/sites.parquet' group by all\"))"
python3 -m http.server -d site 8000   # explorer at http://localhost:8000/
```

- [docs/SPEC.md](docs/SPEC.md): architecture, schemas, UX, rules. Start here.
- [docs/SOURCES.md](docs/SOURCES.md): sources and licences.
- [docs/OPTIONS.md](docs/OPTIONS.md): the options considered.
- [docs/DELEGATION.md](docs/DELEGATION.md): task breakdown.

One source (South Australia) is built so far. Source data is CC BY 4.0; see SOURCES.md
for attribution. Old mine workings are dangerous and recorded positions can be wrong:
this dataset is not for navigation or safety decisions.

## Deploying the explorer

`scripts/build_site.sh` writes `dist/` (the site, `data/gold/` and a `_headers` cache file);
`.github/workflows/deploy.yml` publishes it to Cloudflare Workers as static assets. It needs the
repository secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`; without them the build
and a credential-free `wrangler deploy --dry-run` still run and the deploy is skipped. The
drksci.com routes are added only by a manual run with `production` ticked, from `main`. See
[docs/SPEC-DEPLOY.md](docs/SPEC-DEPLOY.md). Locally: `node tests/ui_smoke.mjs` (needs Playwright).
