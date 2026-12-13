# Source attributes

**Generated** by `scripts/source_attributes.py` from the catalogue, the mappings, the committed bronze and each service's own description. Do not edit by hand: run `uv run python scripts/source_attributes.py` (add `--refresh` to re-read the services). The capture list that uses it is [SPEC-ATTRIBUTES.md](SPEC-ATTRIBUTES.md) (values stored per [SPEC-UOD.md](SPEC-UOD.md)); the machine-readable copy is [source-attributes.json](source-attributes.json).

Field status: **mapped** (read by the committed mapping), **proposed** (read by a proposed block: A1.4 ontology or SPEC-ATTRIBUTES), **bronze only** (kept, used by nothing), **not fetched** (the service describes it, bronze lacks it). Coverage is the share of bronze rows with a non-blank value; for numbers it counts sentinels such as -999 and 0 as values, so read the range columns too.

## Coverage of the proposed attributes, by provenance

Records of each source (distinct native ids; **unknown** is the remainder of its bronze rows): **source** (a typed field says so), **derived** (a versioned rule over text computed it), **inferred** (a model proposed it: none yet, D53), **unknown** (nothing says). Provenance as SPEC-UOD section 4.1 defines it.

| Attribute | Source | Fields | Step | source | derived | inferred | unknown | Share known |
|---|---|---|---|---:|---:|---:|---:|---:|
| DEPTH | `au_qld_minocc` | `work_extent` | A1.8b | 0 | 10,340 | 0 | 11,040 | 48.4% |
| DEPTH | `au_vic_minsite` | `depth` | A1.8b | 2,785 | 0 | 0 | 16,009 | 14.8% |
| LENGTH | `au_qld_minocc` | `work_extent` | A1.8b | 0 | 10,115 | 0 | 11,265 | 47.3% |
| LENGTH | `au_vic_minsite` | `minedleng` | A1.8b | 824 | 0 | 0 | 17,970 | 4.4% |
| WIDTH | `au_qld_minocc` | `work_extent` | A1.8b | 0 | 9,377 | 0 | 12,003 | 43.9% |
| OREBODY_DEPTH | `au_nt_modat` | `DEPTH` | A1.8d | 752 | 0 | 0 | 2,709 | 21.7% |
| OREBODY_LENGTH | `au_nt_modat` | `LENGTH` | A1.8d | 1,503 | 0 | 0 | 1,958 | 43.4% |
| OREBODY_WIDTH | `au_nt_modat` | `WIDTH` | A1.8d | 1,436 | 0 | 0 | 2,025 | 41.5% |
| PRODUCTION | `au_vic_minsite` | `gold_ore_t`, `prod` | A1.8b | 3,991 | 0 | 0 | 14,803 | 21.2% |
| PRODUCTION_RECORDED | `au_sa_mindep` | `db_production` | A1.8d | 2,316 | 0 | 0 | 6,525 | 26.2% |
| PRODUCTION_NOTE | `au_nt_modat` | `PROD_COMME` | A1.8d | 605 | 0 | 0 | 2,856 | 17.5% |
| RESOURCE_RECORDED | `au_sa_mindep` | `db_resource_reserve` | A1.8d | 958 | 0 | 0 | 7,883 | 10.8% |
| RESOURCE_RECORDED | `au_tas_minocc` | `RESOURCES` | A1.8d | 377 | 0 | 0 | 7,924 | 4.5% |
| OPERATOR | `au_nat_deposits` | `COMPANIES` | A1.8d | 2,883 | 0 | 0 | 1,441 | 66.7% |
| OPERATOR | `au_nat_mineview` | `owner` | A1.8d | 1,527 | 0 | 0 | 1,026 | 59.8% |
| REFERENCE | `au_sa_mindep` | `main_reference` | A1.8d | 6,715 | 0 | 0 | 2,126 | 75.9% |
| REFERENCE | `au_tas_minocc` | `REPORT_REFERENCES` | A1.8d | 4,317 | 0 | 0 | 3,984 | 52.0% |
| REFERENCE | `au_vic_minsite` | `plan_nos`, `ref_ids` | A1.8b | 18,710 | 0 | 0 | 84 | 99.6% |
| DETAIL_URL | `au_tas_minocc` | `DETAILS` | A1.8d | 8,298 | 0 | 0 | 3 | 99.9% |
| DETAIL_URL | `au_wa_minedex` | `web_link` | A1.8d | 48,589 | 0 | 0 | 0 | 100.0% |
| REMEDIATION | `au_qld_minocc` | `work_extent` | A1.8b | 0 | 131 | 0 | 21,249 | 0.6% |

## Sources

Fields per source: **upstream** (the service describes them), **captured** (in bronze), then of those: **mapped**, **proposed**, **captured, unused** (bronze only) and **dropped** (upstream but not in bronze).

| Source | Entity | Licence | Bronze rows | Service count | Service | Upstream / captured | mapped | proposed | captured, unused | dropped |
|---|---|---|---:|---:|---|---|---:|---:|---:|---:|
| `au_act_minocc` | site | CC-BY-4.0 (confirmed) | 76 | 76 | reachable | 12 / 12 | 7 | 0 | 5 | 0 |
| `au_nat_deposits` | site | CC-BY-4.0 (confirmed) | 4,324 | 4,324 | reachable | 19 / 19 | 9 | 1 | 9 | 0 |
| `au_nat_mineview` | site | CC-BY-4.0 (confirmed) | 2,553 | 2,553 | reachable | 13 / 14 | 4 | 1 | 9 | 0 |
| `au_nat_occurrences` | site | CC-BY-4.0 (confirmed) | 17,399 | 17,399 | reachable | 12 / 21 | 4 | 0 | 17 | 0 |
| `au_nsw_mineview` | site | CC-BY-4.0 (confirmed) | 13,811 | 13,811 | reachable | 9 / 9 | 3 | 0 | 6 | 0 |
| `au_nt_modat` | site | CC-BY-4.0 (confirmed) | 3,461 | 3,461 | reachable | 39 / 39 | 9 | 5 | 25 | 0 |
| `au_qld_minocc` | site | CC-BY-4.0 (confirmed) | 21,380 | 21,380 | reachable | 30 / 30 | 10 | 2 | 18 | 0 |
| `au_sa_mindep` | site | CC-BY-4.0 (inferred) | 8,841 | 8,865 | reachable | 45 / 45 | 16 | 2 | 27 | 0 |
| `au_tas_minocc` | site | CC-BY-3.0-AU (inferred) | 8,301 | 8,301 | reachable | 39 / 39 | 9 | 4 | 26 | 0 |
| `au_vic_mineralp` | site | CC-BY-4.0 (confirmed) | 620 | 620 | reachable | 22 / 23 | 5 | 0 | 18 | 0 |
| `au_vic_minsite` | site | CC-BY-4.0 (confirmed) | 18,794 | 18,794 | reachable | 59 / 59 | 6 | 9 | 44 | 0 |
| `au_wa_minedex` | site | CC-BY-4.0 (confirmed) | 48,589 | 48,589 | reachable | 19 / 19 | 6 | 1 | 12 | 0 |

## `au_act_minocc`

