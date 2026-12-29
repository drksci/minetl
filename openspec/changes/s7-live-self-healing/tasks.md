# Tasks

Three implementers. A and B start together; C starts when both are merged. One pull request a group, each with its
tests, this spec's ticks and the documents under `docs/minetl/rebuild/`.

## A. Collections in the fetch stage (worker A)

- [x] A.1 `fill.attempt` lands a collection for one time slice with `land_collection`; a slice that reaches the cap is recorded `ok` with `CAPPED`. Verify: `test_fill.py`, a five-file collection with a cap after two files takes three calls and fetches each file once.
- [x] A.2 A collection is due only when its `from` source has a complete snapshot, and is ordered after it. Verify: a test with both sources new in one pass.
- [x] A.3 The selection is read from `options.select`; the points come from the store's facet. Verify: the dry run on the iMac lists the same 7,171 files as the flags did on 2026-12-23, or the difference is explained in the pull request.
- [x] A.4 Delete the `reports` command and `runner/reports.py`'s own loop, run-history writer and attempts note. Verify: `git grep` finds no caller; `test_reports.py` is folded into `test_fill.py`.
- [x] A.5 Bring in #258 with its read-count test at two and four batches. Verify: the fast tier's time for that file is under 5 s.

## B. The publisher port and the folder backend (worker B)

- [x] B.1 `store/ports.py` `Publisher` and `Stale`; `FilePublisher`; `HubPublisher` over the unchanged `HfRepo`. Verify: a commit with a stale parent raises `Stale` and changes nothing, on both (the Hub one against the existing test double).
- [x] B.2 `publish` and `publish_facets` take a `Publisher`; the two in-memory hubs are deleted. Verify: `test_publish.py` and `test_run.py` pass on `FilePublisher` and take no longer than before.
- [x] B.3 `--rehearse` and `--keep` as in the design, on `publish` for now. Verify: tests for clean-up after a pass, after a failure and of a marked leftover; the cap; a store file's hash unchanged after a table is replaced.
- [x] B.4 A Hub client refuses to commit under pytest. Verify: a test.

## C. The cycle, holds and `status` (worker C, after A and B)

- [x] C.1 `runner/cycle.py` and `run` with no arguments, `--dry-run`, `--offline`, `--rehearse`, `--accept`. Delete the commands `fill`, `publish`, `publish-facets`; `verify` with no argument verifies the facets. Verify: the first two scenarios of the spec as tests.
- [x] C.2 Publish each source as it lands and the facets once a pass. Verify: a test with two sources, the second failing, in which the first is published.
- [x] C.3 The column hold and the one `--accept`. Verify: the two hold scenarios as tests.
- [x] C.4 `status` as in the design, and the `not_filled` field with its one-off catalogue script. Verify: a test for each state; the script's diff touches only `note` and `not_filled`; the script is not committed.
- [x] C.5 `test_recovery.py`, six kill points. Verify: each passes ten times in a row on the iMac's memory disk.
- [x] C.6 Free-disk floor and trim at the start of a run. Verify: a test with a small floor.

## D. Close (reviewer, Opus)

- [x] D.1 Review C.5 and C.3 against the design; try one kill point the tests do not have. Two were added (before the facets commit; the run that is repairing a kill, killed), and two runs started together.
- [x] D.2 On the iMac: `run --rehearse` on the real store; then `run`, killed after ten minutes and started again. Both are recorded in `MEASUREMENTS.md`. `~/minetl-runs/tools/settle/` and `~/minetl-runs/source/work-reports/` are removed.
- [x] D.3 `README.md`, `PLAN.md` section 1a and `NAMING.md` say what is built. `openspec validate --all --strict`. The full suite once, slow tests included, with the result in the pull request.

## E. From the review of sprint 1 (one worker, Sonnet; task 1.8 of `docs/minetl/rebuild/SPRINTS.md`)

After #277 is merged. One pull request. Nothing of sprint 2 is published before it.

