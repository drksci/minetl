# Tasks

Checked against the code on 2026-12-24. The tasks of layer 2 (3.1, 4.1, 5.3, and the `statement` and `site` parts of 3.2,
3.3, 3.5 and 4.3) are now in `mapping-as-built`. Four tasks are open and are not left behind: 3.5 is `source-layer-defects` 3.5,
5.1 and 5.2 are `source-coverage` 1.5 and 1.6, and 4.2 is not to be built.

## 1. Contracts

- [x] 1.1 Create `src/minetl/contracts/` with `types.py` (enums, dataclasses), `paths.py`, `keys.py`, `errors.py`. Verify: `pyright` strict passes on the package.
- [x] 1.2 Implement `jcs`, `sha256_hex`, `base32`; include the RFC 8785 appendix cases as vectors. Verify: vector test passes.
  As built (audit, 2026-12-24): samples of the RFC, not all its appendix cases. The rest is `source-layer-defects` 3.6.
- [x] 1.3 Removed by the owner's ruling, 2026-12-24: the source layer has no record schemas beyond the catalogue entry and its options, which each connector's `Options` model already checks. `manifest` and `docs` keep theirs. The requirement "Record schemas" is deleted.
- [x] 1.4 Write `contracts/vectors/*.json` for every function of `paths.py` and `keys.py` and a test that runs them all. Verify: `pytest tests/minetl/rebuild/test_contracts.py` passes in under 2 s.
  As built (audit, 2026-12-24): every `*_path`, `*_id` and `*_hash` function and `jcs`. `plain` has none: `source-layer-defects` 3.6.
- [x] 1.5 Add the test that fails on a dataset path literal outside `contracts`. Verify: it fails when a literal is planted, passes when removed.
- [x] 1.6 Update `docs/minetl/rebuild/NAMING.md` for anything the implementation had to decide. Verify: every table row in NAMING.md sections 1 and 2 has a vector.
  As built (audit, 2026-12-24): the rows for views, the blob table and leases have no function: `source-layer-defects` 4.1.

## 2. Landing

- [x] 2.1 Define `Adapter` and `Raw` in `landing/ports.py` and implement the raw store. As built: the class is `StoreRaw`, and the HTTP port is the one of `connectors/ports.py`. Verify: a store that fails as the snapshot is written keeps no snapshot, and the next fetch uses the packs it left (test_landing.py: test_a_source_over_time_keeps_every_body_and_writes_no_file_twice); a stopped download leaves nothing (test_large_bodies.py: test_a_download_that_stops_part_way_leaves_nothing_behind).
- [x] 2.2 Implement `ConnectorAdapter` over the existing `arcgis` connector. Verify: unit keys for the pinned layer are stable across two listings.
- [x] 2.3 Retry and a pause for each host. As built: those of the existing `services/http` client, set by `Backoff`; no new library. Verify: 503 then 504 then 200 is one body, and two requests to one host are a pause apart (test_minetl_http.py: test_a_transient_status_is_retried_with_backoff_then_succeeds, test_a_pause_separates_requests_to_one_host).
  The pause of `fetch.yaml`, and the pause between two sources of one host, are not covered: `source-layer-defects` 2.1.
- [x] 2.4 Implement `land` with a limit, the snapshot written last. As built: bodies wait in scratch, so a failed fetch stores nothing and leaves the previous snapshot; the pages received are kept in the work folder. Verify: the next attempt does not ask for them again (test_fill.py: test_a_hanging_fetch_holds_up_no_other_publisher_and_resumes_after_the_cap).

## 3. Producers and engine

- [x] 3.2 Implement the producer registry and the producer of a source's own tables. As built: `decode`. Verify: every table kind is decoded with no request (test_adapter_kinds.py), and a run writes the tables (test_run.py: test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing).
- [x] 3.3 Implement `engine/app.py`, reuse by input hash and the call counter, for the tables. Verify: a second run makes no `decode` call, also with the engine's state deleted (test_run.py as above; test_fill.py: test_each_source_fails_or_fills_on_its_own).
- [ ] 3.5 Verify reconciliation of staging for the tables: remove one unit from the snapshot, run, and confirm its staging file is gone.
  Unticked 2026-12-24 (audit): no test does this. It is `source-layer-defects` 3.5.

## 4. Run and CLI

- [ ] 4.2 Add `minetl add <source>` and `minetl run --pin`. Verify: the success-criteria commands of the proposal.
  Unticked 2026-12-24 (audit): neither command exists. As built: `python -m minetl.runner check`, `land --units` and `run`. Not to be built: pins are recorded by `check --record` (`source-coverage` 1.5).
- [x] 4.3 A second run writes no table file. Verify: the count of files written is zero (test_run.py: test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing).

## 5. Harness and pin

- [ ] 5.1 (unticked 2026-12-24: ticked without the thing existing) Run `minetl add au_qld_minocc --units 8` on the iMac and commit the pin with `expect/`. Verify: pin is under 5 MB; prints counts only.
  Not to be built here: `source-coverage` 1.5 and 1.6 record a pin for each kind.
- [ ] 5.2 (unticked 2026-12-24: ticked without the thing existing) Implement `harness.replay` and `harness.expect` as a pytest plugin with a `NoNetwork` transport. Verify: replay passes in under 10 s and fails if any request is attempted.
  Not to be built here: `source-coverage` 1.5 replays the pins.

## 6. Documentation and close

- [x] 6.1 Update `docs/minetl/PLATFORM.md` package table and `tests/minetl/test_minetl_architecture.py` ranks after the lead records the decision. Verify: architecture test passes.
- [x] 6.2 Update `docs/minetl/rebuild/README.md` status and this change's spec deltas for anything that differed. Verify: `openspec validate --all --strict` passes.
  Unticked 2026-12-24 (audit): the deltas had not been updated. Done the same day, before this change was archived: the
  deltas, the design and the README say what was built.
- [x] 6.3 (once, at the end of the sprint: D173's testing rule) Run `uv run pytest -q` once and write the result in the pull request.
  Run on the iMac on `ff98dc17`, 2026-12-24: 1000 passed, 2 skipped, 1 expected failure, 261 s. Then `-m slow`: 4 passed,
  2 skipped, 1 expected failure (fetching memory, S2 task 2.2), 61 s.
