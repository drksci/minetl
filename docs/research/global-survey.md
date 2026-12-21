# Global survey of open mine-data sources (planned catalogue)

**Status:** survey, 2026-12-21. Every entry is `status: planned`; none is wired into ingestion.
Owner brief: "run a background survey and add all relevant sources globally (and subsources for
enrichment etc.); mark them as planned".

## Where things live

- Primary sources (sites, occurrences, deposits, abandoned-mine and mine-feature inventories):
  `catalog/sources/<cc>.yaml`, one file per country, sub-national entries in the same file
  (`admin1`). `eu` is EU-wide, `gl` Greenland, `xx` global. Australia's file is untouched.
- Enrichment subsources (documents, plans, imagery, terrain, tenure, history, hazards):
  `catalog/enrich/sources/<cc>.yaml`. The architecture does not yet say where enrichment
  sources live, so this directory is a proposal; move it when ARCHITECTURE.md decides.
- US federal primary datasets and Czech primary sources are catalogued on branch
  `claude/global-sources`, not here. US federal and Czech *enrichment* entries are here.

## Schema

au.yaml's keys where they apply (`title`, `publisher`, `country`, `admin1`, `url`, `kind`,
`licence`, `licence_url`, `crs`, `cadence`), plus `redistribute: yes|no|unclear`, `language`,
`size` (only if the source states it), `role`, `stream` (enrichment), `status: planned`,
`verified` with `verified_on`, `verify_note` or `note` when false, and `link_only: true`.
`verified: true` means a plain HTTP request this session returned 200/206. It says nothing about
licence or schema. Licences not read on the publisher's page are `unknown` or
`licence_evidence: inferred`.

## Totals

| Layer | Entries | verified true |
|---|---|---|
| catalog/sources | 256 | 178 |
| catalog/enrich/sources | 262 | 174 |

Link-only entries: 193.

## Americas

| country | #primary | #enrichment | licence openness | best next slice |
|--|--|--|--|--|
| AR | 2 | 2 | unknown (not found) | ar_segemar_sigam |
| BO | 1 | 1 | unknown (not found) | - |
| BR | 3 | 3 | mostly unknown/CC-BY on dados.gov.br | br_anm_sigmine / br_sgb_geosgb |
| CA | 26 | 28 | OGL-Canada/BC/ON open; others unknown | ca_bc_dc_minfile (OGL-BC, CKAN API) ; ca_on_geohub |
| CL | 3 | 4 | unknown (not found) | cl_sernageomin_faenas |
| CO | 2 | 2 | unknown (not found) | co_anm_anna |
| DO | 1 | 0 | unknown (not found) | - |
| EC | 1 | 0 | unknown (not found) | - |
| GY | 1 | 0 | unknown (not found) | - |
| JM | 1 | 0 | unknown (not found) | - |
| MX | 2 | 3 | Libre Uso MX (datos.gob.mx) | mx_sgm_dataset |
| PA | 1 | 0 | unknown (not found) | - |
| PE | 3 | 2 | unknown (not found) | pe_ingemmet_geocatmin |
| US | 46 | 45 | federal enrichment public domain; state primary licences unknown | us_co_dnr_gis / us_wa_dnr_geoportal (ArcGIS services); enrich us_usgs_3dep |
| VE | 1 | 0 | unknown (not found) | - |

### Gaps
- US state licences are almost all unrecorded (unknown); most state entries are landing pages (kind html), needing per-agency GIS service discovery.
- No state AML inventories confirmed as downloadable GIS in this pass except via ArcGIS roots (CO DNR root 404, recheck).
- Missing: NY, ME, VT, NH, MD, GA, SC, FL, ND, NE, KS, AR, LA, WI, IA; Canada PEI; Central America beyond PA/DO; Uruguay, Paraguay, Cuba, Honduras, Nicaragua, Costa Rica.
- 62 entries unverified (403/404/000/202); many are bot-protected or transient; apply D83 ladder.

