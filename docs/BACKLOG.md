# Backlog: minetl

One prioritised list for the data product described in [minetl/ARCHITECTURE.md](minetl/ARCHITECTURE.md)
(decisions D91 to D163); names are in [minetl/IDENTIFIERS.md](minetl/IDENTIFIERS.md). Delivery to consumers is in [minetl/DELIVERY.md](minetl/DELIVERY.md). Briefs are in [DELEGATION.md](DELEGATION.md); detail of each part is in
[minetl/PIPELINE.md](minetl/PIPELINE.md).

**Scope (D153).** minetl only.

**AMA is gone (D162, D166).** Its code, site and documents were removed (RM1, done); its last state is the tag `ama-final`.
Possible reuse of AMA's site or explorer as a consumer of minetl: undecided, no design, no items.

**Reading the tables.** Work is taken from the top; at most three items in progress (D59). Size: S a
day or less, M two to four days, L a week or more. Status: `done`, `in progress`, `ready`,
`designed` (waiting on dependencies).

**Who does what (D154).** Implementation is by **Sonnet 5.5**. Mechanical bulk edits are by
**Haiku 5.5**. **Opus 5.5 orchestrates**: it writes the brief, integrates, reviews, and makes the
cross-cutting judgements; it takes a coding task only when the task is cross-cutting or a Sonnet
attempt failed. Fable is used only for design passes the owner asks for. The "Who" column names the
implementer and, after a semicolon, what the orchestrator must do beyond the usual brief and review.

## Milestones

| | Milestone | Ends with |
|---|---|---|
| M-A | First live increment | the public dataset `drksci/minetl` with Queensland's MINOCC live from both its distributions, harmonised into one record a site, its generated cards, the weekly Job, and `drksci.com/dossier/minetl` |
| M-B | All ingestion sources live | every source through its own connector; Queensland's layers complete; mine groups |
| M-C | Queensland exemplars enriched | the facet runner; discovery, triage and stream facets on the exemplar set; dossiers; the test report for the set |
| M-W | Conditions by weather | `minetl-weather` on the Palmer River and Irvinebank catchments |
| M-D | Queensland-wide | linking and acquisition for every Queensland site; research by target |
| M-E | Modelling level 1 | a wireframe for each exemplar |
| M-F | Other states and countries | catalogues and facets beyond Queensland; the `planned` entries of `catalog/sources/` |

