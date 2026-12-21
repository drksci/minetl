# Backlog: the pipeline, the estate, enrichment and modelling

One prioritised list for everything designed in [SPEC-PIPELINE.md](SPEC-PIPELINE.md) (decisions D91
to D153). Task ids and briefs are in [DELEGATION.md](DELEGATION.md); the slices are in SPEC-PIPELINE
section 15.1 and the enrichment order in 15.3. [ROADMAP.md](../ROADMAP.md) stays the board for the
whole project and points here for this work.

How to read it. Work is taken from the top. At most three items are in progress at once (D59), and a
brief is written in full only for the next milestone. Every item delivers something the owner can
see. Size is S (a day or less), M (two to four days), L (a week or more), as rough as ROADMAP's
dates. Tier follows DELEGATION's conventions. Status is one of `done`, `in progress`, `ready` (its
dependencies are met and its brief is written), `designed` (specified, waiting on dependencies).

**Scope (D153): minetl only.** This backlog builds the independent data product `drksci/minetl` and its
page. The existing AMA site, explorer and the data in this repository are not changed by any item here;
integrating minetl with AMA is a later, separate design item, out of scope for now.

Status as of 2026-12-21: **S1.0 (PP0) is done, in pull request 107, which is open; S1.1 (PP1) is in
progress.** Nothing else has started.

## Milestones

| | Milestone | Ends with, in production |
|---|---|---|
| M-A | Slice 1 live on Hugging Face | a public edition with `au_qld_minocc` live and eighteen sources imported; the weekly Job; the site deployed from the Hub by the Job; the first Irvinebank test report |
| M-B | All ingestion sources live | every source through its own pipeline; Queensland's layers complete; mine groups; `data/` out of git |
| M-C | Queensland exemplars enriched | discover, triage and streams on the exemplar set; site and group dossiers; the test report for the whole set |
| M-W | Conditions by weather | `minetl-weather` on the Palmer River and Irvinebank catchments; the "prospectability by weather" layer |
| M-D | Queensland-wide R0 and R1 | every Queensland site linked to the harvested catalogues; R1 by target; bulk acquisition past gate GT1 |
| M-E | Modelling level 1 for the exemplars | a wireframe with surface, regolith base and workings for each exemplar |
| M-F | Other states | catalogues, routines and enrichment beyond Queensland, past gate GT2 |

## M-A. Slice 1 live on Hugging Face

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 1 | S1.0 (PP0) CocoIndex behaviour tests | a test file and which branch of 4.2 applies | none | S | Sonnet medium | done (PR 107, open) | six behaviours pass or are recorded as failing |
| 2 | S1.1 (PP1, NM1 names) layer names; `catalog/publish.yaml` ids by the naming rule; `core/` | nothing visible; names are right everywhere | none | M | Sonnet medium | in progress | full suite once; data files pure renames; naming test passes |
| 2a | LG1 no `is_legacy` in what minetl publishes; status is the one lifecycle field (D148, D153). The existing explorer and committed data wait for integration | **minetl's tables carry `status` only** | 2 | S | Sonnet medium | ready when 2 merges | no flag in any minetl table or card; the contract on the published edition asserts the column absent |
| 3 | S1.2 (PP2, PP3) `arcgis` connector, HTTP client, extraction component, admission checks, status | a status row for the source | 1, 2 | M | Opus high designs; Sonnet medium | ready when 2 merges | a fake failing each check is quarantined, last good kept |
| 4 | S1.3 (PP5, ES1) publisher, gate, editions with `held`, cards, collection | a scratch dataset on the Hub with its card | 2 | M | Sonnet medium; gate by Opus | ready when 2 merges | fake-Hub tests; gate tests; owned paths only |
| 5 | S1.4 registry from published sources; `ids/aliases.parquet`; edition checks | registry tables; an alias on a forced merge | 3 | M | Sonnet medium; lead reviews | designed | registry equals today's for the source; unaliased retirement fails |
| 6 | S1.4b one-time import of the other eighteen sources | all nineteen sources in the edition, eighteen marked "not yet migrated" | 4, 5 | S | Sonnet medium | designed | hashes equal git's; data contract passes on a scratch edition |
| 7 | S1.4c (VF1 first part) derived values and fill rates | fill-rate table in the status | 5 | M | Sonnet medium; Opus reviews rules | designed | rules tested and versioned; no source value overwritten |
| 8 | S1.5 (PP6, PP7, PP8) the Job, lease, state, bootstrap, bundle on push; first public edition; weekly schedule; badge, Discussion | **the public dataset `drksci/minetl`** with its viewer, badge and status | 4, 5, 6 | L | Sonnet medium; lead runs the first edition | designed | reach test; every config valid in the viewer; a second run does nothing |
| 9 | S1.6 `ama deploy minetl` with local `wrangler` (D150); the AMA site is not rebuilt from the Hub (D153) | the deploy path working, shown by item 9a | 8 | M | Sonnet medium | designed | preview equals the git-built site; no new edition means one conditional request; no Cloudflare secret on the Hub |
| 9a | MN1 minimal `/dossier/minetl` (D152) | **drksci.com/dossier/minetl**: status, two dataset cards, the `au_qld_minocc` table cards | 8, 9 | S | Sonnet medium | designed | generated from the edition manifests; linked from the Hub cards |
| 10 | S1.6b (TS1 first part) Irvinebank test and report page | **the first test report** at `/dossier/minetl/reports/irvinebank`, linked from the status table | 8 | M | Sonnet medium; Opus designs the page | designed | three sites shown; everything not yet due listed as missing with its task |
| 11 | S1.7 slice acceptance | two clean scheduled runs | 9, 10 | S | lead | designed | forced failure keeps last good; forced registry fall is `held`; cost in COSTS.md |

