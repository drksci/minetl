# Tasks

- [x] 1.1 The landing spec states the hold on a smaller fetch, as `landing/land.py` (`MAX_DROP`, `_land`) does it. No code change. Verify: `test_landing.py::test_a_fetch_far_smaller_than_the_last_is_held_until_accepted`, `test_cycle.py::test_a_fetch_far_smaller_than_the_last_is_held_until_it_is_accepted`.
- [x] 1.2 `check_draft` records how the host answered and asks nothing of a resting one. Verify: `test_discover.py::test_how_the_host_answered_the_check_of_a_draft_is_recorded`, `::test_a_host_that_only_fails_drafts_is_left_alone_after_three`, `::test_a_draft_no_request_was_sent_for_says_nothing_of_its_host`, `test_add.py::test_a_host_that_refuses_the_check_of_a_draft_is_remembered`; the drift table's row says it is put right.
- [x] 1.3 `no_ngu_m4eu_wfs`: one `check`. Verify: it is ok and the entry names its type, or the entry is `down` with the day; `source-fixes` 1.6 is closed and the change archived.
  2026-12-24, 14:55 AEST: 503 to each of the check's five tries. The entry stays `down`.
