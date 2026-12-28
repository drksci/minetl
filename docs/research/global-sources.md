# A US and a European source for minetl

**Status:** research, 2026-12-21. Asked by the owner: "suggest adding a US and European (Czech maybe)", and
"somewhere with lots of mines anyway, so we can ensure our schemas and ontology work well with other
regional data". The point is to test minetl's schemas, ontology and identifiers on another country's data
before the Australian design sets hard. Marks: [T] counted or read from the source here on 2026-12-21,
[R] read in the publisher's documentation, [U] not verified.

Delivered with this note (D165): catalogue entries in `catalog/sources/us.yaml` and `cz.yaml`; mapping
stubs in `catalog/mappings/`; the `legal_category` vocabulary, approved and live; other proposed terms and
attributes in `catalog/ontology/proposed/global-sources.yaml`; slices S3 and S4 in [BACKLOG.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/BACKLOG.md).

## Recommendation

| | Choice | Why | Slice |
|---|---|---|---|
| **US** | `us_usgs_usmin`: USGS consolidated prospect- and mine-related features from historical topographic maps (2025) | the largest open mine-feature set anywhere we looked: 597,612 points and polygons across 50 states, with 53 feature types; CC0; covers 1886 to 2006, so its features are mostly the abandoned ones minetl is about | S3 |
| **Europe** | `cz_cgs_dulni_dila`: Czech Geological Survey register of mine workings (důlní díla) | 30,966 workings with name, legal category, kind, cross-section, collar size, depth or length, end of working, commodity, custodian, elevation and archive references, all in Czech, in S-JTSK; CC BY 4.0 stated in the service itself; a plain ArcGIS and WFS service that answered every request | S4 |

**Runners-up, catalogued as `planned` with no slice yet:** `us_usgs_mrds` (304,632 records, the richest
attributes in the US, frozen since 2011), `cz_cgs_poddolovana_uzemi` (5,674 undermined areas, which 20,526
of the workings already point to), `cz_cgs_loziska` (2,592 registered deposits) and `cz_cgs_ulozna_mista`
(7,226 mining-waste sites; licence inferred, not stated in the service). MRDS should follow S4: it is the
US *register* where USMIN is the US *features*, and SPEC-INGEST section 14 already maps it on paper.

**Why USMIN before MRDS.** The owner's first criterion is many sites and many kinds of feature. USMIN has
twice MRDS's rows, 53 feature types against MRDS's single site record, and it is maintained (versions in
2016, 2023 and 2025); MRDS is frozen (its metadata: last edition 2016-03-15, "None planned"). MRDS wins on attributes (status, commodities, production
years, host rock, record grade), and those test the site side of the ontology, which the Australian
sources already exercise. USMIN tests the feature side, which is thinner today (`attributes.yaml` has
nineteen feature attributes, none of them a name or a date).

**Why Czechia is a good European test.** It has a national register of individual workings, not only
deposits: few European countries publish that openly. Its data are in a non-English language with
diacritics, in a national projected CRS with negative coordinates, with medieval-to-present dates written
as centuries, a legal category that differs from physical state, and a Geofond archive key on half the
rows. Every one of those is something the Australian sources do not test.

## Comparison

### United States

