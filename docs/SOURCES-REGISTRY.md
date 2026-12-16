# Source registry

Status: surveyed live on 2026-12-13 by three research agents; reviewed and assembled by
the lead. Nothing here is ingested yet beyond the seven site sources of
[SOURCES.md](SOURCES.md). The data model for these entries (live resource or artifact,
proxy, snapshots, queue) is [SPEC-RESOURCES.md](SPEC-RESOURCES.md); DECISIONS D46, D47.

How to read it: every row was either fetched once on the day (an HTTP status is given),
or is marked blocked, not checked or not found. **A status of 200 means the endpoint
answered, not that its licence was read.** `ns` means the service states no licence; the
licence must be read on the catalogue record before the entry's `licence_evidence` can be
`confirmed`. Task R1 turns these tables into `catalog/resources/*.yaml`.

## 1. Coverage, use and priority

| Group | Kind | Used by | Priority | Adapter | State |
|---|---|---|---|---|---|
| 1 Mines and minerals (national deposits, operating mines, abandoned-mine and shaft layers, mineral fields) | artifact (small, open) for site and feature layers; live for the rest | atlas, site card, interest | **now** for WA abandoned mines, QLD abandoned mines, VIC shafts (features layer, task T8); next for the others | existing `wfs`, `arcgis`, `csv_zip` fetchers | planned |
| 1 Historic mining districts and goldfields | artifact (boundaries) | explorer drill-down, guidebooks | **now**: VIC goldfields, WA mineral fields, QLD mining districts; NSW not found | `wfs`, `arcgis` | planned; NSW a gap |
| 2 Tenure, current and historic; fossicking areas | live, through the proxy; fossicking areas as artifacts | site card, prospecting, exports | next | `arcgis`, `wfs` via proxy | planned |
| 3 Geology, regolith, structure, geochemistry, drilling | live | prospectivity, 3D, site card | next | `wms`/`wfs`/`arcgis` via proxy; window reads | planned |
| 4 Geophysics | live (national grids over WCS) | prospectivity, 3D | later | `wcs` window reads | planned |
| 5 Terrain and imagery | artifact for open satellite chips and DEM derivatives; live for basemaps | terrain and imagery analysis, 3D, maps | **now** (SPEC-IMAGERY, SPEC-ANALYSIS) | `stac_cog`, `wcs` | planned; several state imagery services are licensed and **rejected** for capture |
| 6 Hydrology | live; small extracts as derived results | water forecast, terrain, prospecting | **now** for the water forecast | `arcgis`, `wfs`, `sos` | planned; BoM Geofabric host blocked from here, mirror answers |
| 7 Land and access (cadastre, tenure, parks, roads, native title, heritage) | live | site card, exports, guidebooks, safety notes | next | via proxy | planned; several **fee or login**; cultural heritage registers **never proxied or copied** |
| 8 Places and names | artifact (gazetteers are small and open) | search, drill-down, permalinks | **now** for the Composite Gazetteer once its licence conflict is settled | `wfs`, `arcgis`, CKAN | planned |
| 9 Historic and documentary | artifact, through the acquisition queue | documents, plans dataset, guidebooks | **now** for state document systems; later for Trove and archives | `DocumentSource` per system | QLD first |
| 10 Hazards and safety | live, link out | site card safety notes | later | via proxy or link only | planned; UXO link only |
| 11 Climate | live | water forecast | **now** | weather adapter (SPEC-WATER) | planned |
| 12 Community notes and photos | our own artifact, future | all | later | none | not started: needs moderation, privacy and licence design first |

Constraints that override everything else:

- **Aboriginal cultural heritage site registers are never copied, proxied or displayed.**
  Only layers their custodians publish openly (Queensland party boundaries, Victoria's
  sensitivity areas, native title layers, which are indicative only) may be referenced.
- **Hazard locations** (shafts, openings, subsidence) follow the registry's
  responsible-indexing rules and are never presented as safe or complete.
- A source that is fee-based, login-only, subscriber-only or non-commercial with no
  derivatives is recorded as **rejected** with the reason, so nobody proxies it by accident:
  Vicmap basemap ("licensed service… annual license fee"), SA imagery ("subscribers only"),
  Tasmanian orthophoto (BY-NC-ND), several Landgate layers (fees apply), Queensland
  contaminated-land registers (paid search).
- Trove: ids and links only until its API terms have been read (the terms page was
  blocked from here).

## 2. Document systems, by jurisdiction

What the queue (SPEC-RESOURCES section 5) can actually reach today:

| Jurisdiction | System | Machine access | Files without login | Adapter readiness |
|---|---|---|---|---|
| QLD | GSQ Open Data Portal (successor to QDEX), CKAN, 107,676 reports, 10,958 map collections | open CKAN API with permit, commodity, geometry | **refused from this environment** (storage 403, portal bot challenge); to be tested from a GitHub Actions runner before the adapter is designed | first in queue; blocked on that test |
| NT | GEMIS (DSpace) REST and OAI-PMH | open | yes, range requests work | ready |
| SA | SARIG catalogue (CKAN) | open | yes, range requests work | ready |
| NSW | DIGS (undocumented Solr behind the public search) | open for search | download is a POST flow, not tested | needs care: undocumented interface |
| WA | WAMEX index on SLIP (119,296 reports) | index open | file list and download sit behind POST grids and bot protection; bulk on request | index only for now |
| VIC | GSV Search Assistant | no public API (the app embeds a credential, which we will not use) | emailed zip | **blocked**: ask the department |
| TAS | MRT | all behind a bot challenge from here | unknown | blocked from here |
| Federal | GA eCat (CSW) | open | GA's own publications only | later |

**Licence finding that matters:** no jurisdiction's readable page says who owns copyright
in open-file **company** reports, or anything about redistributing derivatives or sending
them to a third-party service. Queensland and South Australia label such records CC BY in
their metadata while their site copyright pages exclude third-party material. Until each
is settled with the publisher, company-report files and figures are treated as
**not redistributable** (private repository, metadata and links public) and are **not sent
to the Claude API**; open models in our own jobs only. Departmental publications under a
stated CC BY licence are not affected.

Consequence for the queue order (D47): Queensland stays first by the owner's direction,
but its adapter is blocked until downloads are shown to work from a runner; the Northern
Territory and South Australia are ready and are built in parallel so the queue is not idle.

### Survey detail

All requests were plain GETs (plus small range requests). No file was downloaded whole. Three things matter most:

- **QLD files could not be fetched from here.** The CKAN API is open and rich, but every file URL returned 403 (raw S3) or an AWS WAF challenge (portal download route).
- **NT, SA and NSW are the easiest adapters.** NT and SA serve files anonymously with range support; NSW has an open Solr search but file download needs a POST I did not test.
- **Licensing of company reports is unsettled almost everywhere.** No jurisdiction's page I could read states who owns copyright in open-file company reports or mentions third-party processing. QLD and SA label company reports CC BY in metadata, but their site copyright pages exclude third-party material.

### QLD — GSQ Open Data Portal (successor to QDEX)

| Item | Finding |
|---|---|
| 1. System | `https://geoscience.data.qld.gov.au` (CKAN; `status_show` gives site title "GSQ Open Data Portal") |
| 2. Access | CKAN API open, no login. `GET https://geoscience.data.qld.gov.au/api/3/action/package_search?q=Palmer+River&rows=1` → 200, keys `help, success, result{count, facets, results[]}`. HTML pages (`/`, `/data/report/cr008891`) → 403 from here. |
| 3. Content | 193,355 packages: report 107,676; borehole 63,644; map-collection 10,958; others geophysics/geochemistry. Reports are split into per-part files: body as multi-page `tif`, plates/maps as separate `tif`/`JPEG`/`PDF`, plus a derived OCR `DOCX`, a geometry `ZIP` (shapefile) and a `Report_Main_*.json`. Resolution is not stated. Map collections (`MR…` ids) are PDFs. |
| 4. Licence | Every record carries `license_id: cc-by` (186,082) or `https://creativecommons.org/licenses/by/4.0/` (7,271), and `extra:access_rights: …/data-access-rights/open`, company reports included. `https://www.qld.gov.au/legal/copyright`: "all copyright material available on or through this website is licensed under a Creative Commons Attribution 4.0 International licence (CC BY 4.0)", but excluded is "Intellectual property (including copyright) owned by third parties". No portal-specific statement on company-report copyright or third-party processing was found. |
| 5. Robots / limits | `/robots.txt` and `/data/robots.txt` → 403 from here. No rate limit seen. |
| 6. Linking | Report fields: `extra:identifier` (CR number), `resource_authority_permit` (e.g. "EPM 2084"), `owner`, `commodity`, `georesource_report_type`, `open_file_date`, `spatial`/`GeoJSONextent`, `was_generated_by` (survey ids). Survey records carry `related_reports` (list of CR numbers). There is no MINOCC site-number field on reports; the link is by permit or geometry. Mineral occurrence data is a separate package, `ds000004` (ZIP). |

**7. Palmer River / Maytown**

- `q="Palmer River"` → 236 results (160 report, 74 map-collection, 2 geophysics). Unquoted → 249.
- `q=Maytown` → 156 (55 report, 101 map-collection).
- Id format: `CR` + six digits (`CR004237`, `CR008891`, `CR016163`, `CR160962`); the package name is the lowercase form. Map collections are `MR010138` ("Maytown And Environs Mine Map 1885"), `MR010067`.
- Formats in the first 50 Maytown reports: tif 89, JSON 42, PDF 42, DOCX 40, JPEG 34, ZIP 29, XLSX 2. Example plate: "GEOLOGICAL MAP - A TO P 2084M PALMER RIVER CAPE YORK", tif, 177 KB.
- File download, not working from here:
- Raw `url` (`https://gsq-prod-ckan-horizon-public.s3.ap-southeast-2.amazonaws.com/Report%2f8891%2fDocument%2f953311%2fcr_8891_2.tif`): HEAD and range GET → 403 S3 `AccessDenied`. Same for a PDF and the small JSON.
- Portal `download_url` (`…/dataset/<id>/resource/geo-doc953311-cr008891/download/…`) and the OCR DOCX URL → HTTP 202 with `x-amzn-waf-action: challenge`.
- No login is advertised (business.qld.gov.au: "The portal can be used without registering."), so this may be a WAF/bucket policy on this environment's egress. Test it from a GitHub Actions runner before designing the adapter.

