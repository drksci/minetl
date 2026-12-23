# Source health

Snapshot of 2026-12-22, from `home-imac-01` (an Australian network). It is a record of that day, not a live status.

The probe that made it (`minetl probe`) is not on main: the existing pipeline is frozen (D172). Its code and tests are on
branch `sources-probe-sweep`, to be reused by the rebuild's `add`.

The raw results (one row a source with the error text, HTTP status, latency, change signal, count, licence and
redistribute flag) are kept on `home-imac-01` in `/Users/blake/minetl-archive/source-health-2026-12-23/`, final run
`2026-12-22t174500z-all.parquet` and `.csv`. They are not published.

## What a status means

| Status | Means |
|---|---|
| ok | the request was answered and, where a connector was used, parsed |
| unreadable | the server answered, but the connector cannot read what the entry points at (a portal page under `kind: arcgis`, a templated URL, a 400 or 405) |
| refused | 401, 403, a bot challenge or a token demand. Not worked around: these go to the D83 ladder |
| down | DNS, certificate, connection, 404, 5xx or a redirect loop |
| timeout | no answer in 30 s |

`method` is `connector` when the entry's connector `probe()` ran and `url` when the sweep made one plain GET: the kind
has no connector (`html`, `other`, `api`, `cog`, `zip`, `csv`, `wms`, `ogc_api`), or the connector makes no request to
probe (`file` on a cadence, `cog_grid`). **An `ok` by `url` shows that an address answers, not that the data can be
extracted.** `down` and `timeout` were asked a second time, 120 s later.

## Read with care

- One vantage point and one moment. SARIG and several Commonwealth and state web hosts moved between reset and timeout
  across runs on the same day.
- Certificates: with the iMac Python's default trust store (`/private/etc/ssl/cert.pem`) the first full run reported 52
  certificate failures; 35 of those hosts verify against the Mozilla bundle (`certifi`). This snapshot uses `certifi`.
  Verification was on throughout. Scheduled Jobs on another image may differ again.
- `change signal` is what a cheap look offered. ArcGIS ETags are ignored (they change on every request). An ETag on an
  HTML page says nothing about the data behind it.
- ArcGIS entries whose layers have no `lastEditDate` fall back to the record count.

## Counts

By catalogue:

| catalogue | sources | ok | unreadable | refused | down | timeout |
|---|---|---|---|---|---|---|
| enrich | 267 | 164 | 15 | 41 | 36 | 11 |
| sources | 322 | 219 | 14 | 28 | 42 | 19 |
| **all** | 589 | 383 | 29 | 69 | 78 | 30 |

By country:

| country | sources | ok | unreadable | refused | down | timeout |
|---|---|---|---|---|---|---|
| AR | 4 | 2 | 0 | 1 | 0 | 1 |
| AT | 5 | 3 | 1 | 0 | 1 | 0 |
| AU | 93 | 73 | 8 | 3 | 5 | 4 |
| BE | 7 | 6 | 0 | 0 | 0 | 1 |
| BG | 2 | 0 | 0 | 0 | 2 | 0 |
| BO | 2 | 0 | 0 | 0 | 2 | 0 |
| BR | 6 | 4 | 0 | 1 | 1 | 0 |
| BW | 1 | 0 | 0 | 0 | 1 | 0 |
| CA | 54 | 30 | 3 | 11 | 8 | 2 |
| CD | 1 | 0 | 0 | 0 | 1 | 0 |
| CH | 5 | 4 | 0 | 1 | 0 | 0 |
| CL | 7 | 4 | 0 | 0 | 3 | 0 |
| CN | 1 | 1 | 0 | 0 | 0 | 0 |
| CO | 4 | 2 | 0 | 0 | 0 | 2 |
| CZ | 14 | 8 | 1 | 2 | 1 | 2 |
| DE | 23 | 20 | 0 | 1 | 1 | 1 |
| DK | 4 | 4 | 0 | 0 | 0 | 0 |
| DO | 1 | 0 | 0 | 1 | 0 | 0 |
| EC | 1 | 0 | 0 | 0 | 1 | 0 |
| EE | 1 | 1 | 0 | 0 | 0 | 0 |
| ES | 7 | 4 | 1 | 1 | 0 | 1 |
| EU | 14 | 10 | 0 | 1 | 3 | 0 |
| FI | 6 | 5 | 1 | 0 | 0 | 0 |
| FJ | 1 | 0 | 0 | 0 | 0 | 1 |
| FR | 13 | 12 | 0 | 1 | 0 | 0 |
| GB | 26 | 16 | 1 | 7 | 2 | 0 |
| GH | 2 | 1 | 0 | 0 | 1 | 0 |
| GL | 1 | 0 | 0 | 1 | 0 | 0 |
| GR | 2 | 1 | 0 | 0 | 1 | 0 |
| GY | 1 | 1 | 0 | 0 | 0 | 0 |
| HU | 3 | 0 | 0 | 1 | 1 | 1 |
| ID | 2 | 1 | 1 | 0 | 0 | 0 |
| IE | 9 | 4 | 1 | 1 | 3 | 0 |
| IL | 1 | 0 | 0 | 0 | 1 | 0 |
| IN | 4 | 3 | 0 | 0 | 0 | 1 |
| IT | 4 | 2 | 0 | 0 | 1 | 1 |
| JM | 1 | 1 | 0 | 0 | 0 | 0 |
| JP | 4 | 3 | 1 | 0 | 0 | 0 |
| KE | 1 | 0 | 0 | 0 | 1 | 0 |
| KG | 1 | 0 | 0 | 1 | 0 | 0 |
| KR | 4 | 3 | 0 | 0 | 1 | 0 |
| KZ | 1 | 0 | 0 | 0 | 1 | 0 |
| LK | 1 | 1 | 0 | 0 | 0 | 0 |
| LT | 1 | 0 | 0 | 1 | 0 | 0 |
| LV | 2 | 2 | 0 | 0 | 0 | 0 |
| MA | 1 | 0 | 0 | 0 | 1 | 0 |
| ML | 1 | 0 | 0 | 0 | 1 | 0 |
| MN | 2 | 2 | 0 | 0 | 0 | 0 |
| MX | 5 | 3 | 0 | 1 | 1 | 0 |
| MY | 1 | 1 | 0 | 0 | 0 | 0 |
| MZ | 1 | 0 | 0 | 0 | 1 | 0 |
| NA | 1 | 0 | 0 | 0 | 1 | 0 |
| NG | 2 | 1 | 0 | 0 | 1 | 0 |
| NL | 5 | 4 | 0 | 0 | 1 | 0 |
| NO | 6 | 5 | 0 | 0 | 1 | 0 |
| NZ | 12 | 4 | 5 | 3 | 0 | 0 |
| PA | 1 | 1 | 0 | 0 | 0 | 0 |
| PE | 5 | 3 | 0 | 0 | 1 | 1 |
| PG | 1 | 1 | 0 | 0 | 0 | 0 |
| PH | 3 | 1 | 1 | 1 | 0 | 0 |
| PK | 1 | 1 | 0 | 0 | 0 | 0 |
| PL | 5 | 2 | 0 | 2 | 1 | 0 |
| PT | 6 | 2 | 0 | 1 | 1 | 2 |
| RO | 2 | 0 | 0 | 0 | 2 | 0 |
| RS | 2 | 2 | 0 | 0 | 0 | 0 |
| SA | 1 | 0 | 0 | 0 | 1 | 0 |
| SE | 6 | 4 | 0 | 0 | 2 | 0 |
| SK | 2 | 1 | 0 | 1 | 0 | 0 |
| TH | 1 | 1 | 0 | 0 | 0 | 0 |
| TR | 1 | 1 | 0 | 0 | 0 | 0 |
| TZ | 2 | 2 | 0 | 0 | 0 | 0 |
| UA | 2 | 2 | 0 | 0 | 0 | 0 |
| US | 93 | 57 | 2 | 19 | 9 | 6 |
| VE | 1 | 0 | 0 | 0 | 1 | 0 |
| VN | 1 | 0 | 0 | 0 | 1 | 0 |
| XX | 59 | 47 | 1 | 4 | 6 | 1 |
| ZA | 7 | 2 | 1 | 1 | 1 | 2 |
| ZM | 1 | 0 | 0 | 0 | 1 | 0 |
| ZW | 1 | 1 | 0 | 0 | 0 | 0 |
| **all** | 589 | 383 | 29 | 69 | 78 | 30 |

