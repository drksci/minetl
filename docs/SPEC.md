# AMA golden spec

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) proposes to replace the pipeline and storage parts of this
> document: sections 1, 3 (layer names and paths), 5, 8.1 and 11, and the layer names wherever they occur
> (bronze, silver, gold become source, harmonised, registry; D91). Its section 19 lists exactly what. Until its
> tasks merge, this document describes what runs.

**Status:** v2, authoritative. Code and tasks follow this document; where code and spec
disagree, fix one of them in the same pull request. Decisions and how to reverse them
are in [DECISIONS.md](DECISIONS.md).

**How the brief was read.** "The golden" is this document set: the reference
architecture, data design and UX for the Abandoned Mines Atlas. "Economic dev" is
economical development: implementation is delegated to cheaper models working from the
spec ([DELEGATION.md](DELEGATION.md)). There is no mining-economics analysis in scope.

AMA is a harmonised, open dataset and atlas of **mine sites and mineral occurrences**,
built from government open data. It ingests every record a source provides, whatever
its status. "Abandoned" is a view: the `is_legacy` flag (closed, abandoned or
rehabilitated) and the default filter in the atlas. It starts with Australia and is
structured so that another country is configuration, not code (section 3.1). It replaces
Quinten's Next.js + Postgres + Inngest + LLM stack with Python, CocoIndex, Parquet
files and GitHub Actions.

Companion specs, each read only by the tasks that need it:

| Document | Covers | State |
|---|---|---|
| this file | pipeline, layout, schemas, resolution, storage port, licences, rules | sections 1 to 6 built and run |
| [SPEC-PIPELINE.md](SPEC-PIPELINE.md) | proposed successor to the pipeline and storage parts of this file: stages and names, connectors, CocoIndex, the Hugging Face estate, editions, the scheduled Job, enrichment and the site dossier | design, 2026-12-21; not built |
| [SPEC-DEPLOY.md](SPEC-DEPLOY.md) | the web app at `drksci.com/dossier-ama`, design-system integration | static build run locally; not deployed |
| [SPEC-ANALYSIS.md](SPEC-ANALYSIS.md) | per-site terrain, hydrology and imagery products | design; one-site prototype |
| [SPEC-3D.md](SPEC-3D.md) | the north star: per-site 3D models with provenance | design only |
| [SPEC-PROSPECTING.md](SPEC-PROSPECTING.md), [prospecting/VISION.md](prospecting/VISION.md) | explainable prospectivity, access and hazards; product vision and mockups | design only |
| [SPEC-EXPORT.md](SPEC-EXPORT.md) | "Send to..." bundles for mapping apps and devices | design only |
| [CARTOGRAPHY.md](CARTOGRAPHY.md) | basemap, styles, print pipeline, design review checklist | guidance |
| [SPEC-MAPS.md](SPEC-MAPS.md) | drksci, the publishing imprint for prospecting maps at `/dossier-goldspur`; identity, editions, mockups | design only |
| [SPEC-PUBLICATIONS.md](SPEC-PUBLICATIONS.md) | goldfield guides and regional volumes as PDF, EPUB and web | design only |
| [SPEC-CARDS.md](SPEC-CARDS.md) | a generated card for every site, map, book, model and dataset | design only |
| [SPEC-VERSIONING.md](SPEC-VERSIONING.md) | version identity per analysis component, stamps on every output, run records, re-analysis and compare | design only |
| [SPEC-INTEREST.md](SPEC-INTEREST.md) | ordering sites by notability; what the data supports; model and behaviours | design; data profiled |
| [SPEC-PERMALINKS.md](SPEC-PERMALINKS.md) | permanent URLs, on-request pages, redirects, sitemaps, what is indexable | design only |

Section 14 says exactly what has been run.

