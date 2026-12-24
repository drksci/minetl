# Tasks

Approved 2026-12-24. Both groups are the source layer. Applying errata, which was group 3, is the change
`errata-application`, moved there by the architect's ruling of 2026-12-24.

## 1. The list, as a source

- [x] 1.1 `ErratumOp`, `ErratumState` and the column names in `contracts`; `contracts/schemas/erratum.json`; the path of the list in `contracts`; NAMING.md and GLOSSARY.md. Verify: `test_errata.py` accepts one row of each operation, refuses each missing part by name, and fails if the schema's operations differ from the enumeration; the vector tests pass. Proof: `test_errata.py`, "1.1 the shape" (`test_a_row_of_each_operation_is_accepted`, `test_a_missing_part_is_refused_by_name`, `test_the_schema_has_the_names_of_the_contracts`); `test_contracts.py`.
- [x] 1.2 `row_schema` on an entry, checked when the source is decoded, and quarantine of a body that does not meet it (`sources/catalogue.py`, `landing/{connector,quarantine}.py`). Verify: `test_errata.py` lands a good list and then a bad one, and the tables are still those of the good one; an entry without the key has the same entry hash and request hash as before. Proof: `test_a_bad_list_is_set_aside_and_the_last_good_one_stays_in_use`, `test_a_row_schema_changes_no_hash_of_an_entry_without_one_and_no_request_of_one_with_it`; `test_live_entries.py`.
- [x] 1.3 `cadence: always` (`runner/fill.py`), after `source-coverage` 1.2. Verify: `test_fill.py` finds the entry due straight after a good run, and a 304 fetches no body and writes no snapshot; one live `check` of the entry reads the list from the Hub. Proof: `test_the_list_is_asked_for_in_every_run_once_and_a_304_stores_nothing`, in `test_errata.py` with the rest of the list and not in `test_fill.py`; the live `check` of 2026-12-24.
- [x] 1.4 The entry `xx_minetl_errata`, the first list with its header, and a table for it on the generated dataset card (`catalog/sources/xx.yaml`, `runner/facet_card.py`). Try Data Studio on it once: edit a cell, add a row. Verify: `check xx_minetl_errata` answers `ok`; a facets publish on a test double leaves `errata/errata.csv` in place; what Data Studio could do is written in `design.md` section 9. Proof: the live `check` of 2026-12-24; `test_a_run_asks_for_the_list_once_says_what_became_of_it_and_leaves_the_file_in_place`; Data Studio is untried and for the owner (`design.md` section 9).

## 2. The checks and the dry run

- [x] 2.1 `check` in `runner/errata.py`: sense, guard, conflicts and the state of each erratum, against the stored tables. Verify: `test_errata.py` has a test for each state, shows the order of the rows changes nothing, and shows the store is the same before and after. Proof: `test_the_state_of_one_erratum` (which compares the store before and after), `test_what_an_erratum_cannot_be_matched_with_is_said`, `test_two_for_one_cell_conflict_in_any_order_and_however_the_record_is_named`.
- [x] 2.2 The command `errata`, with `--file`, printing ids, states and the count of each state. Verify: a malformed file exits 1 and names the id and column; no publisher's value is printed. Proof: `test_a_malformed_file_exits_1_and_names_the_id_and_the_column`, `test_the_command_prints_ids_states_and_counts_and_no_publishers_value`.
- [x] 2.3 `errata draft`, which prints a row with its guard filled in. Verify: the row it prints passes 2.2 and has the state it should, for a text, a number, an empty cell, a text over 200 characters and a geometry. Proof: `test_a_drafted_row_passes_the_check_with_its_guard_filled_in`.
- [x] 2.4 `status` counts errata by state and names those that need a person. Verify: `test_errata.py`, with a stale and a conflicting one. Proof: `test_status_counts_errata_and_names_those_that_need_a_person`.
- [x] 2.5 The first rows: the 4 known faults of `design.md` section 7 (ALBION's depth, the date in 2099, General Grant's position, CR2109's labels), each looked at in the stored table first. Verify: `errata` reports none as `unmatched` or `stale`. How to write an erratum is in `docs/minetl/rebuild/README.md`. Proof: `errata` on the stored tables, 2026-12-24: 1 `applied`, 4 `recorded`. ALBION, General Grant and CR2109 are `note`s, because no right value is known or the fault is of a label; the date is `clear`.

## 3. What the audit of 2026-12-24 found

Each fault in the code was reproduced by a test that failed first; 3.3, 3.5 and 3.8 needed only the test and the words. The tests are in `test_errata.py` unless another file is named.

- [x] 3.1 (E1) `source` and `table` are held to `check_source_id` and `check_name` in `row_faults`, and an erratum that cannot be compared is `unmatched` with a reason. Verify: `test_a_name_an_id_or_a_reason_that_is_not_one_is_refused`, `test_a_cell_or_a_table_that_cannot_be_read_is_the_state_of_its_errata_alone`.
- [x] 3.2 (E2) A list that cannot be decoded needs a person at once, with the reason; any line end is read. Verify: `test_a_list_that_cannot_be_decoded_needs_a_person_at_once_and_says_why`, `test_a_list_with_any_line_ends_is_read`.
- [x] 3.3 (E3) `run --accept xx_minetl_errata` is documented. Verify: `test_accept_asks_for_a_mended_list_before_the_wait_after_failures_ends`.
- [x] 3.4 (E4) A date past the year 9999 is given as text by Arrow. Verify: `test_a_date_past_the_year_9999_can_be_drafted_and_checked`.
- [x] 3.5 (E5) The hold of a much smaller list is in the spec. Verify: `test_a_withdrawal_held_as_a_drop_is_shown_with_the_command_that_releases_it`.
- [x] 3.6 (E6) Patterns for `id`, `reason` and `author`. Verify: as 3.1.
- [x] 3.7 (E7) A bare date and `5.0` are compared in the column's type. Verify: `test_a_guard_is_compared_in_the_type_of_the_column`.
- [x] 3.8 (E8) The list cannot be reached. Verify: `test_when_the_list_cannot_be_reached_the_last_good_one_stays_in_use`.
- [x] 3.9 (E9) The README's steps are whole; `draft` prints the header and takes `--value`; `errata` exits 1 for a row that needs a person. Verify: `test_a_draft_with_a_value_is_a_replace_that_would_be_applied`, `test_a_file_exits_1_when_a_row_is_not_applied_or_recorded`, and the steps followed once on the iMac.
- [x] 3.10 (E10) One reader of a stored table's parts, `store/tables.py`, for `runner/errata.py`, `runner/run.py` and `landing/collection.py`. Verify: the collection and run tests pass unchanged.
- [x] 3.11 (E11) A row for the date in 2099 in `au_qld_minocc`. Verify: `errata` on the stored tables; the list on the Hub is the one before it and one more row. Proof, 2026-12-24: 2 `applied`, 4 `recorded`; 123 files before and after, `errata/errata.csv` alone changed, by one line.
