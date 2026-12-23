# Tasks

## Must be settled before any facet is published

- **Statement ids depend on the row's position in the source table**, so an inserted row renames later ones.
  Owner decision needed: accept it, or derive the id from the record's key or content.

Settled, each with a test in `test_run.py`: `retrieved_at` is left out of a statement's row hash; `site` reads every
published statement partition; the earlier sites and aliases are part of the `site` input hash (s1 design); a source
with no named licence fails its own step.

## 1. Publisher

- [ ] 1.1 Define `Publisher` and `Stale`; implement `FilePublisher`. Verify: a commit with a stale parent raises `Stale` and changes nothing.
- [ ] 1.2 Implement `HubPublisher` with `preupload_lfs_files` and `create_commit(parent_commit=…)`. Verify: unit test against a fake `HfApi`; no live call.
- [ ] 1.3 With the owner's OK only: one live commit to a scratch private dataset, and one with a stale parent. Verify: record the exception the Hub returns in the design; delete the scratch dataset.

## 2. Scratch and streaming

- [ ] 2.1 Implement `Scratch` with a hard cap and backpressure. Verify: with a 2 MB cap and a 5 MB pin the run passes and sampled scratch use never exceeds the cap.
- [ ] 2.2 Memory test: the pin repeated ten times as synthetic units. Verify: peak RSS grows by less than 20%.
- [ ] 2.3 Footprint test. Verify: after a run the work directory holds engine state only; its size is written to `MEASUREMENTS.md`.

## 3. Commit sequence

- [ ] 3.1 Implement data commits by batch and the edition commit; write `editions/<edition>.json` and `current.json` validated against their schemas. Verify: layout equals NAMING.md section 2 (test walks the store).
- [ ] 3.2 Kill tests: after a data commit; after uploads before the edition commit. Verify: the next run produces exactly one edition and `current.json` never names a partial one.
- [ ] 3.3 Second run publishes nothing. Verify: head unchanged.

## 4. Catalogue and cards

- [ ] 4.1 Read the existing generated cards (D156); note in the pull request what is reused.
- [ ] 4.2 Add the authored keys and load-time validation, including the naming rules and scalar types (YAML reads `country: NO` as boolean false: a non-string where a string is declared must fail). Verify: removing the `site` summary fails the load naming the facet; a property named `siteName` fails; an unquoted `NO` country code fails with a message saying to quote it.
- [ ] 4.3 Build the `catalog_*` tables and render the two cards and `README.md`. Verify: no count or rate in a card is a literal in the catalogue.

## 5. Documentation and close

- [ ] 5.1 Update `NAMING.md`, `PLAN.md` section 10 (U11 and the Hub exception), `docs/COSTS.md`, and the specs. Verify: `openspec validate --all --strict`.
- [ ] 5.2 Run `uv run pytest -q` once and write the result in the pull request.
