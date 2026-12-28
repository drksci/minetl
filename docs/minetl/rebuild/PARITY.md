# What the rebuild must match before cutover

The owner's condition for the cutover is that the rebuild supports everything the current pipeline and site do, in the
same detail. This page lists what that is, read from the code and the catalogue on 2026-12-24. Of 109 things the
current pipeline publishes, reads, works out or does, **39 are built and proven, 1 is built and unproven,
22 are specified and not built, 44 are not specified, and 3 are not needed**. They come down to
27 gaps, of which 1, 2 and 4 are done and 17 need a new change in whole or in part. This page is an inventory: work is approved and
tracked in `openspec/changes/`, not here.

A path is from the root of the repository, or from `src/minetl/`. "Proven" means that a test under
`tests/minetl/rebuild/` holds it; the tests were read, not run, for this page. The site at drksci.com and the atlas are
partly built from other repositories, which were not read.

## 1. What the current pipeline does

### What it publishes, and what reads it

| | What | Where |
|---|---|---|
| O1 | Table `registry/sites`: one row a site, 107 columns | `registry/sites.py:237, :310` |
| O2 | Table `registry/site-members`: which record belongs to which site, and on what basis | `registry/sites.py:127, :571` |
| O3 | Table `registry/conflicts`: values on which sources disagree | `registry/sites.py:106` |
| O4 | Table `registry/aliases`: earlier ids that lead to a site | `registry/sites.py:118, :607` |
| O5 | Table `registry/sources`: publisher, licence and credit line of each source | `jobs/minetl_ingest.py:297` |
| O6 | Source tables as served, for 22 sources | `jobs/minetl_ingest.py:280`; `catalog/minetl/publish.yaml:40` |
| O7 | Harmonised statements of the 22 sources, 37 columns | `sources/statements.py:33`; `jobs/minetl_ingest.py:289` |
| O8 | Harmonised features: one row a working or place, from 9 of the 22 sources | `sources/features.py:203`; `jobs/harmonise.py:6` |
| O9 | Harmonised links: a working to its site, program or document, 14 columns | `sources/features.py:51, :475`; `jobs/harmonise.py:7` |
| O10 | Facet `site_profile`: names, working types, years, deposit, resources | `catalog/minetl/facets/derive/site_profile.yaml:1` |
| O11 | Facet `vocabulary`: the ontology's terms, flat | `catalog/minetl/facets/geo/vocabulary.yaml:1` |
| O12 | Facet `site_geography`: state, local government area, locality, mining district | `catalog/minetl/facets/geo/site_geography.yaml:1` |
| O13 | Facet `site_neighbours` | `catalog/minetl/facets/geo/site_neighbours.yaml:1` |
| O14 | Facet `heritage_links` | `catalog/minetl/facets/discovery/heritage_links.yaml:1` |
| O15 | Facet `site_land`: tenures, reserves and designated areas over a site | `catalog/minetl/facets/access/site_land.yaml:1` |
| O16 | Facet `site_access`: the class the written rules give, with their citations | `catalog/minetl/facets/access/site_access.yaml:1` |
| O17 | Facet `places` (OpenStreetMap) | `catalog/minetl/facets/geo/places.yaml:1` |
| O18 | Facet `site_places` | `catalog/minetl/facets/geo/site_places.yaml:1` |
| O19 | Facet `place_places` | `catalog/minetl/facets/geo/place_places.yaml:1` |
| O20 | Facet `site_public_places` | `catalog/minetl/facets/places/site_public_places.yaml:1` |
| O21 | Facet `nearest_cities` | `catalog/minetl/facets/geo/nearest_cities.yaml:1` |
| O22 | Facet `nearest_state_watercourse` | `catalog/minetl/facets/hydrology/nearest_state_watercourse.yaml:1` |
| O23 | Facet `site_terrain`: relief, slope, survey years | `catalog/minetl/facets/terrain/site_terrain.yaml:1` |
| O24 | Facet `site_ground`: ground type, methods, advice | `catalog/minetl/facets/ground/site_ground.yaml:1` |
| O25 | Facet `site_scene`: the 3D scene of each site | `catalog/minetl/facets/terrain/site_scene.yaml:1` |
| O26 | Facet `nearest_towns` | `catalog/minetl/facets/geo/nearest_towns.yaml:1` |
| O27 | Facet `site_map_areas`: map sheets, mining region, basins, catchment | `catalog/minetl/facets/geo/site_map_areas.yaml:1` |
| O28 | Facet `area_waypoints`: named places around each study area | `catalog/minetl/facets/places/area_waypoints.yaml:1` |
| O29 | Facet `nearest_geofabric_stream` | `catalog/minetl/facets/hydrology/nearest_geofabric_stream.yaml:1` |
| O30 | Facet `work_extent`: depth, length and width read from the extent text | `catalog/minetl/facets/derive/work_extent.yaml:1` |
| O31 | Facet `tenement_links` | `catalog/minetl/facets/discovery/tenement_links.yaml:1` |
| O32 | Facet `lease_links`: historic mineral leases | `catalog/minetl/facets/discovery/lease_links.yaml:1` |
| O33 | Facet `accident_links` | `catalog/minetl/facets/discovery/accident_links.yaml:1` |
| O34 | Facet `wikidata_links` | `catalog/minetl/facets/discovery/wikidata_links.yaml:1` |
| O35 | Facet `biblio_links`: citations in the MINOCC database | `catalog/minetl/facets/discovery/biblio_links.yaml:1` |
| O36 | Facet `company_report_links`: report numbers in the MINOCC database | `catalog/minetl/facets/discovery/company_report_links.yaml:1` |
| O37 | Facet `fill_rates`: how full each column is | `catalog/minetl/facets/derive/fill_rates.yaml:1` |
| O38 | Table `dossier/site-dossier`: 28 site dossiers | `catalog/minetl/facets/dossier/site_dossier.yaml:1`; `catalog/minetl/publish.yaml:25` |
| O39 | Table `dossier/dossier-prints`, with its poster files | `catalog/minetl/publish.yaml:25`; `jobs/dossier.py:692` |
| O40 | Document store `drksci/minetl-documents`: figures, posters and request results by content hash | `catalog/minetl/publish.yaml:17`; `publish/blobs.py:44`; `publish/results.py:57` |
| O41 | Own dataset for OpenStreetMap rows (ODbL) | `jobs/release.py:76`; `publish/config.py` |
| O42 | Dataset cards: licence, credit, tables, viewer | `cards/generate.py:602, :566` |
| O43 | Card data for the site: one JSON a dataset, table, source and edition, and the status manifest | `cards/generate.py:387, :431, :467, :519` |
| O44 | Changelog, badges and lineage drawing | `cards/generate.py:280, :578, :337` |
| O45 | Edition ids, tags, held branches and the pointer `editions/current.json` | `publish/edition.py:57` |
| O46 | Data service of the Worker: files by current, edition or commit; range reads; jobs; Hub webhook | `apps/minetl/src/data/pointer.ts:31`; `apps/minetl/src/data/routes/current.ts:11`; `apps/minetl/src/data/routes/hook-hub.ts:20` |
| O47 | Pages at `/dossier/minetl`, from cards and a bundled snapshot | `apps/minetl/scripts/build_snapshot.py`; `apps/minetl/src/lib/manifest.ts:128` |
| O48 | Tables the atlas reads, and the start of its build when an edition is published | `docs/minetl/rebuild/CUTOVER.md:38`; `scripts/minetl-edition-cron.sh:15` |

