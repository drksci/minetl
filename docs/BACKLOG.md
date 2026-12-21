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
| S1.6 with MN1: the Worker `drksci-minetl` (D157): pages rendered on request from card data on the Hub, cached by commit, webhook refresh, URN permalinks and resolver | **drksci.com/dossier/minetl**: status with both MINOCC sources (shown as "in progress" until their first edition), two dataset cards, their table cards, always the current edition | S1.3 for the card-data contract; S1.5 for real data. A landing page against the provisional forms is being built now | M | Sonnet 5.5; Opus reviews caching and the webhook | **in progress** (landing page) | renders from card data only, no Parquet; a new edition shows without a deploy; Hub down gives the stale banner; free plan |
| S1.6b Irvinebank test and report page | **the first test report** at `/dossier/minetl/reports/irvinebank` | S1.5 | M | Sonnet 5.5; Opus designs the page | designed | three sites shown; for Vulcan, rows from tables only the database has (`Text`, `Biblio`, `Company reports`); what is not yet due is listed as missing with its item |
| S1.7 acceptance | two clean scheduled runs | S1.6, S1.6b | S | Opus | designed | forced failure keeps last good; forced registry fall is `held`; cost in COSTS.md |

## M-B. All ingestion sources live

| Item | Delivers, visibly | Depends on | Size | Who | Status | Acceptance |
|---|---|---|---|---|---|---|
| VF1 derived values and fill rates (first facets by `rule`) | a fill-rate chart on the card | M-A | M | Sonnet 5.5; Opus reviews rules | **in review** (`claude/qld-enrichment`; docs/minetl/FACETS.md) | rules versioned and tested; no source value overwritten |
| Slice 2 `au_sa_mindep` (wfs) | no longer "not yet migrated" | M-A | M | Sonnet 5.5 | designed | live equals imported, or the difference explained |
| **S3 US** `us_usgs_usmin`, USGS mine features from historical topographic maps (`catalog/sources/us.yaml`; [research/global-sources.md](research/global-sources.md); D165): a `sciencebase` connector (one module) fetching the consolidated release, pinned by hash through D83's ladder; the proposed `working_type` terms and feature `geometry`, `feature_name`, `observed_on` moved from `catalog/ontology/proposed/global-sources.yaml` into the ontology with a version bump; content-hash feature ids (schema fit F3) | **US features in `minetl-sources`**: about 600,000 points and polygons, with a card and a by-type chart | slice 2 | M | Sonnet 5.5; Opus reviews the id rule and the term proposals | designed | rows equal the release's 597,612, or the difference explained; every `Ftr_Type` value has a term (a new value is reported as drift, never dropped); polygons kept as geometry; a second run gives the same ids; card says CC0 and credits USGS |
| **S4 CZ** `cz_cgs_dulni_dila`, Czech Geological Survey mine workings (`catalog/sources/cz.yaml`; D165): the `arcgis` connector of S1.2a reused; EPSG:5514 to WGS 84 by `pyproj` with the national grid; names kept in Czech with `lang: cs` and a folded form; `legal_category` (vocabulary live), `opening_profile`, `end_of_operation`, `elevation_m`, `length_m` on features; commodity crosswalk from the Czech register names | **Czech workings in `minetl-sources`**, names with their diacritics, and the first card with a non-English source | S1.2a, slice 2 | M | Sonnet 5.5; Opus reviews the CRS check and the glosses | designed | rows equal the service's count (30,966 on 2026-12-21); the axis check (`y_sour = -x`, `x_sour = -y`) passes or quarantines; a sample of 20 transformed points within 1 m of ČÚZK's own transformation [U: reference service to pick]; every `druh_dila`, `kategorie_dila`, `surovina` value mapped; legal category and working status both present; a Czech-reading reviewer signs off the glosses; card attribution "(CC BY 4.0) Czech Geological Survey" with the changes stated |
| Slice 3 `au_nt_modat` (csv_zip) | no longer "not yet migrated" | slice 2 | S | Sonnet 5.5 | designed | live equals imported, or the difference explained |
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
| DL1 the data service on `drksci-minetl` (`apps/minetl/src/data/`): allow-listed sha-pinned file routes, `/current`, the KV pointer, the webhook with replay protection, the 15-minute cron backstop, a read-only Hub token as rate-limit identity, the `DataService` entrypoint for service bindings, fail-closed routes, the 80% throttle | **`drksci.com/dossier/minetl/data/v1/current`** and any edition file through Cloudflare; a second Worker reads it over a binding | S1.6, DL0, DL2 | M | Sonnet 5.5; Opus reviews keys, the pointer and the webhook | designed | a new edition shows with no deploy; Hub down serves stale; a forged or replayed webhook changes nothing; a 404 is never cached; a file is fetched from the Hub once per edition in a two-data-centre test; free plan |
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
