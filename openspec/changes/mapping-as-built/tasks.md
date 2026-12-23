# Tasks

Moved from `s1-first-table` on 2026-12-24 with their ticks and wording; the old id is in brackets. On hold: see the
proposal for what the check of that day found.

## 1. Mapping, as built

- [x] 1.1 (3.1) Spike: call the mapping interpreter of `sources/harmonise.py` on one decoded table as a function. Verify: rows returned without touching disk. If it cannot be done with a thin wrapper, stop and report.
- [x] 1.2 (part of 3.2) Implement `map_site`. Verify: unit test on one pinned unit. As built: the producers `statement` and `site`.
- [x] 1.3 (part of 3.3) Row stamping and reuse of published rows by input hash, for facets. Verify: second `app.update()` reports zero producer calls; with engine state deleted, a `cpu` test producer is still not called.
- [x] 1.4 (part of 3.5) Verify reconciliation of staging for facets: remove one unit from the snapshot, run, and confirm its staging file is gone.
- [x] 1.5 (4.1; as built: a copy; see design) Implement `runner/compact.py`. Verify: output sorted by `(h3_fine, id)`; file metadata carries licence and source id.
- [x] 1.6 (part of 4.3; a second run writes no file) Test byte stability of compaction across two runs. Verify: identical SHA-256, or record the finding and switch the criterion to row hashes.
- [x] 1.7 (5.3) Write `test_side_by_side.py`. Verify: zero differing rows on shared columns.

## 2. The owner's decision

- [ ] 2.1 (added 2026-12-24, so that this change does not read as finished) The owner decides what the mapping layer is to be. Verify: the decision and its date are in the layer table of `docs/minetl/rebuild/OPERATING.md`. Until then this change is neither built on nor archived.