| Source | Publisher | Protocol and format | Size | Records | Feature types | Cadence | Licence | Redistribution | CRS | Access from here |
|---|---|---|---|---|---|---|---|---|---|---|
| **USMIN consolidated** (doi 10.5066/P9TAALR6) | USGS GGGSC | ScienceBase file download (geodatabase, shapefile) | about 150 MB for v10 [T HEAD]; consolidated not measured | 597,612 [R] | 53 (v10 domain) [R] | irregular; v10 2023, consolidated 2025 | CC0 1.0 [R release page] | yes | WGS 84 (from NAD27 maps) [R] | ScienceBase JSON timed out, then 502; the v10 file URL answered |
| USMIN v10 (doi 10.5066/F78W3CHG) | USGS | same | 149,254,907 bytes [T] | 571,117 points + 154,573 polygons [R] | 53 | superseded | public domain [R] | yes | WGS 84 | file plain |
| USMIN WFS | USGS | WFS 1.1.0, layers `points`, `polygons`; state KMZ | n/a | 429,024 + 50,203 [T] | 53 | an older version | none stated [T capabilities] | yes | EPSG:4326 | plain |
| **MRDS** | USGS | CSV zip; WFS 1.1.0 `mrds`; 35-table relational form | 25,791,223 bytes zip, 137 MB CSV [T] | 304,632 rows, 46 columns [T]; 266,599 in the US | one record per site; `dev_stat` 6 values, `oper_type` 11 | frozen ("None planned"); file of 2022-08 | public domain; metadata "Use_Constraints: none" [T] | yes | WGS 84 [R] | plain |
| e-AMLIS | OSMRE (Interior) | web application; guest login; no documented bulk export [R search] | n/a | not measured | problem types (portals, vertical openings, highwalls) [R] | continuous | US federal work; not stated | unknown | n/a | TLS chain failed to verify from here (curl and WebFetch) |
| State AML inventories (e.g. Pennsylvania PASDA points, 2008) | states | shapefile downloads | small | not measured | coal-focused | stale | varies | varies | state planes | not probed |

