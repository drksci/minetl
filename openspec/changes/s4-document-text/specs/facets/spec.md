# Spec Delta

## ADDED Requirements

### Requirement: Declared relations are validated
A relation property SHALL declare its target and whether it is required, and compaction SHALL keep a row with a missing or dangling required relation out of the current files, recording it in history as invalid.

#### Scenario: Required relation missing
- **WHEN** a chunk row has no `document_id`
- **THEN** it is absent from the current chunk files and present in history with `missing` set to `invalid` for that property

#### Scenario: Optional relation missing
- **WHEN** a chunk from publisher text has no `page_id`
- **THEN** it is written to the current files with that property null

### Requirement: Batched producers
A producer MAY declare a batch size, in which case the engine SHALL call it with batches while still reusing results per input.

#### Scenario: Partial reuse in a batch
- **WHEN** 100 chunks are run and 90 have published embeddings with the same input hash
- **THEN** the embedder is called for 10 chunks only