### Sources it fills (43 by the Job, 4 rasters by hand)

| | What | Where |
|---|---|---|
| S1 | 19 `arcgis` sources read from the service | `jobs/minetl_ingest.py:227`; `catalog/sources/au.yaml:30` |
| S2 | 5 `arcgis` sources read from pinned copies: `au_qld_am`, `_am_ugw`, `_am_ugo`, `_am_program`, `au_qld_abandonedmines` | `connectors/arcgis_staged.py`; `catalog/sources/au.yaml:528, 653` |
| S3 | 10 `wfs` sources | `catalog/sources/au.yaml:215, 192, 292` |
| S4 | 4 `file` sources as CSV: `au_wa_wabmines`, `au_nt_modat`, `au_qld_qsa_leases`, `au_qld_slq_accidents` | `catalog/sources/au.yaml:397, 144, 1374, 1353` |
| S5 | 1 `file` source as an Access database, pinned: `au_qld_minocc_db` | `catalog/sources/au.yaml:110`; `jobs/minetl_ingest.py:176` |
| S6 | 1 `file` source as an OpenStreetMap extract: `au_nat_osm` | `catalog/sources/au.yaml:1587`; `connectors/osm_pbf.py` |
| S7 | 1 `file` source as XML: `au_qld_heritage_register` | `catalog/sources/au.yaml:1332` |
| S8 | 2 `file` sources as query results: `au_nat_wikidata_places`, `au_qld_wikidata_mines` | `catalog/sources/au.yaml:1620, 1466` |
| S9 | 4 raster sources (3 `arcgis_image`, 1 `cog_grid`): windows cut around sites. Only the old pipeline can read them | `catalog/sources/au.yaml:1221, 1248, 1274`; `catalog/sources/xx.yaml:390`; `jobs/capture.py:125`; `jobs/views.py:223` |
| S10 | Report catalogues (`ckan`) by command and request, not by the Job | `jobs/ingest.py`; `requests/handlers/document_fetch.py` |

### Processing

