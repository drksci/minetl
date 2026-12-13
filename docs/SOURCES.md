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

## Later layers (not v1)

| Dataset | Endpoint | Rows | Why later |
|---|---|---|---|
| QLD Abandoned Mines, mine openings | `.../GeoscientificInformation/AbandonedMines/MapServer/45` | 10,439 | Features (openings), not sites. Has `rem_status` and a `minocc_id` cross-reference to QLD MINOCC. Licence statement for this service not located. |
| WA WABMINES abandoned mine features | `https://dasc.dmirs.wa.gov.au/download/File/4011` (10.6 MB zip) | 192,523 | Features (shafts, pits, dumps) keyed to `SITE_CODE`. CC BY 4.0. |
| VIC shafts | `open-data-platform:shaft` on the VIC WFS | 29,246 | Features. CC BY 4.0. |
| GA Atlas of Australian Mine Waste | `ama:MineWaste` on the GA WFS | 1,509 | Waste deposits, a different entity. CC BY 4.0. |
| NSW mineral occurrences | `erl:MineralOccurrenceView` on the NSW WFS | 30,710 | Needed to add commodities to NSW mines. |

## Not usable today

- **TAS (Mineral Resources Tasmania).** `www.mrt.tas.gov.au` answers automated requests
  with a Cloudflare challenge (HTTP 403); the data.gov.au record lists the licence as
  "not specified". Needs the owner to confirm licence and a download route.
- **NT WFS** (`geology.data.nt.gov.au`): TLS chain could not be verified from the
  container. Not bypassed. The NT CSV zip above works instead.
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
| Australian Capital Territory | no mine-site dataset was looked for | not researched |
| GA mineral occurrences compilation (`ama:MineralOccurrences`, 193,651 rows) | a national compilation of the state datasets | left out of v1 to avoid ingesting the states twice; revisit for states with no direct source |
| Access layers (fossicking areas, parks, heritage registers) | needed by SPEC-PROSPECTING | not researched; task P4 |
| Elevation, hydrology, imagery | see SPEC-ANALYSIS.md | verified there |
