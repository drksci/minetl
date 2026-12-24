# Tasks

Found by the audit of 2026-12-24. Each task lands with its test. `Backoff` and `Limits`
are in `src/minetl/connectors/ports.py` since `source-coverage`, and the tasks name the files as they are now.

## 1. Settings and counts that say something untrue

- [x] 1.1 The run row carries the requests and retries of the attempt, a failed one included. Files: `src/minetl/runner/fill.py`, `src/minetl/landing/transport.py`, `tests/minetl/rebuild/test_fill.py`. Verify: a new test in `test_fill.py` lands a source whose second request answers 503 once, and the row counts that retry and every request the fake publisher saw.
  Proof: `test_fill.py::test_the_row_counts_every_request_and_retry_of_the_attempt`.
- [x] 1.2 Delete `Backoff.pause_s`, `Limits.requests_per_host`, `page_rows`, `cpu_workers` and the two constants (design, decision 1). Files: `src/minetl/connectors/ports.py`, `src/minetl/landing/transport.py`, `tests/minetl/rebuild/test_landing.py` (its assertion on two of these fields goes, because the design changed). Verify: a test loads an entry with each deleted key and is refused by its name; a search of `src` finds none of them.
  Proof: `test_landing.py::test_a_setting_that_would_do_nothing_is_refused_by_name`.
- [x] 1.3 `backoff.attempts` is the number of requests, for a page as for any other (design, decision 4). Files: `src/minetl/connectors/ports.py`, `src/minetl/services/http.py`, `tests/minetl/rebuild/test_landing.py`, `tests/minetl/test_minetl_http.py`. Verify: against a host that always answers 503, `attempts: 1` sends one request and `attempts: 3` three, and a call that asks for fewer retries keeps its own number.
  Proof: `test_minetl_http.py::test_attempts_is_the_most_times_one_request_is_sent`.
- [x] 1.4 `check` and `land --units` pass the entry's `limits` to the adapter. Files: `src/minetl/runner/__main__.py`, `tests/minetl/rebuild/test_cycle.py`. Verify: an entry with a scratch cap of a few bytes fails as `resource` in `check`, `land` and `run` alike.
  Proof: `test_cycle.py::test_check_land_and_run_follow_the_entrys_scratch_cap`.

## 2. A host's pause

- [x] 2.1 The pause of `fetch.yaml` holds between any two requests to a host in one run (design, decision 2). Files: `src/minetl/services/http.py`, `src/minetl/runner/{fill,__main__}.py`, `tests/minetl/test_minetl_http.py`, `tests/minetl/rebuild/test_fill.py`. Verify: with a fake clock, two clients that share a `Pace` wait the host's own interval from a `FetchConfig`, and `fill` over two sources of one host waits between the last request of one and the first of the next.
  Proof: `test_minetl_http.py::test_clients_that_share_a_pace_keep_the_hosts_own_interval`, `test_fill.py::test_a_hosts_pause_holds_from_one_source_to_the_next`, `test_cycle.py::test_every_client_of_a_run_shares_one_pace`, `test_browser_step.py::test_a_request_in_the_browser_waits_its_hosts_pause_once`.

## 3. Behaviour no test holds

- [x] 3.1 Two units with identical bytes are one stored body. File: `tests/minetl/rebuild/test_landing.py`. Verify: a small body and one of 8 MB or more, each served twice, are each stored once, and both records read back.
  Proof: `test_landing.py::test_two_units_with_identical_bytes_are_one_stored_body`.
- [x] 3.2 A table source refused at every step, through `fill`. Files: `tests/minetl/rebuild/test_fill.py`, `test_cycle.py`. Verify: with a client and a browser that both refuse, the row is `failed` and `refused`, no snapshot is written, the earlier tables stay, and the cycle does not ask the source again in that run.
  Proof: `test_cycle.py::test_a_source_refused_at_every_step_keeps_what_it_had_and_is_left_for_the_run`.
- [x] 3.3 The contract suite's growth check runs for every paged kind, not only `arcgis`. Files: `tests/minetl/rebuild/test_adapter_kinds.py`, `test_adapter_*.py`. Verify: each paged kind gives `make_grown`; one that cannot is listed with its reason.
  Proof: `test_adapter_kinds.py::test_growth_shifts_no_unit_of_a_paged_kind`, `::test_every_paged_kind_is_grown_or_says_why`: `ckan` cannot, because every answer states its total.