## M-B. All ingestion sources live

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 12 | Slice 2 `au_sa_mindep` (wfs) | the source no longer "not yet migrated" | M-A | M | Sonnet medium | designed | live equals imported, or the difference explained |
| 13 | Slice 3 `au_nt_modat` (csv_zip) | same | 12 | S | Sonnet medium | designed | same |
| 14 | Slice 4 `au_qld_mineopenings` (arcgis_gappy), RD1 part | openings by `minocc_id` in the test report; Portal kept | 13 | M | Sonnet medium; Opus reviews linking | designed | fixture: 9 and 14 openings, fields kept |
| 15 | Slice 5 `au_qld_am` (hub_staged, PP4), NM1 new public bucket (the old one deprecated, kept), RD1 layers 62, 44, 60, 14, 25 | the originals bucket public as `drksci/minetl`; new layers in the report | 14 | L | Sonnet medium; lead reviews | designed | object hashes equal before and after; layer counts of the fixture |
| 16 | Slices 6 to 8 `au_qld_am_ugw`, `au_qld_coal`, `au_qld_minocc_db`; stage, model and views in the Job; RD1 cross-layer identity | `views/` built by the Job; Great Southern's nine openings counted once | 15 | L | Sonnet medium | designed | fixture's physical-opening counts |
| 17 | GR1 mine groups | **a page for the Governor Norman group** listing its members' workings | 16 | M | Opus high designs; Sonnet medium | designed | three groups of the fixture, members with method and confidence |
| 18 | Slices 9 to 19, one source each | each source live in turn | 16 | L in all | Sonnet medium | designed | per slice: live equals imported or explained; two clean runs |
| 19 | ON1 deterministic vocabulary and mapping proposer; names-only fields table | a proposal resolved without a person, in the status | 18 | M | Opus high designs checks; Sonnet medium | designed | replay on recorded history, with the share a person agrees with |
| 20 | (deferred by D153) `data/` out of git and the AMA site reading the Hub | nothing: waits for the integration design | integration design | M | n/a | out of scope for now | n/a |
| 21 | ES1b Croissant and link checks on the cards | valid Croissant on each dataset page | 8 | S | Sonnet medium | designed | deferred until a repository has outside readers (section 21) |

