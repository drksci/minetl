# Tasks

Sprint 2 (`docs/minetl/rebuild/SPRINTS.md`). Group 1 is task 2.0 and is merged before groups 2 to 4 (task 2.1) start.
One pull request each, with its tests, this change's ticks and the documents under `docs/minetl/rebuild/`.

## 1. Producers join `run` by declaration (worker 2.0)

- [x] 1.1 `runner/derived/__init__.py`: `Reader`, `Registered` and the list, as in the design. `run` builds each entry's steps after `site`, in order, one stage an entry. Verify: a producer registered by a test is built and compacted; a second run calls nothing.
- [x] 1.2 A producer that fails stops only the entries that name it in `after`. Verify: a test with three entries, the first failing, the third independent and published.
- [x] 1.3 `publish_facets` and the facet card take their facets from the list. Verify: the test producer's facet is in the facets commit and has a card, with no edit to either module for it.
- [x] 1.4 `site` stays as it is unless moving it into the list removes code; say which in the pull request. Verify: `test_run.py` and `test_recovery.py` pass and take no longer than before.

## 2. `document` (worker 2.1)

- [ ] 2.1 Declare `document` and `chunk` under `catalog/minetl/rebuild/`, with a summary for every property. Verify: the catalogue loads; a missing summary fails the load.
- [ ] 2.2 `producers/text.py` `read_text`: one `document` row a report, from `documents` and `ocr_text`. Verify: fixture expectations; a report with no Word file has a row with `text_missing = pending` and no text.
- [ ] 2.3 The usability check, thresholds from the catalogue. Verify: a garbage fixture fails and a good one passes; the result and its reason are on the row.

## 3. `chunk` (worker 2.1)

- [ ] 3.1 `producers/chunk.py` `chunk_text`. Verify: the chunk text equals the document text at its span; `word_page` is the Word file's number or null; no column is called `page_id`.
- [ ] 3.2 Token counts by the tokenizer named in the catalogue, its file pinned by hash. Verify: every `token_count` equals a fresh count.
- [ ] 3.3 Register both in `runner/derived/text.py`, a step a part of the collection. Verify: a second batch of files builds steps for that part only; with `chunk_text` at version 2, `read_text` is not called.

## 4. Proof and close (worker 2.1, then the lead)

- [ ] 4.1 Update `README.md`, `NAMING.md` (the two facets' ids) and the specs. Verify: `openspec validate --all --strict`. Run the fast tier once and write the result in the pull request.
- [ ] 4.2 (lead) The three real-store commands of the proposal; the numbers into `MEASUREMENTS.md`.
