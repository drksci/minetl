# Source completeness

What is ingested and what is not, per publisher table and per data layer. The rule is D81: land the
publisher's full product, stage it without loss, then map ([SPEC-INGEST.md](SPEC-INGEST.md)).

Cells say `done`, `partial (what is missing)` or `not started`. Nothing is "blocked" without the
owner's approval (D65). This file is written by hand until milestone M2 of SPEC-INGEST, when
`python -m ama.completeness` generates it and CI fails on a stale copy. It is updated in every pull
request that changes a cell.

**Counts confirmed on 2026-12-13:** Geoscience Australia's compiled occurrence layer has 193,651 rows (76 ingested); the
New South Wales base occurrence table has 30,898 rows and 52 columns (a 13,811-row view is ingested); the Queensland
database has 19 tables.

**State on 2026-12-13, before any SPEC-INGEST work:** no source is complete. All 15 ingested tables
are one table of a larger product, held as points with the rows in a local cache and Parquet in git.
The lists of tables not ingested are known to be incomplete themselves: they come from an attribute
survey (`attributes-proposed/related.yaml`) and from listing two Queensland services today. The full
list per publisher is produced by adapter discovery in M2 and M4.

## Ingested today (15 tables)

Upstream rows and columns are from `data/manifests/` (fetched 2026-12-13).

| Publisher | Table | Upstream rows | Columns | Raw landed | Staged | Mapped | Harmonised | In gold | Explorer and site pages | Text fields tagged | Tests | Notes |
|---|---|---:|---:|---|---|---|---|---|---|---|---|---|
| Geological Survey of South Australia | `au_sa_mindep` | 8,841 | 45 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type of the service; 17 resource and reserve types and the mining projects service not fetched |
| Queensland Department of Natural Resources and Mines | `au_qld_minocc` | 21,380 | 30 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | layer 12 of 21; the MINOCC database zip not fetched |
| Northern Territory Geological Survey | `au_nt_modat` | 3,461 | 39 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one CSV; Modat.accdb (production, resources, citations, workings) not fetched |
| Department of Energy | `au_wa_minedex` | 48,589 | 19 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one map layer; the nine-table MINEDEX extract not fetched |
| Department of Energy | `au_vic_minsite` | 18,794 | 59 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type; sibling types not surveyed in full |
| Geological Survey of NSW | `au_nsw_mineview` | 13,811 | 9 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type; deposit class (30,898 rows) and commodity view not fetched |
| Geoscience Australia | `au_nat_mineview` | 2,553 | 14 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type of the EarthResource service |
| Mineral Resources Tasmania | `au_tas_minocc` | 8,301 | 39 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one layer; commodity resource view and document index not fetched |
| Geoscience Australia | `au_nat_deposits` | 4,324 | 19 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type; reserves, sizes, mining activity, temporal controls not fetched |
| Geoscience Australia | `au_nat_occurrences` | 17,399 | 21 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type |
| Geoscience Australia | `au_act_minocc` | 76 | 12 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | a filter on one national WFS type |
| Department of Energy | `au_vic_mineralp` | 620 | 23 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (status, kind, commodities; depth for two states; other attributes per SPEC-ATTRIBUTES) | done | done | not started | partial (row count against the service; data contract) | one WFS type |
| Department of Mines | `au_wa_wabmines` | 192,523 | 52 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (feature vocabulary only) | done | partial (aggregates on site pages) | not started | partial (row count against the service; data contract) | one CSV of the package; other package members not listed |
| Department of Energy | `au_vic_shafts` | 29,246 | 20 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (feature vocabulary only) | done | partial (aggregates on site pages) | not started | partial (row count against the service; data contract) | one WFS type; former mining features on Crown land (258,524) not fetched |
| Department of Natural Resources and Mines | `au_qld_mineopenings` | 10,439 | 8 | partial (rows in a local cache only: not pinned, not on the Hub; points only) | partial (bronze Parquet in git; all fetched columns kept) | partial (mapping covers some columns; no per-column disposition) | partial (feature vocabulary only) | done | partial (aggregates on site pages) | not started | partial (row count against the service; data contract) | layer 45, one of 15; geometry missing for 8,345 rows (server fault) |

## Queensland services: layers not ingested (counted 2026-12-13 from the service)