- [x] 3.4 A producer that imports CocoIndex fails the architecture test. File: `tests/minetl/test_minetl_architecture.py`. Verify: a planted import in a module of `producers` is found; only `engine` may import it.
  Proof: `test_minetl_architecture.py::test_a_producer_that_imports_cocoindex_is_found`, `::test_only_the_engine_imports_cocoindex`.
- [x] 3.5 The staging file of a table is gone when what it was made from has left. File: `tests/minetl/rebuild/test_run.py`. Verify: a source with two tables loses one, `run` is repeated, and the staging folder and the published tables have no file of it.
  Proof: `test_run.py::test_a_table_that_left_is_gone_and_the_next_run_does_nothing`, `test_publish.py::test_a_table_its_source_no_longer_has_leaves_the_dataset_with_the_next_commit`.
- [x] 3.6 The cases of RFC 8785 (its key order by UTF-16 units, its strings, and the number samples of its appendix B) and a vector for each type `plain` takes. Files: `src/minetl/contracts/vectors/keys.json`, `tests/minetl/rebuild/test_contracts.py`; `contracts/keys.py` only if a case shows it wrong. Verify: every vector runs, and the coverage test names `plain` when its vector is taken out.
  Proof: `test_contracts.py::test_vector`, `::test_every_type_of_cell_has_a_vector`.

## 4. Documents and catalogue

- [x] 4.1 `docs/minetl/rebuild/NAMING.md`: take out the rows of things with no function (`views/<facet>.sql`, `blob/<source>/part-<n>.parquet` and the blob row, leases), and say in section 8 that the vectors are four files, not one for each function. Verify: every path in section 2 has a function in `contracts/paths.py` or a constant.
  Proof: read against `contracts/paths.py`, 2026-12-24.
- [x] 4.2 The mark of four entries follows from its probe note. `source-coverage` settled three: `gb_bgs_ogc_services` (4f7a0e4f), `za_sanbi_active_abandoned_mines` (d5e215a6) and `us_co_dnr_gis` (`no dataset`). `mx_sgm_geoinfomex` stays `blocked`: its page answers, and the host its datasets are on, datos.gob.mx, answered 403 to both clients on 2026-12-24, as its note says; `us_tn_dep` likewise (tdeconline.tn.gov, 2026-12-23). Verify: `test_catalogue_reasons.py`, whose rule for `blocked` needs a refusal to each client on one day.

## 5. What the audit of source-coverage found in the reader

- [x] 5.1 A source that gives no change marker can pass `check`, which says so. Files: `src/minetl/landing/check.py`, `src/minetl/harness/adapter_contract.py`. Verify: a WFS that states no count is `ok`; one whose marker request fails is not.
  Proof: `test_landing.py::test_a_publisher_that_gives_no_change_marker_still_passes_and_is_said_so`, `::test_a_marker_request_that_fails_fails_the_check`.
- [x] 5.2 A fault of an entry's own text, an unsupported storage mode first, is a verdict of class `invalid`. Files: `src/minetl/runner/{catalogue,__main__}.py`. Verify: through `Catalogue` and through `check`.
  Proof: `test_storage_modes.py::test_a_catalogue_entry_with_an_unsupported_mode_is_invalid_and_names_the_modes`.
- [x] 5.3 A sample of a `ckan` source costs its marker and its pages, not the listing. File: `src/minetl/connectors/{ckan,drive}.py`. Verify: the requests a fake portal counts.
  Proof: `test_connector_shared.py::test_a_sample_of_a_catalogue_reads_its_marker_and_its_own_pages_alone`.
- [x] 5.4 `check`, `check --record`, `land` and `discover` read and write one record of failing hosts. Files: `src/minetl/runner/__main__.py`. Verify: a host that failed three times in a day is not asked by the next command.
  Proof: `test_cycle.py::test_commands_leave_a_host_alone_that_failed_three_times_for_any_of_its_sources`, `::test_an_answer_resets_the_count_of_a_hosts_failures`. The finding was partly wrong: `run` keeps no record of hosts, only a count for each source in the run history, so the record shared is the one `probe`, `add` and `discover` already used.