ACT Mineral Occurrences (Geoscience Australia national compilation, STATE = ACT). Geoscience Australia. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://services.ga.gov.au/gis/earthresource/ows (ama:MineralOccurrences)` (wfs); native id `ENO`.
- Rows: bronze 76; manifest 76; service count 76 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 2000 per request (catalogue)).

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `ACCURACY_M` | location | bigint | 100.0% | 2 | 100 to 999 | mapped | coord_accuracy_m |
| `CLASS` | kind | varchar | 100.0% | 6 |  | mapped | site_class_raw, status, status_raw, working_type_raw |
| `COMMODITY_CODES` | commodity | varchar | 100.0% | 13 |  | mapped | commodity_codes |
| `COMMODITY_NAMES` | commodity | varchar | 100.0% | 13 |  | mapped | commodities_raw |
| `ENO` | other | bigint | 100.0% | 76 | 654,635 to 654,710 | mapped | native_id |
| `LAT_GDA94` | location | double | 100.0% | 75 | -35.5 to -35.0 | bronze only |  |
| `LONG_GDA94` | location | double | 100.0% | 76 | 149.0 to 149.5 | bronze only |  |
| `OCCURRENCE_NAME` | identity | varchar | 100.0% | 35 |  | mapped | name |
| `OTHER_ID` | identity | varchar | 100.0% | 76 |  | bronze only |  |
| `PROJECT` | other | varchar | 100.0% | 6 |  | bronze only |  |
| `SOURCE` | reference | varchar | 100.0% | 3 |  | mapped | description |
| `STATE` | other | varchar | 100.0% | 1 |  | bronze only |  |

## `au_nat_deposits`

Geoscience Australia OZMIN Mineral Deposits. Geoscience Australia. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://services.ga.gov.au/gis/earthresource/ows (ama:MineralDeposits)` (wfs); native id `ENO`.
- Rows: bronze 4,324; manifest 4,324; service count 4,324 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 2000 per request (catalogue)).

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| OPERATOR | `COMPANIES` | A1.8d | 2,883 | 66.7% | 3,788 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `ACCURACY_M` | location | bigint | 95.0% | 28 | 0 to 99,951 | mapped | coord_accuracy_m |
| `COMMODITY_CODES` | commodity | varchar | 99.6% | 752 |  | mapped | commodity_codes |
| `COMMODITY_NAMES` | commodity | varchar | 99.6% | 752 |  | mapped | commodities_raw |
| `COMPANIES` | operator | varchar | 66.7% | 1,117 |  | proposed | OPERATOR (A1.8d) |
| `COMPANY_WEBSITES` | operator | varchar | 62.5% | 981 |  | bronze only |  |
| `DEPOSIT_ENVIRONMENT` | geology | varchar | 24.7% | 13 |  | bronze only |  |
| `DEPOSIT_GROUP` | geology | varchar | 24.7% | 41 |  | bronze only |  |
| `DEPOSIT_MODEL` | geology | varchar | 24.7% | 113 |  | bronze only |  |
| `DEPOSIT_NAME` | identity | varchar | 100.0% | 4,178 |  | mapped | name |
| `DEPOSIT_TYPE` | kind | varchar | 23.5% | 99 |  | mapped | site_class_raw |
| `ENO` | other | bigint | 100.0% | 4,324 | 333,286 to 1,050,825 | mapped | native_id |
| `GEOLOGIC_AGE` | geology | varchar | 44.6% | 8 |  | bronze only |  |
| `LAT_GDA94` | location | double | 100.0% | 4,131 | -43.0 to -10.5 | bronze only |  |
| `LINKED_FILES` | reference | varchar | 100.0% | 2 |  | bronze only |  |
| `LONG_GDA94` | location | double | 100.0% | 4,107 | 105.7 to 153.6 | bronze only |  |
| `OPERATING_STATUS` | status | varchar | 100.0% | 11 |  | mapped | status, status_raw |
| `PROVINCES` | geology | varchar | 83.8% | 390 |  | bronze only |  |
| `STATE` | other | varchar | 97.0% | 9 |  | mapped | admin1_reported |
| `SYNONYMS` | identity | varchar | 44.6% | 1,224 |  | mapped | alt_names |

## `au_nat_mineview`

Geoscience Australia Mineral Deposits and Mines (MineView, OZMIN). Geoscience Australia. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://services.ga.gov.au/gis/earthresource/ows (erl:MineView)` (wfs); native id `identifier`.
- Rows: bronze 2,553; manifest 2,553; service count 2,553 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 2000 per request (catalogue)). field list from one GeoJSON feature: DescribeFeatureType imports its schema rather than listing fields.

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| OPERATOR | `owner` | A1.8d | 1,527 | 59.8% | 1,527 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `@featureType` | kind | varchar | 100.0% | 1 |  | bronze only |  |
| `commodity` | commodity | varchar | 99.9% | 514 |  | mapped | commodities_raw |
| `endDate` | date | varchar | 7.1% | 27 |  | bronze only |  |
| `identifier` | identity | varchar | 100.0% | 2,553 |  | mapped | native_id |
| `name` | identity | varchar | 100.0% | 2,464 |  | mapped | name |
| `observationMethod` | workings | varchar | 100.0% | 14 |  | bronze only |  |
| `owner` | operator | varchar | 59.8% | 682 |  | proposed | OPERATOR (A1.8d) |
| `positionalAccuracy` | location | varchar | 100.0% | 27 |  | bronze only |  |
| `representativeCommodity_uri` | commodity | varchar | 99.9% | 70 |  | bronze only |  |
| `source` | reference | varchar | 57.5% | 609 |  | bronze only |  |
| `specification_uri` | reference | varchar | 100.0% | 2,553 |  | bronze only |  |
| `startDate` | date | varchar | 41.9% | 441 |  | bronze only |  |
| `status` | status | varchar | 100.0% | 10 |  | mapped | status, status_raw |
| `status_uri` | status | varchar | 92.9% | 6 |  | bronze only |  |

## `au_nat_occurrences`

Geoscience Australia Mineral Occurrences (EarthResourceML-Lite). Geoscience Australia. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://services.ga.gov.au/gis/earthresource/ows (erl:MineralOccurrenceView)` (wfs); native id `identifier`.
- Rows: bronze 17,399; manifest 17,399; service count 17,399 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 2000 per request (catalogue)). field list from one GeoJSON feature: DescribeFeatureType imports its schema rather than listing fields.

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `@featureType` | kind | varchar | 100.0% | 1 |  | bronze only |  |
| `commodity` | commodity | varchar | 76.9% | 1,687 |  | mapped | commodities_raw, commodity_codes |
| `geologicHistory` | geology | varchar | 19.4% | 8 |  | bronze only |  |
| `hostGeologicUnit` | geology | varchar | 8.0% | 841 |  | bronze only |  |
| `hostGeologicUnit_uri` | geology | varchar | 8.0% | 841 |  | bronze only |  |
| `identifier` | identity | varchar | 100.0% | 17,399 |  | mapped | native_id |
| `mine_uri` | other | varchar | 15.2% | 2,640 |  | bronze only |  |
| `mineName` | identity | varchar | 15.2% | 2,544 |  | bronze only |  |
| `mineralDepositModel` | geology | varchar | 13.9% | 125 |  | bronze only |  |
| `mineralOccurrenceShape` | geology | varchar | 7.6% | 25 |  | bronze only |  |
| `mineralOccurrenceType` | kind | varchar | 100.0% | 3 |  | mapped | site_class_raw, status, status_raw |
| `mineralOccurrenceType_uri` | kind | varchar | 18.9% | 1,283 |  | bronze only |  |
| `name` | identity | varchar | 100.0% | 12,991 |  | mapped | name |
| `observationMethod` | workings | varchar | 100.0% | 3 |  | bronze only |  |
| `positionalAccuracy` | location | varchar | 67.6% | 17 |  | bronze only |  |
| `representativeAge_uri` | geology | varchar | 19.4% | 8 |  | bronze only |  |
| `representativeCommodity_uri` | commodity | varchar | 76.8% | 105 |  | bronze only |  |
| `representativeOlderAge_uri` | geology | varchar | 22.8% | 43 |  | bronze only |  |
| `representativeYoungerAge_uri` | geology | varchar | 22.8% | 43 |  | bronze only |  |
| `source` | reference | varchar | 100.0% | 49 |  | bronze only |  |
| `specification_uri` | reference | varchar | 100.0% | 17,399 |  | bronze only |  |

