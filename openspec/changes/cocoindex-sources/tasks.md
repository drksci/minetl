# Tasks

Not started before `source-coverage` and then `source-layer-defects` have merged. Each task owns the files it names.
Tests use fakes and recorded bodies; only 5.3 asks a publisher.

## 1. What the design rests on

- [x] 1.1 The experiments X1 to X6 on cocoindex 1.4.0, with no network. Verify: design section 11 has each result; scripts and logs in `~/minetl-runs/x-coco/` on the iMac.
- [x] 1.2 The merged contract of `source-coverage` and the merged `fill.py` and `transport.py` of `source-layer-defects` are compared with design sections 3, 5 and 8, and the names there corrected. Verify: `openspec validate --all --strict`; a difference in substance goes to the architect before 2.1: seven did, S1 to S7 of design section 8, ruled on 2026-12-24.

## 2. The smallest proof: `file`

- [x] 2.1 The component, the main function and the records (the handler comes with collections, 3.4). Files: `src/minetl/engine/fetch.py` (new), `engine/app.py`, `landing/ports.py`, `tests/minetl/rebuild/test_engine_fetch.py` (new). Verify, on a recorded CSV with no network: `test_an_unchanged_file_is_not_fetched`, `test_an_edit_to_the_component_fetches_nothing` (it changes the source of `_unit`, not its version).
- [x] 2.2 The two checks of the work folder. Files: `engine/fetch.py`, `landing/raw.py`. Verify: `test_a_record_without_its_body_is_fetched_again`, `test_a_record_removed_by_hand_is_fetched_again`.
- [x] 2.3 An empty listing raises before anything is mounted, where the last whole snapshot had units. Files: `landing/land.py`, `engine/fetch.py`. Verify: `test_an_empty_listing_removes_no_record`.
- [x] 2.4 The cap and the stop flag in `Recording.get`, the one place; `land` returns only when the driver has no request in flight, so no environment is opened again and no host given on before. Files: `landing/transport.py`, `engine/fetch.py`. Verify: `test_a_capped_update_ends_by_itself_and_asks_for_nothing_more`, `test_a_page_is_never_asked_for_twice_at_once` (cancelled during a request, then opened again; the fake publisher counts requests in flight).
- [x] 2.5 `land` is given its driver, and `file` sources go through the engine's, with the present commit. Files: `landing/`: `land.py`, `connector.py`, `collection.py`, `ports.py`, `raw.py`, `check.py`, `pins.py`; `connectors/`: `drive.py`, `bridge.py`; `harness/adapter_contract.py`; `runner/`: `fill.py`, `cycle.py` (where bodies wait), `__main__.py`, `discover.py`. Verify: `test_both_drivers_give_the_same`; `test_adapter_file.py` and `test_large_bodies.py` with their promises unchanged; the store is byte-identical to the one the present code writes.

The lead stops here and shows the result to the architect.

## 3. Pages and collections

- [x] 3.1 The chain of pages, on `wfs`, and `at_type` on each kind that sets `Unit.at`. Files: `engine/fetch.py`, `landing/connector.py`, `connectors/kind.py` and those kinds. Verify: `test_a_killed_chain_asks_only_for_the_page_in_flight_and_later_ones` (a child process that kills itself), `test_a_halved_page_size_survives_a_kill`, `test_a_unit_of_every_kind_survives_the_round_trip` (in the contract suite, with the declared type).
- [x] 3.2 `arcgis`, with several layers. Same files. Verify: `test_only_the_changed_layer_is_fetched`; `test_landing.py` and `test_table_columns.py`, promises unchanged.
- [x] 3.3 `ogc_api`, `ckan` and the kinds `source-coverage` added. Same files. Verify: `test_both_drivers_give_the_same` and `test_a_unit_of_every_kind_survives_the_round_trip` run every kind through the component.
- [x] 3.4 Collections: a batch of files with `mount_each`, failures from the handler, a commit after each batch, a stop when the host refuses. Files: `landing/collection.py`, `landing/land.py`, `engine/fetch.py`. Verify: the collection tests of `test_fill.py`, promises unchanged; `test_a_failed_file_is_named_though_the_update_returned`; the time CocoIndex adds to a file, with and without the host's pause, in `docs/minetl/rebuild/MEASUREMENTS.md`.

## 4. Runs, memory, bytes

- [x] 4.1 `fill` awaits the source's update and never cancels it; the work folder is `fetch`. Files: `runner/fill.py`, `runner/cycle.py`, `runner/run.py`. Verify: `test_a_hanging_fetch_holds_up_no_other_publisher_and_resumes_after_the_cap`; `test_recovery.py`, with a kill between the update and the commit added, which then makes no request; a `never` source leaves no work folder.
- [x] 4.2 Page bodies to files, one page read at a time in the process (one lock, round a page and round the pack of a snapshot; no kind changed), and the memory limit (S2 task 2.2, the part about fetching). Files: `landing/transport.py`, `landing/connector.py`. Verify: `test_fetching_memory_does_not_grow_with_the_number_of_sources` passes without its expected-failure mark, with pages read and not only streamed; the peaks for one and ten sources are in `MEASUREMENTS.md`. Over 20%: `PARALLEL` is lowered until it passes, and the design says so.
- [x] 4.3 No published byte changes. Verify: the scripted run of `named-values` 1.1 on the base and on this change, one publisher at a time: every file of the store and both datasets identical.

## 5. Remove, document, close

- [ ] 5.1 Delete the listing thread, its queue, the `resume` folder and the rebuild's use of `DirPageCache`. `Unit.cached`, `Fetched.answer` and `DirPageCache` are then the frozen pipeline's alone: a row for each in "Held, and waiting" with the test that holds it. Verify: a search finds none of them outside the frozen pipeline.
- [ ] 5.2 PLAN.md (section 2 rule 1, section 7, rows C1 and C2), `GLOSSARY.md`, `NAMING.md`, `docs/minetl/rebuild/README.md` and `openspec/config.yaml` say what is built; ADR 0009 says it is built. Verify: `openspec validate --all --strict`.
- [ ] 5.3 (lead) One live check: `check`, then `run`, on one ArcGIS source and one file source, with one kill during the fetch. Verify: the second run says which pages it did not ask for again; the commands and output are in `MEASUREMENTS.md`.
