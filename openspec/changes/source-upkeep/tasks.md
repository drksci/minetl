# Tasks: source-upkeep

Tests are in `tests/minetl/rebuild/`. A box is ticked when its check passed on the iMac.

## 1. Licence hold

- [ ] 1.1 `Kind.licences`, and what each connector that can say it gives, with no request added. Verify:
  `test_licence.py::test_a_new_licence_text_is_recorded_at_first_sight_then_holds_until_accepted` (seven kinds),
  `test_a_publisher_whose_answers_state_no_licence_has_none_recorded`, and `test_connector_contract.py` unchanged
- [ ] 1.2 What counts as a change, and how it is quoted (`landing/licence.py`). Verify: `test_these_are_no_change_of_licence`,
  `test_these_are_a_change_of_licence`, `test_a_long_text_is_shown_from_where_it_differs`
- [ ] 1.3 The hold in `land`, also under an unchanged marker, before any page. Verify:
  `test_a_licence_is_heard_though_the_change_marker_says_that_nothing_changed`
- [ ] 1.4 The run: recorded, held, said by `status`, accepted, and none of the publisher's words published. Verify:
  `test_a_changed_licence_holds_the_source_in_a_run_and_status_says_what_changed`,
  `test_a_text_that_was_not_there_at_the_last_run_is_compared_with_the_last_one_heard`

- [ ] 1.5 Dates, times and years (review, fault 2 and 3): the lists of `test_these_are_no_change_of_licence` and
  `test_these_are_a_change_of_licence`
- [ ] 1.6 A first text that may forbid something is said by `status` (fault 3). Verify:
  `test_a_first_text_that_restricts_is_said_for_a_month_and_holds_nothing`, `test_a_first_text_that_is_open_is_not_worth_a_line`
- [ ] 1.7 `--accept` releases only what was shown (fault 4). Verify:
  `test_a_hold_that_was_not_shown_is_not_released_with_the_one_that_was`,
  `test_a_text_that_changed_again_since_it_was_shown_is_held_again`,
  `test_a_missing_column_found_after_an_accepted_licence_is_shown_first`, and `test_cycle.py` unchanged

## 2. Withdrawal

- [ ] 2.1 A withdrawn source is left out of publishing and of the shared tables; one with `redistribute: no` alone is refused
  as before. Verify: `test_withdraw.py::test_it_takes_one_commit_a_dataset_and_no_later_run_brings_it_back`, and
  `test_run.py` unchanged
- [ ] 2.2 The refusals: not marked, not in the catalogue, a listing whose files are still public, no reason, no token, another
  run at work. Verify: the tests of those names in `test_withdraw.py`
- [ ] 2.3 Without `--confirm` it only says what would go. Verify:
  `test_without_confirmation_it_says_what_would_go_and_does_nothing`
- [ ] 2.4 Order, a stop between the two commits, and shared tables that cannot be made. Verify:
  `test_stopped_between_the_two_it_names_no_missing_file_and_goes_on`,
  `test_when_the_shared_tables_cannot_be_made_without_it_nothing_goes`

- [ ] 2.5 Nothing of another source goes (fault 1). Verify:
  `test_a_store_that_is_not_level_with_another_source_takes_nothing_down`,
  `test_only_a_site_that_the_source_named_goes_with_it`

## 3. Documents

- [ ] 3.1 `docs/guide/{checks,publishing,principles,runs,cli,plugins}.md`, `docs/minetl/rebuild/README.md`. Verify: `test_guide.py`
- [ ] 3.2 `OPERATING.md`: both rows, and when the 90-day trim falls due. Verify: read

## 4. Checks

- [ ] 4.1 `ruff check`, `ruff format`, `pyright` on the files touched, and `openspec validate --all --strict`
- [ ] 4.2 The tests of the files touched. Verify: `pytest` on those named in the commit