## `au_nsw_mineview`

NSW Mines (Geological Survey of NSW MineView). Geological Survey of NSW. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://gs.geoscience.nsw.gov.au/geoserver/ows (erl:MineView)` (wfs); native id `identifier`.
- Rows: bronze 13,811; manifest 13,811; service count 13,811 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 2000 per request (catalogue)). field list from one GeoJSON feature: DescribeFeatureType imports its schema rather than listing fields.

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `@featureType` | kind | varchar | 100.0% | 1 |  | bronze only |  |
| `identifier` | identity | varchar | 100.0% | 13,811 |  | mapped | native_id |
| `name` | identity | varchar | 85.0% | 10,622 |  | mapped | name |
| `observationMethod` | workings | varchar | 98.7% | 14 |  | bronze only |  |
| `positionalAccuracy` | location | varchar | 98.7% | 28 |  | bronze only |  |
| `source` | reference | varchar | 28.6% | 6 |  | bronze only |  |
| `specification_uri` | reference | varchar | 100.0% | 13,811 |  | bronze only |  |
| `status` | status | varchar | 77.4% | 7 |  | mapped | status, status_raw |
| `status_uri` | status | varchar | 77.4% | 6 |  | bronze only |  |

## `au_nt_modat`

Northern Territory Mineral Occurrences (MODAT). Northern Territory Geological Survey. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://geoscience.nt.gov.au/contents/prod/Downloads/Mineral_Deposits/MINERALOCCURRENCES_csv.zip` (csv_zip); native id `MODAT_ID`.
- Rows: bronze 3,461; manifest 3,461; service count 3,461 on 2026-12-13.
- Service description: reachable (one download, no paging).
- Download contains: `MINERALOCCURRENCES.csv`.

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| OREBODY_DEPTH | `DEPTH` | A1.8d | 752 | 21.7% | 752 | 20.0 | 120.0 | 1,300.0 |
| OREBODY_LENGTH | `LENGTH` | A1.8d | 1,503 | 43.4% | 1,503 | 100.0 | 600.0 | 13,000.0 |
| OREBODY_WIDTH | `WIDTH` | A1.8d | 1,436 | 41.5% | 1,436 | 2.5 | 50.0 | 43,891.0 |
| PRODUCTION_NOTE | `PROD_COMME` | A1.8d | 605 | 17.5% | 605 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `COM_MAJOR` | commodity | varchar | 100.0% | 58 |  | mapped | commodities_raw, commodity_codes |
| `COM_MINOR` | commodity | varchar | 28.8% | 143 |  | bronze only |  |
| `COMMENTS1` | description | varchar | 17.9% | 255 |  | mapped | description |
| `COMMENTS2` | description | varchar | 0.0% | 1 |  | bronze only |  |
| `COMMENTS3` | description | varchar | 0.0% | 0 |  | bronze only |  |
| `COX_CLASS` | kind | varchar | 60.8% | 41 |  | bronze only |  |
| `DEPTH` | dimension | varchar | 21.7% | 92 |  | proposed | OREBODY_DEPTH (A1.8d) |
| `DIP` | dimension | varchar | 37.6% | 49 |  | bronze only |  |
| `DIPDIRECTN` | other | varchar | 35.2% | 84 |  | bronze only |  |
| `EASTING` | location | varchar | 100.0% | 3,206 |  | mapped | geometry |
| `EON` | geology | varchar | 12.7% | 2 |  | bronze only |  |
| `ERA` | geology | varchar | 12.5% | 5 |  | bronze only |  |
| `GEOLPRVNCE` | geology | varchar | 26.2% | 39 |  | bronze only |  |
| `GEOLREGION` | geology | varchar | 100.0% | 32 |  | bronze only |  |
| `GRAINSIZE` | size | varchar | 50.4% | 9 |  | bronze only |  |
| `HOSTRELATN` | geology | varchar | 82.1% | 17 |  | bronze only |  |
| `LENGTH` | dimension | varchar | 43.4% | 132 |  | proposed | OREBODY_LENGTH (A1.8d) |
| `LOC_ACCURY` | location | varchar | 100.0% | 1 |  | bronze only |  |
| `LOC_DESC` | description | varchar | 12.0% | 216 |  | bronze only |  |
| `LOC_METHOD` | workings | varchar | 100.0% | 1 |  | bronze only |  |
| `MAP100` | location | varchar | 100.0% | 261 |  | bronze only |  |
| `MIN_CATGRY` | kind | varchar | 100.0% | 7 |  | bronze only |  |
| `MIN_FIELD` | location | varchar | 66.2% | 36 |  | bronze only |  |
| `MIN_METHOD` | workings | varchar | 34.3% | 6 |  | mapped | working_type, working_type_raw |
| `MINSTYLE1` | geology | varchar | 76.0% | 13 |  | bronze only |  |
| `MINSTYLE2` | geology | varchar | 19.7% | 8 |  | bronze only |  |
| `MODAT_ID` | identity | varchar | 100.0% | 3,461 |  | mapped | native_id |
| `MODEL` | geology | varchar | 84.5% | 39 |  | bronze only |  |
| `NAME` | identity | varchar | 100.0% | 3,439 |  | mapped | name |
| `NORTHING` | location | varchar | 100.0% | 3,271 |  | mapped | geometry |
| `OCCUR_SIZE` | size | varchar | 98.0% | 6 |  | proposed | size_class_raw (A1.4) |
| `OREBODYSHP` | other | varchar | 97.1% | 9 |  | bronze only |  |
| `ORECONTRL1` | geology | varchar | 72.1% | 10 |  | bronze only |  |
| `ORECONTRL2` | geology | varchar | 16.8% | 8 |  | bronze only |  |
| `PERIOD` | geology | varchar | 5.0% | 6 |  | bronze only |  |
| `PROD_COMME` | production | varchar | 17.5% | 438 |  | proposed | PRODUCTION_NOTE (A1.8d) |
| `STATUS` | status | varchar | 100.0% | 6 |  | mapped | status, status_raw |
| `WIDTH` | dimension | varchar | 41.5% | 108 |  | proposed | OREBODY_WIDTH (A1.8d) |
| `ZONE_MGA` | location | varchar | 100.0% | 2 |  | mapped | geometry |

## `au_qld_minocc`