| Publisher | Table | Upstream rows | Columns | Raw landed | Staged | Mapped | Harmonised | In gold | Explorer and site pages | Text fields tagged | Tests | Notes |
|---|---|---:|---:|---|---|---|---|---|---|---|---|---|
| Queensland | MiningResources/2: Coal mine | 61 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/101: Coal mine, care and maintenance | 24 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/102: Historical coal workings | 33 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/103: Advanced coal project | 16 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/104: Coal project | 221 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/105: Coal occurrence | 52 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/6: KRA transport route | 166 | 5 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/7: KRA haulage corridor | 2 | 5 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/8: KRA transport route separation area | 166 | 6 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/9: KRA resource/processing area | 173 | 8 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/10: KRA separation area | 171 | 6 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/14: Operating mine (subset of 12) | 747 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/15: Care and maintenance (subset of 12) | 105 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/16: Historical workings (subset of 12) | 15,317 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/17: Mineral occurrence (subset of 12) | 5,209 | 31 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/19: Petroleum resource site | 456 | 24 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | MiningResources/202 to 205: KRA proposed layers (4) | 0 | 5 to 8 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/14: Program sites | 99 | 7 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/25: Urban remediation areas | 2 | 4 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/44: Mine openings vent (survey) | 1,028 | 4 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/60: Mine openings remediation (survey) | 337 | 4 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/65: Pit (point) | 166 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/70: Mineral material (point) | 113 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/75: Shallow working (point) | 1,714 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/85: Pit | 118 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/90: Tailings | 110 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/95: Mineral material | 424 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/105: Shallow workings area | 407 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/110: Mine openings area | 38 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/62: Underground workings outline | 275 | 9 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland | AbandonedMines/63: Underground workings | 8,345 | 6 | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geological Survey of Queensland | MINOCC database: `Location` | 21,290 | 22 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Workings` | 21,251 | 28 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `OreObs` | 76,293 | 12 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Biblio` | 62,045 | 6 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Text` | 51,978 | 4 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `OrebodyObs` | 39,064 | 11 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Company reports` | 29,956 | 3 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Explorer` | 21,371 | 12 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Host_Rock` | 21,290 | 10 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Oremin_Age` | 20,725 | 14 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Gen_Model` | 17,811 | 11 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Det_Model` | 15,718 | 11 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `OrebodyOrient` | 11,557 | 11 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `MineHist` | 8,916 | 14 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Production` | 7,408 | 13 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Tenure` | 3,926 | 6 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Total_Ores_Prod` | 3,753 | 26 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Resources` | 1,467 | 14 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |
| Geological Survey of Queensland | MINOCC database: `Total_Alluvial_Prod` | 219 | 16 | partial (downloaded once in a session on 2026-12-13 through a headless browser, sha256 6ad8fef2…fe43, 44,594,759 bytes; not yet in an evidence store) | not started | not started | not started | not started | not started | not started | not started | April 2017 snapshot (`MINOCC 2017.mdb`) |

## Other publishers: tables known and not ingested

From the survey of 2026-12-13; row counts as surveyed then, columns not counted.

| Publisher | Table | Upstream rows | Columns | Raw landed | Staged | Mapped | Harmonised | In gold | Explorer and site pages | Text fields tagged | Tests | Notes |
|---|---|---:|---:|---|---|---|---|---|---|---|---|---|
| Geological Survey of NSW | Mineral occurrence deposit class (MetIndEx derivative) | 30,898 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geological Survey of NSW | erl:CommodityResourceView | 33,846 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Queensland (DNRMMRRD) | Abandoned mine remediation projects (CSV) | 25 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| DEMIRS (WA) | MINEDEX relational extract (CSV zip, nine tables) | 74,644 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geoscience Australia | ama:ReservesAndResources | 19,849 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geoscience Australia | ama:MineralDepositsSizes | 3,994 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geoscience Australia | er:MiningActivity | 520 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geoscience Australia | ama:MineralDepositTemporalControls | 989 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geological Survey of South Australia | Contained resource (10 layers) and contained reserve (7 non-empty layers) | 355 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Department for Energy and Mining (SA) | South Australia mining projects (major mines, major quarries, developing projects) | 110 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Geological Survey of South Australia | MINDEP deposit detail page | not known | not counted | not started | not started | not started | not started | not started | not started | not started | not started | in progress |
| DEECA / Geological Survey of Victoria | Former mining features on Crown land (FMQF) | 258,524 | not counted | not started | not started | not started | not started | not started | not started | not started | not started | reachable; polygons (A1.3 open item 2) |
| DEECA / Geological Survey of Victoria | GSV reference titles for MINSITE ref_ids | not known | not counted | not started | not started | not started | not started | not started | not started | not started | not started | in progress |
| Mineral Resources Tasmania | ERL_COMMODITYRESOURCEVIEW (MRT_AGSON layer 1) | 9,997 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Mineral Resources Tasmania | DocumentIndex (Map_Indexes layer 22) | 12,959 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Mineral Resources Tasmania | Historic Mining Leases (Tenements_Land_Management layer 6) | 8,137 | not counted | not started | not started | not started | not started | not started | not started | not started | not started |  |
| Northern Territory Geological Survey | MODAT full database (DIP003-MODAT.zip, Modat.accdb) | 6,071 | not counted | not started | not started | not started | not started | not started | not started | not started | not started | reachable; needs an Access reader (mdbtools or a pure-Python reader), a dependency decision for the lead |

## Not yet listed

Products whose tables have not been enumerated at all: the remaining feature types of each WFS
service we read one type from (South Australia, Victoria, New South Wales, Geoscience Australia), the
remaining layers of the Western Australian and Tasmanian map services, the other members of the
WABMINES and MINEDEX packages, and the ancillary sources in `SOURCES-REGISTRY.md`. Discovery in M2
and M4 lists them here.

## Evidence landed by `ama.sync` (generated)

From `data/manifests/products/`. Raw landed is rows in the evidence store; a table whose rows equal the publisher's count is complete as evidence.

<!-- evidence:begin (generated by ama.sync --completeness) -->
| Product | Table | Name | Publisher's rows | Raw landed | Access step | Geometry gaps | State |
|---|---|---|---:|---:|---:|---:|---|
| `au_qld_abandonedmines` | `105` | Shallow workings area | 407 | 407 | 1 |  | landed |
| `au_qld_abandonedmines` | `110` | Mine openings area | 38 | 38 | 1 |  | landed |
| `au_qld_abandonedmines` | `14` | Program sites | 99 | 99 | 1 |  | landed |
| `au_qld_abandonedmines` | `25` | Urban remediation areas | 2 | 2 | 1 |  | landed |
| `au_qld_abandonedmines` | `44` | Mine openings vent (survey) | 1,028 | 1,028 | 1 |  | landed |
| `au_qld_abandonedmines` | `45` | Mine openings | 10,439 | 10,439 | 1 | 8,345 | landed |
| `au_qld_abandonedmines` | `60` | Mine openings remediation (survey) | 337 | 337 | 1 |  | landed |
| `au_qld_abandonedmines` | `62` | Underground workings outline | 275 | 275 | 1 |  | landed |
| `au_qld_abandonedmines` | `63` | Underground Workings | 8,345 | 8,345 | 1 |  | landed |
| `au_qld_abandonedmines` | `65` | Pit (point) | 166 | 166 | 1 |  | landed |
| `au_qld_abandonedmines` | `70` | Mineral material (point) | 113 | 113 | 1 |  | landed |
| `au_qld_abandonedmines` | `75` | Shallow working (point)  | 1,714 | 1,714 | 1 |  | landed |
| `au_qld_abandonedmines` | `85` | Pit | 118 | 118 | 1 |  | landed |
| `au_qld_abandonedmines` | `90` | Tailings | 110 | 110 | 1 |  | landed |
| `au_qld_abandonedmines` | `95` | Mineral material | 424 | 424 | 1 |  | landed |
| `au_qld_miningresources` | `0` | Coal resource |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `10` | KRA separation area | 171 | 171 | 1 |  | landed |
| `au_qld_miningresources` | `101` | Coal mine [care and maintenance] | 24 | 24 | 1 |  | landed |
| `au_qld_miningresources` | `102` | Historical coal workings | 33 | 33 | 1 |  | landed |
| `au_qld_miningresources` | `103` | Advanced coal project | 16 | 16 | 1 |  | landed |
| `au_qld_miningresources` | `104` | Coal project | 221 | 221 | 1 |  | landed |
| `au_qld_miningresources` | `105` | Coal occurrence | 52 | 52 | 1 |  | landed |
| `au_qld_miningresources` | `11` | Mines and mineral resource - MINOCC |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `12` | Mines and mineral occurrence by status | 21,380 | 21,380 | 1 |  | landed |
| `au_qld_miningresources` | `13` | Mines and mineral occurrence by commodity |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `14` | Operating mine | 747 | 747 | 1 |  | landed |
| `au_qld_miningresources` | `15` | Care and maintenance | 105 | 105 | 1 |  | landed |
| `au_qld_miningresources` | `16` | Historical workings | 15,317 | 15,317 | 1 |  | landed |
| `au_qld_miningresources` | `17` | Mineral occurrence | 5,209 | 5,209 | 1 |  | landed |
| `au_qld_miningresources` | `18` | Petroleum resource |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `19` | Petroleum resource site | 456 | 456 | 1 |  | landed |
| `au_qld_miningresources` | `2` | Coal mine | 61 | 61 | 1 |  | landed |
| `au_qld_miningresources` | `201` | Proposed |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `202` | KRA transport route proposed | 0 | 0 | 1 |  | landed |
| `au_qld_miningresources` | `203` | KRA transport route separation area proposed | 0 | 0 | 1 |  | landed |
| `au_qld_miningresources` | `204` | KRA resource/processing area proposed | 0 | 0 | 1 |  | landed |
| `au_qld_miningresources` | `205` | KRA separation area proposed | 0 | 0 | 1 |  | landed |
| `au_qld_miningresources` | `35` | Approved |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `5` | Extractive resource - KRA |  |  |  |  | excluded: group layer: holds no rows of its own |
| `au_qld_miningresources` | `6` | KRA transport route | 166 | 166 | 1 |  | landed |
| `au_qld_miningresources` | `7` | KRA haulage corridor | 2 | 2 | 1 |  | landed |
| `au_qld_miningresources` | `8` | KRA transport route separation area | 166 | 166 | 1 |  | landed |
| `au_qld_miningresources` | `9` | KRA resource/processing area | 173 | 173 | 1 |  | landed |
| `au_qld_minocc_db` | `queensland-mineral-occurrence-data` | Queensland Mineral Occurrence Data.zip |  |  | 3 |  | landed |
<!-- evidence:end -->
