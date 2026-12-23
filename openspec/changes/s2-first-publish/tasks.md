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

Restated at the review of sprint 1 (`docs/minetl/rebuild/SPRINTS.md`, rulings 1 and 2; the design's Scratch section).

- [x] 2.1 A hard cap on a source's scratch; past it the source fails as `resource` and publishes nothing. Verify: `test_large_bodies.py::test_more_than_the_scratch_cap_is_a_resource_error`; `status` on such a source names the cap and says to make it a collection.
  Proven by the named test; by `test_large_bodies.py::test_a_source_past_the_scratch_cap_fails_and_stores_no_snapshot_and_no_table`;
  by `::test_a_larger_limit_in_an_entry_writes_nothing_past_the_source_cap` (a download is held to the source's cap too);
  and, for `status`, by `test_fill.py::test_a_source_over_the_scratch_cap_names_the_cap_and_the_way_out`.
- [ ] 2.2 Memory: ten sources of one size in place of one. Verify: the peak of fetching, decoding, statements and publishing grows by less than 20%; with the limit set under what the statements need, the `site` build fails as `resource` before it reads them and the published facets stay.
  Met for decoding: `test_cycle.py::test_decoding_memory_does_not_grow_with_the_number_of_sources` (+12%). Not met for
  fetching: `::test_fetching_memory_does_not_grow_with_the_number_of_sources` is a strict expected failure (+39 to 42%),
  because `fill` asks four hosts at once; one host at a time it is +14% (`MEASUREMENTS.md`). The refusal of `site` is
  E.6 of S7. Statements and publishing are not measured: they wait for the owner's approval of the layers above the first.
- [x] 2.3 The work folder holds only what a run can make again. Verify: the work folder is deleted after a run; the next run fetches no source that was not due and publishes nothing; the folder's size after the fake run is in `MEASUREMENTS.md`.
  Proven by `test_cycle.py::test_a_lost_work_folder_costs_no_fetch_and_no_commit`: no request, no new commit in either
  repository, no table written again.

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

## 6. What the owner added and no task held (sprint 2, task 2.5 of `SPRINTS.md`)

One worker, one pull request, after #277 and SPRINTS 1.8. Its `catalog/` file goes in sprint 2's batch.

- [x] 6.1 A catalogue without `facets.yaml` that has a facet to publish does not load. Verify: with the file removed, `publish_facets` refuses and names the file; the catalogues of `test_cycle.py` and `test_recovery.py` copy it and no other test changes.
  Proven by `tests/minetl/rebuild/test_cards.py::test_a_catalogue_with_no_facets_file_publishes_nothing_and_names_the_file`; `catalogue()` of
  `test_cycle.py`, which `test_recovery.py` uses, copies the file.
- [x] 6.2 The `run` facet: a declared producer (`runner/derived/history.py`) over the store's run history, with its text in `facets.yaml`. Verify: it is built and published with no edit to `run.py`; a run whose only new thing is run rows makes no commit; no row holds a URL with a query, a token or a raw response.
  Proven by `tests/minetl/rebuild/test_cards.py::test_run_rows_alone_make_no_commit_and_go_out_with_the_next_change`,
  `::test_the_published_history_carries_nothing_private`, `::test_the_run_history_is_the_last_declared_producer` and
  `::test_the_history_step_is_keyed_by_every_other_declared_facet`. It did take one edit to the seam:
  `Reader.history`, since the history is not a published file.
- [x] 6.3 A source card shows, from the `run` facet: last checked, last successful update, state, latest error, success rate over 30 days. Verify: a source whose last two runs failed shows the error class's plain words and 0 of 2; no value is a literal.
  Proven by `tests/minetl/rebuild/test_cards.py::test_a_source_card_shows_the_fetch_history_as_of_its_newest_row` and
  `::test_the_card_lines_follow_the_rows`. The lines are as of the newest published row, not of now.
- [x] 6.4 Each dataset and source card gives its citation: the URN with `@<commit>` and where the commit is read. `catalog_facet.partitioned_by` is right for a per-source facet that is not a base facet, and a derived facet's card has its Sources section (left by #277). Verify: a test for each.
  Proven by `tests/minetl/rebuild/test_cards.py::test_each_dataset_and_source_card_gives_its_citation` and
  `::test_derived_facets_say_how_they_are_partitioned_and_what_they_draw_on`.
- [x] 6.5 (task 2.7, before the `run` facet is first published) The published column `run` is `run_id`; `started_at` and `ended_at` are UTC timestamps; the card of `run` says that rows of the source `site` are the facets stage. Verify: the schema in `test_cards.py`; the source card's lines are what they were.
  Proven by `tests/minetl/rebuild/test_cards.py::test_run_rows_alone_make_no_commit_and_go_out_with_the_next_change` and the
  source card tests beside it.

## 7. `docs.json` (sprint 3, task 3.3 of `SPRINTS.md`; review of sprint 2, ruling 9)

One worker, one pull request, after task 3.1. It is not on the way to the cutover and waits for nothing but 3.1.

- [x] 7.1 `contracts/schemas/docs.json` and the path in `contracts/paths.py`, with the shape of the design. Verify: the design's example validates; an object with a `time` or a `commit` member does not.
- [x] 7.2 `runner/docs_json.py`: the file from the commit's `catalog_*` tables, the producers' specs and registry, the Typer app and the enumerations of `contracts`. Verify: on the fixtures every facet of the manifest is named with its properties, row count and card; every command of `--help` is named; a producer, command, enumeration or record without a first docstring line fails the load and is named.
- [x] 7.3 `publish_facets` writes it and `schemas/docs.json` in the facets commit, as it writes the cards. Verify: a second run makes no commit and the file's bytes are the same; a changed summary in `facets.yaml` changes the file, the card and `catalog_facet` in one commit; `verify` reads it back with no token.
- [x] 7.4 `NAMING.md` section 2 names the file; `README.md` gives its address. Verify: `openspec validate --all --strict`; the fast tier once, with the result in the pull request.
