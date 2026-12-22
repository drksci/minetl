# Design

## Context

The iMac is Intel x86_64 on macOS 13. Current ONNX Runtime, OpenVINO, OpenCV and torch do not install
natively there (PLAN.md section 10, L1), so the parser runs in a `linux/amd64` container. The image
architecture matches the host; nothing is emulated.

## Goals / Non-Goals

**Goals:**
- Two backends, same pages, same machine, comparable numbers.
- A decision recorded with its evidence.
- First, the share of the corpus that needs no parser at all.

**Non-Goals:**
- Any pipeline code. Benchmarking container runtimes. Tuning beyond default options plus one variant
  (fast against accurate table mode).

## Decisions

### Part A: the cheap path (first)

- **Sample:** about 10 reports chosen to span decades and types, at least 3 with a publisher extract and
  3 without. Check the iMac for files already fetched before downloading anything
  (`blobs/originals/…/au_qld_gsq_reports` holds 14 PDFs and one DOCX from earlier work).
- **Access:** these files return 403 to a plain request. Use the existing D83 route only. Never log in,
  never take a credential or cookie from the site's code. If the route cannot fetch a file, record that
  and move on; the answer "not fetchable at a useful rate" is a result.
- **Questions to answer with counts:** does the DOCX carry page boundaries (are its section breaks one per
  page: compare the count with the PDF's page count); tables; headings. Do the PDFs have a text layer.
  What `Report_Main_<id>.json` holds: metadata only, or text with positions.
- **Known so far (weak):** one DOCX: 54,410 characters, 9 tables, 135 section breaks, no explicit page
  breaks, no heading styles. Ten PDFs: no text layer on the first five pages of any.
- **Quality:** five pages per report compared with the scan by eye, scored good, usable or poor; and the
  usability check of D102 run on every page.

### Part B: layout backends (judged on tables and figures only)

| | Backend A | Backend B |
|---|---|---|
| Install | `docling` (pulls CPU torch) | `docling-slim[format-pdf,models-onnxruntime,feat-ocr-rapidocr-onnx]` |
| OCR | RapidOCR | RapidOCR on ONNX Runtime |
| Unknown | speed on four old cores | whether layout, tables and figure classes all run without torch (U9) |

- **Sample:** 20 pages from three public GSQ reports already cited by the current pipeline: 10
  born-digital, 10 scanned, at least two tables and four figures. Fetched once by the script; counts only
  are printed.
- **Quality** is judged against a hand-made answer file for 5 pages (text), 2 tables (cell grid) and 4
  figures (class), written by the implementer before running either backend.
- **Runtime:** Colima binaries under `~/minetl-runs/tools`; `colima start --vm-type vz --mount-type
  virtiofs --cpu 3 --memory 8 --disk 20`. Weights and outputs in a named volume. Free disk is checked
  before any pull.
- **Measurement:** wall time per page from the script; peak RSS from `docker stats` sampled each second;
  image size from `docker image ls`.

## Risks / Trade-offs

- **Colima without Homebrew** may be awkward (it needs Lima and its guest agent). Time-boxed; the fallback
  is a paid job of a few cents, which measures cloud cores, so the iMac number would then still be open.
- **Twenty pages is a small sample.** It bounds speed well and quality only roughly. S4 reports quality
  on the full pin.