### Link-only entries
- us_ia_archive
- us_rumsey
- us_co_hn
- us_ca_cdnc
- us_ut_news
- us_mt_news
- us_wa_news
- us_or_news
- us_az_memory
- us_tx_portal
- us_ny_news
- us_il_idnc
- ca_lac
- ca_canadiana
- ca_hist_places
- ca_bc_archives
- ca_qc_banq
- ca_yt_archives
- ca_peel
- cl_bnd
- cl_memoria
- br_hemeroteca

## Europe

| country | #primary | #enrichment | licence openness | best next-slice candidate |
|---|---|---|---|---|
| AT | 3 | 2 | unknown (BEV CC BY) | GBA GIS services |
| BE | 4 | 3 | unknown | DOV Vlaanderen |
| BG | 2 | 0 | unknown | identify agency |
| CH | 3 | 2 | unknown | swisstopo/geo.admin |
| CZ | 0 | 10 | CC BY (CUZK) / unread | (enrichment only) CUZK DMR 5G LiDAR |
| DE | 12 | 11 | unknown; state DL-DE licences likely | Sachsen GeoMIS / NRW opengeodata (survey layers per state) |
| DK | 2 | 2 | unknown | GEUS data portal |
| EE | 1 | 0 | unknown | Maa-amet mineral deposits registry |
| ES | 3 | 4 | unknown | IGME ArcGIS REST |
| EU | 10 | 4 | mixed/unknown | INSPIRE Mineral Resources via EGDI |
| FI | 3 | 3 | CC BY 4.0 | GTK ArcGIS REST (CC BY 4.0) |
| FR | 6 | 7 | Licence Ouverte (assumed) | BRGM geoservices WFS + Georisques API (Licence Ouverte) |
| GB | 6 | 20 | OGL for MRA/Coal Authority; BGS and NI unread | Coal Authority mine entries (OGL, 172k points) |
| GL | 1 | 0 | unknown | Greenland MinEx portal (403) |
| GR | 2 | 0 | unknown | HAGMR |
| HU | 2 | 1 | unknown | MBFSZ |
| IE | 4 | 5 | CC BY 4.0 | GSI mineral localities ArcGIS REST (CC BY 4.0) |
| IT | 2 | 2 | unknown | ISPRA mine dismesse |
| LT | 1 | 0 | unknown | LGT |
| LV | 2 | 0 | unknown | LVGMC |
| NL | 2 | 3 | unknown (AHN CC0) | DINOloket (Limburg coal) |
| NO | 3 | 3 | NLOD (per Geonorge) | NGU m4eu WFS (NLOD) |
| PL | 3 | 2 | unknown | PGI MIDAS |
| PT | 4 | 2 | unknown | LNEG/SIORMINP (retry network) |
| RO | 1 | 1 | unknown | IGR |
| RS | 2 | 0 | unknown | GZS |
| SE | 2 | 4 | CC0 (assumed) | SGU open data OGC API |
| SK | 2 | 0 | unknown | Geofond (retry; 403) |
| UA | 2 | 0 | unknown | Derzhgeonadra |

Totals: 90 primary, 91 enrichment; verified true 125, false 56; link-only 49.

### Gaps
- Licences are mostly unread (licence_evidence: inferred, or `unknown`); only GSI Ireland, Coal Authority and NGU had licence wording seen in search snippets.
- 56 entries unverified: timeouts (no response) from PT, RO, BG, HU, GR, CZ geology.cz, some DE/AT hosts, and 403s from BGS REST, GEODERIS, Canmore, Coflein, Historic England, sodir, geology.sk, greenmin.gl. Access ladder (D83) not yet tried.
- Dataset-level endpoints (WFS/REST layers) were found only for IE, NO, GB Coal Authority, FI/SE hubs; most others are portal landing pages needing a follow-up session to locate layers.
- Not covered: Balkan states beyond RS (HR, SI, BA, MK, AL, ME, XK), Cyprus, Malta, Iceland, Luxembourg, Czech primary (other agent), Scotland/Wales-specific mining datasets, Cornwall/Devon and Welsh HERs by authority, DE states Saarland, Berlin, Hamburg, Bremen, Schleswig-Holstein, MV.
- BGS BRITPITS dataset URL is the MineralsUK page; the dataset page 404'd.

