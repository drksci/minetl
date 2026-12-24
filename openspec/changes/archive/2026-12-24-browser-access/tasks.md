# Tasks

The wording is as it was when these tasks stood in `s1-first-table`: a number 7.x inside it is the old id, mapped in
`docs/minetl/rebuild/OPERATING.md`.

## 1. The browser step of the access ladder

- [x] 1.1 The rebuild's client has the browser step of the access ladder (D83), which the current pipeline has and the rebuild left out: `runner/__main__.py` builds its `Client` with no `browser`, so a source the plain request is refused on is never tried in a headless browser. Wire `services/browser.py` in as the current pipeline does. Verify: a fake that refuses the plain request and serves the browser is fetched, and the snapshot records which step answered. (test_browser_step.py: test_a_refused_source_is_landed_by_the_browser_and_the_snapshot_says_so)
- [x] 1.2 One browser session for each host in a run, not one for each request: the site's check runs once and its cookies serve every later download from that host, through the same browser session. No cookie is copied into another client, written to the store, logged or kept after the run. Verify: a fake host that sets a cookie on the first answer is asked for its check once across ten downloads. (test_browser_step.py: test_one_session_runs_a_hosts_check_once_and_keeps_its_cookie; skipped without node, playwright-core and Chrome)
- [x] 1.3 `probe` (our client beside a headless browser, with the control) is run once on each source that is refused or marked blocked, and the result is written to its catalogue entry. One the browser passes becomes fetchable by 7.9; one both are refused on stays blocked (D175).
  2026-12-24, one pass of `probe --compare`, control passed, 13 sources on 13 hosts: nine refused to both (gb_bgs,
  za_sanbi, ca_nb, do_sgn, kg, lt, us_co_drms, us_mn, us_mi); bg and us_tn gave no answer; us_co_dnr_gis is 404 to both;
  mx_sgm answers both, but its address is a web page with no known dataset. None became fetchable. Each entry's note says.
  Checked 2026-12-24: the notes are there, but the marks on four entries do not follow from them
  (`source-layer-defects` 4.2).

## 2. Tests the requirements still need (audit, 2026-12-24: the code is there, no test holds it)

- [x] 2.1 Hosts do not wait for one another in the browser. File: `tests/minetl/rebuild/test_browser_step.py`. Verify: with one `SessionBrowser` and two hosts, one of which does not answer yet, the file of the other is returned. (test_hosts_do_not_wait_for_one_another_in_one_session)
- [x] 2.2 A command that is killed leaves no browser. File: `tests/minetl/rebuild/test_browser_step.py`. Verify: a command is killed while its browser waits for a host, and no process it started is alive after a few seconds (skipped without node, playwright-core and Chrome, like the tests beside it). (test_a_killed_command_leaves_no_browser; both run with the real Chrome on the iMac, 2026-12-24)
- [x] 2.3 A blocked entry's note is checked, in `test_catalogue_reasons.py` (test_an_entry_that_does_not_say_is_named, test_every_entry_works_or_says_why_not). Verify: an entry marked `blocked` with no date, or without what each of the two clients got, fails and is named.
