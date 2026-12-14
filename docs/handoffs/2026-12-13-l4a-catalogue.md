# L4a handoff: the Australian catalogue (2026-12-13)

Branch `claude/l4a-catalogue`, draft pull request #72. Brief: `docs/DELEGATION.md`, "L4a". The tranche was closed at the
owner's request ("finish up this tranche"): no further publisher was started once GEMIS and staging were running; what is
not done is listed below for a follow-up session.

Evidence from this session is **local only** (a session's disk): every manifest written here carries `"store": "local"`
and the matrix shows such tables as `partial (landed in a session; not yet in the evidence store)`. The three Queensland
manifests of L1 were set to `local` as well (their objects were landed in a session too). Three manifests came from the
owner's runner via main (`au_nat_earthresource`, `au_nsw_gs`, `au_nsw_public_gs`); those are the Hub's and were kept.

## Products: landed, declared and not landed, not declared

Access step is the highest step the product needed: **every product below was reached at step 1 (plain request, honest
User-Agent)**, except the Queensland MINOCC zip (step 5, the pin, from L1). No browser, no pin and no other distribution
was needed for any new product.

### Landed here and staged (counts: published = landed = staged unless said)

| Product | Family | Tables landed / listed | Rows (publisher = landed = staged) | Ledger |
|---|---|---|---|---|
| `au_sa_sarig_mindep` (46 WFS types) | registry | 46 / 46 (3 hold no rows, so 43 staged tables) | 33,346 | balances |
| `au_sa_sarig_projects` | registry | 3 / 3 | 110 | balances |
| `au_tas_mrt_occurrences` | registry | 1 / 1 | 8,301 | balances |
| `au_tas_mrt_agson` | registry | 3 / 5 (boreholes, tenements excluded: context) | 25,036 | balances |
| `au_tas_mrt_ogc` | registry | 2 / 50 (MineralOccurrences 8,301; Strategic_Resources 8,519; the rest context, documents or petroleum) | 16,820 | balances |
| `au_tas_mrt_map_indexes` (DocumentIndex 12,959 and map indexes) | documents | 19 / 24 | 14,047 | balances |
| `au_tas_mrt_historic_indexes` | documents | 5 / 5 | 646 | balances |
| `au_wa_slip_mining` (MINEDEX layer 0) | registry | 1 / 41 (40 excluded with reasons) | 48,591 | balances |
| `au_wa_wamex_index` (layer 22) | documents | 1 / 1 | 119,296 | balances |
| `au_wa_minedex_extract` (DASC 3981, 20,543,762 bytes) | registry | 9 tables staged from the zip | 397,136 | balances |
| `au_wa_wabmines_db` (DASC 4011, 10,605,252 bytes) | registry | 1 table | 192,523 | balances |
| `au_nt_modat_db` (14,570,304 bytes) | registry | 69 tables (Access, 2010 format) | 172,341 staged of 172,356 counted | **does not balance, see below** |
| `au_nt_strike_minocc` / `au_nt_strike_minesites` | registry | 1 / 1 each | 3,461 / 61 | balance |
| `au_nt_geoserver` (via D70's pinned certificate) | registry | 1 / 6 | 2,105 (`erl:MineralOccurrenceView`) | not staged (small, run if wanted) |
| `au_nat_operating_mines` / `au_nat_critical_minerals` (GA MapServers) | registry | 3 / 3 and 4 / 4 | 538 and 538 | balance |
| `au_nat_earthresource` (landed locally in this session too) | registry | 20 / 20 | 301,701 | balances (see note 6) |
| `au_qld_gsq_reports` (CKAN: 107,679 reports and 10,958 map collections) | documents | 2 / 2 | 118,637 landed; **not staged** | see note 5 |
| `au_nt_gemis_mex` (DSpace item search, snapshot) | documents | 1 / 1 | see "GEMIS" below | see below |

Totals staged here: 16 of 17 products balance at discovered, fetched, persisted and staged; 1,334,492 rows in total.

### GEMIS (not finished when this branch was reviewed)

The snapshot landing (`dspace_search`, `snapshot_lag_hours: 2`) of the Minerals Exploration Reports collection (handle 1/3,
about 30,950 items, 100 a page) was still running when the lead reviewed the branch; the manifest in this branch (`au_nt_gemis_mex`) records the earlier failed attempt
(status `failed`, no tables landed, 30,955 items discovered), so the matrix does not count it as landed. Two earlier landings without a snapshot failed the count check, with nothing
written, because the live collection grew from 30,943 to 30,955 to 30,992 items during the fetch. Item metadata only (no
bitstream). Licence: `unconfirmed`, `redistribute: false` (the items carry no rights field), so the index rows stay private
until the NTGS position is read or asked (D55). Access step 1. The follow-up lands it in the evidence workflow.

### Declared, discovered with counts, not landed (no run asked for, or context)

| Product | Why not landed |
|---|---|
| `au_vic_gsv_mining` (22 of 511 WFS types, via an `include:` list) | Victoria was not in the landing list. Registry types discovered and ready: `minsite` 18,794, `shaft` 29,246, `former_mining_features_crown` 258,524, `minhst` 2,632, `mineral` 237, `mineralp` 620. Context excluded with reasons: tenements (`min` 116, `minten` 23,481, `gratmin` 11,039) and 13 coal-geology types. Discovery at step 1 took 40 s. |
| `au_nsw_gs`, `au_nsw_public_gs` | Landed by the evidence workflow on the owner's runner (Hub). Exclusions checked against the family rules and kept: boreholes, tenements, drilling, geochemistry, geophysics, titles and admin layers are `context`; the three `mineral-occurrence_*` tables are registry and landed. |
| context tables of every product above | Excluded with the SPEC-INGEST 4.1 reason and listed with counts (for example WA tenements 423,167 dead and 30,610 current, WA drillholes 3,475,761, Tasmania samples 802,081 and landslide planning 4.7 and 4.5 million, NSW geochemistry). |
| `au_nt_geoserver` `er:MiningFeatureOccurrence` | Excluded after testing (below), not skipped on a guess. The same layer is landed as `au_nt_strike_minesites`. |

### Not declared

| Publisher or data | Why |
|---|---|
| ACT | No product of its own: its occurrences are the ACT rows of the Geoscience Australia earth-resource service (`au_act_minocc` source). |
| NSW mine rehabilitation data | Not searched for in this session (time); no service found or declared. |
| NSW DIGS reports | Not enumerable on the day (SPEC-INGEST 10). |
| Victoria GSV reports (160,932) | The search page's API carries an embedded credential, which is not used (rule: no credentials from a site's code). |
| South Australia SARIG report index | Not found; the catalogue refused a plain request and a browser on the survey day. Not retried here. |
| Queensland abandoned-mine remediation projects (CSV, 25 rows), SARIG MINDEP detail pages, GSV reference titles | Small or per-page; kept in `docs/completeness-known.yaml` as known-not-ingested. |
| Tasmania other MRT services (Boreholes_and_Traces, Samples_and_Observations, Tenements_Land_Management and more), other NT GEMIS collections, other GA eCat products | Context or outside mine and report-index scope; not declared. |
| Geoscience Australia operating-mines spreadsheet | The eCat records offer a spreadsheet only for 2019 (a cloudfront link, not a stable address). The publisher's MapServers are the stable distribution and are declared instead. |

## Findings

1. **mdbtools reads the NT 2010-format `.accdb`** (ACE12). `mdb-tables`, `mdb-schema` and `mdb-export` work; 69 tables staged. No Java needed.
2. **NT MODAT ledger does not balance in 4 tables.** `mdb-count` and `mdb-export` disagree with each other in the same file: `Tbl_Data_Resource` counts 986, exports 972; `Tbl_Host_Rock` 5,395 / 5,391; `Tbl_Other_Report_Reference` 6,070 / 6,071; `Tbl_Resource_Commodity` 925 / 927. Our CSV parse equals `mdb-export` exactly (no multi-line rows), so the header count mdbtools reports is not reliable for ACE12 tables (it is higher for two and lower for two). No second reader was installed here to say which is right (the package's Excel holds only the occurrence sheet). The stage extractor (`src/ama/stage/extract.py`, L3b's file, not touched) uses `mdb-count` as the "fetched" figure; it should take the exported row count as truth and record the disagreement as a note, or the ledger will stay red for this product.
3. **`er:MiningFeatureOccurrence` on `geology.data.nt.gov.au` is broken on the server side** (tested, not assumed). GML 3.2 and GeoJSON with `count=2`, with and without `srsName`, and `resultType=hits` all end after 60 to 80 s in HTTP 400 with the server's own exception `Error applying mapping with targetAttribute er:specification` (a broken app-schema mapping). `propertyName` restriction is refused for every other property of the type (`name`, `description`, `location`, `observationMethod`, `positionalAccuracy`, `mineName`, `status`, `id`, `specification`: "not available"). DescribeFeatureType and the other layers of the same server answer normally. The catalogue excludes it with this record and says retry when the server is fixed; the same layer ("Mines of the Northern Territory") is landed as `au_nt_strike_minesites`.
4. **A live collection moves during a long fetch.** The GEMIS minerals collection went from 30,943 to 30,955 to 30,992 items within three hours, so a 45-minute read could never equal the count taken at its start (two landings failed the count check, correctly, with nothing written). The `dspace_search` mode now takes a snapshot: `snapshot_lag_hours` sets a cut-off date, and the count and every page use the same `dc.date.accessioned_dt:[* TO cut]` filter (tested offline; checked live: the filter returns exactly 30,943 for the day's date).
5. **The GSQ report index is large**: about 16 KB a record, 1.7 GB downloaded (120 pages of 1,000, about 10 s each); stored compressed it is far under 300 MB. It was landed (118,637 records, equal to the portal's count) but not staged, to keep the tranche short. The portal's license facet gives `cc-by` for all 107,679 reports.
6. **`au_nat_earthresource`**: the Hub's manifest from main replaced my local one in the merge. My local stage run used my local objects; the stage manifest in git (`data/manifests/stage/au_nat_earthresource.json`) was written from them. If the Hub's objects differ in hash, re-stage from the Hub copy before relying on it.

## What changed outside the catalogue (each small, each tested)

- `src/ama/acquire/adapters/package.py`: `ckan_search` and `dspace_search` modes (paged, id order, a repeated id fails the table; DSpace snapshot cut-off); `wfs_service.py` and `arcgis_service.py`: an `include:` list that limits discovery; `catalog.py`: validation of `searches:`.
- `src/ama/sync.py`: `store: local|hub` in the manifest (`hub` only when `GITHUB_ACTIONS` is true); `--discover-only` now records what the publisher lists (status `discovered`); a search product is skipped by the count-and-date rule like a service; **the lead's fix**: a fresh manifest skips a table only if every object it names exists in the store in use.
- `src/ama/stage/relate.py`: **the lead's fix**: the relationship pass works over what is staged here and records the others in `not_staged_here`.
- `src/ama/completeness.py`: reads the current manifest shape (it showed `None` upstream rows before), shows `store: local` tables as `partial (landed in a session; not yet in the evidence store)`, lists discovered-but-not-landed tables.
- Tests: `tests/test_acquire_catalogue.py` (new, 12), additions to `test_acquire_sync.py`, `test_stage_relate.py`, `acquire_server.py`; edited for the new behaviour: `test_acquire_catalog.py` (families other than registry exist), `test_acquire_sync.py` (discover-only records the discovery), `test_ingest_contract.py` (a `discovered` manifest holds no tables), `test_completeness.py` (hand-written rows 82 to 68: 14 rows moved from hand-written to generated because manifests now cover them). `tests/test_data_contract.py` was not touched.
- `docs/DELEGATION.md` (the L4a brief and the layers table), `docs/COSTS.md` (upstream hosts and measured volumes), `docs/SOURCE-COMPLETENESS.md` (regenerated).

## Choices made (tell me if any should change)

1. A product has one family, so a service with two families is declared twice (registry product listing the document tables as excluded "landed by <product>", plus a documents product): WA (`au_wa_slip_mining`, `au_wa_wamex_index`) and Tasmania (`au_tas_mrt_ogc` with the two map-index products).
2. SARIG filtered views (all_* subsets, commodity layers, contained resource and reserve) are landed, not excluded: all are tiny, and the note says they are views of `all_mines_and_mineral_deposits`.
3. Geoscience Australia operating mines and critical minerals use the publisher's MapServers, not a spreadsheet or a zip (stable address, current data).
4. WA historical exploration layers (35 to 37, about 430,000 rows, carry WAMEX report numbers) are `context` for now; they are the linking layer for the report index and should be landed when a view needs them.
5. Licences: copied from `catalog/sources/au.yaml` where a source exists; new statements read from the publishers (GSQ CKAN `cc-by` per record, confirmed; WA WAMEX catalogue `cc-by`, confirmed; GA MapServer copyright text, confirmed; NT geoserver, inferred; Tasmania, inferred (as in the source); NT GEMIS reports `unconfirmed`, `redistribute: false`: no rights field on the items).
6. `ama.sync` is run one product at a time in three lanes by host group (one request at a time per host), 0.5 s pause, 1 to 2 s for the larger indexes.
7. A relation pass across 19 products took about 90 minutes in `ama.stage` (the pair tests dominate: MAX_PAIRS); the cost of staging all of Australia at once is mostly there.

## For the follow-up session

Land Victoria (6 registry types); stage the QLD report index and the GEMIS index; decide the MODAT count rule (finding 2); rerun `ama.sync` in the workflow so the Hub holds these objects and the matrix says `done`; look for NSW rehabilitation data; the SARIG and DIGS report indexes (access ladder from step 3); consider landing the WA historical exploration layers.