## M-C. Queensland exemplars enriched

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 22 | EX1 the experiment and the exemplar set | a table per source: yield, precision, size, licence | research PR `claude/exp-irvinebank-yield` | M | lead; Sonnet medium assists | designed (can start once the research PR lands; needs no slice) | every figure marked measured or estimated; harvest order set |
| 23 | EN1 framework: the facet runner and schema (D151), budgets, AI layer, search provider | the workings and depth-backfill facets end to end on one exemplar | 22, M-A | M | Opus high designs; Sonnet medium | designed | second run does nothing |
| 24 | DS1.a `gsq_report_search`, DS1.b `qdex_reference_follow` | **Vulcan's three reports found with no model**, in the report | 23 | M | Sonnet medium; lead reads terms | designed | yield and precision on the exemplars |
| 25 | DS1.c `qld_abandoned_mines_layers`, DS1.d `tenement_history`, DS1.e `heritage_register`, DS1.f `ozmin_references` | a report section per routine | 23, 16 | M | Sonnet medium | designed | same |
| 26 | ES2 imagery to `minetl-imagery`; IM1 both LiDAR services at native resolution | **Vulcan's shafts visible** in the detail view | 8 | L | Opus high designs; Sonnet medium | designed | both services tried and recorded; bytes per site |
| 27 | SC1 the funnel: score, target, level, triggers, `ops research` | each exemplar's funnel choice with its indicators | 23, 26, 16 | M | Opus high designs; Sonnet medium | designed | changed input re-runs one site; escalations logged |
| 28 | TR1 triage: acquisition, publisher text, parts | parts per document, text origin shares | 24 | M | Sonnet medium | designed | bytes and requests per document |
| 29 | TR3 parts to streams (ES3 vocabularies with it) | share placed by rule, by model, left `OTHER` | 28 | M | Sonnet medium; Opus reviews rules | designed | no part without a stream row |
| 30 | ST1 stream: workings and plans | **Governor Norman's adits, portals and declines**, with evidence | 29, 17 | L | Opus high designs; Sonnet medium | designed | found, or the documents read are named |
| 31 | ST2 to ST8 streams, in the order of yield EX1 measures | a dossier section each | 29 | M each | Sonnet medium; Opus reviews contracts | designed | procedural share and remainder per attribute |
| 32 | TR2 our OCR, only if EX1 shows pages with no usable text | the share of pages that needed it | 28, H4 | M | Opus designs evaluation; Sonnet | designed | quality on a labelled sample |
| 33 | DS2.x R1 routines on the exemplars: company reports, ASX, theses, Mindat, archives, library, Trove when a key is set | yield and cost per site per routine | 23 | S each | Sonnet medium; lead reads terms | designed | precision on a labelled sample |
| 34 | DS3 assisted research (R2), DS4 deep research (R3) | **a cited research brief** for each Irvinebank site, with its cost | 27, 28, 33 | L | Opus high designs; lead reviews budget | designed | repeat request with unchanged inputs costs nothing |
| 35 | EN9 inferred values; VF1 complete | Vulcan's depth, length, working type, era filled or `unknown` | 30, 31 | M | Opus high designs; Sonnet medium | designed | calibrated on a committed sample |
| 36 | EN8 site and group dossiers, cards, page; ST9 other | **the dossier pages** for the exemplar set | 30, 31 | M | Opus high designs the page; Sonnet medium | designed | acceptance of 13.4 and 11.15 on the set |
| 37 | ON2 model-assisted vocabulary proposer | proposals with cost | 19, 29 | M | Sonnet medium; lead reviews | designed | deferred until after 36 (section 21) |

## M-W. Conditions by weather

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 38 | EV1 sources: gridded rainfall, forecasts, gauges, into `minetl-environment` | dataset cards and a daily status row | M-A (connectors) | M | Sonnet medium; lead reads terms | designed | grid and time-series connectors; a no-change day fetches nothing new |
| 39 | EV2 sources: stream networks and catchments | the same | 38 | M | Sonnet medium | designed | catchment index built once and memoised |
| 40 | WX1 `minetl-weather` on the Palmer River and Irvinebank catchments | **conditions on the site cards**; the wet-footprint layer | 38, 39 | L | Opus designs the model checks; Sonnet medium | designed | SPEC-WATER section 7; eligible count and sites-per-day distribution reported |
| 41 | AN1 terrain, hydrology and prospecting products as Jobs | their tables in `minetl-derived` | 39 | M | Sonnet medium | designed | two scheduled runs; cost in COSTS.md |