### NSW — DIGS

| Item | Finding |
|---|---|
| 1. System | UI `https://search.geoscience.nsw.gov.au/` (Angular); backend `https://digs.geoscience.nsw.gov.au`; MinView `https://minview.geoscience.nsw.gov.au/` |
| 2. Access | Undocumented Solr proxy, open, found in the UI bundle. `GET https://digs.geoscience.nsw.gov.au/solr/select/digs?wt=json&q=cm_title:"Hill End"&fq=type:report&rows=1&mlt=true&mlt.fl=mr_rin` → 200, keys `responseHeader, response{numFound, docs[]}, moreLikeThis`. The bare `?q=…` form → 500; the UI's parameters are needed. Other cores: `ggrd`, `gpc`. File download is `POST /api/download {uuids}` then `GET /api/download/{contentKey}/{name}`; not tested (POST). `GET /api/digs/thumbnail/{uuid}` → 200, `GET /api/digs/ocr/{uuid}` → 200, no login. Login (`sso.geoscience.nsw.gov.au`) is only for saved searches. |
| 3. Content | 943,058 Solr docs: 154,418 reports and 788,640 file documents. File docs have `name` (e.g. `D005529550.pdf`), `size`, `pageCount`; formats seen are pdf and jpg (a 28 MB map jpg). |
| 4. Licence | No licence field in records. `mr_confidentiality`: O 137,549, C 16,858. `https://www.nsw.gov.au/copyright`: "All material on this website is licensed under the Creative Commons Attribution 4.0 licence, except as noted below", excluding "Any third party material unless expressly stated to be published under the Creative Commons licence". Nothing found on company-report copyright or processing. |
| 5. Robots | `/robots.txt` on both hosts returns the app's HTML shell, so there is no robots file. No stated limits. |
| 6. Linking | `mr_rin` (R00079539), `mr_source` (GS2003/291), `mr_tenement`, `mr_mapname`, `mr_location`, `spatial` (WKT), `mr_rectype`. No MinView site id field. |

### VIC — GSV Search Assistant

| Item | Finding |
|---|---|
| 1. System | `https://gsv.vic.gov.au/SearchAssistant2/`. `earthresources.efirst.com.au` → 302 to it. |
| 2. Access | HTML/JS app only. `GET https://gsv.vic.gov.au/SearchAssistant2/search?q=Bendigo` → 200, app shell. Search is a POST to `/search_assistant_api/{search_assistant_mineral\|energy}/_search` (Elasticsearch) using a Basic credential embedded in the public JS; I did not use it. Bulk download is a POST to `/searchAssistant/makezipfile.php` with an email address; a link is emailed. Treat as no public API. |
| 3. Content | Unverified (search not run). Files are keyed by `s3_object_key` under `/unclassified/`. |
| 4. Licence | Unverified: `resources.vic.gov.au` → 403 from here. |
| 5. Robots | `https://gsv.vic.gov.au/robots.txt` → 404. |
| 6. Linking | Unverified. `discover.data.vic.gov.au` CKAN works (200) for GSV spatial datasets only. |

### SA — SARIG Catalogue

| Item | Finding |
|---|---|
| 1. System | `https://catalog.sarig.sa.gov.au/` (CKAN). `sarigbasis.pir.sa.gov.au` catalogue URLs → 302 to the energymining.sa.gov.au catalogue page; that page still links sarigbasis plans and photos search forms. |
| 2. Access | `GET https://catalog.sarig.sa.gov.au/api/3/action/package_search?q=Burra+mine+plan&rows=1` → 200, standard CKAN keys, count 12,636. CSW `…/csw?Request=GetCapabilities…` → 403 (Azure gateway); the GSSA GitHub README says "Functions disabled temporarily". A facet query with brackets also → 403. Files sit on Azure blob; a range GET on `https://demstedpprodaue12.blob.core.windows.net/mesac-public/resources/files/5934493/ENV08803.pdf` → 206, `application/pdf`, 12.4 MB, no login. |
| 3. Content | Departmental report-book PDFs and open-file envelope PDFs (`ENV#####.pdf`); newer company reports as individual documents. Separate plan files were not verified. |
| 4. Licence | Records, including company envelopes (`mer-doc-types/annual-licence-or-technical-report`), carry `license_id: CC-BY-4.0` and `use_constraints: License`. Department copyright page not found (404). Nothing on processing. |
| 5. Robots | `catalog.sarig.sa.gov.au/robots.txt` → 403 from here. `sarigbasis.pir.sa.gov.au/robots.txt` → 200: "User-agent: * Disallow: /". |
| 6. Linking | `mine_name`, `tenement` (list), `tenement_holder`, `operator`, `record_no`, `sa-commodity-codes`, `geojsonextent`. Envelope number appears in the filename and note. |

### WA — WAMEX

| Item | Finding |
|---|---|
| 1. System | `https://wamex.dmp.wa.gov.au/Wamex`; index layer on SLIP; DASC `https://dasc.dmirs.wa.gov.au/`; full-text `https://wamexsearch.net.au/wamex`; `geodocsget.dmirs.wa.gov.au`. |
| 2. Access | Index: `GET https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer/22/query?where=1%3D1&outFields=*&resultRecordCount=1&f=json` → 200, keys `fields, features[].attributes`; 119,296 rows. `GET …/Wamex/Search/ReportDetails?ANumber=1` → 200 HTML, but the file grids load via Kendo POSTs (GET → 302 error) and offer an emailed zip. `geodocsget…/api/GeoDocsGet?filekey=test` → 404 "Document with FileKey = test was not found" (the endpoint exists; key format unknown). File download unverified. The wa.gov.au page says all public reports are obtainable on an external hard drive. |
| 3. Content | Scanned PDF reports plus digital files; formats per file unverified. |
| 4. Licence | Index dataset is CC BY 4.0 (`catalogue.data.wa.gov.au` `package_show?id=mineral-exploration-reports-wamex`). DASC: "all copyright content of the Data is licensed under a Creative Commons Attribution 4.0 International licence", which covers department data. Nothing found on the report PDFs themselves. |
| 5. Robots | `wamex.dmp.wa.gov.au`, `geoview.dmp.wa.gov.au`, `geodocs.dmirs.wa.gov.au` `/robots.txt` → 403 (bot-protection page). DASC, SLIP and wamexsearch → 404. |
| 6. Linking | `anumber` (integer A-number), `project`, `operator`, `target_commodity`, `report_type`, `date_released`, `dpxe_rep` (details URL), `digital_file`. No tenement or MINEDEX site code in the layer; historic titles are in the details grid. |

### NT — GEMIS

| Item | Finding |
|---|---|
| 1. System | `https://geoscience.nt.gov.au/web` (DSpace 9.4). REST at `https://geoscience.nt.gov.au/gemis/server/api`. Old `/gemis/ntgsjspui/` URLs redirect or 404. |
| 2. Access | DSpace REST, open. `GET …/gemis/server/api/discover/search/objects?query=Tennant+Creek+mine+plan&size=1&dsoType=ITEM` → 200 HAL JSON, `_embedded.searchResult{page, _embedded.objects[]}`, 224 hits. Bitstreams via `/api/core/items/{uuid}/bundles?embed=bitstreams`. A range GET on `/api/core/bitstreams/{uuid}/content` → 206, `application/pdf`, no login. OAI-PMH `…/gemis/server/oai/request?verb=Identify` → 200. |
| 3. Content | 11 collections, including Minerals Exploration Reports (MEX), Maps and Explanatory Notes, and Reports/Records/Books. Items hold a PDF plus a data ZIP. |
| 4. Licence | No `dc.rights` on the sampled MEX item; page footer "© Northern Territory Government of Australia". Not fetched live (search snippet only): "Items in GEMIS are protected by copyright unless otherwise indicated". |
| 5. Robots / limits | `/robots.txt` → 200 but only names legacy jspui paths (discover, simple-search, browse); none cover `/gemis/server` or `/web`. UI config shows `rateLimiter {windowMs: 60000, max: 500}`. |
| 6. Linking | `dc.identifier.govdoc` (CR2005-0486), `dc.identifier.tenure` (EL23897), `dc.contributor.holder`, `dc.relation.isatmap100/250`, `dc.subject.classification`, handle. |

### TAS — MRT

Everything on `mrt.tas.gov.au` and `www.mrt.tas.gov.au` (robots, a document PDF, OWS, the Creative Commons PDF) → 403 Cloudflare challenge from here. The data.gov.au record `118ac4fd-…` (200) gives licence "notspecified" and points to `https://www.mrt.tas.gov.au/products/database_searches/documents_and_reports`. Not fetched live (search snippet only): MRT uses CC BY 3.0 AU for its own material. Access method, formats and ids are unverified.

### ACT

No system found; not tested.

### Federal — Geoscience Australia eCat

| Item | Finding |
|---|---|
| 1. System | `https://ecat.ga.gov.au/geonetwork` |
| 2. Access | CSW works: `GET …/srv/eng/csw?service=CSW&version=2.0.2&request=GetRecords&typeNames=csw:Record&resultType=results&elementSetName=full&maxRecords=1&constraintLanguage=CQL_TEXT&constraint_language_version=1.1.0&constraint=AnyText+like+'Maytown'` → 200, `csw:GetRecordsResponse/SearchResults` (3 matched) with `dc:` fields. A `%` wildcard in the constraint returns an exception. `GET /srv/api/search/records/_search` → 403; legacy `/srv/eng/q` → 500 "Use ES search instead". |
| 3. Content | GA records, bulletins and maps; no state company reports. File links were not present in the brief `csw:Record`; an ISO output schema is needed. |
| 4. Licence | `https://www.ga.gov.au/copyright`: "All material on this website is licensed under the Creative Commons Attribution 4.0 International Licence", except "content the copyright in which belongs to third parties". |
| 5. Robots | `ecat.ga.gov.au/robots.txt` → 404. |
| 6. Linking | eCat UUID and `dc:subject`, bounding box; no mine-site ids. |

