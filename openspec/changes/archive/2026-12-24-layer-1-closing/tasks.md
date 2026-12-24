# Tasks

## 1. Faults

Each has a test that failed before the fix.

- [x] 1.1 A record of a finished unit is checked whole when it is read; one that is not right costs its own unit.
  Verify: `test_engine_fetch.py::test_a_finished_unit_whose_record_cannot_be_read_is_fetched_again_and_no_other`
- [x] 1.2 A collection that got none of the files it asked for has failed, with the class; one that got some keeps its
  status and carries the class and the files it missed, and `status` says so.
  Verify: `test_fill.py::test_a_slice_whose_every_file_failed_has_failed_and_one_that_got_some_says_what_it_did_not`
- [x] 1.3 A line of the run history that is not a row is left out and counted, and `status` and `run` say how many.
  Verify: `test_cycle.py::test_a_spoiled_line_of_the_history_is_left_out_counted_and_ends_nothing`
- [x] 1.4 A source whose snapshot or listing cannot be read costs `status` and `run --dry-run` its own line only.
  Verify: `test_cycle.py::test_a_source_whose_snapshot_is_cut_needs_a_person_and_the_others_are_as_they_were`,
  `test_a_collection_whose_listing_is_cut_costs_a_dry_run_its_own_line_only`
- [x] 1.5 `probe` reads its log through the same reader.
  Verify: `test_probe.py::test_a_spoiled_line_of_the_probes_ends_no_probe_and_the_others_count`
- [x] 1.6 An image that states another CRS than the entry's is not stored.
  Verify: `test_adapter_raster.py::test_an_image_that_is_not_the_window_asked_for_is_not_stored[crs]`
- [x] 1.7 A damaged stored file of a collection is left out of the decode, named, and needs a person until it is whole.
  Verify: `test_cycle.py::test_a_damaged_file_nobody_lists_is_left_out_named_and_needs_a_person_until_it_is_put_back`,
  `test_a_damaged_file_that_is_still_listed_is_asked_for_again_when_a_person_says_so`

## 2. Tidying, with no change in behaviour

Verify for all of it: the tests pass with no assertion edited.

- [x] 2.1 `fill` and `land_collection` are split into named parts; a `UnitRecord` is built in one place.
- [x] 2.2 The code of `runner/catalogue.py` that `sources/catalogue.py` also has is shared, or is a Held row.
  It is a Held row: `test_catalogue_load.py::test_an_entry_is_what_load_entry_returns`
- [x] 2.3 `answered_by` is declared by the adapter's protocol; the stale words of four docstrings are corrected.
- [x] 2.4 `runner/__main__.py` importing `publish.stores`, and `runner/cycle.py` working for more than layer 1, are Held
  rows, held by two tests of `test_connector_shared.py`.

## 3. Two behaviours, and the documents

- [x] 3.1 Each cadence has its own period; `one-off` and `frozen` are asked again only when a person says so or the
  entry asks for something else. No entry's hash changes.
  Verify: `test_fill.py::test_each_cadence_is_asked_after_its_own_period`, `test_live_entries.py`
- [x] 3.2 An entry with a key that is none is refused by name, by the rebuild's loader and not by the frozen one.
  Verify: `test_catalogue_load.py::test_a_key_that_is_none_is_refused_by_name`,
  `test_every_key_of_the_catalogue_is_one`
- [x] 3.3 `OPERATING.md`, `EXAMPLE.md` and ADR 0002 say what is true; a count that would go stale is a command.
- [x] 3.4 The slow tests pass on the merged result (`pytest -m slow tests/minetl`, 2026-12-24: 5 passed; the frozen
  edition side by side, with `MINETL_BASELINE`: passed; one skipped, which needs a private pin).
