# Tasks

## 1. Contracts

- [ ] 1.1 Create `src/minetl/contracts/` with `types.py` (enums, dataclasses), `paths.py`, `keys.py`, `errors.py`. Verify: `pyright` strict passes on the package.
- [ ] 1.2 Implement `jcs`, `sha256_hex`, `base32`; include the RFC 8785 appendix cases as vectors. Verify: vector test passes.
- [ ] 1.3 Write JSON Schemas for snapshot, blob row, edition, current, lease, inference call and claim under `contracts/schemas/`. Verify: each schema validates its valid vector and rejects its invalid one.
- [ ] 1.4 Write `contracts/vectors/*.json` for every function of `paths.py` and `keys.py` and a test that runs them all. Verify: `pytest tests/minetl/rebuild/test_contracts.py` passes in under 2 s.
- [ ] 1.5 Add the test that fails on a dataset path literal outside `contracts`. Verify: it fails when a literal is planted, passes when removed.
- [ ] 1.6 Update `docs/minetl/rebuild/NAMING.md` for anything the implementation had to decide. Verify: every table row in NAMING.md sections 1 and 2 has a vector.

## 2. Landing

- [ ] 2.1 Define `Adapter`, `Raw`, `Http` in `landing/ports.py`; implement `LocalRaw`. Verify: a put interrupted before rename leaves no file under `raw/` and no snapshot (test kills between write and rename).
- [ ] 2.2 Implement `ConnectorAdapter` over the existing `arcgis` connector. Verify: unit keys for the pinned layer are stable across two listings.
- [ ] 2.3 Wrap `services/http` with `stamina` retry and a per-host `aiolimiter`. Verify: a fake transport returning 503 twice then 200 yields one landed unit; two hosts are limited independently.
- [ ] 2.4 Implement `land` with a unit budget, snapshot written after the last put. Verify: a failure on unit 5 of 8 leaves 4 landed units and the previous snapshot current.

## 3. Producers and engine

- [ ] 3.1 Spike: call the mapping interpreter of `sources/harmonise.py` on one decoded table as a function. Verify: rows returned without touching disk. If it cannot be done with a thin wrapper, stop and report.
- [ ] 3.2 Implement the producer registry, `decode_unit` and `map_site`. Verify: unit test on one pinned unit.
- [ ] 3.3 Implement `engine/app.py` (`partition_main`, `step`), row stamping, reuse of published rows by input hash, and the call counter. Verify: second `app.update()` reports zero producer calls; with engine state deleted, a `cpu` test producer is still not called.
- [ ] 3.4 Implement history in compaction. Verify: a withdrawn unit's rows are in `history-00000.parquet` with `row_status = withdrawn`, and absent from `part-*.parquet`.
- [ ] 3.5 Verify reconciliation of staging: remove one unit from the snapshot, run, and confirm its staging file is gone.

## 4. Run, compaction and CLI

- [ ] 4.1 Implement `runner/compact.py`. Verify: output sorted by `(h3_fine, id)`; file metadata carries licence and source id.
- [ ] 4.2 Add `minetl add <source>` and `minetl run --pin`. Verify: the success-criteria commands of the proposal.
- [ ] 4.3 Test byte stability of compaction across two runs. Verify: identical SHA-256, or record the finding and switch the criterion to row hashes.

## 5. Harness and pin

- [ ] 5.1 Run `minetl add au_qld_minocc --units 8` on the iMac and commit the pin with `expect/`. Verify: pin is under 5 MB; prints counts only.
- [ ] 5.2 Implement `harness.replay` and `harness.expect` as a pytest plugin with a `NoNetwork` transport. Verify: replay passes in under 10 s and fails if any request is attempted.
- [ ] 5.3 Write `test_side_by_side.py`. Verify: zero differing rows on shared columns.

## 6. Documentation and close

- [ ] 6.1 Update `docs/minetl/PLATFORM.md` package table and `tests/minetl/test_minetl_architecture.py` ranks after the lead records the decision. Verify: architecture test passes.
- [ ] 6.2 Update `docs/minetl/rebuild/README.md` status and this change's spec deltas for anything that differed. Verify: `openspec validate --all --strict` passes.
- [ ] 6.3 Run `uv run pytest -q` once and write the result in the pull request.
