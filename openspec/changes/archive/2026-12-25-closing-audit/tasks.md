# Tasks

- [x] 1.1 The one answer of a WFS is compared with what was asked. Verify: `test_one_answer_cut_at_a_smaller_size_is_not_taken_for_the_whole`.
- [x] 1.2 An unreadable KMZ or KML costs itself only. Verify: `test_a_bad_file_costs_itself_only_and_is_counted`, four new cases.
- [x] 1.3 Decoding takes no staging store. Verify: `test_run.py`, `test_quarantine.py`, `test_fill.py`.
- [x] 1.4 The two untested behaviours. Verify: `test_an_answer_cut_short_in_silence_is_asked_for_in_halves_until_every_row_came` with `is_silent`; `test_a_later_fetch_sends_the_validators_and_adds_no_row_for_an_unchanged_file` with `is_bare`.
- [x] 1.5 (lead) The gate passes. Passed 2026-12-25 on `98217d28`: 2,042 tests.
