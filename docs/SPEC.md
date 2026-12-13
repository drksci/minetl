# AMA golden spec

**Status:** v1, authoritative. Code and tasks follow this document; where code and spec
disagree, fix one of them in the same pull request.

**How the brief was read.** "The golden" is this document: the reference architecture,
data design and UX for the Abandoned Mines Atlas. "Economic dev" is economical
development: implementation is delegated to cheaper models working from this spec
(see [DELEGATION.md](DELEGATION.md)). An earlier reading (a gold data layer plus mining
economics) was corrected by the owner; there is no economic analysis in scope.

AMA is a harmonised, open dataset and atlas of **legacy mine sites** in Australia
(closed, abandoned or rehabilitated), built from state and federal open data. It
replaces Quinten's Next.js + Postgres + Inngest + LLM stack with Python, CocoIndex,
Parquet files in this repository and GitHub Actions.

Everything in sections 1 to 6 is implemented and was run for one source
(`au_sa_mindep`); section 12 says exactly what passed. Sections 7 to 9 specify work
that is not built yet.

## 1. Architecture

```
upstream WFS / ArcGIS / CSV
      │  ama.fetch      (plain Python; content-hash change detection)
      ▼
raw/<source>/bucket-NN.ndjson          git-ignored, cached in CI
      │  ama.pipeline   (CocoIndex app; one memoised component per bucket)
      ▼
data/bronze/<source>/bucket-NN.parquet  source-faithful rows        committed
data/silver/<source>/bucket-NN.parquet  canonical schema, 1 row/site committed
      │  ama.gold       (DuckDB; whole-dataset entity resolution)
      ▼
data/gold/sites.parquet, site_members.parquet   the golden records  committed
      │  ama.checks     (drift and quality; decides commit / issue / fail)
      ▼
site/ (static page, DuckDB-WASM reads data/gold over HTTP)
```

Design rules that explain most decisions:

1. **Git is the database.** Committed Parquet is the only durable state. There is no
   server and no Postgres. Readers use DuckDB (CLI, Python or WASM) on the files.
2. **Every step is deterministic.** Same inputs give byte-identical Parquet, so an
   unchanged upstream produces no git diff and a lost cache costs only CPU.
3. **CocoIndex state is a cache, never a source of truth.** `.cocoindex_db/` can be
   deleted at any time.
4. **No LLM in the scheduled path.** Mappings are YAML files reviewed in pull requests.
   Anything a model proposes lands as a file a human approves (section 6.3).
5. **Source fidelity.** Bronze keeps every source row and column under its source name.
   Silver keeps the raw value beside every normalised value (`status_raw`, ...).

## 2. File tree

```
catalog/sources.yaml              one entry per source (section 4)
catalog/mappings/<source>.yaml    source -> silver mapping (section 6)
catalog/pins/merges.yaml          human merge/split overrides (section 7; not yet present)
src/ama/config.py                 paths, catalogue loaders
src/ama/fetch.py                  mirror + manifest; FETCHERS by kind
src/ama/transform.py              pure functions raw -> bronze, raw -> silver
src/ama/pipeline.py               CocoIndex app
src/ama/schema.py                 SILVER, GOLD_SITES, GOLD_MEMBERS, enums
src/ama/gold.py                   resolution + survivorship
src/ama/checks.py                 drift and quality checks
data/manifests/<source>.json      hash, counts, source schema
data/bronze|silver/<source>/bucket-NN.parquet
data/gold/sites.parquet, site_members.parquet
site/index.html                   static explorer; site/data -> ../data (symlink)
tests/test_transform.py           unit tests
tests/test_data_contract.py       acceptance tests over committed data, all sources
.github/workflows/ci.yml, sync.yml
docs/SPEC.md, SOURCES.md, OPTIONS.md, DELEGATION.md
```

Commands (all from the repo root, all idempotent):

