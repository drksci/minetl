# Proposal

**On hold.** No task of it is to be started until the architect writes the approval and its date here.

**Re-based 2026-12-29** on `unify-layer` (design sections 8 and 11): what it still promises stays; what `unify-layer`
now does is dropped. `design.md` is as first written; where it differs, this file and the specs hold.

## Why

Most of what the data needs from a report is its text, and the publisher already provides it (D102). The first tier,
for every stored report with no model, is built (17 of 20 tasks). Step S4; `SPRINTS.md` tasks 2.0 and 2.1.

## What Changes

- Text from the publisher's Word file where it passes a usability check, from one file a report.
- Passages with character spans and exact token counts. Pages are never invented.
- Built a part at a time, one part in memory, no file opened after decode.
- A producer joins `run` by declaration; collections are landed in batches. Both built.

| Changed | Why |
|---|---|
| `document`'s bibliographic properties and "no column empty by design" are dropped | a document is now mapped by rows from the publisher's record (`unify-layer` task 5.1); that reverses task 5.2's removal of authors and dates |
| "one row a report" becomes "one text a report"; ids of documents and chunks are dropped | things and pieces are `unify-layer`'s; a piece is keyed by content |
| `chunk` is named a passage | it becomes `piece` of kind `passage` (task 5.2). What is built stays until then |
| task 5.6 (`site` in its own work folder) is dropped | `site` is replaced |

## How it is shown, and who builds

`pytest tests/minetl/rebuild/test_documents.py` (10 s); the real-store commands of task 4.2, by the lead.
**Implementer:** Sonnet. **Reviewer:** Opus.

## Capabilities

### New Capabilities

- `documents`: document text from the publisher's tier, and passages with exact token counts.

### Modified Capabilities

- `landing`: a source that is many files is landed in batches, and its bodies are kept as served (built in S7).
- `facets`: producers join the cycle by declaration.

## Impact

`semantic-text-splitter` and `tokenizers` in the `doc` group. No model, no container. Nothing under `engine/`,
`connectors/`, `services/`, `sources/` or `jobs/`.