## M-D. Queensland-wide R0 and R1

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 42 | GT1 gate: exemplars to all Queensland | the measurements in a pull request | 36 | S | lead | designed | thresholds of `catalog/enrich/gates.yaml` met |
| 43 | DS1 statewide linking; TR1 bulk acquisition in priority order | documents on every Queensland site page that has any | 42 | L | Sonnet medium | designed | bytes and requests within budget; link precision holds on a new sample |
| 44 | DS2 statewide, by target and budget | R1 candidates for sites whose target calls for it | 42 | M | Sonnet medium | designed | query budget respected |
| 45 | Streams statewide, those that passed the gate | dossier sections across Queensland | 43 | L | Sonnet medium | designed | procedural share holds |

## M-E. Modelling level 1 for the exemplars

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 46 | EV3 sources: regolith depth grid, geological maps and structures (MD1) | dataset cards | 38 | M | Sonnet medium; lead reads licences | designed | coverage over the exemplars |
| 47 | MD2 surface mesh; MD3 workings geometry | shafts and portals as 3D elements | 26, 30 | M | Opus high designs; Sonnet medium | designed | every element with provenance |
| 48 | MD4 regolith base; MD5 assembly and the see-through wireframe; `modelling_target` | **a wireframe** for Vulcan, the Governor Norman group and Great Southern | 46, 47, 27 | L | Opus high designs the view; Sonnet medium | designed | acceptance of 11.16 |
| 49 | EV4 sources: drillholes, geophysics; MD6 lode plane, outcrop trace, orebody (L3) | a lode plane where strike and dip are recorded | 48 | L | Opus; lead reviews | designed | Burra for L3 |
| 50 | MD7 paleo-surface and eroded extent; MD8 workings from plans | one exemplar with its uncertainty envelope | 49 | L | Opus; lead reviews | designed | never drawn unmarked |

## M-F. Other states

| # | Item | You will see | Depends on | Size | Tier | Status | Acceptance |
|---|---|---|---|---|---|---|---|
| 51 | GT2 gate: Queensland to other states | the measurements | 45 | S | lead | designed | thresholds met |
| 52 | DS1.x other catalogues (WAMEX, SARIG, GEMIS, MRT, DIGS, Victoria, GA), in yield order; EV5 tenements nationally | documents on other states' site pages | 51 | L | Sonnet medium; lead reads licences | designed | per routine: yield and precision |
| 53 | Exemplars and streams per state | dossiers beyond Queensland | 52 | L | as M-C | designed | as M-C |
| 54 | PP10 registry as one memoised component | faster builds, if they are slow | 20 | M | Sonnet medium | designed | only if the measured build time warrants it |

## Ready to start now

0. **LG1**, the legacy flag removed, as soon as S1.1 merges and before S1.5 publishes.
1. **S1.2**, the `arcgis` connector and the extraction component, as soon as S1.1 merges (S1.0 is done).
2. **S1.3**, publisher, gate, editions and cards, beside S1.2.
3. **EX1**, the experiment, which needs no slice: only the research pull request.

## Completeness: every owner request of this design thread