```
uv sync
uv run python -m ama.fetch [source ...]   # exit 3 if any source failed
uv run python -m ama.pipeline             # exit 1 on component error, 2 on state guard
uv run python -m ama.gold
uv run python -m ama.checks               # exit 1 on ERROR; writes drift-report.md
uv run pytest -q
python3 -m http.server -d site 8000       # then open http://localhost:8000/
```

## 3. Data layout and limits

| Layer | Path | Grain | Sort | Schema |
|---|---|---|---|---|
| raw | `raw/<source>/bucket-NN.ndjson` | source row | native id, then canonical JSON | `{"id","geometry":[lon,lat]\|null,"properties":{}}` |
| bronze | `data/bronze/<source>/bucket-NN.parquet` | source row | as raw | `_source_id,_native_id,_lon,_lat` + every source field |
| silver | `data/silver/<source>/bucket-NN.parquet` | one per (source, native id) | `site_uid` | `schema.SILVER` |
| gold | `data/gold/sites.parquet` | one per real-world legacy site | `ama_id` | `schema.GOLD_SITES` |
| gold | `data/gold/site_members.parquet` | one per (site, member) | `ama_id, site_uid` | `schema.GOLD_MEMBERS` |

**Buckets.** A source's rows are split into `buckets` files by
`crc32(native_id) % buckets`. A bucket is the unit of CocoIndex memoisation and of git
diffs: one changed record rewrites one small file. Choose `buckets` as the power of two
that gives 1,000 to 2,500 rows per bucket. Changing `buckets` rewrites every file of
that source, so set it once.

**Parquet writing.** Only `transform.to_parquet` writes Parquet (zstd, pyarrow pinned
by `uv.lock`). A pyarrow upgrade may change bytes once; do it in its own pull request.

**Size limits.** Hard cap 25 MB per file (tested); GitHub's own limit is 100 MB.
Measured for SA: 8,841 bronze rows = 1.8 MB, 8,801 silver rows = 1.2 MB, 4,510 gold
sites = 0.5 MB. Extrapolating that density to the roughly 180,000 site rows of the
planned sources gives about 40 MB bronze and 25 MB silver in the working tree; this is
an estimate, not a measurement. **No Git LFS** (it breaks direct HTTP reads and has
bandwidth quotas). If history ever exceeds about 1 GB, snapshot `data/` to a release
asset and squash the data history; that is a manual, owner-approved operation.

**Raw is not committed.** It is reproducible from upstream and doubles the size.
Section 9 lists an optional release-asset snapshot for audit.