- [x] E.1 The run history and the lock are in the store's root; the work folder holds only what can be made again. Verify: `status` and `run --dry-run` typed in two folders with one `MINETL_STORE` print the same; two `run`s with different `--work` on one store leave one working (`test_recovery.py`); with the work folder deleted after a run, the next run fetches nothing that was not due and publishes nothing; a rehearsal still changes no content file of the store.
- [x] E.2 At its start a run calls `publish` once for all stored sources, and `publish` reads the head and the file list again only after its own commit or a `Stale`. The source infos are loaded once a cycle and handed down. Verify: in `test_cycle.py`, a run over three stored sources with nothing to send asks the publisher for its file list once; `test_catalogue_load.py::test_a_whole_cycle_opens_each_source_file_once` stays a strict xfail until the cutover: `load_source_infos`, now called once, belongs to the frozen pipeline and opens each source file beside the catalogue (0.7 s a run).
  Built but for the last: one `publish` call, one read of the dataset and `load_source_infos` once a cycle are tested.
  The xfail stays: `load_source_infos` (the frozen loader, ruling 3) opens each source file itself, and the runner's
  catalogue has opened it too, so one call a cycle still makes two opens.
- [x] E.3 `status`: a stored source with no run row; a run that is working; a column hold names the mapping file; `check` only for a decode failure; a source over the scratch cap names the cap and says to make it a collection. Verify: a test for each line.
- [x] E.4 `land` requires `--units`. Verify: without it the command exits 2 and fetches nothing.
- [x] E.5 Delete `run --pin`, `_pin` and the `pins` parameter of `run`; delete `dry_run` from `publish` and `publish_facets`. Verify: `git grep` finds no caller; the two tests that called `dry_run` assert the same counts from the report of a real publish to a `FilePublisher`.
- [x] E.6 The `site` step is refused as `resource` when its statements would pass half the machine's memory. Verify: with the limit injected below the pinned source's need, the step fails before `load` is called, the published facets are unchanged and `status` exits 1 with both numbers.
- [x] E.8 (sprint 3, task 3.5; review of sprint 2, ruling 7) One kill point with the `run` producer registered: killed before the facets commit, started again. Verify: the second run's exit code is an unkilled run's, `verify` reads the facets back, the `run` facet is among them, and the tree but for the files made from the history equals the unkilled one; ten times in a row.
- [ ] E.7 (lead) On the iMac, once the running `run` has exited: move `work/runs.jsonl` into the store; `status` gives the counts it gave before. Then `run` with nothing to send: its time from the start to the first fetch, before and after E.2, into `measurements.md` of this change. `README.md` says that `status` needs no `--work`, and that a `run` without it costs a rebuild of engine state and nothing else.
  Open for the time only. **Moved, checked 2026-12-25:** the store's `runs.jsonl` begins with the 441 rows of the old
  one, byte for byte, so `status` counts from the same history; the status printed before the move was not kept.
  `README.md` says both things. **The time:** the two whole runs in the history are in `MEASUREMENTS.md`, and neither
  had nothing to send. The next `run` that publishes gives it.

## F. Publishing in batches (one worker, Sonnet)

On 2026-12-23 a run made about 170 commits to the source dataset in under two hours, one a source, and then 44 sources
in a row failed with `TransientError`. The likely cause is the Hub's limit on commits; its number is not confirmed.

- [x] F.1 One commit carries several sources: they wait and are sent when they fill a commit, when the first has waited ten minutes and at the end of a pass; the start of a run sends everything stored in as few commits as the limits allow. Verify: a test counts the commits of 170 small sources and of a pass over several.
- [x] F.2 A 429 pauses publishing for the time the Hub gives, ten minutes when it gives none; fetching goes on; what waits is sent afterwards or left in the store, said in one `status` line. Verify: a test with one 429 and one with a 429 every time.
- [x] F.3 The history row and `status` name the status code the Hub answered. Verify: a test.
- [x] F.4 A source that cannot be published never blocks the others of its commit. Verify: a bad source among good ones.
- [x] F.5 A kill between upload and commit with several sources waiting is repaired by the next run. Verify: the `mid-upload` point of `test_recovery.py`.