| | What | Where |
|---|---|---|
| P1 | Mapping interpreter: 38 mappings, crosswalks, units, positions, derivations | `sources/harmonise.py:779`; `core/rules.py`; `core/measure.py:60` |
| P2 | Site merging: shared keys, position and name, precedence, stable ids | `registry/sites.py:78, :240, :404` |
| P3 | Coverage report: what each column became, and which words no crosswalk holds | `jobs/harmonise.py:8, :177` |
| P4 | 10 admission checks on a fetch: row count, 10% drop, missing or repeated id, changed columns, positions outside the country, with limits by source | `checks/admission.py:132` |
| P5 | 12 checks after harmonising: known words, provenance, one record a site, unique ids, disagreements kept | `checks/harmonise.py:200, :220` |
| P6 | Hold when a table loses more than 10% of its rows | `jobs/minetl_ingest.py:336` |
| P7 | Scene checks | `checks/scene.py:20` |
| P8 | Licence gate | `policy/gate.py:30` |
| P9 | Credit line and licence of each source on what is published | `cards/generate.py:168` |
| P10 | Raster capture: terrain products and elevation tiles | `jobs/capture.py:64, :125`; `jobs/views.py:43, :223` |
| P11 | Links from reports to sites | `facets/discovery/link.py:56, :166` |
| P12 | Joining all links in one table, and a model's judgement of each | `catalog/minetl/facets/discovery/site_links.yaml:1`; `jobs/facet_stage.py:63` |
| P13 | Fetching documents and single addresses on request | `requests/handlers/document_fetch.py`; `requests/handlers/url_fetch.py:51` |
| P14 | Text of Word reports | `requests/converters` |
| P15 | Page text of PDFs by OCR, with image measures | `facets/dossier/page_text.py:154` |
| P16 | Figures found and classed by rule | `facets/documents_figures.py:41` |
| P17 | Classing documents and linking them, on request | `jobs/document_facets.py:31` |
| P18 | Renditions: tables and texts in other formats, and plan sheets | `requests/handlers/rendition_build.py:26`; `requests/renditions.py:63` |
| P19 | Dossier build: triage, survey, reading, history, checks, assembly | `requests/handlers/dossier_build.py`; `catalog/minetl/dossier.yaml:53` |
| P20 | Plans digitised, placed on the ground and joined into 3D workings | `facets/dossier/placement.py:231`; `catalog/minetl/facets/dossier/plan_digitise.yaml:1`; `catalog/minetl/facets/dossier/workings_synthesis.yaml:1` |
| P21 | Posters from plans: 9 variants of a sheet | `facets/dossier/plan_prints.py:205`; `catalog/minetl/prints/recipe.yaml` |
| P22 | Safety wording checks on published text | `facets/dossier/qa.py:238`; `catalog/minetl/dossier.yaml:38` |
| P23 | Private assessment kept out of what is published | `catalog/minetl/facets/dossier/access_assessment.yaml:1`; `catalog/minetl/publish.yaml:27` |
| P24 | Model calls behind one port, by session or batch, answers kept | `services/claude.py:244, :283, :386` |

### Running it

| | What | Where |
|---|---|---|
| R1 | Schedule: looks every minute; builds on a merge, new results or six hours | `jobs/edition_schedule.py:80, :106`; `scripts/minetl-edition-cron.sh` |
| R2 | One run at a time; a stale lock is cleared | `publish/ops.py:37`; `scripts/minetl-edition-cron.sh` |
| R3 | Working state saved and restored, so any machine can go on | `publish/ops.py:78, :91` |
| R4 | Retry with growing waits | `services/http.py:126` |
| R5 | Pause between requests to one host | `services/http.py:126`; `catalog/minetl/fetch.yaml` |
| R6 | Access ladder: plain, other address, browser, pinned copy | `catalog/minetl/fetch.yaml:33` |
| R7 | Hosts that work only from one named machine; running a command there | `catalog/minetl/fetch.yaml:22`; `services/runtime.py:21`; `cli.py:291` |
| R8 | Resume in the middle of a source | `connectors/pagecache.py:17` |
| R9 | Unchanged sources and tables are not done again | `sources/extract.py:85, :123`; `publish/edition.py:14` |
| R10 | Publishing in a safe order, last good kept | `publish/edition.py:57` |
| R11 | A held build put aside, to look at and accept | `publish/edition.py:12` |
| R12 | Going back to an earlier build | `publish/edition.py:57` |
| R13 | State of each source, failures with reasons, history | `sources/extract.py:401`; `cards/generate.py:519` |
| R14 | Public run status and a notice when a build ends or fails | `jobs/edition_schedule.py:166, :205`; `jobs/minetl_ingest.py:535` |
| R15 | Cost ledger, price book, budgets, traces | `usage/ledger.py:79`; `usage/pricebook.py:24`; `usage/budget.py:51`; `usage/tracing.py:42` |
| R16 | Requests: submit, wait, release, run, with the origin of each result | `requests/engine.py:77`; `cli.py:208` |
| R17 | Published only from a clean `main` | `jobs/source_tree.py:16` |

