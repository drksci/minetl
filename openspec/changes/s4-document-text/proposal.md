# Proposal

## Why

Most of what the data needs from a report is its text, and many publishers already provide it: as a
separate text file, or as a text layer in the PDF. Decision D102 sets the order (publisher's text, then
the text layer, then our OCR only for pages that fail), and this step builds the first two tiers for every
report with no model but the embedder. Structure and OCR come later and only where needed (S6).
Design: `docs/minetl/rebuild/PLAN.md` section 9.

**Step S4, document text.** Agent time about 2.5 hours (13 tasks). Gating machine time: none heavy;
native `uv` on the iMac; a small embedding model download (tens of MB for a static model). No container
if S3 confirms the cheap path. Depends on S1; publishes through S2.
**Implementer:** Sonnet. **Reviewer:** Opus, for the text-tier rules and the anchor model.

## What Changes

- `files` resources in landing, with companion resources (`text_of`): a report's PDF and the publisher's
  text extract are both fetched as units, stored as blobs, and tied together in the blob table.
- Port `TextReader` with three implementations, all without models: publisher DOCX or text file;
  PDF text layer (pypdfium2); none (the page is marked `missing = pending` for S6's OCR).
- A per-page usability check (characters, share of plausible tokens, control characters) as in D102.
- Producers `read_text` (document, page), `chunk_text`, `embed_chunks`; port `Embedder`.
- Facets `document`, `page` (with `text_origin`: `publisher`, `text_layer`, `ocr`, or missing), `chunk`,
  `chunk_embedding`.
- Relations with `required` validated at compaction; batched producers.
- Pin `tests/pins/au_qld_gsq_reports/`: about 10 reports chosen in S3, with their publisher text where it
  exists. Bodies over the 5 MB git limit are named by SHA-256 and fetched into the pin cache.

**Files touched:** `src/minetl/producers/**`, `src/minetl/landing/**`, `src/minetl/engine/**` (batching),
`catalog/minetl/facets/documents/**`, `catalog/sources/au.yaml` (rebuild keys of `au_qld_gsq_reports`),
`tests/minetl/rebuild/**`, `tests/pins/au_qld_gsq_reports/**`, `pyproject.toml` (`doc` group),
`docs/minetl/rebuild/**`.

**Success criteria** (iMac, native `uv`):

| Command | Expected | Limit |
|---|---|---|
| `minetl run --pin tests/pins/au_qld_gsq_reports` | `document`, `page`, `chunk`, `chunk_embedding` match expectations; every page has a `text_origin` or a missing reason; reports per hour printed | 5 min |
| the same command again | zero producer calls; zero files opened | 10 s |
| bump `chunk_text` to version 2 | only it and `embed_chunks` run; zero source files opened; old rows replaced | 2 min |
| recount tokens for every chunk with the named tokenizer | all equal | 30 s |

## Capabilities

### New Capabilities

- `documents`: document text by tiers, pages, chunks with exact token counts, and embeddings.

### Modified Capabilities

- `landing`: adds `files` resources and companion resources.
- `facets`: adds declared relations with required and optional validated, and batched producers.

## Impact

- New dependencies in a `doc` group: `pypdfium2`, `python-docx` or direct XML reading (decided in task 2.1),
  `semantic-text-splitter`, `tokenizers`, an embedder (`model2vec`, or ONNX Runtime in the container if
  S3 and task 3.3 choose the transformer).
- Publisher files that need the website's session are fetched only by the existing D83 route; a file that
  cannot be fetched that way is left, and its document has `missing = error` on text. A block stands unless the owner decides otherwise (D175).
- Revisits D151 (embeddings "not taken"): the lead records the new decision at merge.

## Added by the owner, 2026-12-23 (PLAN.md section 1b)

- Documents carry bibliographic properties that map to CSL-JSON and Dublin Core (title, authors, publisher, issued
  date, type, report number, series, language, pages, identifiers, source URL, accessed date), with the publisher's
  wording beside any cleaned value.
- Large downloads resume by range after a break, in the transport seam; size and hash are checked at the end.