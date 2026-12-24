# Tasks

Found by the audit of 2026-12-24. Each task was checked against the code before it was written here.

## 1. A command that fails

- [x] 1.1 `land --units N` on a collection. Files: `src/minetl/runner/__main__.py`, `docs/minetl/rebuild/README.md`, `tests/minetl/rebuild/test_cycle.py`. Verify: `test_cycle.py::test_land_fetches_the_first_files_of_a_collection_and_a_run_asks_for_none_again`, `::test_land_fails_when_a_file_of_a_collection_fails`.

## 2. The catalogue and the comparison

- [ ] 2.1 `covered_by` names an entry that is read or waiting. File: `tests/minetl/rebuild/test_catalogue_reasons.py`. Verify: `test_catalogue_reasons.py::test_the_entry_that_covers_another_is_read_or_waiting`.
- [ ] 2.2 `probe --compare` waits a host's pause before the browser asks it. File: `src/minetl/runner/probe.py`. Verify: `test_probe.py::test_the_browser_asks_a_host_after_its_pause`, with a fake clock.
- [ ] 2.3 `probe --compare` says that the control passed, and so does each blocked entry. Files: `src/minetl/runner/{probe,__main__}.py`, `catalog/sources/*.yaml`. Verify: `test_probe.py::test_a_comparison_says_that_its_control_passed`, `test_catalogue_reasons.py::test_every_entry_works_or_says_why_not` with a planted note that lacks it.
- [ ] 2.4 `au_sa_mindep`: marked as unverified, unless its hash is a live one. Verify: `test_live_entries.py::test_no_entry_of_the_live_pipeline_has_changed`.

## 3. Behaviour no test holds

- [ ] 3.1 `add` and `discover` ask nothing of a resting host. Files: `tests/minetl/rebuild/test_{add,discover}.py`. Verify: a test of each command.
- [ ] 3.2 `add` and `discover` go on in the browser when the plain request is refused. Verify: a test of each command, with a fake session.
- [ ] 3.3 Nothing is quarantined when the machine runs out of memory or disk. File: `tests/minetl/rebuild/test_quarantine.py`. Verify: a test through `fill`, for each of the two.
- [ ] 3.4 The `no_network` fixture catches an attempt to connect. File: `tests/minetl/rebuild/test_adapter_kinds.py`. Verify: a test that tries.

## 4. One name, one place

- [ ] 4.1 File formats are an enumeration beside the `file` kind, and `add` uses it; resource names in `runner` are constants. Files: `src/minetl/connectors/file.py`, `src/minetl/runner/{add,selection,card}.py`, `src/minetl/runner/derived/{text,links}.py`, `tests/minetl/rebuild/test_named_values.py`. Verify: `test_named_values.py`, with a planted case of each form, and `test_live_entries.py`.
- [ ] 4.2 The git blob hash is computed in `core/remote.py` alone. Files: `src/minetl/core/remote.py`, `src/minetl/runner/{publish,publish_facets}.py`, `src/minetl/store/publisher.py`. Verify: `test_publisher.py` and `test_publish.py`, and a search finds one `blob %d`.
- [ ] 4.3 The rebuild reads a study area with `sources.study.load_study_area`. File: `src/minetl/runner/catalogue.py`. Verify: `test_catalogue_load.py`, `test_live_entries.py`.
- [ ] 4.4 `check --record` on a collection says that it has no pin. File: `src/minetl/landing/pins.py`. Verify: `test_pins.py::test_a_collection_has_no_pin`; `test_adapter_kinds.py` runs `ckan_files` on a written listing and file.

## 5. What waits for the cutover, and records that were wrong

- [ ] 5.1 Whether a live `wfs` source can serve features with no id, or hits with no count. Verify: the stored bodies of each live `wfs` source are counted, and what was found is in OPERATING.md.
- [ ] 5.2 "Held, and waiting" gains: `live_entries.json` and its test, `ScriptBrowser`, the `limit` of `registry.build` and `Bridged`, the wider `wfs`; and `cog_grid`'s missing pin in its row. Verify: each row names the test that holds it, and that test passes.
- [ ] 5.3 OPERATING.md says what became of the reader's version and of canonical JSON, both ticked in the archived `source-layer-defects`. Verify: read against `cocoindex-sources/tasks.md`.