| Request | Decisions | SPEC-PIPELINE | Backlog | Gap |
|---|---|---|---|---|
| Layer names (no bronze, silver, gold) | D91 | 2.1 | 2 | none |
| Naming rule for the estate | D113 | 6.1 | 2, 15 | a bucket and a dataset sharing the id `drksci/minetl` is **not verified**; item 15 tests it first, fallback `drksci/minetl-originals` |
| Hugging Face estate standard, cards, links | D95 | 6 | 4, 21 | Croissant and link checks deferred to item 21 |
| Hub as the store of record, public | D94, D107 | 6, 7 | 8 | none |
| Scheduled Jobs, not Actions or the home runner | D92, D121 | 8 | 8, 41 | whether a Job reaches every source host is measured at item 8 (D110) |
| Public, all inclusive | D107, D109, D113, D114 | 9 | 4, 15 | none; sensitivity (D31) still withholds, by design |
| CocoIndex as the default framework | D96, D116 | 4 | 1, 3 | PR 107's result was not read here; the 4.2 branch is named in its handoff |
| Robust sources, failing alone | D93, D97 | 3, 5 | 3, 12 to 18 | none |
| One source at a time | D122, D123 | 15.1 | M-A, M-B | none |
| Enrichment: discover, triage, streams | D130 | 11.10 to 11.14 | 23 to 36 | none |
| Named discovery routines | D135 | 11.11 | 24, 25, 33 | each host's terms are read in its task, not yet |
| Research levels R0 to R3 | D131 | 11.11 | 24, 33, 34 | none |
| Score, target, level | D132 | 11.15 | 27 | none |
| Staged funnel | D136 | 11.15 | 27 | none |
| Bulk, automated, upfront | D131, D141 | 11.11, 21 | 24, 43 | R1 is by target and budget, not every site: about USD 4,000 otherwise (section 21) |
| Exemplars, procedural first, gates | D134 | 11.12 | 22, 42, 51 | `docs/research/qld-exemplars.yaml` and the experiment results had **not arrived** |
| Value backfill | D125 | 12.5 | 7, 35 | none |
| LiDAR, both services | D124 | 11.9 | 26 | the diagnosis is the lead's, not re-checked here |
| Irvinebank test set and report | D129 | 13.5, 13.9 | 10, then every slice | the fixture's numbers are the lead's baseline, unreproduced |
| Mine groups | D127 | 13.7 | 17 | group, `link_id` and `tenement_uid` forms are **not yet in SPEC-IDS**; written in items 17, 25 |
| Workings from documents | D128 | 13.8 | 30 | none |
| Classification by the ontology | D103 | 12 | 29 | proposed vocabularies are not loaded until ES3 |
| Ontology automation | D112, D120 | 12.4 | 19, 37 | none |
| Trove, link-only | D104, D108 | 11.7 | 33 | needs the optional `TROVE_API_KEY` from the owner |
| Status badge and Discussion | D105 | 8.4 | 8 | whether the owner is notified of own-token comments is unverified |
| Deploy from the owner's machine | D150, D117 | 14 | 9 | the site lags an edition while that machine is off (accepted) |
| Facets as the one unit, weighed against Quinten | D151 | 24 | 23, then every enrichment and modelling item | sections 11.10 to 11.18 still use the older names; drill holes and structures are not model kinds yet |
| 3D, paleo-surface, modelling | D137, D138 | 11.16 | 46 to 50 | none |
| Adopt, not build | D139 | 11.17 | each modelling item | GitHub commit activity not checked; gauge services' terms unread |
| Weather, not every site every day | D140, D141 | 11.18 | 38 to 40 | sites-per-day is an estimate until item 40 measures it |
| Environmental data as sources | D142 | 11.19 | 38, 39, 46, 49, 52 | none |
| Modular architecture | D143 | 22 | each item moves its modules (22.5) | none |
| Claude SDK for all cognitive work | D145 | 11.20 | 23, 29 to 35 | models per task are chosen in item 22 |
| Frameworks and DI by a value test | D146 | 22, 22.6 | each item | none |
| Professional engineering, fast tests | D147 | 23 | 2 (durations and markers), then every item | the list of slow tests waits for item 2's run |
| No legacy flag; status from the ontology | D148 | 15.1 | 2a | SPEC.md still names `is_legacy` until LG1 edits it |
| Estate framed as raw and materialised | D149 | 6.0 | 4 (cards state the kind), 8 | the edition must record the catalogue version: checked in item 4 |
| minetl: the data product and its page | D152 | 6 (estate links); SPEC-DEPLOY 8 | 9a; pages added with 19, 23 and each slice | `/dossier/stope` and `/dossier/mines` are out of scope for now (owner, 2026-12-21); route pattern not dry-run |
| minetl independent, own estate; `ama-*` deferred | D153 | 6 (note above 6.0), 6.1 | all; 20 deferred | integration with AMA is undesigned; SPEC.md, SPEC-WATER and SPEC-HF bodies still say `drksci/ama-*`; `catalog/storage.yaml` not edited |
| Efficient and pragmatic | D141 | 21 | deferrals: 21, 32, 37, 54 | changed-shard upload on deploy not designed |
| Specified and backlogged | D144 | 15, this file | all | OS1's OpenSpec tree is not generated from this file |