**Coordinates.** `lon`/`lat` are geographic degrees, GDA2020. GDA94 geographic
coordinates are passed through unchanged (the two differ by up to about 1.8 m, below
every source's stated accuracy) and `coord_crs_src` records what the source used.
Projected coordinates (MGA zones) are converted with pyproj in the fetcher.

**Identifiers.**
- `source_id`: `au_<jurisdiction>_<dataset>`, lower case.
- `site_uid`: `<source_id>:<native_id>`. Never reused, never renumbered.
- `ama_id`: `"AMA-" + base32(sha1(anchor_site_uid))[:10]` where the anchor is the
  cluster member with the lowest `priority`, ties broken by smallest `site_uid`.
  New sources always get a larger `priority` number than every existing source, so
  adding a source never changes an existing `ama_id`.

## 4. Source catalogue entry

```yaml
au_sa_mindep:
  title: SA Mines and Mineral Deposits (SARIG MINDEP)
  publisher: Geological Survey of South Australia, Department for Energy and Mining
  jurisdiction: SA            # SA QLD NSW NT WA VIC TAS AU
  priority: 10                # unique; lower wins survivorship; append-only (20, 30, ...)
  kind: wfs                   # wfs | arcgis | csv_zip
  url: https://services.sarig.sa.gov.au/vector/mines_and_mineral_deposits/wfs
  type_name: mines_and_mineral_deposits:all_mines_and_mineral_deposits
  native_id: mineral_deposit_no
  page_size: 2000
  buckets: 8
  crs: EPSG:7844
  cadence: weekly
  licence: CC-BY-4.0
  licence_url: https://creativecommons.org/licenses/by/4.0/
  attribution: "..."          # exact text the publisher asks for
  redistribute: true          # false = never commit this source's data
  status_available: true      # optional; false when the source has no status field
```

Fetcher contract: `FETCHERS[kind](src: dict) -> list[dict]`, each item
`{"geometry": [lon, lat] | None, "properties": {source_field: json_scalar}}`. The
fetcher does paging, retries and coordinate conversion only. It must not rename,
drop or clean fields.

| kind | Extra keys | Behaviour |
|---|---|---|
| `wfs` (built) | `type_name`, `page_size` | WFS 2.0 GeoJSON, `sortBy=native_id`, `startIndex` paging |
| `arcgis` (to build) | `page_size` | layer `/query`, `where=1=1`, `outFields=*`, `outSR=4283`, `orderByFields=native_id`, `resultOffset` paging until `exceededTransferLimit` is absent |
| `csv_zip` (to build) | `member`, `encoding`, `coords` | download zip, read one CSV, all values as strings, empty string to null; `coords: {lon:, lat:}` or `{easting:, northing:, zone:, datum: GDA94}` |

The manifest `data/manifests/<source>.json` holds `content_sha256`, `rows`, `sites`,
`extra_rows_sharing_native_id`, per-bucket hashes, `schema` (field to
`int|float|bool|string|null`), and the previous schema and row count. It is rewritten
only when content changes.

Upstream quirk found in the slice: SARIG repeats a deposit number once per commodity
species (8,865 rows served, 24 exact duplicates dropped, 8,841 kept, 8,801 distinct
ids). Bronze keeps the repeats; silver collapses them and sets `source_rows`.

## 5. CocoIndex app

Verified against CocoIndex 1.4.0 (v1 API). `src/ama/pipeline.py` is the whole app:

- `@coco.lifespan` sets `db_path = .cocoindex_db` and provides the `raw_dir` and
  `data_dir` context keys (context keys keep absolute paths out of memo keys, so a
  cache restored on another machine still hits).
- `app_main` (not memoised) mounts one `localfs` directory target on `data/`, then for
  each source walks `raw/<source>/bucket-*.ndjson` and calls
  `coco.mount_each(coco.component_subpath(source_id), process_bucket, files.items(), source_cfg, target)`.
- `process_bucket` is `@coco.fn(memo=True, version=PIPELINE_VERSION)`. It declares two
  files, the bronze and silver Parquet for that bucket.
- `source_cfg` is a JSON string of the source's manifest schema and mapping. It is an
  argument, so editing a mapping re-runs exactly that source's buckets.

What makes a bucket re-run: its raw content changed (CocoIndex checks mtime, then a
content fingerprint), `source_cfg` changed, or `PIPELINE_VERSION` was bumped.
Because `version=` is set, CocoIndex does **not** fingerprint the function body, and it
never fingerprints plain helpers in `transform.py`. **Any behaviour change in
`transform.py` or `process_bucket` must bump `PIPELINE_VERSION`.**

State guard (`pipeline._guard_state`), needed because CocoIndex owns its outputs:

- Cold state: outputs of the sources about to be rebuilt are deleted first, so no
  orphan files survive (CocoIndex does not delete files it has no record of).
- Warm state with a source's `raw/` missing: the run is refused (exit 2). Otherwise
  CocoIndex would see that source as no longer declared and delete its Parquet.
- Therefore `raw/` and `.cocoindex_db/` are always cached and restored **together**.

Gold is deliberately outside CocoIndex: it is one whole-dataset DuckDB query, there is
no per-item unit to memoise, and it takes seconds.

## 6. Silver schema and mappings

### 6.1 Columns (`schema.SILVER`, exact order)

| Column | Type | Meaning |
|---|---|---|
| `site_uid` | string | `<source_id>:<native_id>` |
| `source_id`, `native_id` | string | provenance |
| `name` | string | primary name, source casing |
| `alt_names` | list\<string\> | sorted, distinct |
| `status` | string | one of the status enum below |
| `status_raw` | string | source value, verbatim |
| `site_class_raw` | string | source's class (occurrence, deposit, ...), verbatim |
| `working_type` | string | UNDERGROUND, OPEN_CUT, QUARRY, DIGGINGS, ALLUVIAL, OTHER or null |
| `working_type_raw` | string | verbatim |
| `commodities_raw` | string | verbatim |
| `commodity_codes` | list\<string\> | source codes, upper case, sorted (no cross-source code harmonisation in v1) |
| `primary_commodity_code` | string | upper case |
| `lon`, `lat` | double | section 3; null when the source has none |
| `coord_crs_src` | string | e.g. `EPSG:7844` |
| `coord_accuracy_m` | double | source-stated horizontal accuracy |
| `discovery_year` | int32 | |
| `has_production`, `has_resource` | bool | source records production / a resource estimate |
| `description` | string | |
| `jurisdiction`, `licence` | string | constants from the mapping |
| `source_rows` | int32 | bronze rows collapsed into this site |
| `row_hash` | string | 16 hex of sha256 over those bronze rows |

Status enum: `OPERATING, INTERMITTENT, CARE_MAINTENANCE, CLOSED, ABANDONED,
REHABILITATED, UNDEVELOPED, OTHER, UNKNOWN`. Legacy = `CLOSED, ABANDONED,
REHABILITATED`. Use `ABANDONED` only when the source says abandoned; ceased, shut,
closed and historic map to `CLOSED`. Occurrences, prospects and never-worked sites map
to `UNDEVELOPED`.

### 6.2 Mapping file

`catalog/mappings/<source>.yaml` (see `au_sa_mindep.yaml` for the worked example):

```yaml
source_id: au_sa_mindep
mapping_version: 1
fields:
  name:     {from: deposit_name, confidence: 1.0, pinned: true}
  alt_names:{from: deposit_synonyms, op: split, sep: ";", confidence: 1.0, pinned: true}
  status:   {from: status_type_value, op: map, map: status, confidence: 0.9, pinned: true}
constants: {jurisdiction: SA, coord_crs_src: "EPSG:7844", licence: CC-BY-4.0}
maps:
  status: {Abandoned: ABANDONED, Ceased: CLOSED, ...}
```

- Ops: none (copy, strings trimmed, empty to null), `split` (with `sep`), `map` (with
  `map`), `yn` (`Y`/`N` to bool). To build with the first source that needs them:
  `int`, `float`, `upper`, and `from:` as a list meaning first non-null. Each new op
  needs a unit test in `tests/test_transform.py`.
- Required targets: `name, status, status_raw, lon, lat`; required constants:
  `jurisdiction, coord_crs_src, licence`. Unmapped silver columns are null.
- `confidence` is assigned by the author from evidence (1.0 = checked against the data
  and the publisher's documentation; below 0.8 = guess, say why in a comment). It is
  not a model's self-report. `pinned: true` means a human approved the line; automated
  proposals must not change pinned lines.
- Every distinct source value of a mapped field must be a key in the map (tested). An
  unknown value at sync time becomes `UNKNOWN`/null, is reported as drift, and opens an
  issue; it never silently disappears because `*_raw` keeps it.

### 6.3 Where a model may help

Not in the scheduled workflow. A new source's mapping is written by the implementing
agent or a person and reviewed in a pull request. If an in-repo proposer is wanted
later it is a manual `workflow_dispatch` job that writes
`catalog/mappings/<source>.proposed.yaml`, makes one call per (source, schema
fingerprint), sets `max_tokens`, and aborts above `AMA_LLM_MAX_USD` (default 1.00). The
only secret would be `ANTHROPIC_API_KEY`, held in Actions secrets. v1 needs no secrets.

## 7. Gold: the golden-record entity layer

Built today: every legacy silver row with coordinates is its own entity
(`match_rule = self`). To build (task T3 in DELEGATION.md):

**Input.** All silver rows with coordinates, from all sources, whatever their status.

**Candidate pairs.** Rows from different sources within 500 m (grid-cell blocking on
0.01 degree cells plus neighbours, then haversine).

**Match rules**, strongest first:

| Rule | Condition | Score |
|---|---|---|
| `pin` | pair listed under `merge` in `catalog/pins/merges.yaml` | 1.0 |
| `xref` | one row carries the other's native id in a declared cross-reference field | 1.0 |
| `name_geo` | name similarity ≥ 0.92 and distance ≤ 500 m, or ≥ 0.85 and ≤ 100 m with a shared commodity code | similarity |

Name similarity is the maximum Jaro-Winkler over all name and alt-name pairs after
normalising: upper case, strip punctuation, drop the tokens `MINE, MINES, PROSPECT,
WORKINGS, SHAFT, NO`. The thresholds are starting values, not measured; T3 must report
match counts per rule and a review sample so the owner can tune them.

**Clustering.** Process edges by descending score; union two clusters unless the result
would hold two rows of the same source (a source's own rows are distinct sites unless
pinned). Pairs under `split` in the pins file are never merged.

**Survivorship.** Members are ordered by (`priority`, `site_uid`); the first is the
anchor. Each scalar gold column takes the first non-null value in that order. `status`
takes the first value that is not `UNKNOWN`. List columns are the sorted union.
`discovery_year` is the minimum, `has_production` is true if any member says so.

**Inclusion.** A cluster is in gold only if its surviving `status` is legacy.

**Provenance.** `site_members` has one row per member with `match_rule` and
`match_score`; the UI shows it on every site.

## 8. UX

One static site, no build step, no framework, no npm: `site/index.html` plus ES modules
if it grows. Data access is DuckDB-WASM reading `data/gold/*.parquet` over HTTP.

Why DuckDB-WASM: filters are SQL, provenance needs joins across gold, members and
silver, and there is no server to run them. Cost: about 4.9 MB compressed, once, then
cached (measured from the CDN). If first load proves too slow, the fallback is a small
Parquet reader with in-memory filtering; do not start there.

| Screen | Route | Content | State |
|---|---|---|---|
| Atlas | `#/` | map of sites coloured by status; filters for text, status, commodity, state; result count; list of the first 200 matches | built |
| Site | `#/site/<ama_id>` | name, status, commodities, position with accuracy, description; **Sources** table: one row per member with source title, native id, raw status, match rule and score, link to the publisher; licence and attribution | panel built; route, source titles and links to build |
| Sources | `#/sources` | per source: publisher, licence, attribution, last fetched, row counts, the status mapping table | to build |
| Data | `#/data` | file list with sizes, copy-paste DuckDB and Python snippets, a SQL box | to build |
| About | `#/about` | what legacy means here, known gaps, safety notice | to build |

Information design rules:

- The map and the list always show the same filtered set; the count says how many.
- Three status colours only (abandoned, closed, rehabilitated), each with a text label.
- Every value a user can see is traceable to a source row in one click.
- Filters live in the URL hash so a view can be shared.
- Loading, empty and error states are explicit text, never a blank panel.
- Narrow screens: map on top, list below, no horizontal scroll.
- The safety notice (old workings are dangerous; positions can be wrong) stays visible.
- Attribution for every contributing source is shown on the Sources screen and in
  the footer link; this is a licence condition, not decoration.

At national scale (order of 100,000 gold sites) switch the map source to MapLibre
clustering (`cluster: true`); nothing else changes.

## 9. GitHub Actions

| Workflow | Trigger | Does | State |
|---|---|---|---|
| `ci.yml` | pull request, push to main | tests, checks on committed data, then a full fetch and rebuild; reports whether rebuilt Parquet is byte-identical (never fails on upstream outage) | built, ran green |
| `sync.yml` | weekly cron, manual | restore `raw/` + `.cocoindex_db/`; fetch; pipeline; gold; checks; then: clean = commit to main; drift = push `sync/<run id>` and open an issue; error = fail, no commit | built, **not yet run** (needs to be on main) |
| `pages.yml` | push to main | publish `site/` with `data/` copied in to GitHub Pages | to build |

To build in Actions hardening (T5): labels (`drift`), an issue when sync fails twice
running, optional raw snapshot as a release asset, the Pages workflow.

Cost: no LLM calls. One CI run took about one minute of runner time for one source.

## 10. What was kept from Quinten, and what was cut

Kept: per-source configuration and naming (`au_<state>_<dataset>`); checksum change
detection; a per-source ontology, now the manifest schema plus the mapping file;
confidence on every mapping line; provenance on every record; raw values kept beside
normalised ones; human pinning.

Cut, with reasons:

- **LLM-derived ontologies and the evolutionary loop** (discovery, reconciliation,
  consolidation, cascade, re-mapping). In Quinten they produced mappings that no code
  ever executed. A reviewed YAML file per source does the job.
- **The three-layer ontology** (Quintessence, Quintosphere, source ontology) and the
  facet system. Replaced by one fixed silver schema.
- **Six of seven feature types** (tenement, drill hole, sample point, geological unit,
  structural feature, mine working). AMA v1 has one entity: the site. Individual
  shafts and openings (VIC shafts, WA WABMINES, QLD mine openings) are a later layer.
- **Postgres, Drizzle, pgvector, Inngest, quotas in the database, GeoGPT.**
- **KML/KMZ generation.** Anyone can produce it from the Parquet with one query.
- **Tenements.** Not needed to identify legacy sites.

## 11. Rules for implementers

Do:

- Run `uv run pytest -q` and `uv run python -m ama.checks` before every commit.
- Add a source by adding a catalogue entry, a mapping file and committed data; add
  code only if a fetch kind or mapping op is missing.
- Profile real data before writing a map: list every distinct value with counts.
- Record what you fetched, counts included, in the pull request description.

Do not:

- Do not add a database, a server, a JS build step, a framework or Git LFS.
- Do not call an LLM from `src/ama` or from a scheduled workflow.
- Do not write Parquet except through `transform.to_parquet`.
- Do not use the clock, randomness or unordered iteration in anything that reaches a
  data file.
- Do not edit files under `data/` by hand; regenerate them.
- Do not change `schema.py`, existing `priority` values, existing `buckets`, or
  existing pinned mapping lines without the lead's sign-off in the pull request.
- Do not weaken, skip or delete a test to get green.
- Do not commit data for a source until its licence is recorded in SOURCES.md with a
  link and `redistribute: true` is justified there.
- Do not bypass TLS verification or bot protection to reach a source; record it as
  blocked instead.
- Do not put secrets, tokens or personal details in the repository.

## 12. What was actually run (2026-12-13)

- `ama.fetch au_sa_mindep`: 8,865 features served, 8,841 rows kept, 8,801 sites.
  A second fetch reported `changed=false` and left the manifest untouched. During
  the session the SARIG server returned HTTP 502 for several minutes; the fetcher
  retried, failed cleanly and left existing data alone.
- `ama.pipeline`: first run 8 buckets added; second run 8 unchanged; after deleting
  `.cocoindex_db` 8 added again. All three produced identical SHA-256 for every file
  under `data/`.
- `ama.gold`: 4,510 legacy sites (3,770 abandoned, 611 rehabilitated, 129 closed).
- `ama.checks`: 0 errors, 0 drift. `pytest`: 13 passed.
- GitHub Actions `ci` on the pull request: green; it fetched SARIG from the runner,
  rebuilt everything and the rebuilt Parquet was byte-identical to the committed files.
- Static page: loaded in headless Chromium, showed 4,510 sites, filtered to 4 with
  commodity CU and the text "burra", opened a site with its source row. No console
  errors. Screenshot: `docs/img/slice-ui.png`.

Not run or not built: `sync.yml` (cannot run until merged to main); Pages deploy;
the `arcgis` and `csv_zip` fetch kinds; cross-source resolution; every screen except
the Atlas and the site panel.