- [x] 5.5 `never` and `reference` through `run`. File: `tests/minetl/rebuild/test_storage_modes.py`. Verify: one test of each.
  Proof: `test_storage_modes.py::test_run_stores_and_publishes_the_listing_of_a_reference_source_and_never_asks_for_its_item`, `::test_run_does_not_fetch_store_or_publish_a_source_that_is_never_kept`.
- [x] 5.6 `stac` stays on its host, as `ogc_api` does. Verify: a child on another host is refused by name.
  Proof: `test_connector_shared.py::test_a_catalogue_does_not_send_stac_to_another_host`. No entry needs a second host, so there is no option to list one.
- [x] 5.7 A unit is hashable for every kind, and each kind has a version of its reader, which `cocoindex-sources` needs for its memo key. Verify: a test over the registry.
  Proof: `test_connector_shared.py::test_every_unit_of_every_kind_can_be_hashed`. A version of the reader is not built: the memo key in `cocoindex-sources/design.md` is the path, the request and the marker, and has no place for one.

## 6. What it found in the proof

- [x] 6.1 A pin is compared by every row of every body it holds. File: `src/minetl/landing/pins.py`, `tests/pins/*/pin.json` (recomputed from the same answers). Verify: a changed value in a last row fails and names the table.
  Proof: `test_adapter_kinds.py::test_a_pins_tables_hold_every_row_of_its_answers`, `test_pins.py::test_a_changed_table_is_named_with_what_differs`.
- [x] 6.2 Replay blocks the socket too. Verify: code that opens a connection of its own fails the replay.
  Proof: the `no_network` fixture of `serving.py`, used by the replay of every pin.
- [x] 6.3 One adapter builder, one table from kind to fake server, one test that stored bodies decode to what the connector decodes. Files: `tests/minetl/rebuild/{serving,test_adapter_*}.py`.
  Proof: `serving.py`, `test_adapter_kinds.py::test_stored_bodies_decode_to_what_the_connector_decodes`.
- [x] 6.4 The hashes of the live pipeline's entries are held. File: `tests/minetl/rebuild/{test_live_entries.py,live_entries.json}`. Verify: the hashes were taken from `main` before `source-coverage`, and a changed key fails and names the source.
- [x] 6.5 An entry says the day it was read, or that it never was. File: `tests/minetl/rebuild/test_catalogue_reasons.py`, `catalog/sources/*.yaml`, from the run history and the checks already made: no request.

## 7. One place for each thing

- [x] 7.1 `runner/discover.py` finds a walker by what the kind declares, and no exception is listed for it. Verify: `test_named_values.py`.
  Proof: `test_connector_shared.py::test_each_way_of_listing_layers_has_one_kind_and_one_walker`, `test_named_values.py`.
- [x] 7.2 `test_named_values.py` reads `connectors`. Verify: a planted bare string there fails.
  Proof: `test_named_values.py::test_the_reading_finds_each_form`.
- [x] 7.3 What connectors repeat is in one place: an XML tag's local name, a box and a GeoJSON geometry as WKB, canonical JSON, whether a body is HTML, the traits of `wms` and `wmts`, the error of a cut-short JSON body, the failure words of `discover`. Verify: the duplicate check.
  Proof: the duplicate check, 281 groups before and 278 after. Canonical JSON is left in two places: `wfs` escapes characters outside ASCII and `stac` does not, so one function would change stored bytes.
- [x] 7.4 What only the frozen pipeline uses is a row of "Held, and waiting" in OPERATING.md with the test that holds it: the capture code, `tile_list`, the XML `attributes`. What nothing uses is deleted.
  Proof: `test_connector_shared.py::test_no_package_of_the_rebuild_imports_or_calls_the_capture_code`, `::test_what_is_held_for_one_frozen_source_goes_with_the_frozen_pipeline`.
- [x] 7.5 `catalog_connector` has no `has_contract_test`; `docs.json` has the storage modes. Verify: `test_source_state.py`.
  Proof: `test_source_state.py::test_every_registered_kind_has_a_row_whose_schema_takes_each_entry_of_it`.
- [x] 7.6 `ckan` and `ckan_files` have a pin of a real publisher once 5.3 is in, or the reason they cannot. Verify: `test_adapter_kinds.py`.
  Proof: `ckan` has the pin of `au_qld_data_portal_mines`, one `check --record` on 2026-12-24; `ckan_files` has none, because its listing is another source's stored tables.
