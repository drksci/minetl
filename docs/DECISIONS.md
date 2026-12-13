# Decision log

Decisions made by the lead model while building the foundation, each with how to
reverse it. The owner can overturn any of them. Two things were deliberately **not**
done on delegated authority because they cannot be undone or touch a live site: making
the repository public (D4) and changing drksci.com routing (D8). Both are prepared.

| # | Decision | Options considered | Why | Evidence | To reverse |
|---|---|---|---|---|---|
| D1 | "Golden" = the reference spec; "economic dev" = delegation to cheaper models. No mining-economics analysis. | Gold data layer plus mining economics | Owner's correction, relayed by the parent session | SPEC.md header | Add an analysis spec; nothing built depends on its absence |
| D2 | Option B: CocoIndex for per-bucket bronze and silver, DuckDB for gold, Parquet in git, GitHub Actions, static site | Five options in OPTIONS.md | Cheapest credible; deterministic; no server or secrets | OPTIONS.md; SPEC section 14 | Layers are plain Parquet; any engine can rebuild them |
| D3 | Ingest every record; "abandoned" is the `is_legacy` flag and the default view | Legacy-only gold | Owner's instruction | `schema.py`, `gold.py` | Filter on `is_legacy` |
| D4 | The repository stays private. Not made public by the lead. | Make public now | Irreversible once cached or forked, and its preconditions are unmet: the SA licence is inferred (D5), and no secrets and personal-data sweep of the full history has been run | SOURCES.md, LICENCES.md | Owner flips visibility after D5 is resolved and a history sweep passes |
| D5 | South Australian data stays committed while the repository is private, marked `licence_evidence: inferred`. It must be confirmed, or set to `redistribute: false` and removed, before any public release. | Remove now; treat as confirmed | The publisher releases its sibling SARIG datasets as Creative Commons Attribution and the service states no access constraints, but no statement was found for this exact layer | `catalog/sources/au.yaml`; data.sa.gov.au records for major mines, tenements, drillholes | Set `redistribute: false`, delete `data/*/au_sa_mindep`, rebuild gold |
| D6 | Own licences: code MIT; our contribution (schemas, mappings, resolution, identifiers, docs) CC BY 4.0; upstream data stays under upstream terms and the stricter terms govern | Apache-2.0 for code; CC0 for mappings | MIT is enough for a small pipeline with no patent exposure; CC BY matches every upstream licence in use, so one attribution rule covers the whole dataset | LICENSE, LICENSE-DATA, NOTICE | Replace the licence files; nothing else depends on them |
| D7 | A scheduled sync commits straight to `main` when checks pass with no drift; drift goes to a branch and an issue; errors commit nothing | Every sync through a pull request | Weekly data pull requests nobody reads add no safety; the checks are the gate | `sync.yml`, `checks.py` | Change the commit step to always push a branch |
| D8 | Production routing of `drksci.com/dossier-ama` is not changed. AMA is prepared as its own static-assets Worker; the route is documented in two variants | Change the live route now | The repository that serves the apex could not be read (`drksci/drksci-fumadocs` could not be attached; `drksci/drksci` shows Vercel, not a Worker), so which change is correct is unknown, and there are no Cloudflare credentials to make a tested preview first | SPEC-DEPLOY.md sections 1 and 3 | Nothing to reverse |
| D9 | Tasmania is left out | Scrape past the bot challenge; assume CC BY | The publisher's site refuses automated requests and the national catalogue lists the licence as not specified | SOURCES.md | Add the source once a download route and licence are confirmed |
| D10 | No Mapbox key anywhere. MapLibre with an open basemap; Mapbox could only ever be an optional basemap, never a data source | Mapbox basemap by default | No key to manage, no terms restricting storage or analysis of tiles | SPEC-DEPLOY.md section 4 | Add a public, URL-restricted client token at build time |
| D11 | Storage port is fsspec, with our own sha256 as the etag; obstore in reserve | obstore, OpenDAL, GDAL virtual file systems, home-made | The only option both pyarrow and DuckDB-Python accept directly; has an in-memory backend for contract tests | research/storage-ports.md | The port is a Protocol; swap the adapter |
| D12 | Global structure: country and region from ISO 3166 in the catalogue; one catalogue file per country; no country assumed in code | Australian-only naming | Owner's instruction | SPEC section 3.1 | Not expected |
| D13 | Historic plans and reports: only documents under a confirmed open licence are digitised or copied; all others are cited and linked | Digitise anything publicly viewable | Viewable is not licensed; report collections' licences were not verified | SPEC-3D.md section 4 | Per collection, once its licence is confirmed |
| D14 | Safety wording for inferred workings as written in SPEC-3D.md section 1, shown whenever inferred geometry is on screen; inferred and documented geometry are always drawn differently | Softer or footnote-only wording | Inferred workings near abandoned sites can hurt someone if read as fact | SPEC-3D.md | Edit the text; it should have legal review before publication |
| D15 | Budget caps: no LLM call in any scheduled job; an optional manual proposer aborts above `AMA_LLM_MAX_USD` (default 1.00); Actions jobs time out at 30 minutes; modelling beyond L1 runs only for named fixture sites | Uncapped manual runs | Costs stay at zero by default and every exception is opt-in | SPEC section 6.3; workflows | Raise the caps in the workflow or environment |
| D16 | 3D fixture site is Burra (SA); first release targets L0 and L1 broadly, L2 as an inferred prior, L3 and partial L4 at the fixture only | Kapunda; a non-SA site | Two mining phases and public investigation records; SARIG is the most open document source | research/3d-modelling.md | Choose Kapunda if Burra's documents prove unusable |

Blocked on a credential or access, with the exact name and place:

| Blocked | Needs | Where it is set |
|---|---|---|
| Deploy to a Workers preview URL | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Actions secrets in `drksci/ama` |
| Deciding the production route variant | read access to `drksci/drksci-fumadocs` | the session's repository access |
| Object storage for large layers | `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_ACCOUNT_ID` | Actions secrets in `drksci/ama` (not needed yet) |