### Made by hand, and lost if nobody carries it over

| | What | Where |
|---|---|---|
| H1 | 49 crosswalks, 38 mappings, 32 vocabularies, derivation rules | `catalog/crosswalks`; `catalog/mappings`; `catalog/ontology` |
| H2 | Rules of identity, precedence and limits in the source entries | `catalog/sources/au.yaml:240` |
| H3 | Decisions on documents and grouped sites (11) | `catalog/dossier/sites` |
| H4 | The other decisions in the 16 dossier site files: held plans, ties, thresholds, notes | `catalog/dossier/sites`; `facets/dossier/overrides.py:75` |
| H5 | The list of 28 dossier sites, stage settings, 11 prompts | `catalog/minetl/dossier.yaml`; `catalog/minetl/prompts/dossier` |
| H6 | Models' answers, readings and plan geometry already paid for | `requests/answers.py`; `publish/results.py:97` |
| H7 | Rules of the Fossicking Act and the ground advice, with citations | `catalog/minetl/rules/au_qld_fossicking.yaml`; `catalog/minetl/rules/ground_advice.yaml` |
| H8 | Study areas (7), which choose the windows and places | `catalog/minetl/study_areas.yaml` |
| H9 | Poster styles (7), recipe, fonts | `catalog/minetl/prints` |
| H10 | Pinned copies: 5 layers and the MINOCC database | `catalog/sources/au.yaml:110, 528`; `jobs/minetl_ingest.py:137` |

## 2. Where the rebuild stands

| Status | Count |
|---|---|
| BUILT AND PROVEN | 39 |
| BUILT, UNPROVEN | 1 |
| SPECIFIED NOT BUILT | 18 |
| NOT SPECIFIED | 48 |
| NOT NEEDED | 3 |
| All | 109 |

### What it publishes, and what reads it

