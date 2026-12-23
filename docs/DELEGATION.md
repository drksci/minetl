# Delegation plan

> **History.** Every brief here belongs to AMA (removed, D166) or to the pipeline frozen by D172; none is to be started. The
> rule for choosing a model is D154 in [DECISIONS.md](DECISIONS.md).

> Briefs name files removed in D166 (AMA's `src/ama`, `data/`, `docs/SPEC*.md`, handoffs and research); they are history at tag `ama-final` (`git show ama-final:<path>`). `SPEC-PIPELINE`, `SPEC-WATER` and `SPEC-ONTOLOGY` are now `docs/minetl/PIPELINE.md`, `WATER.md` and `ONTOLOGY.md`. The briefs of removed AMA tasks, and S1.4b, are not to be started.

The spec (SPEC.md, AMA's, at tag `ama-final`) was written once by the lead model. Implementation goes
to cheaper models, one session at a time (never two sessions on this repository at
once), each on its own branch with a draft pull request into the integration branch.
The lead reviews at each gate against the acceptance tests before the next task starts.

## Tiers

> **Rule from 2026-12-21 (D154), amended 2026-12-23, over the tables below.** Route by tier, never by version:
> **Haiku** for mechanical bulk work. **Sonnet** for coding to a clear spec, tests and lookups (the default for
> implementation). **Opus** for orchestration, review, live deploys and publishing, and cross-cutting work; it codes only
> when the task is cross-cutting or a Sonnet attempt failed. **Fable** for architecture and planning only, one agent at a
> time. Set the model explicitly whenever an agent is launched: a sub-agent otherwise inherits its parent's model. When a
> tier hits its usage limit, move the work to the next suitable tier and tell the owner. Where a row or a brief below
> gives plain coding to Opus or Fable, read Sonnet with an Opus-written brief and an Opus review.

| Tier | Use for | Why |
|---|---|---|
| Sonnet | Work with a worked example to copy and tests that decide pass/fail: fetch kinds, new sources, UI screens, workflows | The contract tests catch most mistakes; the remaining risk is judgement on status maps, which the gate reviews |
| Opus | Work where the design leaves real judgement and errors are quiet: entity resolution, raster and hydrology analysis, 3D geometry and georeferencing | A wrong merge passes every schema test; it needs a model that will measure and question its own thresholds |
| Haiku | Mechanical generation from existing files: attribution file, README | No judgement, fully checkable |
| Lead (review) | Gates, the port and schema designs, licence readings, modelling decisions | Reads diffs and evidence, does not re-implement |

**Who decides (owner, D84).** Lesser models do not plan for or direct higher ones. A relaying session passes on the
owner's words verbatim and facts it verified; delegated sessions report and propose; the lead decides.

**Routing rule (owner direction, D49 and D53).** Filter with cheap deterministic steps
first; then the cheapest model that can do the job well, named explicitly with its effort
when the worker is started; escalate only on a failed test or review, and record it.
Nothing inherits the lead's model.

| Work | Model | Effort |
|---|---|---|
| Mechanical chores: renames, formatting, registry rows, link checks, fixture updates, adapters copied from a template | Haiku | low |
| Standard implementation: adapters, workflows, tests, card plumbing, UI wiring to an agreed design, live-source surveys | Sonnet | medium |
| Hard implementation and review: entity resolution, GIS and 3D, georeferencing, evaluation design, licence readings, schema and id reviews | Opus | high |
| **Any design work**: visual and interaction design, layouts, prototypes, cartographic style, schema and API design | Opus, or the lead | high |
| Golden design, architecture decisions, final review | lead | |
| Pipeline, all tiers | rules and filters, then open models on GPU jobs | |
| Pipeline, tier 1 only | Claude Haiku in batches, Sonnet on disagreement, Opus last | |

**Audit of workers started so far (2026-12-13):**

| Task | Worker | Model, effort | Verdict |
|---|---|---|---|
| T1, T2, T4, T5, T7 | sessions | Sonnet, default | correct tier |
| T3 entity resolution | session | Opus, default | correct tier |
| M1 map module | session | Sonnet, default | correct tier; its visual choices get an Opus design review in UX2 |
| CocoIndex check, Mapbox terms, HF limits and models | sub-agents | lead's model, inherited | **over-provisioned**; Sonnet would have done |
| Document systems, ancillary sources (two), Quinten prior art | sub-agents | lead's model, inherited | **over-provisioned**; started before the rule was restated and left to finish rather than pay twice |
| Explorer prototype (UX0) | sub-agent | Sonnet, default | **under-provisioned for design**: kept for the plumbing, followed by an Opus high-effort design pass before the owner sees it |
| Weather terms, OpenSpec docs, name check | sub-agent | Sonnet, default | correct tier |

From here every start names model and effort, and this table is appended to.

**Design rule, binding on every session (owner, 2026-12-13).** Any design work is done by
Opus at high effort at the least, or by the lead: visual, interaction and user-journey
design, information architecture, map and cartographic styling, design systems and
tokens, page templates, landing and index pages, card and book layout, and choosing or
editing generated designs (for example from Stitch). Sonnet and Haiku implement an
approved design only. **If an implementation needs a design choice, it stops and the
choice goes back to the Opus high session or the lead.** This overrides any task heading
below.

Cost drivers, in order: (1) how much upstream data a session pulls into its context
(profile with DuckDB and print aggregates, never dump rows); (2) retries against slow
or flaky government servers (SARIG returned HTTP 502 for several minutes during the
slice); (3) UI iteration with screenshots; (4) for T3, reading match samples. No
dollar figures are given because none were measured.

## Order and gates

One session at a time on this repository. Each works on its own branch from
`claude/ama-foundation`, opens a draft pull request into it, and reports back; the lead
reviews at the gate, merges, and starts the next.

```
T1 done ─ T2 (sonnet) ─ G2 ─ T3 (opus) ─ G3 ─ T4 (sonnet) ─ G4 ─ T5 (sonnet) ─ G5
        ─ T7 (sonnet) ─ G7 ─ T8 (sonnet) ─ G8 ─ T9 (opus + sonnet) ─ G9 ─ T10 (opus) ─ G10
        ─ T6 (haiku), T11 (sonnet) when convenient
P1 (opus) ─ P2 (lead/opus) ─ P3 (opus) ─ P5, P6 (sonnet);  P4, P7 (sonnet) after T8 and T7
PM1, PM2 (sonnet) ─ PM3, PM4 (sonnet) ─ PM5 (haiku + opus), after the prospecting tasks they depend on
C1 (sonnet) can start now; C2, C3 follow. B1 (lead/opus) ─ B2 (sonnet) ─ B3 ─ B4 after the first sheet is published
```

Gate checklist (every gate):

1. `uv run pytest -q` and `uv run python -m ama.checks` pass on the branch; CI is green.
2. `git diff --stat` touches only the files the task names. `schema.py`, existing
   priorities, buckets and pinned lines are unchanged unless the task says otherwise.
3. Rebuild from a cold cache gives no diff under `data/`.
4. For each new source: the pull request lists every distinct status value with its
   count and its mapping, and the licence fields with the page that was read. The
   reviewer reads both, since that is where judgement lives.
5. Nothing in the "Do not" list of SPEC section 13 was done.

Extra at G3: read the review sample of matched and near-miss pairs. Extra at G4: run
the page in a headless browser and look at the screenshots. Extra at G9 and G10: check
the outputs for the fixture site against the fixture values recorded in the spec.

### Gate record

| Gate | Result |
|---|---|
| G5 (T5, Sonnet) | Passed 2026-12-13 with no corrections. Wrangler configuration and commands were checked against current Cloudflare documentation and exercised with `--dry-run` for the default and production environments; a cache-headers file is written at build; limits recorded (25 MiB per file; 20,000 files on the free plan, 100,000 paid). It found that the production environment deploys a separately named Worker and corrected the spec. After a real pull-request run failed because the Worker had never been deployed, a pull-request upload that ends in exactly that message now exits with a notice. The Worker is named `drksci-ama-dossier`, matching the owner's rename. Production deploys only by manual run from `main`. Not yet exercised: a real deploy, the sync failure-issue path, the new CI browser and lint jobs on GitHub. |
| G4 (T4, Sonnet) | Passed 2026-12-13 with no corrections. The explorer is restyled with the drksci tokens in light and dark and has the atlas (filters in the hash), site permalink with member rows, licence and required attribution, licences-and-sources, data and about routes. The smoke test passes against `site/` and against the built `/dossier-ama/` layout; the lead re-ran it and reviewed the screenshots. Follow-ups: cluster rings carry no count (no glyph source without a self-hosted basemap); the OpenStreetMap basemap stays light in dark mode; no scale bar; the SQL box on the data page is a placeholder. The first three go away with the self-hosted basemap in CARTOGRAPHY.md. |
| G7 (T7, Sonnet) | Passed 2026-12-13 with no corrections. The port is implemented on fsspec with 29 contract tests over in-memory and local backends; gold and the licence generator write through it and committed bytes are unchanged; 106 tests. The session added `delete` (gold needs it for stale files), now part of the specified protocol, and flagged that `list` hashes every object, recorded as a known limit. |
| G3 (T3, Opus) | Passed 2026-12-13 after one revision round. First pass: 965 merges, but three state-anchored ids changed through cross-border merges, and the session listed seven problems in the spec's rules. Lead decisions, implemented by the same session: no automatic merge across regions; a new exact-name rule up to 5 km when the state-side match is unique; a qualifier guard (North, numbers and similar must agree); the commodity condition applies only when both rows have codes. Result: 1,235 federal rows merged into state rows (770 by exact name, 465 by name and distance), 115,997 gold sites, 47,650 legacy, every state-anchored id unchanged, gold byte-identical on rebuild, 77 tests. Follow-ups: 459 pairs blocked only by the guard, 302 of them WA names with a bracketed number suffix that the WA mapping should strip; 69 exact-name merges are 1 to 5 km apart (mostly town and field names) and want a human sample; regions for the 1,318 unmerged federal rows need a boundary dataset. |
| G2 (T2, Sonnet) | Passed 2026-12-13 after lead decisions. WA 48,589 sites and VIC 18,794 arrived clean. NSW and the federal layer were held back by the session because they failed quality floors it was told not to edit, which was the right call. Decisions: quality floors are per-source with a written reason (NSW has 157 rows without geometry and 2,074 without a name; the federal layer lists 91 mines outside Australia, whose country is now left null); a missing source status is honestly `UNKNOWN` and no longer counts against the status map; URI ids keep only their last segment. Follow-ups: NT minor commodities need a two-field union; NSW and federal commodities are unmapped; WA attribution wording is a convention, not the publisher's text. |
| G1 (T1, Sonnet) | Passed 2026-12-13. Tests, checks and cold rebuild clean; SA bytes unchanged. Two corrections by the lead: the CSV fetcher no longer adds `longitude`/`latitude` fields (mappings read the geometry as `_lon`/`_lat`), and the contract test now accepts list-valued `from`. Follow-ups carried into T2: NT has no commodity codes mapped (`COM_MAJOR`, `COM_MINOR` need a parser), QLD maps only the main commodity, and QLD `working_type_raw` is the exposure type. |


## Ingestion build (SPEC-INGEST): layers and briefs

Owner direction, 2026-12-13: build it from the ground up, layer by layer, efficiently. One build session at a time,
Sonnet at medium effort unless a row says otherwise; each layer is one pull request into `main`, with a handoff in
`docs/handoffs/`. The lead writes the brief, reviews the diff and the evidence, and asks the parent session to merge.
A session that needs a design choice stops and asks the lead (D84).

| Layer | Scope (SPEC-INGEST sections) | Model | State |
|---|---|---|---|
| L1 Evidence | catalogue of products, adapters, access ladder, evidence store, manifests, `ama.sync`, the evidence workflow (4, 12, 13 items 1, 2, 9) | Sonnet medium | brief below |
| L2 Stage and profile | lossless stage, column profiles, relationship discovery, record ledger, generated completeness matrix (5, 13) | Sonnet medium | built in parallel with L1 against L1's fixed file layout; draft pull request `claude/l2-stage`, awaiting the lead's review |
| L3a Model design | attribute registry for the entity kinds, statement schema, Queensland mappings and reference records (6, 7, 13.2, 14) | Opus high | done: `docs/SPEC-MODEL.md`, `catalog/model/`, Queensland mappings and crosswalks |
| L3b Model build | mapping engine, canonical tables, resolution on them, views that reproduce today's gold (6 to 9) | Sonnet medium | brief below; after L2 |
| L4a The Australian catalogue | every Australian publisher's full product declared in the catalogue, discovered, and landed and staged locally to prove it (4, 10) | Sonnet medium | in review: draft pull request `claude/l4a-catalogue`; brief below |
| L4 Compiler and the rest of Australia | mapping compiler; every product of L4a mapped (7.2) | Sonnet medium builds; Opus high reviews mappings | after L3b |
| L5 Switch | the Hub as the only store, editions by lockfile, explorer and pages rebuilt (12) | Sonnet medium | proposed to be replaced by PP5 to PP9 below (SPEC-PIPELINE section 15, D94), which do not wait for L4 |
| L6 Knowledge layer | cards, Markdown twins, tools, document indexes (9, 10) | Opus high designs the card; Sonnet medium builds | after L5 |
| L7 Abroad | one non-Australian product with no schema or code change | Sonnet medium | after L6 |

Common to every brief: read `AGENTS.md`, `docs/SPEC-INGEST.md` and the sections named; branch
`claude/<layer>-<slug>` from `main`; draft pull request into `main`; `uv run pytest -q` and
`uv run python -m ama.checks` before every commit; print aggregates, never rows; check every library call against
its current documentation before using it; do not touch `tests/test_data_contract.py`, `src/ama/schema.py`,
`gold.py`, or committed files under `data/` except `data/manifests/` unless the brief says so; finish with a
handoff that says what ran, with counts, and what did not.

### L1. Evidence (Sonnet, medium)

**Goal.** The publisher's full product, landed unmodified, content-addressed and pinned, driven by the catalogue.
Nothing downstream changes: `ama.fetch`, the pipeline and gold keep working untouched.

**New files.** `catalog/products/au.yaml`; `src/ama/acquire/` (`__init__.py`, `catalog.py`, `evidence.py`,
`manifest.py`, `ladder.py`, `adapters/arcgis_service.py`, `adapters/wfs_service.py`, `adapters/package.py`,
`adapters/pinned.py`); `src/ama/sync.py`; `tests/test_acquire_*.py`; `tests/test_ingest_contract.py`;
`.github/workflows/evidence.yml`. **Changed.** `catalog/storage.yaml` (an `evidence` layer),
`pyproject.toml` and `uv.lock` (dependencies), `.gitignore` (`evidence/`), `docs/COSTS.md` (rows for the upstream
hosts and the Hub), `docs/SOURCE-COMPLETENESS.md`.

**Do.**
1. *Products.* `catalog/products/au.yaml` with, at least: `au_qld_miningresources` and `au_qld_abandonedmines`
   (`arcgis_service`, the two MapServer URLs in `docs/SOURCE-COMPLETENESS.md`); `au_qld_minocc_db` (`package`,
   the ds000004 zip, access step 3, with `pin:` sha256 `6ad8fef2b4e8d0b41b2d6ade205c6a1b26f4e3531e43a3ee6e23aa78a780fe43`
   and 44,594,759 bytes, and `metadata_url` the portal's CKAN `package_show?id=ds000004`); `au_nsw_gs` and
   `au_nsw_public_gs` (`wfs_service`, the two GeoServer endpoints); `au_nat_earthresource` (`wfs_service`,
   `services.ga.gov.au/gis/earthresource/ows`). Each has `family: registry`, the licence fields of SPEC section 4
   copied from the matching source in `catalog/sources/au.yaml`, `tables: all`, `exclude: {id: reason}` where a
   reason exists (group layers need none), and a `budget` (requests, bytes, minutes). A loader validates the file
   and rejects an unknown adapter or a missing licence field.
2. *Adapters.* Each exposes `discover(product) -> list[Table]` (id, name, publisher's row count, declared fields,
   geometry type, modified date where the service gives one) and `fetch(product, table) -> iterator of pages`.
   No renaming, cleaning or reprojecting; full geometry in the layer's own reference system, never generalised.
   - `arcgis_service`: use `esridump` if, on reading its current documentation, it pages by object id, keeps
     geometry whole and can include non-spatial tables; otherwise page by object id directly. Record the layer
     JSON. The Queensland AbandonedMines layer 45 fails geometry requests for some object ids (see
     `fetch_arcgis_gappy` in `src/ama/fetch.py`): attributes must still be complete and the gap counted.
   - `wfs_service`: capabilities and DescribeFeatureType through OWSLib; GetFeature paged with a sort on a unique
     key; `numberMatched` as the publisher's count. An optional `namespaces:` filter.
   - `package`: a URL, a CKAN record or a DSpace handle; the original bytes are the evidence. No extraction in
     this layer.
   - `pinned`: verifies the stored object against the pin; reads `metadata_url` and reports a change in the
     publisher's listed size or modified date.
3. *Access ladder* (`ladder.py`, D83): plain request; another declared distribution; a headless Chromium with an
   ordinary desktop Chrome User-Agent that lets the page's own check run (the working recipe for the Queensland
   zip is: navigate to the file URL, wait for the download event); a named tool per host; the pin. One request at
   a time per host with a pause, an honest User-Agent on step 1, retries with backoff on 429 and 5xx, a resumable
   fetch. No CAPTCHA solving, no logins, no credentials from site code, TLS always verified except through the
   existing `config.tls_context` for the D70 host. The step used is recorded per table. The browser step is
   behind one function and is exercised only in the workflow, not in unit tests.
4. *Evidence store* (`evidence.py`): through the existing `Store` port, layer `evidence`. Originals at
   `<product>/<sha256>.<ext>`; service tables at `<product>/<table>/<sha256>.ndjson.zst`, one canonical JSON row
   per line (sorted keys), sorted by the publisher's key, hashed over every page. Writing is `if_absent`; an
   existing hash is never rewritten. Default base `file://${REPO}/evidence` (git-ignored); the workflow sets the
   Hub bucket by environment.
5. *Manifest* (`manifest.py`): `data/manifests/products/<product>.json`, deterministic, rewritten only when
   content changes: per table the object hashes, rows landed, the publisher's count, fields, geometry type,
   access step, fetched time, previous fields and count; discovery results including excluded tables with their
   reasons. A fetch fails when rows landed differ from the publisher's count, unless the table carries a written
   `count_mismatch_reason` in the catalogue.
6. *Skip unchanged.* Before fetching a table, compare the publisher's count and modified date with the manifest;
   skip when unchanged and younger than `max_age` (default four cadences).
7. *CLI.* `python -m ama.sync --product <id> [--table <id>] [--discover-only] [--store <base>]`: discover, fetch
   what changed, write evidence and manifest, print one line per table (aggregates). Exit non-zero on a failed
   product; other products continue. A product that reaches its budget is recorded `partial` with what is missing.
8. *Contract* (`tests/test_ingest_contract.py`, generated from the catalogue and the committed manifests, skipped
   for a product with no manifest yet): every discovered table is landed or excluded with a reason; rows landed
   equal the publisher's count; no file under `evidence/` or any `.ndjson.zst` is tracked by git.
9. *Unit tests* offline: a local HTTP server (or mocked transport) serving a small ArcGIS service with two layers
   and a table, a WFS with two types, and a package; paging to the end; a geometry gap; a count mismatch failing;
   a second run fetching nothing; identical bytes and manifest on a re-run.
10. *Workflow* `evidence.yml`: manual dispatch with a `products` input, and weekly. It runs `ama.sync` against
    the Hub bucket with `secrets.HUGGINGFACE_TOKEN` (as `HF_TOKEN`, never printed), creating the private bucket
    `drksci/ama-evidence` if it is missing, then opens a pull request with the changed manifests and the
    regenerated counts in `docs/SOURCE-COMPLETENESS.md`. Check the bucket API in the current `huggingface_hub`
    documentation first; if buckets are not usable with the token, use a private dataset repository
    `drksci/ama-evidence` with one commit per run and say so in the handoff. **The first run against the Hub is
    from the merged workflow, never from a session.**

**Done when.** Tests, checks and CI are green; from the session, `ama.sync --discover-only` lists every table of the
six products with the publishers' counts (put the table in the pull request); a local run lands the two Queensland
services and reports rows equal to the publishers' counts; nothing under `data/` except `data/manifests/products/`
changed; the handoff lists each product, the access step it needed, and anything not run.

### L2. Stage and profile (Sonnet, medium)

**Goal.** Every table of the evidence layer staged to Parquet without loss, profiled, related and accounted for, in a
new CocoIndex app that leaves the existing one (`src/ama/pipeline.py`) untouched. Built in parallel with L1 against
the evidence layout below, with synthetic fixtures; L1 owns `src/ama/acquire/`, `src/ama/sync.py` and
`catalog/products/`, which L2 must not create or edit. Pace (owner, 2026-12-13, overrides AGENTS.md rule 3 for this
work): plan the whole layer, build it in one pass, push once when it works; while iterating run only the layer's own
tests, and run the full suite and `uv run python -m ama.checks` once before opening the pull request. Do not edit
`.github/workflows/ci.yml` (L1 is changing it).

**Input contract (what L1 writes).**
- Evidence layer through the Store port, layer name `evidence`, default base `file://${REPO}/evidence` (git-ignored).
  Originals: `<product>/<sha256>.<ext>`. Service tables: `<product>/<table>/<sha256>.ndjson.zst`, one canonical JSON
  object per line with sorted keys: `{"id": <publisher key or null>, "geometry": <GeoJSON geometry in the layer's own
  reference system, or null>, "properties": {<field>: <json scalar>}}`.
- Manifest `data/manifests/products/<product>.json`: `{"product", "adapter", "tables": {<table id>: {"name",
  "objects": [sha256...], "rows", "publisher_rows", "fields": [{"name","type"}...], "geometry_type", "crs",
  "access_step", "fetched_at"}}, "originals": [{"sha256","ext","bytes","name"}], "excluded": {<table id>: reason}}`.
  If L1's real manifest differs in detail, only the reader function changes: all manifest reading is in one module.

**New.** `src/ama/stage/` (`__init__.py`, `manifest_reader.py`, `extract.py`, `stage.py`, `profile.py`, `relate.py`,
`ledger.py`, `app.py`), `src/ama/completeness.py`, `tests/test_stage_*.py`, `tests/test_completeness.py`.
**Changed.** `catalog/storage.yaml` (layers `stage` and `profile`, git-ignored local defaults), `.gitignore`,
`pyproject.toml` and `uv.lock`, `docs/SOURCE-COMPLETENESS.md` (generated), `docs/COSTS.md` if a metered service is touched.

**Do.**
1. *Extractors* (`extract.py`), turning an original file into tables at stage time, each yielding (table name, rows as
   dicts, declared fields if any): `zip` (every member, recursing into the others by extension); `csv`; `xlsx`;
   `access` for `.mdb` and `.accdb` with mdbtools as a separate program (list tables with `mdb-tables -1`, one name
   per line, because names contain spaces such as "Company reports"; export with `mdb-export`; staged row counts equal
   `mdb-count`; skip system tables; memo and date fields survive); `ogr` for file geodatabase, GeoPackage, shapefile
   and MapInfo through pyogrio or DuckDB spatial (whichever carries the drivers in its wheel). Check each tool's
   current documentation. Unit-test offline what can be; the access extractor is tested only where mdbtools is
   installed; build a fixture only if a permissively usable one can be made without committing publisher data.
2. *Stage* (`stage.py`): every table to Parquet without loss. Columns are the publisher's names in the publisher's
   order, typed from the declared fields where given, else inferred; a value that does not fit its column's type is
   never dropped: it is kept as text in a sibling column `<name>__raw`. Add `_row` (the publisher's key if unique and
   non-null for every row, else a declared composite, else a hash of the canonical row), `_geometry` (WKB), `_crs`,
   and `_lon`, `_lat` for points (WGS84, via pyproj). Write GeoParquet metadata. Output
   `stage/<product>/<table>/part-NNNN.parquet` in layer `stage`, deterministic bytes (`transform.to_parquet`'s
   settings; sorted by `_row`), files under 25 MB. Stage manifest `data/manifests/stage/<product>.json` in git: per
   table rows, columns with types, file hashes.
3. *Profile* (`profile.py`): per column: type, fill count, distinct count, min and max for numbers and dates, length
   distribution for text, the top value-shape patterns with counts (digits to 9, letters to A, punctuation kept), and
   top values with counts only when the column has at most 200 distinct values (never free text or names). Output
   `profile/<product>/<table>.json` in layer `profile` and a compact summary in the stage manifest.
4. *Relationships* (`relate.py`), passes one and two of SPEC-INGEST section 5: declared (ArcGIS relationship classes,
   Access relationships where mdbtools exposes them) and measured (candidate keys per table; for column pairs within
   a product and against the keys of other staged products, the share of values that match and the cardinality, tried
   directly and under normalisations: case, trimming and zero-padding, the last segment of a URI, the digits of a
   string). Keep it tractable. Output `data/manifests/relations/<product>.json`: accepted candidates with match rates
   and unmatched counts on each side. The inferred pass is a later layer.
5. *Ledger* (`ledger.py`), SPEC-INGEST 13.1: per table, the stages discovered, fetched, persisted, staged, with the
   number carried forward and the number stopped at each arrow by reason from a closed list. It must balance or the
   run fails. The structure lets later layers add stages (mapped, resolved, in a view, on a card, and per extraction
   facet) without changing it. Output `data/manifests/ledger/<product>.json`.
6. *CocoIndex* (`app.py`): stage and profile run as memoised components, one per evidence object, in a new app that
   leaves the existing one untouched and unaffected. Memo key: the object's hash and a stage version. Entry point
   `python -m ama.stage [--product <id>]`.
7. *Completeness* (`completeness.py`): `python -m ama.completeness [--check]` generates `docs/SOURCE-COMPLETENESS.md`
   from the product catalogue (if present), product, stage, relation and ledger manifests, `catalog/sources/au.yaml`
   and `data/manifests/*.json`, and the mapping files: one row per table of every product; columns raw landed,
   staged, mapped, harmonised, in gold, in the explorer and site pages, text fields tagged, tests, notes; cells only
   `done`, `partial (what is missing)` or `not started`. The hand-written rows of the earlier file for tables with no
   manifest yet move to `docs/completeness-known.yaml`, which the generator reads, so nothing known is lost.
8. *Tests* offline with synthetic evidence written through the Store: lossless round trip (every column and row back,
   including odd values and nulls), type-misfit kept in `__raw`, mixed geometry types, `_row` stability across two
   runs, identical bytes on a re-run, a second run doing no work, profile shapes, a measured relationship found under
   a normalisation, a ledger that fails when a row goes missing.

**Rules that matter most.** Print aggregates, never rows; never commit staged data or profiles with values from free
text; do not touch `tests/test_data_contract.py`, `src/ama/schema.py`, `gold.py`, `fetch.py`, `pipeline.py`, or `data/`
except `data/manifests/{stage,relations,ledger}/`; if a design choice is open choose the simplest thing that satisfies
the brief and list it in the handoff; if it would change the contracts above, stop and ask the lead.

**Done when.** Tests and checks pass; `python -m ama.stage` on synthetic evidence stages, profiles, relates and
balances; `python -m ama.completeness --check` passes on the committed file. The handoff
(`docs/handoffs/2026-12-13-l2-stage.md`) says what ran with counts, the choices made and what did not run. Draft
pull request; not marked ready, not merged.

### L4a. The Australian catalogue (Sonnet, medium)

**Goal.** `catalog/products/au.yaml` declares every product of every Australian publisher of mine, mineral-occurrence,
workings and report-index data, so that `ama.sync --discover-only` lists every table with the publisher's count and the
completeness matrix shows the whole picture. For each product: adapter, URL, family (`registry`, `documents`, `context`;
SPEC-INGEST 4.1), licence fields (copied from the matching source in `catalog/sources/au.yaml` where one exists;
otherwise the publisher's own statement, with `licence_evidence` recorded honestly, `inferred` or `unconfirmed`, and what
was read), `tables: all`, `exclude:` with a written reason per excluded table, a `budget`, and the access step it needs.
Another session (L3b) builds the canonical model in `src/ama/model/`, `gold.py`, `schema.py`, `ids.py`, `sitepages.py`
and `src/ama/stage/stage.py`: do not edit those. Paths of this layer: `catalog/products/`, `src/ama/acquire/` (only where
an adapter needs a fix or a new capability), `tests/test_acquire_*.py`, `data/manifests/products/`,
`docs/completeness-known.yaml`, `docs/COSTS.md` and the handoff.

**What to declare** (the lead's survey of 2026-12-13; verify each against the service before relying on it):
- Queensland: the GSQ Open Data Portal report index as a `documents` product (CKAN, `package_search?fq=type:report`
  gave 107,679 reports, `map-collection` 10,958). Index metadata only, never the files. This needs the `package` adapter
  to page a CKAN search into a table (a `ckan_search` mode) with a test.
- New South Wales: check the exclusions of `au_nsw_gs` and `au_nsw_public_gs` against the family rules; NSW mine
  rehabilitation data if a service is found.
- Victoria: the WFS `opendata.maps.vic.gov.au` has 511 types; one product with an explicit include list of the mining
  types (minsite, mineralp, shaft, mineral, minhst, min, minten, former_mining_features_crown, gratmin, the coal types);
  tenement and lease types are `context`.
- South Australia: the two SARIG WFS (46 mines and mineral deposits types; the mining projects). The commodity and all_*
  layers are filtered views of `all_mines_and_mineral_deposits`: land them (they are cheap) and say so in a note, or
  exclude with that reason.
- Western Australia: the SLIP Industry_and_Mining MapServer (MINEDEX layer 0 registry; WAMEX layer 22, 119,296 rows,
  documents; tenements, drillholes and geophysics context), the MINEDEX relational extract (DASC file 3981, nine
  tables) and the WABMINES package (DASC file 4011) as `package` products.
- Tasmania: the ArcGIS folder `MRT`: Mineral_Occurrences, MRT_AGSON, Mineral_Resources_Tasmania_OGC (50 layers),
  Map_Indexes (DocumentIndex is documents), HistoricIndexesLIST.
- Northern Territory: the MODAT package (GEMIS handle 1/81745), the STRIKE CSV downloads (MINERALOCCURRENCES,
  MINESITES), the GEMIS report index through its DSpace REST API (30,943 mineral exploration reports; a `dspace_search`
  mode like the CKAN one), and the geoserver `geology.data.nt.gov.au` only through the pinned certificate of D70.
- Geoscience Australia: the earth-resource WFS is declared; add the Australian Operating Mines and the critical
  minerals products if they have stable addresses. The ACT has no product of its own: say so in a note.

**Access (D83).** A plain polite request first; if a host refuses or answers a browser check, the headless browser step is
allowed; record the step per product. One request at a time per host with pauses, honest User-Agent on step 1, no CAPTCHA
solving, no logins, no credentials from a site's code. Never call a source blocked: record what was tried.

**Do.** (1) Declare the products and run `ama.sync --discover-only` for all; the per-product table goes in the pull request
and the discovery manifests are committed. (2) Land and stage locally, to prove the adapters (nothing but manifests is
committed): every `registry` table of South Australia, Tasmania, the Northern Territory, Western Australia (both packages
included) and Geoscience Australia, and the `documents` indexes, within each product's budget; skip anything over about 300
MB and say so; rows landed equal the publisher's count or the table carries a written reason; then
`uv run python -m ama.stage --product <id>`, reporting staged rows and whether each ledger balances; report whether mdbtools
reads the 2010-format NT `.accdb` and, if not, what was tried (no Java dependency without asking). (3) Evidence here is
local only: manifests carry `"store": "local"` at product level when the objects are not on the Hub, and the completeness
generator shows such tables as `partial (landed in a session; not yet in the evidence store)`. (4) Fix or extend adapters only
where a real product needs it, each with an offline test. (5) Regenerate `docs/SOURCE-COMPLETENESS.md` with
`uv run python -m ama.completeness` and remove the rows of `docs/completeness-known.yaml` that a manifest now covers.
(6) Update the upstream-servers row of `docs/COSTS.md` with the hosts and request volumes measured.

**Pace.** Plan first, one pass; run only the tests touched, not the full suite; push once per piece of work; do not wait on
CI (it is not running) and do not try to fix red checks that show zero steps. If a design choice is open choose the simplest
and list it in the handoff; if it would change the manifest contract `src/ama/stage/manifest_reader.py` reads, stop and ask the
lead.

**Done when** discovery lists every declared product; the products in step 2 are landed and staged locally with counts equal
to the publishers' or reasons written; the matrix is regenerated; `docs/handoffs/2026-12-13-l4a-catalogue.md` says what ran
with counts per product, the access step each needed, what was skipped and why, and the choices made. Do not mark the pull
request ready and do not merge.

### L3b. Model build (Sonnet, medium)

**Goal.** The canonical model of `docs/SPEC-MODEL.md` built and run for Queensland: statements, entities and
relations from the three Queensland products through format-2 mappings; today's gold reproduced through a
compatibility silver; the related views; the two Albion faults gone and held by reference records. Read
`docs/SPEC-MODEL.md` in full (it is the design; the catalogue files it names are the input) and SPEC-INGEST 6 to 9
and 13. Depends on L1 and L2: it reads L2's staged tables (`_row`, `_ord`, publisher column names) and extends
L2's record ledger with the mapped and resolved stages. If a staged table L2 writes differs from what a mapping file
names (table id, column name), stop and report it; do not edit the mapping to fit without the lead.

**Data.** L1 (pull request #67) provides `python -m ama.sync --product <id>` to land evidence locally and L2
`python -m ama.stage --product <id>` to stage it. Before anything else, land and stage the three Queensland products
locally: `au_qld_miningresources`, `au_qld_abandonedmines`, `au_qld_minocc_db`. ArcGIS evidence is Esri JSON
converted to GeoJSON at stage time; staged table ids for service layers are the layer ids (`12`, `45` ...); L2 names
Access tables `<file>/<table>` (`MINOCC 2017.mdb/Location`), and the mapping loader matches a mapping's table key
against the last segment of the staged table id (failing if two staged tables of one product share it). Then check
every table id and column name in the three mapping files against the staged schemas, and report any mismatch to
the lead before writing engine code; do not edit a mapping to fit without the lead.

**New files.** `src/ama/model/` (`__init__.py`, `registry.py`, `crosswalk.py`, `statements.py`, `mapping2.py`,
`rules/` one module per rule family (`production.py`, `resources.py`, `text.py`, `workings.py`, `names.py`,
`documents.py`), `checks.py`, `engine.py`, `compat.py`, `views.py`); `catalog/pins/corrections.yaml` (empty list);
`tests/test_model_registry.py`, `tests/test_model_crosswalks.py`, `tests/test_model_mappings.py`,
`tests/test_model_rules.py`, `tests/test_model_compat.py`, `tests/test_reference_records.py`;
`tests/fixtures/reference/au_qld/` (one JSON per reference record: staged input row(s) and expected statements,
relations and view values, stamped with rule versions). **Changed.** `src/ama/stage/stage.py` and its test (`_ord`, step 0 only); `src/ama/ids.py` (kinds, section 2.1);
`src/ama/gold.py` (matching silver and full silver, step 9); `src/ama/schema.py` (new gold columns, SCHEMA_VERSION 9);
`catalog/ontology/attributes.yaml` and `derivations.yaml` (the fold of step 10); `catalog/sources/au.yaml` (entries
`au_qld_coal`, `au_qld_minocc_db`, `au_qld_am`, `au_qld_am_ugw`, `au_qld_am_ugo`, licence fields copied from the
products); `src/ama/sitepages.py` (step 12 only); `data/gold/**` (regenerated); `docs/SOURCE-COMPLETENESS.md`;
`docs/SPEC-MODEL.md` only to record what the build found (a dated note in section 13).

**Do.**
0. *Row order in staging* (`src/ama/stage/`): staging records `_ord` (int64), the publisher's row order within the
   original file, for tables extracted from files (Access, CSV, xlsx, ogr); service tables get `_ord` null. Add it
   beside `_row` in `stage.py`, with its test and a bump of the stage version. `_row` stays the key and the sort
   order; `_ord` is a column. This is the only change to L2's code this brief allows. SPEC-MODEL section 2.4 says
   where `_ord` is relied on.
1. *Registry* (`registry.py`): load `catalog/model/{kinds,attributes,rules}.yaml`, the vocabularies and the
   crosswalks; `attribute(entity, id) -> dict`, `rule(id) -> dict`, `fingerprint() -> str` (hash of every file read).
   Test: every attribute has storage, value type and (for statements) a cardinality; every rule and check id a mapping
   names exists at its version; every vocabulary named exists.
2. *Ids* (`ids.py`): `record` takes 3 or 4 segments; new kinds `activity` (4 to 5), `measure` (4 to 5), `party` (2),
   `place` (3); `table_segment(name) -> str` (section 2.1). Existing tests stay green.
3. *Crosswalks* (`crosswalk.py`): read SSSOM TSV (header in `#` lines; use `sssom-py` only if its current
   documentation shows it reads this layout without network access, else `csv`); `lookup(file, value) ->
   (vocabulary, code | None, predicate, confidence) | UNMAPPED`. Test: every object term exists (0 failures today);
   every value in the staged columns a mapping crosswalks has a row, else listed as drift.
4. *Statements* (`statements.py`): the Arrow schema of SPEC-MODEL 3.1 as `STATEMENT`, `RELATION`, the entity schemas
   of `kinds.yaml`; `statement_id(...)`; value constructors per family (`quantity(value, unit, qualifier, unit_si)`
   uses `pint` with UCUM codes; `time(...)`, `name(...)`, `term(...)`, `text(...)`, `geometry(...)` with pyproj to
   EPSG:4326). Deterministic sort and write (zstd, statistics).
5. *Mapping loader* (`mapping2.py`): parse format 2 (section 6), resolve templates (`use`, per-column override),
   validate: every staged column exactly one disposition, every table of the product a disposition, `exclude` reasons
   from the closed list, crosswalk and rule names resolvable. Format-1 files keep going through `transform`.
   `tests/test_model_mappings.py` is generated from the catalogue and L2's staged schemas.
6. *Rules* (`rules/`): implement every extraction rule and derivation of `rules.yaml` exactly as written, each a pure
   function with its version. Unit tests use the reference records; each rule's measured figures in `rules.yaml` are
   reproduced by a test over the staged Queensland tables when they are present locally (skipped otherwise), within
   the exact counts given.
7. *Engine* (`engine.py`): `map_table(product, table, staged: pa.Table, mapping, registry) -> MappedTable(statements,
   entities: dict[kind, pa.Table], relations, records)`; overlap and precedence (SPEC-MODEL 3.2, 7.2); checks
   (`checks.py`) after all tables of a product are mapped (a check may read several attributes); corrections last.
   One CocoIndex component per staged table, memo key = staged object hash, mapping version, registry fingerprint.
   Output under the store layer `canonical` (paths of SPEC-MODEL 2.3), never in git.
8. *Compatibility silver* (`compat.py`): `compat_silver(source_id, canonical) -> pa.Table` with `schema.SILVER` and
   companions, compiled as SPEC-MODEL 9.1 says; `stage="match" | "full"`. Test (stage A): for `au_qld_minocc` and
   `au_qld_mineopenings`, `compat_silver(..., "match")` equals `transform.silver_table` on the same staged rows under
   the format-1 files, byte for byte.
9. *Gold* (`gold.py`): `connect()` takes a matching silver and a full silver; `resolve` reads the first, `survive`
   the second; nothing else in the resolver changes. New attach-only sources in `catalog/sources/au.yaml`. Rebuild
   gold; write `docs/model-diff.md`: per existing column, counts unchanged / filled from unknown / changed, by source;
   every changed known value must be a listed correction (today only Albion `depth_m`), else stop.
10. *Registry fold and new columns*: merge `catalog/model/attributes.yaml` into `catalog/ontology/attributes.yaml` and
    the derivation rules into `derivations.yaml` (existing entries byte-identical; `catalog/model/attributes.yaml`
    then holds only the non-site/feature kinds, or is removed if the loader reads both, your choice, said in the
    handoff); append the SPEC-MODEL 9.2 columns to `GOLD_SITES_BASE`, SCHEMA_VERSION 9; regenerate `attributes.json`,
    `basis.json`, `coverage.json`; report every gold file's size before and after (25 MB limit).
11. *Views* (`views.py`): `activities`, `measures`, `documents`, `parties`, `workings_summary` (SPEC-MODEL 9.3),
    partitioned like gold sites, written to the store layer `views` (local by default; the Hub switch is L5).
    Persons withheld by `party_kind_v1`; `publish: false` texts withheld.
12. *Fault 1*: `sitepages.Atlas` reads `primary_commodity` for title, prose, breadcrumbs and lists, and lists the
    other commodities after it. Test: no site page whose title names commodity X has prose naming another first
    (0 of 2,902 differ).
13. *Reference records*: from `catalog/reference/au_qld.yaml`, write the fixtures (input rows are CC BY 4.0 text) at
    the current rule versions; `tests/test_reference_records.py` runs them offline (SPEC-INGEST 13.2, contract 11).
    A record whose case no longer occurs in the staged data is reported, not silently replaced.
14. *Ledger and matrix*: extend L2's ledger with `mapped` and `resolved` for every Queensland table (reasons from the
    closed list, including `no_subject`); regenerate `docs/SOURCE-COMPLETENESS.md`.

**Done when.** Stage A byte-equal (step 8); `docs/model-diff.md` shows no changed known value outside the correction
list and the Queensland fills of SPEC-MODEL 9.4 (`has_production` 5,136, `depth_m` +156, former names 102) within
plus or minus 1 % or explained; no existing `ama_id`, member or `feature_uid` changed; the coverage table of
SPEC-MODEL 12 recomputed from the built views and put in the pull request beside the forecast; the Albion page shows
no depth and its title and prose agree; reference records, `uv run pytest -q`, `uv run python -m ama.checks` and CI
green; the handoff lists what ran, the counts, gold sizes, and anything that disagreed with SPEC-MODEL.

## Pipeline, estate and enrichment (SPEC-PIPELINE): briefs

Proposed by the pipeline design of 2026-12-21 (draft pull request `claude/pipeline-design`); awaiting the lead's review. The owner's answers of 2026-12-21 (D105 to D115) are folded in; no question
is open. Supersedes H1, H2, H3 and the L5 row
above. Model tiers are suggestions for the lead to set.

Common to every brief: read `AGENTS.md`, `docs/SPEC-PIPELINE.md` and the sections named; branch
`claude/<id>-<slug>` from `main`; draft pull request into `main`; touch only the files named; check every
CocoIndex and `huggingface_hub` call against current documentation before using it; print aggregates,
never rows; `tests/test_data_contract.py` may change only where a brief says, and only in names; finish
with a handoff saying what ran, with counts, and what did not. The unmerged branches
`claude/hf-store` (295ee70) and `claude/sources-robust` (915a488) are **unverified** work to read, test
and take from, not to merge whole.

Groups that can run at the same time (files are disjoint within a group): PP0 and PP1; then PP2 and PP5;
then PP3, PP4 and ES1; then PP6; PP7; PP8; PP9; PP10. After PP7 and ES1: ES2, ES3 and EN1; after EN1: EN2,
EN5, EN6 (needs ES3) and EN7; EN3 after EN2; EN4 after EN3; EN8 last. NM1 after PP1, beside PP2 (it touches `acquire/` and the storage layer names, not the connectors); ON1
after PP3 and PP5, beside PP6; ES3
after ON1; ON2 after ON1 and EN6.

| Id | One line | Depends on | Model |
|---|---|---|---|
| PP0 | CocoIndex behaviour tests: what the design assumes, proved or disproved | none | Sonnet medium |
| PP1 | Rename the layers: paths, constants, modules, documents | none | Sonnet medium |
| PP2 | Connectors per protocol and the one HTTP client | PP1 | Sonnet medium |
| PP3 | Extraction as a CocoIndex component, admission checks, status table | PP0, PP2 | Opus high designs the component; Sonnet medium builds |
| PP4 | `hub_staged`: staged tables in the work bucket, the four Queensland sources | PP2 | Sonnet medium |
| PP5 | Publisher, gate, editions | PP1 | Sonnet medium; gate reviewed by Opus |
| PP6 | Job entry point, state archive, `ops` commands, bootstrap workflow | PP3, PP5 | Sonnet medium |
| PP7 | First public edition, verified | PP4, PP6, ES1 | lead runs; Sonnet medium assists |
| PP8 | Schedule the Job; badge, status Discussion, the deploy Job | PP7 | Sonnet medium |
| NM1 | The naming rule applied: `evidence` becomes `originals` in the public bucket `drksci/minetl`; e-mail redaction dropped | PP1 | Sonnet medium; lead reviews |
| PP9 | The site builds from the edition the Job names; `data/` leaves git; `sync.yml` retired | PP8 run twice | Sonnet medium; lead reviews |
| PP10 | Registry resolution as one memoised component | PP9 | Sonnet medium |
| ES1 | Estate standard: one card template, collection, Croissant and link checks | PP5 | Sonnet medium |
| ES2 | Imagery out of git into `minetl-imagery`, public and labelled | ES1 | Sonnet medium |
| RD1 | Retrieval of source detail (D126), in slices 4 to 8 | the slice's source | Sonnet medium; Opus reviews linking |
| GR1 | Mine groups as sites (D127) | slice 8, RD1 | Opus high designs; Sonnet medium builds |
| TS1 | Irvinebank test set, report page (D129); first part is S1.6b | S1.5 | Sonnet medium; Opus high designs the page |
| EN10 | Workings from documents and plans (D128) | EN3, EN4, GR1 | Opus high designs; Sonnet medium builds |
| IM1 | Terrain from both LiDAR services at native resolution (D124) | ES2 | Opus high designs; Sonnet medium |
| VF1 | Derived values and fill rates (D125); first part is S1.4c | S1.4 | Sonnet medium; Opus reviews |
| EN9 | Inferred values under the monthly cap (D125) | EN3, EN6, VF1 | Opus high designs; Sonnet medium |
| ES3 | Proposed vocabularies through the automated acceptance checks, then published | ON1 | Sonnet medium |
| EN1 | Enrichment framework: app, budget, link-table shape, `site_items`, `site_dossiers` | PP7, ES1 | Opus high designs; Sonnet medium builds |
| EN2 | Document indexes and linking, Queensland first; text coverage measured first | EN1 | Sonnet medium; lead reviews licences |
| EN3 | Document files and the publisher's text | EN2 | Sonnet medium |
| EN4 | Our OCR for pages with no usable text | EN3, H4 | Opus designs the evaluation; Sonnet builds |
| EN5 | Link-only connectors: heritage register first; Trove through its API when a key is set | EN1 | Sonnet medium; terms read by the lead |
| EN6 | Classification: crosswalks, rules, the optional model step | EN1, ES3 | Sonnet medium; Opus reviews rules |
| EN7 | Tenements, related sites, context | EN1 | Sonnet medium |
| EN8 | Dossier assembly, card, site page; the Vulcan acceptance | EN2, EN3, EN5, EN6, EN7 | Opus high designs the page section; Sonnet medium builds |
| ON1 | Deterministic vocabulary and mapping proposer in the weekly Job; names-only fields table | PP3, PP5 | Opus high designs the checks; Sonnet medium builds |
| ON2 | Model-assisted proposer in the enrichment Job | ON1, EN6 | Sonnet medium; lead reviews prompt and budget |

**The prioritised order of everything below, with what each item delivers and its status, is
[BACKLOG.md](BACKLOG.md) (D144).**

### Slices: how this work is delivered (D122)

Delivery is one source at a time (owner, 2026-12-21). SPEC-PIPELINE section 15.1 has the slices and
their order. A slice takes one source through every stage to a published, scheduled, deployed result
and is accepted before the next starts. At most three tasks are in progress at once (D59). Briefs are
written only for the next slice; the PP, NM, ES, EN and ON briefs below are the inventory a slice
draws on, and a slice task builds only the part of them its source needs. CocoIndex is the default
framework for every stage (D116).

**Slice 1: `au_qld_minocc`.** Order: S1.1 while S1.0 finishes; S1.2 and S1.3 together; S1.4 and S1.4b; S1.4c with S1.5; S1.6 with S1.6b;
S1.6; S1.7.

| # | Task | Draws on | Depends on | Tier |
|---|---|---|---|---|
| S1.0 | CocoIndex behaviour tests (six) | PP0 | none | Sonnet medium |
| S1.1 | Layer names; `catalog/publish.yaml` ids by the naming rule, with a test | PP1, NM1 first part | none | Sonnet medium |
| S1.2 | `arcgis` connector, HTTP client, extraction component with admission checks, quarantine, status, for this source | PP2, PP3 | S1.0, S1.1 | Opus high designs; Sonnet medium builds |
| S1.3 | Publisher, gate, editions with `held`, cards for `drksci/minetl` and `minetl-sources`, collection | PP5, ES1 | S1.1 | Sonnet medium; gate reviewed by Opus |
| S1.4 | Registry from the published sources; `ids/aliases.parquet`; edition checks | PP5, D118 | S1.2 | Sonnet medium; lead reviews |
| S1.4b | One-time import of the other eighteen sources' harmonised files, marked `stale: not yet migrated` (D123) | PP7 | S1.3, S1.4 | Sonnet medium; lead reviews |
| S1.4c | Derived values on the registry build; fill-rate report (D125) | VF1 first part | S1.4 | Sonnet medium; Opus reviews the rules |
| S1.5 | The Job, lease, state by lineage, `ops`, bootstrap, bundle on push; first public edition; weekly schedule; badge, Discussion | PP6, PP7, PP8 | S1.3, S1.4 | Sonnet medium; lead runs the first edition |
| S1.6 | `ama deploy` with local `wrangler` on the owner's machine (D150), preview then production; the site build reads the edition | PP8, PP9 (site build) | S1.5 | Sonnet medium |
| S1.6b | Irvinebank test and first report page (D129) | TS1 first part | S1.5 | Sonnet medium; Opus high designs the page |
| S1.7 | Slice acceptance | n/a | S1.6, S1.6b | lead |

Rules for every slice task. Build for the general case and switch on one source: the connector,
component, publisher and Job take the list of published sources from `catalog/publish.yaml`, which
holds one id after slice 1. Do not add the next source "while there". The other eighteen
sources are imported once (S1.4b) and are not fetched by the Job or by `sync.yml` until their slice replaces
the import with the live pipeline. `tests/test_data_contract.py` runs on the published edition from slice 1
onward. Production reads the Hub edition from slice 1; `data/` stays in git, frozen, until the last slice.

**S1.4 in full**, since no earlier brief covers it. Read SPEC-PIPELINE sections 7.5 and 10, D118,
SPEC-IDS 2.5 and SPEC-PERMALINKS 1. Files: `src/ama/registry.py` (reads the list of published
sources; reads the previous edition's `site_members`), `src/ama/ids.py` (the alias writer),
`src/ama/quality/checks.py`, tests. Done when: for `au_qld_minocc` alone the sites, members and
explorer files equal a build from today's data restricted to that source; a fixture in which two
sites merge writes one alias row and passes; a fixture in which an id disappears with no alias or
tombstone fails the edition; `ids/aliases.parquet` is append-only across two fixture editions.

**S1.4b in full.** Read SPEC-PIPELINE section 15.1 and D123. Files: `src/ama/ops.py` (`import-legacy`: reads
the harmonised, harmonised-features and views files of the named sources from the working tree and stages
them for the publisher), `catalog/publish.yaml` (per source: `live` or `imported`, with the git commit the
import came from), `src/ama/hub/status.py` (the status value `stale: not yet migrated`, outside the freshness
rule), the card template (the status shown beside the source), `.github/workflows/sync.yml` (stops writing
imported sources), tests. Done when: every imported file's hash equals the file in git at the recorded
commit; the registry built from one live and eighteen imported sources differs from today's only in sites
with an `au_qld_minocc` member, and that difference is explained as aggregates; `tests/test_data_contract.py`
passes on a scratch edition; an imported source is never fetched by the Job (a test); the import is
idempotent.

**S1.7, the acceptance.** Two consecutive scheduled runs, the second publishing no edition if the
source did not change; a run with the source forced to fail publishes status only, keeps the last
edition current and turns the badge red; a run with a forced fall in registry rows ends `held` on a
`held/<edition>` revision and deploys nothing; the dataset viewer shows every config; production shows the edition id and names the eighteen imported sources as not yet migrated; the data
contract passes on the published edition; the month's cost is in `docs/COSTS.md`; and the pull request lists what
slice 2 needs that slice 1 did not build.

### PP0. CocoIndex behaviour tests (Sonnet, medium)

Read SPEC-PIPELINE section 4. Files: `tests/test_cocoindex_assumptions.py` (new) only. With toy
components over a temporary directory, no network, prove or disprove each: (1) a component that raises on
its second run leaves the files it declared on its first run in place; (2) `component_selector` leaves the
outputs of unselected components untouched, including one whose source item has gone; (3) a
`__coco_memo_state__` that returns `memo_valid=True` skips the function and one that returns `False` runs
it; (4) a database and outputs copied to another directory, with a `ContextKey` pointing at the new path,
give memo hits and no rewrites; (5) `preview=True` lists a deletion and applies nothing; (6) a state
archive restored beside outputs downloaded again from elsewhere gives memo hits and no rewrites. Done when: each
of the six is a passing test or a failing one marked `xfail` with what CocoIndex actually did, and the handoff says which branch of SPEC-PIPELINE section 4.2 applies. CocoIndex is the default (D116): a
failing test is first met with a workaround inside CocoIndex, and plain Python is proposed only for the
piece that cannot be made to hold.

### PP1. Rename the layers (Sonnet, medium)

Read SPEC-PIPELINE section 2 and D91. Mechanical, no behaviour change. Files: `git mv` of
`data/bronze` to `data/source`, `data/silver` to `data/harmonised`, `data/silver_features` to
`data/harmonised_features`, `data/silver_full` to `data/harmonised_full`, `data/gold` to
`data/registry`; `src/ama/gold.py` to `src/ama/registry.py`; in `src/ama/` every path, `ama://` layer
name and constant (`SILVER` to `HARMONISED`, `SILVER_FEATURES` to `HARMONISED_FEATURES`, `GOLD_*` to
`REGISTRY_*`, `config.silver_dir` to `config.harmonised_dir`); `catalog/storage.yaml`; `site/` and
`apps/web/` where they name `data/gold`; workflows; tests (names only);
`tests/test_data_contract.py` **layer-name strings only** (this names-only edit is allowed: AGENTS.md
rule 4 forbids editing it to pass, and the task brief of this design says it "may be adapted to renamed
paths only, never weakened"; no assertion changes); every document that names a layer. Do not
rename `stage/`, the `status` enum, or anything in the commodity vocabulary. Done when: the full test
suite and `ama.checks` pass, run once locally; `git diff --stat` shows data files as pure renames (100 %
similarity); a grep for `bronze|silver|gold` in `src/`, `tests/`, `catalog/` and workflows returns only
commodity and vocabulary uses, listed in the pull request.

### PP2. Connectors and the HTTP client (Sonnet, medium)

Read SPEC-PIPELINE section 3. Files: `src/ama/connectors/` (new: `__init__.py`, `base.py`, `http.py`,
`wfs.py`, `arcgis.py`, `csv_zip.py`), `tests/test_connectors.py`, `tests/fixtures/connectors/` (recorded
responses, small). Take `acquire/client.py` and the paging, page-halving, checkpoint and conditional-request
code of `fetch.py` from `claude/sources-robust` after running its tests and reading it; say in the pull
request what was kept, changed and dropped. `fetch.py` is left in place and made to call the connectors,
so nothing downstream moves. Done when: each kind passes tests for paging, a mid-run 504 with resume, a
truncated body, `Retry-After`, a count mismatch and a 304; and one live source of each kind
(`au_act_minocc`, `au_tas_minocc`, `au_nt_modat`) fetches to the same `content_sha256` as its committed
manifest or the difference is explained.

### PP3. Extraction in CocoIndex, admission checks, status (Opus high designs; Sonnet medium builds)

Read SPEC-PIPELINE sections 4 and 5, and PP0's handoff. Files: `src/ama/pipeline/` (new package:
`extract.py`, `build.py` moved from `pipeline.py`, `probe.py`), `src/ama/quality/admission.py`,
`src/ama/quality/status.py`, tests. Build `ama_extract` as section 4.2 says, or its fallback if PP0
says so; the deletion preview and the selector of section 4.3; the admission checks and reason codes of
5.2; the status table of 5.3; freshness of 5.4. Remove `_guard_state`. Catalogue keys added:
`max_row_drop`, `max_age_days`, `max_minutes`. Done when: with fake connectors, a source failing each
check is quarantined with the right code and its last good raw and Parquet are unchanged; a second run the
same day makes probe requests only; a run with `--sources a` leaves every other source's files untouched;
removing a source from a test catalogue is refused without `--allow-delete`; and the handoff reports what
the 10 % and 2 % thresholds and the alias rule (D118) would have done on the manifests' recorded history.

### PP4. Staged sources from the Hub (Sonnet, medium)

Read SPEC-PIPELINE section 3.4. Files: `src/ama/connectors/hub_staged.py`, `src/ama/stage/push.py` (new:
copies part files to the work bucket by hash), `catalog/sources/au.yaml` (`kind: staged` to
`kind: hub_staged` on four entries), tests with the fake Hub. Take from `acquire/staged.py` on
`claude/sources-robust`. Done when: in an empty directory with only a token, the four Queensland sources
build to the row counts of their committed manifests (407, 9, 3,090 and 8,345) without `mdbtools` or the
evidence store; and with no token they fail with `staged_unavailable` and nothing else fails.

### PP5. Publisher, gate and editions (Sonnet, medium; gate reviewed by Opus)

Amended by D107 and D109: there is no override list and no `ama-restricted`. The gate refuses only
`redistribute: false`; licence evidence is carried and shown, never gated on. Take `publish.py` from
`claude/hf-store` without its `licence_overrides` and `restricted` role.

Read SPEC-PIPELINE sections 6.2, 7 and 9, and SPEC-HF section 8. Files: `src/ama/hub/` (new:
`publish.py`, `gate.py`, `editions.py`, `layout.py`), `catalog/publish.yaml`, `tests/hub_fake.py`,
`tests/test_publish.py`, `tests/test_gate.py`. Take from `claude/hf-store` (`publish.py`,
`publish.yaml`, `hub_fake.py`) after reading it; the fake must refuse a stale parent as the Hub does.
Done when: fake-Hub tests pass for idempotence, stale parent, deletions limited to sources that
succeeded, the manifest written last, the two-commit registry, rollback by pointer, the gate tests of section 9 (a
`redistribute: false` source refused before any network call; no bytes for `LINK_ONLY`; licence, class and
evidence on every row; the non-commercial call-out on the card), and the reserve rule of D99; and one publish of the Palmer River fixture to a
private scratch repository round-trips by commit with DuckDB.

### PP6. Job entry point, state, ops (Sonnet, medium)

Read SPEC-PIPELINE sections 4.4 and 8. Files: `src/ama/job.py`, `src/ama/ops.py`, `src/ama/hub/state.py`,
`.github/workflows/bootstrap.yml` (manual dispatch only, `ubuntu-latest`), tests. Take from `job.py` on
`claude/hf-store`. Done when: a run in an empty directory against the fake Hub publishes an edition and
saves state; a second run restores both and does nothing; a run whose state archive names another edition
goes cold and still ends with identical bytes; preflight fails on a broken PROJ directory with reason
`environment`; `ops push-code` refuses a dirty tree; the token appears in no log.

### PP7. First public edition (lead runs; Sonnet medium assists)

Files: none in the repository beyond a handoff and
`docs/COSTS.md` rows. Run `bootstrap.yml`; from a Job, a reach test of one small request per source host;
then one manual Job run. Done when: every table read back by `hf://…@<commit>` equals the local build in
row count and sha256; `tests/test_data_contract.py` passes on a directory downloaded from the edition; the
viewer API reports every config valid; the cards render; and the reach test's result per host is in the
handoff. A host that refuses the Job is recorded and goes to the owner then (D110); no workaround is built.

### PP8. Schedule, status, the deploy Job (Sonnet, medium)

Read SPEC-PIPELINE sections 8.4, 8.5 and 14, D105, D106 and D115. No GitHub token is used anywhere in a
Job. Files: `src/ama/job.py` (status files, badge, Discussion comment, starting the deploy Job),
`src/ama/deploy_job.py` (new: download bundle and edition, `ama.pages`, build `apps/web`, Worker deploy),
`src/ama/hub/status.py` (new), `src/ama/ops.py` (`deploy <edition>`; the bundle gains `apps/web/`, `site/`
and the Node lockfile), `catalog/publish.yaml` (schedule, the deploy Job's image and timeout),
`.github/workflows/bootstrap.yml` (copies `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` from Actions
secrets into the deploy Job's secrets), `.github/workflows/deploy.yml` (reads `editions/current.json`;
writes the edition id into the built site), `docs/COSTS.md`. Check `run_job` from inside a Job, the
Hub's Discussion calls and the Worker deploy command against current documentation first; choose an
image with Python and Node and pin it by digest. Done when: two consecutive scheduled runs have
published or correctly published nothing; a run with a source forced to fail ends `degraded`, publishes
the rest, comments on the "Pipeline status" Discussion and the deploy Job puts the new edition on the
preview environment, then production; a run forced to `failed` publishes only status, turns the badge
red and starts no deploy; a site built by the deploy Job and one built by `deploy.yml` from the same
edition and commit are identical by a hash of the build output; the handoff gives the deploy Job's
measured minutes, and says whether the owner was in fact notified of the Discussion comment; no secret
appears in any log; costs are in `docs/COSTS.md`.

### NM1. The naming rule applied (Sonnet, medium; lead reviews)

Read D113 and SPEC-PIPELINE sections 2.1 and 6.1 (the rule's table is the specification; every other
task creates its repositories, prefixes and Jobs by it). Two pull requests. **First, names and the
redaction rule:** `catalog/storage.yaml` (layer `evidence` to `originals`), `src/ama/acquire/evidence.py`
to `originals.py` and every use, `ama://evidence` to `ama://originals`, `.github/workflows/evidence.yml`
to `originals.yml`, `catalog/publish.yaml` (repository and bucket ids, read from one place and never
written in code), the documents; remove `redact_emails` from `fetch.py` (or its connector successor),
from `catalog/sources/au.yaml` and from SPEC.md section 4, and `redacted_values` from the manifest.
`licence_evidence` is not renamed. Add one test that every repository, bucket and Job id in
`catalog/publish.yaml` matches a pattern of the rule. **Second, the bucket:** check first whether the Hub
accepts a bucket with the id of an existing dataset, on a scratch pair `drksci/minetl-test-names` (dataset
and bucket), and delete both. If it does: `move_bucket("drksci/ama-evidence", "drksci/minetl")`, copy
every object from `raw/…` to `originals/…` inside the bucket, verify by listing old and new paths and
comparing hash for every object, remove the old paths, make the bucket public. If it does not: the
bucket is `drksci/minetl-originals`, objects at its root, and the pull request says so and corrects
section 6.1. Done when: object counts and hashes before and after are equal and reported;
`au_vic_shafts` is rebuilt without redaction and the pull request states the one-time change (rows,
fields and count of values affected, as aggregates); no test or document names an old id except the
decision log and briefs of finished tasks.

### PP9. Consumers off git (Sonnet, medium; lead reviews)

Read SPEC-PIPELINE section 14 and D106. No pin is committed: `deploy.yml` (code changes) and the deploy Job (data changes, PP8) both build from
`editions/current.json` or a named edition. Files: `src/ama/pages.py` and the site build's data loading, `.github/workflows/deploy.yml`, `.github/workflows/ci.yml`, removal of
`.github/workflows/sync.yml` and `src/ama/fetch.py`, `git rm` of the data directories that leave git,
`.gitignore`, `tests/fixtures/`. Every reader in the table of SPEC-PIPELINE section 14 is moved (explorer paths unchanged, `views`, the
pages manifest, `data/imagery`, `AMA_DATA`). Done when: an edition published from the commit whose `data/` is
in git gives a site identical to the one built from that git copy, compared by a hash of `apps/web/public/`
with the edition stamp left out; the test
suite passes with `data/` absent except fixtures; and the pull request states the one revert that
restores the data.

### PP10. Registry as one memoised component (Sonnet, medium)

Read SPEC-PIPELINE section 4.6. Files: `src/ama/pipeline/resolve.py` (new), `src/ama/job.py`. One
component memoised on the hashes of the harmonised files, the pins and a version; outputs declared through
`localfs`. Done when: registry bytes are identical to PP9's; an unchanged input skips it; a region file
that no longer has rows is removed by CocoIndex and by the publisher.

### ES1. Estate standard (Sonnet, medium)

Read SPEC-PIPELINE section 6. Files: `src/ama/hub/cards.py`, `src/ama/hub/templates/card.md.j2` or the
equivalent, `catalog/publish.yaml` (the estate table with each repository's state), `tests/test_cards.py`,
`README.md` (the collection link). Done when: the cards of `drksci/minetl` and `drksci/minetl-sources` are
generated from one template and differ only in data; the "Related datasets" table names planned
repositories without links; the collection exists and lists the public repositories in order; the status badge of section 8.4
renders on the registry's card from `status/badge.json` through shields.io, or, if shields.io cannot read
the file through the Hub's redirect, from an SVG the Job writes; the
generated Croissant of `drksci/minetl` has been read and what it says about licence and tables is recorded;
and each of the three link forms of section 6.4 has been opened for one real `ama_id`, with the one that
works written into the spec in place of "unverified".

### ES2. Imagery to `minetl-imagery` (Sonnet, medium)

Read SPEC-IMAGERY section 4, SPEC-PIPELINE sections 6, 9 and 11.3, and D107: the repository is public,
non-commercial items included.
Files: `src/ama/imagery/publish.py` (new), `catalog/publish.yaml`, tests. Move what is committed under
`data/imagery` (667 files, 56.5 MB) into the tables of SPEC-IMAGERY with `artifact_sites`, through the
gate. Done when: the site's imagery section built from the repository equals today's for the 100 selected
sites; every non-commercial row and file carries `licence_class: OPEN_NON_COMMERCIAL` and the card has the
call-out; `data/imagery` is removed in a
separate commit after that.

### Enrichment, re-cut by layer (D130 to D136)

After the ingestion slices. SPEC-PIPELINE sections 11.10 to 11.15 and 15.3 are the specification. Three
layers: discover (routines that produce candidates), triage (acquire, text, split, classify), streams
(one processor and one table each). Posture: bulk, automated, upfront (D131). Every task is built and
shown on the Queensland exemplar set first, procedural code before any model (D134), and its numbers go
in the test report (TS1). The briefs EN2 to EN7 and EN10 further down stand as the detail inside the
tasks named in the "uses" column; where they differ from this table, the table governs.

| # | Task | Uses | Depends on | Tier |
|---|---|---|---|---|
| EX1 | The experiment and the exemplar set: per source, yield, link precision, harvest size, licence, cadence, reachability | `docs/research/` from `claude/exp-irvinebank-yield` | last ingestion slice | lead runs; Sonnet medium assists |
| EN1 | Framework: shapes, routine interface and registry, budgets, search provider interface | EN1 | EX1 | Opus high designs; Sonnet medium builds |
| DS1.x | Bulk harvest and linking, one catalogue routine per task, in yield order | EN2, EN5, EN7 | EN1 | Sonnet medium; lead reads licences and terms |
| SC1 | Staged funnel, score, target, level, triggers, `ops research` | IM1, RD1 | EN1, DS1 (Queensland) | Opus high designs; Sonnet medium builds |
| TR1 | Triage: bulk acquisition, publisher text, parts | EN3 | DS1 (Queensland) | Sonnet medium |
| TR2 | Our OCR | EN4 | TR1, H4 | Opus designs the evaluation; Sonnet builds |
| TR3 | Parts to streams | EN6, ES3 | TR1 | Sonnet medium; Opus reviews rules |
| ST1 | Stream: workings and plans | EN10 | TR3, GR1 | Opus high designs; Sonnet medium builds |
| ST2 to ST8 | Streams: geology; production and resources; history and people; photographs and imagery; newspapers and archives; tenure; hazards and remediation | EN5, EN7, IM1, ES2 | TR3 | Sonnet medium each; Opus reviews each contract |
| ST9 | Stream: other | new | TR3 | Sonnet medium |
| DS2.x | R1 routines, one per task | EN5 | EN1, GT1 for statewide | Sonnet medium; lead reads terms |
| DS3 | R2 assisted research | new | DS1, DS2, TR1 | Opus high designs prompt; Sonnet medium builds; lead reviews budget |
| DS4 | R3 deep research | new | DS3, SC1 | Opus high designs; lead reviews budget and the first briefs |
| EN9 | Inferred values | EN9 | ST1 to ST4, VF1 | as its brief |
| EN8 | Site and group dossiers, cards, page | EN8 | the streams | as its brief |
| MD1 | Public geodata as resources and R0 routines (regolith grid, geology, structures, drillholes, geophysics) | SPEC-3D, D46 | EN1 | Sonnet medium; lead reads licences |
| MD2 | L0 surface mesh from native LiDAR | SPEC-3D, T10 | IM1 | Sonnet medium |
| MD3 | L1 and procedural workings geometry | SPEC-3D, T10 | RD1, ST1 | Opus high designs; Sonnet medium builds |
| MD4 | L2 regolith base, a marked prior | SPEC-3D | MD1 | Sonnet medium |
| MD5 | Assembly, wireframe in dossier and viewer, `modelling_target` | SPEC-3D | MD2 to MD4, SC1 | Opus high designs the view; Sonnet medium builds |
| MD6 | Lode plane, outcrop trace, orebody (L3) | SPEC-PROSPECTING 7, SPEC-3D | the geology stream, MD1 | Opus; lead reviews modelling decisions |
| MD7 | Paleo-surface and eroded extent (D138) | new | MD4, MD6 | Opus; lead reviews |
| MD8 | L4 from plans, a person in the loop | SPEC-3D 3 and 4 | ST1 | Opus; lead reviews |
| AN1 | Analysis, water and prospecting products as scheduled Jobs | T9, P1 to P4 | PP8 | Sonnet medium |
| EV1 to EV5 | Environmental sources into `minetl-environment` (D142) | new connectors | with their consumers (BACKLOG) | Sonnet medium; lead reads licences |
| WX1 | `minetl-weather` on exemplar catchments (D140) | SPEC-WATER | EV1, EV2 | Opus designs model checks; Sonnet medium |
| GT1, GT2 | Gates: exemplars to Queensland; Queensland to other states | new | the measurements | lead |

**EX1.** Read SPEC-PIPELINE section 11.12, D131, D134. No pipeline code. Adopt `docs/research/qld-exemplars.yaml`
and the experiment's results when they land (they had not when this was written); where a figure is
missing, measure it with at most one small request per host and say so. Files:
`docs/research/enrichment-yield.md`, `catalog/enrich/gates.yaml` (the thresholds the research pull request
proposes, each with the measurement that sets it), `tests/fixtures/exemplars/expected.yaml` (the Irvinebank
fixture's shape, for every exemplar). Done when: for each known source there is a row with yield per
exemplar by type, link precision on a labelled sample with its size, bytes and requests for a full
harvest, licence, refresh cadence and whether a Job can reach it; the harvest order follows; and every
figure is marked measured or estimated.

**EN1, added to its brief.** The routine interface (`run(subject) -> candidates`), `catalog/enrich/routines.yaml`
with the metadata of section 11.11, the `candidates`, `facts` and `research_runs` shapes, the budget
ledger (per level, per run, per month, checked before every metered call; a dry-run estimate before
each batch), and the search provider interface with the Claude API web search tool as the default
provider and a fake for tests. Done when a toy routine and a toy stream run end to end on one exemplar
through CocoIndex components, twice, the second time doing nothing.

**DS1.x and DS2.x, one routine each.** A routine task is small: the routine, its registry entry, recorded
responses for tests, the host's `robots.txt` and terms read and recorded first (stop and report if they
disallow it, D104), and its report on the exemplar set: candidates per exemplar, precision on a labelled
sample, requests, cost. It is switched on statewide only by a registry change that cites that report.
DS1 routines harvest whole and link to all sites; DS2 routines query per site within the search budget.

**SC1.** Read SPEC-PIPELINE section 11.15, D132, D133, D136. Files: `src/ama/enrich/score.py` (three stage
components), `src/ama/enrich/indicators.py` (procedural terrain and layer indicators; no model),
`catalog/enrich/targets.yaml`, `src/ama/ops.py` (`research`), the request-file reader, tests. Done when:
`site_enrichment` holds score, both components, every input, target, level and rule version for every
site; a changed input re-runs only that site's stage; an escalation above R1 is logged with its
indicators; an on-demand request for R3 on the three Irvinebank sites runs within the on-demand budget;
the stage-2 selection is compared with the hand-picked imagery selections and the difference reported.

**TR1 to TR3, ST1 to ST9.** Each stream task delivers its processor, its line in
`catalog/enrich/streams.yaml`, its table with the contract of section 11.14, and its section of the test
report showing, per attribute, the share filled procedurally and the remainder. A model step is added
only for a measured remainder, under the caps. No stream reads another stream's table.

**DS3, DS4.** Read section 11.11, D131, D133 and the claude-api skill before writing any call. Pinned
model ids and prompt versions in `catalog/enrich.yaml`; every run a memoised component keyed on subject,
level, prompt version and inputs hash; every fact with a citation; a research brief published only with
its citations; cost recorded per run. DS4's caps are a maximum per site and per month, conservative by
default, raised only by the owner. Done when the three Irvinebank sites have an R3 brief on demand, the
report shows level, cost, candidates and facts, and a repeat request with unchanged inputs costs nothing.

**MD1 to MD8, modelling.** Read SPEC-PIPELINE section 11.16, D137, D138, SPEC-3D in full, SPEC-VERSIONING,
`docs/research/3d-modelling.md`; MD6 also SPEC-PROSPECTING 7. Nothing in SPEC-3D is redesigned: its ladder,
data model, coordinate rules and control-point rules are the specification, and T10's brief stands as detail.
Procedural levels first (MD2 to MD5), each a memoised component per site writing only its own assets under
`model/<ama_id>/` in `drksci/minetl-derived`, every element with SPEC-3D's class, the value model's provenance
and confidence, the stamps, and the ids of what it was built from. A shaft with no recorded depth is drawn
as a collar only, never with an assumed depth; an adit with no direction or length is a point. MD7 is always
marked inferred, with its envelope and assumptions, and is never drawn without that marking. Done, for the
set: for Vulcan, the Governor Norman group and Great Southern, a wireframe with the surface from native
LiDAR, the regolith base, and every working that has a depth, a length or a direction; the test report
shows it with levels reached and provenance per element; a second run does nothing.

**AN1.** Read SPEC-ANALYSIS, SPEC-WATER (sections 2 and 6), SPEC-PROSPECTING, and SPEC-PIPELINE 11.16. These
products keep their own specifications, grain and rhythm; this task only moves where they run and
publish: scheduled Jobs (`minetl-weather` daily; analysis and prospecting as steps), outputs to `minetl-derived`,
none on the home runner. Done when each has run on its schedule twice and its cost is in `docs/COSTS.md`.

**EV1 to EV5, environmental sources.** Read SPEC-PIPELINE section 11.19 and D142. Each is an ordinary
source slice: a `catalog/sources/` entry with licence and cadence read from the publisher, a connector
(new kinds `cog`, `netcdf`, `zarr`, `wcs`, `grib`, `timeseries_api` under `src/ama/connectors/`, same
interface as the tabular ones), extraction as a component, `source` and `harmonised` in
`drksci/minetl-environment`, admission checks, a status row, a card. One small request per host first. Done
when: a run on a day with no upstream change fetches nothing beyond the probe; rasters are COG or Zarr
with an index table the viewer shows; the consumer named in the backlog reads the harmonised dataset
and makes no upstream call (a test).

**WX1, `minetl-weather`.** Read SPEC-WATER in full, SPEC-PIPELINE sections 11.18 and 21, D140. SPEC-WATER's
model and tables are the specification; this task builds the Job around them. Files:
`src/ama/modelling/water/`, `src/ama/jobs/weather.py`, `catalog/publish.yaml`, tests, `docs/COSTS.md`.
Palmer River and the Irvinebank catchments first. Done when: SPEC-WATER section 7's tests pass; the
eligible site count, and the distribution of sites touched per day over a replay of one past year of
SILO, are reported; a dry day makes no model run and no publish; a deploy is started only when a badge
value changed.

**The `session` adapter (D161), in EN1.** `services/claude.py` has two adapters with one contract:
`runs/<run>/ai/requests.jsonl` out, `responses.jsonl` in, each response validated against its schema.
`batch` calls the API; `session` waits for a Claude Code session (Sonnet tier) to write the responses
file. Imported answers carry `adapter` and `model`. Done when: the same requests file answered by either
adapter imports identically; a rerun asks nothing; search answers from a session are flagged and excluded
from published tables.

**The AI layer (D145).** Any task that calls a model reads SPEC-PIPELINE section 11.20 and the claude-api
skill or the SDK documentation first, and guesses no SDK name. The call goes through `services/claude.py`;
the task, its prompt, its schema (from our Pydantic types) and its eval live in `enrich/ai/<task>/`. Done
for every such task includes: an eval set committed with the prompt and its score in the pull request;
the stop reason handled; cost and model recorded per call; a rerun with unchanged inputs making no call.

**Engineering standards (D147), for every task below.** SPEC-PIPELINE section 23 applies: typed code,
`ruff` and `pyright` clean on touched files, explicit errors, pure transforms, configuration in the
catalogue; the pull request opens with its design in a few lines and names the `/code-review` level it
was given; new tests are `fast` unless they need the network, the real Hub or big data, and the `fast`
tier stays under about 30 seconds; the pull request records the suite time. S1.1 also records
`pytest --durations=20` from its full run and marks or slims every test over about 5 seconds, without
changing what `tests/test_data_contract.py` asserts.

**LG1, remove the legacy flag (D148).** Sonnet medium; small. After S1.1, before S1.5. Files:
`src/ama/schema.py`, `gold.py`, `explore.py`, `sitepages.py`, `model/engine.py`, `model/compat.py`;
`catalog/ontology/site_status.yaml`, `attributes.yaml`, `derivations.yaml`; `catalog/model/attributes.yaml`,
`kinds.yaml`; the four mappings that use `legacy_source_id` or `legacy_mapping` (renamed `former_*`);
`site/*.js` (ui, smart, state, app, engine.worker, pages, facets, map); the About page; `docs/SPEC.md`
where it names the flag; tests `test_data_contract.py` (lines 137 to 138 and 197 only: an owner-directed
contract change, stated in the pull request), `test_explore.py`, `test_gold.py`, `test_ontology.py`,
`test_values.py`, `test_measure.py`, `test_model_compat.py`. Done when: `grep -ri legacy src catalog site`
finds nothing but prose about history; one `points/all.json`; the default map shows every site coloured
by status; status is a facet; the data contract asserts the column is absent; `has_production`,
`has_resource` and `is_anchor` are untouched.

**Deploy is local (D150).** Wherever a brief below names the deploy Job, `src/ama/deploy_job.py`, a Job
image with Node, or `bootstrap.yml` copying `CLOUDFLARE_API_TOKEN`: none of that is built. S1.6 builds
`ama deploy` (`src/ama/jobs/deploy.py`, run locally): conditional read of `editions/current.json`, D117's
rules, download, page build, `apps/web` build, pinned `wrangler deploy`; plus a launchd plist or a
self-hosted runner workflow that calls it. Done when: a new edition is deployed to preview and compared
with the git-built site, then to production; a second run with no new edition makes one conditional
request and stops; a `held` edition is refused; no Cloudflare secret exists on Hugging Face.

**Architecture and location (D155).** Read `docs/minetl/ARCHITECTURE.md` before any brief below; it governs.
Code goes in `src/minetl/` and `catalog/minetl/`; wherever a brief names `src/ama/…` as a file to create
or change, the file is created under `src/minetl/` instead and `src/ama` is not edited. `minetl` imports
nothing from `ama`, which is deprecated (D162): a slice copies the pure module it needs into minetl, with its tests. S1.1 is replaced by **MT0**: the package skeleton,
`core/`, the import-graph test, `catalog/minetl/publish.yaml` with the ids, the naming test, pytest
markers and the suite time; done when the diff touches nothing under `src/ama`, `data/` or `site/`.
`claude/hf-store` and `claude/sources-robust` are ported by S1.3, S1.5, S1.2 and slice 5 as BACKLOG.md's
audit says, not merged. Cards (S1.3, S1.6): the architecture's section 12 (D156): generated, with build
block, data version, changelog and deterministic SVG visuals.

**S1.2b, S1.2c: the MINOCC database (D163).** Sonnet 5.5. **S1.2b, acquisition:** work D83's ladder in
order and record each step's result on the status row: (1) is a pinned copy already in `drksci/ama-evidence`
(the catalogue marks the product `staged`)? If so, copy it by hash to `minetl-ops/staged/`; (2) another
official distribution of the same product (data.qld.gov.au, the GSQ open data portal), terms read first;
(3) one fetch with a real headless browser, `scripts/browser_fetch.mjs`; (4) ask the owner for a copy. Never
solve a CAPTCHA, log in, or work around bot protection. Record the zip's SHA-256 and the database's release
date. **S1.2c, the `access` connector** (`src/minetl/connectors/access.py`, logic copied from AMA's
`stage/extract.py`): list tables, export every one with `mdbtools`, keep column types and the difference
between null and empty, write each to `source/au_qld_minocc_db/<table>`; row counts equal `mdb-count`.
Check first that `mdbtools` can be had in the Job image, and say how. **S1.4** then joins the two sources
on the occurrence number with `int_text`, harmonises the database's tables with
`catalog/mappings/au_qld_minocc_db.yaml`, and keeps every disagreement as statements.

**Scope: minetl only (D153).** Every brief below builds the independent data product `drksci/minetl`.
Where a brief says to switch the AMA site build to a Hub edition, to remove `data/` from git, to move or
rename the bucket `ama-evidence`, or to change the existing explorer or `site/`: that part is **not
done**; it waits for the integration design. `ama-evidence` and `ama-slice-test` are deprecated and kept;
the four staged Queensland sources still read from `ama-evidence` until `minetl-ops/staged` replaces it.
LG1 applies to minetl's published tables, not to the existing explorer or committed data.

**S1.6 with MN1, the minetl Worker (D152, D157, D158).** Read `docs/minetl/ARCHITECTURE.md` sections 11 and
12 and `docs/minetl/IDENTIFIERS.md`. Sonnet 5.5; Opus reviews caching and the webhook. `apps/minetl/`: one
Worker, `drksci-minetl`, route `drksci.com/dossier/minetl*`. It resolves a permalink to a URN, reads the
current commit, the edition manifest and `cards/<urn>.json` from the Hub, renders, and caches by commit;
JSON and images only, never Parquet. Five-minute lookup of the current commit, stale-while-revalidate,
`/hooks/hub` checked against a secret, `/urn/<urn>` answering 301. Slice 1 pages: status, the two dataset
cards, the table cards of `au_qld_minocc`. Deployed with local `wrangler`, on code change only. Done when:
a contract test holds the page and the README to the same card-data fields; a new edition appears with no
deploy; with the Hub unreachable the last render is served with a stale banner; it runs on the free plan.
The existing explorer and `/dossier-ama…` pages are not touched.

**Facets (D151).** Read SPEC-PIPELINE section 24. EN1 builds `src/ama/facets/runner.py` and the schema of
`catalog/facets/*.yaml` (a Pydantic model), with the two worked facets, a DAG test and the rename of the
explorer's `facet:` key to `filter`. Every later task that the briefs call a routine, stream, derivation
or product delivers a facet file and its executor module. A binding the runner never uses fails a test.

**Module layout.** Where a brief names an older path, SPEC-PIPELINE section 22.2 governs, and 22.5 says
which slice moves which of today's modules. Every task adds `tests/test_architecture.py` cases for the
packages it creates. A new source, routine, stream or product is a catalogue entry and one module.

### TS1. The Irvinebank test set and its report (Sonnet medium; Opus high designs the page)

Read SPEC-PIPELINE sections 13.5 and 13.9, D129, and `tests/fixtures/irvinebank/expected.yaml`. First part is
slice task S1.6b; every later slice and enrichment task extends it and updates the fixture's `basis`
marks. Files: `tests/test_irvinebank.py` (reads the fixture against an edition; honours `from`),
`src/ama/quality/testsets.py` (the same comparison as an edition check, writing
`status/testsets/irvinebank.json`), `src/ama/report/testset.py` and its template (the page), the deploy
build (publishes the page to the preview site), the status table and Discussion comment (the link). The
fixture is corrected only with a stated reason and never to make a failing edition pass. Done when: for
each site and group the page shows what was retrieved by layer and record against the checklist, what
enrichment added with provenance and confidence, what is still missing with the slice or task that
supplies it, and the site dossier; an expectation that applies and is not met holds the edition; an
expectation not yet due is shown as such and fails nothing; the page carries the edition id and
earlier editions' pages stay reachable.

### RD1. Retrieval of source detail (Sonnet medium; Opus reviews the linking rule)

Read SPEC-PIPELINE section 13.6, D126, SPEC-MODEL sections 4 and 6. Built inside slices 4 to 8, not as a
separate pass. Files: `catalog/sources/au.yaml` and `catalog/services/` (new: every layer of each map
service with its state), the connectors (read by attribute and object id where a server fails geometry),
`catalog/mappings/` and crosswalks (Portal, vent, decline, winze, stope one to one; `direction`,
`commodity`, `rem_status` mapped), `src/ama/features.py` (geometry type kept; key before place; the
weighted `nearest` with runner-up; cross-layer `same_as`), tests. One small request per new layer first.
Done when: the retrieval expectations of the Irvinebank fixture hold (openings by `minocc_id` 9 and 14,
Portal kept, Great Southern's 9 openings counted once, layers 62, 44, 60, 14 and 25 ingested with their
geometry); the statewide counts of link rules before and after are in the pull request with a sample of
100 changed links a person has checked; no crosswalk maps two vocabulary terms to one; a layer added by
the publisher is reported by the weekly run.

### GR1. Mine groups (Opus high designs; Sonnet medium builds; lead reviews)

After slice 8 and RD1. Read SPEC-PIPELINE section 13.7, D127, SPEC-MODEL section 4, SPEC-IDS, D118. Files:
`catalog/ontology/site_kind.yaml` through the proposal route (`MINE_GROUP`), `src/ama/groups.py`,
`src/ama/registry.py`, `src/ama/pages.py` (a group's page), tests. Done when: the three groups of the
fixture exist as sites with stable ids; each membership has a relation, a method, a confidence and a
basis; each of the 16 small sites near Governor Norman is a member or is listed as not one with the
reason; a group's `site_items` lists its members' workings once; group values are derived from members
and marked so; the share of sites in a group, by method, is reported statewide as aggregates.

### EN10. Workings from documents and plans (Opus high designs; Sonnet medium builds)

Depends on EN3, EN4 and GR1. Read SPEC-PIPELINE sections 12.5 and 13.8, D128, D120, SPEC-MAPS-DATASET. Files:
`src/ama/enrich/workings.py`, `catalog/enrich.yaml`, prompts with a labelled sample, tests. The test set
only, until its report is accepted. Done when: every extracted working is a feature with type,
dimensions where stated, provenance, confidence and evidence ids; a working known to a GIS layer and a
document is one feature; a feature with no position says so; for Governor Norman the report shows the
adits, portals and declines found, or names the documents read and says they were not found there.

### IM1. Terrain from both LiDAR services, at native resolution (Opus high designs the views; Sonnet medium builds)

Depends on ES2. After the last ingestion slice; Vulcan's selection first. Read SPEC-PIPELINE section 11.9,
D124, SPEC-IMAGERY sections 3 and 4, D88 to D90. Files: `catalog/imagery.yaml` (both services, native read
resolution, resampling, preview size, request budget, fallbacks), `src/ama/imagery/terrain.py`,
`src/ama/imagery/publish.py`, `src/ama/imagery/display.py`, the site page's terrain section, tests,
`docs/COSTS.md`. One small request per service first, to learn each one's limits and whether `QldDem`
has data at Vulcan. Done when: for `AMA-AV7MT7WMSC` both services were tried and each result is a row
(data, or no data, with the request); every epoch found is listed; the native windows are COGs in
`drksci/minetl-imagery`, labelled non-commercial; hillshade, slope, local relief model and sky-view factor
are derived from the native surface with no resampled read between; the detail preview is at least
1,024 px and the page can zoom to 1 m; the 13 shafts of the underground-workings layer are overlaid on
the detail view and the pull request shows it beside today's view; GA 5 m and DEM-H appear only as
marked fallbacks; bytes and requests per site are reported before any wider selection is run.

### VF1. Derived values (Sonnet medium; Opus reviews the rules)

Read SPEC-PIPELINE section 12.5, D125, SPEC-UOD sections 4 and 6, `catalog/ontology/derivations.yaml`.
Built in parts: the first is slice task S1.4c; each later slice adds the rules its source makes
possible (linked-feature rules from slice 4). Files: `catalog/ontology/derivations.yaml`,
`catalog/ontology/patterns/` (new: name and remark tokens, unit phrases), `src/ama/derive/` (rules as
pure functions), `src/ama/registry.py` (the step), `src/ama/hub/status.py` (fill rates), `pyproject.toml`
(`pint`), tests. Done when: every rule has a version, a reliability, tests and a D37 identity, and a
change without a version bump fails; depth and length are parsed only where a unit is present, with
feet, fathoms, chains and metres converted and the phrase kept as the basis; no `source` value is
overwritten (a test); `status/fill_rates.parquet` gives, per attribute and source, the shares known
from source, derived, inferred, unknown and not applicable; the pull request states the fill rates
before and after as aggregates, and a labelled sample of 100 parsed values with the share a person
agrees with.

### EN9. Inferred values (Opus high designs prompt and calibration; Sonnet medium builds; lead reviews budget)

Depends on EN3, EN6 and VF1. Read SPEC-PIPELINE sections 11.6 and 12.5, D120, D125, SPEC-UOD section 7.
Files: `src/ama/enrich/infer.py`, `catalog/enrich.yaml` (the step, model id and revision, prompt version,
caps), `catalog/enrich/prompts/` with the labelled sample, the site page and card (values shown by
default with provenance and band; the toggle on by default), `docs/SPEC-UOD.md` sections 7 and 8,
`docs/COSTS.md`, tests. Done when: the step runs only on `inferable` attributes still `unknown` after
VF1; output is in `__inferred` columns only, with confidence, model, prompt version and evidence item
ids; calibration on the committed sample is reported and an uncalibrated prompt publishes nothing; the
monthly cap is checked before every call and a dry run prints an estimate; for `AMA-AV7MT7WMSC`,
`depth_m`, `length_m`, `working_type` and `era` are each filled or explicitly `unknown` with provenance.

### ES3. Proposed vocabularies through the automated checks (Sonnet, medium)

Depends on ON1. Read SPEC-PIPELINE sections 12.1 and 12.4, D112, and
`catalog/ontology/proposed/README.md`. Run each of the nine proposed files through ON1's acceptance
checks; those that pass go live (moved to `catalog/ontology/`, with a term-count assertion in
`tests/test_ontology.py`; `document_type` takes its additions and version 2). No human gate; review is
after the fact. Done when: every proposed file is live, or dropped with the failing check named; the
`ontology` table of the next edition lists what is live; the status Discussion's digest names them.

### EN1. Enrichment framework (Opus high designs; Sonnet medium builds)

Read SPEC-PIPELINE section 11. Files: `src/ama/enrich/` (new: `app.py`, `budget.py`, `compact.py`,
`tables.py`, `dossier.py`), `catalog/enrich.yaml`, tests. The app with its own environment; the selector
for a budgeted slice; the link-table columns; `site_items` and `site_dossiers` built from what ingestion
already has (members, features, related sites). Done when: with no connector at all, the Vulcan dossier
row exists with categories 1, 2, 4 and 16 `searched_found` and the rest `not_searched` with reasons; a
second run is all memo hits; a run with a budget of ten sites leaves the eleventh site's earlier output in
place; and the time to mount all sites with ten selected is measured and reported.

### EN2. Document indexes and linking (Sonnet, medium; licences read by the lead)

Read SPEC-PIPELINE sections 11.4 and 11.5, SPEC-INGEST section 10, `docs/qld-report-files.md`. Files:
`src/ama/enrich/connectors/gsq.py`, `src/ama/enrich/link.py`, tests, `docs/research/` (the measurement).
**First step:** for each document system reachable by plain requests, 50 documents at random across
decades: the share with a publisher text file, with a text layer, and passing the usability test; report
before building anything else. Then the GSQ index in full, `documents`, and `document_sites` by key,
tenure, footprint and name with place. Done when: the measurement is written up; for Queensland the key
links are used as ground truth and the precision of the footprint and name methods against them is
reported; Vulcan's reports are linked, with the count by key beside the 3 by keyword.

### EN3. Document files and publisher text (Sonnet, medium)

Depends on EN2. Files: `src/ama/enrich/document.py`, `src/ama/enrich/text.py`, tests. Files to evidence
under the gate and a byte budget; text by the order of section 11.5; the usability test; `pages`. Files
that only a non-cloud address can fetch are queued for the evidence workflow, not fetched from the Job.
Done when: Vulcan's three reports have `pages` rows with `text_origin` and the test's result; the run
record gives bytes and requests per document; every item carries its licence class and evidence; report files with no stated licence are published
with `licence: not stated` (D114).

### EN4. Our OCR (Opus designs the evaluation; Sonnet builds)

Depends on EN3 and H4. Files: `src/ama/enrich/ocr.py`, the Job definition, tests. Only pages with
`text_origin: NONE`; a minute budget and a cap in `catalog/enrich.yaml`; model id and revision on every
row. Done when: the estimate, the cap and the actual cost of the first batch are in the report, and a
re-run calls the model for no page it has read.

### EN5. Link-only connectors (Sonnet, medium; terms read by the lead)

Read SPEC-PIPELINE section 11.7 and D104. Files: `src/ama/enrich/connectors/heritage_qld.py`, one file per
further host, `catalog/enrich.yaml`, tests. For each host, `robots.txt` and terms are read and recorded in
its catalogue entry before code is written. Queensland Heritage Register first (open data, a boundary join, not link-only in the strict sense).
Trove through the National Library's API only (D108): link-only, behind `TROVE_API_KEY`; the API's terms
are read and recorded first; with no key the connector does nothing and writes `not_searched: no API key`.
No other connector waits for it. Done
when: Vulcan's categories 12 to 15 are each `searched_found`, `searched_none`, or `not_searched` with the
host's rule quoted.

### EN6. Classification (Sonnet, medium; Opus reviews the rules)

Depends on ES3. Read SPEC-PIPELINE section 12. Files: `src/ama/enrich/classify.py`,
`catalog/crosswalks/` (one SSSOM file per system and field), `catalog/enrich/rules/`, tests. Done when:
no item row has a null classification value; the per-column table of shares filled by each step and left
`UNKNOWN` is in the report; the model step exists, is off, and its dry run prints an estimate.

### EN7. Tenements, related sites, context (Sonnet, medium)

Depends on T11 for tenements. Files: `src/ama/enrich/related.py`, tests. Related sites by name family,
field, shared tenement and shared party; access and land context from registered live resources (D46).
Done when: Vulcan's related sites include the five of SPEC-PIPELINE section 13.1 and the unmerged second
"Vulcan" is reported to the resolver's review list.

### EN8. Dossier, card and page: the Vulcan acceptance (Opus high designs the page section; Sonnet medium builds)

Read SPEC-PIPELINE sections 11.8 and 13.4. Files: `src/ama/sitepayload.py`, `src/ama/sitepages.py`, the
card generator, tests. Links are shown by the confidence bands of section 11.8 (D111), the same rule on the page, in the dossier
and on the card; the page carries the "Data edition X, date; N sources stale" line. Done when: every point
of section 13.4 holds for `AMA-AV7MT7WMSC`, with the evidence in the pull request.

### ON1. Deterministic vocabulary and mapping proposer (Opus high designs the checks; Sonnet medium builds)

Read SPEC-PIPELINE section 12.4 and D112, SPEC.md section 6, `docs/ontology-proposed/`. Files:
`src/ama/ontology/` (new: `propose.py`, `accept.py`, `overlay.py`), `src/ama/config.py` (overlay loading
only), `src/ama/job.py` (the step), tests. No model. The proposer, the six acceptance checks, the overlay
files published with the edition and listed in its manifest, the weekly digest, and the names-only
`places` table of mining fields and districts. Never touches a `pinned: true` block. **First step, before
it is switched on:** replay the recorded quarantines and drift reports and report how many it would have
resolved, and have the lead mark how many of those resolutions are right. Done when: that report is in the
pull request; a proposal that conflicts with an existing rule, leaves a value unmapped, disagrees with
`reference.py`, or touches a pinned block is dropped with the check named; an accepted change gives a
byte-identical rebuild from the overlay; switching the step off restores quarantine as before.

### ON2. Model-assisted proposer (Sonnet, medium; lead reviews prompt and budget)

Depends on ON1 and EN6. Read SPEC-PIPELINE sections 11.6 and 12.4. Files: `src/ama/ontology/model.py`,
`catalog/enrich.yaml`, tests. Runs in the enrichment Job only, under a token budget and a cap, cached so a
rebuild calls nothing; the same acceptance checks; accepted values stamped `inferred` with confidence and
the model's id and revision. Done when: the dry run prints an estimate; the first batch's estimate, cap
and actual cost are in the report; no accepted value lacks its stamp.

## Tasks

Common to every brief: read `AGENTS.md` and `docs/SPEC.md` in full first, plus the
companion spec the task names (map tasks T4, P5, P6 and P7 also read
`docs/CARTOGRAPHY.md` and record its checklist in the pull request); work on branch `claude/<task id>-<slug>` created from
`claude/ama-foundation`; open a **draft** pull request with base `claude/ama-foundation`;
follow SPEC section 13; finish by reporting what ran, with counts, and what did not.

### T1. Fetch kinds `arcgis` and `csv_zip`, with QLD and NT (Sonnet): done

Merged. See the gate record.

### T2. Sources NSW, WA, VIC, federal; commodity follow-ups (Sonnet)

Depends on: T1. Files: `catalog/sources/au.yaml`, new mapping files, `data/**` for the
new sources, `src/ama/transform.py` and `tests/test_transform.py` only for the one new
op below, `docs/SOURCES.md` (state column), generated `docs/LICENCES.md` and
`data/gold/sources.json`.

Do:
1. Add `au_nsw_mineview` (priority 40, `admin1: AU-NSW`), `au_wa_minedex` (50,
   `AU-WA`), `au_vic_minsite` (60, `AU-VIC`, `status_available: false`, every status
   `UNKNOWN`) and `au_nat_mineview` (90, `admin1: null`) with the endpoints in
   SOURCES.md. Fill every licence field of SPEC section 4 from the publisher's own
   page; use `licence_evidence: inferred` and say why if you could not read one.
2. NSW and federal native ids are URIs: use the last path segment only if it is unique
   across the layer (check), otherwise the whole URI.
3. Add one mapping op, `codes`: split on a separator and keep the leading run of
   letters of each part, upper-cased (so `Au(vs);Ag(vs)` gives `AU`, `AG`). Unit-test
   it, bump `PIPELINE_VERSION`, and use it to map all commodities for QLD and NT.
4. Choose `buckets` per SPEC section 3. Run fetch, pipeline, gold, licences, checks.

Done when: the gate checklist passes for seven sources; silver rows and legacy counts
per source are in the pull request; SA Parquet bytes are unchanged.

### T3. Cross-source resolution and survivorship (Opus)

Depends on: T2. Files: `src/ama/gold.py`, `catalog/pins/merges.yaml` (new, may hold
empty lists), `tests/test_gold.py` (new), `data/gold/**`, `docs/resolution-report.md`
(new).

Do: implement SPEC section 7 in DuckDB SQL plus the minimum Python needed for
clustering, over every silver row with coordinates. Keep it deterministic (explicit
`ORDER BY` wherever a tie can occur). Assign `admin1` to sites anchored on a national
source from the nearest state-sourced member, else leave null. Unit-test with a
synthetic silver fixture: an xref pair, a name-and-distance pair, two same-source
neighbours that must not merge, a pinned merge, a pinned split, a cluster whose anchor
has `UNKNOWN` status. Write `docs/resolution-report.md`: clusters by size, edges by
rule, sites per region before and after merging, 50 matched pairs and 50 near misses
(name, source, distance, similarity) chosen by a fixed rule so the report is
reproducible, and your own assessment of which thresholds look wrong.

Done when: gate checklist passes; `test_gold_contract` passes unchanged; every `ama_id`
anchored on a state source before this task is unchanged (assert it in the pull request
with a query); the report exists.

### T4. Site screens in the drksci design system (Sonnet)

Depends on: T3. Also read `docs/SPEC-DEPLOY.md`. Files: `site/**`, `tests/ui_smoke.mjs`
(new), `scripts/gen_tokens.*` (new) if tokens are generated.

Do: build the routes of SPEC section 10 (site permalink, Licences and sources from
`data/gold/sources.json`, Data, About) with filters in the URL hash; restyle with the
`--ds-*` tokens and the component mapping of SPEC-DEPLOY section 5, light and dark;
show per-site sources with licence and required attribution; turn on MapLibre
clustering. Plain ES modules, relative URLs only, no dependencies beyond the two CDN
libraries already used.

Done when: `node tests/ui_smoke.mjs` (Playwright is preinstalled in the cloud
environment) passes the acceptance tests of SPEC-DEPLOY section 7 that need no
deployment; screenshots at 1280 and 390 px in both themes are in the pull request.

### T5. Deploy and Actions hardening (Sonnet)

Depends on: T4. Also read `docs/SPEC-DEPLOY.md`. Files: `.github/workflows/**`,
`wrangler.jsonc`, `scripts/build_site.sh`, `README.md`.

Do: verify the Wrangler commands and the static-assets headers file against current
Cloudflare documentation and correct `deploy.yml` if needed; add cache headers; make
`sync.yml` open an issue when a run fails and create the `drift` label if missing; add
the UI smoke test to CI. Add no secrets and change no route on drksci.com. List every
repository or Cloudflare setting the owner must change.

Done when: CI is green; the pull request states plainly which workflows could not be
exercised and why.

### T6. README and notices (Haiku)

Depends on: T5. Files: `README.md`, `NOTICE`.

Do: write a README with the quickstart of SPEC section 2 and three example DuckDB
queries, each of which you ran; keep NOTICE pointing at the generated
`docs/LICENCES.md`.

Done when: every command in the README was run as written.

### T7. Storage port (Sonnet; design reviewed by the lead)

Depends on: T2. Read SPEC section 8 and `docs/research/storage-ports.md`. Files:
`src/ama/store.py` (new), `catalog/storage.yaml` (new), `tests/test_store_contract.py`
(new), `pyproject.toml` (add `fsspec`), small call-site changes in `gold.py`,
`licences.py` and `site/index.html` so paths come from the port and `index.json`.

Do: implement the `Store` protocol on fsspec exactly as specified, the logical
`ama://` URIs and the YAML configuration; write the twelve contract tests; prove the
worked example by switching the gold layer between two bases in a test with no code
change. Do not add s3fs or any network backend yet.

Done when: contract tests pass for `memory://` and `file://`; committed data bytes are
unchanged.

### T8. Features layer (Sonnet)

Depends on: T7. Read SPEC section 9. Files: `src/ama/schema.py` (add `SILVER_FEATURES`
and `GOLD_FEATURES` as specified; this is the sanctioned schema change),
`src/ama/transform.py`, `src/ama/gold.py`, tests, catalogue entries and mappings for
`au_wa_wabmines`, `au_vic_shafts`, `au_qld_mineopenings`, data.

Do: add `entity:` handling so a source's silver uses its entity's schema; build the
three feature sources (licence fields required; the QLD openings licence was not
located, so it is `redistribute: false` until confirmed); link features to sites as
specified. WA has about 190,000 rows: choose buckets accordingly and keep every file
under 25 MB.

Done when: gate checklist passes; the pull request gives feature counts by type and
remediation status and the share linked to a site.

### T9. Terrain, hydrology and imagery products (Opus for analysis, Sonnet for plumbing)

Depends on: T7. Read `docs/SPEC-ANALYSIS.md`. Two sessions in sequence: Opus writes the
analysis functions and fixture test; Sonnet wires the CocoIndex components, sharding
and workflow.

Done when: the fixture site's products match the recorded fixture values within the
stated tolerances and a shard of sites runs inside the Actions budget.

### T10. 3D model, L0 and L1 at the fixture site (Opus; lead reviews modelling decisions)

Depends on: T8, T9. Read `docs/SPEC-3D.md`. Experimental L3 and L4 at the fixture only
after the lead confirms the documents are usable.

### T11. Tenements (Sonnet)

Depends on: T7. Read SPEC section 9. Size the layer first and report before committing
any data; expected to need object storage.

### P1. Hydrology engine (Opus)

Depends on: T9. Read `docs/SPEC-PROSPECTING.md` section 3. Files: `src/ama/hydro/**`,
tests. Choose the library by reading its current documentation and testing it; build
network, Strahler order, reaches, catchments and height above drainage; pass the
synthetic-surface tests listed in the spec; run the Palmer River fixture and report
reach counts and run time.

### P2. Scoring model and parameters (lead or Opus)

Depends on: P1. Section 4. Files: `catalog/models/alluvial_gold_v0.yaml`,
`src/ama/prospect/**`, tests. Every parameter gets a starting value with a written
reason, a low and high bound, and `status: hypothesis` unless a source was actually
read. Unit-test each component on hand-built reaches; contributions must sum to the
score exactly.

### P3. Validation harness and report (Opus; reviewed by the lead)

Depends on: P2. Section 5. Files: `src/ama/prospect/validate.py`,
`docs/prospecting/validation-alluvial_gold_v0.md`. Hold-out sites must be provably
absent from the inputs (a test asserts it). Report the capture curve against both
baselines and state plainly whether the model beat them.

### P4. Access and hazard layers (Sonnet)

Depends on: T8. Section 6. First verify Queensland sources for fossicking areas,
tenure, parks and heritage places with their licences, and report before building.
Default verdict is `UNKNOWN`.

### P5. Prospecting interface (Opus high designs; Sonnet builds to the approved design)

Depends on: P2, T4. Section 9 and the mockups. Target cards, "why here" panel,
re-weighting in the browser, confidence, access and hazard layers, upstream trace.

### P6. Field sheet and evidence report (Opus high designs; Sonnet builds)

Depends on: P2. `docs/SPEC-EXPORT.md`. A georeferenced PDF sheet and a report built
from the component and provenance tables, no language model.

### P7. "Send to..." exports (Sonnet)

Depends on: T7. `docs/SPEC-EXPORT.md`. One writer per format as a pure function, the
presets, the automated acceptance tests, and a checklist for the three manual import
checks, which a person performs and records.

### PM1. Sheet recipes and editions (Sonnet; design reviewed by the lead)

Depends on: P2, T7. Read `docs/SPEC-MAPS.md` sections 3 and 4. Files:
`catalog/sheets/map-au-001.yaml`, `src/ama/maps/**`, tests. Recipe loading, the
edition manifest and id, immutability, the index and feeds, and the publish gate that
refuses `status: published` when a gate is unrecorded. Test the gate both ways.

### PM2. Shared app template and the move to `apps/` (Sonnet)

Depends on: T4, T5. Sections 6 of SPEC-MAPS and SPEC-DEPLOY. Move `site/` to
`apps/ama/`, extract `apps/_shared/`, parametrise the build script and deploy workflow
by app, and keep AMA's page and smoke test passing at every commit.

### PM3. Goldspur pages (Opus high designs the templates; Sonnet builds)

Depends on: PM1, PM2, P5. The index and map pages from the mockups, the method and
access pages, share images and feeds. Record the CARTOGRAPHY checklist.

### PM4. Print sheets at A3 and A1 (Sonnet; cartographic review by the lead or Opus)

Depends on: P6. The sheet template with drksci furniture and the conventions of
SPEC-MAPS section 1; compare the two vector PDF routes in CARTOGRAPHY.md.

### PM5. First series recipes (Haiku for the files, Opus for the data-sufficiency check)

Depends on: P3, PM1. Recipes for the candidate sheets; for each, the count of hold-out
sites and a keep-or-drop call.

### C1. Card schema and generators (Sonnet; schema reviewed by the lead or Opus)

Depends on: T7. Read `docs/SPEC-CARDS.md`. Files: `src/ama/cards/**`,
`catalog/card.schema.json`, `catalog/card.context.jsonld`, tests. Start with dataset and
site cards, which need nothing unbuilt; the CI check that every published entity has a
valid card; changelog entries only on a content-hash change.

### C2. Card component (Opus high designs; Sonnet builds)

Depends on: C1, T4. The compact and expanded card, version switcher and compare view
in the app, from the mockups.

### C3. Embedding cards in downloads (Sonnet)

Depends on: C1 and the writer it embeds into (P6, P7, B2). PDF, EPUB, bundles, Parquet
and GeoTIFF, each with a read-back test.

### B1. Book templates and editorial rules (lead or Opus)

Depends on: PM4. Read `docs/SPEC-PUBLICATIONS.md`. The Typst template for the A4 guide,
the authored text (how-to, legend, notices, method), and the rules for drafted text.
Settle the two open points in section 3 first.

### B2. Book build: PDF and EPUB (Sonnet, to templates designed in B1 by Opus high or the lead)

Depends on: B1, PM1. Recipes, chapter and volume components, the EPUB writer, and every
check in section 4, including EPUBCheck in CI.

### B3. Pilot volume: Palmer River guide (Sonnet build; Opus review of drafted text against sources)

Depends on: B2 and a published sheet `MAP-AU-001`.

### B4. Book pages and feed entries (Sonnet), state-volume recipes (Haiku)

Depends on: B3, PM3.

### S1. Permalink routing and on-request pages (Opus high designs the page templates; Sonnet builds routing and rendering)

Depends on: C1, T5. Read `docs/SPEC-PERMALINKS.md`. Verify the Workers static-assets
file limits first. Card shards, the Worker script, canonical and slug redirects,
`redirects.parquet` from the gold step with its test, tombstones, `noindex` by host.

### S2. Metadata, structured data and sitemaps (Sonnet)

Depends on: S1. Titles, descriptions, breadcrumbs, JSON-LD chosen after checking
current search-engine guidance, share images, sitemaps and index; Lighthouse thresholds
set from a first measurement.

### S3. Cross-links (Sonnet)

Depends on: S1, PM3. Nearby sites, same goldfield, maps and books that include a site,
and the reverse links from maps and books.

### H0. Hugging Face slice (Sonnet; reviewed by the lead)

Blocked until `HUGGINGFACE_TOKEN` is an Actions secret and the namespace is chosen. Read
SPEC-HF.md. Files: `src/ama/publish.py` (new), `tests/test_publish.py`,
`.github/workflows/hf-slice.yml` (manual dispatch only). Publish the Palmer River
fixture (gold rows inside `[143.7,-16.6,144.4,-15.9]`, with their members and silver
rows) to a **private** scratch dataset in one `create_commit`, tag it, and read it back
by commit hash with DuckDB and `datasets`. Measure whether Parquet written with
content-defined chunking is still byte-identical between two builds, and report upload
size for a one-row change with and without it. Done when: the round-trip, idempotence
and stale-parent tests of SPEC-HF section 8 pass in the workflow run, and the token
appears in no log.

### H1. Mirror to Hugging Face (Sonnet)

> **Proposed successor (2026-12-21, not built):** replaced by tasks PP5 to PP9 and ES1 under "Pipeline, estate and enrichment" above ([PIPELINE.md](minetl/PIPELINE.md) section 15). Kept for the record.

Depends on: T7, C1. Read SPEC section 8.1 and `docs/research/huggingface.md`. Files:
`src/ama/publish.py`, the dataset-card generator, tests, a step in `sync.yml` that runs
only when the secret `HUGGINGFACE_TOKEN` is set. Publish with one `create_commit` against the expected
parent plus a tag, never through per-file file-system writes; verify the calls against
current `huggingface_hub` documentation first. Without a token the step is skipped with
a notice. The dataset is created private.

### H2. Switch the canonical store to Hugging Face (Sonnet; reviewed by the lead)

> **Proposed successor (2026-12-21, not built):** replaced by tasks PP5 to PP9 and ES1 under "Pipeline, estate and enrichment" above ([PIPELINE.md](minetl/PIPELINE.md) section 15). Kept for the record.

Depends on: H1 having run cleanly for several syncs, and the owner's go-ahead. Make
Hugging Face the default base in `catalog/storage.yaml`, publish editions instead of
committing data to `main`, reduce `data/` in git to fixtures, pin the edition in CI and
in the site build.

### H3. Licence gate, dataset cards and edition manifest (Sonnet; gate reviewed by Opus)

> **Proposed successor (2026-12-21, not built):** replaced by tasks PP5 to PP9 and ES1 under "Pipeline, estate and enrichment" above ([PIPELINE.md](minetl/PIPELINE.md) section 15). Kept for the record.

Depends on: H1, C1. The gate function and its adversarial test (SPEC-HF section 7);
README dataset cards generated from the card schema with `configs` for every table;
`editions/<id>.json` written last; the generated changelog. Done when: the viewer API
reports every config valid on the private repositories, and the gate test fails if the
gate is removed.

### H4. OCR pilot on a GPU job (Opus designs the evaluation; Sonnet builds)

Depends on: H3, a document source with a confirmed licence, and credit for Jobs. Run two
candidate models from research/huggingface-compute-models.md over the same 200 pages,
hand-check 40, record character error rate, cost and minutes, and publish `pages` with
full stamps. Done when: the report names a model or says none is good enough.

### H5. Site text embeddings on the runner (Haiku builds, Sonnet reviews)

Depends on: H3. One permissively licensed small model on CPU; `site_text_embeddings`
with stamps; a test that the same input gives the same vectors.

### IM1. Imagery port and Digital Earth Australia adapters, fixture slice (Sonnet; reviewed by the lead)

Read SPEC-IMAGERY.md. Files: `src/ama/imagery/` (new: port, `stac_cog` adapter, selection,
chip writer), `catalog/imagery.yaml`, `tests/test_imagery*.py`, an `imagery` dependency
group. Check `pystac-client` and `rasterio` against current documentation first. Capture
the full series for the fixture site and for 20 Palmer River sites; publish to a private
dataset; report real chip sizes, request counts and minutes, and correct the estimates
in the spec. Done when: the acceptance tests of SPEC-IMAGERY section 6 pass.

### IM2. Historical aerial photographs (Sonnet; licence read by the lead)

Depends on: IM1. Read the licence that covers Geoscience Australia's scanned frames (not
only the index) and record it; if it allows, the `aerial_frames` adapter and index for
the fixture areas. If not, index rows only and say so.

### IM3. Scale-out by interest tier (Sonnet)

Depends on: IM1, I1 (interest inputs), H3. Tiers 1 and 2 in full, then `current` and
`earliest` for every legacy site, as a resumable scheduled job with a budget.

### IM4. Other countries (Sonnet)

Depends on: IM1 and reading the Copernicus Sentinel terms. Earth Search Sentinel-2
through the same `stac_cog` adapter.

### UX0 to UX5. Explorer redesign (lead designs and reviews; Opus at high effort for every design and visual pass; Sonnet only for plumbing)

Read SPEC-UX.md section 10 for the split. UX0 is a static prototype on real data under
`docs/ux/` for the owner to react to; UX1 to UX5 are separate pull requests against
`site/` after M1, each with Playwright screenshots at desktop and phone widths from the
workers.dev preview, the existing smoke test still passing, and the budgets of SPEC-UX
section 9 asserted. No production deploy from a task session.

### OS1. OpenSpec migration and roadmap (Sonnet, medium, with Haiku, low, for per-file back-fill; lead reviews)

Depends on: pull request #27 merged. Create `openspec/` by hand in the tool's format
(the installer is not run by a session): one capability spec per domain with
`## Purpose` and `## Requirements`, each requirement stating SHALL or MUST on the line
after its header and at least one `#### Scenario:` with WHEN and THEN; requirements are
moved out of `docs/SPEC-*.md`, which keep the design narrative and a pointer. One change
per feature ever requested, done ones archived with tasks ticked and their pull requests
linked. `scripts/roadmap.py` generates `ROADMAP.md` grouped by dossier (AMA, Goldspur,
drksci.com integration, platform and data) from the `openspec/` tree and the delegation
plan's model and effort; CI runs `npx @fission-ai/openspec validate --all --strict`, the
archived check, and `roadmap.py --check`. Done when: CI is green and the report gives
counts of done, in progress, proposed and blocked, and anything found missing.

### W1. Weather port and wet-area footprint (Sonnet, medium)

Read SPEC-WATER.md. SILO and Open-Meteo adapters behind one port, the cell index of
sites, thresholds as versioned config, the daily footprint artifact, the funnel counts.
Slice: five Palmer River sites, seven days of observed and forecast rain. Done when: the
limits test passes and the 100-coordinates-a-request assumption is confirmed or corrected.

### W2. Catchment linking and runoff model (Opus, high; lead reviews the model)

Depends on: W1, T9 (terrain). Geofabric catchments and permanence per site, curve number
from land cover, antecedent index, recession; calibration check against gauges.

### W3. Outputs, archive and scoring (Sonnet, medium)

Depends on: W2, H3. The tables of SPEC-WATER section 4, the forecast archive, the scoring job.

### W4. Conditions view and card badges (Opus, high, for the design; Sonnet, medium, for wiring)

Depends on: W3, UX2. Goldspur conditions map and list; badges on AMA cards; caveats.

### ID1. Crosswalk and alias tables (Sonnet; reviewed by the lead)

Read SPEC-IDS.md. `ids/aliases.parquet` and `ids/same_as.parquet` written by gold;
`redirects.parquet` becomes a view of aliases; the test that every id ever published
still resolves. Done when: merging two fixture sites leaves the loser as an alias and
no alias chains.

### ID2. Resolver (Sonnet)

`ama.ids.resolve(id)` for every kind: page URL, table and key, storage location or proxy
URL. Done when: every example in SPEC-IDS resolves in a test with no network.

### R1. Resource registry and health check (Haiku for entry chores, Sonnet for the checker; lead reviews licences)

`catalog/resources/*.yaml` from docs/SOURCES-REGISTRY.md, a schema test, the generated
doc, and a weekly Action that refreshes capabilities hashes and health and opens an
issue on change.

### R2. Overlays for the explorer (Sonnet, medium; lead reviews)

Depends on: R1. Per SPEC-RESOURCES section 3: an overlay ships as a static file where the
licence allows; otherwise a narrow same-origin pass-through for that one layer. Done
when: a request for any unregistered host, layer or parameter is refused, nothing is
documented or listable, attribution shows with the layer, and no key reaches a response.
Parked until an overlay is actually wanted.

### Q1. Acquisition queue (Sonnet)

Depends on: I1 or the prototype tiers, H3. The queue table, priority derivation, status
transitions, backoff and the progress table (SPEC-RESOURCES section 5). Done when: a
re-sort after changed tiers keeps completed work and a missing adapter blocks only its
own state.

### DS1. Queensland document adapter, QDEX (Sonnet; licence read by the lead)

Depends on: Q1. The `DocumentSource` port and its first adapter, polite and conditional,
with provenance rows. Done when: the first 50 tier-1 Queensland sites are processed and
throughput and cost per 1,000 documents are reported. DS2 onward follow the queue's
state order, one adapter each.

### PL1. Figure detection, OCR and classification evaluation (Opus designs, Sonnet builds)

Depends on: DS1, H3, GPU job credit. The 300-page labelled sample and the candidate
comparison of SPEC-MAPS-DATASET section 5.

### PL2. Plans pipeline stages 1 to 7 (Sonnet)

Depends on: PL1. Rules first, open models, versioned tables, the licence gate on images.

### PL3. Claude tier-1 pass (Sonnet builds; lead reviews prompts and budget)

Depends on: PL2 and `ANTHROPIC_API_KEY`. Batches with cached instructions, Haiku then
Sonnet then Opus by measured need, token-counted estimate and hard cap, per-source
check that third-party processing is allowed. Done when: the estimate, the cap and the
actual cost of the first batch are all in the report.

### PL4. Georeferencing and vectorising, tier A (Opus)

Depends on: PL2. Control points, residuals, COG output, reviewed features feeding SPEC-3D.

### F1. Inferred disturbance footprints, experimental (Opus; reviewed by the lead)

Depends on: T9, T8. Read SPEC-3D section 2 on feature detection. A separate job and
optional dependency group using `geoai` with a permissively licensed small model on the
fixture site only; outputs `INFERRED` with model hash, prompt and threshold; compare
against the feature registers and report precision honestly before any wider run.

### O1. Harmonise sources to the universe of discourse (Sonnet; maps reviewed by the lead)

Depends on: nothing now. Read SPEC section 6.3. Add a `commodity` map per source into
the canonical symbols and a `commodity_symbols` silver column beside the source codes;
map each source's kind and working fields to `site_kind` and `working_type` terms;
extend the status test so every map (not only status) may produce only ontology terms.
Report, per source, the share of values harmonised and the values left as `OTHER`.
Do this together with I1 if convenient: both are the sanctioned schema change.

### I1. Interest inputs in silver (Sonnet)

Depends on: nothing now. Read `docs/SPEC-INTEREST.md` and
`docs/research/interest-profile.md`. Add the new silver columns (the sanctioned schema
change), map each source's size, production, depth, extent and kind fields with the raw
values kept, and move Western Australian infrastructure-type rows out of the default
site view by `site_kind`. Report coverage per source.

### I2. Interest model and calibration (Opus; reviewed by the lead)

Depends on: I1. The model file, the scoring with confidence and the `unranked` rule,
the labelled sample with a source per label, and the agreement report. State plainly
where the model cannot rank.

### I3. Better evidence for Western Australia and New South Wales (Sonnet)

Depends on: I1. Ingest the WA production and resource tables from the bulk download
and the NSW mineral occurrence layer as supporting sources (licence fields required),
joined by the publisher's own site ids.

### I4. Wire interest into lists, map, sitemaps and build order (Sonnet)

Depends on: I2, S2. Sorting, search ranking, symbol priority, sitemap thresholds and
the order of per-site components.

### V1. Component registry, stamps and run records (Sonnet; design reviewed by the lead or Opus)

Depends on: T7. Read `docs/SPEC-VERSIONING.md`. The registry and lock with the CI hash
check, `analysis_id` and `inputs_id` on rows and in file metadata, run records, and the
CocoIndex memo version derived from the registry in place of `PIPELINE_VERSION`. Start
with the components that exist (harmonise, resolve); committed data bytes may change
once, when the stamp columns are added, and must then be stable.

### V2. Version partitions, re-run and compare (Sonnet)

Depends on: V1 and at least one scored component (I2 or P2). The version partitions,
`ama.run` with subset selection, `ama.compare` with its report, and pinning in map and
book manifests.

### M1. Map module and Mapbox display (Sonnet)

Files: `site/map.js` (new), `site/app.js`, `site/index.html`, `scripts/build_site.sh`,
`.github/workflows/deploy.yml`, `tests/ui_smoke.mjs`. Spec: SPEC-DEPLOY.md section 4.1.
Done when: the smoke test passes unchanged with `AMA_MAP=maplibre` and no token; with
`vars.MAPBOX_PUBLIC_TOKEN` the preview shows a Mapbox style with our points, the opening
extent and first-points checks still pass, and the token appears in no committed file.

### M2. Interlaken evaluation (Sonnet; private, manual run only)

Files: `src/ama/publish_interlaken.py` (new), `.github/workflows/interlaken-eval.yml`
(manual dispatch), `docs/research/interlaken-eval.md`. Needs `secrets.MAPBOX_SECRET_TOKEN`.
Done when: the report states upload size and time, the quoted compute units, limits hit,
and whether a private tileset rendered; nothing public reads from Interlaken.

### M3. Open basemap for print and exports (Haiku check, lead review)

A test that every PDF, EPUB, static image and "Send to" builder names only basemap sources
whose catalogue entry allows redistribution, and fails on any `mapbox` source.

### T12. Optional mapping proposer (Sonnet, only if the owner asks)

SPEC section 6.4. Not scheduled.
