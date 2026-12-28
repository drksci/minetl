# Tasks: source-upkeep

Tests are in `tests/minetl/rebuild/`. A box is ticked when its check passed on the iMac.

## 1. Licence hold

- [x] 1.1 `Kind.licences`, and what each connector that can say it gives, with no request added. Verify:
  `test_licence.py::test_a_new_licence_text_is_recorded_at_first_sight_then_holds_until_accepted` (seven kinds),
  `test_a_publisher_whose_answers_state_no_licence_has_none_recorded`, and `test_connector_contract.py` unchanged
- [x] 1.2 What counts as a change, and how it is quoted (`landing/licence.py`). Verify: `test_these_are_no_change_of_licence`,
  `test_these_are_a_change_of_licence`, `test_a_long_text_is_shown_from_where_it_differs`
- [x] 1.3 The hold in `land`, also under an unchanged marker, before any page. Verify:
  `test_a_licence_is_heard_though_the_change_marker_says_that_nothing_changed`
- [x] 1.4 The run: recorded, held, said by `status`, accepted, and none of the publisher's words published. Verify:
  `test_a_changed_licence_holds_the_source_in_a_run_and_status_says_what_changed`,
  `test_a_text_that_was_not_there_at_the_last_run_is_compared_with_the_last_one_heard`

- [x] 1.5 Dates, times and years (review, fault 2 and 3): the lists of `test_these_are_no_change_of_licence` and
  `test_these_are_a_change_of_licence`
- [x] 1.6 A first text that may forbid something is said by `status` (fault 3). Verify:
  `test_a_first_text_that_restricts_is_said_for_a_month_and_holds_nothing`, `test_a_first_text_that_is_open_is_not_worth_a_line`
- [x] 1.7 `--accept` releases only what was shown (fault 4). Verify:
  `test_a_hold_that_was_not_shown_is_not_released_with_the_one_that_was`,
  `test_a_text_that_changed_again_since_it_was_shown_is_held_again`,
  `test_a_missing_column_found_after_an_accepted_licence_is_shown_first`, and `test_cycle.py` unchanged

- [x] 1.8 `--accept` compares every new text whole, and stays good over a cap and a failure (second review). Verify:
  `test_a_second_text_that_differs_is_held_again`, `test_a_change_beyond_what_is_quoted_is_held_again`,
  `test_what_was_accepted_stays_accepted_when_the_network_fails`, `test_what_was_accepted_stays_accepted_over_the_time_cap`

## 2. Withdrawal, from the datasets alone (second review)

- [x] 2.1 It deletes the files of the source by their path and changes no other. Verify: `test_withdraw.py`, the tests
  `test_it_deletes_the_sources_files_and_changes_no_other_file`, `test_a_source_whose_name_begins_the_same_is_left`,
  `test_the_store_is_never_read`
- [x] 2.2 Another writer, before, between and during the commits. Verify: `test_what_another_writer_commits_meanwhile_stays`
- [x] 2.3 The refusals, the listing with its files, and a source that was never published. Verify: the tests of those names
- [x] 2.4 The preview counts what goes. Verify: `test_the_preview_counts_just_what_is_removed`
- [x] 2.5 A stop between the commits is said by `status` and `run`, and is finished by running it again. Verify:
  `test_stopped_between_the_two_status_and_run_say_so_and_it_is_finished_by_running_it_again`
- [x] 2.6 `run` makes the shared tables without what is marked. Verify: `test_the_next_run_makes_the_shared_tables_without_two_sources`,
  `test_a_run_before_the_withdrawal_leaves_the_files_to_it`, `test_the_last_source_with_a_mapping_goes_too`

- [x] 2.7 The third review: redirects when the source that gave the ids goes, a README and a manifest that name no missing file, and a run that is
  sending. Verify: `test_sites_that_others_name_keep_a_redirect_when_the_source_that_gave_their_ids_goes`,
  `test_the_other_sources_still_load_and_verify_reads_the_facets_back` (with `datasets` 5.2.0 where it is installed),
  `test_a_run_that_is_sending_does_not_bring_a_source_back`

## 3. Documents

- [x] 3.1 `docs/guide/{checks,publishing,principles,runs,cli,plugins}.md`, `docs/minetl/rebuild/README.md`. Verify: `test_guide.py`
- [x] 3.2 `OPERATING.md`: both rows, and when the 90-day trim falls due. Verify: read

## 4. Checks

- [x] 4.1 `ruff check`, `ruff format`, `pyright` on the files touched, and `openspec validate --all --strict`
- [x] 4.2 The tests of the files touched. Verify: `pytest` on those named in the commit
