# Tasks: killed-page-cost

- [x] 1.1 The requirement says what a kill costs. Verify: `openspec validate --all --strict`;
  `test_a_killed_chain_asks_only_for_the_page_in_flight_and_later_ones` and
  `test_a_record_that_a_kill_left_half_written_costs_its_own_unit_only` in `test_engine_fetch.py` hold, unchanged
