# Proposal

**On hold.** No task of it is to be started until the architect writes the approval and its date here.

**Re-based 2026-12-29** on `unify-layer` (design sections 8 and 11): what it still promises stays; what `unify-layer`
now does is dropped. `design.md` is as first written; where it differs, this file and the specs hold.

## Why

The publisher's text does not give tables with cells, figures with captions and classes, or text for pages that have
none. A layout parse and OCR give them, run only where needed. `SPRINTS.md` sprint 4; planned after the cutover.

## What Changes

- A rule of `catalog/rules.yaml` says which documents get a layout parse; the file is opened once.
- OCR for pages that failed the usability check; `text_origin` says `ocr`.
- A `Parser` port with one contract test; figures and tables are given a class with no paid model.

| Changed | Why |
|---|---|
| the facets `block`, `table`, `figure` are rows of `piece` (kind `page`, `table`, `figure`; running text is `passage`) | design section 8 |
| an element's id is by the file's SHA-256, page and ordinal, not by the document | one file in two reports is read once |
| embeddings are dropped | `piece_vector` is not in the first milestones (design section 8) |
| the rule and the reconciler are `unify-layer`'s (tasks 6.1) | one place for rules |

## How it is shown, and who builds

On pinned pages in the `doc` image: pieces for the selected pages only; a second run opens no PDF;
`test_parser_contract.py` (2 min). **Implementer:** Sonnet. **Reviewer:** Opus.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `documents`: adds layout pieces and OCR for the pages that need them.

## Impact

The chosen layout backend with its OCR, in the `doc` group only, imported only under `producers/backends/`.
`src/minetl/producers/**`, `src/minetl/landing/**`, `src/minetl/engine/**`, `catalog/rules.yaml`, `Dockerfile`, tests.
