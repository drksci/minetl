# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here.

## Why

Most of what the data needs from a report is its text, and the publisher already provides it. Decision D102 sets
the order (publisher's text, then the text layer, then our OCR only for pages that fail). S3 part A measured the
first tier on 2026-12-23: 88% of pages are usable from the publisher's OCR Word file, and where a PDF text layer
exists it holds the same words (`docs/minetl/rebuild/MEASUREMENTS.md`). So this step builds the first tier for every
stored report, with no model, and leaves the rest to S6. Design: `docs/minetl/rebuild/PLAN.md` section 9.

**Step S4, document text. Sprint 2** (`docs/minetl/rebuild/SPRINTS.md`, tasks 2.0 and 2.1).
**Demonstrates:** `run` turns every stored report's Word text into `document` and `chunk` rows, and a producer joins
`run` by one module and one line.
**Time target:** agent time about 4 hours (11 tasks) across two implementers, one after the other. Gating machine
time: none; native `uv` on the iMac; one tokenizer file.
**Implementer:** Sonnet. **Reviewer:** Opus, for the registry and the anchor rule. Architect: Fable.

Rewritten on 2026-12-23 after S7: the report files are fetched and decoded by `run` as the collection
`au_qld_gsq_report_files` (tables `ocr_text` and `report_main`), so this step fetches nothing and opens no file.

## What Changes

- **A producer joins `run` by declaration.** `runner/derived/` holds one list of producers; each entry says which
  producers it reads and builds its own steps from published files. `run` builds them in order after `site`, and
  the facets commit and the cards take their facets from the same list. `runner/run.py` is not edited again for a
  new producer.
- Producer `read_text`: the collection's `ocr_text` table and the report source's `documents` table give `document`
  (bibliographic properties as the publisher worded them, `text_origin`, the usability result). A per-document
  usability check as in D102, its thresholds in the catalogue.
- Producer `chunk_text`: `chunk`, with a character span into the document's text, the Word file's own page number
  as `word_page`, and a token count by a tokenizer named on the row.
- Facets `document` and `chunk`, declared under `catalog/minetl/rebuild/` (the frozen facet runner loads every file
  under `catalog/minetl/facets/`).

**Moved out** (SPRINTS.md, "Dropped or deferred"): the PDF text layer, the `page` facet, `files` resources and
`text_of` go to S6, which is the step that fetches PDFs. Embeddings, the `Embedder` port and batched producers go to
`later-shared-work` until something reads a vector (owner decision 3). Required relations are checked in S5, where
the first relation that can dangle appears.

**Files touched:** `src/minetl/runner/derived/**`, `src/minetl/runner/run.py`, `src/minetl/runner/publish_facets.py`,
`src/minetl/runner/facet_card.py`, `src/minetl/producers/text.py`, `src/minetl/producers/chunk.py`,
`catalog/minetl/rebuild/document*.yaml`, `tests/minetl/rebuild/**`, `pyproject.toml` and `uv.lock` (a `doc` group),
`docs/minetl/rebuild/**`, this change. Nothing under `landing/`, `engine/`, `connectors/`, `core/`, `services/`,
`sources/` or `jobs/`.

## Success criteria

On fixtures, with the folder publisher, in the fast tier:

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/test_run.py -k registry` | a producer registered by the test is built and published; a second run calls nothing; a producer that fails stops only the producers that read it | 10 s |
| `pytest tests/minetl/rebuild/test_documents.py` | `document` and `chunk` match the expectations; every document has a `text_origin` or a missing reason; every token count equals a fresh count; with `chunk_text` at version 2 only it runs and no `ocr_text` row is read | 10 s |
| `git diff --stat` of the pull request for `read_text` and `chunk_text` | no line of `runner/run.py`, `runner/cycle.py` or `engine/` | |

Once, on the iMac's real store (nobody watches it; the result is read when it has exited):

| Command | Expected | Limit |
|---|---|---|
| `python -m minetl.runner run --offline` | `document` and `chunk` are built for every decoded report; reports a second, chunks a second and peak memory go into `MEASUREMENTS.md` | 30 min |
| the same command again | `calls=0` on every stage | 2 min |
| `python -m minetl.runner run --rehearse` | both facets are published to a folder and read back | 10 min |

## Capabilities

### New Capabilities

- `documents`: document text from the publisher's tier, and chunks with exact token counts.

### Modified Capabilities

- `landing`: a source that is many files is landed in batches, and its bodies are kept as served (built in S7).
- `facets`: producers join the cycle by declaration.

## Impact

- New dependencies in a `doc` group: `semantic-text-splitter` and `tokenizers`. No model, no container.
- `document` and `chunk` become public with the next `run`. Under D174 a later change of their schema rebuilds and
  replaces them.
- `document` carries the bibliographic properties the owner asked for on 2026-12-23 (PLAN.md section 1b): title,
  authors, publisher, issued date, type, report number, series, language, identifiers, source URL, accessed date,
  each as the publisher worded it. They map to CSL-JSON and Dublin Core on the card; no cleaned value is added here.
