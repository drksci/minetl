# Tasks

Not started before `cocoindex-sources` 3.4 has merged. One worker, one pull request for groups 1 and 2. Tests use written
answers and make no request; only 3.1 asks a publisher. Existing tests of the frozen pipeline are not edited.

## 1. The two kinds

- [ ] 1.1 `EnvelopedOptions` in `ports.py`, taken by `arcgis`; the export's parameters as one function that `export_box` calls. Files: `connectors/{ports,arcgis,arcgis_image}.py`. Verify: `test_views_capture.py`, `test_minetl_cog_grid.py` and `test_live_entries.py` pass unedited.
- [ ] 1.2 `cog_grid_files`, with the shared base and the table `raster`. Files: `connectors/rasters.py` (new), `landing/connector.py` (the extension of `image/tiff`), `tests/minetl/rebuild/{serving,test_adapter_raster,test_adapter_kinds,test_option_names,test_connector_shared}.py`. Verify, on GeoTIFFs written by the test: `test_only_the_files_an_envelope_touches_are_fetched`, `test_a_raster_row_says_what_the_header_states`, `test_a_body_with_no_readable_header_keeps_its_row`, `test_a_raster_entry_with_no_envelopes_is_invalid`, `test_a_raster_entry_refuses_select`; the kind passes the adapter contract suite, with its reason in `NO_PIN`.
- [ ] 1.3 `arcgis_image_windows`. Files: as 1.2. Verify: `test_a_window_is_one_export_locked_to_its_item`, `test_a_window_over_the_limit_is_cut_into_pieces_that_share_edges`, `test_a_scene_tile_is_the_request_the_frozen_capture_sends` (both kinds of code against one recording client, for three written tiles), `test_a_service_that_lists_no_item_is_not_exported_as_a_mosaic`, `test_an_error_served_as_an_image_is_not_stored`; the kind passes the contract suite.
- [ ] 1.4 Nothing is asked for twice. File: `test_adapter_raster.py`. Verify: `test_a_longer_list_of_envelopes_fetches_the_difference_only`, `test_an_unchanged_raster_collection_sends_no_request`, both through `land_collection`.

## 2. The catalogue and the documents

- [ ] 2.1 The study area `qld-exemplar-windows` (the points of `qld-exemplars`, by a YAML anchor, with `buffer_km: 0.45`), and the five entries of design section 4, each with the licence facts of its listing entry and a `waits_for`: the live check, or for Copernicus its listing's `tile_list`. Files: `catalog/minetl/study_areas.yaml`, `catalog/sources/{au,xx}.yaml`. Verify: `test_live_entries.py` unedited; `test_catalogue_reasons.py`; `test_the_raster_entries_are_the_licence_of_their_listing` (new, in `test_adapter_raster.py`).
- [ ] 2.2 `README.md` (the table of kinds), `PARITY.md` (S9, P10, H8, gap 3 and the counts: the source half built, the rest above it) and the "Delete the capture code" row of `OPERATING.md`, which names what replaces it. Verify: `test_adapter_kinds.py`; `openspec validate --all --strict`; the fast tier once.

## 3. The live check

- [ ] 3.1 (lead) On the iMac. For each of the three Queensland listings: `run <listing>`, then `land <entry> --units 1` twice for each entry drawn from it. For Copernicus the same on a copy of the catalogue whose listing names `tile_list`, into a scratch store. Verify: each first `land` stores one GeoTIFF with a row in `raster`; each second sends no request; the two `waits_for` reasons that are met are replaced by `verified`. **Cost:** 15 requests, and one more for every 100 items of the two catalogues: 3 listings (5 requests and the item pages), 4 windows (8), one list and one file (2). Stop and ask the architect before the pages if a catalogue states more than 5,000 items. In `MEASUREMENTS.md`: the requests, the bytes of each body, and from the stored listings the number of items at each exemplar point; the last two in `docs/COSTS.md` too.