| | What | Status | Test, task or reason |
|---|---|---|---|
| O1 | Table `registry/sites` | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`); `producers/site.py` |
| O2 | Table `registry/site-members` | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`) |
| O3 | Table `registry/conflicts` | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`) |
| O4 | Table `registry/aliases` | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`). `CUTOVER.md` drops the old table at cutover (D174) |
| O5 | Table `registry/sources` | SPECIFIED NOT BUILT | `s9-app-tables` 1.6. `catalog_source` is built and carries the facts; the equal table is not |
| O6 | Source tables as served | BUILT AND PROVEN | `test_publish_and_verify_cover_the_whole_chain`, `test_stored_bodies_decode_to_what_the_connector_decodes` |
| O7 | Harmonised statements of the 22 sources | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`); `test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing`. Text the publisher cuts at 254 characters: the rebuild puts the words together whole, which is better than today (`unify-layer` 2.1) |
| O8 | Harmonised features | NOT SPECIFIED | `producers/statement.py:95` calls the same interpreter and returns only the statements. The features are dropped, and no change says so |
| O9 | Harmonised links | NOT SPECIFIED | Dropped in the same place |
| O10 | Facet `site_profile` | NOT SPECIFIED | **Open: blocks the cutover.** The app reads this table and no change builds it; `unify-layer` publishes its properties. `s9-app-tables` must say who builds it before it is approved. |
| O11 | Facet `vocabulary` | NOT SPECIFIED | **Open: blocks the cutover.** The app reads this table and no change builds it; `unify-layer` publishes `term` and `property`. `s9-app-tables` must say who builds it before it is approved. |
| O12 | Facet `site_geography` | NOT SPECIFIED | **Open: blocks the cutover.** The app reads this table and no change builds it; `unify-layer` publishes the kind `place` and the relation `within`. `s9-app-tables` must say who builds it before it is approved. |
| O13 | Facet `site_neighbours` | SPECIFIED NOT BUILT | `s9-app-tables` 1.2 |
| O14 | Facet `heritage_links` | SPECIFIED NOT BUILT | `s9-app-tables` 1.2 |
| O15 | Facet `site_land` | SPECIFIED NOT BUILT | `s9-app-tables` 1.2 |
| O16 | Facet `site_access` | SPECIFIED NOT BUILT | `s9-app-tables` 1.2 |
| O17 | Facet `places` | NOT SPECIFIED | **Open: blocks the cutover.** The app reads this table and no change builds it; `unify-layer` publishes the kind `place`. `s9-app-tables` must say who builds it before it is approved. The old rule also reads Wikidata for population. |
| O18 | Facet `site_places` | SPECIFIED NOT BUILT | `s9-app-tables` 1.3 |
| O19 | Facet `place_places` | SPECIFIED NOT BUILT | `s9-app-tables` 1.3 |
| O20 | Facet `site_public_places` | SPECIFIED NOT BUILT | `s9-app-tables` 1.3 |
| O21 | Facet `nearest_cities` | SPECIFIED NOT BUILT | `s9-app-tables` 1.3 |
| O22 | Facet `nearest_state_watercourse` | SPECIFIED NOT BUILT | `s9-app-tables` 1.5 |
| O23 | Facet `site_terrain` | SPECIFIED NOT BUILT | `s9-app-tables` 1.5; waits for the rasters |
| O24 | Facet `site_ground` | SPECIFIED NOT BUILT | `s9-app-tables` 1.5; waits for `site_terrain` |
| O25 | Facet `site_scene` | SPECIFIED NOT BUILT | `s9-app-tables` 1.5. Cannot be equal until features, links and rasters exist, which its tasks do not say |
| O26 | Facet `nearest_towns` | NOT SPECIFIED | `SPRINTS.md` lists it as not needed because no app table names it; the parity condition is later and wider |
| O27 | Facet `site_map_areas` | NOT SPECIFIED | As `nearest_towns` |
| O28 | Facet `area_waypoints` | NOT SPECIFIED | As `nearest_towns` |
| O29 | Facet `nearest_geofabric_stream` | NOT SPECIFIED | As `nearest_towns` |
| O30 | Facet `work_extent` | NOT SPECIFIED | Only the `errata` design mentions it |
| O31 | Facet `tenement_links` | NOT SPECIFIED | No mention in the rebuild |
| O32 | Facet `lease_links` | NOT SPECIFIED | No mention in the rebuild |
| O33 | Facet `accident_links` | NOT SPECIFIED | No mention in the rebuild |
| O34 | Facet `wikidata_links` | NOT SPECIFIED | No mention in the rebuild |
| O35 | Facet `biblio_links` | NOT SPECIFIED | `SPRINTS.md` names it under "after the cutover", with no change |
| O36 | Facet `company_report_links` | NOT SPECIFIED | `site_document` links the report numbers a mine record states; no test shows it covers this table |
| O37 | Facet `fill_rates` | BUILT AND PROVEN | In another form, `catalog_stat` (`runner/catalog_tables.py:236`): `test_the_cards_say_what_was_measured_from_the_facets`. It counts an empty text or list as filled; the old rule does not |
| O38 | Table `dossier/site-dossier` | NOT SPECIFIED | `CUTOVER.md` keeps it as it is, "not rebuilt". No change says where it lives once the old datasets stop |
| O39 | Table `dossier/dossier-prints` | NOT SPECIFIED | No mention in the rebuild |
| O40 | Document store `drksci/minetl-documents` | NOT SPECIFIED | No change says whether it stays or moves |
| O41 | Own dataset for OpenStreetMap rows | SPECIFIED NOT BUILT | `s9-app-tables` 1.3; `unify-layer` 3.8. ADR 0005 replaces the dataset with a licence on each file; the test that only these files carry ODbL is not written |
| O42 | Dataset cards | BUILT AND PROVEN | `test_the_card_is_deterministic_and_public_and_publishing_needs_a_token`, `test_each_dataset_and_source_card_gives_its_citation` |
| O43 | Card data for the site | NOT SPECIFIED | `docs.json` and `catalog_*` hold much of it (`test_docs_json.py`) in another shape; no change maps one to the other for the pages |
| O44 | Changelog | NOT NEEDED | The commit is the version (D174). The lineage drawing has no replacement; nothing outside the cards uses it as far as this repository shows |
| O45 | Edition ids | NOT NEEDED | D174: the commit is the version. The Worker reads the pointer, so its reader has to change (next rows) |
| O46 | Data service of the Worker | NOT SPECIFIED | Reads the old datasets and their pointer. `s9-app-tables` leaves the reader change out |
| O47 | Pages at `/dossier/minetl` | NOT SPECIFIED | No change points them at the new datasets |
| O48 | Tables the atlas reads | NOT SPECIFIED | The tables are counted above. The reader change is a draft elsewhere: not visible from this repository. Nothing in `runner/` starts a build |

### Sources it fills (43 by the Job, 4 rasters by hand)

| | What | Status | Test, task or reason |
|---|---|---|---|
| S1 | 19 `arcgis` sources read from the service | BUILT AND PROVEN | By kind: `test_the_arcgis_connector_passes_the_adapter_contract`. Which of them are live in the new store is not visible from this repository |
| S2 | 5 `arcgis` sources read from pinned copies | BUILT AND PROVEN | `test_pinned_copies_pass_the_adapter_contract_without_a_request`. The 5 are stored whole: 13,176 rows |
| S3 | 10 `wfs` sources | BUILT AND PROVEN | By kind: `test_the_wfs_connector_passes_the_adapter_contract` |
| S4 | 4 `file` sources as CSV | BUILT AND PROVEN | `test_the_file_connector_passes_the_adapter_contract` |
| S5 | 1 `file` source as an Access database | BUILT AND PROVEN | `test_the_pinned_access_database_passes_the_adapter_contract` (runs only with the pinned file at hand) |
| S6 | 1 `file` source as an OpenStreetMap extract | BUILT AND PROVEN | `test_the_osm_format_passes_the_adapter_contract` |
| S7 | 1 `file` source as XML | BUILT AND PROVEN | `test_adapter_file.py`, with `file_xml` in the contract suite |
| S8 | 2 `file` sources as query results | BUILT AND PROVEN | `test_the_file_connector_passes_the_adapter_contract`, with `file_sparql` |
| S9 | 4 raster sources | BUILT AND PROVEN | `raster-windows`: the kinds `arcgis_image_windows` and `cog_grid_files`, with `test_the_requests_are_those_of_the_frozen_capture`. A Copernicus file was read live, and a window of each Queensland service; one was compared with the frozen capture's (`MEASUREMENTS.md`) |
| S10 | Report catalogues | BUILT AND PROVEN | More than the old Job does: `test_the_ckan_connector_passes_the_adapter_contract`, `test_files_are_stored_as_served_extracted_in_the_same_pass_and_never_fetched_twice` |

### Processing

| | What | Status | Test, task or reason |
|---|---|---|---|
| P1 | Mapping interpreter | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`). Wrapped as it is; the layer waits for a decision (`mapping-as-built` 2.1) |
| P2 | Site merging | BUILT AND PROVEN | `test_the_new_path_gives_the_rows_of_the_frozen_edition` (needs the frozen edition on disk; recorded as equal in `CUTOVER.md`); `test_many_site_ids_gone_with_no_alias_stop_the_publish` |
| P3 | Coverage report | NOT SPECIFIED | `producers/statement.py:95` drops it |
| P4 | 10 admission checks on a fetch | NOT SPECIFIED | Two narrower holds are proven: a fetch under half the last (`test_a_fetch_far_smaller_than_the_last_is_held_until_it_is_accepted`) and a column a facet reads that has gone (`test_a_column_a_facet_reads_that_is_gone_holds_the_source_until_it_is_accepted`). The rest is proposed in `fetch-checks` |
| P5 | 12 checks after harmonising | NOT SPECIFIED | None is called in `runner/` or `engine/`. One has a counterpart: a repeated id fails the table (`engine/stamp.py:101`) |
| P6 | Hold when a table loses more than 10% of its rows | NOT SPECIFIED | Only lost site ids are guarded (`runner/publish_facets.py:61`). Proposed in `fetch-checks` |
| P7 | Scene checks | NOT SPECIFIED | `s9-app-tables` 1.5 does not name them |
| P8 | Licence gate | BUILT AND PROVEN | `test_a_source_that_may_not_be_redistributed_stops_the_publish`. The rule is wider by decision (D177) |
| P9 | Credit line and licence of each source on what is published | BUILT AND PROVEN | `test_rows_stamp_as_a_derived_facet_and_carry_both_licences`, `test_a_card_says_a_licence_is_not_stated` |
| P10 | Raster capture | NOT SPECIFIED | The windows are fetched and stored by `raster-windows` (S9). What is made from their pixels, terrain products and elevation tiles, is in no task: `s9-app-tables` 1.4 measures and recommends |
| P11 | Links from reports to sites | BUILT AND PROVEN | `site_document`: `test_a_mine_record_that_names_a_report_is_a_stated_link_even_when_no_site_holds_the_record`. The old Job never publishes its own version |
| P12 | Joining all links in one table | NOT NEEDED | Written, and never run by the Job, so not something it does (parity as set in `OPERATING.md`) |
| P13 | Fetching documents and single addresses on request | BUILT AND PROVEN | As collections, without a request: `test_a_collection_waits_for_its_listing_and_is_fetched_after_it_in_the_same_pass` |
| P14 | Text of Word reports | BUILT AND PROVEN | `test_documents_have_text_or_the_reason_they_have_none`, `test_pages_follow_page_breaks_and_sections_and_a_text_box_is_read_once` |
| P15 | Page text of PDFs by OCR | SPECIFIED NOT BUILT | `s6-document-layout` 1.2; planned for after the cutover |
| P16 | Figures found and classed by rule | SPECIFIED NOT BUILT | `s6-document-layout` 2.3, 2.4 |
| P17 | Classing documents and linking them | NOT SPECIFIED | `site_document` covers part of the linking; document classes are in no change |
| P18 | Renditions | NOT SPECIFIED | No mention in the rebuild |
| P19 | Dossier build | NOT SPECIFIED | `CUTOVER.md` keeps the 28 and does not rebuild them. A dossier could not be made or redone after the old code is deleted |
| P20 | Plans digitised | NOT SPECIFIED | As the dossier. `site_scene` reads the result |
| P21 | Posters from plans | NOT SPECIFIED | No mention in the rebuild |
| P22 | Safety wording checks on published text | NOT SPECIFIED | Needed as soon as any text of ours is generated |
| P23 | Private assessment kept out of what is published | NOT SPECIFIED | The rebuild has no private table; where the existing rows go is not said |
| P24 | Model calls behind one port | NOT SPECIFIED | An outline in `later-shared-work`, with no tasks or requirements to build from |