Queensland Mines and Mineral Occurrences (MINOCC). Queensland Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development. Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/MiningResources/MapServer/12` (arcgis); native id `site_no`.
- Rows: bronze 21,380; manifest 21,380; service count 21,380 on 2026-12-13.
- Service description: reachable (resultOffset paging, at most 2000 per request).

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| DEPTH | `work_extent` | A1.8b | 10,340 | 48.4% | 10,340 | 6.0 | 37.8 | 2,015.0 |
| LENGTH | `work_extent` | A1.8b | 10,115 | 47.3% | 10,115 | 50.0 | 270.0 | 20,000.0 |
| REMEDIATION | `work_extent` | A1.8b | 131 | 0.6% | 131 |  |  |  |
| WIDTH | `work_extent` | A1.8b | 9,377 | 43.9% | 9,377 | 5.0 | 50.0 | 4,000.0 |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `all_commodities` | commodity | varchar | 99.9% | 1,468 |  | mapped | commodities_raw, commodity_codes |
| `contact` | operator | varchar | 100.0% | 1 |  | bronze only |  |
| `date_current` | date | bigint | 99.9% | 3,542 | -73,440,000,000 to 1,595,635,200,000 | bronze only |  |
| `date_recorded` | date | bigint | 100.0% | 3,355 | 210,384,000,000 to 4,086,547,200,000 | bronze only |  |
| `deposit_size` | size | varchar | 98.8% | 5 |  | proposed | size_class_raw (A1.4) |
| `easting` | location | bigint | 100.0% | 17,360 | 180,417 to 818,519 | bronze only |  |
| `explore_status` | status | varchar | 22.3% | 3 |  | bronze only |  |
| `exposure_type` | workings | varchar | 99.9% | 42 |  | mapped | working_type_raw |
| `group_code` | geology | varchar | 4.7% | 2 |  | bronze only |  |
| `group_name` | geology | varchar | 4.7% | 2 |  | bronze only |  |
| `latitude` | location | double | 100.0% | 21,127 | -29.0 to -10.1 | mapped | lat |
| `loc_accuracy` | location | bigint | 99.9% | 28 | 5 to 10,000 | mapped | coord_accuracy_m |
| `loc_method` | workings | varchar | 99.9% | 20 |  | bronze only |  |
| `longitude` | location | double | 100.0% | 21,155 | 138.0 to 153.5 | mapped | lon |
| `main_commodity` | commodity | varchar | 99.9% | 108 |  | bronze only |  |
| `main_commodity_code` | commodity | varchar | 99.9% | 108 |  | mapped | primary_commodity_code |
| `main_occur_size` | size | varchar | 98.1% | 5 |  | bronze only |  |
| `main_occur_size_def` | size | varchar | 98.1% | 100 |  | bronze only |  |
| `mine_status` | status | varchar | 99.9% | 4 |  | mapped | status, status_raw |
| `northing` | location | bigint | 100.0% | 17,691 | 6,788,589 to 8,885,471 | bronze only |  |
| `objectid` | identity | bigint | 100.0% | 21,380 | 1 to 21,380 | bronze only |  |
| `occur_name` | identity | varchar | 100.0% | 18,536 |  | mapped | name |
| `sheet_100_name` | location | varchar | 100.0% | 350 |  | bronze only |  |
| `sheet_100_no` | location | bigint | 100.0% | 350 | 6,551 to 9,643 | bronze only |  |
| `site_locality` | location | varchar | 99.7% | 16,092 |  | bronze only |  |
| `site_no` | identity | bigint | 100.0% | 21,380 | 0 to 612,491 | mapped | native_id |
| `site_type` | kind | varchar | 100.0% | 1 |  | bronze only |  |
| `work_extent` | workings | varchar | 54.8% | 9,361 |  | proposed | DEPTH (A1.8b), LENGTH (A1.8b), REMEDIATION (A1.8b), WIDTH (A1.8b) |
| `work_extent_comments` | workings | varchar | 5.6% | 1,115 |  | mapped | description |
| `zone` | location | bigint | 100.0% | 3 | 54 to 56 | bronze only |  |

## `au_sa_mindep`

SA Mines and Mineral Deposits (SARIG MINDEP). Geological Survey of South Australia, Department for Energy and Mining. Licence CC-BY-4.0 (inferred; redistribute True).

- Endpoint: `https://services.sarig.sa.gov.au/vector/mines_and_mineral_deposits/wfs (mines_and_mineral_deposits:all_mines_and_mineral_deposits)` (wfs); native id `mineral_deposit_no`.
- Rows: bronze 8,841; manifest 8,841; service count 8,865 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 2000 per request (catalogue)).

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| PRODUCTION_RECORDED | `db_production` | A1.8d | 2,316 | 26.2% | 2,322 |  |  |  |
| REFERENCE | `main_reference` | A1.8d | 6,715 | 75.9% | 6,747 |  |  |  |
| RESOURCE_RECORDED | `db_resource_reserve` | A1.8d | 958 | 10.8% | 981 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `commodity_species_code` | commodity | varchar | 99.6% | 3 |  | bronze only |  |
| `cox_and_singer_class` | kind | varchar | 62.5% | 45 |  | bronze only |  |
| `db_deposit_doc_image` | reference | varchar | 100.0% | 2 |  | bronze only |  |
| `db_deposit_file` | reference | varchar | 100.0% | 2 |  | bronze only |  |
| `db_deposit_image` | reference | varchar | 100.0% | 2 |  | bronze only |  |
| `db_excavation_image` | reference | varchar | 100.0% | 2 |  | bronze only |  |
| `db_production` | production | varchar | 100.0% | 2 |  | mapped | has_production, PRODUCTION_RECORDED (A1.8d) |
| `db_resource_reserve` | resource | varchar | 100.0% | 2 |  | mapped | has_resource, RESOURCE_RECORDED (A1.8d) |
| `dep_map_symbol` | location | varchar | 99.8% | 8 |  | bronze only |  |
| `deposit_commodities` | commodity | varchar | 99.8% | 798 |  | mapped | commodities_raw |
| `deposit_commodity_codes` | commodity | varchar | 99.8% | 798 |  | mapped | commodity_codes |
| `deposit_name` | identity | varchar | 100.0% | 8,239 |  | mapped | name |
| `deposit_synonyms` | identity | varchar | 64.6% | 4,438 |  | mapped | alt_names |
| `discovery_year` | date | bigint | 67.8% | 188 | 1,837 to 2,025 | mapped | discovery_year |
| `easting` | location | double | 100.0% | 8,744 | 210,121.0 to 796,626.6 | bronze only |  |
| `geochem_association` | geology | varchar | 25.3% | 940 |  | bronze only |  |
| `geological_province` | geology | varchar | 73.4% | 76 |  | bronze only |  |
| `horiz_accuracy` | location | bigint | 99.9% | 35 | 1 to 20,000 | mapped | coord_accuracy_m |
| `host_lithology` | geology | varchar | 49.9% | 141 |  | bronze only |  |
| `host_lithology_code` | geology | varchar | 49.9% | 141 |  | bronze only |  |
| `host_map_symbol` | geology | varchar | 49.0% | 434 |  | bronze only |  |
| `host_strat_name` | geology | varchar | 49.9% | 467 |  | bronze only |  |
| `latitude` | location | double | 100.0% | 8,788 | -38.1 to -26.0 | mapped | lat |
| `local_ore_control` | geology | varchar | 49.0% | 12 |  | bronze only |  |
| `local_ore_control_comments` | description | varchar | 5.2% | 355 |  | bronze only |  |
| `longitude` | location | double | 100.0% | 8,788 | 128.7 to 141.5 | mapped | lon |
| `main_reference` | reference | varchar | 76.3% | 2,213 |  | proposed | REFERENCE (A1.8d) |
| `major_commodity_code` | commodity | varchar | 99.7% | 115 |  | mapped | primary_commodity_code |
| `mindep_class_code` | kind | varchar | 99.8% | 4 |  | mapped | site_class_raw |
| `mineral_deposit_no` | geology | bigint | 100.0% | 8,801 | 17 to 11,926 | mapped | native_id |
| `northing` | location | double | 100.0% | 8,775 | 5,787,721 to 7,123,802 | bronze only |  |
| `operation_type` | workings | varchar | 62.9% | 5 |  | mapped | working_type, working_type_raw |
| `ore_lithology` | geology | varchar | 98.0% | 182 |  | bronze only |  |
| `ore_lithology_code` | geology | varchar | 98.0% | 182 |  | bronze only |  |
| `ore_map_symbol` | geology | varchar | 96.2% | 551 |  | bronze only |  |
| `ore_strat_name` | geology | varchar | 98.0% | 610 |  | bronze only |  |
| `regional_ore_control` | geology | varchar | 7.8% | 477 |  | bronze only |  |
| `site_comments` | description | varchar | 18.2% | 1,255 |  | bronze only |  |
| `size_type_value` | size | varchar | 99.0% | 5 |  | proposed | size_class_raw (A1.4) |
| `source_centre` | reference | varchar | 65.2% | 2,397 |  | bronze only |  |
| `source_map_title` | reference | varchar | 50.2% | 2,113 |  | bronze only |  |
| `status_type_value` | status | varchar | 99.4% | 10 |  | mapped | status, status_raw |
| `summary_description` | description | varchar | 99.3% | 8,447 |  | mapped | description |
| `svy_method_horiz` | workings | varchar | 100.0% | 16 |  | bronze only |  |
| `zone` | location | bigint | 100.0% | 3 | 52 to 54 | bronze only |  |