By kind:

| kind | sources | ok | unreadable | refused | down | timeout |
|---|---|---|---|---|---|---|
| api | 48 | 35 | 0 | 10 | 3 | 0 |
| arcgis | 71 | 36 | 25 | 2 | 7 | 1 |
| arcgis_image | 3 | 3 | 0 | 0 | 0 | 0 |
| ckan | 5 | 5 | 0 | 0 | 0 | 0 |
| cog | 27 | 23 | 0 | 0 | 3 | 1 |
| cog_grid | 1 | 1 | 0 | 0 | 0 | 0 |
| csv | 4 | 2 | 0 | 1 | 1 | 0 |
| csv_zip | 1 | 0 | 0 | 0 | 0 | 1 |
| file | 10 | 8 | 1 | 0 | 0 | 1 |
| html | 258 | 153 | 1 | 40 | 44 | 20 |
| ogc_api | 5 | 4 | 0 | 1 | 0 | 0 |
| other | 136 | 95 | 2 | 15 | 19 | 5 |
| wfs | 12 | 10 | 0 | 0 | 1 | 1 |
| wms | 1 | 1 | 0 | 0 | 0 | 0 |
| zip | 7 | 7 | 0 | 0 | 0 | 0 |
| **all** | 589 | 383 | 29 | 69 | 78 | 30 |

## Australia, every source

