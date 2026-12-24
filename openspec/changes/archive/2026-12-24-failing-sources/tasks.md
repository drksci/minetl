# Tasks: failing-sources

- [x] 1.1 A WFS that repeats its page is not asked for ever, and one that does not page is asked once. Files:
  `connectors/wfs.py`. Verify, in `test_adapter_wfs.py`: `test_a_service_that_repeats_its_page_is_asked_no_third_time`,
  `test_a_service_that_does_not_page_is_asked_once`, `test_a_service_that_does_not_page_and_says_more_matched_is_refused`
- [x] 1.2 An answer with no body after a short page ends the paging. Files: `connectors/wfs.py`. Verify:
  `test_an_empty_answer_after_a_short_page_ends_the_paging`, `test_an_empty_answer_anywhere_else_never_ends_the_paging`
- [x] 1.3 Pages that end short of the service's own count are not a whole fetch. Files: `connectors/wfs.py`. Verify:
  `test_a_paging_that_ends_short_of_the_services_own_count_is_a_changed_shape`,
  `test_a_count_the_service_caps_does_not_end_the_paging`
- [x] 1.4 A failed connection to the Hub is transient. Files: `runner/hub.py`. Verify, in `test_publisher.py`:
  `test_a_connection_to_the_hub_that_fails_is_transient`
- [x] 1.5 Each of the 24 entries says what was found. Verify: `test_catalogue_reasons.py`, and one retry of each that was
  fixed
  2026-12-24, on the real store: of the eight that were fixed, six are read whole. `us_ky_eec_mine_permits` gives its
  attributes and fails on geometry; `eu_egdi_mines` ends early at 32,000 of 62,409. Each entry says so.