### Blocked or unverified

- QLD: file downloads (S3 403; portal WAF challenge 202), robots.txt (403), portal HTML (403), any portal-specific terms page.
- NSW: the POST download flow; DIGS Help PDF not read; resolution.
- VIC: search API (embedded credential, not used), content, ids, licence (`resources.vic.gov.au` 403).
- SA: catalogue robots.txt (403), CSW (403), department copyright page (404), separate plan files, sarigbasis plans search (robots Disallow: /).
- WA: per-report file list and download (POST grids, WAF), GeoDocs key format, licence on report PDFs, robots on three hosts (403).
- NT: GEMIS copyright wording (search snippet only); `nt.gov.au` copyright page 403.
- TAS: everything on mrt.tas.gov.au (Cloudflare 403).
- GA: ES search API (403 on GET), distribution URLs in ISO records.
- All jurisdictions: no explicit statement found on copyright ownership of open-file company reports, on redistribution of derivatives, or on sending documents to third-party processing services. Stated resolution/DPI was not found anywhere.


## 3. Sources by group

62 rows. Conventions used to keep cells short:
- **Auth** is `none` for every row.
- **V** = HTTP status of the single GET I made to the endpoint shown (capabilities, `?f=json`, or CKAN `package_search`/`package_show`). `nc` = not checked.
- **Licence** is the string the service or catalogue record states; `ns` = not stated there.
- GA attribution, where a service states it: "© Commonwealth of Australia (Geoscience Australia) <year>", CC BY 4.0 (http://creativecommons.org/licenses/by/4.0/legalcode).
- QLD ArcGIS copyrightText: "© State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026". The services state no licence; the matching data.qld.gov.au records say CC BY 4.0.
- Abbreviations: QS = `https://spatial-gis.information.qld.gov.au/arcgis/rest/services`; SLIP = `https://services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services`; VICWFS = `https://opendata.maps.vic.gov.au/geoserver/wfs`; NSWPUB = `https://public-gs.geoscience.nsw.gov.au/geoserver/ows`.

#### G1 Mines and minerals

| Name | Custodian / jur | Gives | Endpoint | Protocol | Licence | Cadence / size | V | Notes |
|---|---|---|---|---|---|---|---|---|
| GA EarthResource (OZMIN successor) | GA / AU | 20 types: `ama:MineralDeposits`, `MineralOccurrences`, `CriticalMineralResourcesAndMines`, `MineWaste`, `MineWasteGeochem`, `ProcessingPlants`, `ReservesAndResources`, `er:Mine`, `erl:MineView` | https://services.ga.gov.au/gis/earthresource/wfs | WFS 2.0 | CC BY 4.0 | ns | 200 | Same server as the mineview layer you already ingest |
| Australian Operating Mines | GA / AU | Operating, developing and care-and-maintenance mines | https://services.ga.gov.au/gis/rest/services/AustralianOperatingMines/MapServer | ArcGIS REST, WMS | CC BY 4.0 (GA) | ns | 200 (WMS 200) | REST root `/gis/rest/services` returns 403; individual services respond |
| OZMIN Mineral Deposits Database (legacy) | GA / AU | 2014 snapshot zip | data.gov.au package `34247a24-d3cf-4a98-bb9d-81671ddb99de` | CKAN, bulk | CC BY 3.0 AU | static | 200 | Superseded by the WFS above |
| Australian Critical Minerals Map 2023/24/25 | GA / AU | PDF plus XLSX deposit lists | https://data.gov.au/data/api/3/action/package_search?q=critical+minerals+map (files on d28rz98at9flks.cloudfront.net) | CKAN, bulk | ns on record | annual editions | 200 | Live equivalent is `ama:CriticalMineralResourcesAndMines` |
| GA Portal (Mines Atlas / GADDS personas) | GA / AU | Viewer | https://portal.ga.gov.au/persona/minesatlas | HTML only | ns | – | 200 | Single-page app; no API verified |
| QLD Abandoned Mines | DNRMMRRD / QLD | Program sites, mine openings (10,439), openings surveyed/remediated, pits, tailings, shallow workings, underground workings outlines | QS/GeoscientificInformation/AbandonedMines/MapServer | ArcGIS REST | ns | ns; max 2000 per query | 200 | Hazard locations: sensitive. MapServer only |
| QLD abandoned mine remediation projects | QLD | Project list CSV | data.qld.gov.au `abandoned-mine-remediation-projects` | CKAN | CC BY 4.0 | non-regular | 200 | |
| QLD MiningResources | QLD | Operating / care-and-maintenance / historical workings, coal, key resource areas | QS/GeoscientificInformation/MiningResources/MapServer | ArcGIS REST | ns | ns | 200 | Overlaps your QLD occurrences source |
| QLD mining districts and regions | QLD | Mining district (layer 4), mining region (5), NW Minerals Province | QS/Boundaries/MiningAdministrativeAreas/MapServer | ArcGIS REST, WMS | CC BY 4.0 (CKAN) | "near-realtime" | 200 | Current administrative districts, not historic goldfields |
| QLD historic mining district mine maps | GSQ / QLD | Scanned maps | https://www.data.qld.gov.au/api/3/action/package_search?q=mining+districts (540 hits) | CKAN | CC BY 4.0 | static | 200 | Rasters, not vector |
| WA Abandoned Mines (WABMINES) | DMPE / WA | Inventory of abandoned mine features | catalogue.data.wa.gov.au `abandoned-mines`, download via https://dasc.dmirs.wa.gov.au/home?productAlias=AbandonedMines | CKAN, bulk (gdb/shp/tab) | CC BY 4.0 | yearly | 200 / 200 | No live service found. Hazard data |
| WA Mineral Field Boundaries (DMIRS-005) | DMPE / WA | Mineral fields | SLIP/Industry_and_Mining/MapServer/4 | ArcGIS REST (WFS twin `Industry_and_Mining_WFS`) | CC BY 4.0 (catalogue) | ns | 200 (parent) | Service copyrightText "SLIP / LANDGATE" |
| WA GeoVIEW | DMPE / WA | Viewer | https://geoview.dmp.wa.gov.au/geoview/ | HTML only | ns | – | 200 | Page carries an anti-bot script; do not scrape |
| VIC Historical Mining Activity (shafts) | DEECA-GSV / VIC | Shaft locations from 1869, mainly Ballarat and Bendigo; duplicates across sources | VICWFS layer `open-data-platform:shaft` | WFS, WMS; bulk via DataShare | CC BY 4.0 | irregular | 200 | Hazard. Also `minsite`, `minhst`, `min`, `gratmin` on the same WFS |
| VIC former mining features on Crown land | DEECA / VIC | Former mine and quarry features | VICWFS `former_mining_features_crown` | WFS | CC BY 4.0 | irregular | 200 | |
| VIC goldfields 1:100k | GSV / VIC | Goldfield polygons | VICWFS `goldfld100_polygon` | WFS | CC BY 4.0 | ns | 200 | |
| SA mines and mineral deposits by type | DEM-SARIG / SA | 46 layers including `all_diggings`, `all_pit_cut`, `all_quarry`, `coalfields` | https://services.sarig.sa.gov.au/vector/mines_and_mineral_deposits/wfs | WFS | CC BY 4.0 (data.sa) | ns | 200 | No separate SA abandoned-mines dataset found |
| NSW Mine Subsidence Districts | Spatial Services / NSW | District polygons | https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Administrative_Boundaries_Theme_multiCRS/FeatureServer/7 | ArcGIS REST (Query) | "License Not Specified" | ns | 200 | Confirm licence before reuse |
| NSW mineral occurrences / operating mines | GSNSW / NSW | `mineral-occurrence:*` | NSWPUB | WFS, WMS | CC BY 4.0 | ns | 200 | No Legacy Mines Program layer among the 36 types |
| TAS MRT web services | MRT / TAS | Mines, occurrences, boreholes, tenements (per AuScope registry) | https://www.mrt.tas.gov.au/web-services/ows | WFS, WMS | ns | ns | blocked from here (403, Cloudflare challenge) | |
| NT NTGS geoserver | NTGS / NT | Occurrences, boreholes, tenements (per AuScope registry) | https://geology.data.nt.gov.au/geoserver/ows | WFS, WMS | ns | ns | blocked from here (TLS chain not verifiable) | Not bypassed |
| AuScope Discovery Portal registry | AuScope / AU | 281 "known layers" federating GA and state services | https://portal.auscope.org.au/api/getKnownLayers.do | REST (JSON) | per layer | ns; ~1 MB | 200 | Useful index of endpoints |

#### G2 Tenure, fossicking, heritage

| Name | Custodian / jur | Gives | Endpoint | Protocol | Licence | Cadence / size | V | Notes |
|---|---|---|---|---|---|---|---|---|
| QLD current resource authorities | QLD | Exploration permits, mineral development licences, mining claims, mining leases, petroleum (24 layers) | QS/Economy/CurrentQldResourceAuthorities/MapServer (also FeatureServer) | ArcGIS REST | ns | ns | 200 | |
| QLD MinesPermitsCurrent | QLD | Applications and granted permits by type | QS/Economy/MinesPermitsCurrent/MapServer | ArcGIS REST | ns | ns | 200 | |
| QLD MinesPermitsHistoric | QLD | Historic exploration permits by decade, historic claims and leases, mineral freehold selections | QS/Economy/MinesPermitsHistoric/MapServer | ArcGIS REST | ns | ns | 200 | Key source for historic tenure |
| QLD MineralTenement (national schema) | QLD | Single harmonised layer | QS/Economy/MineralTenement/MapServer (also FeatureServer) | ArcGIS REST, WMS | ns | ns | 200 | |
| QLD fossicking / general permission areas | QLD | Fossicking area (layer 11), designated fossicking land (15), general permission area (20) | QS/Boundaries/MiningAdministrativeAreas/MapServer | ArcGIS REST, WMS | CC BY 4.0 (CKAN) | near-realtime | 200 | |
| NSW titles: granted, applications, historic | GSNSW / NSW | `mining-and-exploration:titles_title_granted`, `_applications`, `_historic` | NSWPUB | WFS, WMS; CSV/zip via `gsnsw:bl_title` | CC BY (data.nsw); service says CC-BY-4.0 | daily | 200 | |
| NSW MineralTenement (national schema) | GSNSW / NSW | `mt:MineralTenement` | https://gs.geoscience.nsw.gov.au/geoserver/ows | WFS | CC BY 4.0 | ns | 200 | |
| NSW Fossicking Districts | GSNSW / NSW | `minview-context:admin_bounds_fossicking_districts` | NSWPUB | WFS, WMS | CC BY | irregular | 200 | |
| VIC mineral tenements | Resources Victoria / VIC | `minten`, plus current / expired / relinquished licence datasets | VICWFS; CKAN https://discover.data.vic.gov.au/api/3/action/package_search?q=mining+licence+tenement | WFS, WMS, CKAN | CC BY 4.0 | continual | 200 / 200 | 12 related datasets |
| VIC GSV national-schema services | GSV / VIC | Tenements, occurrences, boreholes | https://gsv.vic.gov.au/web-mapping_vsdl/ows | WFS | not read | ns | 200 | `geology.data.vic.gov.au/nvcl/ows` answered 200 with an OWS exception |
| SA mineral tenements | DEM / SA | 16 layers: exploration licences, leases, claims, private mines, non-active licences and tenements, relinquished ground | https://services.sarig.sa.gov.au/vector/mineral_tenements/wfs | WFS, WMS | CC BY 4.0 (data.sa `mineral-exploration-production-tenements`) | daily | 200 | |
| WA Mining Tenements (DMIRS-003) | DMPE / WA | Live tenements | SLIP/Industry_and_Mining/MapServer/3 | ArcGIS REST, WFS, WMS | CC BY 4.0 | "frequent"; 30,598 | 200 | |
| WA Tenements – DEAD (DMIRS-026) | DMPE / WA | Historic tenements | SLIP/Industry_and_Mining/MapServer/15 | ArcGIS REST, WFS | CC BY 4.0 | frequent | 200 (parent) | Layers 19–21 hold pending states; 12, 25, 26 Mining Act sections |
| WA MineralTenement (national schema) | GSWA / WA | `mt:MineralTenement`, `er:MiningFeatureOccurrence` | https://geossdi.dmp.wa.gov.au/services/ows | WFS | "NONE" stated | ns | 200 | |
| NT Mineral Titles | DME / NT | Current and historical titles (shp/tab/kml zips) | data.nt.gov.au `strike---northern-territory-mineral-titles` | CKAN, bulk | CC BY | ns (record modified 2025-06) | 200 (CKAN) | Files sit on geoscience.nt.gov.au, which returned 403 Cloudflare challenge on its root; STRIKE (strike.nt.gov.au) returned 502 |
| TAS mining leases (current / non-current) | MRT / TAS | Lease polygons | data.gov.au records "Mining Lease Data (Mineral Resources Tasmania)" pointing to a maps.stategrowth.tas.gov.au viewer | HTML viewer; WFS via MRT | ns | ns | 200 (CKAN); MRT blocked | REST root on maps.stategrowth returned 404 |
| National tenements | – | No single national service; federated `mt:MineralTenement` from NSW, VIC, WA, NT, TAS plus the QLD WMS (AuScope "Australian Mineral Tenements") | see AuScope registry | WFS federation | per state | – | NSW, WA 200; NT, TAS blocked | SA is not in the federation |
| National / Commonwealth Heritage Lists | DCCEEW / AU | Listed-place polygons | https://gis.environment.gov.au/gispubmap/rest/services/ogc_services (`National_Heritage_List`, `Commonwealth_Heritage_List`) | ArcGIS REST | not read | ns | 200 (folder) | |
| VIC Heritage Register and Inventory | Heritage Victoria | `heritage_register`, `heritage_inventory` | VICWFS | WFS | CC BY 4.0 (platform) | ns | 200 | The inventory holds archaeological sites; treat as sensitive |
| QLD cultural heritage boundaries | QLD | Service exists; layers not read | QS/Boundaries/CulturalHeritageBoundaries/MapServer | ArcGIS REST | ns | ns | nc (seen in folder listing, 200) | Likely Aboriginal cultural heritage; sensitive |
| WA inHerit | Heritage Council WA | Places database | https://inherit.dplh.wa.gov.au/ | HTML only | ns | ns | 200 | |
| TAS Heritage (LIST `HT` folder) | Heritage Tasmania | Folder exists | https://services.thelist.tas.gov.au/arcgis/rest/services | ArcGIS REST | ns | ns | 200 (root) | Contents not read |

#### G3 Geology, geochemistry, drilling

| Name | Custodian / jur | Gives | Endpoint | Protocol | Licence | Cadence / size | V | Notes |
|---|---|---|---|---|---|---|---|---|
| Surface Geology of Australia 1:1M and 1:2.5M | GA / AU | Units, contacts, faults | https://services.ga.gov.au/gis/rest/services/GA_Surface_Geology/MapServer | ArcGIS REST (WMS) | CC BY 4.0 (GA) | ns | 200 | Scale-dependent display at 1:1.5M |
| Australian Geological Provinces | GA / AU | Basins, cratons, orogens | https://services.ga.gov.au/gis/rest/services/Australian_Geological_Provinces/MapServer | ArcGIS REST | CC BY 4.0 (GA) | ns | 200 | |
| ASUD stratigraphic units | GA / AU | `stratunit:StratigraphicUnit`, `gsmlp:GeologicUnitView` | https://services.ga.gov.au/gis/stratunits/ows | WFS | CC BY 4.0 | ns | 200 | https://asud.ga.gov.au/ is a single-page app (200); no JSON REST API verified |
| GA geochronology and isotopes | GA / AU | "GA All Geochronology" | https://services.ga.gov.au/gis/geochronology-isotopes/ows | WFS, WMS | ns | ns | nc (URL from AuScope registry) | |
| Regolith Map of Australia ed. 1 (digital) | GA / AU | Zip | data.gov.au "Regolith Map of Australia Edition 1- Digital" (file 76662.zip) | CKAN, bulk | ns on record | static | 200 (CKAN) | No live GA regolith service confirmed |
| OZCHEM whole-rock geochemistry | GA / AU | Per-state zips | data.gov.au "OZCHEM National Whole Rock Geochemistry Dataset" | CKAN, bulk | ns on record | static | 200 (CKAN) | |
| National Geochemical Survey of Australia | GA / AU | Atlas dataset CSV | data.gov.au `national-geochemical-survey-of-australia-the-geochemical-atlas-of-australia-dataset` | CKAN, bulk | ns on record | static | 200 (CKAN) | |
| GA eCat | GA / AU | Authoritative metadata and licences | https://ecat.ga.gov.au/geonetwork/srv/eng/csw | CSW | – | – | 200 | The `_search` JSON API returned 403 to a GET |
| NSW Seamless Geology | GSNSW / NSW | 125 layers: rock units, faults, folds, boundaries by province | https://gs-seamless.geoscience.nsw.gov.au/geoserver/ows | WFS, WMS | CC BY | irregular | 200 | |
| NSW drillholes and geochemistry | GSNSW / NSW | `drilling:*`, `geochemistry:*` (assay and whole rock, surface and drillhole, isotope), field observations | NSWPUB | WFS | CC BY 4.0 | ns | 200 | |
| QLD detailed geology 1:100k | GSQ / QLD | Surface and solid geology, faults, folds, dykes | QS/GeoscientificInformation/GeologyDetailed/MapServer | ArcGIS REST | ns | ns | 200 | `GeologyState` and `StructuralFramework` also listed |
| QLD boreholes / analytical data | GSQ / QLD | Mineral, coal, stratigraphic and HyLogged boreholes; mineralogy | QS/GeoscientificInformation/Boreholes/MapServer, `/AnalyticalData/MapServer` | ArcGIS REST | ns | ns | 200 / 200 | |
| GSQ Open Data Portal | GSQ / QLD | Reports, boreholes, surveys, geochemistry | https://geoscience.data.qld.gov.au/api/3/action/package_search | CKAN | CC BY 4.0 (typical) | continuous; 193,355 packages | 200 | |
| VIC geology 1:50k/100k/250k/1M, faults, geochemistry, bores | GSV / VIC | `sg_geological_unit_50k`, `_250k`, `geol100_polygon`, `geol250_polygon`, `geol1m_polygon`, `fault_*`, `geochemistry`, `bores` | VICWFS | WFS, WMS | CC BY 4.0 | varies; 511 types on server | 200 | |
| SA geology, structures, boreholes (GeoSciML) | GSSA / SA | `GeologicUnitView`, `ShearDisplacementStructureView`, `Borehole`, geomorphology | https://sarigdata.pir.sa.gov.au/geoserver/ows | WFS | CC BY 4.0 | ns; 14 types | 200 | |
| SA drillholes | DEM / SA | Mineral drillholes, wells | data.sa.gov.au `mineral-drillholes-petroleum-and-geothermal-wells` | CKAN to WFS/WMS | CC BY 4.0 | weekly | 200 | services.sarig root and catalog.sarig return 403 at root |
| WA geology, regolith, structures, geochronology, geochemistry | GSWA / WA | 1:100k/500k/2.5M bedrock, linear structures, Regolith of WA 500 m, GSWA Geochronology (DMIRS-029), Geochemistry (DMIRS-047) | SLIP/Geology_and_Soils_Map/MapServer | ArcGIS REST, WFS twin | CC BY 4.0 (catalogue) | ns | 200 | |
| WA drillholes / WAMEX | DMPE / WA | Open-file exploration drillholes (DMIRS-046), WAMEX reports (DMIRS-033), historical exploration activity (086–088) | SLIP/Industry_and_Mining/MapServer | ArcGIS REST | CC BY 4.0 | ns | 200 | |
| TAS geology 1:25k and 1:250k | MRT via LIST / TAS | Geological polygons and lines | https://services.thelist.tas.gov.au/arcgis/rest/services/Public/GeologicalAndSoils/MapServer | ArcGIS REST | ns ("the LIST, State of Tasmania") | ns | 200 | Only TAS geoscience endpoint reachable from here |
| NVCL / AuScope boreholes | CSIRO, AuScope / AU | `nvcl:boreholes`, `gsmlp:BoreholeView`, IGSN samples; NVCLDataServices | https://nvclwebservices.csiro.au/geoserver/wfs; https://nvclwebservices.csiro.au/NVCLDataServices/ | WFS, REST (XML) | CC BY 4.0 | ns; 20 types | 200 / 200 | TSG file index https://nvclstore.z8.web.core.windows.net/ (200) |
| ASTER geoscience maps | CSIRO, GA / AU | 17 mineral-index mosaics | https://gsky.nci.org.au/ows/aster | WMS | not read | static | 200 | THREDDS `wx7/aster` catalogue returned 404; file paths in the AuScope registry not checked |

#### G4 Geophysics

| Name | Custodian / jur | Gives | Endpoint | Protocol | Licence | Cadence / size | V | Notes |
|---|---|---|---|---|---|---|---|---|
| GA geophysical grids | GA / AU | Gravity 2019 (free-air, Bouguer, residual), magnetics, radiometrics, AusArray; 101 layers | https://services.ga.gov.au/gis/geophysical-grids/wms and `/wcs` | WMS, WCS 2.0.1 | CC BY 4.0 | ns | 200 / 200 | Best live source for national grids |
| GA EGGS (depth and cover) | GA / AU | OZ SEEBASE 2021 depth to basement, sediment thickness, base Cenozoic/Mesozoic grids, AEM; 20 layers | https://services.ga.gov.au/gis/eggs/wms (`/wcs` advertised) | WMS (WCS nc) | CC BY 4.0 (GA 2026) | ns | 200 | SEEBASE is a Geognostics product; check third-party terms |
| GA geophysical surveys / MT | GA / AU | Survey outlines, seismic, magnetotellurics | https://services.ga.gov.au/gis/geophysical-surveys/ows; `/gis/magnetotellurics/ows` | WFS | ns | ns | nc (from AuScope registry) | |
| NCI THREDDS, project iv65 | GA, NCI / AU | National compilation NetCDFs (e.g. Gravmap2019) | https://thredds.nci.org.au/thredds/catalog/iv65/Geoscience_Australia_Geophysics_Reference_Data_Collection/national_geophysical_compilations/catalog.html | THREDDS: HTTP, OPeNDAP, NCSS, WMS, WCS | CC BY 4.0 (licence.txt, © GA 2020) | ns | 200; NCSS dataset page 200 | Parent collection `catalog.xml` returned 404 |
| NCI GeoNetwork | NCI / AU | Metadata for the NCI collections | https://geonetwork.nci.org.au/geonetwork/srv/eng/csw | CSW | – | – | 200 | |
| GA grid zips | GA / AU | Radmap v4 2019, TMI 2019 and other grids as zips | data.gov.au records linking to `https://d28rz98at9flks.cloudfront.net/<ecat-id>/…zip` | CKAN, bulk | ns on record | static; large | 200 (CKAN) | Files not downloaded |
| GADDS | GA / AU | Survey download | https://portal.ga.gov.au/persona/gadds | HTML only | ns | – | 200 | `gadds.ga.gov.au` and `geophysics.data.nci.org.au` returned proxy 502 |
| AusAEM | GA / AU | Packages and inversions | https://data.gov.au/data/api/3/action/package_search?q=AusAEM (123 hits) | CKAN, bulk | ns on record | per release | 200 | |
| DEA Explorer STAC | GA / AU | STAC root | https://explorer.dea.ga.gov.au/stac | STAC 1.1 | not read | – | 200 | Earth observation only; geophysics grids not confirmed as STAC or COG |
| QLD geophysics | GSQ / QLD | Airborne, gravity, MT and seismic survey outlines; state gravity, magnetic and radiometric images | QS/GeoscientificInformation/Geophysics/MapServer | ArcGIS REST | ns | ns | 200 | `GeophysicalImagery` also listed |
| NSW geophysical surveys | GSNSW / NSW | `geophys-surveys:*` (company and government, air and ground, seismic) | NSWPUB | WFS | CC BY 4.0 | ns | 200 | A `_no_download` layer flags restricted surveys |
| SA geophysical rasters | GSSA / SA | State images | https://services.sarig.sa.gov.au/raster/wms | WMS | not read | ns; ~1.1 MB capabilities | 200 | |
| WA MAGIX | GSWA / WA | Survey areas, lines, locations (DMIRS-055/056/057) | SLIP/Industry_and_Mining/MapServer | ArcGIS REST; grids via dasc.dmirs.wa.gov.au | CC BY 4.0 | ns | 200 | |
| VIC gravity | GSV / VIC | `gravity`, `lineaments_gravity` | VICWFS | WFS | CC BY 4.0 | ns | 200 | |

### Gaps and unverified items

- **NSW Legacy Mines Program:** not found. CKAN search for "legacy mines" on data.nsw returned 0, and no such layer is in the public GSNSW WFS.
- **NT legacy mines:** not found (data.nt search returned 0). All NTGS hosts were unreachable: geology.data.nt.gov.au (TLS chain fails verification), geoscience.nt.gov.au (403 Cloudflare), strike.nt.gov.au (502). NT geology, drilling and geophysics services are therefore unverified.
- **TAS:** all MRT endpoints are behind a Cloudflare challenge (403). Abandoned mines, tenements, drilling and geophysics are unverified; only LIST geology was reachable. No mining-lease layer was seen in the LIST `Public` services I read.
- **SA abandoned mines and VIC abandoned-mine program register:** no dedicated dataset found. VIC shafts and former mining features are the nearest.
- **Fossicking:** no spatial dataset found for VIC, WA, SA, TAS or NT (not searched exhaustively).
- **Historic field boundaries:** NSW mining divisions and historic goldfields not found; QLD has current districts only.
- **Mine subsidence:** only the NSW districts were found. QLD (e.g. Ipswich) and other registers were not searched.
- **Heritage:** NSW State Heritage Register, QLD Heritage Register, SA and NT registers not checked. Licences for the DCCEEW and WA rows were not read.
- **GA catalogue pages:** the ArcGIS REST root and www.geoscience.gov.au/web-services return 403 from here, so the GA service inventory is incomplete. Unconfirmed: a live regolith service, national faults/neotectonics, an ASUD REST API, a critical-minerals ArcGIS service.
- **GA licences on data.gov.au:** harvested records show "notspecified"; take the licence from eCat per record.
- **Geophysics delivery:** COG-on-S3 and STAC delivery of the national grids is not confirmed. SEED CKAN (datasets.seed.nsw.gov.au) returned 202 with an empty body; data.nsw.gov.au was used instead.
- **Feature counts:** only three are reported (QLD mine openings, WA tenements, GSQ package count); the rest were not counted.
- **`ns` licences on ArcGIS rows** (QLD, TAS LIST, NSW Spatial Services) mean the service itself states none; confirm against the catalogue record before reuse.


87 rows. About 60 were fetched from here; the rest are flagged "blocked", "no conn" or "not checked" rather than guessed. Trove's terms pages and several state sites could not be read, so their terms come from search snippets or are left open.

Legend:
- **Protocol**: AGS = ArcGIS REST.
- **Verification (V)**: HTTP status of the single request made. "000" = no connection through this environment's proxy (confirmed CONNECT 502 for two hosts, assumed the same for the rest). "ve" = verified earlier by you.
- **Licence**: "ns" = not stated in what was fetched. Licences marked "(CKAN)" are the catalogue's licence field.
- **Attrib / cadence**: "-" = none stated.

### G5 Terrain and imagery

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| DEA Landsat/S2 ARD | GA | AU | surface reflectance | https://explorer.dea.ga.gov.au/stac | STAC, COG | none | CC BY 4.0 | - | ve | |
| SRTM 1-second DEM | GA | AU | 30 m DEM | data.dea.ga.gov.au; STAC id `ga_srtm_dem1sv1_0` | STAC, COG | none | CC BY 4.0 | - | ve | id seen in collections list |
| Copernicus GLO-30 | ESA / AWS | global | 30 m DSM | AWS open data | COG | none | Copernicus | - | ve | |
| Historical Aerial Photography index | GA | AU | flight-line and frame index | GA FeatureServer | AGS | none | CC BY 4.0 | - | ve | |
| ELVIS | FSDF / GA | AU | LiDAR, 1/2/5 m DEMs, point clouds | https://elevation.fsdf.org.au/ | HTML, order by email | none | per-dataset | - | 200 portal; API WAF (ve) | no machine API from here |
| National 5 m DEM (LiDAR 2025) | GA | AU | 5 m bare-earth DEM, partial cover | https://services.ga.gov.au/gis/services/DEM_LiDAR_5m_2025/MapServer/WCSServer | WCS 2.0 | none | CC BY 4.0, http://creativecommons.org/licenses/by/4.0/legalcode | "© Commonwealth of Australia (Geoscience Australia) 2025" | 200 | Fees: NONE; older `DEM_LiDAR_5m` REST returns 404; used for the terrain views (D89) |
| Queensland Elevation DEM time series | Queensland Government | QLD | LiDAR DTMs at 1 m and 0.5 m by survey year, plus SRTM | https://spatial-img.information.qld.gov.au/arcgis/rest/services/Elevation/DEM_TimeSeries_AllUsers/ImageServer | AGS ImageServer (`query`, `exportImage`) | none | CC BY-NC 4.0 (data.qld.gov.au) | per survey | service description read 2026-12-16 (web fetch); not reachable from the build container | adapter built (`arcgis_image`), off under D85 until the owner decides (D89) |
| DEA Water Observations | GA | AU | per-scene water, frequency statistics | STAC ids `ga_ls_wo_3`, `ga_ls_wo_fq_cyear_3`, `ga_ls_wo_fq_myear_3`, `ga_s2_wo_provisional_3` | STAC, COG | none | CC-BY-4.0 (`ga_ls_wo_3` JSON) | - | 200 | |
| DEA Fractional Cover | GA | AU | bare / PV / NPV, annual percentiles | `ga_ls_fc_3`, `ga_ls_fc_pc_cyear_3` | STAC | none | CC-BY-4.0 | - | 200 | |
| DEA Geomedian annual | GA | AU | annual composites | `ga_ls8cls9c_gm_cyear_3`, `ga_ls7e_gm_cyear_3`, `ga_ls5t_gm_cyear_3` | STAC | none | not read per collection | - | 200 (list) | |
| DEA Land Cover | GA | AU | annual land cover classes | `ga_ls_landcover_class_cyear_3` (`_cyear_2` also present) | STAC | none | CC-BY-4.0 | - | 200 | |
| DEA Barest Earth | GA | AU | bare-soil composite | `landsat_barest_earth`, `ls8_barest_earth_albers`, `s2_barest_earth` | STAC | none | not read per collection | - | 200 (list) | |
| DEA OWS | GA | AU | rendered tiles and coverages of the above | https://ows.dea.ga.gov.au/ | WMS, WMTS, WCS | none | AccessConstraints "none" | - | 200 | capabilities document is 1.8 MB |
| QImagery | Qld DNRMMRRD | QLD | scanned historical air-photo frames, 1930s onward | https://qimagery.information.qld.gov.au/ | HTML | none to view | ns | - | 200 | REST folder `/QImagery` returns "499 Token Required" |
| Qld Imagery Footprint series | Qld | QLD | historical frame and project extents | https://spatial-gis.information.qld.gov.au/arcgis/rest/services/Imagery/ImageryFootprint/MapServer | AGS, WFS | none | CC BY 3.0 (CKAN) | - / non-regular | 200 (CKAN) | index only |
| Qld aerial ortho basemaps | Qld | QLD | latest and time-series orthophoto | https://spatial-img.information.qld.gov.au/arcgis/rest/services/TimeSeries/AerialOrtho_AllUsers/ImageServer | AGS Image | none | ns | "Includes material © State of Queensland…; © Planet Labs…" | 200 | third-party imagery inside; `Basemaps/EarliestAerialOrtho_AllUsers` switches off 12 Jan 2027; public tier is imagery 3 or more years old |
| NSW Historical Imagery | NSW Spatial Services | NSW | orthomosaics by year 1944–2005, frame index, viewer | https://portal.spatial.nsw.gov.au/tileservices/Hosted/HistoricalImagery1955/MapServer (one per year) | AGS tiles | none | ns in JSON | - | 200 | index: `…/Historical_Image_Index_view/FeatureServer`; viewer app id f7c215b8… |
| NSW Imagery (current) | NSW Spatial Services | NSW | best-available orthophoto | https://maps.six.nsw.gov.au/arcgis/rest/services/public/NSW_Imagery/MapServer | AGS | none | ns | "© Department of Customer Service 2020" | 200 | includes © AAM, Jacobs and other third parties |
| Vicmap Basemap (aerial) | Vic DTP | VIC | current aerial and carto tiles | https://base.maps.vic.gov.au/service?SERVICE=WMTS&REQUEST=GetCapabilities | WMTS | none technically | capabilities says "licensed service… annual license fee" | - | 200 | conflicts with open-data messaging elsewhere; confirm before proxying |
| Vic historical aerial photography | Land Use Victoria / Landata | VIC | 20th-century air-photo archive | https://www.land.vic.gov.au/maps-and-spatial/imagery | HTML, purchase | login / fee | not open | - | 403 Cloudflare | per search: public access via resellers; Image Web Server needs approved account |
| WA Locate imagery | Landgate | WA | statewide mosaic, "free, publicly available" | https://services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Locate/MapServer | AGS | none | ns | "Landgate / SLIP" | 200 | high-resolution and historical mosaics are subscription; Map Viewer Plus returned 202 empty |
| WA Historic Imagery | Landgate | WA | selected historic and oblique sets | …/SLIP_Public_Services/Historic_Imagery/MapServer | AGS | none | ns | - | 200 | patchy, not a state archive |
| SA imagery mosaic | Location SA | SA | PublicMosaic, SAGovMosaic | https://imagemap.geohub.sa.gov.au/mapproxy/wmts/1.0.0/WMTSCapabilities.xml | WMTS | none technically | "intended for use by Location SA subscribers only" | - | 200 | do not proxy without permission |
| SA historical air-photo centres | SA DEW | SA | photo-centre index | data.sa.gov.au dataset `historical-aerial-photography-photo-centres` | CKAN, bulk | none | CC BY (CKAN) | - | 200 | index only; scans on request |
| TAS orthophoto and air-photo index | NRE Tas (LIST) | TAS | state orthophoto, yearly mosaics 2020–26, photo centres | https://services.thelist.tas.gov.au/arcgis/rest/services/Basemaps/Orthophoto/MapServer; `/AerialPhotoViewer/*` | AGS | none | "Creative Commons BY-NC-ND 3.0 AU © State of Tasmania" | - | 200 | non-commercial, no derivatives |
| NT air-photo index | NT Govt (NTLIS) | NT | air-photo index 1940s onward | https://www.ntlis.nt.gov.au/imfPublic/sites/air_photo_index/ | HTML | none / purchase | ns | - | 404 (guide page); ArcGIS root 403 Cloudflare | archive contains culturally sensitive images, per the search snippet of a Library & Archives NT guide |
| GA Topographic Base Map / AUSTopo 250k | GA | AU | 250k topo base; AUSTopo sheet index | https://services.ga.gov.au/gis/rest/services/Topographic_Base_Map/MapServer; Digital Atlas `AUSTopo_250k_Map_Index` | AGS | none | CC BY 4.0 | "© Commonwealth of Australia (Geoscience Australia) 2016" | 200 | GA REST root listing returns 404; address services by name |
| Historic topo series (1:63,360, 1:253,440, R502 250k, 100k) | NLA; GA | AU | scanned sheets | https://www.ga.gov.au/applications/topographic-map-indexes; NLA catalogue / Trove | HTML; per-sheet downloads | none | per item | - | GA 200; `nla.gov.au/nla.map` 404 | no bulk API found; per search, NLA online maps are free to download and R502 sheets are on data.gov.au |
| Qld historical map series (topographic, cadastral, orthophoto, flood, exploration) | Qld | QLD | scanned map index and download links | data.qld.gov.au `historical-topographic-map-series-queensland`, `historical-cadastral-map-seriesqueensland`; WMS `Imagery/HistoricalPrintedMapExtents` | CKAN (CSV), WMS | none | CC BY 4.0 | - / not updated | 200 | |
| State topo raster services | LIST; NSW Spatial Services | TAS, NSW | Tasmap 25k/100k/250k; NSW Topo Map | `…/Basemaps/Tasmap100K/MapServer`; `…/public/NSW_Topo_Map/MapServer` | AGS | none | not read | - | 200 (listings) | |

### G6 Hydrology

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Geofabric (BoM host) | BoM | AU | streams, catchments, nodes | https://geofabric.bom.gov.au/simplefeatures/ows | WFS, WMS | none | CC BY (CKAN: 3.0 AU) | - | blocked from here (proxy 502) | |
| Geofabric (Digital Atlas mirror) | BoM / GA | AU | AHGF catchment, network streams, waterbodies | https://services-ap1.arcgis.com/ypkPEy1AmwPKGNNv/ArcGIS/rest/services/Geofabric_Surface_Hydrology_Network/FeatureServer | AGS | none | ns in JSON | "© Commonwealth of Australia (Bureau of Meteorology) 2022" | 200 | also `Geofabric_Hydrology_Reporting_Catchments`, `…_Cartography` |
| Geofabric bulk | BoM | AU | V2.1 / V2.1.1 geodatabases | data.gov.au dataset `d84e51f0-c1c1-4cf9-a23c-591f66be0d40` | bulk ZIP | none | CC BY 3.0 AU | "(c) Commonwealth of Australia (Bureau of Meteorology) 2014" | 200 | V3 not seen there |
| GA national surface hydrology | GA | AU | watercourse lines, points | not found | - | - | - | - | 404 on guessed service names | GA root listing disabled; needs the eCat record |
| NGIS bores | BoM | AU | bore locations, salinity, water level | Digital Atlas `Groundwater_Bores/FeatureServer`; https://www.bom.gov.au/water/groundwater/ngis/ | AGS; bulk | none | CC BY (CKAN: 3.0 AU) | "© Commonwealth of Australia (Bureau of Meteorology)" | 200, 200 | bore lithology and construction only in the bulk geodatabases |
| Water Data Online | BoM | AU | gauging time series | https://www.bom.gov.au/waterdata/services?service=SOS&request=GetCapabilities | SOS 2.0 | none | CC BY (BoM default) | - | 200 | |
| Springs database | Qld Herbarium | QLD (GAB) | spring locations and attributes | data.qld.gov.au `springs` | CKAN, ZIP | none | CC BY 4.0 | - | 200 | no national springs layer found |
| Australian Flood Risk Information Portal | GA | AU | flood study index and reports | https://afrip.ga.gov.au/flood-study-web/ | HTML; Digital Atlas `flood_study_summary_3ce61` | none | per study | - | 200 | individual studies carry their own rights |
| Qld FloodCheck | Qld | QLD | historic flood lines (1893, 1974, 2011), studies, gauges | https://spatial-gis.information.qld.gov.au/arcgis/rest/services/FloodCheck | AGS | none | not read | - | 200 | |
| NSW Flood Data Portal | NSW SES | NSW | flood studies | https://flooddata.ses.nsw.gov.au/ | HTML / CKAN-like | some login | per item | - | 200 | |

### G7 Land and access

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Qld DCDB / LPPF | Qld | QLD | parcels, tenure, localities, addresses | https://spatial-gis.information.qld.gov.au/arcgis/rest/services/PlanningCadastre/LandParcelPropertyFramework/MapServer | AGS, WMS | none | CC BY 4.0 (CKAN `cadastral-data-queensland-series`) | "© State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026" / nightly | 200 | Tenure layer covers Qld land tenure |
| NSW Land Parcel Property Theme | NSW Spatial Services | NSW | Lot, Property, Road, Easement | https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Land_Parcel_Property_Theme/FeatureServer | AGS | none | ns in JSON | - | 200 | also SIX `public/NSW_Cadastre`; `Cadastre_History` |
| Vicmap Property | Vic DTP | VIC | parcel and property polygons | https://opendata.maps.vic.gov.au/geoserver/wfs | WFS, WMS | none | CC BY 4.0 (CKAN) | - | 200 | |
| SA cadastre | Land Services SA / Location SA | SA | parcels | https://lsa2.geohub.sa.gov.au/server/rest/services | AGS | ? | ns | - | 403 | data.sa.gov.au search found only `hundreds` and `property-boundaries` (CC BY); open parcel layer not confirmed |
| WA cadastre | Landgate | WA | Cadastre (Polygon) LGATE-217; Cadastre (No Attributes) LGATE-001 | https://services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Property_and_Planning/MapServer | AGS | none for LGATE-001 | "Custom (Other)"; LGATE-217 is `fees_apply` | "SLIP / LANDGATE" | 200 | attributed cadastre is paid; Historical Cadastre is `mixed` |
| NT cadastre | NT DLPE (NTLIS) | NT | parcels | https://www.ntlis.nt.gov.au/arcgis/rest/services | AGS | ? | ns | - | 403 Cloudflare challenge | data.nt.gov.au has no cadastre dataset; NTLIS data supply agreements apply, per search |
| TAS cadastre | LIST | TAS | parcels with address | https://services.thelist.tas.gov.au/arcgis/rest/services/Public/CadastreParcels/MapServer | AGS | none | LIST Web Services Terms and Conditions (PDF linked in service) | "the LIST State of Tasmania" | 200 | open data: https://listdata.thelist.tas.gov.au/opendata/ (200) |
| ACT blocks and sections | ACT Govt (ACTmapi) | ACT | blocks, sections, easements | https://services1.arcgis.com/E5n4f1VY84i0xSjy/arcgis/rest/services/ACTGOV_BLOCKS/FeatureServer | AGS | none | not read | - | 200 (via ArcGIS search) | org root listing is empty; `data.actmapi.act.gov.au` gave 000 |
| WA Land Tenure | Landgate | WA | tenure, LGATE-226 | catalogue.data.wa.gov.au `land-tenure-226` | AGS | fee | Custom; `fees_apply` | - | 200 | not open |
| CAPAD 2024 | DCCEEW | AU | terrestrial and marine protected areas | https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/CAPAD/FeatureServer | AGS, WMS, WFS | none | CC BY 4.0 on the 2016 CKAN record; 2024 not read | "Australian Government, Department of Climate Change, Energy, the Environment and Water 2025" / biennial | 200 | same folder has `Indigenous_Protected_Areas`, `Regional_Forest_Agreements` |
| Tenure of Australia's forests 2023 | ABARES | AU | forest tenure raster, incl. multiple-use (state) forest | data.gov.au `tenure-of-australia-s-forests-2023` | bulk GeoTIFF | none | CC BY 4.0 | - | 200 | |
| State public land layers | Vic DEECA; WA DBCA | VIC, WA | PLM25; Legislated Lands and Waters DBCA-011 | data.vic `public-land-management-plm25`; data.wa `dbca-legislated-lands-and-waters` | CKAN, WFS | none | CC BY 4.0; CC BY-NC 4.0 (WA) | - | 200 | WA layer is non-commercial; Forestry Corporation NSW not found |
| National Roads | GA (Digital Atlas) | AU | national road centrelines | https://services-ap1.arcgis.com/ypkPEy1AmwPKGNNv/ArcGIS/rest/services/National_Roads/FeatureServer | AGS | none | ns | - | 200 | |
| State roads and tracks | Qld; SA; WA | QLD, SA, WA | roads and tracks | data.qld `queensland-roads-and-tracks`; data.sa `roads`; data.wa `roads-lgate-012` | CKAN, AGS | none (WA fee) | CC BY 4.0; CC BY; WA `fees_apply` | - | 200 | NSW: `NSW_Transport_Theme` includes classified fire trails |
| OpenStreetMap | OSMF | global | roads, tracks, some mine features | https://www.openstreetmap.org/copyright | bulk, Overpass, XYZ | none | ODbL 1.0 | "© OpenStreetMap contributors" | 200 | share-alike on derived databases; keep separate from CC BY tables; tile usage policy forbids heavy proxying |
| Catchment Scale Land Use 2023 | ABARES | AU | ALUM-classified 50 m land use | https://explorer.dea.ga.gov.au/stac/collections/abares_clum_2023 (also `abares_clum_2020`) | STAC; bulk | none | CC BY 4.0 on the 2020 CKAN record | - | 200 | ABARES page gave 000 |
| Native title spatial data | NNTT | AU | determinations, outcomes, claims register, schedule, ILUAs, RATSIB, future acts | https://services2.arcgis.com/rzk7fNEt0xoEp3cX/ArcGIS/rest/services/NNTT_Custodial_AGOL/FeatureServer | AGS | none | ns in JSON | "National Native Title Tribunal, © Commonwealth of Australia" | 200 | boundaries are indicative, not the legal register |
| AHIMS | Heritage NSW | NSW | Aboriginal sites register | heritage.nsw.gov.au AHIMS page | web service, login | login, fees | not open | - | 000; old environment.nsw URL 404 | site locations restricted; searches for due diligence only (from memory) |
| Qld Aboriginal and Torres Strait Islander cultural heritage database | Qld DWATSIPM | QLD | site register; party boundaries are open | https://culturalheritage.datsip.qld.gov.au/achris/public/home | HTML, login | login for land users | database not open; party boundaries CC BY 3.0 (CKAN) | - | 000; CKAN 200 | only `cultural-heritage-party-boundaries-queensland` is safe to reference |
| ACHRIS; Areas of Cultural Heritage Sensitivity | First Peoples–State Relations | VIC | register (restricted); sensitivity polygons (open) | https://achris.vic.gov.au/; data.vic `areas-of-cultural-heritage-sensitivity` | HTML; CKAN, WFS | login; none | register restricted; polygons CC BY 4.0 | - | 200; 200 | sensitivity areas are planning triggers, not site locations |
| WA Aboriginal Cultural Heritage Register (DPLH-099) | DPLH | WA | registered and lodged places; survey areas | data.wa `aboriginal-cultural-heritage-register` | AGS, WFS, bulk | SLIP login (`open_login`) | "Custom (Active Acceptance)" | - | 200 | licence must be accepted; do not redistribute; some locations generalised or restricted |
| SA, TAS, NT, ACT Aboriginal heritage registers | AAR SA; AHT; AAPA; ACT Heritage | SA, TAS, NT, ACT | registers | https://www.aapant.org.au/ (NT) | request only | application | not open | - | NT 200; others not checked | NT sacred-site information is by request (from memory); assume all four are restricted |
| Australian Heritage Database | DCCEEW | AU | NHL, CHL, RNE records | http://www.environment.gov.au/cgi-bin/ahdb/search.pl | HTML | none | ns | - | 200 | dcceew.gov.au pages gave 000 |
| National, Commonwealth and World Heritage spatial | DCCEEW | AU | list boundaries | …/ogc_services/National_Heritage_List/FeatureServer (also `Commonwealth_Heritage_List`, `World_Heritage_Areas`) | AGS | none | ns | "Australian Government Department of the Environment, 2016" | 200 | some Indigenous places generalised (not confirmed) |
| Queensland Heritage Register | Qld DETSI | QLD | places and boundaries | data.qld `heritage-register-boundaries-queensland` | CKAN, bulk | none | CC BY 4.0 | - | 200 | |
| NSW State Heritage Register | Heritage NSW | NSW | items, curtilages | https://www.hms.heritage.nsw.gov.au/ | HTML | none | ns | - | 403; SEED CKAN 202 empty | blocked from here |
| Victorian Heritage Register and Database API | Heritage Victoria | VIC | register polygons; database API | data.vic `victorian-heritage-register`, `victorian-heritage-database-api` | WFS; REST | none | CC BY 4.0 | - | 200 | |
| SA Heritage Places; WA State Register (DPLH-006) | SA DHUD; WA Heritage Council | SA, WA | heritage places | data.sa `sa-heritage-places`; data.wa `heritage-council-wa-state-register` | CKAN, AGS, WFS | none | CC BY; Custom (Active Acceptance) | - | 200 | TAS and NT heritage registers not found on CKAN |

### G8 Places and names

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Composite Gazetteer of Australia | GA / ICSM | AU | approved place names | https://services.ga.gov.au/gis/rest/services/Composite_Gazetteer_of_Australia/MapServer (WFS: `/gis/services/…/WFSServer`) | AGS, WFS, WMS | none | CKAN "notspecified"; RDA record says CC BY 4.0 (search) | "Geoscience Australia" | 200 | licence conflict; viewer https://placenames.fsdf.org.au/ (200) |
| Qld place names gazetteer | Qld | QLD | names, incl. historical | data.qld `place-names-gazetteer-queensland`; AGS `Location/QldPlaceNames` | CKAN, AGS, WMS | none | CC BY 4.0 | - | 200 | |
| NSW Geographical Names Register | GNB | NSW | names, origins | https://www.gnb.nsw.gov.au/ | HTML | none | ns | - | 200 | |
| VICNAMES | Geographic Names Victoria | VIC | names, historical information | https://maps.land.vic.gov.au/lassi/VicnamesUI.jsp | HTML | none | CC BY 3.0 AU on the data.gov.au record | - | 200 | |
| SA State Gazetteer | SA | SA | names | data.sa `gazetteer` | CKAN, bulk | none | CC BY | - | 200 | |
| GEONOMA (LGATE-013) | Landgate | WA | names | data.wa `geographic-names-geonoma` | AGS, bulk | none (`open`) | Custom (Other) | - | 200 | |
| Placenames Tasmania; NT Place Names Register | NRE Tas; NT | TAS, NT | names, history | https://www.placenames.tas.gov.au/; https://www.ntlis.nt.gov.au/placenames/ | HTML | none | ns | - | 200; 200 | |
| ASGS 2021 (suburbs and localities, LGA) | ABS | AU | statistical and locality boundaries | https://geo.abs.gov.au/arcgis/rest/services/ASGS2021 | AGS | none | CC BY 4.0 (ABS default, not re-read) | - | 200 | SAL = suburbs and localities |
| G-NAF; Geoscape Administrative Boundaries | Geoscape / DISR | AU | addresses; localities, LGAs | data.gov.au `geocoded-national-address-file-g-naf`, `geoscape-administrative-boundaries` | bulk ZIP | none | CC BY 4.0 (CKAN) | - / quarterly (from memory) | 200 | the G-NAF EULA's restriction on mail-out use was not re-read |
| Australian National Placenames Survey | ANPS / Placenames Australia | AU | historic and Indigenous toponymy | https://www.anps.org.au/ | HTML | none | ns | - | 200 | best source for obsolete names; no API |

### G9 Historic and documentary

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Trove API v3 | NLA | AU | newspapers, maps, images, gazettes | https://api.trove.nla.gov.au/v3 | REST | key | Trove API Terms of Use (non-commercial version): https://trove.nla.gov.au/about/create-something/using-api/trove-api-terms-use | - | root 200; `/result` 401 "No API key found in request" | docs and terms pages blocked by an Anubis bot check, so not read; per search snippets: terms cover metadata, 200 calls/min with key (10 without), keys expire after 12 months, v2 retired Sept 2024; what may be stored is unconfirmed, so store ids and links only until the terms are read |
| PROV catalogue API | Public Record Office Victoria | VIC | series and item metadata, incl. Mines Department | https://api.prov.vic.gov.au/search/query | REST (Solr) | none | ns | - | 200 (31,069 hits for "mine") | parish plans and mining survey records are in the catalogue |
| ArchivesSearch; QSA open indexes | Queensland State Archives | QLD | catalogue; index CSVs | https://www.archivessearch.qld.gov.au/; data.qld.gov.au | HTML; CKAN | none | CC BY 4.0 (indexes) | - | 200 | no documented API found |
| SROWA catalogue | State Records Office WA | WA | archive catalogue | https://archive.sro.wa.gov.au/ | HTML | none | ns | - | 200 (redirect page) | no API found |
| SLNSW collection API | State Library NSW | NSW | collection metadata | not found | - | - | - | - | `api.sl.nsw.gov.au` 000; docs page 404 | search found only a GitHub organisation and data.nsw "Collections" |
| SLQ; SLV | State Libraries | QLD, VIC | maps, photographs | https://www.slq.qld.gov.au/; https://www.slv.vic.gov.au/ | HTML | none | per item | - | 200; 200 | much of this is harvested into Trove |
| NSW Historical Land Records Viewer | NSW LRS | NSW | parish, county and pastoral maps | https://hlrv.nswlrs.com.au/ | HTML | none | ns | - | 403 | blocked from here; operated by a private concession holder, so check terms |
| Qld historical cadastral maps | Qld | QLD | parish and county map scans | see G5 Qld historical map series | CKAN, WMS | none | CC BY 4.0 | - | 200 | |
| Annual Reports, Departments of Mines | parliaments; NLA | states | digitised reports | not found as one source | - | - | - | - | parliament.vic.gov.au 403 Cloudflare | candidates are Trove and state parliamentary papers; not verified |

### G10 Hazards and safety

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Historical Bushfire Boundaries | GA (Digital Atlas) | AU | national fire extents | …/ypkPEy1AmwPKGNNv/ArcGIS/rest/services/Bushfire_Boundaries_Historic_Dec_view/FeatureServer | AGS | none | ns | - | 200 | also `Near_Real_Time_Bushfire_Boundaries_view` |
| NSW Fire History; Bush Fire Prone Land | NSW RFS | NSW | fire scars; bush fire prone land | https://portal.spatial.nsw.gov.au/server/services/Hosted/NSW_Fire_History_AFAC/MapServer/WFSServer; `…/Hosted/NSW_BushFire_Prone_Land/FeatureServer` | WFS, AGS | none | not read | - | found via portal search (200); not hit directly | |
| Qld fire history; bushfire prone area | QPWS; QFD | QLD | park fire history; prone areas | data.qld `fire-history-queensland-parks-and-wildlife-service`, `bushfire-prone-area-queensland-series` | CKAN, bulk | none | CC BY 4.0 | - | 200 | parks estate only |
| Vic fire history; designated bushfire prone area | DEECA | VIC | fire records and scars; prone areas | data.vic `fire-history-records-of-fires-across-victoria`, `designated-bushfire-prone-area-bpa` | WFS, bulk | none | CC BY 4.0 | - | 200 | |
| SA, WA, NT fire | DEW; DBCA and DFES; NT | SA, WA, NT | fire history; WA bush fire prone areas | data.sa `fire-history`; data.wa `dbca-fire-history` (DBCA-060); SLIP `Bush_Fire_Prone_Areas`; data.nt `nt-fire-history` | CKAN, AGS | none (WA login) | CC BY; CC BY 4.0; CC BY | - | 200 | |
| DEA Hotspots | GA | AU | satellite fire detections | https://hotspots.dea.ga.gov.au/ | WMS, WFS, HTML | none | CC BY 4.0 (not re-read) | - | 200 | not for safety-of-life use |
| NSW Mine Subsidence Districts | Subsidence Advisory NSW / Spatial Services | NSW | district polygons | https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Administrative_Boundaries_Theme/FeatureServer/7 | AGS | none | ns in JSON | - | 200 | agency page https://www.nsw.gov.au/subsidence-advisory (200); districts are regulatory areas, not mapped workings |
| NSW EPA notified contaminated sites | NSW EPA | NSW | notified sites list | https://www.epa.nsw.gov.au/your-environment/contaminated-land/notified-and-regulated-contaminated-land/list-of-notified-sites | HTML | none | ns | - | 200 | |
| Vic EPA Priority Sites Register | EPA Victoria | VIC | points and polygons | data.vic `epa-victoria-priority-sites-register-psr-location-points` | CKAN, bulk | none | CC BY 4.0 | - | 200 | |
| WA Contaminated Sites Database (DWER-059) | DWER | WA | classified sites | data.wa `contaminated-reported-sites-dwer-059` | AGS, WFS, WMS | none (`open`) | Custom (Active Acceptance) | - | 200 | the restricted set, DWER-073, is government only |
| Qld EMR and CLR | Qld DETSI | QLD | per-lot register searches | https://www.qld.gov.au/environment/management/environmental/contaminated-land/registers | HTML, paid search | fee | not open | - | 200 | no bulk or spatial release |
| Defence UXO map | Dept of Defence | AU | UXO-affected site categories | https://uxo-map.defence.gov.au/ | HTML app | none | ns | - | 200; uxo.defence.gov.au 000; whereisuxo.org.au blocked (proxy 502) | no Defence download found; link out only, do not copy; WA catalogue has an `unexploded-ordnance` record, per search |

### G11 Climate

| name | custodian | jur | gives | endpoint | protocol | auth | licence | attrib / cadence | V | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| Climate Data Online | BoM | AU | station rainfall, temperature and more | https://www.bom.gov.au/climate/data/ | HTML, per-station files | none | CC BY 4.0 where stated; otherwise BoM default terms (https://www.bom.gov.au/other/copyright.shtml) | "Bureau of Meteorology, © Commonwealth of Australia. Licensed from the Commonwealth of Australia under a Creative Commons Attribution 4.0 International licence." | 200; 200 | no official bulk API; some products need a data licence agreement; separate terms for Indigenous weather knowledge |
| AGCD gridded climate | BoM / NCI | AU | 5 km daily and monthly grids | https://thredds.nci.org.au/thredds/catalog/zv2/agcd/v1-0-2/catalog.html | THREDDS (OPeNDAP, HTTP) | none | not read | - | 200 | |
| SILO API | Qld DETSI (Long Paddock) | AU | patched-point and data-drill daily climate, 1889 to yesterday | https://www.longpaddock.qld.gov.au/cgi-bin/silo/PatchedPointDataset.php (and `DataDrillDataset.php`) | REST | none; email parameter for data requests (from memory) | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ | acknowledge SILO and indicate changes / daily | 200 | station lookup worked without a key |
| SILO gridded (S3) | Qld | AU | annual NetCDF per variable | https://s3-ap-southeast-2.amazonaws.com/silo-open-data/Official/annual/index.html | bulk (S3) | none | CC BY 4.0 | - | 200 | large files; reference, do not copy |

### Gaps and unverified

- **Blocked from here**
- Proxy 502 or no connection: `geofabric.bom.gov.au`, `whereisuxo.org.au`, `uxo.defence.gov.au`, dcceew.gov.au heritage pages, agriculture.gov.au (ABARES), heritage.nsw.gov.au (AHIMS), the Qld cultural heritage database, `data.actmapi.act.gov.au`, `api.sl.nsw.gov.au`, `data.environment.sa.gov.au`.
- 403 or bot challenge: NTLIS ArcGIS, land.vic.gov.au, NSW HLRV, NSW Heritage HMS, the SA LSA server, parliament.vic.gov.au, Trove documentation and terms (Anubis).
- 202 with empty body: SEED NSW CKAN, Landgate Map Viewer Plus.
- **Not found**
- GA national surface hydrology service.
- A national springs dataset.
- An SLNSW API.
- A single source for Mines Department annual reports.
- An open SA parcel cadastre.
- An NT cadastre or NT heritage register on data.nt.gov.au.
- Forestry Corporation NSW state forest layer.
- A Victorian open historical air-photo service.
- A GA scanned 1:63,360 or 1:100k historical sheet service.
- **Licence conflicts to resolve before proxying**
- Vicmap Basemap capabilities says licensed and fee-based.
- SA imagemap says subscribers only.
- Composite Gazetteer is "notspecified" on data.gov.au but CC BY 4.0 elsewhere.
- TAS orthophoto is BY-NC-ND.
- WA "Custom" licences need acceptance, and several layers are `fees_apply`.
- Qld and NSW imagery embed third-party copyright.
- **From memory, not confirmed today**
- AHIMS login and fee model.
- Access rules for the SA, TAS, NT and ACT Aboriginal heritage registers.
- The G-NAF EULA mail-use restriction.
- SILO's email parameter.
- ABS and DEA Hotspots licences.
- **Aboriginal cultural heritage**: none of the site registers should be proxied or copied. Only the Qld party boundaries, the Vic sensitivity areas and NNTT layers are open, and NNTT's are indicative only.

