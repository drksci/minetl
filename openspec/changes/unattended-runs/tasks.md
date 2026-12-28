# Tasks: unattended-runs

New tests are in `tests/minetl/rebuild/test_unattended.py` unless another file is named. A box is ticked when its check passed on the iMac.
Each test is seen to fail on the code before its task.

## 1. Hosts

- [ ] 1.1 `run` reads and writes the host record, and `run` and `status --work` name the hosts left alone. Verify: five sources of a dead host in
  one run give three attempts and no request for the others, a source of another host is stored, and an answer ends the count
- [ ] 1.2 `HostAwayError`; no halving after it; a wait over the cap is not cut short, and one under it holds for every source of the host.
  Verify: `test_minetl_http.py` with a local server that refuses, hangs, cuts a body and answers 429, and one page of each paged kind
- [ ] 1.3 A time that a host names is kept to by the next run. Verify: a 429 with an hour, a second run after 30 minutes, a third after two hours
- [ ] 1.4 One request at a time to a host that two collections share under other entries. Verify: a test of a run that records overlap and pause
- [ ] 1.5 `docs/guide/{fetching,runs,policies}.md`. Verify: `test_guide.py`

## 2. Waits

- [ ] 2.1 `next_try`, `is_due`, and the two settings removed. Verify: 1, 2, 4, 7, 7 days for a failure of each class and for a hold;
  a timer whose start moves by minutes asks a daily source on each of seven days
- [ ] 2.2 The tests that state the old waits: `test_fill.py::test_a_source_that_keeps_failing_is_tried_less_and_less_often` and
  `test_a_fetch_held_for_its_drop_is_recorded_as_held_and_tried_again`. Any other that fails for this reason is named here before it is changed
- [ ] 2.3 `docs/guide/{settings,checks}.md`. Verify: `test_guide.py`

## 3. What cannot be read

- [ ] 3.1 A table with a spoiled footer is made again, and so is a facet's partition; a spoiled `site` is said and kept. Verify: one of each, two
  sources, a publishing run; the other source is published
- [ ] 3.2 An entry that cannot be read holds its source, in a run and a rehearsal. Verify: a source under a column hold whose entry is then misspelt
  sends nothing
- [ ] 3.3 A country file that is not YAML. Verify: two countries, one broken: the other is fetched and published, no card and no shared table
  loses the broken one, and `run` and `status` name the file once and exit 1
- [ ] 3.4 The card pass and the clearing pass over a source with a spoiled snapshot. Verify: a publishing run ends with its summary
- [ ] 3.5 `docs/guide/{checks,runs}.md`. Verify: `test_guide.py`

## 4. Publishing

- [ ] 4.1 A refused token at the first call and at a commit: everything due is fetched and decoded, one `publish` row, exit 2, and the next run
  with a good token sends it all. Verify: both cases, with 401 and 403
- [ ] 4.2 A failed upload, raised by `huggingface_hub`'s own wrapper. Verify: `test_publisher.py`, the installed `_upload_lfs_files` with a transport that
  answers 503, 403, 429 and nothing; no source is said to fail
- [ ] 4.3 `docs/guide/{publishing,cli}.md`. Verify: `test_guide.py`

## 5. The end of a run

- [ ] 5.1 At most four turns, for a table that starts again each time and for a collection. Verify: a run over a publisher whose marker changes at
  each turn ends; `status` lists it after a week
- [ ] 5.2 No fetch starts without room. Verify: `has_room` turns false after the first of three sources: that one is stored, no request is made
  for the others, exit 2
- [ ] 5.3 A crash is said: summary, row `run`, class and place but no text. The next good run clears it. Verify: an error put into a pass
- [ ] 5.4 A held lock: exit 1 and since when, for `run`, `land` and `status`. Changes `test_cycle.py::test_a_second_run_says_one_is_working_and_does_nothing`
  and `test_land_does_nothing_while_a_run_is_working`, which state exit 0. Verify: those two
- [ ] 5.5 `docs/guide/{runs,cli}.md`. Verify: `test_guide.py`

## 6. Usage data

- [ ] 6.1 One assignment in `minetl/__init__.py`. Verify: in a new process without the variable, it is set at the moment CocoIndex is first
  loaded, by way of `minetl.runner.__main__`, `minetl.engine.readable` and `minetl.connectors.access`

## 7. Together

- [ ] 7.1 One run with a dead host, a spoiled table, a broken country file and a refused token: the rest is fetched and decoded, the run ends, and `status`
  names all four. Verify: that test
- [ ] 7.2 `OPERATING.md`: the state of the findings. `ruff`, `pyright`, `openspec validate --all --strict`, and `pytest tests/minetl/rebuild`