| id | catalogue | kind | method | status | error class | change signal | count | latency s | licence | redistribute |
|---|---|---|---|---|---|---|---|---|---|---|
| au_act_minocc | sources | wfs | connector | ok |  | none | 76 | 0.2 | CC-BY-4.0 | true |
| au_nat_deposits | sources | wfs | connector | ok |  | none | 4314 | 0.1 | CC-BY-4.0 | true |
| au_nat_geofabric_catchments | sources | arcgis | connector | ok |  | lastEditDate | 116 | 4.2 | CC-BY-4.0 | true |
| au_nat_geofabric_streams | sources | arcgis | connector | ok |  | lastEditDate | 3161 | 5.7 | CC-BY-4.0 | true |
| au_nat_lga | sources | arcgis | connector | ok |  | none | 566 | 0.2 | CC-BY-4.0 | true |
| au_nat_localities | sources | arcgis | connector | ok |  | none | 15353 | 0.2 | CC-BY-4.0 | true |
| au_nat_mineview | sources | wfs | connector | ok |  | none | 2565 | 0.4 | CC-BY-4.0 | true |
| au_nat_occurrences | sources | wfs | connector | ok |  | none | 17493 | 1.2 | CC-BY-4.0 | true |
| au_nat_osm | sources | file | connector | ok |  | ETag |  | 5.1 | ODbL-1.0 | true |
| au_nat_states | sources | arcgis | connector | ok |  | none | 10 | 0.3 | CC-BY-4.0 | true |
| au_nat_wikidata_places | sources | file | connector | timeout | timeout | none |  | 30.3 | CC0-1.0 | true |
| au_nsw_mineview | sources | wfs | connector | ok |  | none | 13811 | 0.6 | CC-BY-4.0 | true |
| au_nsw_minocc | sources | wfs | connector | ok |  | none | 30689 | 1.5 | CC-BY-4.0 | true |
| au_nt_modat | sources | file | connector | ok |  | ETag |  | 0.7 | CC-BY-4.0 | true |
| au_qld_abandonedmines | sources | arcgis | url | ok |  | none |  | 0.2 | CC-BY-4.0 | true |
| au_qld_aerial_latest | sources | arcgis_image | connector | ok |  | ETag |  | 0.2 | CC-BY-NC-4.0 | true |
| au_qld_am | sources | arcgis | url | ok |  | none |  | 0.2 | CC-BY-4.0 | true |
| au_qld_am_program | sources | arcgis | url | ok |  | none |  | 0.2 | CC-BY-4.0 | true |
| au_qld_am_ugo | sources | arcgis | url | ok |  | none |  | 0.2 | CC-BY-4.0 | true |
| au_qld_am_ugw | sources | arcgis | url | ok |  | none |  | 0.2 | CC-BY-4.0 | true |
| au_qld_coal | sources | arcgis | connector | ok |  | none | 407 | 2.2 | CC-BY-4.0 | true |
| au_qld_county_maps | sources | arcgis | connector | ok |  | none | 76 | 0.7 | CC-BY-4.0 | true |
| au_qld_data_portal_mines | sources | ckan | url | ok |  | none |  | 0.3 | CC-BY-4.0 (per dataset) | true |
| au_qld_dem_latest | sources | arcgis_image | connector | ok |  | ETag |  | 0.3 | CC-BY-NC-4.0 | true |
| au_qld_dem_timeseries | sources | arcgis_image | connector | ok |  | ETag |  | 0.2 | CC-BY-NC-4.0 | true |
| au_qld_drainage_basins | sources | arcgis | connector | ok |  | none | 79 | 0.5 | CC-BY-4.0 | true |
| au_qld_drainage_subbasins | sources | arcgis | connector | ok |  | none | 130 | 0.4 | CC-BY-4.0 | true |
| au_qld_fossicking_areas | sources | arcgis | connector | ok |  | none | 47 | 1.0 | CC-BY-4.0 | true |
| au_qld_gauges_closed | sources | arcgis | connector | ok |  | none | 826 | 0.4 | CC-BY-4.0 | true |
| au_qld_gauges_open | sources | arcgis | connector | ok |  | none | 401 | 0.3 | CC-BY-4.0 | true |
| au_qld_gsq_maps | sources | ckan | url | ok |  | none |  | 0.4 | CC-BY | true |
| au_qld_gsq_reports | sources | ckan | url | ok |  | none |  | 0.5 | CC-BY | true |
| au_qld_heritage_register | sources | file | connector | ok |  | none |  | 0.4 | CC-BY-4.0 | true |
| au_qld_lidar_project_extents | sources | arcgis | connector | ok |  | none | 633 | 0.5 | CC-BY-3.0 | true |
| au_qld_mineopenings | sources | arcgis | connector | ok |  | none | 10439 | 0.5 | CC-BY-4.0 | true |
| au_qld_mining_blocks_index | sources | arcgis | connector | ok |  | none | 17 | 0.3 | CC-BY-4.0 | true |
| au_qld_mining_districts | sources | arcgis | connector | ok |  | none | 10 | 0.4 | CC-BY-4.0 | true |
| au_qld_mining_regions | sources | arcgis | connector | ok |  | none | 3 | 0.3 | CC-BY-4.0 | true |
| au_qld_miningresources | sources | arcgis | connector | ok |  | none | 22512 | 5.1 | CC-BY-4.0 | true |
| au_qld_minocc | sources | arcgis | connector | ok |  | none | 21380 | 0.5 | CC-BY-4.0 | true |
| au_qld_minocc_db | sources | file | url | ok |  | ETag |  | 0.8 | CC-BY-4.0 | true |
| au_qld_parish_maps | sources | arcgis | connector | ok |  | none | 1342 | 0.4 | CC-BY-4.0 | true |
| au_qld_protected_areas | sources | arcgis | connector | ok |  | none | 1012 | 0.4 | CC-BY-4.0 | true |
| au_qld_qsa_catalogue | sources | ckan | url | ok |  | none |  | 0.2 | CC-BY-4.0 (per dataset) | true |
| au_qld_qsa_leases | sources | file | connector | ok |  | ETag |  | 0.4 | CC-BY-4.0 | true |
| au_qld_sheets_100k | sources | arcgis | connector | ok |  | none | 787 | 0.4 | CC-BY-4.0 | true |
| au_qld_sheets_250k | sources | arcgis | connector | ok |  | none | 123 | 0.4 | CC-BY-4.0 | true |
| au_qld_slq_accidents | sources | file | connector | ok |  | ETag |  | 0.4 | CC-BY-4.0 | true |
| au_qld_slq_catalogue | sources | ckan | url | ok |  | none |  | 0.2 | CC-BY-4.0 (per dataset) | true |
| au_qld_stream_order | sources | arcgis | connector | ok |  | none | 9317 | 3.8 | CC-BY-4.0 | true |
| au_qld_tenements | sources | arcgis | connector | ok |  | none | 5501 | 5.2 | CC-BY-4.0 | true |
| au_qld_wikidata_mines | sources | file | connector | ok |  | none |  | 10.3 | CC0-1.0 | true |
| au_sa_mindep | sources | wfs | connector | timeout | timeout | none |  | 30.1 | CC-BY-4.0 | true |
| au_tas_minocc | sources | arcgis | connector | ok |  | none | 8301 | 0.8 | CC-BY-3.0-AU | true |
| au_vic_former_mining | sources | wfs | connector | ok |  | none | 258524 | 0.2 | CC-BY-4.0 | true |
| au_vic_mineralp | sources | wfs | connector | ok |  | none | 620 | 0.1 | CC-BY-4.0 | true |
| au_vic_minsite | sources | wfs | connector | ok |  | none | 18794 | 0.2 | CC-BY-4.0 | true |
| au_vic_shafts | sources | wfs | connector | ok |  | none | 29246 | 0.2 | CC-BY-4.0 | true |
| au_wa_minedex | sources | arcgis | connector | ok |  | none | 48635 | 0.3 | CC-BY-4.0 | true |
| au_wa_wabmines | sources | file | connector | ok |  | ETag |  | 1.6 | CC-BY-4.0 | true |
| au_dcceew_heritage | enrich | html | url | timeout | timeout | none |  | 30.1 | unknown | unclear |
| au_digital_atlas | enrich | arcgis | connector | unreadable | not_json | none |  | 1.2 | CC-BY-4.0 (per dataset) | unclear |
| au_ga_dea_stac | enrich | api | url | ok |  | none |  | 0.2 | CC-BY-4.0 | true |
| au_ga_elvis | enrich | cog | url | ok |  | ETag |  | 0.1 | CC-BY-4.0 (per dataset) | true |
| au_ga_portal | enrich | html | url | ok |  | ETag |  | 0.1 | CC-BY-4.0 (typical) | unclear |
| au_ga_topo_map_index | enrich | arcgis | connector | unreadable | not_json | none |  | 0.4 | unknown | unclear |
| au_nla_catalogue | enrich | html | url | ok |  | ETag |  | 0.6 | Per item | unclear |
| au_nla_trove | enrich | html | url | ok |  | Last-Modified |  | 0.4 | Per item; newspaper text mostly public domain | unclear |
| au_nsw_digs | enrich | html | url | ok |  | ETag |  | 0.2 | unknown | unclear |
| au_nsw_heritage | enrich | html | url | timeout | timeout | none |  | 30.0 | unknown | unclear |
| au_nsw_spatial_portal | enrich | arcgis | connector | unreadable | not_json | none |  | 0.5 | unknown | unclear |
| au_nt_gemis | enrich | html | url | ok |  | ETag |  | 1.1 | unknown | unclear |
| au_qld_geol_map_index | enrich | arcgis | connector | unreadable | not_json | none |  | 0.4 | unknown | unclear |
| au_qld_heritage_register | enrich | html | url | ok |  | ETag |  | 0.5 | unknown | unclear |
| au_qld_historic_mining_fields | enrich | arcgis | connector | unreadable | not_json | none |  | 0.2 | unknown | unclear |
| au_qld_mining_districts | enrich | arcgis | connector | unreadable | not_json | none |  | 0.2 | unknown | unclear |
| au_qld_mining_fields | enrich | arcgis | connector | unreadable | not_json | none |  | 0.2 | unknown | unclear |
| au_qld_parish_maps | enrich | html | url | ok |  | ETag |  | 0.2 | unknown | unclear |
| au_qld_silo_monthly_rain | enrich | file | url | unreadable | templated_url | none |  | 0.0 | CC-BY-4.0 | true |
| au_qld_silo_stations | enrich | api | url | down | dns | none |  | 0.0 | CC-BY-4.0 | true |
| au_qld_spatial_catalogue | enrich | arcgis | connector | down | redirect_loop | none |  | 0.7 | unknown | unclear |
| au_sa_sarig | enrich | html | url | down | connection_reset | none |  | 0.5 | unknown | unclear |
| au_sa_state_records | enrich | html | url | ok |  | none |  | 0.2 | unknown | unclear |
| au_tas_list_open_data | enrich | arcgis | connector | down | http_404 | none |  | 0.2 | CC-BY-4.0 (typical) | unclear |
| au_tas_mrt | enrich | html | url | ok |  | none |  | 0.2 | unknown | unclear |
| au_vic_gsv | enrich | html | url | ok |  | ETag |  | 0.1 | unknown | unclear |
| au_vic_heritage_database | enrich | html | url | ok |  | none |  | 1.1 | unknown | unclear |
| au_vic_historical_imagery | enrich | html | url | refused | http_403 | none |  | 0.3 | unknown | unclear |
| au_vic_open_data | enrich | api | url | ok |  | none |  | 1.0 | CC-BY-4.0 (typical; per dataset) | unclear |
| au_vic_prov | enrich | html | url | refused | bot_challenge | none |  | 0.1 | unknown | unclear |
| au_wa_data_catalogue | enrich | api | url | ok |  | ETag |  | 0.6 | Per dataset (CC-BY typical) | unclear |
| au_wa_geodocs_wamex | enrich | html | url | refused | http_403 | none |  | 0.4 | unknown | unclear |
| au_wa_geoview | enrich | arcgis | connector | down | dns | none |  | 0.1 | unknown | unclear |

## Every source that is not ok

By error class:

| status | error class | sources |
|---|---|---|
| down | dns | 35 |
| down | tls_certificate | 17 |
| down | connection_reset | 9 |
| down | http_404 | 9 |
| down | connection_closed | 2 |
| down | http_503 | 2 |
| down | http_502 | 1 |
| down | http_504 | 1 |
| down | redirect_loop | 1 |
| down | tls | 1 |
| refused | http_403 | 57 |
| refused | bot_challenge | 11 |
| refused | http_401 | 1 |
| timeout | timeout | 30 |
| unreadable | not_json | 21 |
| unreadable | changed_shape | 4 |
| unreadable | http_400 | 2 |
| unreadable | http_405 | 1 |
| unreadable | templated_url | 1 |