### Running it

| | What | Status | Test, task or reason |
|---|---|---|---|
| R1 | Schedule | NOT SPECIFIED | The rebuild runs by hand. A schedule is held for the owner (`OPERATING.md`) |
| R2 | One run at a time; a stale lock is cleared | BUILT AND PROVEN | `test_a_second_run_says_one_is_working_and_does_nothing`, `test_two_runs_started_together_leave_one_working_and_a_killed_one_holds_nothing`. On one machine; the old lease holds across machines |
| R3 | Working state saved and restored | BUILT AND PROVEN | `test_a_lost_work_folder_costs_no_fetch_and_no_commit` |
| R4 | Retry with growing waits | BUILT AND PROVEN | `test_a_source_that_keeps_failing_is_tried_less_and_less_often`, `test_one_429_loses_nothing_fails_no_source_and_is_asked_once_more` |
| R5 | Pause between requests to one host | BUILT AND PROVEN | `test_a_hosts_pause_holds_from_one_source_to_the_next`, `test_every_client_of_a_run_shares_one_pace` |
| R6 | Access ladder | BUILT AND PROVEN | `test_a_refused_source_is_landed_by_the_browser_and_the_snapshot_says_so`. The pinned step is a source option in both |
| R7 | Hosts that work only from one named machine; running a command there | BUILT AND PROVEN | `test_a_host_that_answers_one_machine_is_asked_from_it_alone`. `run-on` is not needed: the whole run is on that machine |
| R8 | Resume in the middle of a source | BUILT AND PROVEN | `test_a_hanging_fetch_holds_up_no_other_publisher_and_resumes_after_the_cap`; `cocoindex-sources` replaces it |
| R9 | Unchanged sources and tables are not done again | BUILT AND PROVEN | `test_an_unchanged_edit_date_requests_no_page`, `test_a_second_publish_makes_no_commit_and_a_changed_summary_changes_all_three` |
| R10 | Publishing in a safe order | BUILT AND PROVEN | `test_a_commit_with_a_stale_parent_raises_and_changes_nothing`, `test_a_run_killed_between_upload_and_commit_shows_nothing_and_the_next_makes_one_commit` |
| R11 | A held build put aside | BUILT AND PROVEN | By source: `run --accept`, `test_a_held_source_says_it_is_held_and_not_what_the_run_wrote_down` |
| R12 | Going back to an earlier build | NOT SPECIFIED | Any commit can be read; no command, test or written step for going back in the new datasets |
| R13 | State of each source | BUILT AND PROVEN | `test_every_source_has_one_state`, `test_the_health_columns_say_what_the_history_holds` |
| R14 | Public run status and a notice when a build ends or fails | NOT SPECIFIED | `status` prints on the machine. Alerts are held for the owner (`OPERATING.md`) |
| R15 | Cost ledger | NOT SPECIFIED | An outline in `later-shared-work`. The rebuild makes no paid call today |
| R16 | Requests | NOT SPECIFIED | Nothing in the rebuild. The dossier, prints and renditions stand on it |
| R17 | Published only from a clean `main` | NOT SPECIFIED | The commit is written down, and marked when the tree has changes (`runner/publish_facets.py:126`); nothing is refused |

