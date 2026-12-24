# Tasks

Approved 2026-12-24. Groups 1 and 2 are the source layer, built after `source-coverage` and then `source-layer-defects`
have merged. Group 3 is built with the mapping layer (`mapping-as-built`).

## 1. The list, as a source

- [x] 1.1 `ErratumOp`, `ErratumState` and the column names in `contracts`; `contracts/schemas/erratum.json`; the path of the list in `contracts`; NAMING.md and GLOSSARY.md. Verify: `test_errata.py` accepts one row of each operation, refuses each missing part by name, and fails if the schema's operations differ from the enumeration; the vector tests pass. Proof: `test_errata.py`, "1.1 the shape" (`test_a_row_of_each_operation_is_accepted`, `test_a_missing_part_is_refused_by_name`, `test_the_schema_has_the_names_of_the_contracts`); `test_contracts.py`.
- [ ] 1.2 `row_schema` on an entry, checked when the source is decoded, and quarantine of a body that does not meet it (`sources/catalogue.py`, `landing/{connector,quarantine}.py`). Verify: `test_errata.py` lands a good list and then a bad one, and the tables are still those of the good one; an entry without the key has the same entry hash and request hash as before.
- [ ] 1.3 `cadence: always` (`runner/fill.py`), after `source-coverage` 1.2. Verify: `test_fill.py` finds the entry due straight after a good run, and a 304 fetches no body and writes no snapshot; one live `check` of the entry reads the list from the Hub.
- [ ] 1.4 The entry `xx_minetl_errata`, the first list with its header, and a table for it on the generated dataset card (`catalog/sources/xx.yaml`, `runner/facet_card.py`). Try Data Studio on it once: edit a cell, add a row. Verify: `check xx_minetl_errata` answers `ok`; a facets publish on a test double leaves `errata/errata.csv` in place; what Data Studio could do is written in `design.md` section 9.

## 2. The checks and the dry run

- [x] 2.1 `check` in `runner/errata.py`: sense, guard, conflicts and the state of each erratum, against the stored tables. Verify: `test_errata.py` has a test for each state, shows the order of the rows changes nothing, and shows the store is the same before and after. Proof: `test_the_state_of_one_erratum` (which compares the store before and after), `test_what_an_erratum_cannot_be_matched_with_is_said`, `test_two_for_one_cell_conflict_in_any_order_and_however_the_record_is_named`.
- [x] 2.2 The command `errata`, with `--file`, printing ids, states and the count of each state. Verify: a malformed file exits 1 and names the id and column; no publisher's value is printed. Proof: `test_a_malformed_file_exits_1_and_names_the_id_and_the_column`, `test_the_command_prints_ids_states_and_counts_and_no_publishers_value`.
- [x] 2.3 `errata draft`, which prints a row with its guard filled in. Verify: the row it prints passes 2.2 and has the state it should, for a text, a number, an empty cell, a text over 200 characters and a geometry. Proof: `test_a_drafted_row_passes_the_check_with_its_guard_filled_in`.
- [x] 2.4 `status` counts errata by state and names those that need a person. Verify: `test_errata.py`, with a stale and a conflicting one. Proof: `test_status_counts_errata_and_names_those_that_need_a_person`.
- [ ] 2.5 The first rows: the 4 known faults of `design.md` section 7 (ALBION's depth, the date in 2099, General Grant's position, CR2109's labels), each looked at in the stored table first. Verify: `errata` reports none as `unmatched` or `stale`. How to write an erratum is in `docs/minetl/rebuild/README.md`.

## 3. Applying them (waits for the mapping layer)

- [ ] 3.1 `corrected`, for `replace`, `clear` and `exclude`, called by `statement`; that source's errata in its input hash. Verify: a changed erratum redoes its own source and no other; the files under `tables/` are byte for byte the same.
- [ ] 3.2 `link` and `unlink` in `site` and in the producer of `site_document`. Verify: a pair is joined, a pair is parted, and a pair joined again through a third record is held.
- [ ] 3.3 The facet `erratum_use` and `erratum_id` on `statement`. Verify: a test goes from a corrected value of a site to the publisher's cell by the published tables alone.
- [ ] 3.4 The holds: a conflict, no list. Verify: each leaves the published facets as they were, and `run` says why.
- [ ] 3.5 At the cutover: the 11 decisions on documents and grouped sites become rows, and their YAML and its reader are deleted in the same step. Verify: `errata` reports them `applied`, and nothing in `src/` reads `documents` or `members` from `catalog/dossier/sites/`.

## Workflow follow-up

- If groups 1 and 2 are done while the mapping layer is still on hold, group 3 and `specs/errata-application` move to a
  change of their own by a written ruling, so that this one can be archived.
