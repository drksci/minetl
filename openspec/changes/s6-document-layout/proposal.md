# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here.

## Why

S4 gives text, chunks, embeddings and links for every report from the cheapest text available. What it
cannot give is structure: tables with cells, figures with captions and classes, and text for pages that
have none. This step adds a layout parse and OCR, run only where they are needed: pages without usable
text, and documents picked by a rule. Design: `docs/minetl/rebuild/PLAN.md` section 9.

**Sprint 4** (`docs/minetl/rebuild/SPRINTS.md`). It takes over from S4 the PDF text layer, `page`, `files` resources
and `text_of`, which need the PDFs this step fetches. This proposal and its tasks are rewritten at sprint 3's review,
from S3's numbers.

**Step S6, document layout.** Agent time about 2.5 hours (13 tasks). Gating machine time on the iMac:
as measured in S3 (image, models, seconds per page); one pass over the pages that need it in the pin.
Depends on S3's decision and S4's facets.
**Implementer:** Sonnet. **Reviewer:** Opus, for the element model (it is frozen once published) and to
run and sign the measurement. 

## What Changes

- Uses the layout backend chosen in S3.
- A rule in the catalogue says which documents get a layout parse (default: pages with no usable text; documents whose text mentions tables of assays or whose type is a plan).
- Port `Parser` (layout) in `producers/ports.py`, returning our own element model and plain vectors,
  with one contract test that any backend must pass.
- Producers: `parse_layout` (blocks, tables, figures, crops for selected pages) and `ocr_pages` (text for pages that failed the usability check, written to `page` with `text_origin = ocr`).
- Facets: `block`, `table`, `figure`. `page` rows gain text where OCR ran; chunks, embeddings and mentions for those pages then follow from S4's and S5's producers with no new code.
- Expectations for the three new facets on the existing pin.
- `docs/minetl/rebuild/MEASUREMENTS.md`: the numbers, the machine, the commands.

**Files touched:** `src/minetl/producers/**`, `src/minetl/landing/**` (files resources),
`src/minetl/engine/**` (batched producers), `catalog/minetl/facets/documents/**`, `catalog/sources/au.yaml`
(the rebuild keys of `au_qld_gsq_reports` only), `Dockerfile`, `tests/minetl/rebuild/**`,
`tests/pins/au_qld_gsq_reports/**`, `pyproject.toml` (a `doc` dependency group), `docs/minetl/rebuild/**`,
`docs/COSTS.md` only if the Hugging Face Job fallback is used.

**Success criteria** (in the `doc` image on the iMac):

| Command | Expected | Limit |
|---|---|---|
| `minetl run --pin tests/pins/au_qld_gsq_reports` | `block`, `table`, `figure` written for the selected pages only; pages that had no text now have OCR text and chunks; per-stage timings printed | one hour; target under 30 min |
| the same command again | zero producer calls; zero PDFs opened (counter) | 30 s |
| count of PDF opens | each selected PDF opened once for layout; no PDF opened that the rule did not select | |
| `pytest tests/minetl/rebuild/test_parser_contract.py` | passes for the chosen backend and for the fallback | 2 min |

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `documents`: adds layout elements and OCR for the pages that need them.

## Impact

- New dependencies in a `doc` group only: the chosen layout backend with its OCR. None is imported
  outside `producers/backends/`.
- Runs in the container runtime set up in S3, started for the job and stopped after.
- Model weights are downloaded once into a named volume; they are transient.
