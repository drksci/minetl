# Tasks

## 1. Files and companion resources

- [ ] 1.1 Extend `ConnectorAdapter` for `ckan`: list files as units, store bodies as blobs with blob rows. Verify: one blob row per file with measured `media_type`.
- [ ] 1.2 Implement `text_of` and `match`. Verify: the text blob's row names its document file; a report with no extract has none and is not an error.
- [ ] 1.3 Honour `storage`. Verify: with `reference`, the blob row exists and no bytes are kept.

## 2. Text tiers

- [ ] 2.1 Implement `TextReader` for publisher DOCX (decide `python-docx` or direct XML; prefer no new dependency) and for the PDF text layer. Verify: unit tests on two pinned files each.
- [ ] 2.2 Implement the usability check with thresholds from the catalogue. Verify: a pinned garbage page fails; a pinned good page passes.
- [ ] 2.3 Implement `read_text` with the tier order, `text_origin`, the page rule and cheap alignment. Verify: expectations for `document` and `page`; no chunk has a `page_id` that the tier did not give.

## 3. Chunks, tokens, embeddings

- [ ] 3.1 Implement `chunk_text`. Verify: every `token_count` equals a fresh count by the named tokenizer; chunk text equals the text at its span.
- [ ] 3.2 Implement `Embedder` and batched `embed_chunks`. Verify: unit-length vectors; a second run embeds nothing; 90 of 100 reused when 90 are published.
- [ ] 3.3 Compare the static model and the transformer on ten pinned questions; choose the default. Verify: table in `MEASUREMENTS.md`.
- [ ] 3.4 Implement relation validation at compaction. Verify: a chunk with a null `document_id` goes to history with `missing = invalid`; a chunk with a null `page_id` passes.

## 4. Proof and close

- [ ] 4.1 Counters and timings. Verify: second run opens zero files and calls zero producers; a `chunk_text` version bump opens zero files.
- [ ] 4.2 Run the pin on the iMac; write reports per hour, chunks per second, embeddings per second, peak memory and the pass rate per tier to `MEASUREMENTS.md`.
- [ ] 4.3 Update facet and property summaries, `PLAN.md` section 10 and the specs. Verify: `openspec validate --all --strict`. Run `uv run pytest -q` once and write the result in the pull request.
