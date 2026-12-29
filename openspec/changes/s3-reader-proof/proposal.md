# Proposal

**On hold.** This change belongs to a layer that is not approved ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md),
"Scope, and the circuit breaker"). No task of it is to be started, built on or archived until the architect approves the
layer and writes the approval and its date here.

## Why

Two things about documents are unmeasured, and the second matters only if the first falls short.
First: how much of the report corpus can be read with no model at all, from the publisher's own OCR text
or a PDF text layer (D102), how fast, and how good that text is. Second: how fast and how well a layout
parser runs on the iMac's four 2015-era cores, for the tables and figures the cheap path cannot give.
This step measures both on a small sample and decides. It depends on nothing else and can run beside S1.
Design: `openspec/changes/later-shared-work/design.md` section 9.

**Sprint 3** (`docs/minetl/rebuild/SPRINTS.md`, task 3.6), part B only. Part A was run on 2026-12-23
(`docs/minetl/rebuild/MEASUREMENTS.md`): 88% of pages are usable from the publisher's text, so S4 and S5 run with no
container and no model. The rest of this proposal is revised at sprint 2's review.

**Step S3, reader proof.** Agent time about 1.5 hours (9 tasks). Gating machine time on the iMac: part A
(cheap path) minutes, plus fetching about 10 reports by the D83 route (unmeasured; may be the slowest
part). Part B (layout), all unmeasured: Colima 15 to 30 minutes; two environments 30 to 90 minutes on the
slow disk; models about 1 GB; runs of minutes.
**Implementer:** Sonnet runs it. **Decision:** Opus, from the numbers, by the rule below.

## What Changes

- **Part A, cheap path:** for about 10 reports, fetch the publisher's text extract, the PDF and
  `Report_Main_<id>.json`; record what each contains; read text by tier; compare a sample of pages with
  the scan by eye and by the usability check; report reports per hour.
- **Part B, layout:** a container runtime on the iMac (Colima), used for the job and stopped after; two
  layout backends judged on tables and figures only.
- `Dockerfile` with targets `net` and `doc`.
- A throwaway script `scripts/reader_proof.py` that runs two parser backends on the same 20 pages and
  prints a comparison. It is deleted when S6 lands.
- `measurements.md` in this change with the comparison, and `adr/0006` updated with the choice.
- No change under `src/`. No spec change.

**Files touched:** `Dockerfile`, `scripts/reader_proof.py`, `measurements.md` in this change,
`docs/minetl/rebuild/adr/0006-document-parser.md`, `openspec/changes/later-shared-work/design.md` (section 10 rows).

**Success criteria:**

| Step | Expected | Limit |
|---|---|---|
| part A on about 10 reports | answers, with counts: does the DOCX keep page boundaries, tables, headings; are the PDFs searchable; what is in `Report_Main` JSON; share of pages with usable text per tier; reports per hour | 1 h of machine time |
| both backends on the 20-page sample | a filled table: pages per minute, peak memory, image size, text accuracy on 5 checked pages, cell grid on 2 tables, class of 4 figures | 2 h of machine time |
| decision | one default chosen by the rule; or a stop with reasons | |
| afterwards | Colima stopped; only images tagged `minetl` exist; disk use recorded | |

**Go/no-go, part A.** If publisher text or a text layer gives usable text for most pages of the sample,
S4 and S5 run natively with no container and no model but the embedder, and part B decides only S6. If it
does not, report to the owner before S4: OCR moves ahead of S4.

**Go/no-go, part B.** If backend B (no torch) is within 20% of A on quality and not slower, B is the default.
Otherwise A. If the better one is slower than 15 seconds a page, S6 is limited to documents
picked by a rule and the owner is told before S6.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None.

## Impact

- Starts a container runtime on the iMac (owner agreed). Limits: 3 CPUs, 8 GB, 20 GB disk; through
  `~/bin/imac-build`; not at login; Docker Desktop left alone.
- If Colima cannot be installed without Homebrew within 30 minutes: one prepaid Hugging Face Job on
  `cpu-basic` (about $0.01 an hour; needs credit the owner adds), recorded in `docs/COSTS.md`.
