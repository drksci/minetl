# minetl

Open government data about mine sites, kept as published and expressed through one ontology, on
Hugging Face. **minetl is the product of this repository** (`drksci/minetl`, renamed from `drksci/ama`
on 2026-12-21; old URLs redirect). It is designed and not yet built:

- [docs/minetl/ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md): what it is and how it is put together. Start here.
- [docs/minetl/IDENTIFIERS.md](docs/minetl/IDENTIFIERS.md): names and permalinks.
- [docs/BACKLOG.md](docs/BACKLOG.md): the order of work.

## AMA (Abandoned Mines Atlas), the deprecated predecessor

Everything below this heading describes AMA, which this repository held until 2026-12-21. AMA gets no
further development; its site keeps serving as it is. Its last state is the tag `ama-final`. Its code
(`src/ama`, `site/`, `apps/web`) and documents are removed step by step as minetl replaces what it
needs, and anything removed can be recovered from that tag.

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

## Deploying the app

`apps/web/` is a TanStack Start app on one Cloudflare Worker with static assets: a prerendered
landing page at `/dossier-ama` and the explorer (`site/`, unchanged) at `/dossier-ama-explore`
([docs/SPEC-APP.md](docs/SPEC-APP.md)). `uv run python -m ama.pages` writes its data files from
gold, then `npm ci && npm run build` in `apps/web` builds `apps/web/dist/`.
`.github/workflows/deploy.yml` publishes it. It needs the repository secrets
`CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`; without them the build and a credential-free
`wrangler deploy --dry-run` still run and the deploy is skipped. The drksci.com routes are added
only by a manual run with `production` ticked, from `main`. See
[docs/SPEC-DEPLOY.md](docs/SPEC-DEPLOY.md). Locally: `node tests/ui_smoke.mjs` (needs Playwright;
it builds the app first when `apps/web/dist/client` is missing).
