# Tasks

## 1. One contract (first; the other groups are written against it)

- [x] 1.1 `Kind` and `Paged` with the five properties of the design, the checks at registration, and every existing kind on it (`connectors/kind.py`, `registry.py`, every connector, `runner/report_files.py`, `landing/connector.py`). Verify: `test_connector_contract.py` has a test for each property and registers a class with each part missing; the frozen pipeline's tests pass unchanged; every entry hash, request hash and unit id is as before. Nothing else is built on it until the gate says so.
- [x] 1.2 `SourceSettings`: one declaration and validation of the common settings, `backoff` and `limits` included (`connectors/ports.py`, `sources/catalogue.py`, `runner/{catalogue,fill,__main__}.py`); a docstring on every option. Verify: `test_connector_contract.py` refuses an unknown `storage` and `backoff` key on an entry of every kind, and finds a description in the schema of every option.
- [x] 1.3 Storage modes: `Traits.storage`, the check at loading, `file` by reference, `never` in `fill`, `status` and publishing, the columns `catalog_source.storage` and `catalog_connector.storage_modes` (`connectors/file.py`, `landing/connector.py`, `runner/{fill,status,catalog_tables,holds,publish}.py`, `catalog/minetl/rebuild/facets.yaml`). Verify: `test_storage_modes.py`, one test a scenario of the three storage requirements; and the request hash of every fillable entry is the same as on `main` before the change.
- [x] 1.4 `CollectionAdapter` gives `units`, so `check` runs a collection (`landing/collection.py`, `runner/__main__.py`). Verify: `test_connector_contract.py` checks a collection over a stored listing.
- [x] 1.5 Pins: `check --record`, the replaying client, the expectations, and the contract suite run on `tests/pins` (`runner/__main__.py`, `landing/pins.py`, `landing/transport.py`, `tests/minetl/rebuild/test_adapter_kinds.py`). Verify: a planted extra request fails and names its host; a changed table fails and names it.
- [x] 1.6 One pin of a real source for each existing kind, recorded with `check --record` in one polite pass (`tests/pins/**`). Verify: `test_adapter_kinds.py` runs each kind on its pin; a kind no publisher could be recorded for is listed with the reason.

## 2. Services and rasters by reference

- [x] 2.1 Kind `wmts` on OWSLib (`connectors/wmts.py`, `pyproject.toml`, `uv.lock`). Verify: its pin through the contract suite, the two scenarios in `test_adapter_ows.py`, and a live `check` of the three `gb_mra` entries.
- [x] 2.2 Kind `wms` on OWSLib (`connectors/wms.py`). Verify: the same, and a live `check` of `ca_bc_mineral_tenures_wms`, an entry written for the test. `no_ngu_mining_sites` is set to the service its record names and is `down`.
- [x] 2.3 `arcgis_image` and `cog_grid` give their listing (`connectors/arcgis_image.py`, `cog_grid.py`). Verify: their pins through the suite, the scenarios in `test_adapter_raster.py`, a live `check` of the four entries, and the existing capture and view tests unchanged.
- [x] 2.4 Kind `stac` on `pystac-core` (`connectors/stac.py`). Verify: its pin through the suite, the scenario in `test_adapter_stac.py`, and a live `check` of `xx_overture_places`.
- [x] 2.5 `discover` and `add` name the new kinds from an address (`runner/{add,discover}.py`). Verify: `test_add.py` drafts a WMTS and a WMS entry from a recorded answer.

## 3. Formats

- [x] 3.1 `file` reads Parquet (`connectors/{file,file_tables}.py`). Verify: `test_adapter_file.py` keeps the declared types and a geometry column.
- [x] 3.2 `file` reads nested XML (`connectors/file_tables.py`). Verify: the scenario in `test_adapter_file.py`; the tables of the XML sources read today are the same; a live `check` of `ca_tbs_fcsi`.
- [x] 3.3 `wfs` reads features without an id (`connectors/wfs.py`). Verify: the scenario in `test_adapter_wfs.py`, and a live `check` of `fr_brgm_mines` and `fr_brgm_mineral_deposits`.

## 4. The catalogue

- [x] 4.1 `NotFilled` in `contracts/states.py` and the test that every entry has a registered kind or a dated reason (`test_catalogue_reasons.py`). Verify: a planted entry of kind `html` with no reason fails and is named.
- [x] 4.2 Entries of an old kind that name or hide a file: `us_usgs_mrds`, the two `ca_on` KML files (why the certificate does not verify), `xx_osm_geofabrik`, `xx_geonames_gazetteer`, `jp_mlit_ksj_mines`, the two `xx_gem` trackers, `xx_naturalearth_vectors`, `pt_dados_gov`, `xx_osm_planet`, `xx_wikidata_dump`, `xx_wdpa_protected_areas`. Verify: `check` passes, or a reason with what was tried.
- [x] 4.3 Entries of kinds `html`, `other` and `api`, countries A to K: looked at once each. Verify: `check` passes on each one filled; every other has its reason and date.
- [x] 4.4 The same for countries L to Z and `xx`.
- [x] 4.5 The entries that still failed on our side: `no_ngu_m4eu_wfs`, `nz_gns_germ`, `bg_data_gov`, `mx_sgm_geoinfomex`. Verify: `check`, or the reason after two tries on separate occasions.

## 5. Together

- [x] 5.1 The whole fast tier on `main` merged with these pull requests, and the documents under `docs/minetl/rebuild/` say what is built (README's table of kinds, OPERATING's milestone row). Verify: the gate's own output.
  2026-12-24: 1276 passed, 4 skipped, 1 expected failure, none failed, on the tree `f7e5bab6`, which is the tree of the merge `b94114a3`.

## Workflow follow-up

- Archive after `source-metadata`: this change modifies its requirement on `catalog_connector`.