### Made by hand, and lost if nobody carries it over

| | What | Status | Test, task or reason |
|---|---|---|---|
| H1 | 49 crosswalks | BUILT AND PROVEN | Read by the rebuild where they lie: `test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing`; `test_mappings.py` |
| H2 | Rules of identity | BUILT, UNPROVEN | Identity and precedence are used (equal `site`). The `admission` limits of 12 entries are proposed in `fetch-checks` |
| H3 | Decisions on documents and grouped sites | SPECIFIED NOT BUILT | `errata` 3.5 |
| H4 | The other decisions in the 16 dossier site files | NOT SPECIFIED | The `errata` design calls them "settings of the dossier" that stay; the dossier is not carried |
| H5 | The list of 28 dossier sites | NOT SPECIFIED | With the dossier |
| H6 | Models' answers | NOT SPECIFIED | In the private store and the document store. No change copies or keeps them |
| H7 | Rules of the Fossicking Act and the ground advice | SPECIFIED NOT BUILT | With `site_access` and `site_ground`: `s9-app-tables` 1.2, 1.5 |
| H8 | Study areas | BUILT AND PROVEN | For the raster windows: `test_the_written_envelopes_are_those_of_the_frozen_capture`. `area_waypoints` is O28 |
| H9 | Poster styles | NOT SPECIFIED | With the posters |
| H10 | Pinned copies | BUILT AND PROVEN | S2, and `au_qld_minocc_db` for the database: on 2026-12-25 the store holds a finished fetch of each of the six |

