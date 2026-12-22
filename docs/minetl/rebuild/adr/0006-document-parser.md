# ADR 0006: Publisher's text first; a layout parser only where needed, behind a port

**Status:** accepted, 2026-12-23 (D173); the backend choice is made by S3's measurement.
**Decision number:** assigned by the lead at merge. Follows D102.

**Context.** Many publishers supply text. Layout parsers are slow on old CPUs and heavy to install: on the
Intel iMac, current torch, ONNX Runtime, OpenVINO and OpenCV do not install natively.

**Decision.** Text comes by tier: publisher's text file, PDF text layer, then OCR for pages that fail a
usability check. Text, chunks, token counts, embeddings and mentions run from the first two tiers for
every report, natively. Layout (tables, figures, crops) and OCR run in a Linux image only for selected
pages and documents. Parser, OCR and embedder sit behind ports returning our own types; each backend must
pass one contract test; backend id and version are part of the producer version.
Layout candidates: Docling with torch, and Docling's ONNX Runtime install without torch; the torch-free
one is preferred if S3 finds it good enough. Fallback for text: pypdfium2. Default embedder: a static
model, unless S4's comparison shows it clearly worse.

**Rejected.** PyMuPDF and pymupdf4llm (AGPL). marker (weights under a revenue-limited licence).
unstructured (heavier, caption linking undocumented). OCRmyPDF as a separate pre-pass (a second read).

**Consequences.** S4 and S5 need no container if S3 part A confirms the cheap path. Evidence is page-level
only where a tier gives pages.