e-AMLIS is not catalogued: its public access is a guest login, which AGENTS.md rules out, and its
TLS chain did not verify from here (relaxing TLS is allowed only for D70's host). It also covers only
problems eligible for the federal reclamation fund, which is mostly coal. A pinned copy from another
official distribution (DOE NETL's EDX lists an e-AMLIS dataset [U]) is the ladder's next step if it is
ever wanted.

### Czechia (Česká geologická služba, mapy.geology.cz)

Every layer is an ArcGIS MapServer with Query, 2,000 rows a page, native CRS S-JTSK / Krovak East North
(EPSG:5514), also published as WFS 2.0. [T]

| Source | Layer | Geometry | Records | Attributes | Licence as stated | Catalogued |
|---|---|---|---|---|---|---|
| **Důlní díla** (mine workings) | `Dulni_Dila/dulni_dila/0` | point | 30,966 [T] | 25 | WFS: "CC BY 4.0", fees none [T]; copyright page: all INSPIRE datasets CC BY 4.0 [T] | **S4** |
| Poddolovaná území (undermined areas) | `Dulni_Dila/poddolovana_uzemi/1` | polygon | 5,674 [T] | 16 | WFS: "CC BY 4.0" [T] | planned |
| Ložiska a zdroje (deposits and resources) | `Suroviny/loziska_zdroje/0` | polygon | 2,592 [T] | 10 | WFS: "CC BY 4.0" [T] | planned |
| Úložná místa (mining waste sites) | `Odpady/IUM/0` | point | 7,226 [T] | about 70 | WFS: empty; copyright page covers "all datasets" | planned, licence inferred |
| Oznámená důlní díla (notified workings) | `Dulni_Dila/Oznamena_dulni_dila/0` | point | 3,184 [T] | 25 | as above | no: a subset of důlní díla |
| Soupis lomů (quarry inventory) | `Dulni_Dila/soupisy_lomu/0` | point | 10,177 [T] | 5 | no WFS; not stated | no: licence unknown, five fields |
| Bánské mapy (mine maps) | `Dulni_Dila/banske_mapy_public` | raster index | not measured | | | no: enrichment, for a later facet |

What the workings register holds [T, aggregates only]. Kind (`druh_dila`): boreholes 9,890, shafts 9,238,
adits 4,448, other 3,422, shallow shafts 1,589, raises 947, collapses 603, inclines 452, pinges 232, open
stopes 143. Category (`kategorie_dila`): undetermined 11,035, abandoned 10,624, operated 4,923, old 2,015,
abandoned exploration 1,596, not a working 756. End of working: 16th century or earlier 537, by the 18th
959, by the 19th 4,847, before 1945 3,392, after 1945 5,186, unknown 4,576. Commodity: 45 values; uranium
11,930, polymetallic 3,636, black coal 3,177, brown coal 2,780, iron 2,236, gold 1,344. Depth or length on
20,512 rows; elevation on 25,348; Geofond archive signatures on 15,549; a link to an undermined area on
20,526. Custodian: the state enterprise DIAMO on 14,904 rows, "not known" on 11,043.

Hosts: `www.geology.cz` and `micka.geology.cz` reset the connection from here; `mapy.geology.cz` and
`cgs.gov.cz` answered plain requests. The INSPIRE metadata was read through the EGDI mirror,
`metadata.europe-geology.eu`, instead.

**On the licence.** ČGS's copyright page says two things: material on its website needs written
permission, and "all datasets are available for download under the Creative Commons BY Attribution 4.0
International license", attributed "(CC BY 4.0) Czech Geological Survey", with changes indicated. The
service's own capabilities say "CC BY 4.0". The INSPIRE record says "no conditions apply". We take CC BY
4.0, the strictest of the three, and record `indicate-changes` as a condition: a harmonised table is an
adaptation, so its card says what was changed.

### Europe: alternates noted, not catalogued

Not measured here; the separate global survey now under way covers them. Listed so the choice of Czechia
can be revisited.

| Candidate | Why it might beat Czechia | Why not chosen now |
|---|---|---|
| EGDI / Minerals4EU / INSPIRE Mineral Resources | one schema (EarthResourceML) over many countries | compiled occurrences and deposits, not workings; licence per national survey [U] |
| UK: Coal Authority mine entries; BGS BritPits | the Coal Authority lists far more shafts and adits than Czechia [U]; BritPits has parent and child sites (SPEC-INGEST 14) | Coal Authority terms not read here [U]; BritPits' full set is fee-licensed, only its index is open |
| Slovakia: ŠGÚDŠ register of old mine workings | a register like Czechia's with a medieval mining history (Banská Štiavnica, Kremnica) [U] | not probed |
| Poland: PIG-PIB MIDAS | a national deposit register with long series [U] | deposits, not workings |
| Germany: state mining offices (Saxony, North Rhine-Westphalia) | very dense old workings | open bulk data varies by state [U] |

## Where the entries live

In the one catalogue (D165): `catalog/sources/us.yaml` (the USGS block after the state entries of the
global survey) and `catalog/sources/cz.yaml`, mappings in `catalog/mappings/`. The survey's `xx_usgs_mrds`
listed the same MRDS file for its non-US rows; it is merged into `us_usgs_mrds`, so one product has one
entry. Entry fields follow the survey's (`role: primary`, `verified`, `language`), plus `slice`, `entity`,
`records` with its mark and `access`.

## Schema fit

Where the ontology and identifiers fit, strain or break against these two sources, each with a fix.
Fixes that add terms or attributes are in `catalog/ontology/proposed/global-sources.yaml`.

| # | Finding | Fits, strains or breaks | Proposed fix |
|---|---|---|---|
| F1 | **CRS.** The service geometry is S-JTSK / Krovak East North (EPSG:5514): x from -897,556 to -434,367, y from -1,218,001 to -938,353 [T]. The register's own columns use the classic Czech convention: `y_sour` 434,367 to 897,556 and `x_sour` 938,353 to 1,218,001, positive, with Y west-east and X south-north [T], so `y_sour = -x` and `x_sour = -y` of the geometry | strains: `coord_crs_src` exists and SPEC-INGEST 6.3 says "source reference system kept, WGS84 computed", but nothing in minetl says how, and the axis swap is a classic error; S-JTSK to WGS 84 needs a grid for metre accuracy | take the service geometry, not the attribute columns; transform with `pyproj` and ČÚZK's correction grid from the PROJ CDN [U: grid name not checked], as the NAD27 and AGD66 cases already plan; a check asserts `y_sour = -x`, `x_sour = -y` on every load and quarantines the rows that differ |
| F2 | **Diacritics.** Names (`nazev_dila`), places and commodity values are Czech, with diacritics ("Štola", "Úpadnice", "Liberecký kraj") | fits in storage (Parquet is UTF-8); breaks in matching where AMA folded to `[^A-Z0-9]` (SPEC-INGEST 1) | keep the original in `name` with `lang: cs`; add `name_folded` (Unicode NFKD, marks removed, case-folded: "dulni dilo") for matching and search; ids stay ASCII (IDENTIFIERS, amended) |
| F3 | **No publisher key.** USMIN has only OBJECTID, renumbered between versions; the 2025 consolidation removed 128,078 duplicates | breaks `site_uid = source_id:native_id` for features | key a USMIN feature by a content hash of (type, geometry rounded to the map's accuracy, map name, map date); a version change that keeps the hash keeps the id; record the publisher's OBJECTID as an alias per version |
| F4 | **Imperial units.** USMIN has none; MRDS and US state sources have feet, short tons, troy ounces | fits by design (SPEC-INGEST 6.3 quantity type, UCUM, `pint`) but is untested: every `*_m` attribute assumes metres at mapping time | the mapping states the unit (`unit: [ft_i]`), the value is stored as published plus its SI value; MRDS (planned) is the first test |
| F5 | **Polygons for features.** USMIN has 154,573 polygons (strip mines, tailings, dumps); Czech undermined areas are all polygons | breaks: feature `position` is lon/lat only | add a feature `geometry` attribute (any type, WKB in GeoParquet); `position` stays the representative point; `geometry_represents: OUTLINE` |
| F6 | **Feature types we lack.** Prospect pit (215,748 rows, the largest class), shallow shaft (šachtice), pinge (pinka), strip mine, hydraulic workings, evaporation pond, slag heap, dredge tailings, tipple, undermined area, and a mine with no type | strains: each falls to PIT, SHAFT, OTHER or UNKNOWN today | eleven new `working_type` terms with `broader` links, so a query for PIT still finds prospect pits |
| F7 | **Feature type that carries a commodity.** "Iron Pit", "Quarry - Gypsum", "Uranium Mine" | strains: working_type and commodity are separate attributes | the crosswalk emits two values, a type and a commodity statement, each `derived` with the same evidence |
| F8 | **Dates that are periods and observations.** "by the end of the 19th century", "before 1945", "both before and after 1945"; USMIN's map date is when the feature was seen, not when it was worked | strains: `discovery_year` is the only date on sites, and features have none | `end_of_operation` as the time type with bounds and precision (SPEC-INGEST 6.3); `observed_on` with the document it was seen in; `mining_era` derived from either |
| F9 | **Disjunctions.** "Open Pit Mine or Quarry", "Gravel/Borrow Pit - Undifferentiated" | strains | map to the common broader term with `match: broad`; SSSOM records it |
| F10 | **Legal status is not physical status.** Czech "staré důlní dílo" (old working: no owner or successor) and "opuštěné důlní dílo" (abandoned working: a successor or the state is liable) are categories in law, both physically abandoned | breaks if forced into `working_status` or `site_status`: one would lose the other | a `legal_category` vocabulary, with `working_status` derived beside it. SPEC-INGEST 6.5 already splits stage from operating state; this is a third axis |
| F11 | **One field, two meanings.** `hloubka_delka_dila` is depth for shafts and boreholes, length for adits and inclines | strains | the mapping routes by `druh_dila` to `depth_m` or `length_m` (added to features) and to `extent_m` where the type does not say |
| F12 | **Publisher joins between feature layers.** 20,526 workings name the undermined area they lie in | strains: features link only to sites (`site_link`) | a `within_area` relation from feature to feature; the undermined area is a feature of type UNDERMINED_AREA, or a `place` if the lead prefers (open question) |
| F13 | **Country of the source is not the country of the row.** MRDS (planned) has 38,033 rows outside the US | breaks the AMA rule that a source's id prefix equals each row's country (`config.py`) | a source's country is its publisher's; each row carries its own `country` and `admin1`; folders `<table>/<country>/<admin1>` follow the row |
| F14 | **Region names to ISO codes.** Czech rows give the region by its Czech name ("Liberecký kraj"), US rows a postal code | strains: `catalog/countries.yaml` has only AU, with English admin1 names | entries for US and CZ, with each region's local name and code beside its English name, so a lookup by Czech name works |
| F15 | **Place levels below admin1.** County, okres (district), katastrální území (cadastral territory) | strains: `place_kind` has no administrative level below the country | add COUNTY, DISTRICT, CADASTRAL_AREA; prefer geoBoundaries ids where they exist (SPEC-INGEST 6.3) |
| F16 | **Personal data in a party field.** Some Czech custodians are sole traders named as people | fits an existing rule | withheld from public views by the WA-owners rule (SPEC-INGEST 14); company numbers (IČ) kept |
| F17 | **Labels in other languages.** Czech terms need English glosses, and Czech labels on our terms would help Czech readers | fits SPEC-INGEST 6.5 ("Labels carry languages") but no vocabulary file has more than one label | `labels: {en: ..., cs: ...}` on new terms; existing `label` read as `en` |
| F18 | **Attribution conditions.** CC BY 4.0 here asks that changes be indicated | fits the gate; `licence_conditions` lacks the value | add `indicate-changes`; the card's licence section says "harmonised by minetl from the published data" |
| F19 | **Implausible values.** `z_sour` (collar elevation) ranges from 0 to 9,130 m [T], where Czechia's highest point is about 1,603 m; 0 is probably "not recorded" | fits the checks design | `zero_is_null` for `z_sour`; a range check per country (from `countries.yaml` bounds) sends outliers to a `deprecated` statement with the reason, as the 2,015 m depth was (SPEC-INGEST 6.2) |

## Australian-only assumptions found in the minetl documents

Edited in this change (ARCHITECTURE, IDENTIFIERS, BACKLOG only):

| Where | Assumption | Change |
|---|---|---|
| IDENTIFIERS 1, 2 | a source id is `<country>_<region>_<dataset>`, and "a national source uses the region part its id already has" (`nat`) | the second part is the *scope*: an ISO 3166-2 subdivision for a subnational publisher, otherwise the national agency's short name (`us_usgs_usmin`, `cz_cgs_dulni_dila`) or `nat`, kept for the Australian ids |
| IDENTIFIERS 1 | silent on ids derived from publishers' text | ids are ASCII; any segment derived from a name is folded (F2) |
| ARCHITECTURE 12 (card mock) | tags `australia`; "every mine site that Australian governments publish" | tags list the countries in the edition; the line reads "every mine site the governments in its sources publish" |
| BACKLOG milestones | M-F "Other states" | "Other states and countries"; S3 and S4 sit in M-B |

Noted, not edited (outside the three documents): SPEC-INGEST section 1 records AMA's hard-coded Australian
datum and ASCII slugs; `catalog/countries.yaml` lists only Australia and gives admin1 names in English only (F14). The lead approved agency-scoped ids, one catalogue and `legal_category` on 2026-12-22 (D165).

## What was not verified

The consolidated USMIN release's file names and field list (ScienceBase did not answer); whether its
features carry a stable id; Coal Authority, Slovak and other European terms; the unit of `rozmery_usti`
and the vertical datum of `z_sour`; e-AMLIS's export and terms. Czech glosses are ours and need a
Czech-reading check in S4.
