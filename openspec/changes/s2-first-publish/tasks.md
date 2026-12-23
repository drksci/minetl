# Tasks

## Settled before any facet is published

Each with a test in `test_run.py`: a statement is named by its record, not its row, so an added row renames no other;
`retrieved_at` is left out of a statement's row hash; `site` reads every
published statement partition; the earlier sites and aliases are part of the `site` input hash (s1 design); a source
with no named licence carries `LicenseRef-minetl-not-stated`.

## 1. Publisher

- [x] 1.1 Define `Publisher` and `Stale`; implement `FilePublisher`. Verify: a commit with a stale parent raises `Stale` and changes nothing.
  Proven by `tests/minetl/rebuild/test_publisher.py::test_a_commit_with_a_stale_parent_raises_and_changes_nothing[_folder]`.
- [x] 1.2 Implement `HubPublisher` with `preupload_lfs_files` and `create_commit(parent_commit=…)`. Verify: unit test against a fake `HfApi`; no live call.
  Proven by the same test, `[_hub]`. `create_commit` does the upload, so there is no separate `preupload_lfs_files` call.
- [x] 1.3 With the owner's OK only: one live commit to a scratch private dataset, and one with a stale parent. Verify: record the exception the Hub returns in the design; delete the scratch dataset.
  Run 2026-12-23 by the lead with the owner's OK, on a private scratch dataset since deleted: the stale parent got HTTP 412, `Stale` through the port (design).

## 2. Scratch and streaming

- [ ] 2.1 Implement `Scratch` with a hard cap and backpressure. Verify: with a 2 MB cap and a 5 MB pin the run passes and sampled scratch use never exceeds the cap.
  Partly: a hard cap (`test_large_bodies.py::test_more_than_the_scratch_cap_is_a_resource_error`), no waiting. See the design.
- [ ] 2.2 Memory test: the pin repeated ten times as synthetic units. Verify: peak RSS grows by less than 20%.
  Not met: statements and sites are built from everything at once. See the design.
- [ ] 2.3 Footprint test. Verify: after a run the work directory holds engine state only; its size is written to `MEASUREMENTS.md`.
  Not met as written: `tests/minetl/rebuild/test_cards.py::test_a_run_leaves_no_unit_body_in_the_work_folder` shows only the engine's folders and the run history are left, staging files among them, and `MEASUREMENTS.md` has no size.

## 3. Commit sequence

- [x] 3.1 Implement data commits by batch and the facets commit; write `manifest.json` validated against its schema. Verify: layout equals NAMING.md section 2 (test walks the store).
  Proven by `tests/minetl/rebuild/test_cards.py::test_both_datasets_hold_the_layout_and_the_manifest_fits_its_schema`. There are no data commits of a snapshot in progress (design).
- [x] 3.2 Kill tests: after a data commit; after uploads before the facets commit. Verify: the next run makes exactly one facets commit and no reader sees a partial one.
  Proven by `tests/minetl/rebuild/test_recovery.py` (after a source commit) and `tests/minetl/rebuild/test_facets_kill.py` (between the facet uploads and the facets commit).
- [x] 3.3 Second run publishes nothing. Verify: head unchanged.
  Proven by `tests/minetl/rebuild/test_cycle.py::test_a_clean_store_is_published_and_a_second_run_changes_nothing`.

## 4. Catalogue and cards

- [x] 4.1 Read the existing generated cards (D156); note in the pull request what is reused.
  Read; nothing of D156's `minetl.cards` is reused (design).
- [x] 4.2 Add the authored keys and load-time validation, including the naming rules and scalar types (YAML reads `country: NO` as boolean false: a non-string where a string is declared must fail). Verify: removing the `site` summary fails the load naming the facet; a property named `siteName` fails; an unquoted `NO` country code fails with a message saying to quote it.
  Proven by `tests/minetl/rebuild/test_cards.py`: `test_a_catalogue_that_breaks_a_rule_does_not_load`, `test_nothing_is_published_from_a_catalogue_that_does_not_load`.
- [x] 4.3 Build the `catalog_*` tables and render the two cards and `README.md`. Verify: no count or rate in a card is a literal in the catalogue.
  Proven by `tests/minetl/rebuild/test_cards.py::test_the_cards_say_what_was_measured_from_the_facets` and `::test_a_changed_count_reaches_the_cards_with_no_catalogue_edit`.

## 5. Documentation and close

- [ ] 5.1 Update `NAMING.md`, `PLAN.md` section 10 (U11 and the Hub exception), `docs/COSTS.md`, and the specs. Verify: `openspec validate --all --strict`.
  Partly: the specs of this change, with the Hub exception. `NAMING.md`, `PLAN.md` and `COSTS.md` are not updated.
- [ ] 5.2 Run `uv run pytest -q` once and write the result in the pull request.
  Not run.