## 1. Architecture

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 1: new layer names, the Hub as the store, and
> rule 3 below ("CocoIndex state is a cache") withdrawn (D94, D96). Rule 4 ("anything a model proposes lands as a file a
> human approves") is superseded by D112: vocabulary and mapping changes are applied automatically when
> acceptance checks pass and are reviewed afterwards (SPEC-PIPELINE section 12.4).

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
data/gold/sites/<country>/<admin1>.parquet + site_members    the golden records  committed
      │  ama.checks     (drift and quality; decides commit / issue / fail)
      ▼
site/ (static page, DuckDB-WASM reads data/gold over HTTP; deployed per SPEC-DEPLOY.md)
```

Design rules that explain most decisions:

1. **Git is the database.** Committed Parquet is the only durable state. There is no
   server and no Postgres. Readers use DuckDB (CLI, Python or WASM) on the files.
2. **Every step is deterministic.** Same inputs give byte-identical Parquet, so an
   unchanged upstream produces no git diff and a lost cache costs only CPU.
3. **CocoIndex state is a cache, never a source of truth.** `.cocoindex_db/` can be
   deleted at any time.
4. **No LLM in the scheduled path.** Mappings are YAML files reviewed in pull requests.
   Anything a model proposes lands as a file a human approves (section 6.4).
5. **Nothing assumes a country.** Country, region, bounding box and coordinate
   conversion all come from the catalogue.
6. **Every row says where it came from and under what licence.**
7. **Source fidelity.** Bronze keeps every source row and column under its source name.
   Silver keeps the raw value beside every normalised value (`status_raw`, ...).

## 2. File tree

```
catalog/countries.yaml            countries covered: name, bbox, priority band
catalog/sources/<iso2>.yaml       one file per country, one entry per source (section 4)
catalog/mappings/<source>.yaml    source -> silver mapping (section 6)
catalog/ontology/<name>.yaml      the universe of discourse: controlled vocabularies (section 6.3)
catalog/ontology/attributes.yaml, derivations.yaml   the attribute registry and the derivation rules (SPEC-UOD.md; not vocabularies)
catalog/pins/merges.yaml          human merge/split overrides (section 7; not yet present)
catalog/storage.yaml              layer -> storage location (section 8)
src/ama/config.py                 paths, catalogue loaders
src/ama/fetch.py                  mirror + manifest; FETCHERS by kind
src/ama/transform.py              pure functions raw -> bronze, raw -> silver
src/ama/pipeline.py               CocoIndex app
src/ama/schema.py                 SILVER, GOLD_SITES, GOLD_MEMBERS, enums (the base columns plus the registry's companions)
src/ama/values.py, attributes.py  the value model: provenance codes, confidence arithmetic, registry, companions, basis and coverage (SPEC-UOD.md)
src/ama/gold.py                   resolution + survivorship
src/ama/store.py                  the storage port (fsspec)
src/ama/licences.py               generates docs/LICENCES.md and data/gold/sources.json
src/ama/checks.py                 drift and quality checks
data/manifests/<source>.json      hash, counts, source schema
data/bronze|silver/<source>/bucket-NN.parquet
data/silver_features/<source>/bucket-NN.parquet   silver of `entity: feature` sources (section 9)
data/gold/index.json, sources.json, site_members.parquet, points/{legacy,all}.json
data/gold/sites/<country>/<admin1>.parquet
data/gold/features/<country>/<admin1>.parquet     workings and hazards, linked to sites (section 9)
catalog/pending/                  (when present) sources not ready to build; inert, read by no loader
site/index.html                   the explorer's markup (rendered by the app's /dossier-ama-explore route); site/data -> ../data (symlink)
apps/web/                         the app (SPEC-APP): TanStack Start on one Worker with static assets
apps/web/wrangler.jsonc           the Worker's configuration, routes in env.production
src/ama/pages.py                  writes apps/web/public/ from gold, site/ and catalog/dossiers.yaml
tests/test_transform.py, test_fetch.py   unit tests
tests/test_data_contract.py       acceptance tests over committed data, all sources
.github/workflows/ci.yml, sync.yml, deploy.yml
LICENSE, LICENSE-DATA, NOTICE, CITATION.cff
docs/                             specs, DECISIONS.md, LICENCES.md (generated), research/
```

Commands (all from the repo root, all idempotent):

```
uv sync
uv run python -m ama.fetch [source ...]   # exit 3 if any source failed
uv run python -m ama.pipeline             # exit 1 on component error, 2 on state guard
uv run python -m ama.gold
uv run python -m ama.licences             # regenerate LICENCES.md and sources.json
uv run python -m ama.checks               # exit 1 on ERROR; writes drift-report.md
uv run pytest -q
python3 -m http.server -d site 8000       # then open http://localhost:8000/
```

## 3. Data layout and limits

> **Proposed successor (2026-12-21, not built):** layer names and paths are in [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 2 (D91); schemas,
> buckets, Parquet writing, coordinates and identifiers below are unchanged.

| Layer | Path | Grain | Sort | Schema |
|---|---|---|---|---|
| raw | `raw/<source>/bucket-NN.ndjson` | source row | native id, then canonical JSON | `{"id","geometry":[lon,lat]\|null,"properties":{}}` |
| bronze | `data/bronze/<source>/bucket-NN.parquet` | source row | as raw | `_source_id,_native_id,_lon,_lat` + every source field |
| silver | `data/silver/<source>/bucket-NN.parquet` | one per (source, native id) | `site_uid` | `schema.SILVER` |
| gold | `data/gold/sites/<country>/<admin1>.parquet` | one per real-world site, any status | `ama_id` | `schema.GOLD_SITES` |
| gold | `data/gold/site_members.parquet` | one per (site, member) | `ama_id, site_uid` | `schema.GOLD_MEMBERS` |
| silver (features) | `data/silver_features/<source>/bucket-NN.parquet` | one per (source, native id) | `feature_uid` | `schema.SILVER_FEATURES` |
| gold (features) | `data/gold/features/<country>/<admin1>.parquet` | one per feature | `feature_uid` | `schema.GOLD_FEATURES` |

`data/gold/index.json` lists the gold site files with row counts, because HTTP readers
cannot list a directory. Sites from a national source that have no region (none reported) are in
`sites/<country>/_.parquet`.

`index.json` also carries `extent` (`[west, south, east, north]` of every site inside a
catalogued country) and `points` (`points/legacy.json` and `points/all.json`): parallel
arrays `id` (the `ama_id` without its `AMA-` prefix), `lon`, `lat` (5 decimals), `s` (index
into `status`) and `r` (index into `regions`), sorted by id. The UI fits the map to `extent`
and draws `points/legacy.json` before it loads the query engine. Sites a national source
lists outside every catalogued country (91 today, with null `country`) are in the Parquet
but not in `extent` or the point files, and the UI shows them only when "Outside catalogued
countries" is chosen. `tests/ui_smoke.mjs` asserts the opening view and the time to first
points; `tests/test_data_contract.py` asserts the files.

**Buckets.** A source's rows are split into `buckets` files by
`crc32(native_id) % buckets`. A bucket is the unit of CocoIndex memoisation and of git
diffs: one changed record rewrites one small file. Choose `buckets` as the power of two
that gives 1,000 to 2,500 rows per bucket. Changing `buckets` rewrites every file of
that source, so set it once.

**Parquet writing.** Only `transform.to_parquet` writes Parquet (zstd, pyarrow pinned
by `uv.lock`). A pyarrow upgrade may change bytes once; do it in its own pull request.

**Size limits.** Hard cap 25 MB per file (tested); GitHub's own limit is 100 MB.
Measured with three sources: 33,682 bronze rows = 4.2 MB, 33,642 silver rows = 2.6 MB,
gold = 2.6 MB; about 125 bytes per bronze row and 77 per silver row. Planned Australian
volume, from the counts in SOURCES.md: about 140,000 site rows and 230,000 feature rows
(shafts, pits, dumps), so roughly 50 MB bronze and 30 MB silver in the working tree.
That is arithmetic on measured density, not a measurement, and it excludes tenement
polygons, which have not been sized. **No Git LFS** (it breaks plain HTTP reads and has
bandwidth quotas). When a layer outgrows git (global bronze, tenement polygons, any
raster), it moves to object storage through the storage port (section 8) by
configuration; silver and gold stay in git as long as they fit. If history exceeds about
1 GB, snapshot `data/` to a release asset and squash the data history; that is a manual,
owner-approved operation.

**Raw is not committed.** It is reproducible from upstream and doubles the size.
Section 9 lists an optional release-asset snapshot for audit.

**Coordinates.** `lon`/`lat` are geographic degrees in a WGS84-compatible frame. A
source's modern national datum (GDA94, GDA2020, NAD83, ETRS89) is passed through
unchanged, since these differ from WGS84 by about two metres at most, below every
source's stated accuracy, and `coord_crs_src` records what the source used. Older
datums (AGD66, NAD27, ED50) must be transformed in the fetcher. Zoned projected
coordinates are converted with pyproj using `coords.epsg_base + zone` from the catalogue.

**Identifiers.**
- `source_id`: `<iso 3166-1 alpha-2>_<region or nat>_<dataset>`, lower case, globally unique
  (`au_sa_mindep`, `au_nat_mineview`, `nz_nat_...`).
- `site_uid`: `<source_id>:<native_id>`. Never reused, never renumbered.
- `ama_id`: `"AMA-" + base32(sha1(anchor_site_uid))[:10]` where the anchor is the
  cluster member with the lowest `priority`, ties broken by smallest `site_uid`.
  Within a country, new sources always get a larger `priority` number than existing
  ones, and each country has its own priority band, so adding a source or a country
  never changes an existing `ama_id`.

### 3.1 Adding a country

1. Add it to `catalog/countries.yaml` (name, bounding box, priority band).
2. Create `catalog/sources/<iso2>.yaml` with its sources and `catalog/mappings/` files.
3. If a source needs an older datum transformed or a new fetch kind, add that to
   `fetch.py` with tests.

Nothing else changes: paths, ids, the gold partitioning, the checks and the UI filters
are keyed by `country` and `admin1` (ISO 3166-2). Commodity codes stay per source until
a cross-source code list is built (not in v1). The status enum is country-neutral.

## 4. Source catalogue entry

```yaml
au_sa_mindep:
  title: SA Mines and Mineral Deposits (SARIG MINDEP)
  publisher: Geological Survey of South Australia, Department for Energy and Mining
  country: AU                 # ISO 3166-1 alpha-2; must match the file name
  admin1: AU-SA               # ISO 3166-2, or null for a national source
  entity: site                # site (default) | feature | tenement  (section 9)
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
  licence_evidence: inferred  # confirmed = publisher's own statement read; inferred = not
  licence_statement: "..."    # what was read, in one or two sentences
  licence_statement_url: https://...
  licence_checked: 2026-12-13
  licence_conditions: [attribution]   # attribution | share-alike | non-commercial | no-derivatives
  status_available: true      # optional; false when the source has no status field
  native_id_last_segment: false   # optional; true when ids are URIs and the last segment is unique
  min_in_bbox: 0.99           # optional quality floors (share of rows inside the country box,
  min_named: 0.9              #   share with a name); lowering one needs a written *_reason
  attach_only: false          # optional; true for a supplementary layer over another source (section 7)
  site_ref_source: au_x_y     # optional, features: the site source whose native ids `site_native_ref` holds (section 9)
  redact_emails: true         # optional: the fetcher replaces e-mail addresses in values by "[email removed]" (section 13)
```

`config.sources()` returns the site sources only (`entity` absent or `site`; what resolution and
`tests/test_data_contract.py` see); `config.feature_sources()` the `entity: feature` ones;
`config.all_sources()` every source (fetch, pipeline, licences and checks use it).

Fetcher contract: `FETCHERS[kind](src: dict) -> list[dict]`, each item
`{"geometry": [lon, lat] | None, "properties": {source_field: json_scalar}}`. The
fetcher does paging, retries and coordinate conversion only. It must not rename, drop,
add or clean fields. The converted position is the record geometry, which mappings read
through the reserved names `_lon` and `_lat`.

| kind | Extra keys | Behaviour |
|---|---|---|
| `wfs` (built) | `type_name`, `page_size` | WFS 2.0 GeoJSON, `sortBy=native_id`, `startIndex` paging |
| `arcgis` (built) | `page_size` | layer `/query`, `where=1=1`, `outFields=*`, `outSR=4283`, `orderByFields=native_id`, `resultOffset` paging until `exceededTransferLimit` is absent |
| `csv_zip` (built) | `member`, `encoding`, `coords` | download zip, read one CSV, all values as strings, empty string to null; `coords: {lon:, lat:}` or `{easting:, northing:, zone:, epsg_base:, to_epsg:}` |

The manifest `data/manifests/<source>.json` holds `content_sha256`, `rows`, `sites`, `fetched_rows` and `reported_rows` (the service's own count: ArcGIS `returnCountOnly`, WFS `numberMatched`, or the download's parsed rows; a fetch fails if they differ, unless the catalogue entry has a written `count_mismatch_reason`),
`extra_rows_sharing_native_id`, per-bucket hashes, `schema` (field to
`int|float|bool|string|null`), and the previous schema and row count. It is rewritten
only when content changes.

Upstream quirk found in the slice: SARIG repeats a deposit number once per commodity
species (8,865 rows served, 24 exact duplicates dropped, 8,841 kept, 8,801 distinct
ids). Bronze keeps the repeats; silver collapses them and sets `source_rows`.

## 5. CocoIndex app

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 4: extraction becomes a component, the state
> guard is replaced by `component_selector` and a deletion preview, and state is archived per edition (D96).

Verified against CocoIndex 1.4.0 (v1 API). `src/ama/pipeline.py` is the whole app:

- `@coco.lifespan` sets `db_path = .cocoindex_db` and provides the `raw_dir` and
  `data_dir` context keys (context keys keep absolute paths out of memo keys, so a
  cache restored on another machine still hits).
- `app_main` (not memoised) mounts one `localfs` directory target on `data/`, then for
  each source walks `raw/<source>/bucket-*.ndjson` and calls
  `coco.mount_each(coco.component_subpath(source_id), process_bucket, files.items(), source_cfg, target)`.
- `process_bucket` is `@coco.fn(memo=True, version=PIPELINE_VERSION)`. It declares two
  files, the bronze and silver Parquet for that bucket.
- `source_cfg` is a JSON string of the source's manifest schema, mapping and catalogue
  provenance (country, admin1, licence). It is an argument, so editing a mapping re-runs
  exactly that source's buckets.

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
| `lon`, `lat` | double | section 3; null when the source has none (such rows stay out of gold) |
| `coord_crs_src` | string | e.g. `EPSG:7844` |
| `coord_accuracy_m` | double | source-stated horizontal accuracy |
| `discovery_year` | int32 | |
| `has_production`, `has_resource` | bool | source records production / a resource estimate |
| `description` | string | |
| `country`, `admin1`, `licence` | string | from the catalogue entry, never from the mapping |
| `admin1_reported` | string | optional mapping target: the region (ISO 3166-2, a code of `catalog/countries.yaml`) a national source's own state column names, through the `lookup` op; null when the column is missing, blank or unmapped. The resolver never reads it (section 7) |
| `source_rows` | int32 | bronze rows collapsed into this site |
| `row_hash` | string | 16 hex of sha256 over those bronze rows |

**Companion columns (SCHEMA_VERSION 6, SPEC-UOD.md section 4.4).** After the columns above, every attribute
of the registry (`catalog/ontology/attributes.yaml`) has `<id>__provenance`, `<id>__confidence` and `<id>__basis`
(gold sites also `__member`; `__note` where the attribute declares `note_kinds`) in silver, gold and the feature
tables. `schema.SILVER`, `GOLD_SITES`, `SILVER_FEATURES` and `GOLD_FEATURES` are the base columns plus these; the
base columns, their order and their values are unchanged. `data/gold/` gains `attributes.json`, `basis.json` and
`coverage.json`, listed in `index.json`.

**Model columns (SCHEMA_VERSION 9, SPEC-MODEL.md 9.2).** Gold sites append, after `licences` and before the
companions, `has_resource` and one column per site attribute of the canonical model that `catalog/model/attributes.yaml`
declares with `gold:` (`schema.model_fields()`, registry order; `attributes.registry()` appends them to the ontology
registry, so `attributes.json` carries them). An attribute the model carries but gold does not names why (`omit:`
view, display_only, relation, record) and where it is shown. Values come from the full compatibility silver
(`data/silver_full/`, `schema.SILVER_FULL`); a source that is not re-expressed leaves them unknown. The mapping lines
and rules they rest on are committed in `data/silver_full/bases.json` and listed in `basis.json`.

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
constants: {coord_crs_src: "EPSG:7844"}
maps:
  status: {Abandoned: ABANDONED, Ceased: CLOSED, ...}
```

- Ops: none (copy, strings trimmed, empty to null), `split` (with `sep`), `map` (with
  `map`), `lookup` (like `map`, but a value without an entry is null and the map is not tied to an enum; used for `admin1_reported`), `yn` (`Y`/`N` to bool), `int`, `float`, `upper`, `join` (`from` is a list; every non-blank value in order, joined by `sep`; null when there is none). `from:` may be a list meaning first
  non-null, and may be `_lon` or `_lat` for the record geometry. Each new op needs a unit
  test in `tests/test_transform.py`.
- Required targets: `name, status, status_raw, lon, lat`; required constant:
  `coord_crs_src`. Unmapped silver columns are null.
- `confidence` is assigned by the author from evidence (1.0 = checked against the data
  and the publisher's documentation; below 0.8 = guess, say why in a comment). It is
  not a model's self-report. `pinned: true` means a human approved the line; automated
  proposals must not change pinned lines.
- Every distinct source value of a mapped field must be a key in the map (tested). An
  unknown value at sync time becomes `UNKNOWN`/null, is reported as drift, and opens an
  issue; it never silently disappears because `*_raw` keeps it.

### 6.3 The universe of discourse

The full design of the universe of discourse (entities, the attribute registry, and the value
model in which every value carries provenance and confidence) is [SPEC-UOD.md](SPEC-UOD.md)
(D77). This section lists the vocabularies it uses.

`catalog/ontology/` holds the controlled vocabulary that every source is harmonised
into and every rule refers to. It carries over the useful core of Quinten's canonical
ontology: the vocabularies, without the machinery that tried to derive them with a
language model.

| File | Terms | Used by |
|---|---|---|
| `site_status` | AMA's nine statuses, each with its Quinten equivalent and whether it is legacy | silver `status`; tested equal to `schema.STATUS` |
| `site_kind` | 11 terms (version 2): mine, quarry, workings, treatment, deposit, prospect, occurrence, area, infrastructure, other, unknown; each has a `worked` flag | silver and gold `site_kind` (A1.4); keeping non-mine rows out of ranking |
| `size_class` | a five-step ladder with the basis each source grades on | interest (SPEC-INTEREST) |
| `working_type`, `working_category` | 89 working and feature types (version 2) in seven groups (shaft, adit, stope, open pit, trench, costean, dump, tailings, battery ...). Every term has a `realm` | the features layer; interest; hazards; 3D elements; `working_types` and `working_realms` (A1.4) |
| `working_realm` | 5 terms (version 1): underground, surface, infrastructure, exploration, other | separates underground from surface workings (the D74 `workings` scale) |
| `working_status`, `mining_method`, `deposit_type` | ported as they were | features, cards, deposit models |
| `mining_era` | ported, plus year bounds (version 2) | `era`, derived from `discovery_year` |
| `commodity` | 106 commodities by symbol (version 2: 98 plus 8). Each has a `group`, and optional `aliases`; `compound_aliases` map a name to several terms | cross-source commodity harmonisation (`commodity_symbols`) |
| `commodity_group` | 10 groups (version 1): precious, base, ferrous, tech, mineral sands, energy, gemstones, industrial, construction, other | `commodity_groups`; the commodity facet |
| `occurrence_status` | Quinten's original status list | lineage only |

Versions: from A1.4 every vocabulary file has an integer `version`, bumped when terms are
added. Terms are never removed or renamed. A mapping's `harmonise:` block names the
vocabulary version its rules were reviewed against (docs/SPEC-ONTOLOGY.md section 2).

Rules: a mapping's `maps` may only produce terms that exist in the ontology (tested for
status); terms are added, never renamed or repurposed; a source value with no fitting
term maps to `OTHER` and is reported, not forced.

**Commodity harmonisation is the first gap this exposes.** Measured against the
`commodity` vocabulary, the share of source commodity codes that are already canonical
symbols is 89% for Queensland, 76% for Western Australia, 63% for South Australia and
9% for the Northern Territory (which gives names such as GOLD). The rest are
state-specific codes (gravel, sand, limestone, heavy minerals). Task O1 adds a
per-source commodity map and a canonical `commodity_symbols` column, keeping the source
codes beside it.

### 6.4 Where a model may help

Not in the scheduled workflow. A new source's mapping is written by the implementing
agent or a person and reviewed in a pull request. If an in-repo proposer is wanted
later it is a manual `workflow_dispatch` job that writes
`catalog/mappings/<source>.proposed.yaml`, makes one call per (source, schema
fingerprint), sets `max_tokens`, and aborts above `AMA_LLM_MAX_USD` (default 1.00). The
only secret would be `ANTHROPIC_API_KEY`, held in Actions secrets. v1 needs no secrets.

## 7. Gold: the golden-record entity layer

Built (task T3): `src/ama/gold.py` resolves every silver row with coordinates into sites;
`docs/resolution-report.md` gives the counts and review samples and is regenerated by
`python -m ama.gold --report docs/resolution-report.md`.

**Input.** All silver rows with coordinates, from all sources, whatever their status.

**Candidate pairs.** Rows from different sources within 500 m (grid-cell blocking on
0.01 degree cells plus enough neighbouring cells to cover the radius at the row's
latitude, then haversine). `name_exact` searches its own 5 km radius the same way.

**Match rules**, strongest first. Each pair keeps only its strongest rule.

| Rule | Condition | Score |
|---|---|---|
| `pin` | pair listed under `merge` in `catalog/pins/merges.yaml`; any distance | 1.0 |
| `xref` | one row carries the other's native id in a declared cross-reference field; any distance, different sources only | 1.0 |
| `name_exact` | identical normalised names of at least 6 characters, distance ≤ 5 km, exactly one row from a national source (catalogue `admin1` null), and no other row of the regional row's source has that normalised name within 5 km of the national row | 1.0 |
| `name_geo` | name similarity ≥ 0.92 and distance ≤ 500 m, or ≥ 0.85 and ≤ 100 m with a shared commodity code when both rows have codes (if either has none, no code is needed) | similarity |

A cross-reference field is declared in the referring source's mapping file:
`xref: [{from: <bronze field>, source: <other source_id>, sep: ";"}]` (`sep` optional).

Name similarity is the maximum Jaro-Winkler over all name and alt-name pairs after
normalising: upper case, strip accents and punctuation, drop the tokens `MINE, MINES,
PROSPECT, WORKINGS, SHAFT, NO`. **Qualifier guard** (every name rule): a name's
qualifiers are its tokens `NORTH, SOUTH, EAST, WEST, CENTRAL, UPPER, LOWER, NEW, OLD,
EXTENDED, DEEPS`, the roman numerals `I` to `X` as whole tokens, and every run of
digits. Two names whose qualifier sets differ are not compared, so `Marvel Loch` never
matches `Marvel Loch North`. The thresholds are starting values; the report gives match
counts per rule and a review sample so the owner can tune them.

**Clustering.** Process edges by descending score, then rule order above, then distance,
then `site_uid`s. Union two clusters unless the result would hold two rows of the same
source (a source's own rows are distinct sites unless pinned) or two rows whose `admin1`
values are both non-null and different (a cross-border duplicate needs a pin). Pairs
under `split` in the pins file are never merged, even through a chain of other edges.

**Region and source guard** (D73). A row from a regional source (catalogue `admin1` set) is
absorbed into a site only when the anchor is from a different source and has strictly higher
priority (lower number), and the site holds no different non-null region. A national anchor
has `admin1` null and may keep absorbing regional rows, as it does today. Cross-region
absorption and same-source joins are forbidden except by pin.
`tests/test_gold.py::test_committed_gold_respects_the_region_guard` asserts this on the
committed data.

**Attach-only sources** (catalogue `attach_only: true`; only `au_vic_mineralp`). A supplementary
layer must not retire or move any existing id, so its rows are resolved in a second pass,
after every other row is clustered. Each row joins at most one existing site, by its best
edge that passes the guards above (and whose anchor has strictly higher priority, so the
anchor never changes); it never bridges two sites, never pulls a site in through another
attach-only row, and a row with no accepted edge is its own site. Candidate edges are tried in
this order: rule strength (`pin`, `xref`, `name_exact`, `name_geo`), then score (higher
first), then distance, then the target site's anchor priority, then the anchor's `site_uid`,
then the row's own `site_uid`. An ordinary member's `match_rule` and score are credited only
from first-pass edges, so an attach-only row never changes how another member is described.
`tests/test_gold.py::test_attach_only_sources_change_nothing_else` proves on the committed
data that, with those rows removed, gold's (`ama_id`, `site_uid`, `is_anchor`, `match_rule`)
are exactly the committed ones.

**Survivorship.** Members are ordered by (`priority`, `site_uid`); the first is the
anchor. Each scalar gold column takes the first non-null value in that order, except
that `lon`, `lat` and `coord_accuracy_m` all come from the anchor: a position and its
stated accuracy are one fact. `status` takes the first value that is not `UNKNOWN`.
List columns are the sorted union. `discovery_year` is the minimum, `has_production` is
true if any member says so.

**Inclusion.** Every cluster is in gold. `is_legacy` is true when the surviving `status`
is `CLOSED`, `ABANDONED` or `REHABILITATED`. `country` and `admin1` come from the anchor,
so a site anchored on a national source has a null `admin1` unless its source reports one (below; otherwise file `sites/<country>/_.parquet`).
A site anchored on a national source takes `admin1` from the anchor's `admin1_reported` when its
mapping provides one (`coalesce(anchor.admin1, anchor.admin1_reported)`, gold assembly only: matching, merges and ids
never see it); without one it stays unplaced. Placing the rest needs a boundary dataset (follow-up).

**Provenance.** `site_members` has one row per member with `match_rule` and
`match_score`; the anchor's own row is `self` with score 1.0, every other member is
credited with its strongest accepted edge. The UI shows it on every site.

## 8. Storage port

Git and Parquet are the default, not a hard-wired assumption. All reads and writes of
data layers go through one narrow port so a layer can move between a git checkout,
local disk, S3-compatible object storage (R2, S3, MinIO) and read-only HTTP by
configuration. Evaluation and what was tested: [research/storage-ports.md](research/storage-ports.md).

**Choice: fsspec is the bytes port.** It is the one candidate that pyarrow and
DuckDB-Python both accept directly, and it has an in-memory backend for tests. obstore
is held in reserve behind the same interface. Cut: OpenDAL, zarr/kerchunk, GDAL virtual
file systems as a general port (rasterio uses them internally for rasters), and any
home-made adapter layer. STAC is used only as the catalogue for rasters and per-site
assets (SPEC-ANALYSIS.md). CocoIndex v1 has a file target only for the local filesystem,
so the pipeline keeps writing to a local staging directory and a publish step copies
changed files through the port.

Built (task T7), in `src/ama/store.py`; gold and the licence generator already write
through it:

```python
class ObjectInfo(NamedTuple):
    uri: str
    size: int
    etag: str                      # always "sha256:<hex>" of the content

class Store(Protocol):
    def list(self, prefix: str) -> Iterator[ObjectInfo]: ...
    def exists(self, uri: str) -> bool: ...
    def read(self, uri: str) -> bytes: ...
    def read_range(self, uri: str, start: int, end: int) -> bytes: ...
    def write(self, uri: str, data: bytes, *, if_absent: bool = False) -> ObjectInfo: ...
    def etag(self, uri: str) -> str: ...
    def delete(self, uri: str) -> None: ...                              # missing key is not an error
    def resolve(self, uri: str) -> tuple[AbstractFileSystem, str]: ...   # for pyarrow / DuckDB
    def public_url(self, uri: str) -> str | None: ...                    # what a browser fetches
```

Logical URIs are `ama://<layer>/<path>` (for example
`ama://silver/au_sa_mindep/bucket-03.parquet`); manifests and indexes store these, never
hosts or absolute paths. `etag` is our own sha256 because backends disagree on what an
ETag is. `read_range` takes a half-open byte range `[start, end)`. Known limit: `list`
reads each object to hash it, which is slow on a large remote layer; a per-layer hash
manifest will replace that when the first layer moves to object storage. `catalog/storage.yaml` maps layers to locations:

```yaml
# everything in the git checkout (today)
default: {base: "file://${REPO}/data", public: "data"}
layers: {}
```
```yaml
# bronze moved to an R2 bucket: configuration only, no code change
default: {base: "file://${REPO}/data", public: "data"}
layers:
  bronze:
    base: "s3://ama-bronze"
    options: {endpoint_url: "https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"}   # keys from env
    public: "https://data.example.org/bronze"
```

Contract tests every backend must pass (`tests/test_store_contract.py`, parametrised
over `memory://` and a temporary `file://`; MinIO only when an env var opts in):

1. write then read returns identical bytes;
2. `exists` is false before and true after a write;
3. `list` returns exactly the written keys under a prefix, sorted, no directories;
4. `read_range` returns the Parquet magic at head and tail, and raises out of bounds;
5. `etag` equals the sha256, changes on overwrite, is stable on identical rewrite;
6. `if_absent=True` raises on an existing key;
7. a missing key raises `FileNotFoundError` from read, range and etag;
8. Parquet round trip through `resolve()` and pyarrow;
9. DuckDB `read_parquet` through the registered filesystem;
10. the same `ama://` URI resolves after the layer's base is swapped in configuration;
11. `public_url` follows the configured `public` base;
12. a read-only backend raises a typed error on write.

### 8.1 Hugging Face as the canonical data store

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) sections 6, 7 and 15: no mirror period, public
> repositories now, a scheduled Job instead of Actions (D92, D94).

Proposed by the owner; decided (DECISIONS D33), not built. The evaluation, with what was
read in current documentation and what was tested, is
[research/huggingface.md](research/huggingface.md).

**End state.** A Hugging Face dataset repository is the canonical home of every data
layer (bronze, silver, gold, derived products, cards, editions). GitHub keeps code,
specs, workflows, the catalogue and small test fixtures. The storage port stays the only
seam, so local disk and in-memory backends remain for tests.

| Hugging Face product | Used for |
|---|---|
| A **dataset repository** (versioned, with a viewer) | all Parquet layers and cards; each sync is one commit and one tag |
| A **storage bucket** (unversioned, S3-compatible) or a second dataset | large derived files: overlays, tile packs, map and book PDFs |

What the evaluation established:

- **Reads from a browser on another origin work.** Tested: the file URL redirects to a
  CDN that answers range requests with permissive CORS. Each range read is two hops, and
  the first counts against a per-visitor request quota.
- **Publish with one commit, not through the file-system interface.** The fsspec
  interface makes one commit per file. A sync is published as a single
  `create_commit` against the expected parent commit, followed by a tag.
- **An edition is a commit hash plus a tag.** Consumers pin the hash; Hugging Face's
  per-file sha256 is a stable content hash that matches our own.
- Limits are far above need (500 GB per file, under 100,000 files per repository).
  Free public storage is described as best-effort. A DOI can be minted, and locks the
  repository against deletion, renaming and visibility change.
- DuckDB reads `hf://` paths natively.

**How it is introduced.**

1. **Mirror** (task H1). Git stays the source of truth; after a clean sync the changed
   files are published to a **private** dataset in one commit, tagged, with a generated
   dataset card. This proves the publish path without changing CI or review.
2. **Switch** (task H2). `catalog/storage.yaml` makes Hugging Face the default base;
   the sync workflow stops committing data to `main` and publishes an edition instead
   (which replaces decision D7); `data/` in git shrinks to fixtures; CI reads the pinned
   edition. Done only after the mirror has run cleanly for several syncs.

**The web app keeps its own copy.** The Worker serves gold from its assets (later R2),
built from a pinned edition. It does not read Hugging Face at run time: if Hugging Face
were down the app would be down too, and every visitor's range reads would count
against a quota.

Conditions: a public dataset is public redistribution and has the same gate as making
this repository public (South Australia's licence is still inferred, D5). If Hugging
Face is unreachable during a sync, the sync fails with no partial edition and retries
next run. Needs a namespace and a fine-grained write token for that one repository as
the Actions secret `HUGGINGFACE_TOKEN`; neither is in place yet, so GitHub remains the working
store. The repository layout, tables, binaries, model outputs, editions and migration are
specified in [SPEC-HF.md](SPEC-HF.md), which supersedes the single-repository picture above.

**Compute.** Not needed now. Embedding about 120,000 short records needs only a CPU
runner with a small permissively licensed model. Hugging Face Jobs (billed per minute,
needs a credit balance) is the candidate for batch GPU work such as the optional
footprint job of SPEC-3D; nothing is committed to it.

GitHub release assets have no filesystem library: they are read over HTTPS and written
with `gh release upload` in a workflow step.

**Source side.** Fetchers stay thin `urllib` functions behind the `FETCHERS[kind]`
contract of section 4, which already provides fetch, a content checksum and a schema
snapshot (the manifest). OWSLib does not loop pages and pyogrio brings a 33 MB GDAL
wheel, so neither replaces enough code to earn the dependency. Kinds to add when a
source needs them: `ogcapi` (OGC API Features), `stac`, `file` (single download).

## 9. Other entity layers

v1 builds sites. Two more entities are specified so that sources for them can be added
without redesign. Each source declares `entity:` and its silver files use that entity's
schema. Gold links them to sites; they never become sites.

**Features** (`entity: feature`): individual workings and hazards such as shafts, adits,
pits, dumps and tailings (WA WABMINES, VIC shafts, QLD mine openings). Silver columns:
`feature_uid, source_id, native_id, site_native_ref, feature_type, feature_type_raw,
condition_raw, hazard_raw, remediation_status, depth_m, lon, lat, coord_crs_src,
country, admin1, licence, row_hash`. `feature_type` is one of `SHAFT, ADIT, PIT,
OPEN_CUT, DUMP, TAILINGS, COSTEAN, SUBSIDENCE, OTHER`; `remediation_status` is
`REMEDIATED, NOT_REMEDIATED, UNKNOWN`. A source value with no fitting `feature_type` is `OTHER`
(and reported; a decline is `DECLINE`, the owner names declines explicitly), a blank or unlisted remediation value is `UNKNOWN`: a blank is never read as "not
remediated", and `*_raw` keeps what the source said. Gold:
`data/gold/features/<country>/<admin1>.parquet`, with `ama_id` set from the source's own
site reference where one exists, else the nearest gold site within 250 m, else null.

Built (A1.3). Feature silver is `schema.SILVER_FEATURES` in `data/silver_features/<source>/` (the
site data contract and `gold.load_silver` read `data/silver` only, so a feature file never meets
them); `tests/test_feature_contract.py` is the same contract for feature sources. Gold is
`schema.GOLD_FEATURES`: the silver columns (without `row_hash`) plus `ama_id`, `link_rule`
(`ref`, `nearest` or `none`) and `link_distance_m`. `ref`: the catalogue's `site_ref_source`
names the site source and `site_native_ref` is a native id of it, resolved through
`site_members` (any distance). `nearest`: the closest gold site position within 250 m, ties to the
smaller `ama_id`. Features are linked after sites and members are final, so they never create,
move or retire a site: the site files are byte-identical with and without them
(`tests/test_feature_contract.py::test_features_change_no_site_file`). `index.json` gains a `features` list
(`country, admin1, path, rows, linked`); nothing else in it changes except `schema_version`.
Depth: `depth_m` is a measured depth only; `depth_min_m` and `depth_max_m` are the bounds the source states (equal to `depth_m` when measured; from a text band such as "Deep (5-10 m)" the band's bounds; an open band such as ">20 m" has no `depth_max_m`); the raw band is kept in `hazard_raw`. A feature may have a null position (`lon`, `lat`): a source whose server cannot return geometry for some rows (`kind: arcgis_gappy`, Queensland openings) is ingested attribute-complete, and the row still links by `site_native_ref`; such a row is never given a position, never reaches `nearest`, and its source's index entry has `positions_complete: false` with the count of `positions`, so a map draws a hazards layer only where positions are complete while per-site counts stay usable. Each `features` index entry carries `rows, linked, positions, positions_complete` and a `sources` list of `{source_id, rows, positions, positions_complete}`.

Hazard rule (D31, SPEC-PERMALINKS section 4): a feature has no page, permalink or sitemap entry;
it appears only as a map symbol and in exports.

**Tenements** (`entity: tenement`): polygons, so GeoParquet with WKB geometry. Not
sized; expected to be the first layer to need object storage.

Rehabilitation and hazard information lives on features (`remediation_status`,
`hazard_raw`) and in the site status `REHABILITATED`.

## 10. UX

One static site, no build step, no framework, no npm: `site/index.html` plus ES modules
if it grows. Data access is DuckDB-WASM reading `data/gold/` over HTTP. Deployment, the
`/dossier-ama` base path and the drksci design system are in SPEC-DEPLOY.md.

**Amended 2026-12-13 (D78, owner).** `apps/web/` is a TanStack Start application built with
Vite and deployed as the site's Worker with static assets; it is the only place with npm, a
JS build step or a framework, and it renders data written by Python, never computes it. The
data pipeline (`src/ama/`, `catalog/`, `data/`) keeps every rule of this section. The Worker
renders pages and serves the VIP features of D78; it holds no database of site data and
answers no public data query. Design and slices: SPEC-APP.md. Slice 1 of SPEC-APP moved the
spike into `apps/web/` and deleted it; `site/` is served unchanged as the explorer at
`/dossier-ama-explore` until slice 3.

Why DuckDB-WASM: filters are SQL, provenance needs joins across gold, members and
silver, and there is no server to run them. Cost: about 4.9 MB compressed, once, then
cached (measured from the CDN). If first load proves too slow, the fallback is a small
Parquet reader with in-memory filtering; do not start there.

| Screen | Route | Content | State |
|---|---|---|---|
| Atlas | `#/` | map of sites coloured by status; view switch (abandoned, closed and rehabilitated by default, or all sites); filters for text, status, commodity, country, region; result count; list of the first 200 matches | built |
| Site | `#/site/<ama_id>` | name, status, commodities, position with accuracy, description; **Sources** table: one row per member with source title, native id, match rule and score, licence and required attribution | built |
| Licences and sources | `#/sources` | from `data/gold/sources.json`: per source publisher, licence, how the licence was confirmed, required attribution, last fetched, row counts, the status mapping table | built |
| Data | `#/data` | file list with row counts, copy-paste DuckDB and Python snippets; the SQL box is a placeholder | built except the SQL box |
| About | `#/about` | what legacy means here, known gaps, safety notice | built |

Information design rules:

- The map and the list always show the same filtered set; the count says how many.
- Legacy statuses get a colour each (abandoned, closed, rehabilitated); every other
  status is neutral. Each has a text label.
- Every download link states the licences that apply to that file.
- Every value a user can see is traceable to a source row in one click.
- Filters live in the URL hash so a view can be shared.
- Loading, empty and error states are explicit text, never a blank panel.
- Narrow screens: map on top, list below, no horizontal scroll.
- The safety notice (old workings are dangerous; positions can be wrong) stays visible.
- Attribution for every contributing source is shown on the Sources screen and in
  the footer link; this is a licence condition, not decoration.

At national scale (order of 100,000 gold sites) switch the map source to MapLibre
clustering (`cluster: true`); nothing else changes.

## 11. GitHub Actions

> **Proposed successor (2026-12-21, not built):** `sync.yml` is replaced by a Hugging Face scheduled Job, and `deploy.yml` reads a pinned edition
> ([SPEC-PIPELINE.md](SPEC-PIPELINE.md) sections 8 and 14; D92, D100).

| Workflow | Trigger | Does | State |
|---|---|---|---|
| `ci.yml` | pull request, push to main | tests, checks on committed data, then a full fetch and rebuild; reports whether rebuilt Parquet is byte-identical (never fails on upstream outage) | built, ran green |
| `sync.yml` | weekly cron, manual | restore `raw/` + `.cocoindex_db/`; fetch; pipeline; gold; checks; then: clean = commit to main; drift = push `sync/<run id>` and open an issue; error = fail, no commit | built, **not yet run** (needs to be on main) |
| `deploy.yml` | push to main, pull request | build `dist/dossier-ama/` and publish to Cloudflare Workers; skipped when the Cloudflare secrets are absent | built; build step run locally, deploy **not run** (no credentials) |

To build in Actions hardening: labels (`drift`), an issue when sync fails twice running,
optional raw snapshot as a release asset.

Secrets, all optional and all in GitHub Actions secrets, never in the repository:
`CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (deploy); later `R2_ACCESS_KEY_ID`,
`R2_SECRET_ACCESS_KEY` and `R2_ACCOUNT_ID` (object storage) and `ANTHROPIC_API_KEY` (only
if the optional mapping proposer of section 6.4 is built).

Cost: no LLM calls. One CI run took about one minute of runner time for one source.

## 12. What was kept from Quinten, and what was cut

> **Proposed amendment (2026-12-21, D151, not built):** the facet returns as a declared unit in
> `catalog/facets/`, files in git with procedural executors first, without what made it fail in Quinten.
> See [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 24.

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
- **Four of seven feature types** (drill hole, sample point, geological unit, structural
  feature). AMA has sites now, with features and tenements specified in section 9.
- **Postgres, Drizzle, pgvector, Inngest, quotas in the database, GeoGPT.**
- **KML/KMZ generation.** Anyone can produce it from the Parquet with one query.


## 13. Rules for implementers

Do:

- Run `uv run pytest -q` and `uv run python -m ama.checks` before every commit.
- Add a source by adding a catalogue entry, a mapping file and committed data; add
  code only if a fetch kind or mapping op is missing.
- Profile real data before writing a map: list every distinct value with counts.
- Record what you fetched, counts included, in the pull request description.

Do not:

- Do not add a database, a server, a JS build step, a framework or Git LFS. The one exception is
  `apps/web/` as section 10 and D78 define it.
- Do not call an LLM from `src/ama` or from a scheduled workflow.
- Do not write Parquet except through `transform.to_parquet`.
- Do not use the clock, randomness or unordered iteration in anything that reaches a
  data file.
- Do not edit files under `data/` by hand; regenerate them.
- Do not change `schema.py`, existing `priority` values, existing `buckets`, or
  existing pinned mapping lines without the lead's sign-off in the pull request.
- Do not hard-code a country, region, datum, bounding box, host or absolute path in
  `src/ama` or `site/`; they come from the catalogue and the storage configuration.
- Do not weaken, skip or delete a test to get green.
- Do not commit data for a source until its catalogue entry has the licence fields of
  section 4. A source whose licence is unclear, or has share-alike, non-commercial or
  no-derivatives conditions, gets `redistribute: false`: it may be fetched and processed
  in a job but its data is never committed or published.
- Do not bypass TLS verification or bot protection to reach a source; record it as
  blocked instead.
- Do not put secrets, tokens or personal details in the repository.

## 14. What was actually run (2026-12-13)

- **Sources.** Seven: SA 8,801 sites; QLD 21,380; NT 3,461; NSW 13,811; WA 48,589;
  VIC 18,794 (no status in the source); federal 2,553. During the session the SARIG
  server returned HTTP 502 for several minutes; the fetcher retried, failed cleanly and
  left existing data alone.
- **Pipeline.** 76 buckets built by CocoIndex. For the first source, a repeat run
  (8 unchanged) and a cold-cache run produced identical SHA-256 for every data file.
- **Gold.** 117,232 source rows with coordinates resolve to 115,997 sites, 47,650
  flagged legacy. 1,235 federal rows merged into state rows; no state row merged with
  another state's. Details and a review sample: `docs/resolution-report.md`.
- **Sizes.** `data/` is 25 MB for all seven sources.
- **Checks and tests.** 0 errors, 0 drift; 110 tests pass.
- **GitHub Actions.** `ci` ran green on the pull request for the first source: the
  runner fetched SARIG, rebuilt everything and the Parquet matched the committed files.
- **Static page.** Driven in headless Chromium from the repository layout and from the
  built `dist/dossier-ama/` layout: default view and all-sites view (48,359 and 117,232 sites before merging),
  region filter, text and commodity filter, site panel with its source row. No console
  errors. Screenshots: `docs/img/t4-*.png`.
- **Delegation.** Tasks T1, T2, T4 and T7 (Sonnet) and T3 (Opus) passed their review gates after
  corrections and decisions by the lead (DELEGATION.md).

Not run or not built: `sync.yml` and `deploy.yml` on GitHub (the first needs to be on
main, the second needs Cloudflare credentials);  tenements (features: see section 9); all of
SPEC-ANALYSIS and SPEC-3D beyond what those documents say was prototyped.