| id | catalogue | country | kind | status | error class | host |
|---|---|---|---|---|---|---|
| ca_bc_aris | enrich | CA | html | down | connection_closed | www2.gov.bc.ca |
| ca_bc_lidar | enrich | CA | cog | down | connection_closed | www2.gov.bc.ca |
| au_sa_sarig | enrich | AU | html | down | connection_reset | map.sarig.sa.gov.au |
| gr_igme_website | sources | GR | html | down | connection_reset | www.igme.gr |
| se_raa_fornsok | enrich | SE | api | down | connection_reset | fornsok.se |
| se_riksarkivet | enrich | SE | other | down | connection_reset | www.riksarkivet.se |
| us_usfs_edw | enrich | US | arcgis | down | connection_reset | data.fs.usda.gov |
| us_ut_news | enrich | US | html | down | connection_reset | newspapers.lib.utah.edu |
| us_wv_minemaps | enrich | US | html | down | connection_reset | tagis.dep.wv.gov |
| us_wv_tagis | sources | US | html | down | connection_reset | tagis.dep.wv.gov |
| xx_fabdem | enrich | XX | cog | down | connection_reset | data.bris.ac.uk |
| at_gba_main | sources | AT | html | down | dns | www.geologie.ac.at |
| au_qld_silo_stations | enrich | AU | api | down | dns | siloapi.longpaddock.qld.gov.au |
| au_wa_geoview | enrich | AU | arcgis | down | dns | geoview.dmirs.wa.gov.au |
| bg_data_gov | sources | BG | other | down | dns | data.gov.bg |
| bo_ajam | enrich | BO | html | down | dns | www.ajam.gob.bo |
| bo_sergeotecmin_website | sources | BO | html | down | dns | www.sergeotecmin.gob.bo |
| br_inpe_topodata | enrich | BR | cog | down | dns | www.dsr.inpe.br |
| ca_nrcan_geoscan | enrich | CA | html | down | dns | geoscan.nrcan.gc.ca |
| ca_qc_sites_miniers | sources | CA | html | down | dns | mern.gouv.qc.ca |
| cd_cami_cadastre | sources | CD | html | down | dns | portals.flexicadastre.com |
| cl_sernageomin_ide | sources | CL | arcgis | down | dns | geoportal.sernageomin.cl |
| eu_inspire_geoportal | sources | EU | other | down | dns | inspire-geoportal.ec.europa.eu |
| eu_minerals4eu_knowledge_base | sources | EU | other | down | dns | minerals4eu.brgm-rec.fr |
| eu_promine_deposits | sources | EU | html | down | dns | www.promine.gtk.fi |
| gb_sg_scotland_lidar | enrich | GB | other | down | dns | remotesensing.gov.scot |
| gh_gsa_minerals | sources | GH | html | down | dns | gsd.gov.gh |
| ie_gsi_mines_inspire | sources | IE | other | down | dns | inspire-geoportal.ec.europa.eu |
| ie_nms_historic_env | enrich | IE | other | down | dns | webapps.archaeology.ie |
| ie_osi_historic | enrich | IE | other | down | dns | www.osi.ie |
| it_igm | enrich | IT | other | down | dns | www.igm.gov.it |
| kr_mireco_abandoned_mines | sources | KR | html | down | dns | www.mireco.or.kr |
| ml_cadastre_minier | sources | ML | html | down | dns | www.cadastreminier.ml |
| mz_inami_cadastre | sources | MZ | html | down | dns | portalmcmc.inami.gov.mz |
| na_gsn_geoscience_data | sources | NA | html | down | dns | www.mme.gov.na |
| ng_mmsd_cadastre | sources | NG | html | down | dns | portal.mmsd.gov.ng |
| nl_rce | enrich | NL | other | down | dns | www.rijksdienstcultureelerfgoed.nl |
| pl_geoportal_gugik | enrich | PL | other | down | dns | www.geoportal.gov.pl |
| pt_dgeg_siorminp | sources | PT | other | down | dns | siorminp.dgeg.gov.pt |
| ro_ancpi | enrich | RO | other | down | dns | geoportal.ancpi.ro |
| ro_geo_institute | sources | RO | html | down | dns | www.geo.edu.ro |
| sa_sgs_data | sources | SA | html | down | dns | sgs.org.sa |
| ve_ingeomin_portal | sources | VE | html | down | dns | www.ingeomin.gob.ve |
| vn_dgmv_geoscience | sources | VN | html | down | dns | dgm.gov.vn |
| xx_flexicadastre | enrich | XX | html | down | dns | portals.flexicadastre.com |
| za_ngi_aerial | enrich | ZA | html | down | dns | www.ngi.gov.za |
| au_tas_list_open_data | enrich | AU | arcgis | down | http_404 | listdata.thelist.tas.gov.au |
| ca_on_amis | sources | CA | html | down | http_404 | www.ontario.ca |
| cl_sernageomin_pasivos | sources | CL | html | down | http_404 | www.sernageomin.cl |
| cl_sernageomin_pub | enrich | CL | html | down | http_404 | www.sernageomin.cl |
| cz_cuzk_archivni_mapy | enrich | CZ | other | down | http_404 | archivnimapy.cuzk.cz |
| mx_economia_cmin | enrich | MX | html | down | http_404 | www.gob.mx |
| us_co_dnr_gis | sources | US | arcgis | down | http_404 | dnrgis.state.co.us |
| us_oh_odnr_aml | sources | US | html | down | http_404 | ohiodnr.gov |
| xx_gem_iron_ore_mine_tracker | sources | XX | csv | down | http_404 | globalenergymonitor.org |
| xx_osm_overpass | sources | XX | api | down | http_502 | overpass-api.de |
| no_ngu_m4eu_wfs | sources | NO | wfs | down | http_503 | geo.ngu.no |
| xx_srtm | enrich | XX | other | down | http_503 | lpdaac.usgs.gov |
| ca_nt_reports | enrich | CA | html | down | http_504 | www.nwtgeoscience.ca |
| au_qld_spatial_catalogue | enrich | AU | arcgis | down | redirect_loop | qldspatial.information.qld.gov.au |
| il_gsi_data | sources | IL | html | down | tls | www.gsi.gov.il |
| bg_mgu_minerals | sources | BG | html | down | tls_certificate | www.mgu.bg |
| bw_dgs_mineral_occurrences | sources | BW | html | down | tls_certificate | www.gov.bw |
| ca_on_afri | enrich | CA | html | down | tls_certificate | www.geologyontario.mndm.gov.on.ca |
| ca_on_mdi | sources | CA | html | down | tls_certificate | www.geologyontario.mndm.gov.on.ca |
| de_montandok | enrich | DE | other | down | tls_certificate | www.montan.dok.de |
| ec_arcernnr_cat | sources | EC | html | down | tls_certificate | www.controlrecursosyenergia.gob.ec |
| gb_dmm | enrich | GB | other | down | tls_certificate | www.dmm.org.uk |
| hu_mbfsz_map | sources | HU | other | down | tls_certificate | map.mbfsz.gov.hu |
| ke_mining_cadastre | sources | KE | html | down | tls_certificate | miningcadastre.go.ke |
| kz_geology_portal | sources | KZ | html | down | tls_certificate | geology.gov.kz |
| ma_onhym_mining | sources | MA | html | down | tls_certificate | www.onhym.com |
| pe_ingemmet_geocatmin | sources | PE | arcgis | down | tls_certificate | geocatmin.ingemmet.gob.pe |
| us_az_repository | enrich | US | html | down | tls_certificate | repository.azgs.az.gov |
| us_blm_glo | enrich | US | html | down | tls_certificate | glorecords.blm.gov |
| us_blm_mlrs | enrich | US | html | down | tls_certificate | mlrs.blm.gov |
| xx_onegeology_portal | sources | XX | other | down | tls_certificate | www.onegeology.org |
| zm_mmmd_cadastre | sources | ZM | html | down | tls_certificate | www.mmmd.gov.zm |
| au_vic_prov | enrich | AU | html | refused | bot_challenge | prov.vic.gov.au |
| ca_nrcan_napl | enrich | CA | html | refused | bot_challenge | natural-resources.canada.ca |
| ca_nrcan_topo | enrich | CA | html | refused | bot_challenge | natural-resources.canada.ca |
| ca_qc_donnees | sources | CA | api | refused | bot_challenge | www.donneesquebec.ca |
| ie_ina | enrich | IE | other | refused | bot_challenge | www.irishnewspaperarchives.com |
| nz_archives | enrich | NZ | html | refused | bot_challenge | www.archives.govt.nz |
| nz_natlib | enrich | NZ | api | refused | bot_challenge | natlib.govt.nz |
| nz_paperspast | enrich | NZ | html | refused | bot_challenge | paperspast.natlib.govt.nz |
| pl_pgi_main | sources | PL | html | refused | bot_challenge | www.pgi.gov.pl |
| pl_pgi_midas | sources | PL | other | refused | bot_challenge | geoportal.pgi.gov.pl |
| xx_hdx_mining | enrich | XX | api | refused | bot_challenge | data.humdata.org |
| de_ni_nibis | sources | DE | other | refused | http_401 | nibis.lbeg.de |
| ar_segemar_geoservices | sources | AR | ogc_api | refused | http_403 | sigam.segemar.gov.ar |
| au_vic_historical_imagery | enrich | AU | html | refused | http_403 | www.land.vic.gov.au |
| au_wa_geodocs_wamex | enrich | AU | html | refused | http_403 | geodocs.dmirs.wa.gov.au |
| br_hemeroteca | enrich | BR | html | refused | http_403 | bndigital.bn.gov.br |
| ca_ab_lidar | enrich | CA | api | refused | http_403 | open.alberta.ca |
| ca_tbs_fcsi | sources | CA | csv | refused | http_403 | www.tbs-sct.canada.ca |
| ca_lac | enrich | CA | html | refused | http_403 | recherche-collection-search.bac-lac.gc.ca |
| ca_nb_geo | sources | CA | html | refused | http_403 | www2.gnb.ca |
| ca_yt_aml | sources | CA | html | refused | http_403 | yukon.ca |
| ca_yt_archives | enrich | CA | html | refused | http_403 | yukon.ca |
| ca_yt_minfile | sources | CA | html | refused | http_403 | data.geology.gov.yk.ca |
| ca_yt_reports | enrich | CA | html | refused | http_403 | data.geology.gov.yk.ca |
| ch_e_newspaperarchives | enrich | CH | other | refused | http_403 | www.e-newspaperarchives.ch |
| cz_cuzk_geoportal | enrich | CZ | other | refused | http_403 | geoportal.cuzk.cz |
| cz_mapy_arcanum | enrich | CZ | other | refused | http_403 | maps.arcanum.com |
| do_sgn_website | sources | DO | html | refused | http_403 | sgn.gob.do |
| es_bne_hemeroteca | enrich | ES | other | refused | http_403 | hemerotecadigital.bne.es |
| eu_europeana | enrich | EU | api | refused | http_403 | www.europeana.eu |
| fr_bnf_gallica | enrich | FR | api | refused | http_403 | gallica.bnf.fr |
| gb_bgs_ogc_services | sources | GB | arcgis | refused | http_403 | map.bgs.ac.uk |
| gb_bna | enrich | GB | other | refused | http_403 | www.britishnewspaperarchive.co.uk |
| gb_he_heritage_gateway | enrich | GB | other | refused | http_403 | www.heritagegateway.org.uk |
| gb_he_nhle | enrich | GB | other | refused | http_403 | historicengland.org.uk |
| gb_hes_canmore | enrich | GB | other | refused | http_403 | canmore.org.uk |
| gb_nlw_welsh_newspapers | enrich | GB | other | refused | http_403 | newspapers.library.wales |
| gb_rcahmw_coflein | enrich | GB | other | refused | http_403 | coflein.gov.uk |
| gl_greenmin_portal | sources | GL | html | refused | http_403 | www.greenmin.gl |
| hu_arcanum | enrich | HU | other | refused | http_403 | maps.arcanum.com |
| kg_geology_data | sources | KG | html | refused | http_403 | geology.kg |
| lt_lgt_website | sources | LT | html | refused | http_403 | www.lgt.lt |
| mx_sgm_dataset | sources | MX | api | refused | http_403 | datos.gob.mx |
| ph_mgb_mineral_data | sources | PH | html | refused | http_403 | www.mgb.gov.ph |
| pt_patrimonio | enrich | PT | other | refused | http_403 | www.patrimoniocultural.gov.pt |
| sk_geology_institute | sources | SK | html | refused | http_403 | www.geology.sk |
| us_al_osm | sources | US | html | refused | http_403 | labor.alabama.gov |
| us_az_asmi_aml | sources | US | html | refused | http_403 | asmi.az.gov |
| us_az_memory | enrich | US | html | refused | http_403 | azmemory.azlibrary.gov |
| us_ca_cdnc | enrich | US | html | refused | http_403 | cdnc.ucr.edu |
| us_co_drms_mines | sources | US | html | refused | http_403 | drms.colorado.gov |
| us_co_hn | enrich | US | html | refused | http_403 | www.coloradohistoricnewspapers.org |
| us_hathitrust | enrich | US | api | refused | http_403 | www.hathitrust.org |
| us_id_igs | sources | US | html | refused | http_403 | www.idahogeology.org |
| us_il_idnc | enrich | US | html | refused | http_403 | idnc.library.illinois.edu |
| us_loc_chronam | enrich | US | api | refused | http_403 | chroniclingamerica.loc.gov |
| us_loc_haer | enrich | US | html | refused | http_403 | www.loc.gov |
| us_loc_sanborn | enrich | US | html | refused | http_403 | www.loc.gov |
| us_mi_egle | sources | US | html | refused | http_403 | www.michigan.gov |
| us_mn_dnr_mines | sources | US | html | refused | http_403 | www.dnr.state.mn.us |
| us_nv_nbmg_data | sources | US | html | refused | http_403 | data.nbmg.unr.edu |
| us_ny_news | enrich | US | html | refused | http_403 | nyshistoricnewspapers.org |
| us_tn_dep | sources | US | html | refused | http_403 | www.tn.gov |
| us_ut_dogm_aml | sources | US | html | refused | http_403 | ogm.utah.gov |
| us_wa_news | enrich | US | html | refused | http_403 | washingtondigitalnewspapers.org |
| xx_europeana | enrich | XX | api | refused | http_403 | www.europeana.eu |
| xx_hathitrust | enrich | XX | html | refused | http_403 | www.hathitrust.org |
| xx_mindat_localities | sources | XX | html | refused | http_403 | www.mindat.org |
| za_sanbi_active_abandoned_mines | sources | ZA | arcgis | refused | http_403 | bgismaps.sanbi.org |
| ar_segemar_bib | enrich | AR | html | timeout | timeout | repositorio.segemar.gov.ar |
| au_dcceew_heritage | enrich | AU | html | timeout | timeout | www.dcceew.gov.au |
| au_nat_wikidata_places | sources | AU | file | timeout | timeout | query.wikidata.org |
| au_nsw_heritage | enrich | AU | html | timeout | timeout | www.heritage.nsw.gov.au |
| au_sa_mindep | sources | AU | wfs | timeout | timeout | services.sarig.sa.gov.au |
| be_wallonie_geoportail | sources | BE | other | timeout | timeout | geoportail.wallonie.be |
| ca_bc_archives | enrich | CA | html | timeout | timeout | search-bcarchives.royalbcmuseum.bc.ca |
| ca_nrcan_gsc_geoscan_gis | sources | CA | html | timeout | timeout | gdr.agg.nrcan.gc.ca |
| co_anm_anna | sources | CO | arcgis | timeout | timeout | annamineria.anm.gov.co |
| co_sgc_depositos | sources | CO | html | timeout | timeout | www.sgc.gov.co |
| cz_cbu | enrich | CZ | html | timeout | timeout | www.cbusbs.cz |
| cz_cgs_geology | enrich | CZ | other | timeout | timeout | www.geology.cz |
| de_st_lagb | sources | DE | html | timeout | timeout | lagb.sachsen-anhalt.de |
| es_pares | enrich | ES | other | timeout | timeout | pares.mcu.es |
| fj_mrd_data | sources | FJ | html | timeout | timeout | www.mrd.gov.fj |
| hu_mbfsz_website | sources | HU | html | timeout | timeout | www.mbfsz.gov.hu |
| in_gsi_bhukosh | sources | IN | html | timeout | timeout | bhukosh.gsi.gov.in |
| it_catalogo_beni | enrich | IT | other | timeout | timeout | www.catalogo.beniculturali.it |
| pe_minem_pam | sources | PE | html | timeout | timeout | www.minem.gob.pe |
| pt_lneg_geoportal | sources | PT | other | timeout | timeout | geoportal.lneg.pt |
| pt_lneg_main | sources | PT | html | timeout | timeout | www.lneg.pt |
| us_ca_cgs_minerals | sources | US | html | timeout | timeout | www.conservation.ca.gov |
| us_ca_doc_omr_aml | sources | US | html | timeout | timeout | www.conservation.ca.gov |
| us_id_idl_aml | sources | US | html | timeout | timeout | www.idl.idaho.gov |
| us_nps_aml | enrich | US | html | timeout | timeout | www.nps.gov |
| us_pa_pasda | sources | US | html | timeout | timeout | www.pasda.psu.edu |
| us_usgs_mrds | sources | US | csv_zip | timeout | timeout | mrdata.usgs.gov |
| xx_copernicus_dem | enrich | XX | cog | timeout | timeout | spacedata.copernicus.eu |
| za_dmre_samad | sources | ZA | html | timeout | timeout | www.dmre.gov.za |
| za_sahris | enrich | ZA | html | timeout | timeout | sahris.sahra.org.za |
| es_igme_arcgis | sources | ES | arcgis | unreadable | changed_shape | mapas.igme.es |
| fi_gtk_arcgis | sources | FI | arcgis | unreadable | changed_shape | gtkdata.gtk.fi |
| ie_gsi_mineral_localities | sources | IE | arcgis | unreadable | changed_shape | gsi.geodata.gov.ie |
| za_cgs_mineral_resources | sources | ZA | arcgis | unreadable | changed_shape | maps.geoscience.org.za |
| at_gba_gis | sources | AT | other | unreadable | http_400 | gis.geologie.ac.at |
| ca_nrcan_mineral_deposits | sources | CA | html | unreadable | http_400 | open.canada.ca |
| gb_nls_os_maps | enrich | GB | other | unreadable | http_405 | maps.nls.uk |
| au_digital_atlas | enrich | AU | arcgis | unreadable | not_json | digital.atlas.gov.au |
| au_ga_topo_map_index | enrich | AU | arcgis | unreadable | not_json | www.ga.gov.au |
| au_nsw_spatial_portal | enrich | AU | arcgis | unreadable | not_json | portal.spatial.nsw.gov.au |
| au_qld_geol_map_index | enrich | AU | arcgis | unreadable | not_json | geoscience.data.qld.gov.au |
| au_qld_historic_mining_fields | enrich | AU | arcgis | unreadable | not_json | www.data.qld.gov.au |
| au_qld_mining_districts | enrich | AU | arcgis | unreadable | not_json | www.data.qld.gov.au |
| au_qld_mining_fields | enrich | AU | arcgis | unreadable | not_json | www.data.qld.gov.au |
| ca_on_geohub | sources | CA | arcgis | unreadable | not_json | geohub.lio.gov.on.ca |
| ca_sk_smdi | sources | CA | arcgis | unreadable | not_json | geohub.saskatchewan.ca |
| cz_cuzk_ags | enrich | CZ | arcgis | unreadable | not_json | ags.cuzk.cz |
| id_esdm_geoportal | sources | ID | arcgis | unreadable | not_json | geoportal.esdm.go.id |
| jp_gsj_geonavi | enrich | JP | arcgis | unreadable | not_json | gbank.gsj.jp |
| nz_doc_abandoned_mines | sources | NZ | arcgis | unreadable | not_json | data-doc.opendata.arcgis.com |
| nz_doc_arcgis | enrich | NZ | arcgis | unreadable | not_json | doc-deptconservation.opendata.arcgis.com |
| nz_gns_geology | enrich | NZ | arcgis | unreadable | not_json | data.gns.cri.nz |
| nz_gns_germ | sources | NZ | arcgis | unreadable | not_json | catalogue.data.govt.nz |
| nz_nzpam_permits | sources | NZ | arcgis | unreadable | not_json | geodata.nzpam.govt.nz |
| ph_geoportal_mining_layers | sources | PH | arcgis | unreadable | not_json | www.geoportal.gov.ph |
| us_blm_geo | enrich | US | arcgis | unreadable | not_json | gbp-blm-egis.hub.arcgis.com |
| us_ky_minemaps | enrich | US | arcgis | unreadable | not_json | minemaps.ky.gov |
| xx_africageoportal_hub | sources | XX | arcgis | unreadable | not_json | www.africageoportal.com |
| au_qld_silo_monthly_rain | enrich | AU | file | unreadable | templated_url | s3-ap-southeast-2.amazonaws.com |