## 3. The gaps, in build order

Lowest layer first. S is one task, M a change of fewer than ten tasks, L more than that.

| | Layer | Gap | Closes | Change | Size |
|---|---|---|---|---|---|
| 1 | Sources | Proof that the pinned layers, the XML and the query results land and decode | S2, S7, S8, H10 | done: `reader-proofs` | S |
| 2 | Sources | The pause between two sources of one host | R5 | done: `source-layer-defects` 2.1 | S |
| 3 | Sources | Raster windows as a source: the source half is built and proven. Left: the products made from the pixels | S9, P10 | a new change | M |
| 4 | Sources | Hosts that need one named machine: a test, and a word on `run-on` | R7 | done: `reader-proofs` | S |
| 5 | Mapping to the shared model | The decision on the mapping layer, which all below rests on | P1 | decided: `unify-layer`, approved 2026-12-28 (`mapping-as-built` is closed into it) | S |
| 6 | Mapping to the shared model | Workings, places and their links as facets | O8, O9 | needs a new change, before `s9-app-tables` 1.5 | M |
| 7 | Mapping to the shared model | Checks on a fetch and after mapping, limits by source, row loss by table, the coverage report | P3, P4, P5, P6, H2 | `fetch-checks` (P4, P6, H2); P3 and P5 are `unify-layer`'s | M |
| 8 | Facets and cards | Card data for the pages: what `docs.json` and `catalog_*` lack | O43 | needs a new change | M |
| 9 | Documents and text | OCR of PDFs, figures and their classes | P15, P16 | `s6-document-layout`; planned after the cutover, which parity does not allow without a ruling | L |
| 10 | Documents and text | Document classes | P17 | needs a new change | S |
| 11 | Documents and text | Renditions | P18 | needs a new change, or a ruling that nobody uses them | M |
| 12 | Links | Tenements, leases, accidents, Wikidata, bibliography, company reports | O31, O32, O33, O34, O35, O36 | needs a new change; the adaptor is `s9-app-tables` 1.1 | M |
| 13 | Application tables | `site_profile` | O10 | open: `s9-app-tables` must say who builds it | S |
| 14 | Application tables | The vocabulary, geography, land and rule tables, and heritage links | O11, O12, O13, O14, O15, O16, H7 | open (O11, O12); `s9-app-tables` 1.1, 1.2 | M |
| 15 | Application tables | The OpenStreetMap tables, their licence test, and the ruling on Wikidata | O17, O18, O19, O20, O21, O41 | open (O17); `s9-app-tables` 1.3 | M |
| 16 | Application tables | Watercourse, terrain, ground and scene, with the scene checks | O22, O23, O24, O25, P7 | `s9-app-tables` 1.5; the scene checks need adding | M |
| 17 | Application tables | `registry/sources` | O5 | `s9-app-tables` 1.6 | S |
| 18 | Application tables | Towns, map areas, waypoints, Geofabric stream, work extent | O26, O27, O28, O29, O30 | needs a new change, or a ruling that they are dropped | M |
| 19 | Application tables | The 28 dossiers, posters, document store, paid answers and private rows kept and readable | O38, O39, O40, P23, H6 | needs a new change | M |
| 20 | Application tables | Making a dossier: stages, plans to 3D, wording checks, posters, hand-made decisions | P19, P20, P21, P22, H3, H4, H5, H9 | needs a new change; 11 decisions are `errata` 3.5 | L |
| 21 | Operations | Requests and the model port that the dossier stands on, with the ledger and caps | P24, R15, R16 | needs a new change; `later-shared-work` is an outline | L |
| 22 | Operations | The Worker and its pages read the new datasets | O46, O47 | needs a new change | L |
| 23 | Operations | The atlas reads the new tables and is started when they change | O48 | needs a new change here for the start; the reader is elsewhere | M |
| 24 | Operations | A schedule | R1 | needs a new change, and the owner's approval | S |
| 25 | Operations | Public status and a notice when something fails | R14 | needs a new change | S |
| 26 | Operations | Going back to an earlier state, written down and tried once | R12 | needs a new change | S |
| 27 | Operations | Publishing only from a clean `main` | R17 | needs a new change | S |

## Rulings this list needs

- `SPRINTS.md` leaves four facets and every dossier rule out of the cutover because no app table names them. The parity
  condition of 2026-12-24 is later and wider. Rows O26 to O29 and the dossier rows count as gaps until someone rules.
- The old `places` table reads Wikidata for population. In `unify-layer` Wikidata is an ordinary source (`PLAN.md`
  section 9); whether the rows must be equal is settled by its comparison (task 3.5).
- `s6-document-layout` is planned for after the cutover, and the dossier's page text and figures come from the same work
  (P15, P16).