## `au_tas_minocc`

Tasmania Mineral Occurrences (Mineral Resources Tasmania). Mineral Resources Tasmania, Department of State Growth (Tasmania). Licence CC-BY-3.0-AU (inferred; redistribute True).

- Endpoint: `https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Mineral_Occurrences/MapServer/0` (arcgis); native id `DEPOSIT_ID`.
- Rows: bronze 8,301; manifest 8,301; service count 8,301 on 2026-12-13.
- Service description: reachable (resultOffset paging, at most 2000 per request).

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| DETAIL_URL | `DETAILS` | A1.8d | 8,298 | 99.9% | 8,301 |  |  |  |
| REFERENCE | `REPORT_REFERENCES` | A1.8d | 4,317 | 52.0% | 11,922 |  |  |  |
| RESOURCE_RECORDED | `RESOURCES` | A1.8d | 377 | 4.5% | 377 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `ALIAS` | identity | varchar | 14.8% | 1,199 |  | mapped | alt_names |
| `COMMODITIES` | commodity | varchar | 99.6% | 377 |  | mapped | commodities_raw, commodity_codes |
| `COMMODITY_CATEGORY` | commodity | varchar | 100.0% | 8 |  | bronze only |  |
| `DATA_METALLOGENICA` | geology | varchar | 6.2% | 2 |  | bronze only |  |
| `DEPOSIT_ID` | identity | bigint | 100.0% | 8,298 | 1 to 16,786 | mapped | native_id |
| `DEPOSIT_NAME` | identity | varchar | 100.0% | 4,649 |  | mapped | name |
| `DEPOSIT_SIZE` | size | varchar | 95.7% | 6 |  | proposed | size_class_raw (A1.4) |
| `DEPOSIT_TYPE` | kind | varchar | 100.0% | 5 |  | mapped | site_class_raw |
| `DESCRIPTION` | description | varchar | 44.1% | 2,959 |  | mapped | description |
| `DETAILS` | reference | varchar | 100.0% | 8,298 |  | proposed | DETAIL_URL (A1.8d) |
| `DIP` | dimension | varchar | 1.9% | 51 |  | bronze only |  |
| `EXPLORATION_TYPE` | kind | varchar | 56.3% | 33 |  | bronze only |  |
| `EXTRACTABILITY` | other | varchar | 32.2% | 5 |  | bronze only |  |
| `FORM` | geology | varchar | 53.6% | 66 |  | bronze only |  |
| `GANGUE` | geology | varchar | 22.6% | 622 |  | bronze only |  |
| `GENETIC` | geology | varchar | 36.4% | 41 |  | bronze only |  |
| `GID` | identity | bigint | 100.0% | 8,301 | 1 to 8,301 | bronze only |  |
| `HOST_AGE` | geology | varchar | 50.9% | 98 |  | bronze only |  |
| `LITHOLOGY` | geology | varchar | 71.9% | 647 |  | bronze only |  |
| `LITHOSTRATIGRAPHY` | geology | varchar | 48.9% | 334 |  | bronze only |  |
| `LOCALITY` | location | varchar | 83.4% | 3,394 |  | bronze only |  |
| `LOCATION_ACCURACY` | location | bigint | 99.0% | 12 | -999 to 5,000; -999 x89 | mapped | coord_accuracy_m |
| `LOCATION_METHOD` | workings | varchar | 16.6% | 8 |  | bronze only |  |
| `MINERALAGE` | geology | varchar | 52.6% | 35 |  | bronze only |  |
| `OPERATIONAL_STATUS` | status | varchar | 98.9% | 9 |  | mapped | status, status_raw |
| `ORE_DESCRIPTION` | description | varchar | 0.4% | 30 |  | bronze only |  |
| `ORE_GENESIS` | geology | varchar | 0.2% | 18 |  | bronze only |  |
| `OUTCROPS` | geology | varchar | 6.7% | 2 |  | bronze only |  |
| `PARENT_ID` | identity | bigint | 23.2% | 168 | 2 to 16,584 | bronze only |  |
| `REPORT_REFERENCES` | reference | varchar | 52.0% | 2,596 |  | proposed | REFERENCE (A1.8d) |
| `RESOURCES` | resource | varchar | 100.0% | 2 |  | proposed | RESOURCE_RECORDED (A1.8d) |
| `RL` | dimension | double | 6.8% | 155 | -135.0 to 1,050.0 | bronze only |  |
| `RL_ACC` | other | bigint | 6.8% | 7 | 2 to 20,000 | bronze only |  |
| `STATUS_DATE` | date | bigint | 31.3% | 1,057 | -55,773,395,356,000 to 32,995,432,800,000 | bronze only |  |
| `STRIKE` | dimension | varchar | 11.4% | 261 |  | bronze only |  |
| `TESTS` | other | varchar | 17.5% | 26 |  | bronze only |  |
| `TYPE` | kind | varchar | 100.0% | 6 |  | mapped | working_type_raw |
| `USES` | other | varchar | 33.6% | 193 |  | bronze only |  |
| `WEATHERED` | geology | varchar | 4.8% | 2 |  | bronze only |  |

## `au_vic_mineralp`