## For the review

Nothing below was changed here.

- `refused` rows are the D83 ladder's queue: plain request only was tried.
- Norway's unquoted `country: NO` loads as `false` (YAML 1.1). The sweep reads it as `NO`; `load_entry` would reject
  those entries.
- `au_qld_parish_maps`, `au_qld_heritage_register` and `au_qld_mining_districts` are ids in both `catalog/sources` and
  `catalog/enrich/sources`.
- Many `unreadable` rows are planned `enrich` entries, or `sources` entries, whose `kind` names a protocol while the URL
  is a portal page. The kind or the URL needs correcting before they can be ingested.
- PLATFORM 3.2 lists an `ogc_api` connector kind; none is registered.

## Australian datasets not in the catalogue

Desk research on 2026-12-23: catalogue APIs, service directories and record counts, with plain requests. Nothing here
was added to the catalogue. "Not in the catalogue" means no entry in `catalog/sources`; rows marked † already have a
`planned` pointer in `catalog/enrich/sources/au.yaml`. Licences are as the publisher's record states them and have not
been checked for redistribution. "n/m" is not measured. Sizes are record counts or bytes seen on the day.

Already covered and so not listed: the national and state mine and occurrence layers, Queensland and Western Australian
abandoned-mine layers, the Victorian shaft and former-mining layers, Queensland tenements, protected areas, heritage
register, drainage and stream gauges, the Geofabric streams and catchments, Queensland DEMs, ABS boundaries, OSM and
Wikidata places, the Queensland report portal (GSQ), and Copernicus GLO-30 (`catalog/sources/xx.yaml`).

