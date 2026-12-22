# Tasks

## Must be settled before any facet is published

- **`retrieved_at` is in a statement's row hash**, so an unchanged record gets a new hash after every refetch.
  Settled when `row_hash` leaves it out, or it moves off the row, and a test refetches unchanged records to the
  same hashes.
- **`site` is built only from the sources named on the command line**, so a run over a few would replace the
  whole table with a partial one. Settled when `site` always reads every published statement partition,
  whatever was named, with a test.
- **A forced `site` run is undefined**, including which previous edition it reads; ids stay stable through that
  input. Settled when the design says which it reads and how to force it, and a test shows the ids unchanged.
- **Statement ids depend on the row's position in the source table**, so an inserted row renames later ones.
  Owner decision needed: accept it, or derive the id from the record's key or content.
- **A source with no licence is silently left out of the `licence` expression on `site` rows**
  (`producers/site.py`). Settled when such a source fails its own step with a clear reason and a test shows it.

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