Victoria Mineral Points (1:1,000,000). Department of Energy, Environment and Climate Action (Victoria). Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://opendata.maps.vic.gov.au/geoserver/wfs (open-data-platform:mineralp)` (wfs); native id `mineralid`.
- Rows: bronze 620; manifest 620; service count 620 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 5000 per request (catalogue)).

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `commdsc` | commodity | varchar | 99.7% | 93 |  | mapped | commodities_raw |
| `commdsc1` | commodity | varchar | 99.7% | 48 |  | bronze only |  |
| `commgrp` | commodity | varchar | 99.7% | 33 |  | bronze only |  |
| `commod` | commodity | varchar | 100.0% | 93 |  | mapped | commodity_codes |
| `commod1` | commodity | varchar | 99.7% | 48 |  | bronze only |  |
| `commty1` | commodity | varchar | 99.7% | 4 |  | bronze only |  |
| `commtyd1` | commodity | varchar | 99.7% | 4 |  | bronze only |  |
| `datum` | location | varchar | 100.0% | 1 |  | bronze only |  |
| `easting` | location | bigint | 100.0% | 577 | 234,312 to 766,120 | bronze only |  |
| `gapkg` | other | bigint | 100.0% | 1 | 0 to 0 | bronze only |  |
| `gedisno` | other | varchar | 99.2% | 274 |  | bronze only |  |
| `gppkg` | other | bigint | 100.0% | 1 | 0 to 0 | bronze only |  |
| `gtpkg` | other | bigint | 100.0% | 1 | 0 to 0 | bronze only |  |
| `locacc` | other | bigint | 100.0% | 3 | 1 to 3 | bronze only |  |
| `locaccd` | other | varchar | 100.0% | 3 |  | bronze only |  |
| `mapno` | location | bigint | 100.0% | 94 | 7,121 to 8,823 | bronze only |  |
| `mineralid` | geology | varchar | 100.0% | 620 |  | mapped | native_id |
| `name` | identity | varchar | 100.0% | 568 |  | mapped | name |
| `northing` | location | bigint | 100.0% | 587 | 5,689,184 to 6,194,478 | bronze only |  |
| `rescla` | size | varchar | 98.2% | 5 |  | bronze only |  |
| `resclad` | size | varchar | 98.1% | 4 |  | mapped | site_class_raw, status, status_raw, size_class_raw (A1.4) |
| `rescladf` | size | varchar | 98.1% | 4 |  | bronze only |  |
| `zone` | location | bigint | 100.0% | 2 | 54 to 55 | bronze only |  |

## `au_vic_minsite`

Victoria Mines and Mineral Occurrence Sites (MINSITE). Department of Energy, Environment and Climate Action (Victoria). Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://opendata.maps.vic.gov.au/geoserver/wfs (open-data-platform:minsite)` (wfs); native id `siteid`.
- Rows: bronze 18,794; manifest 18,794; service count 18,794 on 2026-12-13.
- Service description: reachable (startIndex paging, sorted by the native id, 5000 per request (catalogue)).

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| DEPTH | `depth` | A1.8b | 2,785 | 14.8% | 2,785 | 45.7 | 152.4 | 1,120.0 |
| LENGTH | `minedleng` | A1.8b | 824 | 4.4% | 824 | 213.4 | 1,400.0 | 10,627.0 |
| PRODUCTION | `gold_ore_t`, `prod` | A1.8b | 3,991 | 21.2% | 6,946 | 0.5 | 4,598.0 | 100,000,000 |
| REFERENCE | `plan_nos`, `ref_ids` | A1.8b | 18,710 | 99.6% | 59,372 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `adit` | workings | varchar | 4.7% | 2 |  | bronze only |  |
| `ai_symbol` | location | bigint | 100.0% | 11 | 0 to 925 | bronze only |  |
| `audintrend` | date | bigint | 100.0% | 37 | 0 to 340 | bronze only |  |
| `av_symbol` | location | varchar | 0.0% | 1 |  | mapped | status, status_raw |
| `datum` | location | varchar | 100.0% | 1 |  | bronze only |  |
| `decline` | workings | varchar | 0.1% | 2 |  | bronze only |  |
| `dep_style` | geology | varchar | 82.9% | 11 |  | bronze only |  |
| `dep_ty_gen` | other | varchar | 100.0% | 5 |  | bronze only |  |
| `dep_ty_sp` | other | varchar | 57.1% | 25 |  | bronze only |  |
| `depth` | dimension | double | 100.0% | 736 | -999.0 to 1,120.0; -999 x15,593 | proposed | DEPTH (A1.8b) |
| `dredging` | workings | varchar | 0.3% | 2 |  | bronze only |  |
| `easting` | location | double | 100.0% | 17,864 | 230,638.0 to 767,399.0 | bronze only |  |
| `elev_acc` | location | bigint | 100.0% | 4 | 0 to 25 | bronze only |  |
| `elev_gl` | location | bigint | 100.0% | 56 | -999 to 8,125; -999 x239 | bronze only |  |
| `elev_meth` | workings | varchar | 99.7% | 4 |  | bronze only |  |
| `feat_type` | kind | varchar | 100.0% | 7 |  | bronze only |  |
| `feature` | kind | varchar | 100.0% | 1 |  | bronze only |  |
| `field_name` | location | varchar | 79.2% | 374 |  | bronze only |  |
| `gold_ore_t` | production | bigint | 100.0% | 1,684 | 0 to 8,000,000 | proposed | PRODUCTION (A1.8b) |
| `gold_p_gms` | production | bigint | 100.0% | 2,184 | 0 to 46,023,366 | bronze only |  |
| `host_lith` | geology | varchar | 42.1% | 263 |  | bronze only |  |
| `in_situ` | workings | varchar | 0.0% | 2 |  | bronze only |  |
| `latitude` | location | double | 100.0% | 17,880 | -38.9 to -34.1 | bronze only |  |
| `locn_acc` | location | bigint | 100.0% | 10 | -999 to 1,000; -999 x1,770 | bronze only |  |
| `locn_meth` | workings | varchar | 100.0% | 18 |  | bronze only |  |
| `longitude` | location | double | 100.0% | 17,880 | 141.0 to 149.9 | bronze only |  |
| `map100` | location | varchar | 100.0% | 108 |  | bronze only |  |
| `map25` | location | varchar | 100.0% | 916 |  | bronze only |  |
| `map250` | location | varchar | 100.0% | 24 |  | bronze only |  |
| `map50` | location | varchar | 100.0% | 347 |  | bronze only |  |
| `mi_symbol` | location | varchar | 0.0% | 1 |  | bronze only |  |
| `min_ass` | other | varchar | 69.7% | 541 |  | bronze only |  |
| `mine_name` | identity | varchar | 100.0% | 10,699 |  | mapped | name |
| `mine_size` | size | double | 100.0% | 2,471 | -1.0 to 6,929,012,580 | bronze only |  |
| `mine_type` | kind | varchar | 100.0% | 4 |  | mapped | site_class_raw |
| `minedleng` | dimension | double | 100.0% | 259 | -999.0 to 10,627.0; -999 x16,607 | proposed | LENGTH (A1.8b) |
| `miningmeth` | workings | varchar | 56.8% | 25 |  | mapped | working_type_raw |
| `northing` | location | double | 100.0% | 17,870 | 5,696,364 to 6,224,050 | bronze only |  |
| `open_cut` | workings | varchar | 7.2% | 2 |  | bronze only |  |
| `ore` | production | varchar | 16.3% | 2,101 |  | bronze only |  |
| `ore_d` | geology | bigint | 100.0% | 71 | -999 to 90; -999 x16,366 | bronze only |  |
| `ore_dd` | geology | bigint | 100.0% | 261 | -999 to 357; -999 x16,538 | bronze only |  |
| `ore_units` | production | varchar | 24.7% | 15 |  | bronze only |  |
| `plan_nos` | reference | varchar | 52.6% | 2,204 |  | proposed | REFERENCE (A1.8b) |
| `plottype` | kind | varchar | 12.7% | 12 |  | bronze only |  |
| `pri_comm` | commodity | varchar | 99.9% | 187 |  | mapped | commodities_raw |
| `prod` | production | varchar | 24.7% | 2,283 |  | proposed | PRODUCTION (A1.8b) |
| `prod_comm` | production | varchar | 24.7% | 43 |  | proposed | PRODUCTION (A1.8b) |
| `prod_units` | production | varchar | 24.7% | 5 |  | proposed | PRODUCTION (A1.8b) |
| `project` | other | varchar | 100.0% | 50 |  | bronze only |  |
| `ref_ids` | reference | varchar | 99.6% | 5,405 |  | proposed | REFERENCE (A1.8b) |
| `rot_angle` | location | bigint | 100.0% | 263 | 0 to 358 | bronze only |  |
| `sec_comm` | commodity | varchar | 3.1% | 125 |  | bronze only |  |
| `shaft` | workings | varchar | 46.6% | 2 |  | bronze only |  |
| `site_type` | kind | varchar | 100.0% | 1 |  | bronze only |  |
| `siteid` | identity | bigint | 100.0% | 18,794 | 361,023 to 1,019,644 | mapped | native_id |
| `size_cat` | size | varchar | 100.0% | 4 |  | proposed | size_class_raw (A1.4) |
| `sluicing` | workings | varchar | 0.8% | 2 |  | bronze only |  |
| `zone` | location | bigint | 100.0% | 2 | 54 to 55 | bronze only |  |