Change signal: `count` = only a record count (WFS, and ArcGIS layers with no `lastEditDate`), `modified` = the
catalogue record's `metadata_modified`, `ETag/LM` = ETag or Last-Modified on the file. Connector: an existing kind; for
`file` zips of SHP, GPKG or FGDB, "file + decoder" means a new `file` format, not a new kind (PLATFORM 4).

### Mines, occurrences and abandoned mines (6)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| AU | Mine waste | Geoscience Australia | https://services.ga.gov.au/gis/earthresource/ows (`ama:MineWaste`) | WFS | CC BY 4.0 | 1,509 | n/m | count | wfs |
| AU | Processing plants | Geoscience Australia | same (`ama:ProcessingPlants`) | WFS | CC BY 4.0 | 293 | n/m | count | wfs |
| AU | Identified mineral resources; reserves and resources | Geoscience Australia | same (`ama:AustraliaIdentifiedMineralResources`, `ama:ReservesAndResources`) | WFS | CC BY 4.0 | n/m | n/m | count | wfs |
| AU | Critical mineral resources and mines | Geoscience Australia | same (`ama:CriticalMineralResourcesAndMines`) | WFS | CC BY 4.0 | n/m | n/m | count | wfs |
| NSW | Major operating mines | Geological Survey of NSW | https://data.nsw.gov.au/data/dataset/nsw-major-operating-mines | WFS | CC BY | n/m | irregular | modified | wfs |
| SA | Major mines and quarries | Dept for Energy and Mining | https://data.sa.gov.au/data/dataset/south-australian-major-mines-quarries | WFS/file | CC BY | n/m | n/m | modified | wfs |

