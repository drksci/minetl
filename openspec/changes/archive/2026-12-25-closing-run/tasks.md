# Tasks

- [x] 1.1 A run that sends nothing hides nothing. Verify: `test_a_run_that_sends_nothing_hides_neither_a_failed_publish_nor_a_damaged_file`.
- [x] 1.2 A hold outlasts `--no-publish --accept`. Verify: `test_a_hold_is_not_released_by_a_run_that_does_not_publish`.
- [x] 1.3 A Hub that is away stops no fetch, is no source's fault, and is not called a 429. Verify: `test_a_hub_that_is_away_stops_no_fetch_and_is_no_sources_fault`, `test_a_commit_of_several_that_the_hub_fails_is_no_sources_fault`, `test_one_source_that_the_hub_never_takes_keeps_no_other_back`, `test_a_card_that_could_not_be_written_is_said`, `test_facets_kept_back_by_a_lost_connection_are_not_put_down_to_a_429`.
- [x] 1.4 A fetch that gets nothing until the cap is failing. Verify: `test_a_server_that_hangs_past_the_cap_and_gives_nothing_is_failing`.
- [x] 1.5 A row from the future stops nothing, an unknown name is refused, and the free disk asked for covers the fetches side by side. Verify: `test_a_row_from_a_time_that_has_not_come_does_not_stop_a_source`, `test_a_name_that_is_not_in_the_catalogue_is_refused`.
- [x] 1.6 The differences are in `OPERATING.md`, and the untrue lines in `README.md`, `PLAN.md` and `OPERATING.md` are corrected.
- [x] 1.7 (lead) The gate passes. Passed 2026-12-25 on `98217d28`: 2,042 tests.
