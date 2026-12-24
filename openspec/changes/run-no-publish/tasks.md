# Tasks: run-no-publish

- [x] 1.1 `run --no-publish`. Files: `runner/cycle.py`, `runner/__main__.py`. Verify, in `test_cycle.py`:
  `test_a_run_that_does_not_publish_asks_no_publisher_and_the_next_run_sends_what_waits`,
  `test_a_run_that_does_not_publish_leaves_a_failed_publish_to_be_seen`,
  `test_the_command_publishes_nothing_without_a_token`
- [x] 1.2 A CKAN portal that answers with a web page leaves the old tables until a whole new fetch lands. No code: the
  promise is `landing`'s, and had no test for `ckan`. Verify:
  `test_a_ckan_portal_that_answers_with_a_web_page_leaves_the_old_tables_until_a_whole_fetch`
- [x] 1.3 `README.md`, `NAMING.md`, and M8's row in `OPERATING.md`