### Exploration report repositories (7)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| WA | WAMEX report index † | DMIRS (GSWA) | https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer/22 | ArcGIS (documents on GeoDocs, which answers 403) | SLIP terms | 119,335 | n/m | count | arcgis |
| NSW | DIGS reports † | Geological Survey of NSW | https://search.geoscience.nsw.gov.au/ | web search, no API found | not stated | n/m | n/m | ETag/LM on pages only | new kind |
| SA | SARIG reports † | Dept for Energy and Mining | https://map.sarig.sa.gov.au/ | web app; host timed out today | not stated for reports | n/m | n/m | none seen | new kind |
| NT | GEMIS † | NT Geological Survey | https://geoscience.nt.gov.au/gemis/ | web repository, no API found | not stated | n/m | n/m | ETag | new kind |
| TAS | MRT reports † | Mineral Resources Tasmania | https://www.mrt.tas.gov.au/ (database search answers 403) | web | not stated | n/m | n/m | none seen | new kind |
| VIC | GSV catalogue † | Geological Survey of Victoria | https://gsv.vic.gov.au/ | web catalogue, no API found | not stated | n/m | n/m | ETag/LM on pages only | new kind |
| AU | GA product catalogue (eCat) | Geoscience Australia | https://ecat.ga.gov.au/geonetwork/srv/eng/catalog.search | GeoNetwork | per record | n/m | n/m | record date | new kind (CSW) |

### Tenure (7)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| WA | Mining tenements (DMIRS-003) | DMIRS | https://catalogue.data.wa.gov.au/dataset/mining-tenements-dmirs-003 | ArcGIS; SHP/GPKG | CC BY | 30,654; 321 MB | frequent | count, modified | arcgis |
| NSW | Mining and exploration titles, and applications | NSW Resources | https://data.nsw.gov.au/data/dataset/nsw-mining-titles | WFS; SHP | CC BY | 1,813 | daily | count, modified | wfs |
| VIC | Mineral tenements (current, expired, relinquished) | Resources Victoria | https://discover.data.vic.gov.au/dataset/mineral-tenements | DataShare order; WFS | CC BY | n/m | continual | modified | wfs |
| SA | Mineral exploration and production tenements | Dept for Energy and Mining | https://data.sa.gov.au/data/dataset/mineral-exploration-production-tenements | WFS | CC BY | n/m | daily | count | wfs |
| TAS | Licences, mining leases and their history | Mineral Resources Tasmania | https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Tenements_Land_Management/MapServer | ArcGIS (layers 3 to 6) | not stated | 203 licences, 473 leases | n/m | count | arcgis |
| NT | Mineral titles (STRIKE) | NT Geological Survey | https://data.nt.gov.au/dataset/strike---northern-territory-mineral-titles | SHP/TAB zip | CC BY | 8.6 MB | n/m (file dated 2026-12-21) | ETag/LM | file + decoder |
| QLD | Mines permits, current and historic | Queensland Government | https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Economy/MinesPermitsHistoric/MapServer | ArcGIS | CC BY 4.0 (state service) | n/m | n/m | count | arcgis |

### Geology (7)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| QLD | Detailed surface and solid geology, faults, dykes | GSQ | https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/GeologyDetailed/MapServer | ArcGIS | CC BY 4.0 | 315,050 surface polygons | n/m | count | arcgis |
| NSW | Seamless geology | Geological Survey of NSW | https://gs-seamless.geoscience.nsw.gov.au/geoserver/ows | WFS (62 types) | CC BY | n/m | irregular | count, modified | wfs |
| VIC | 1:250,000 and 1:50,000 geology | GSV | https://opendata.maps.vic.gov.au/geoserver/wfs | WFS | CC BY | 26,977 and 49,025 | n/m | count | wfs |
| WA | 1:500,000 and 1:100,000 bedrock geology | GSWA | https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Geology_and_Soils_Map/MapServer | ArcGIS | SLIP terms | 18,065 (1:500k) | n/m | count | arcgis |
| SA | Bedrock and surface geology | Geological Survey of SA | https://services.sarig.sa.gov.au/vector/geology/wfs | WFS; host reset today | CC BY (SARIG record) | n/m | n/m | count | wfs |
| NT | Geological regions, faults, mapping | NT Geological Survey | https://geology.data.nt.gov.au/geoserver/ows | WFS (needs the D70 certificate) | CC BY | n/m | n/m | count | wfs |
| AU | Surface Geology of Australia | Geoscience Australia | https://services.ga.gov.au/gis/services/Surface_Geology_of_Australia/MapServer | ArcGIS/WMS; WFS answered 400 | CC BY 4.0 | n/m | n/m | none | arcgis |

No Tasmanian geology polygon layer was confirmed; MRT's services list `GeoscienceWFS`, not read here.

### Drillholes (8)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| AU | Boreholes | Geoscience Australia | https://services.ga.gov.au/gis/boreholes/ows (`gsmlp:BoreholeView`) | WFS | CC BY 4.0 | 52,364 | n/m | count | wfs |
| QLD | Borehole series (mineral, coal, petroleum, stratigraphic) | GSQ | https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/Boreholes/MapServer | ArcGIS | CC BY 4.0 | 15,665 mineral, 8,227 coal | irregular | count, modified | arcgis |
| NSW | Drillholes (mineral, coal, petroleum, core library) | Geological Survey of NSW | https://gs.geoscience.nsw.gov.au/geoserver/ows (`gsmlp:BoreholeView`) | WFS | CC BY 4.0 | 531,623 | daily | count | wfs |
| WA | Mineral exploration drillholes, open file | DMIRS | https://catalogue.data.wa.gov.au/dataset/mineral-exploration-drillholes-open-file | ArcGIS; SHP/GDB | CC BY | 3,475,869 | weekly | count, modified | arcgis |
| VIC | Boreholes from the Earth Resources database | Resources Victoria | https://discover.data.vic.gov.au/dataset/boreholes-from-earth-resources-database | DataShare order; WFS | CC BY | n/m | irregular | modified | wfs |
| SA | Mineral drillholes, petroleum and geothermal wells | Dept for Energy and Mining | https://data.sa.gov.au/data/dataset/mineral-drillholes-petroleum-and-geothermal-wells | WFS | CC BY | n/m | weekly | count | wfs |
| TAS | Borehole locations and traces | Mineral Resources Tasmania | https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Boreholes_and_Traces/MapServer | ArcGIS | not stated | 39,766 | n/m | count | arcgis |
| NT | Drillhole collars | NT Geological Survey | https://data.nt.gov.au/dataset/northern-territory-geological-survey-drillhole-collars | CSV zip | CC BY | 4.0 MB | n/m (file dated 2026-12-20) | ETag/LM | file (csv, zip) |

