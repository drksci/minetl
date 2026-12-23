# Tasks

Sprint 2 (`docs/minetl/rebuild/SPRINTS.md`). Group 1 is task 2.0 and is merged before groups 2 to 4 (task 2.1) start.
One pull request each, with its tests, this change's ticks and the documents under `docs/minetl/rebuild/`.

## 1. Producers join `run` by declaration (worker 2.0)

- [x] 1.1 `runner/derived/__init__.py`: `Reader`, `Registered` and the list, as in the design. `run` builds each entry's steps after `site`, in order, one stage an entry. Verify: a producer registered by a test is built and compacted; a second run calls nothing.
- [x] 1.2 A producer that fails stops only the entries that name it in `after`. Verify: a test with three entries, the first failing, the third independent and published.
- [x] 1.3 `publish_facets` and the facet card take their facets from the list. Verify: the test producer's facet is in the facets commit and has a card, with no edit to either module for it.
- [x] 1.4 `site` stays as it is unless moving it into the list removes code; say which in the pull request. Verify: `test_run.py` and `test_recovery.py` pass and take no longer than before.

## 2. `document` (worker 2.1)

- [x] 2.1 Declare `document` and `chunk` under `catalog/minetl/rebuild/`, with a summary for every property. Verify: the catalogue loads; a missing summary fails the load.
- [x] 2.2 `producers/text.py` `read_text`: one `document` row a report, from `documents` and `ocr_text`. Verify: fixture expectations; a report with no Word file has a row with `text_missing = pending` and no text.
- [x] 2.3 The usability check, thresholds from the catalogue. Verify: a garbage fixture fails and a good one passes; the result and its reason are on the row.

## 3. `chunk` (worker 2.1)

- [x] 3.1 `producers/chunk.py` `chunk_text`. Verify: the chunk text equals the document text at its span; `word_page` is the Word file's number or null; no column is called `page_id`.
- [x] 3.2 Token counts by the tokenizer named in the catalogue, its file pinned by hash. Verify: every `token_count` equals a fresh count.
- [x] 3.3 Register both in `runner/derived/text.py`, a step a part of the collection. Verify: a second batch of files builds steps for that part only; with `chunk_text` at version 2, `read_text` is not called.

## 4. Proof and close (worker 2.1, then the lead)

- [ ] 4.1 Update `README.md`, `NAMING.md` (the two facets' ids) and the specs. Verify: `openspec validate --all --strict`. Run the fast tier once and write the result in the pull request.
- [ ] 4.2 (lead) The three real-store commands of the proposal; the numbers into `MEASUREMENTS.md`.

## 5. From the review of sprint 2 (`docs/minetl/rebuild/SPRINTS.md`)

5.1 and 5.2 are task 2.7, merged before `document` and `chunk` are first published. 5.3 to 5.6 are task 3.1, one pull
request that changes no published byte. 5.7 and 5.8 are task 3.2.

- [x] 5.1 An id is one row: a part of `document` leaves out the files a later part of the collection holds, and that list is in its input hash. Verify: a Word file fetched again in part 3 leaves one `document` row and one set of chunks over all parts; `read_text` is called for part 3 and for the part that had the file, and for no other.
  Proven by `tests/minetl/rebuild/test_documents.py::test_a_file_fetched_again_is_one_row_and_rebuilds_only_the_part_that_had_it`.
- [x] 5.2 `document` loses `authors`, `issued`, `series`, `language` and `identifiers`, in the schema and in `facets.yaml`. Verify: the schema in `test_documents.py`; the catalogue loads.
  Proven by `tests/minetl/rebuild/test_documents.py::test_documents_have_text_or_the_reason_they_have_none`.
- [x] 5.3 The engine runs a declared producer's steps one at a time; `_one_at_a_time` is deleted. Verify: with two parts, the second step's `load` is not called before the first step's file is written; `test_documents.py` passes unchanged.
  Proven by `tests/minetl/rebuild/test_engine.py::test_one_at_a_time_a_part_is_not_loaded_until_the_one_before_is_written`; `test_documents.py` passes with only its import lines changed.
- [x] 5.4 `runner/derived/reader.py` holds `Reader` and `Registered`; `__init__.py` is the list with its imports on top. The keys of a file's metadata are in `minetl/contracts/metadata.py` and nowhere else; the part of a path is read by a function of `contracts`. Verify: `git grep '"minetl\.'` finds the keys in that one file; the architecture test fails on an import of `run`, `fill`, `cycle`, `publish` or `publish_facets` from `runner/derived/`.
  Proven by `tests/minetl/test_minetl_architecture.py`: `test_a_file_metadata_key_is_written_in_contracts_alone` and `test_a_declared_producer_does_not_import_what_runs_it` (the rebuild packages; the frozen pipeline keeps its own keys).
- [x] 5.5 `links.py` reads `redistribute` from the catalogue it is given and no longer calls `load_source_infos`. Verify: a test counts no read of a source file by `extent_steps` or `link_steps` beyond the catalogue's own.
  Proven by `tests/minetl/rebuild/test_run.py::test_the_links_read_no_source_file_the_catalogue_has_not`.
- [ ] 5.6 `site` is built in `work/derived/site` under its own name. Verify: the fixtures' published tree is byte for byte what it was before this pull request, the manifest's `code` aside; a run after it reuses the published sites and calls nothing.
- [x] 5.7 A part of `document` is keyed by its own files and the listing's rows of its reports. Verify: a changed listing row of a report in part 2 calls `read_text` for part 2 only; no other `document` file is written.
  Proven by `tests/minetl/rebuild/test_documents.py::test_a_new_listing_builds_only_the_parts_whose_reports_changed`.
- [x] 5.8 The catalogue tables count nulls a file at a time. Verify: `publish_facets` over ten times the parts peaks under 20% higher; the counts are the same.
  Proven by `tests/minetl/rebuild/test_cards.py::test_publishing_ten_times_the_parts_holds_one_part_of_text` (Arrow memory).
