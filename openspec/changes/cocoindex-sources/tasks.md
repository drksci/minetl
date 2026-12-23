# Tasks

Nothing here starts before the owner has chosen option A in `proposal.md`. With option C, only groups 2 and 6 and tasks
5.2 and 5.3 are done, in plain Python. Each task owns the files it names. Tests use fakes and recorded bodies; only 7.4
asks a publisher.

## 1. Experiments (before anything is built)

- [ ] 1.1 X1 and X2 of design section 11, on a fake kind. Files: `tests/minetl/rebuild/test_engine_fetch.py` (new). Verify: `test_a_killed_chain_asks_only_for_the_pages_it_had_not_received`, `test_a_main_function_that_raises_removes_no_record`.
- [ ] 1.2 X3 and X4. Same file. Verify: `test_two_sources_update_side_by_side`, `test_a_cancelled_update_is_resumed_by_the_next`; what the app raises is written into design section 3.
- [ ] 1.3 X5, on a prototype that is not merged. Verify: the peak for one and for ten sources, and of ten open environments, in `docs/minetl/rebuild/MEASUREMENTS.md`.
- [ ] 1.4 The architect reads the results and confirms option A, or takes the fallback named beside the experiment. Verify: design section 11 has each result with its date.

## 2. One contract for every kind

- [ ] 2.1 `Unit`, `Ask`, `Fetched`, `Kind`, `Paged`, with halving once. Taken from `source-coverage` if it merged first. Files: `src/minetl/connectors/kind.py` (new), `connectors/ports.py`, `connectors/registry.py`. Verify: `test_kind.py::test_a_kind_of_two_methods_is_checked_fetched_and_parsed` on the example of design section 5.
- [ ] 2.2 The contract suite checks that a kind keeps nothing between calls. Files: `src/minetl/harness/adapter_contract.py`. Verify: a planted kind that remembers its page size fails the suite; the six promises are unchanged.

## 3. The smallest proof: `file`

- [ ] 3.1 `engine/fetch.py`: the component, the main function, the records, the check of the folder before an update. Files: `src/minetl/engine/fetch.py` (new), `landing/ports.py`, `landing/raw.py`. Verify, on a recorded CSV with no network: `test_an_unchanged_file_is_not_fetched`, `test_a_record_without_its_body_is_fetched_again`, `test_an_edit_to_the_component_fetches_nothing` (it changes the source of `_unit`, not its version).
- [ ] 3.2 `file` as a `Kind`, committed through the present commit. Files: `connectors/file.py`, `landing/land.py`, `landing/connector.py`. Verify: `test_adapter_file.py` and `test_large_bodies.py` with their promises unchanged; the store is byte-identical to the one the present code writes.

The lead stops here and shows the result to the architect.

## 4. The other kinds

- [ ] 4.1 `wfs`: pages as a chain. Files: `connectors/wfs.py`. Verify: `test_adapter_wfs.py`, `test_adapter_gml.py`; `test_engine_fetch.py::test_a_halved_page_size_survives_a_kill`.
- [ ] 4.2 `arcgis`: pages, id chunks, geometry windows, several layers. Files: `connectors/arcgis.py`. Verify: `test_landing.py`, `test_table_columns.py`; `test_engine_fetch.py::test_only_the_changed_layer_is_fetched`.
- [ ] 4.3 `ogc_api` and `ckan`. Files: `connectors/ogc_api.py`, `connectors/ckan.py`. Verify: `test_adapter_ogc_api.py`, `test_adapter_ckan.py`.
- [ ] 4.4 `ckan_files`: a batch of files with `mount_each`, a commit after each batch, a stop when the host refuses. Files: `runner/report_files.py`, `landing/collection.py`, `landing/land.py`. Verify: the collection tests of `test_fill.py`, promises unchanged; the kind is run by the contract suite.
- [ ] 4.5 The frozen pipeline reads every kind as before. No file of its own changes. Verify: the whole old suite, unchanged.

## 5. Runs, limits, memory

- [ ] 5.1 `fill` awaits the source's update, with the cap in two places. Files: `runner/fill.py`, `runner/cycle.py`, `runner/run.py`, `runner/discover.py`, `runner/__main__.py`. Verify: `test_a_hanging_fetch_holds_up_no_other_publisher_and_resumes_after_the_cap`; `test_recovery.py`, with a kill between the update and the commit added, which then makes no request.
- [ ] 5.2 Bodies to files, and one page read at a time in the process. Files: `landing/transport.py`, `connectors/kind.py`. Verify: no page body is in `Recording` after a fetch.
- [ ] 5.3 The memory limit (S2 task 2.2, moved here). Verify: `test_fetching_memory_does_not_grow_with_the_number_of_sources` passes without its expected-failure mark; the numbers are in `MEASUREMENTS.md`.
- [ ] 5.4 No published byte changes. Verify: the scripted run of S1 task 7.16 on the base and on this change, one publisher at a time: every file of the store and both datasets identical.

## 6. Storage as a setting of the entry

- [ ] 6.1 `storage` in the entry; `never` becomes `pass_through`; status `listed`. Files: `contracts/types.py`, `contracts/records.py`, `contracts/states.py`, `contracts/vectors/enums.json`, `connectors/ports.py`. Verify: an entry without the key is `keep`; an unknown value is refused by name.
- [ ] 6.2 `reference`. Files: `landing/land.py`, `engine/fetch.py`, `runner/run.py`. Verify: `test_storage.py::test_a_reference_source_stores_its_listing_and_asks_for_no_file`.
- [ ] 6.3 `pass_through` and `tables()`. Files: `engine/fetch.py`, `runner/fill.py`, `runner/status.py`. Verify: `test_storage.py::test_a_pass_through_source_leaves_nothing_on_disk` searches the store, the work folder and CocoIndex's database for a marker in the served body; `::test_one_consumer_reads_all_three_modes`.

## 7. Remove, document, close

- [ ] 7.1 Delete the listing thread, its queue, the `resume` folder and the rebuild's use of `DirPageCache`. Verify: a search finds none of them outside the frozen pipeline.
- [ ] 7.2 A new ADR replaces 0001. PLAN.md sections 1b, 2, 2a and 7, `NAMING.md`, `GLOSSARY.md` and `openspec/config.yaml` say what is built. Verify: `openspec validate --all --strict`.
- [ ] 7.3 How to write a kind, in `docs/minetl/rebuild/README.md`: the example of design section 5, kept true by task 2.1's test.
- [ ] 7.4 (lead) One live check: `check`, then `run`, on one ArcGIS source and one file source, with one kill during the fetch. Verify: the second run says which pages it did not ask for again; the commands and output are in `MEASUREMENTS.md`.
