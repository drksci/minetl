# Licences and sources

Generated from `catalog/sources/` by `python -m ama.licences`. Do not edit.

Each record in this dataset carries the id and licence of the source it came from.
Upstream terms govern upstream data; see `LICENSE-DATA`. This is a reading of
published terms, not legal advice.

## SA Mines and Mineral Deposits (SARIG MINDEP)

- Source id: `au_sa_mindep`
- Publisher: Geological Survey of South Australia, Department for Energy and Mining
- Endpoint: https://services.sarig.sa.gov.au/vector/mines_and_mineral_deposits/wfs (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **inferred**, checked 2026-12-13. WFS capabilities state fees NONE and access constraints NONE. The publisher releases its sibling SARIG datasets (major mines, tenements, drillholes) on data.sa.gov.au as Creative Commons Attribution. No licence statement was found for this exact layer. (https://data.sa.gov.au/data/dataset/south-australian-major-mines-quarries)
- Required attribution: Department for Energy and Mining, the Government of South Australia, Mines and Mineral Deposits, sourced from SARIG
- Committed to this repository: yes

## Queensland Mines and Mineral Occurrences (MINOCC)

- Source id: `au_qld_minocc`
- Publisher: Queensland Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development
- Endpoint: https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/MiningResources/MapServer/12 (arcgis)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. data.qld.gov.au record queensland-coal-petroleum-mineral-occurrence-series lists Creative Commons Attribution 4.0. (https://www.data.qld.gov.au/dataset/queensland-coal-petroleum-mineral-occurrence-series)
- Required attribution: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026
- Committed to this repository: yes

## Queensland coal mines, projects and occurrences (MiningResources layers 2, 101 to 105)

- Source id: `au_qld_coal`
- Publisher: Queensland Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development
- Endpoint: https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/MiningResources/MapServer/2 (staged)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-14. data.qld.gov.au record queensland-coal-petroleum-mineral-occurrence-series lists Creative Commons Attribution 4.0. (https://www.data.qld.gov.au/dataset/queensland-coal-petroleum-mineral-occurrence-series)
- Required attribution: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026
- Committed to this repository: yes

## Queensland mineral occurrence database, April 2017 release (sites absent from the live layer)

- Source id: `au_qld_minocc_db`
- Publisher: Queensland Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development
- Endpoint: https://geoscience.data.qld.gov.au/data/dataset/009faa84-8267-4ce7-a6a7-36073cd5f797/resource/fdc7b7ff-1d86-4672-ab16-8b354ed6d302/download/queensland-mineral-occurrence-data.zip (staged)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-14. data.qld.gov.au record queensland-coal-petroleum-mineral-occurrence-series lists Creative Commons Attribution 4.0. (https://www.data.qld.gov.au/dataset/queensland-coal-petroleum-mineral-occurrence-series)
- Required attribution: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026
- Committed to this repository: yes

## Northern Territory Mineral Occurrences (MODAT)

- Source id: `au_nt_modat`
- Publisher: Northern Territory Geological Survey
- Endpoint: https://geoscience.nt.gov.au/contents/prod/Downloads/Mineral_Deposits/MINERALOCCURRENCES_csv.zip (csv_zip)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. NTLIS metadata states CC BY 4.0 International, on the condition that the Northern Territory of Australia (Northern Territory Geological Survey) is attributed. (https://data.nt.gov.au/)
- Required attribution: Northern Territory of Australia (Northern Territory Geological Survey)
- Committed to this repository: yes

## NSW Mines (Geological Survey of NSW MineView)

- Source id: `au_nsw_mineview`
- Publisher: Geological Survey of NSW
- Endpoint: https://gs.geoscience.nsw.gov.au/geoserver/ows (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's own WFS GetCapabilities (service metadata) gives AccessConstraints 'CC-BY-4.0 International Attribution' and Fees NONE. No attribution wording beyond naming the Geological Survey of NSW was found; no separate catalogue record for this layer was located. (https://gs.geoscience.nsw.gov.au/geoserver/ows?service=WFS&version=2.0.0&request=GetCapabilities)
- Required attribution: Geological Survey of NSW
- Committed to this repository: yes

## WA MINEDEX mines and mineral deposits

- Source id: `au_wa_minedex`
- Publisher: Department of Energy, Mines, Industry Regulation and Safety (Western Australia)
- Endpoint: https://public-services.slip.wa.gov.au/public/rest/services/SLIP_Public_Services/Industry_and_Mining/MapServer/0 (arcgis)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The WA data catalogue record minedex-dmirs-001 (Minedex DMIRS-001, owner Department of Energy, Mines, Industry Regulation and Safety) lists Creative Commons Attribution 4.0. The ArcGIS layer's own copyright text only says 'SLIP / DMIRS'; the attribution wording here follows the State convention and is not a quoted publisher instruction. (https://catalogue.data.wa.gov.au/dataset/minedex-dmirs-001)
- Required attribution: © State of Western Australia (Department of Energy, Mines, Industry Regulation and Safety)
- Committed to this repository: yes

## Victoria Mines and Mineral Occurrence Sites (MINSITE)

- Source id: `au_vic_minsite`
- Publisher: Department of Energy, Environment and Climate Action (Victoria)
- Endpoint: https://opendata.maps.vic.gov.au/geoserver/wfs (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The Victorian data catalogue record mines-and-mineral-occurrence-sites lists Creative Commons Attribution 4.0 International; its resources carry the attribution text 'Copyright (c) The State of Victoria, Department of Energy, Environment and Climate Action'. The WFS capabilities carry no licence text. (https://discover.data.vic.gov.au/dataset/mines-and-mineral-occurrence-sites)
- Required attribution: Copyright (c) The State of Victoria, Department of Energy, Environment and Climate Action
- Committed to this repository: yes

## Geoscience Australia Mineral Deposits and Mines (MineView, OZMIN)

- Source id: `au_nat_mineview`
- Publisher: Geoscience Australia
- Endpoint: https://services.ga.gov.au/gis/earthresource/ows (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's own WFS GetCapabilities states: 'Copyright Commonwealth of Australia (Geoscience Australia) 2022. This material is released free under the Creative Commons Attribution 4.0 International Licence.' Fees NONE. (https://services.ga.gov.au/gis/earthresource/ows?service=WFS&version=2.0.0&request=GetCapabilities)
- Required attribution: Copyright Commonwealth of Australia (Geoscience Australia) 2022
- Committed to this repository: yes

## Tasmania Mineral Occurrences (Mineral Resources Tasmania)

- Source id: `au_tas_minocc`
- Publisher: Mineral Resources Tasmania, Department of State Growth (Tasmania)
- Endpoint: https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Mineral_Occurrences/MapServer/0 (arcgis)
- Licence: [CC-BY-3.0-AU](https://creativecommons.org/licenses/by/3.0/au/); conditions: attribution
- Licence reading: **inferred**, checked 2026-12-13. NOT CONFIRMED. The service metadata says only copyrightText 'Mineral Resources Tasmania' and the data.gov.au record says licence 'notspecified'. Mineral Resources Tasmania is reported to release its own material under CC BY 3.0 AU, but its site (mrt.tas.gov.au) answers a bot challenge and the statement could not be read. The licence gate therefore keeps this source out of public publication until the owner confirms it. (https://data.stategrowth.tas.gov.au/ags/rest/services/MRT/Mineral_Occurrences/MapServer/0)
- Required attribution: Mineral Resources Tasmania, Department of State Growth
- Committed to this repository: yes

## Geoscience Australia OZMIN Mineral Deposits

- Source id: `au_nat_deposits`
- Publisher: Geoscience Australia
- Endpoint: https://services.ga.gov.au/gis/earthresource/ows (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's own WFS GetCapabilities (service-wide AccessConstraints) states: 'Copyright Commonwealth of Australia (Geoscience Australia) 2022. This material is released free under the Creative Commons Attribution 4.0 International Licence.' Fees NONE. (https://services.ga.gov.au/gis/earthresource/ows?service=WFS&version=2.0.0&request=GetCapabilities)
- Required attribution: Copyright Commonwealth of Australia (Geoscience Australia) 2022
- Committed to this repository: yes

## Geoscience Australia Mineral Occurrences (EarthResourceML-Lite)

- Source id: `au_nat_occurrences`
- Publisher: Geoscience Australia
- Endpoint: https://services.ga.gov.au/gis/earthresource/ows (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's own WFS GetCapabilities (service-wide AccessConstraints) states: 'Copyright Commonwealth of Australia (Geoscience Australia) 2022. This material is released free under the Creative Commons Attribution 4.0 International Licence.' Fees NONE. (https://services.ga.gov.au/gis/earthresource/ows?service=WFS&version=2.0.0&request=GetCapabilities)
- Required attribution: Copyright Commonwealth of Australia (Geoscience Australia) 2022
- Committed to this repository: yes

## ACT Mineral Occurrences (Geoscience Australia national compilation, STATE = ACT)

- Source id: `au_act_minocc`
- Publisher: Geoscience Australia
- Endpoint: https://services.ga.gov.au/gis/earthresource/ows (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's own WFS GetCapabilities (service-wide AccessConstraints) states: 'Copyright Commonwealth of Australia (Geoscience Australia) 2022. This material is released free under the Creative Commons Attribution 4.0 International Licence.' Fees NONE. (https://services.ga.gov.au/gis/earthresource/ows?service=WFS&version=2.0.0&request=GetCapabilities)
- Required attribution: Copyright Commonwealth of Australia (Geoscience Australia) 2022
- Committed to this repository: yes

## Victoria Mineral Points (1:1,000,000)

- Source id: `au_vic_mineralp`
- Publisher: Department of Energy, Environment and Climate Action (Victoria)
- Endpoint: https://opendata.maps.vic.gov.au/geoserver/wfs (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The Victorian data catalogue record mineral-points-1-1000000 lists Creative Commons Attribution 4.0 International (license_id cc-by); its resources carry the attribution text 'Copyright (c) The State of Victoria, Department of Energy, Environment and Climate Action'. The WFS capabilities carry no licence text. (https://discover.data.vic.gov.au/dataset/mineral-points-1-1000000)
- Required attribution: Copyright (c) The State of Victoria, Department of Energy, Environment and Climate Action
- Committed to this repository: yes

## Western Australia Abandoned Mines Inventory (WABMINES)

- Source id: `au_wa_wabmines`
- Publisher: Department of Mines, Petroleum and Exploration (Western Australia), Geological Survey
- Endpoint: https://dasc.dmirs.wa.gov.au/download/File/4011 (csv_zip)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's data package (the download itself) carries DOCUMENTS/Licence_CCBY4.pdf: 'With the exception of the Western Australia's Coat of Arms of State and other logos, and where otherwise noted, these data are provided under a Creative Commons Attribution 4.0 International Licence', copyright State of Western Australia (Department of Mines, Petroleum and Exploration) 2026. The Western Australian data catalogue record 'abandoned-mines' lists license_id cc-by (Creative Commons Attribution 4.0). (https://catalogue.data.wa.gov.au/dataset/abandoned-mines)
- Required attribution: © State of Western Australia (Department of Mines, Petroleum and Exploration) 2026
- Committed to this repository: yes

## Victoria Historical Mining Activity (shafts)

- Source id: `au_vic_shafts`
- Publisher: Department of Energy, Environment and Climate Action (Victoria), Geological Survey of Victoria
- Endpoint: https://opendata.maps.vic.gov.au/geoserver/wfs (wfs)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The Victorian data catalogue record historical-mining-activity (Mine Shaft Locations; its resources include the SHAFT WFS layer open-data-platform:shaft) lists Creative Commons Attribution 4.0 International (license_id cc-by). (https://discover.data.vic.gov.au/dataset/historical-mining-activity)
- Required attribution: Copyright (c) The State of Victoria, Department of Energy, Environment and Climate Action
- Committed to this repository: yes

## Queensland Abandoned Mines, mine openings

- Source id: `au_qld_mineopenings`
- Publisher: Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development (Queensland)
- Endpoint: https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/45 (arcgis_gappy)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-13. The publisher's own metadata for the AbandonedMines MapServer (the service that holds layer 45, Mine openings), served at .../AbandonedMines/MapServer/info/metadata, states: 'This service is licenced under a Creative Commons Attribution 4.0 International licence. Attribution is requested in the following manner: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026.' Layer 45's own copyrightText reads '© State of Queensland (Department of Resources) 2023'. No data.qld.gov.au dataset record for this service exists (searched). (https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/info/metadata)
- Required attribution: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026
- Committed to this repository: yes

## Queensland Abandoned Mines, features (layers 65 to 110)

- Source id: `au_qld_am`
- Publisher: Queensland Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development
- Endpoint: https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/65 (staged)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-14. The publisher's own metadata for the AbandonedMines MapServer, served at .../AbandonedMines/MapServer/info/metadata, states: 'This service is licenced under a Creative Commons Attribution 4.0 International licence. Attribution is requested in the following manner: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026.' (the statement of au_qld_mineopenings; the same service) (https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/info/metadata)
- Required attribution: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026
- Committed to this repository: yes

## Queensland Abandoned Mines, underground workings (layer 63)

- Source id: `au_qld_am_ugw`
- Publisher: Queensland Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development
- Endpoint: https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/63 (staged)
- Licence: [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/); conditions: attribution
- Licence reading: **confirmed**, checked 2026-12-14. The publisher's own metadata for the AbandonedMines MapServer, served at .../AbandonedMines/MapServer/info/metadata, states: 'This service is licenced under a Creative Commons Attribution 4.0 International licence. Attribution is requested in the following manner: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026.' (the statement of au_qld_mineopenings; the same service) (https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer/info/metadata)
- Required attribution: © State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development) 2026
- Committed to this repository: yes