## M-A. First live increment

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| PP0 CocoIndex behaviour tests | which extraction branch applies | none | S | Sonnet 5.5 | done (PR 107, open): merge it | six behaviours pass or are recorded |
| MT0 package skeleton: `src/minetl/` with `core/` (including `to_urn` and `from_urn` with the round-trip test), the import-graph test, `catalog/minetl/publish.yaml` with the ids, the naming test, pytest markers and suite time; the project name in `pyproject.toml` becomes `minetl` here | nothing visible; the frame every other item fills | none | S | Sonnet 5.5 | **in progress** (PR 110) | `fast` tier runs in seconds; no import from `ama` (the import-graph test); no file under `src/ama`, `data/`, `site/` in the diff |
| S1.2a `arcgis` connector, HTTP service, extraction component, admission checks, status row: `au_qld_minocc`; PP0's `tests/minetl/test_cocoindex_assumptions.py` is its first consumer | a status row for the service | MT0, PP0 | M | Sonnet 5.5; Opus decides the 4.2 branch from PP0 | **in review** (PR on `claude/s1-2a-arcgis`) | a fake failing each check is quarantined, last good kept |
| S1.2b acquisition of the MINOCC database zip by D83's ladder, in order: a pinned copy already staged in `ama-evidence`; another official distribution; a headless browser fetch (`scripts/browser_fetch.mjs`); an owner-supplied copy to `minetl-ops/staged/` (D163) | the zip's hash and how it was obtained, on the status row | MT0 | S | Sonnet 5.5; Opus reads each distribution's terms | ready when MT0 merges | each step tried is recorded with its result; no CAPTCHA solved, no protection evaded; the release date of the database is read from it |
| S1.2c `access` connector: every table exported with `mdbtools`, schema and nulls kept, into `source/`: `au_qld_minocc_db` (D163) | every database table browsable in `minetl-sources` | S1.2b, PP0 | M | Sonnet 5.5 (ported from AMA's `stage/extract.py`) | designed | row counts equal `mdb-count` for every table; `mdbtools` available in the Job image [U] |
| S1.3 store port with local and Hub adapters, gate, editions with `held`, **card data, generated cards and changelog** (architecture section 12) | a scratch dataset on the Hub with its card | MT0 | M | Sonnet 5.5; Opus reviews the gate | **in review** (card visuals beyond the lineage diagram wait for S1.4/S1.5) | fake-Hub tests; gate tests; card bytes identical for identical inputs |
| S1.4 registry from both MINOCC sources: joined on the occurrence number (`int_text`), one record a site, provenance per value, disagreements kept as statements; the database's tables harmonised by the existing format-2 mapping; `ids/aliases.parquet`; edition checks; no `is_legacy` column | registry and detail tables; a count of values that differ between the two distributions | S1.2a, S1.2c | L | Sonnet 5.5; Opus reviews identity and precedence | designed | equals AMA's registry for the service's sites; the 9 database-only sites present; no value overwritten; an unaliased retirement fails |
| S1.5 `minetl-ingest` Job: lease, state, bundle; bootstrap that passes secrets from the Keychain by name; first public edition; weekly schedule; badge and Discussion | **the public dataset `drksci/minetl`**, browsable in the viewer | S1.3, S1.4 | L | Sonnet 5.5; Opus runs the first edition | designed | reach test; every config valid in the viewer; a second run publishes nothing |
| S1.6 with MN1: the Worker `drksci-minetl` (D157): pages rendered on request from card data on the Hub, cached by commit, webhook refresh, URN permalinks and resolver | **drksci.com/dossier/minetl**: status with both MINOCC sources (shown as "in progress" until their first edition), two dataset cards, their table cards, always the current edition | S1.3 for the card-data contract; S1.5 for real data. A landing page against the provisional forms is being built now | M | Sonnet 5.5; Opus reviews caching and the webhook | **live**: pages read the live edition through the data service (statuses, the edition's tables, a card page for anything new); Irvinebank report is S1.6b | renders from card data only, no Parquet; a new edition shows without a deploy; Hub down gives the stale banner; free plan |
| S1.6b Irvinebank test and report page | **the first test report** at `/dossier/minetl/reports/irvinebank` | S1.5 | M | Sonnet 5.5; Opus designs the page | designed | three sites shown; for Vulcan, rows from tables only the database has (`Text`, `Biblio`, `Company reports`); what is not yet due is listed as missing with its item |
| S1.7 acceptance | two clean scheduled runs | S1.6, S1.6b | S | Opus | designed | forced failure keeps last good; forced registry fall is `held`; cost in COSTS.md |

## M-B. All ingestion sources live

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| VF1 derived values and fill rates (first facets by `rule`) | a fill-rate chart on the card | M-A | M | Sonnet 5.5; Opus reviews rules | **in review** (`claude/qld-enrichment`; docs/minetl/FACETS.md) | rules versioned and tested; no source value overwritten |
| Slice 2 `au_sa_mindep` (wfs) | no longer "not yet migrated" | M-A | M | Sonnet 5.5 | **extraction built** (`connectors/wfs.py`, 2026-12-22); live run from the owner's iMac refused by SARIG (connection reset), sample verified from another network; harmonise and registry for non-Queensland sources not built | live equals imported, or the difference explained |
| **S3 US** `us_usgs_usmin`, USGS mine features from historical topographic maps (`catalog/sources/us.yaml`; [research/global-sources.md](research/global-sources.md); D165): a `sciencebase` connector (one module) fetching the consolidated release, pinned by hash through D83's ladder; the proposed `working_type` terms and feature `geometry`, `feature_name`, `observed_on` moved from `catalog/ontology/proposed/global-sources.yaml` into the ontology with a version bump; content-hash feature ids (schema fit F3) | **US features in `minetl-sources`**: about 600,000 points and polygons, with a card and a by-type chart | slice 2 | M | Sonnet 5.5; Opus reviews the id rule and the term proposals | designed | rows equal the release's 597,612, or the difference explained; every `Ftr_Type` value has a term (a new value is reported as drift, never dropped); polygons kept as geometry; a second run gives the same ids; card says CC0 and credits USGS |
| **S4 CZ** `cz_cgs_dulni_dila`, Czech Geological Survey mine workings (`catalog/sources/cz.yaml`; D165): the `arcgis` connector of S1.2a reused; EPSG:5514 to WGS 84 by `pyproj` with the national grid; names kept in Czech with `lang: cs` and a folded form; `legal_category` (vocabulary live), `opening_profile`, `end_of_operation`, `elevation_m`, `length_m` on features; commodity crosswalk from the Czech register names | **Czech workings in `minetl-sources`**, names with their diacritics, and the first card with a non-English source | S1.2a, slice 2 | M | Sonnet 5.5; Opus reviews the CRS check and the glosses | designed | rows equal the service's count (30,966 on 2026-12-21); the axis check (`y_sour = -x`, `x_sour = -y`) passes or quarantines; a sample of 20 transformed points within 1 m of ČÚZK's own transformation [U: reference service to pick]; every `druh_dila`, `kategorie_dila`, `surovina` value mapped; legal category and working status both present; a Czech-reading reviewer signs off the glosses; card attribution "(CC BY 4.0) Czech Geological Survey" with the changes stated |
| Slice 3 `au_nt_modat` (`file`: zip member, grid position) | no longer "not yet migrated" | slice 2 | S | Sonnet 5.5 | **extraction built and run** (3,461 rows, 2026-12-22); harmonise and registry for non-Queensland sources not built | live equals imported, or the difference explained |
| Slice 4 `au_qld_mineopenings` (`arcgis` with `options.gappy`), RD1 part | openings by `minocc_id` in the report | slice 3 | M | Sonnet 5.5; Opus reviews linking | designed | fixture: 9 and 14 openings |
| Slice 5 `au_qld_am` and its family (`arcgis` with `options.staged`, from the evidence bucket named in `catalog/minetl/fetch.yaml`), the public originals bucket, RD1 layers | originals public; new layers in the report | slice 4 | L | Sonnet 5.5 | designed | staged files copied by hash from `ama-evidence`, which is left in place; layer counts of the fixture |
| Slices 6 and 7: the remaining Queensland sources (the MINOCC database moved to slice 1, D163); cross-layer identity | Great Southern's nine openings counted once | slice 5 | L | Sonnet 5.5; Opus reviews identity | **raw layers of `au_qld_coal` and `au_qld_miningresources` and their identity in review**; the GSQ report index moved to the documents stream; statements for the site layers wait for the site-kind mapping interpreter | the fixture's physical-opening counts |
| GR1 mine groups | **a group card** for Governor Norman | slices 6 and 7 | M | Sonnet 5.5; Opus designs membership rules | designed | three groups of the fixture, with method and confidence |
| Slices 9 to 19, one source each | each source live | slices 6 and 7 | L in all | Sonnet 5.5; Haiku 5.5 for mapping files in `catalog/mappings` | designed | per slice: live equals imported or explained |
| ON1 deterministic vocabulary and mapping proposer; ontology pages on minetl | a proposal resolved without a person | slices 9 to 19 | M | Sonnet 5.5; Opus designs the checks | designed | replay on recorded history |
| API1 a FlatGeobuf beside each spatial GeoParquet, with a tested QGIS recipe on the card (D159) | **the sites open in QGIS from a URL**, by bounding box | M-A | S | Sonnet 5.5 | designed | a bbox read fetches a fraction of the file; bytes deterministic |
| API2 OGC API Features Core on the Worker, after a CPU spike, only if a consumer needs it (D159) | `/dossier/minetl/api` | slices 9 to 19 | M | Sonnet 5.5; Opus judges the spike | designed | within the free plan's CPU, or not built |
| ES1b Croissant validation and link checks | valid Croissant on each card | S1.5 | S | Haiku 5.5 | designed | when a repository has outside readers |

## Delivery (D157, D159; design in [minetl/DELIVERY.md](minetl/DELIVERY.md))

Generic to every consumer (the minetl page, `drksci/prospect`, stope, outside users). No item here
knows about a consumer, and none blocks slice 1: DL0 and DL2 ride on items already in progress, and
the rest follow the first public edition.

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| DL0 delivery measurements, as part of S1.6: the account's present daily request count; CPU per request of a cache hit, a streamed miss and a 256 KB shard parse; Workers Cache on the free plan against the Cache API (hits, tiering, whether a query string is in the key, binding calls counted); a sha-pinned Hub read from a Worker with and without a token (redirects, headers, 429 behaviour); the webhook payload as delivered | the "Not verified" lines of DELIVERY.md section 2 and architecture section 15 replaced by measurements | S1.6 | S | Sonnet 5.5; Opus judges the cache choice | ready with S1.6 | every [U] of DELIVERY.md section 2 is [T] or has a recorded reason; COSTS.md has the request and CPU rows |
| DL2 edition manifest carries, per repository, the commit sha, and per file its path, size and sha256; `editions/current.json` stays a few hundred bytes; JSON Schemas of delivered artefacts under `schemas/` | a manifest a Worker can turn into immutable URLs | S1.3 (add to its contract now, while it is being built) | S | Sonnet 5.5 | ready with S1.3 | every delivered file resolves at `resolve/<sha>/<path>` and its bytes hash to the manifest's value |
| DL1 the data service on `drksci-minetl` (`apps/minetl/src/data/`): allow-listed sha-pinned file routes, `/current`, the KV pointer, the webhook with replay protection, the 15-minute cron backstop, a read-only Hub token as rate-limit identity, the `DataService` entrypoint for service bindings, fail-closed routes, the 80% throttle | **`drksci.com/dossier/minetl/data/v1/current`** and any edition file through Cloudflare; a second Worker reads it over a binding | S1.6, DL0, DL2 | M | Sonnet 5.5; Opus reviews keys, the pointer and the webhook | **live** 2026-12-22 (DELIVERY.md section 12; read-only token, throttle and fail-closed routes not yet) | a new edition shows with no deploy; Hub down serves stale; a forged or replayed webhook changes nothing; a 404 is never cached; a file is fetched from the Hub once per edition in a two-data-centre test; free plan |
| DL3 generic delivery shards written by the Job with every edition: site cards by id bucket, points per country and `admin1`, aggregates, name index, grid index; each with a schema and deterministic bytes | `/dossier/minetl/data/v1/sites/<id>` for any site; a map of every site from one file | S1.5 | M | Sonnet 5.5; Opus sets shard sizes from DL0 | designed | no shard over 256 KB; an unchanged edition writes identical bytes; counts in the shards equal the tables |
| DL4 `/search` and `/nearby` over the indexes; the published sha-pinned URLs of FlatGeobuf and Parquet in `/current` for direct range reads | a name search and a radius query with no engine | DL1, DL3, API1 | S | Sonnet 5.5 | designed | CPU under 5 ms at the 95th percentile; answers equal a DuckDB query on the edition for 50 fixtures |
| DL5 PMTiles for a layer, only when one needs tiles (lines, polygons, or more points than one file carries) | a tiled layer read by range from the Hub | a layer that needs it | S | Sonnet 5.5 | designed | not built before a consumer names the layer |
| DL6 delivery observability: daily requests by route class, cache hit share, CPU overruns and Hub 429s in `status/`, shown on the page; the rows in COSTS.md | a delivery panel on `/dossier/minetl` | DL1 | S | Sonnet 5.5 | designed | the panel's request count is within 5% of the dashboard's |
| GEO1 a `gis` facet attributing each site to administrative geography from open government boundaries (state, local government area, locality, mining district where published), `derived`, with the boundary edition | columns any consumer can group by | M-B | M | Sonnet 5.5; Opus reads the boundary licences | **in review** (`claude/qld-enrichment`; docs/minetl/FACETS.md) | a site on a boundary is deterministic; licences recorded per boundary source |
| OD1 on-demand enrichment requests (DELIVERY.md section 9): `POST /requests` with dry-run estimate, idempotent request URNs, per-consumer tokens and monthly budgets, the request file in `minetl-ops/requests/`, a Job run per request, status and server-sent progress, results only through a published edition | a request for one exemplar's workings facet runs and the value appears in the next edition for every reader | EN1, SC1, DL1; DS3 for R2 and R3 | M | Sonnet 5.5; Opus reviews budgets, auth and the gate path | **built locally (request engine, `document.fetch`, `facet.run` seam, renditions, ledger); Worker left to DL1** | the same request twice costs once; a request over budget is refused with the figure; nothing unpublished is returned; a failed eval ends `partial` with the reason |
| DL7 a query engine (the registry in D1) behind generic HTTP endpoints of the data service (`/query`, `/aggregate`; OpenAPI described), after a spike on rows read per query and the load path. No MCP in minetl: the MCP server belongs to stope and calls these endpoints (D167) | generic endpoints: search, filter, aggregate, nearby, site detail | DL3; only when stope is approved for build | M | Sonnet 5.5; Opus judges the spike | designed | within D1's free rows-read budget for the stope eval set, or not built |

**S3 US and S4 CZ** (D165) come right after slice 2, before the Australian slice 3; the Australian slices keep
their numbers because DELEGATION and PIPELINE cite them. Their runners-up (`us_usgs_mrds`,
`cz_cgs_poddolovana_uzemi`, `cz_cgs_loziska`, `cz_cgs_ulozna_mista`) are catalogued `planned` with no slice;
MRDS is proposed next after S4.

## Housekeeping

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| RM1 remove AMA's code and documents (`src/ama`, `site/`, `apps/web`, its workflows, `data/`, AMA specifications) (D162, D166) | a repository with only living things | none | M | Opus | **done** (this pull request) | the minetl suite passes; no live document links a removed path; the removed state is at tag `ama-final` |

## Cartographic stream (D166; design in [minetl/ARCHITECTURE.md](minetl/ARCHITECTURE.md) section 4.1)

Placed after slice 1: each item is a source slice and needs the connector kinds of S1.2a. All candidate
sources are unverified (`catalog/enrich/sources/au.yaml`, `stream: maps`); the first step of each is the D83 ladder.

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| CART0 vocabulary: `MAP_SHEET`, `MINING_FIELD`, `MINING_DISTRICT` exist in `place_kind`; add `map_series` (topographic, geological, cadastral) and a `boundary_basis` vocabulary (proclaimed, gazetted, digitised) | terms on the ontology page | S1.4 | S | Sonnet 5.5 | designed | the vocabulary loads and the ontology tests pass; no unused term |
| CART1 sheet index: Geoscience Australia 1:250k and 1:100k topographic sheet index (`au_ga_topo_map_index`), then GSQ geological sheet indexes (`au_qld_geol_map_index`), raw and harmonised, kind `MAP_SHEET` with scale, series, number, name, edition, extent | the sheets of Queensland browsable as a table | S1.2a, CART0 | M | Sonnet 5.5; Opus reviews the licence | designed | every sheet has a valid extent and a publisher link; counts equal the publisher's; the licence gate recorded |
| CART2 field and district boundaries: Queensland mineral, gold and mining fields with proclamation and gazette dates (`au_qld_mining_fields`), gazetted mining districts (`au_qld_mining_districts`) | the Palmer River and Charters Towers fields as polygons with dates | S1.2a, CART0 | M | Sonnet 5.5; Opus reviews proclamations | designed | each boundary carries its gazette reference or is marked `digitised`; a field with no date is flagged, not guessed |
| CART3 historic parish and county maps (`au_qld_parish_maps`): catalogue of scans as link-only items with sheet name, parish, county, year; georeferenced only when the publisher provides it | a site card links the parish map of its time | CART1, EN8 for the card | M | Sonnet 5.5 | designed | link-only items never copy an image the licence forbids; every item names its holder |
| CART4 place sites: a `gis` facet attributing each site to a field, district, parish and the sheets that cover it, `derived`, with the boundary edition; document links of field scope use `link_level` `field` or `region` (D160) | **site cards list their field, district and sheets** | CART1, CART2, S1.4, EN1 | M | Sonnet 5.5; Opus reviews the containment rules | designed | the exemplar sites land in the expected fields; a site on a boundary is flagged; a rerun changes nothing |
| CART5 point users to sheets: sheet list and a link per sheet on the site card and the map sheet pages of the minetl page | a visitor finds the right sheet for a site | CART4, S1.6 | S | Sonnet 5.5 | designed | links resolve; a sheet with no public scan says so |

## Site scene stream (design in [minetl/FACETS.md](minetl/FACETS.md), "The site scene"; schema `minetl.site_scene/1`)

The procedural scene (`terrain/site_scene`) is built for every site with a position from recorded data and named rules. These items add selective
enhancements in the same schema (basis `model:<id>`), each written to `derived/terrain/site_scene_enhanced` and merged by the facet.

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| SC1 statewide scene run: elevation tiles for every site (`capture-views`, 14,467 tiles at 5 m), then the facet for all sites, in the edition chain | every site page with a position shows its 3D scene | the tile capture | M | Opus 5.5 | in progress (tiles capturing on the iMac) | every site with a position has a scene; a rerun with no input change writes nothing |
| SC2 digitised plans: level plans and longitudinal sections read from documents (dossier stream; Vulcan's CR 15690 first) as levels, drives, crosscuts, winzes, rises and stopes with `path`, `level`, `rl_m` and evidence | Vulcan's levels as named, RL-labelled drives in 3D | SC1, the dossier extraction | L | Opus designs, Sonnet implements | designed | each digitised element cites its document and page; georeferencing residuals recorded; recorded openings win over digitised positions |
| SC3 orebody, on demand: a model of the lode from orientation, work extent, production and documents, with a confidence, basis `model:orebody/<version>`; run only when a page asks for it | the lode as a modelled body, labelled as a model | SC1, SC2 | L | Opus 5.5 | designed | the model never replaces a recorded value; a site with no orientation gets none |

## Site-dossier workflow (follow-ups from the top-list run, 2026-12-22)

Seen while taking the 28 top sites through `minetl dossier run` (`src/minetl/jobs/dossier.py`, `src/minetl/requests/handlers/dossier_build.py`,
`catalog/minetl/dossier.yaml`). None blocks a dossier; each one cost a manual state edit or a repeated model item in that run. Do not start them while
the iMac is needed for atlas builds: a merge under `src/` or `catalog/` triggers an edition.

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| DQ1 survey input independent of file order: `document_survey`'s `files` context and attachments are sorted by a stable key (file URN, then page), so a rerun after the fetch index is rewritten asks the same question (the per-site duplicate rows are already gone, #195) | a survey is asked once per document, whatever order the fetch wrote | none | S | Sonnet 5.5 | ready | a fetch index shuffled between two runs leaves every survey `custom_id` unchanged (test) |
| DQ2 `dossier run <sites>` keeps the run's other requests: it adds or replaces only the named sites' entries in `run.json` `requests` (and `pushed`), instead of rewriting the list to these sites | a second `dossier run` for other sites does not drop the first run's held requests from `status` | none | S | Sonnet 5.5 | ready | two runs on disjoint sites leave both sets in `run.json`; `dossier status` lists both (test) |
| DQ3 re-drive a succeeded request after a QA hold or an answer change: `dossier run --request <urn> --again` (or the equivalent) runs it from its first changed stage, without setting its state to `failed` or editing `pushed` by hand | a held site is fixed and pushed with one command | DQ4 | S | Sonnet 5.5; Opus reviews the state machine | ready | a succeeded request held by `drawn_once`, with a replaced answer, re-runs from the stage that reads it and pushes; no hand edit of `blobs/ops/requests` or `run.json` (test) |
| DQ4 a changed stored answer invalidates the facet output that used it: the facet memo includes the `custom_id`s and the answers' hashes it consumed, so replacing an answer (the reviewer's fix path) reruns that facet without deleting its parquet by hand | a corrected answer reaches the scene on the next run | none | S | Sonnet 5.5; Opus reviews the memo key | ready | replacing one answer reruns exactly the facets that read it, and no other (test) |
| DQ5 `element:` tie refs to a polygon resolve to its centroid (`#i` keeps naming a vertex), or the plan_digitise prompt says plainly that the first vertex is used; decide which and do one | a pit or dump outline tied by name lands where it is drawn, not at its first vertex | none | S | Opus decides; Sonnet 5.5 builds | ready | a polygon tie places at its centroid (or the prompt names the first-vertex rule and a test pins it) |
| DQ6 plan_digitise prompt version bump with the general rule: a mapped pit, dam or dump on a plan may be tied to a ground mark of any class when shape and place agree (a flooded open cut is often classed `dam`) | plans of sites like Harpers tie to their open cut without a reviewer hint | none | S | Opus writes the prompt; Sonnet 5.5 the version | ready | the prompt version is bumped; the rule is in the prompt; the Harpers fixture places its pit plan from the mark (test) |
| DQ7 Anglo Saxon (AMA-WK4JR4EB2O): the reasoning_summary of its `recorded_openings` and `access_assessment` answers names `geo-doc1160884` where the cited ref is `geo-doc760884`; replace both answers' text when the site is next run | the reasoning shown to a reviewer names the right file | DQ3, DQ4 | S | Sonnet 5.5 | ready | both answers name geo-doc760884; the citations are unchanged |
| DQ8 poster tracing: clean the scan and drop streaks before vectorising, keep small lettering or reset it as real text, re-render; then the held sites. Seen on the first ten sheets: letters missing from titles, scan streaks drawn as thick lines, filled areas blotchy; worst are Mount Molloy X121/A and the first Einasleigh 2L field sheet. There is no setting to leave a sheet out. Held: request `0fe30521` (AMA-ALYKCK5LQU, AMA-OOASCNYN3M, AMA-IYX7WQ5GYR), whose documents on the iMac root `home` are older than the live ones: `home`'s figure index has these sites' earlier sheet drawings, without the list of sheets, and Adventure's triage there predates its two excluded documents (#172) | posters that read cleanly at print size, on the held sites too | the rebuild (D172) | M | Sonnet; Opus reviews the samples | for the rebuild | titles and labels legible on all ten sheets and no scan streaks; the three held sites differ from live only by their posters |

## Field-guide stream (design in `drksci/prospect` `docs/GUIDES.md`; mock and gap table at `drksci.com/dossier/prospect/mock-palmer-river-goldfield-guide`)

What a consumer needs to build a long-form guide to a field: the area's access, geology, water and terrain as
sources; analysis as facets; research, plates, drafting and checks as request handlers; renditions. Every item
is one of PLATFORM.md's extension points and names no consumer. **Designed only: nothing starts before the
owner has reviewed the mock.** A prototype run for the mock on 2026-12-22 read eight Queensland ArcGIS
services for one field (all CC BY 4.0) and ran a first dispersion model whose top tenth of cells held 76% of
54 held-out alluvial workings and 57% of 147 granted mining leases, against 15% for random points.

Already planned and reused as they are: S1.4 and S1.5 (registry, edition), GEO1 (places), CART2 (field
boundaries), CART3 (parish maps), EV1 (rainfall), EV2 (streams, catchments), AN1 (terrain and hydrology
facets), EN1 (facet runner, AI port with the `session` adapter), DS1, TR1, STG1 (documents), DS3 and DS4
(research R2, R3), ST1 to ST8 and EN9 (workings and inferred values), the MINOCC `Production` table deferred in
S1.4, WX1 (conditions), ES2 (LiDAR), EV3 and MD2 to MD8 (regolith, 3D), DL5 (tiles), OD1 (requests). The
first guide needs EV2 and the flow-routing part of AN1 brought forward for one field.

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| GD1 access layers as sources (Queensland): cadastre tenure; the mining and exploration tenure series (leases, claims, exploration permits; granted and applied for); protected areas; mines administrative areas (fossicking area, designated fossicking land, general permission area, restricted area); cultural heritage party and body boundaries; NNTT determinations. Catalogue entries and mappings on the `arcgis` kind, one entry per publication with `options.layers` | the tenure, lease and reserve polygons of any Queensland area in `minetl-sources`, each with its retrieval date | S1.2a | M | Sonnet 5.5; Opus reads each licence | designed | counts equal each service's count for a test extent (the Palmer sheet: 151 leases granted, 77 applied for, 55 exploration permits, 412 parcels, one reserve); no Python added; licence evidence per entry |
| GD2 access rules and the `access_class` facet: `catalog/minetl/rules/access/au-qld.yaml`, each rule cited to an act or official page with the date read; a `gis` facet classing any geometry (site, reach, cell) as `closed`, `consent`, `permitted` or `unknown` with the reason and the tenure date; a check that flags the rules file when a cited page changes | an access class and its reason for every site and reach of an area | GD1, EN1 | M | Sonnet 5.5; Opus writes the rules file from the acts and pages | designed | every rule has a citation; the Palmer fixture gives 4 reaches on leases, 2 in the reserve, 8 `consent` or `unknown`; a parcel with no tenure is `unknown`, never guessed; a second jurisdiction is a second file and no code |
| GD3 geology as sources (Queensland detailed surface geology, faults, dykes and veins) and a `site_geology` facet (host unit, age, distance to nearest fault and vein) | host rock on every site; reefs counted by unit for any area | S1.2a, EN1 | M | Sonnet 5.5; Opus groups units | designed | polygon and line counts equal the service's for the test extent; the Palmer fixture gives 335 of 367 gold reef workings in the Hodgkinson Formation; a site on a boundary is deterministic. Brings the geology half of EV3 forward |
| GD5 the national one-second DEM-H as a terrain source (Geoscience Australia, CC BY 4.0), tiled by area | terrain for any Australian area without LiDAR | S1.2a | S | Sonnet 5.5 | designed | bytes pinned by hash; an area request fetches only its tiles; LiDAR (ES2) replaces it where present with no change downstream |
| GD6 `alluvial_dispersion` facet (`library` executor over a maintained MIT library, WhiteboxTools or landlab; not the GPL ones): sources from reef workings weighted by recorded size where known; fill, routing, slope-dependent deposition; outputs a score raster, `reaches` (ranked, with catchment and upstream source count), `site_reaches`, and a validation table against held-out alluvial workings, granted leases and reported finds; a check that holds the edition if validation falls | **the gold-dispersion plate and ranked reaches for a field, with their validation** | AN1 (flow routing), GD5; GD3 and GD9 optional inputs | L | Sonnet 5.5; Opus designs the model contract and the validation | designed | source and test sets disjoint by construction; the Palmer fixture reproduces the prototype within tolerance; every output is `inferred` with confidence and the inputs it had; a rerun writes identical bytes |
| GD7 erosion and old-surface inputs: regolith depth and weathering intensity as sources; an unconformity-surface facet (base of cover projected over basement); height above nearest drainage for terraces; buried-channel candidates under cover | erosion depth per reef and terrace and deep-lead candidates, each with its uncertainty | GD3, GD6, EV3; MD7 | L | Opus (research-grade), then Sonnet 5.5 | designed, **hard**: after the first guide | a published error estimate per output; never drawn unmarked; dropped if validation does not improve on GD6 alone |
| GD8 `water_year` facet: monthly rainfall climatology and trend from SILO (EV1), stream permanence and waterholes from hydrography (EV2), surface-water frequency per waterhole (Digital Earth Australia), gauged flow where a gauge exists, road-closure history | **a water-year table and plate for any area**; nearest permanent water for every reach | EV1, EV2 | M | Sonnet 5.5; Opus reads terms | designed | the Palmer fixture: 948 mm mean, 847 mm December to April (ERA5 stand-in; SILO to confirm); no perennial watercourse; 83 perennial waterholes |
| GD9 finds stream: Trove newspapers as a source through the search port (key optional, `TROVE_API_KEY`); GDELT for recent news, publisher pages read within their terms; an `infer` facet `reported_finds` extracting date, place, weight, finder, the quoted sentence, citation and confidence, linked to places with `link_level` | **a table of reported finds for a field**, each with its article link | EN1; a Trove key (owner) | M | Sonnet 5.5; Opus writes the eval set and reads terms | designed | precision at least 90% on 50 labelled finds; a find is never placed finer than its report; stored: link, short quotation, extracted facts, nothing more |
| GD10 research at field scope: `research.run` accepts a place URN (R2 and R3 of D131); an `excerpts` table (statement, short quotation, page, document URN); a `citations` artefact (CSL-JSON) and bibliography with holder, licence and where to obtain; privately staged inputs in `minetl-ops/staged/` usable for reading and short quotation only | **a cited bibliography and excerpt set for a field**, including in-copyright works listed as further reading | DS1, TR1, STG1; DS3 and DS4 for the levels | L | Sonnet 5.5; Opus designs the rubric and budgets | designed | every excerpt resolves to a page; conflicts kept as two statements; a repeat costs nothing; no in-copyright text published beyond a short attributed quotation |
| GD11 historic maps: GSQ historic mine maps and report plates, state archives indexes, state and national library maps as link-or-copy sources with per-item copyright status (extends CART3); a `georeference` facet storing control points and residual error; tiles through DL5 | historic sheets of a field overlaid on the modern map with their error | CART1, CART3, DL5 | L | Sonnet 5.5; Opus reads rights item by item | designed, **hard**: after the first guide | no image copied where rights forbid; each overlay publishes its residual; a seller's catalogue is never a source |
| GD12 plate renderer: request handler `plate.render` taking a plate spec (extent, layers, symbols, title, explanation, sources) and a style, writing SVG; PNG and PDF as rendition converters | **a full-page cartographic plate of any area from a spec** | EN1; the request engine (OD1's engine, not its HTTP face) | M | Sonnet 5.5; Opus designs the spec | designed | deterministic bytes; the style is a parameter and no consumer name appears; the mock's five map plates reproduce from specs |
| GD13 3D scene and section renditions: a low-poly glTF of terrain, workings and regolith from the MD stream's tables; a section-plate spec from the workings facet | a turning block model and a section plate per mine | MD2 to MD5, ST1, GD12 | S | Sonnet 5.5 | designed: after the first guide | inferred geometry is a separate, labelled mesh; no plate without the recorded-versus-inferred key |
| GD14 guide assembly: an `evidence-pack` artefact per request (per chapter: statements, excerpts, tables, plates, citations); request handler `compose.text` (prose from a pack and a supplied outline and style text, each sentence carrying claim references; second pass applies the supplied voice with facts frozen) through the AI port, `session` adapter until an API key exists (D161); checks `claims-resolve`, `citations-resolve`, `numbers-match`; the request is `held` for human review where the manifest says so | **drafted, checked chapter text for a field as a stored artefact** | EN1, GD10 | L | Sonnet 5.5 builds; Opus designs prompts, rubric and checks; drafting runs in session for the trial | designed | a sentence with no claim fails the check; the same pack and style give a cache hit; the handler holds no wording of any consumer; tokens and cost per chapter in the ledger |
| GD15 renditions: HTML to paged PDF, HTML to EPUB, GeoJSON to GPX | a book and its waypoints by content negotiation | the rendition mechanism | M | Sonnet 5.5 | designed: after the first guide | one converter each with a golden file; built once per source hash |
| GD16 pictures and recordings as link-or-copy sources (state and national library pictures and oral history) with per-item rights | licensed historic images for an area | GD10 | S | Sonnet 5.5; Opus reads rights | designed: after the first guide | no item without a rights statement and credit |

**Order for a first guide** (three in progress at once): week 1, S1.2a merged, then GD1, GD3, GD5 and EN1;
week 2, EV2 and AN1's routing for one field, GD6, GD2, GD8, GD12; week 3, GD10 in its smallest form (a short
list of open texts) and GD14. About fifteen working days. GD9 joins when the Trove key exists. GD7, GD11, GD13,
GD15 and GD16 follow the first guide. A budget level `guide` (per request and per month) is added to
`budgets.yaml` with GD14; its figures are the owner's.

## Imagery-markup stream (design in `drksci/prospect` `docs/GUIDES.md` section 5.2; the mock's Plates 12 to 14)

The owner, 2026-12-22: guides should "use visuals, maps, satellite etc. -- as well as AI analysis and markup".
This stream is that analysis. A vision model reads **open** imagery and terrain for an area and writes
annotations, each a geometry with a class, a confidence, its evidence and a review state, into one table that
any consumer draws. Nothing in it names a consumer. **Mapbox is never an input**: Mapbox's Product Terms
(20 October 2026, 1.5 and 1.6) forbid using its imagery to run or train AI models or to derive data from it, so
a check fails any catalogue entry or facet input that points at a Mapbox host. Queensland's latest-imagery
service fills gaps with Planet satellite imagery (all rights reserved), so aerial projects are taken one by one
from the time-series service, where each project says whether it is public. Read for the mock on 2026-12-22:
the Palmer has no LiDAR and no public aerial project in the state libraries; Sentinel-2 and Landsat cover it
cloud-free in the dry season. It builds on the imagery store (ES2 with IM1) and the AI port (EN1). It is
designed only, like the field-guide stream.

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| MK6 the `annotations` table and its ontology: `catalog/ontology/annotation_class.yaml` (`old_workings`, `shaft`, `costean`, `tailings`, `mullock`, `water_race`, `dam`, `worked_flat`, `worked_bar`, `terrace`, `deep_lead_trace`, `untouched_reach`, `access_track`) and `review_state.yaml` (`proposed`, `agreed`, `corrected`, `rejected`, `field_checked`); columns `annotation_id`, `area` (place URN or request), `geometry` (EPSG:4326), `class`, `confidence` (0 to 1), `model`, `prompt_version`, `run_id`, `evidence` (source, scene or tile id, capture date, chip sha256, the model's one-sentence reason), `review_state`, `reviewed_by`, `reviewed_at`, `site_id` where a recorded site lies within its stated accuracy; an `evidence_chips` artefact | the schema every other item writes to, with contract tests | EN1 | M | Opus designs the schema and vocabularies; Sonnet 5.5 builds | designed | the contract test rejects a row without evidence or with a class outside the vocabulary; the gate withholds any annotation inside a withheld or heritage geometry; a correction is a new row that supersedes, never an overwrite |
| MK1 open imagery for markup: Sentinel-2 L2A and Landsat Collection 2 Level 2 through the `stac_cog` adapter (IM1, IM4), and Queensland aerial projects from `TimeSeries/AerialOrtho_AllUsers` where `is_public`; scene selection by season and cloud; chips written to `minetl-imagery` as COGs keyed by source, scene, tile and bands | the open scenes and chips of any area, with licence and capture date | ES2 with IM1, IM4, S1.2a | M | Sonnet 5.5; Opus reads each licence | designed | for the Palmer test extent the rule picks dry-season, cloud-free scenes (for example `S2B_MSIL2A_20240902…T54LZH`, `LT05_L2SP_097071_19900911`) and records zero aerial projects; a second run fetches nothing; licence evidence per entry (Copernicus attribution, USGS public domain, State of Queensland per project); the no-Mapbox check passes |
| MK3 terrain renderings for markup: multi-directional hillshade, slope and local relief model from LiDAR where held (ES2) and DEM-H elsewhere (GD5), at the chip grid of MK1 | the terrain half of every chip | ES2 with IM1, GD5 | S | Sonnet 5.5 | designed | deterministic bytes; the source and resolution are stamped on each rendering; LiDAR replaces DEM-H with no change downstream |
| MK4 `height_above_river` facet (`library` executor): the bed sampled along the hydrography, every cell measured against the nearest stretch of bed; bench polygons by band; terrace candidates as `terrace` annotations with `model` = the facet | benches and terraces for any area; Plate 13 | GD5, EV2, AN1 (routing) | S | Sonnet 5.5; Opus reviews the method | designed | the Palmer fixture puts the Fish Creek Terrace record 20 to 30 m above the bed on DEM-H; a band is never drawn more than 2 km from the river; deterministic |
| MK2 `imagery_markup` facet (`infer` executor through the AI port, image inputs): a chip is open imagery plus its MK3 rendering with the recorded sites drawn on it; a versioned prompt in `catalog/minetl/facets/`; structured output to the MK6 schema; a cascade (a coarse pass over the area on 10 m scenes, a fine pass on aerial or LiDAR chips only where the coarse pass or a recorded working points); memoised by chip hash, model and prompt version; the `session` adapter for the trial and the `batch` adapter after; one budget line per request | annotations for any area with their evidence; Plate 12's markup for real | EN1 (image inputs on the AI port), MK1, MK3, MK6 | L | Opus designs the prompt, the eval set and the calibration; Sonnet 5.5 builds | designed | an eval set of 60 labelled chips (Queensland exemplars with known workings, MINOCC alluvial workings, and chips with none): marks at high confidence are right at least 80% of the time, recall reported per class; a rerun costs nothing; cost per km² recorded in COSTS.md; the no-Mapbox check passes |
| MK5 scene pairs: for each annotation at high confidence, the earliest and latest scenes of the same season (Landsat from 1984, MSS from 1972, Sentinel-2 from 2015) cut to one frame, as an artefact with both capture dates | then-and-now pairs for any marked feature; Plate 14 | MK1, MK2 | S | Sonnet 5.5 | designed | both frames share extent, size and north; cloud over the feature under 5% or the pair is not made; the dates are on the artefact |
| MK7 review: a queue of `proposed` annotations on the request's `held` state; agree, correct (redraw or reclass) or reject, with who and when; an edition publishes `proposed` marks only flagged as proposed | a person's verdict on every high-confidence mark before a consumer shows it as reviewed | MK6, the request engine (OD1's engine) | S | Sonnet 5.5; Opus designs the states | designed | a correction keeps the model's row and adds the person's; counts per state in the edition's changelog |
| MK8 annotations delivered as GeoJSON per area and as a PMTiles layer through DL5, attributes only (class, confidence, review state), no style | a layer any live map can toggle by class and confidence | MK6, DL5 | S | Sonnet 5.5 | designed | the layer for the Palmer under 1 MB; no attribute names a consumer |
| MK9 historic imagery stream: Queensland's historical aerial photography (the State's scanned film archive, earliest runs from the 1930s to 1990s, per-run licence read one by one), Landsat MSS from 1972 and TM from 1984 (USGS, public domain), and declassified CORONA/KH frames 1960 to 1972 (USGS, public domain; bulk download needs an account, so only by an owner-supplied pinned copy per D83, never a login by an agent); catalogue entries on the existing imagery port, footprints and capture dates as a table; frames fetched on demand per area and stored as COGs in `minetl-imagery` with licence and date | dated imagery back to the 1930s for any site, with provenance | MK1, IM1 | M | Sonnet 5.5; Opus reads each licence | proposed (owner, 2026-12-22) | for Irvinebank and the Palmer the footprint table lists every run and date that covers them; a second run fetches nothing; each frame carries its licence and capture date |
| MK10 historic imagery per site (procedural): for every site, the frames that cover it by decade (footprint join, no inference), the earliest and latest usable frame, and co-registered then-and-now pairs where both exist (georeferenced runs only); a `site_imagery_history` table | a 'from the air, by decade' section on every site page | MK9, MK5 | S | Sonnet 5.5 | proposed | deterministic; frames never stretched past their georeferencing error, which is stated |
| MK11 historic imagery reading (on demand): the MK2 markup run on historic frames of one site or area, so workings, headframes, batteries, dams and camps visible in the 1940s to 1970s but gone now are marked with dates; change between decades summarised with the reasoning summary | dated features that no longer exist on the ground, for the dossier's history and 3D synthesis | MK2, MK10, the dossier request | M | Opus designs; Sonnet 5.5 builds | proposed | runs only through a request; every mark names its frame and date; review states as MK7 |

**Order and estimate.** MK6 first (the schema the others write to); then MK1, MK3 and MK4 together; then MK2;
then MK5 and MK7; MK8 with DL5. About eight working days with two items in progress, of which MK2 is three.
For a first guide, MK1, MK2, MK4 to MK7 are needed (prospect GP7); MK3 needs only DEM-H for the Palmer. **Cost
(D79):** scenes and DEM are free and read once per area; the coarse pass over a field the size of the Palmer
(about 4,200 km²) is roughly 170 chips at about 5,000 tokens in and 800 out, halved by a buffer round the
drainage and the recorded sites; nothing is paid twice for the same chip, model and prompt version; runs go
in session for the trial and through the batch adapter after.

## M-C. Queensland exemplars enriched

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| EX1 the experiment and the exemplar set | a table per source: yield, precision, size, licence; 15 exemplars | none | M | Opus; Sonnet 5.5 assisted | **done** (PR 108, open): merge it | figures measured on hand-checked samples; folded in as D160 |
| STG1 stage the GSQ report files for the exemplars from the owner's connection into `minetl-ops/staged/` (`minetl stage`); the MINOCC database is S1.2b | report text for every exemplar | MT0; the owner runs it | S | Sonnet 5.5 writes the command; the owner runs it | designed | hashes recorded; nothing fetched outside its terms |
| EN1 the facet runner and schema, budget meter, AI port with the `session` and `batch` adapters (D161), search port; facet cards on minetl | the workings and depth facets end to end on one exemplar | EX1, M-A | M | Sonnet 5.5; Opus designs the runner's contract | **in review** (`claude/qld-enrichment`; docs/minetl/FACETS.md) | a second run does nothing; a DAG test; an unused binding fails; the same requests file answered by either adapter imports identically |
| DS1 discovery facets, by `api` and `rule`, in the measured order (D160): heritage register; abandoned-mines layers; accident and lease CSVs; report catalogue slim index; MINOCC database key links; tenements; Wikidata by SPARQL. Every link with `link_level` | **Vulcan's three reports found with no model**; field-level reports shown as context | EN1, STG1 | M | Sonnet 5.5; Opus reads each host's terms | **in review** (`claude/qld-enrichment`; docs/minetl/FACETS.md) | link precision at least 90% at confidence 0.6 or more on 100 links; footprint never a site link |
| ES2 with IM1: imagery to `minetl-imagery`, both LiDAR services at native resolution | **Vulcan's shafts visible** | S1.5 | L | Sonnet 5.5; Opus designs resampling and selection | designed | both services recorded; bytes per site |
| SC1 the funnel: score, target, level, triggers | each exemplar's funnel choice | EN1, ES2 | M | Sonnet 5.5; Opus sets the criteria | designed | a changed input re-runs one site |
| TR1 acquisition of originals, publisher text, parts; TR3 parts to streams (ES3 vocabularies) | parts per document; share placed by rule | DS1 | M | Sonnet 5.5; Opus reviews rules | designed | bytes and requests per document; no part without a stream |
| ST1 workings facet: `work_extent` and narrative rules first, `infer` only for conflicts and unnamed workings (D160) | **Governor Norman's adits, portals and declines**, with evidence | TR3, GR1 | L | Sonnet 5.5; Opus writes the eval set | designed | found, or the documents read are named; numeric precision at least 90% on 50 values; conflicts flagged |
| ST2 to ST8 stream facets, in the order of yield EX1 measures | a dossier section each | TR3 | M each | Sonnet 5.5 | designed | procedural share per attribute |
| TR2 our OCR, only if EX1 shows it is needed | the share of pages that needed it | TR1 | M | Sonnet 5.5; Opus designs the evaluation | designed | quality on a labelled sample |
| DS2 search facets (R1) on the exemplars | yield and cost per site | EN1 | S each | Sonnet 5.5 | designed | precision on a labelled sample |
| DS3 assisted research (R2); DS4 deep research (R3) | **a cited brief** for each Irvinebank site, with its cost | SC1, TR1, DS2 | L | Sonnet 5.5; Opus designs the rubric and reviews budgets | designed | an unchanged repeat costs nothing |
| EN9 inferred values | Vulcan's depth, length, type, era filled or `unknown` | ST1 | M | Sonnet 5.5; Opus calibrates | designed | calibrated on a committed sample |
| EN8 dossiers for sites and groups | **the dossier pages** for the set | ST1, ST2 to ST8 | M | Sonnet 5.5; Opus designs the page | designed | PIPELINE 13.4 and 11.15 on the set |
| ON2 model-assisted vocabulary proposer | proposals with cost | ON1, TR3 | M | Sonnet 5.5 | designed | after EN8 |

## M-W, M-D, M-E, M-F

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| EV1 rainfall grids, forecasts, gauges as sources; EV2 stream networks and catchments | cards in `minetl-environment`; a daily status row | M-A | M each | Sonnet 5.5; Opus reads terms | designed | a no-change day fetches nothing new |
| WX1 `minetl-weather` on the Palmer River and Irvinebank catchments | **conditions on the site cards** | EV1, EV2, M-C | L | Sonnet 5.5; Opus designs the model checks | designed | WATER section 7; eligible count and sites per day reported |
| AN1 terrain, hydrology and prospecting facets | their tables in `minetl-derived` | EV2 | M | Sonnet 5.5; Opus reviews the hydrology | designed | two scheduled runs; cost recorded |
| GT1 gate: exemplars to all Queensland | the measurements | EN8 | S | Opus | designed | the experiment's criteria (D160) met on the 15 exemplars |
| DS1, TR1, DS2 and stream facets statewide | documents and dossier sections across Queensland | GT1 | L | Sonnet 5.5 | designed | budgets respected; precision holds on a new sample |
| EV3 regolith grid and geology; MD2 to MD5 surface, workings, regolith base, wireframe | **a wireframe** for each exemplar | ES2, ST1, SC1 | L | Sonnet 5.5; Opus designs geometry and the view | designed | PIPELINE 11.16 |
| EV4 drillholes, geophysics; MD6 to MD8 lode plane, paleo-surface, workings from plans | one exemplar with its uncertainty | MD5 | L | Opus (cross-cutting geometry), then Sonnet 5.5 | designed | never drawn unmarked |
| GT2; other states' catalogues and facets; EV5 tenements nationally | dossiers beyond Queensland | statewide work | L | Sonnet 5.5; Opus reads licences | designed | per facet: yield and precision |
| PP10 registry as one memoised component | faster builds | slices 9 to 19 | M | Sonnet 5.5 | designed | only if the measured build time warrants it |

## Ready to start now

1. **MT0**, the package skeleton. Nothing blocks it. (The Worker's landing page, part of S1.6, is already in progress.)
2. **Merge PR 107** (PP0), then **S1.2a**, **S1.2b** and **S1.3** as soon as MT0 merges (three at once is the limit).
3. **Merge PR 108** (EX1, done), and **STG1** once MT0 is in, since the owner must run it.

## Decisions only the owner can make

Answered on 2026-12-21 (D162): AMA is not renamed, `is_legacy` stays in AMA, the deprecated Hub
repositories are left in place. Still open:

1. Supplying a copy of the MINOCC database zip if S1.2b's first three steps all fail (a plain request is refused from the owner's machine too), and running `minetl stage` for the GSQ report files (STG1).
2. Putting the Hugging Face write token, and later `ANTHROPIC_API_KEY`, into the macOS Keychain under the service `minetl`. The first is needed before S1.5; the second can wait, since testing uses the `session` adapter (D161).
3. The optional `TROVE_API_KEY`, and pinning the status Discussion.
4. For delivery (DL1): a read-only fine-grained Hugging Face token for the Worker (`wrangler secret put`), the webhook on each delivered repository with the shared secret, and one KV namespace created with local `wrangler`. And, when OD1 is reached: the monthly on-demand budget per consumer.
5. Whether to move to Workers Paid (USD 5 a month) if DL0 or DL6 show the account's 100,000 requests a day or the 10 ms CPU limit being reached in steady state.
6. For the field-guide stream: go or no-go after the mock; a Trove API key (applications reopen 2027-01-04); whether to buy in-copyright books and stage them privately as research inputs; the `guide` budget; legal review of the Queensland access rules file (GD2).

## Completeness: every owner request of the design thread

| Request | Decisions | Where | Items | Gap |
|---|---|---|---|---|
| Layer names | D91 | architecture 2 | MT0 | none; AMA is not renamed (D162) |
| Naming rule, estate, links | D95, D113, D153 | architecture 3 | MT0, S1.3 | shared bucket and dataset id unverified |
| Hub as the public store; all inclusive | D94, D107, D109, D114 | architecture 3 | S1.5 | none |
| Scheduled Jobs | D92, D121 | architecture 6 | S1.5 | reach of each host measured in S1.5 |
| CocoIndex as the engine | D96, D116 | architecture 4 | PP0, S1.2a | PR 107's result not read here |
| Robust sources, one at a time | D93, D97, D122, D123 | PIPELINE 3, 5, 15.1 | S1.2a, slices | none |
| The full MINOCC database, with the service, harmonised | D163 | PIPELINE 15.1 | S1.2b, S1.2c, S1.4 | how the zip is obtained is not yet known; `mdbtools` in a Job image unverified; `work_extent` is in the service too, so the fixture checks `Text`, `Biblio` and `Company reports` |
| Discover, triage, streams; routines; research levels; score, target, level; funnel | D130 to D136 | PIPELINE 11.10 to 11.15, as facets | EN1 to EN8 | those sections use the older names |
| Bulk upfront, efficient | D131, D141 | architecture 9 | DS1 | R1 by target, not every site |
| Exemplars, procedural first | D134, D160 | PIPELINE 11.12, 11.12a | EX1, STG1, GT1 | report text not yet read by any rule, so model cost per site is unmeasured |
| Value backfill | D125 | PIPELINE 12.5 | VF1, EN9 | none |
| LiDAR, both services | D124 | PIPELINE 11.9 | ES2 with IM1 | diagnosis is the lead's |
| Irvinebank test set and report; groups; workings from documents | D126 to D129 | PIPELINE 13 | S1.6b, GR1, ST1 | baseline numbers unreproduced |
| Classification and ontology automation | D103, D112, D120 | PIPELINE 12 | TR3, ON1, ON2 | none |
| Trove, link-only | D104, D108 | PIPELINE 11.7 | DS2 | needs the optional key |
| 3D, paleo-surface; adopt, not build | D137 to D139 | PIPELINE 11.16, 11.17 | MD items | commit activity unchecked |
| Weather, not every site every day; environmental sources | D140, D142 | PIPELINE 11.18, 11.19 | EV1, EV2, WX1 | sites per day is an estimate |
| Modular, patterns, value test, DI | D143, D146, D151 | architecture 4, 5 | MT0, EN1 | none |
| Claude SDK workflows | D145 | architecture 7 | EN1 | models chosen in EX1 |
| Professional engineering, fast tests | D147 | architecture 10 | MT0 | slow-test list of AMA's suite not made |
| No legacy flag | D148, D162 | architecture 14 | S1.4 | none; the flag stays in deprecated AMA |
| Raw and materialised | D149 | architecture 2 | S1.3 | none |
| Local deploy | D150 | architecture 6 | S1.6 | page lags when the machine is off |
| Facets, against Quinten | D151 | architecture 4; PIPELINE 24 | EN1 | none |
| minetl, its page, its own estate; AMA deprecated | D152, D153, D162 | architecture 1, 3, 11 | all | reuse of AMA's site as a consumer undecided |
| Inference in a session before the key is set | D161 | architecture 7 | EN1 | none |
| Economical models | D154 | this file | every item | none |
| One coherent architecture, enterprise grade | D155 | architecture, all | n/a | PIPELINE not rewritten; a banner lists where it is overridden |
| Dynamic pages from a Worker reading the Hub | D157 | architecture 11 | S1.6 | webhook, rate and sub-request limits unverified |
| Own URN scheme and permalinks | D158 | IDENTIFIERS.md | MT0, S1.3, S1.6 | the Hub's Croissant `@id` not read |
| A WFS or similar over the data; Mapbox Interlaken | D159 | architecture 11.1 | API1, API2 | range reads of Hub files by GDAL unverified; Interlaken not adopted, its post-beta price and data terms unknown |
| Cards with build, version, changelog, visuals | D156 | architecture 12 | S1.3, S1.6 | Mermaid on Hub cards and generated Croissant unverified |
| A US and a European source, to test the schemas and ontology on other regions | D165 | [research/global-sources.md](research/global-sources.md) | S3 US, S4 CZ | consolidated USMIN fields unread (ScienceBase down); Czech glosses unreviewed |
| Guides with visuals, maps, satellite, and AI analysis and markup (2026-12-22) | none yet (prospect GUIDES.md 5.2, 5.4) | backlog, imagery-markup stream | MK1 to MK8 | the model has not run; its precision is unmeasured until MK2's eval set; no LiDAR or public aerial imagery over the Palmer |