### Link-only entries
- at_anno
- be_kbr
- be_belgicapress
- ch_e_newspaperarchives
- cz_kramerius
- cz_npu_katalog
- cz_nacr
- cz_mapy_arcanum
- de_slub
- de_montandok
- de_bw_landesarchiv
- de_sn_staatsarchiv
- dk_kb
- es_bne_hemeroteca
- es_pares
- eu_europeana
- fi_digi
- fr_bnf_gallica
- fr_retronews
- fr_archives_nationales
- gb_mra_mine_plans
- gb_bgs_nrgc
- gb_bgs_ngdc
- gb_nls_os_maps
- gb_hes_canmore
- gb_rcahmw_coflein
- gb_he_heritage_gateway
- gb_he_nhle
- gb_nlw_welsh_newspapers
- gb_bna
- gb_dmm
- gb_cornish_mining
- gb_tna_discovery
- hu_arcanum
- ie_heritagemaps
- ie_nms_historic_env
- ie_buildings
- ie_osi_historic
- ie_ina
- it_igm
- it_catalogo_beni
- nl_delpher
- nl_rce
- no_nb
- pl_polona
- pt_patrimonio
- se_riksarkivet
- se_kb_tidningar
- se_raa_fornsok

## Africa, Asia-Pacific, global

Totals: 72 primary + 81 enrichment = 153 entries; 105 verified (plain request 200/206 on 2026-12-21), 48 not verified.

| Country | #primary | #enrichment | Licence openness | Best next-slice candidate |
|---|---|---|---|---|
| XX global | 24 | 35 | Mostly open (OSM ODbL, Wikidata CC0, USGS PD, Copernicus, Maus CC-BY-SA) | OSM mine/quarry tags via Geofabrik + Maus v2 polygons |
| NZ | 4 | 8 | LINZ CC BY; GNS GERM restrictive/unclear | GNS GERM (confirm terms), LINZ imagery/DEM |
| ZA | 3 | 4 | Unknown (CGS requests by email) | CGS RSA mineral resource service; SANBI abandoned mines 2012 (403) |
| IN | 3 | 1 | Bhukosh needs login: link only | none open found |
| JP | 2 | 2 | MLIT/GSJ terms CC BY-compatible, unconfirmed | MLIT KSJ mine-related layers |
| KR | 3 | 1 | Unknown | MIRECO abandoned mines via data.go.kr |
| ID/PH | 2 / 2 | 0 / 1 | Unknown (MGB 403) | ESDM geoportal; PH geoportal |
| TZ, KE, NG, MZ, ML, ZM, CD, GH | 1-2 each | 0 | Unknown (online cadastres) | Tanzania Mining Cadastre (reachable) |
| NA, BW, ZW, MA | 1 each | 0 | Unknown | none located |
| PG, MN, KZ, CN, VN, PK, LK, FJ, TH, MY, TR, SA, IL, KG | 1 each | MN 1 | Unknown | none open found |
| AU (enrichment file only) | n/a | 28 | CC BY common (GA, ELVIS, DEA); state archives per item | ELVIS lidar, DEA STAC, QDEX/WAMEX/DIGS reports |

### Gaps
- Almost no African or Asian survey publishes a licence-clear, machine-readable mine inventory; entries are portals, licence unknown.
- Not located: Namibia, Botswana, Zimbabwe, Morocco, Myanmar, Laos, Egypt, Guinea, Iran, Uzbekistan data URLs (several sites timed out).
- USGS Africa/Southwest Asia GIS compilation pages: URLs not found (dropped, not invented). Mindat, GEM, WDPA, HathiTrust block or restrict plain requests.
- Many 000 results were 15s timeouts, retry later.

### Link-only entries
xx_mindat_localities, xx_wdpa, xx_fabdem (CC BY-NC-SA), xx_acled, xx_hathitrust, in_gsi_bhukosh, za_ngi_aerial.

## Caveats

- About a third of entries are `verified: false`: 403s (apply the access ladder of D83),
  timeouts and TLS failures (retry later). None was probed beyond a plain request.
- Most state, provincial and African/Asian entries are portal landing pages, not dataset
  endpoints; the first task of any slice is finding the service URL and reading the licence.
- Recalled licences are marked inferred; read the publisher's statement before any
  `redistribute: true`.