### Elevation (3)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| AU | ELVIS LiDAR and DEM holdings † | ICSM / Geoscience Australia | https://elevation.fsdf.org.au/ | order portal, no open API found | per dataset | n/m | n/m | ETag on the portal page only | new kind |
| AU | 1 second SRTM DEM (smoothed and hydrologically enforced) | Geoscience Australia | https://data.gov.au/data/dataset/9a9284b6-eb45-4a13-97d0-91bf25f1187b | ZIP | CC BY 3.0 AU | 31.7 GB | static | modified | cog_grid if tiled as COG, else file + decoder |
| AU | DEA STAC (imagery and derived layers) † | Geoscience Australia | https://explorer.dea.ga.gov.au/stac | STAC | per collection | n/m | continual | item date | new kind (stac) |

State LiDAR services other than Queensland's were not surveyed.

### Gazetteers and placenames (7, and none found for the NT)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| AU | Composite Gazetteer of Australia | ICSM / Geoscience Australia | https://services.ga.gov.au/gis/services/Composite_Gazetteer_of_Australia/MapServer/WFSServer | WFS | not specified (service says Fees: None) | n/m | n/m | count | wfs |
| QLD | Place names gazetteer | Queensland Government | https://www.data.qld.gov.au/dataset/place-names-gazetteer-queensland-txt-file | CSV; ArcGIS | CC BY 4.0 | 37,224; 4.3 MB | monthly | modified | file (csv) or arcgis |
| NSW | Geographical Name Register | Geographical Names Board | http://www.gnb.nsw.gov.au/__gnb/gnr.zip | CSV zip | CC BY | 184 kB | n/m (file dated 2026-12-22) | ETag/LM | file (csv, zip) |
| VIC | VICNAMES place names | Land Use Victoria | https://discover.data.vic.gov.au/dataset/vicmap-features-vicnames-place-name-register-point | DataShare; WFS | CC BY | n/m | continual | modified | wfs |
| WA | Geographic Names (GEONOMA) | Landgate | https://catalogue.data.wa.gov.au/dataset/geographic-names-geonoma | ArcGIS; WFS | SLIP personal use licence ("custom_other") | n/m | weekly | modified | arcgis |
| SA | State Gazetteer | SA Government | https://data.sa.gov.au/data/dataset/gazetteer | SHP zip | CC BY | 97 MB | daily | LM | file + decoder |
| TAS | LIST Nomenclature and Named Features | Land Tasmania | https://services.thelist.tas.gov.au/arcgis/rest/services/Public/OpenDataWFS/MapServer/34 | ArcGIS | not stated | 35,973 | n/m | count | arcgis |
| NT | Place names register | NT Place Names Committee | no open dataset found on data.nt.gov.au | n/m | n/m | n/m | n/m | none | n/m |

### Hydrology (4)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| NSW | Hydroline with Strahler order; NSW Hydrography | DCCEEW NSW / Spatial Services | https://data.nsw.gov.au/data/dataset/hydro-line-2012-strahler-stream-order-classification-nsw | ArcGIS | CC BY | n/m | as needed | count | arcgis |
| VIC | Vicmap Hydro watercourses and water bodies | DTP Victoria | https://opendata.maps.vic.gov.au/geoserver/wfs (`hy_watercourse`) | WFS | CC BY | 1,832,709 lines | irregular | count | wfs |
| WA | Hydrography linear and catchments | DWER | https://catalogue.data.wa.gov.au/dataset/hydrography-linear-hierarchy | ArcGIS; SHP/GPKG | custom, active acceptance | 66,384 lines | infrequent | count, modified | arcgis |
| TAS | LIST hydrographic lines, areas, points | Land Tasmania | https://services.thelist.tas.gov.au/arcgis/rest/services/Public/OpenDataWFS/MapServer | ArcGIS (layers 22 to 24) | not stated | n/m | n/m | count | arcgis |

SA and NT state hydrography were not surveyed; the national Geofabric entries read only the exemplar study areas.

### Protected areas (5)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| AU | CAPAD terrestrial (and marine) | DCCEEW | https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/CAPAD/MapServer/0 | ArcGIS | copyright notice on the service; CC BY 3.0 AU on the 2012 data.gov.au record | 14,492 | every two years | count | arcgis |
| NSW | NPWS Estate | NSW NPWS | https://mapprod3.environment.nsw.gov.au/arcgis/rest/services/EDP/Estate/MapServer | ArcGIS; WFS | CC BY | n/m | quarterly | count, modified | arcgis |
| VIC | Public Land Management (PLM25) | DEECA | https://discover.data.vic.gov.au/dataset/public-land-management-plm25 | DataShare; WFS | CC BY | n/m | quarterly | modified | wfs |
| WA | Legislated lands and waters | DBCA | https://catalogue.data.wa.gov.au/dataset/dbca-legislated-lands-and-waters | ArcGIS; SHP/GPKG | CC BY-NC | n/m | frequent | modified | arcgis |
| TAS | Tasmanian Reserve Estate | Land Tasmania | https://services.thelist.tas.gov.au/arcgis/rest/services/Public/CadastreAndAdministrative/MapServer/29 | ArcGIS | not stated | 25,544 | n/m | count | arcgis |

SA and NT reserves are in CAPAD; their state layers were not surveyed.

### Heritage registers (7)

| Area | Dataset | Publisher | URL | Access | Licence as stated | Size | Cadence | Signal | Connector |
|---|---|---|---|---|---|---|---|---|---|
| AU | National Heritage List † | DCCEEW | https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/National_Heritage_List/MapServer/0 | ArcGIS | CC BY | 151 | n/m | count | arcgis |
| AU | Commonwealth Heritage List † | DCCEEW | https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/Commonwealth_Heritage_List/MapServer/0 | ArcGIS | not checked | 385 | n/m | count | arcgis |
| NSW | State Heritage Register curtilages † | Heritage NSW | https://mapprod3.environment.nsw.gov.au/arcgis/rest/services/EDP/SHR_Curtilage/MapServer | ArcGIS; ZIP | CC BY | n/m | as needed | count, modified | arcgis |
| VIC | Victorian Heritage Register and Inventory † | Heritage Victoria | https://opendata.maps.vic.gov.au/geoserver/wfs (`heritage_register`, `heritage_inventory`) | WFS | CC BY | 2,684 and 7,228 | n/m | count | wfs |
| WA | State Register of Heritage Places | DPLH | https://catalogue.data.wa.gov.au/dataset/heritage-council-wa-state-register | GeoJSON/GPKG download | custom, active acceptance | n/m | daily | modified | file + decoder |
| SA | SA Heritage Places | SA Government | https://data.sa.gov.au/data/dataset/sa-heritage-places | SHP/GeoJSON zip | CC BY | 14.7 MB | daily (file dated 2026-06-28) | LM | file + decoder |
| TAS | Tasmanian Heritage Register and boundaries | Heritage Tasmania | https://data.gov.au/data/dataset/tasmanian-heritage-register | n/m | not specified | n/m | n/m | modified | n/m |

No NT heritage register dataset was found on data.nt.gov.au. Aboriginal cultural heritage registers are left out on
purpose: they are sensitive and need a decision before anyone reads them.
