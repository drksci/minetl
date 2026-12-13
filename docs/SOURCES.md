# Source catalogue

Checked on 2026-12-13 by fetching each endpoint from a cloud container. "Verified"
means the request returned data and the counts below were observed. Licences are quoted
from the publisher's own statement where one was found; anything inferred says so.
No source below forbids redistribution; two are not yet usable (TAS, and NT's WFS).

Every source here is CC BY 4.0, which permits redistribution with attribution. The
attribution text goes in `catalog/sources.yaml` and must be shown in the site.

## Site-level sources (v1 scope)

| Priority | Source id | Endpoint (kind) | Rows observed | Native id · name · status field | Legacy-ish status values (count) | Licence evidence | State |
|---|---|---|---|---|---|---|---|
| 10 | `au_sa_mindep` | `https://services.sarig.sa.gov.au/vector/mines_and_mineral_deposits/wfs`, type `mines_and_mineral_deposits:all_mines_and_mineral_deposits` (wfs) | 8,865 | `mineral_deposit_no` · `deposit_name` · `status_type_value` | Abandoned 3,770; Rehabilitated 611; Ceased 129 | **Inferred.** WFS capabilities say fees none, access constraints none; sibling SARIG datasets on data.sa.gov.au are CC BY 4.0. No catalogue record for this exact layer was found. | **Built** |
| 20 | `au_qld_minocc` | `https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/MiningResources/MapServer/12` (arcgis) | 21,380 | `site_no` · `occur_name` · `mine_status` | ABANDONED MINE 15,317 | CC BY 4.0 on data.qld.gov.au record `queensland-coal-petroleum-mineral-occurrence-series`; layer copyright "© State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026" | **Built** |
| 30 | `au_nt_modat` | `https://geoscience.nt.gov.au/contents/prod/Downloads/Mineral_Deposits/MINERALOCCURRENCES_csv.zip` (csv_zip, 150 KB) | 3,461 | `MODAT_ID` · `NAME` · `STATUS` | Historical workings 593; Ceased mine 341 | CC BY 4.0 International stated on the NTLIS metadata page, attribution to "Northern Territory of Australia (Northern Territory Geological Survey)" | **Built.** MGA94 eastings/northings need conversion. Sends ETag and Last-Modified. |
| 40 | `au_nsw_mineview` | `https://gs.geoscience.nsw.gov.au/geoserver/ows`, type `erl:MineView` (wfs) | 13,811 | `identifier` (URI) · `name` · `status` | closed 6,028 | WFS capabilities: "CC-BY-4.0 International Attribution" | Planned. Commodity is only on `erl:MineralOccurrenceView` (30,710 rows). Fetched, mapped and built on branch `claude/t2-nsw-nat-held`, not in this branch: 157 rows have no geometry (1.14%) and 22.6% have no status, which fail `test_silver_quality`. |
| 50 | `au_wa_minedex` | `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer/0` (arcgis) | 48,589 | `site_code` · `site_title` · `site_stage` | Shut 20,248 | CC BY 4.0 (data.wa.gov.au `minedex-dmirs-001`; licence PDF in the bulk zip); "© State of Western Australia (Department of Mines, Petroleum and Exploration) 2026" | **Built.** Holds every MINEDEX site (infrastructure, drillholes, prospects), not only mines; all are ingested. |
| 60 | `au_vic_minsite` | `https://opendata.maps.vic.gov.au/geoserver/wfs`, type `open-data-platform:minsite` (wfs, 5,000 per page) | 18,794 | `siteid` · `mine_name` · **none** | n/a | CC BY 4.0 International (data.vic.gov.au `mines-and-mineral-occurrence-sites`) | **Built**, with a gap: no status field, so these rows cannot enter gold on their own (`status_available: false`). |
| 90 | `au_ga_mineview` | `https://services.ga.gov.au/gis/earthresource/ows`, type `erl:MineView` (wfs) | 2,553 | `identifier` (URI) · `name` · `status` | historic mine 1,283; closed 125 | WFS capabilities: "Copyright Commonwealth of Australia (Geoscience Australia) 2022 ... Creative Commons Attribution 4.0 International Licence" | Planned. National; overlaps the states, so it is the main test of cross-source resolution. Fetched, mapped and built on branch `claude/t2-nsw-nat-held`, not in this branch: 91 of 2,553 rows (3.6%) are overseas projects outside the Australian bbox, which fails `test_silver_quality`. |

State sources rank above the federal compilation because the states are the custodians.

### Added in A1.2 (2026-12-13)

| Priority | Source id | Endpoint (kind) | Rows | Notes |
|---|---|---|---|---|
| 100 | `au_tas_minocc` | `https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Mineral_Occurrences/MapServer/0` (arcgis) | 8,301 (8,298 ids) | Licence NOT confirmed (`inferred`): service metadata gives only "Mineral Resources Tasmania"; data.gov.au says "notspecified"; the MRT site answers a bot challenge. The licence gate keeps it private until the owner confirms. 3,439 rows are named "Unnamed" and are left null. |
| 110 | `au_nat_deposits` | GA earthresource WFS `ama:MineralDeposits` (wfs) | 4,324 | OZMIN deposits with operating status. CC BY 4.0, service-wide statement read. |
| 120 | `au_nat_occurrences` | GA earthresource WFS `erl:MineralOccurrenceView` (wfs) | 17,399 | Occurrence type only, no status. 600 rows lie outside Australia. |
| 140 | `au_act_minocc` | GA earthresource WFS `ama:MineralOccurrences`, `cql_filter=STATE='ACT'` (wfs) | 76 | The only ACT mine-site data found: ACT has no state layer. 31 quarries, 10 alluvial/placer. |

Evaluated and not added in A1.2: `er:Mine` (the same mines as `erl:MineView`, 2,018 against 2,553
rows); `ama:MajorResourceProjects` (219 mostly proposed projects, not mines or occurrences);
`ama:CriticalMineralResourcesAndMines` (277 commodity totals with no geometry);
`ama:MineralOccurrences` beyond ACT (193,651 rows copied from the state layers);
`ama:MineWaste` (1,509 waste deposits, a different entity); VIC `minhst` (mining licence
polygons, a tenement layer), `mineral` (237 polygons; the fetcher reads points only) and
`former_mining_features_crown` (258,524 polygons, features for A1.3). VIC `mineralp` (620 points, CC BY 4.0 confirmed on the publisher's catalogue record
`mineral-points-1-1000000`) is built as `au_vic_mineralp`, priority 150, `attach_only` (SPEC section 7,
D73): 258 rows join existing sites, 362 are new sites, no existing id retired or moved.

## Later layers (not v1)

| Dataset | Endpoint | Rows | Why later |
|---|---|---|---|
| QLD Abandoned Mines, mine openings | `.../GeoscientificInformation/AbandonedMines/MapServer/45` | 10,439 | Features (openings), not sites. Has `rem_status` and a `minocc_id` cross-reference to QLD MINOCC. **In progress (A1.3):** licence confirmed (CC BY 4.0, in the service's own metadata at `.../MapServer/info/metadata`), but the server returns HTTP 400 for any request that returns geometry for objectid about 1210 to 9600, so only about 2,000 rows have a position. Entry and mapping are in `catalog/pending/`. |
| WA WABMINES abandoned mine features | `https://dasc.dmirs.wa.gov.au/download/File/4011` (10.6 MB zip) | 192,523 | Features (shafts, pits, dumps) keyed to `SITE_CODE`. CC BY 4.0. **Built (A1.3)** as `au_wa_wabmines`. |
| VIC shafts | `open-data-platform:shaft` on the VIC WFS | 29,246 | Features. CC BY 4.0. **Built (A1.3)** as `au_vic_shafts`. `former_mining_features_crown` (258,524 polygons) is not built: section 9 covers points only. |
| GA Atlas of Australian Mine Waste | `ama:MineWaste` on the GA WFS | 1,509 | Waste deposits, a different entity. CC BY 4.0. |
| NSW mineral occurrences | `erl:MineralOccurrenceView` on the NSW WFS | 30,710 | Needed to add commodities to NSW mines. |

## Not usable today

- **TAS, `www.mrt.tas.gov.au`**: in progress. It answers a bot challenge (403) from a runner
  too, and is not circumvented. Tasmania itself is ingested from the stategrowth ArcGIS service
  (`au_tas_minocc`); its licence still needs the owner's confirmation.
- **NT WFS** (`geology.data.nt.gov.au`): reachable with a pinned intermediate (decision D70,
  step 1). The server sends only its own certificate and omits its issuing intermediate
  (DigiCert G5 TLS RSA4096 SHA384 2021 CA1). That intermediate, taken from the leaf's AIA URL,
  is committed in `catalog/certs/` and trusted for that one host only; verification stays on
  and the chain still ends at a system root (checked from a runner: `openssl verify` OK; reach
  test 200). Its layers add no sites: `erl:MineralOccurrenceView` has 2,105 rows and 2,098 of
  its 2,101 distinct names are already in `au_nt_modat`; `er:MiningFeatureOccurrence` answers
  400 to a GeoJSON request.
- **NSW Legacy Mines Program** (derelict mines): no public layer found.

## Counts, for orientation only

Summing the legacy-ish values above gives roughly 49,000 sites before deduplication
and before Victoria (which has no status). This is arithmetic on observed counts, not
an estimate of how many abandoned mines exist. Published figures (about 50,000 in Unger
et al. 2012; 80,000 or more inactive sites in Werner et al. 2020, Minerals 10(9):745)
were recalled from the literature and have not been checked against the papers.

## Other layers and jurisdictions noted, not yet verified in this session

| Item | What is known | State |
|---|---|---|
| SA tenements | WFS `https://services.sarig.sa.gov.au/vector/mineral_tenements/wfs` (used by Quinten); data.sa.gov.au lists mineral tenements as Creative Commons Attribution | endpoint from Quinten's code, not re-fetched here |
| WA tenements | ArcGIS `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer` layer 3 (used by Quinten) | not re-fetched here; licence not read |
| Australian Capital Territory | no ACT state layer found; 76 ACT rows in GA's national compilation are ingested as `au_act_minocc` | done in A1.2 |
| GA mineral occurrences compilation (`ama:MineralOccurrences`, 193,651 rows) | a national compilation of the state datasets | left out of v1 to avoid ingesting the states twice; revisit for states with no direct source |
| Access layers (fossicking areas, parks, heritage registers) | needed by SPEC-PROSPECTING | not researched; task P4 |
| Elevation, hydrology, imagery | see SPEC-ANALYSIS.md | verified there |