## `au_wa_minedex`

WA MINEDEX mines and mineral deposits. Department of Energy, Mines, Industry Regulation and Safety (Western Australia). Licence CC-BY-4.0 (confirmed; redistribute True).

- Endpoint: `https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer/0` (arcgis); native id `site_code`.
- Rows: bronze 48,589; manifest 48,589; service count 48,589 on 2026-12-13.
- Service description: reachable (resultOffset paging, at most 10000 per request).

Proposed attributes on the committed bronze:

| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| DETAIL_URL | `web_link` | A1.8d | 48,589 | 100.0% | 48,589 |  |  |  |

| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |
|---|---|---|---:|---:|---|---|---|
| `commodity` | commodity | varchar | 100.0% | 12 |  | bronze only |  |
| `confidenti` | other | varchar | 100.0% | 1 |  | bronze only |  |
| `extract_da` | date | bigint | 100.0% | 1 | 1,796,860,800,000 to 1,796,860,800,000 | bronze only |  |
| `gid` | identity | bigint | 100.0% | 48,589 | 14,669,213 to 14,717,801 | bronze only |  |
| `latitude` | location | double | 100.0% | 43,031 | -35.1 to -10.4 | bronze only |  |
| `longitude` | location | double | 100.0% | 41,131 | 105.7 to 129.0 | bronze only |  |
| `oid` | identity | bigint | 100.0% | 48,589 | 1 to 48,589 | bronze only |  |
| `point_conf` | other | varchar | 100.0% | 1 |  | bronze only |  |
| `proj_code` | identity | varchar | 88.2% | 4,911 |  | bronze only |  |
| `proj_title` | identity | varchar | 88.2% | 4,911 |  | bronze only |  |
| `short_name` | identity | varchar | 100.0% | 38,623 |  | bronze only |  |
| `site_code` | identity | varchar | 100.0% | 48,589 |  | mapped | native_id |
| `site_commo` | commodity | varchar | 99.9% | 1,852 |  | mapped | commodities_raw, commodity_codes |
| `site_stage` | status | varchar | 100.0% | 6 |  | mapped | status, status_raw |
| `site_sub_t` | workings | varchar | 100.0% | 38 |  | mapped | working_type_raw |
| `site_title` | identity | varchar | 100.0% | 48,589 |  | mapped | name |
| `site_type_` | kind | varchar | 100.0% | 9 |  | mapped | site_class_raw |
| `target_com` | commodity | varchar | 99.9% | 50 |  | bronze only |  |
| `web_link` | reference | varchar | 100.0% | 48,589 |  | proposed | DETAIL_URL (A1.8d) |

## Published but not fetched: related tables and layers (survey of 2026-12-13, from attributes-proposed/related.yaml)

| Publisher | Table or layer | Endpoint | Rows | Pages | Joins to | Attributes | Licence | State |
|---|---|---|---:|---|---|---|---|---|
| Geological Survey of NSW | Mineral occurrence deposit class (MetIndEx derivative) | `https://public-gs.geoscience.nsw.gov.au/geoserver/ows mineral-occurrence:mineral_occurrence_deposit_class` | 30,898 | WFS startIndex/count (8,000 per page tested; CountDefault 1,000,000) | occurrence_id = last segment of au_nsw_mineview identifier: 13,802 of 13,811 match | depth 2,765; length 2,908; width 2,780 (matched mines; unit not stated); description_workings 4,031; deposit_size 13,802; production text 3,627; resources text 609; operation 399; references 9,698; reports 5,257 | CC BY (data.nsw.gov.au nsw-mineral-occurrences, confirmed); WFS capabilities CC-BY-4.0 | reachable |
| Geological Survey of NSW | erl:CommodityResourceView | `https://gs.geoscience.nsw.gov.au/geoserver/ows erl:CommodityResourceView` | 33,846 | startIndex/count, 10,000 per page | mine_uri = MineView specification_uri: 13,253 mines | commodity and rank only; no tonnage or grade despite the name | CC-BY-4.0 (WFS capabilities) | reachable |
| Queensland (DNRMMRRD) | AbandonedMines mine openings (layer 45) | `https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/45` | 10,439 | resultOffset, 2,000 per request | minocc_id = au_qld_minocc site_no: 1,501 of 1,539 distinct ids; 8,038 openings link (A1.3 handoff) | feature_type (vertical shaft 8,272, portal 804, inclined shaft 279), rem_status (not remediated 7,649, remediated 2,749); no depth | CC BY 4.0 per the service's own metadata page (A1.3 handoff); the survey found only a copyright line on the layer JSON: recheck in A1.3b | in progress: geometry requests fail for objectid 1210 to 9554 (A1.3); attributes reachable |
| Queensland (DNRMMRRD) | AbandonedMines shallow workings, pits, tailings, mineral material, openings areas (layers 65, 70, 75, 85, 90, 95, 105, 110) | `https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/{65,70,75,85,90,95,105,110}` | 3,090 | resultOffset, 2,000 per request | minocc_id on part of each layer (1,701 distinct ids across all layers, 1,647 match site_no) | feature subtype (shallow pit, trench, costean, adit, decline, tailings), rehabilitation state and year; no depth | as layer 45 | reachable |
| Geological Survey of Queensland | Queensland mineral occurrence database (ds000004 zip) | `https://geoscience.data.qld.gov.au/data/dataset/009faa84-8267-4ce7-a6a7-36073cd5f797/resource/fdc7b7ff-1d86-4672-ab16-8b354ed6d302/download/queensland-mineral-occurrence-data.zip` |  | one download (44.6 MB) | site_no (stated by the record, not tested); production and resources for the QMIN major-mine group (696 sites flagged group_code QMIN in bronze) | historic and current production and resources, references and history (record notes) | CC BY (GSQ Open Data Portal record ds000004) | in progress: the download answered HTTP 202 with a web-application-firewall challenge from the cloud; not retried. Next: one plain request from a GitHub Actions runner, then the drafted GSQ email (D65) |
| Queensland (DNRMMRRD) | Abandoned mine remediation projects (CSV) | `https://www.data.qld.gov.au/dataset/abandoned-mine-remediation-projects` | 25 | one download | none (name and coordinates only) | project status, date of abandonment, mining type | CC BY 4.0 (data.qld.gov.au record) | reachable |
| DEMIRS (WA) | MINEDEX relational extract (CSV zip, nine tables) | `https://dasc.dmirs.wa.gov.au/ product MINEDEX, file 3981 (Minedex_GDA2020_CSV.zip, 20.5 MB)` | 74,644 | one download | SiteCode = au_wa_minedex site_code (all 48,589 bronze sites present); ProjectCode = proj_code | ResourceEstimates 74,644 rows on 5,034 sites (tonnage, grade, category, contained metal); SiteProduction 27,606 rows on 11,998 sites (1851 to 2002; cumulative, quarterly or annual); Projects 6,161 and ProjectsOwners 8,541 (current holders; 950 individuals); SiteTenements 87,574 (grant and expiry dates); SiteNotes 115,335 free-text notes (5,558 sites mention depth or a shaft) | CC BY 4.0 (catalogue record minedex-dmirs-001 and Licence_CCBY4.pdf inside the zip) | reachable |
| DEMIRS (WA) | WABMINES abandoned mine features (A1.3 au_wa_wabmines) | `https://dasc.dmirs.wa.gov.au/download/File/4011` | 192,523 | one download | none by key: its SITE_CODE matches no MINEDEX site_code; A1.3 links by nearest site within 250 m | LENGTH and WIDTH numeric metres on about 141,000 rows (-9999 = none), HEIGHT 20,541, DEPTH as seven text bands | CC BY 4.0 | built as features (A1.3); dimensions not yet in silver |
| Geoscience Australia | ama:ReservesAndResources | `https://services.ga.gov.au/gis/earthresource/ows ama:ReservesAndResources` | 19,849 | one request (service default 1,000,000) | ENO: 2,600 of 4,324 au_nat_deposits; 1,359 au_nat_mineview | tonnage, grade, resource category, record date, reference; a time series per deposit, zone and commodity | CC BY 4.0 (service capabilities, confirmed) | reachable |
| Geoscience Australia | ama:MineralDepositsSizes | `https://services.ga.gov.au/gis/earthresource/ows ama:MineralDepositsSizes` | 3,994 | one request | ENO: 1,796 au_nat_deposits | deposit size class per commodity, resource and ore tonnage, grade | CC BY 4.0 (service capabilities) | reachable |
| Geoscience Australia | er:MiningActivity | `https://services.ga.gov.au/gis/earthresource/ows er:MiningActivity` | 520 | one request; nested EarthResourceML JSON | deposit and associatedMine hrefs ending in ENO: 331 au_nat_deposits | ore and product tonnes, grade, activity period (to 2013; begin 1900-01-01 marks a cumulative total) | CC BY 4.0 (service capabilities) | reachable |
| Geoscience Australia | ama:MineralDepositTemporalControls | `https://services.ga.gov.au/gis/earthresource/ows ama:MineralDepositTemporalControls` | 989 | one request | DEPOSIT_ENO: 680 au_nat_deposits | endowment tonnage, contained metal and grade per commodity, citations and DOIs | CC BY 4.0 (service capabilities) | reachable |
| Geological Survey of South Australia | Contained resource (10 layers) and contained reserve (7 non-empty layers) | `https://services.sarig.sa.gov.au/vector/mines_and_mineral_deposits/wfs mines_and_mineral_deposits:{copper,gold,iron,kaolin,lead,molybdenum,nickel,silver,uranium,zinc}_contained_resource and _contained_reserve` | 355 | one request per layer | mineral_deposit_no: 261 resource deposits and 26 reserve deposits, all in bronze | estimate date (1908 to 2024), JORC type, class, ore tonnage and unit, contained product, grade and unit, cut-off, reference | CC-BY-4.0 in the SARIG catalogue licence field (mesac743, mesac194, per-commodity records) | reachable |
| Department for Energy and Mining (SA) | South Australia mining projects (major mines, major quarries, developing projects) | `https://services.sarig.sa.gov.au/vector/south_australia_mining_projects/wfs (3 layers)` | 110 | one request per layer | mineral_deposit_no / mineral_deposit_number: 107 of 110 rows, all in bronze | operating_company 109, asx_code, mining_start_date, production and resource summaries | CC BY (data.sa.gov.au south-australian-major-mines-quarries) | reachable |
| Geological Survey of South Australia | MINDEP deposit detail page | `https://minerals.sarig.sa.gov.au/MineralDepositDetails.aspx` |  | one page per deposit | deposit number (query parameter not found in five plain tries) | details, geology, commodities, references, history, documents | CC BY 3.0 AU (search page footer) | in progress: parameter name unknown; pid.sarig.sa.gov.au/mindep/<no> answers 303 (not followed). A DETAIL_URL pattern can be built once the PID target is read |
| DEECA / Geological Survey of Victoria | Former mining features on Crown land (FMQF) | `https://opendata.maps.vic.gov.au/geoserver/wfs open-data-platform:former_mining_features_crown` | 258,524 | startIndex/count, 5,000 per page | fdsetname MINSITE rows (10,225) key fdsetkeyv = siteid; LiDAR rows (224,185) have no site key | feature type (shaft, adit, open stope, pit) and depth on the LiDAR rows; the MINSITE-copied rows carry a constant depth 5 (unusable) | CC BY (data.vic.gov.au fmqf-features-on-crown-land) | reachable; polygons (A1.3 open item 2) |
| DEECA / Geological Survey of Victoria | GSV reference titles for MINSITE ref_ids | `https://gsv.vic.gov.au/SearchAssistant2/search?q=reference_id:<id>` |  | per reference | ref_ids (18,710 sites) | reference title, author, year | not read | in progress: the page is a script application whose API call carries an embedded credential, which is not used (D65); next: ask GSV for a reference export |
| Mineral Resources Tasmania | ERL_COMMODITYRESOURCEVIEW (MRT_AGSON layer 1) | `https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/MRT_AGSON/MapServer/1` | 9,997 | resultOffset, 2,000 per request | trailing number of MINE_URI = au_tas_minocc DEPOSIT_ID: all 7,513 distinct mines | TOTALRESOURCES 790 and TOTALRESERVES 164 as text ('9540000 t of ore, at 34.9 percent (%)'), category, JORC or not | CC BY 3.0 AU (service iteminfo licenseInfo, same publisher service family; the Mineral_Occurrences iteminfo states it) | reachable |
| Mineral Resources Tasmania | DocumentIndex (Map_Indexes layer 22) | `https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Map_Indexes/MapServer/22` | 12,959 | resultOffset, 2,000 per request | REPORT_NO = REPORT_REFERENCES tokens: 2,051 of 3,412 distinct tokens; 3,724 of 4,321 sites have one | report title, date, detail URL (the report pages answer a challenge) | CC BY 3.0 AU (service iteminfo), to confirm per service | reachable |
| Mineral Resources Tasmania | Historic Mining Leases (Tenements_Land_Management layer 6) | `https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Tenements_Land_Management/MapServer/6` | 8,137 | resultOffset, 2,000 per request | none by key; polygons, spatial join only | OWNER, GRANTED, EXPIRED (lease dates, not mine dates) | CC BY 3.0 AU (service iteminfo), to confirm | reachable |
| Northern Territory Geological Survey | MODAT full database (DIP003-MODAT.zip, Modat.accdb) | `https://geoscience.nt.gov.au/gemis/ntgsjspui/handle/1/81745 (bitstream 10d92148-cc19-4ca2-86a8-3e6e71391e32, 14.6 MB)` | 6,071 | one download | Deposit_Id = MODAT_ID: 3,377 of 3,461 bronze ids | production 1,160 periods (ore amount, grade, contained metal); resources 972; reserves 215; citations 6,071 on 2,389 deposits (title, year, authors); Mine_Workings_Description 534; Opencut_Length/Width/Depth about 670 (real workings dimensions) | CC BY 4.0 (GEMIS record) | reachable; needs an Access reader (mdbtools or a pure-Python reader), a dependency decision for the lead |
