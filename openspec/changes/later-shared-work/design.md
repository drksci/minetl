# Design notes for work that is not built

The parts of the rebuild's plan of 23 December 2026 that are still ahead, moved here when the plan was retired on 29 December. They keep
their section numbers, because other changes name them. Nothing here is approved to build: each part becomes a change of its own.
Where the design of the unify layer (`openspec/changes/unify-layer/design.md`) says otherwise, that one holds.
A section named here and not found below is in [the plan as it was](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/PLAN.md).

## 8. Source parameters

A parameter is typed and is either a literal or one SQL `SELECT` evaluated by DuckDB at plan time.

```yaml
au_qld_lidar_tiles:
  adapter: stac
  params:
    collection: {type: string, value: qld-lidar-1m}
    bbox:  {type: bbox, sql: "SELECT ST_Extent_Agg(geom) FROM facets.site WHERE state = 'QLD'", shrink: keep}
    since: {type: date, sql: "SELECT max(fetched_at) FROM snapshot WHERE source = 'au_qld_lidar_tiles'", default: 1900-01-01}
```

- **Types:** `string`, `int`, `double`, `bool`, `date`, `bbox`, `geometry`, and lists of these.
- **What the SQL may read:** the views `facets.<facet>` at the **head commit** and
  `snapshot` (the published snapshots as a table). Nothing else is attached; external access is disabled.
- **Validation at catalogue load, offline:** the statement parses; it is a single `SELECT`; it names only
  allowed relations and existing columns (bound against empty tables built from the schemas); it returns
  one row whose columns match the declared type. A catalogue that fails does not load.
- **Reproducibility:** the snapshot manifest records, per parameter, the resolved value, the SQL text and
  the commit it was evaluated against. `params_hash` is part of the snapshot id. A replay uses the
  recorded values and never re-evaluates.
- **`shrink`:** `keep` (default) means a unit that falls outside a parameter that got smaller stays landed
  and its rows stay; `drop` treats it as gone.

## 9. Documents: each file read once per tier, cheapest first

Most of what the data needs from a report is its text, and publishers often supply it. Decision D102 sets
the order and the rebuild follows it: **the publisher's text file, then the PDF's text layer, then our OCR
only for pages that fail a usability check.** So there are two paths:

- **The cheap path, for every report (S4, S5):** text by tier, chunks, exact token counts, embeddings,
  mentions and links. No model but the embedder; no container.
- **The slow path, only where needed (S6):** layout parsing (tables, figures, crops) and OCR, for pages
  without usable text and for documents picked by a rule.

This deliberately replaces "one parse per PDF" with "each file opened once per tier". What stays strict:
every artefact is produced once, and nothing downstream re-reads a source file.

```
 report ─┬─ publisher text (companion resource, `text_of`) ─┐
         ├─ PDF text layer ─────────────────────────────────┼─► read_text ─► document · page (text_origin)
         └─ (neither usable: page marked pending) ──────────┘        │
                                                                     ├─ chunk_text ─► chunk (token_count, tokenizer)
   S6, selected pages only:                                          │     ├─ embed_chunks ─► chunk_embedding
   PDF ─► ocr_pages ─► page.text (text_origin = ocr) ────────────────┘     ├─ coordinates_from_text ─► mention_coordinate ┐
   PDF ─► parse_layout ─► block · table · figure (+ class, crop)           ├─ mapsheets_from_text   ─► mention_mapsheet   ├─► resolve_mentions
                                                                           └─ places_from_text      ─► mention_place      ┘   ─► site_document, document_place
```

- **`text_origin`** on each page (or on the document when the tier has no pages): `publisher`,
  `text_layer`, `ocr`.
- **Pages are never invented.** Publisher text without page boundaries gives chunks whose anchor is the
  document and a character span; `chunk.page_id` is an optional relation. Cheap alignment is done only by
  exact match against a text layer.
- **Companion resources.** A source declares that one resource is the text of another (`text_of`); `add`
  detects them by name or type. Which other states offer this is unknown until measured.
- **What is known about Queensland's repository** (2026-12-23): 77% of 107,812 reports list an "OCR
  extract" DOCX (lead's count). One extract examined: 54,410 characters, 9 tables, 135 section breaks, no
  explicit page breaks, no heading styles. S3 part A (MEASUREMENTS.md) found a text
  layer in 7 of 8 PDFs, and that Word section numbers are not reliably the scan's pages. The contents
  of `Report_Main_<id>.json` are unknown. The files answer 403 to a plain request; the D83 route applies.
  These are thin samples; S3 part A measures about 10 reports before S4 starts.
- **Place names come from OpenStreetMap** (owner decision): names, localities, boundaries, roads and points of
  interest, through the existing `osm_pbf` connector on regional extracts, filtered while reading. State gazetteers
  are not ported. A place a publisher states in its own table is mapped as a `place` like any record, and Wikidata is an
  ordinary source for what OpenStreetMap does not hold. A specialist source (mining districts, goldfields, historic
  names) is added only if the measured miss rate on the pinned reports shows the need. OSM is ODbL: its rows are in
  files of their own and take no part in the choice of an area's files (`unify-layer` design section 10).

| Element | Producer | Output facet | Consumers |
|---|---|---|---|
| publisher text, PDF text layer | `read_text` (once per file and tier) | `document`, `page` with `text_origin` | everything below |
| page or document text | `chunk_text` | `chunk` with `token_count`, `tokenizer`, optional `page_id`, char span | embedding, mentions, retrieval, any model call |
| pages with no usable text (S6) | `ocr_pages` | `page.text` | the same producers, no new code |
| selected PDFs (S6) | `parse_layout` | `block`, `table`, `figure`; crops | classes, assays, plans |
| chunk text | `embed_chunks` | `chunk_embedding` (`model`, `dim`, vector) | retrieval, clustering, near-duplicate detection |
| figure crop + caption | `classify_figures` | `figure.class`, `figure.class_confidence` | plan selection, posters, digitising |
| table cells | `classify_tables` (header rules) | `table.class` (assay, drill log, production, other) | assay extraction (later) |
| chunk text | `coordinates_from_text`, `mapsheets_from_text`, `leases_from_text`, `names_from_text` | `mention_coordinate`, `mention_mapsheet`, `mention_lease`, `mention_place` | `resolve_mentions` |
| mentions + site, place (OSM), sheet index | `resolve_mentions` (spatial join, names) | links `site_document`, `document_place`, `document_tenure` | pages, search, dossiers |

- **Affinity is two steps on purpose.** Mentions are read once per chunk and never again. Resolution is a
  join over facets. A new node kind, or a better gazetteer, reruns the join, never the reading.
- **Required and optional** are declared per relation in the facet file. Compaction validates: a row
  missing a required relation is quarantined with `missing = invalid`; an optional one is null.
- **Each artefact once.** Token counts, embeddings and classes are properties on the element they describe,
  produced by one producer, keyed by the element's content hash, and published as rows that later runs reuse.
- **Ports, not libraries.** The parser, OCR and the embedder each sit behind a narrow port that returns our
  own element model and plain vectors (`parse(pdf) -> Elements`, `embed(texts) -> ndarray`). No Docling,
  torch or ONNX type reaches a facet. One contract test, run against any backend, checks the element model:
  ids, reading order, bboxes inside pages, character spans that index the page text, table cell grids,
  caption links. We ship one default and the contract, not a plugin framework. Backend id and version are
  in each row's provenance and in the producer version, so a switch is an explicit rebuild and never a
  silent mix; vectors of different models are never compared.
- **Torch-free first, decided by measurement.** The S3 proof runs the same pinned PDFs through at most two
  backends in the Linux image: Docling with torch, and Docling's ONNX Runtime install without torch
  (`docling-slim` with `format-pdf`, `models-onnxruntime`, `feat-ocr-rapidocr-onnx`). It compares pages per
  minute, peak memory, image size, and quality on text, tables and figure classes. If the torch-free one is
  good enough it becomes the default, and the `doc` image may shrink enough to drop the second image
  target. Apple Vision OCR (used today by `dossier/page_text`) is macOS-only and is not a default.
- **Layout parser choice (S6):** see section 10, rows P1 and L3. Primary **Docling** (MIT; one `DoclingDocument` with page,
  bbox and character span on every item; table structure; picture items with caption references; OCR only
  where there is no usable text; a figure classifier that already separates maps, engineering drawings,
  charts and photographs, on CPU). Fallback **pypdfium2** text and boxes with **pdfplumber** tables for
  born-digital files where Docling fails or is too slow, writing the same facets with coarser blocks and
  no figures. OCR is RapidOCR inside the parse; OCRmyPDF is not a separate pass. Docling's own chunker is
  not used: it counts tokens without special tokens and ties chunking to the parse, and we want chunking
  to be a separate memoised producer over `block`. Rejected: PyMuPDF and pymupdf4llm (AGPL), marker (model weight terms),
  unstructured (heavier, weaker provenance), img2table and Camelot (tables only).
- **Embedding model** is a catalogue value. S4 measures two: a small transformer (`BAAI/bge-small-en-v1.5`,
  384 dimensions, through ONNX Runtime in the image) and a static model (model2vec class, no torch, runs
  natively on the iMac). The static class matters
  beyond speed: it can embed a query in a browser or a Worker, which is what search by meaning needs with no
  server.
- **S4 and S6 report** time per stage, reports per hour, chunks/s, embeddings/s, seconds per page for
  layout and OCR, and peak memory, on the pinned set, and prove by counter that a second run opens no file.

## 10. Verified against docs

C = confirmed, X = corrected, U = unconfirmed (a risk until measured).

| # | Claim | Source | Result |
|---|---|---|---|
| H1 | A free CPU Space can run the runner | HF Spaces docs and pricing | **X** Creating a Docker or Gradio Space needs PRO on a personal account. Not used. |
| H2 | HF Jobs are free | HF Jobs docs | **X** Prepaid credit required; `cpu-basic` $0.01/h, 2 vCPU, 16 GB; default timeout 30 min, settable; cron schedules and bucket volumes exist. |
| H3 | `create_commit(parent_commit=…)` is compare-and-set | `huggingface_hub` 2.8 reference | **C** Fails if the revision moved. Exception type undocumented: the adapter treats any failure as stale and re-reads. |
| H4 | `upload_large_folder` for big pushes | `huggingface_hub` 2.x | **X** Removed. `upload_folder` may split into several commits. Use `preupload_lfs_files` + one `create_commit`. |
| H5 | Buckets give conditional writes | HF Storage Buckets docs | **X** Only through the S3 gateway (`If-None-Match`), which needs S3 credentials. Not relied on. |
| H6 | Limits | HF repo and rate-limit docs | **C** < 100k files per repo, ≤ 10k per folder, 25k files per commit; 1,000 API and 5,000 resolve calls per 5 min on a free token. |
| H7 | Parquet rewrites deduplicate | HF Xet docs | **C** only with content-defined chunking (`pyarrow` ≥ 21). **U6** whether DuckDB's writer does it; compaction writes through pyarrow if not. |
| H8 | Range reads work through the redirect | measured 2026-12-23 | **C** 302 (`no-store`) then 206; anonymous limit header `resolvers` 3,000 per 300 s; signed URL valid about 1 h and different on every call. |
| H9 | Blob content types | measured | **C** webp, png: correct type, inline, CORS `*`. svg (small file): `image/svg+xml`, CORS only for huggingface.co, sandbox CSP. **U7** pdf, glb, html not tested (no sample; nothing was uploaded). |
| C1 | CocoIndex memo is a content-addressed cache | CocoIndex v1 docs, source at 6f4bf75 | **X** Scoped to the component, stored in LMDB under `db_path`, silently bypassed outside a component. Hence reuse by lookup on published rows. A fetched unit is such a component, and its memo is what resumes a fetch (ADR 0009). |
| C2 | CocoIndex retries and rate-limits fetches | CocoIndex 1.4.0 docs, 2026-12-24 | **X** In part. It has a `RateLimiter`, one budget an instance, and no general retry for a fetch function. The existing HTTP client keeps the retries, `Retry-After` and the pause after each answer, and is called inside the components (ADR 0009). |
| C3 | CocoIndex writes Parquet or object stores | same | **X** No such target. `localfs.declare_file` is not atomic. Staging files are local; publishing is ours. |
| C4 | `preview` is a free dry run | same | **X** Writes nothing but executes function bodies. |
| C5 | Sparse runs by `component_selector` | same | **C** with caveats: the root always runs; a wrong path selects nothing silently. We mount only the selected partition instead. |
| C6 | Logic change invalidates memo | same | **C** by function AST and `version=`; helpers that are not `@coco.fn` are invisible. Hence the explicit producer `version`. |
| C7 | Rust SDK allows the runner in Workers | same | **X** Same LMDB engine on a filesystem; nothing on wasm. The runner stays Python. |
| C8 | `SentenceTransformerEmbedder` gives token counts | same | **X** No tokenizer access. We call the tokenizer and the embedder ourselves inside a batched function. |
| C9 | CocoIndex splitter sizes by tokens | same | **X** By bytes. Chunking uses a token-aware splitter. |
| R1 | Cloudflare Containers need Workers Paid | Cloudflare docs | **C** $5/month; not taken. |
| R2 | Cloud Run has a monthly free tier | Google Cloud docs | **C** 240,000 vCPU-s and 450,000 GiB-s; jobs up to 168 h. |
| R3 | Lambda caps at 15 min | AWS docs | **X** 30 min now. Still unsuitable for runs. |
| L1 | Model runtimes install natively on the Intel iMac (macOS 13) | PyPI file lists, 2026-12-23 | **X** torch: last macOS x86_64 wheel 2.2.2. ONNX Runtime: last 1.23.2 (1.32 is arm64 only). OpenVINO: arm64 only. OpenCV headless: x86_64 wheel needs macOS 15. Still native: pypdfium2, tokenizers, numpy, DuckDB, pyarrow, CocoIndex, model2vec. So native covers S1, S2, S4 and S5; anything with a layout or OCR model runs in the Linux image. |
| L3 | Docling can run without torch | `docling-slim` 2.159.1 extras on PyPI | **C** that the extras exist: `models-onnxruntime`, `feat-ocr-rapidocr-onnx`, `format-pdf`, separate from `models-local` (torch). **U9** that layout, tables and figure classes all run through ONNX Runtime with equal quality; S3 measures it. |
| L2 | Licences | PyPI metadata | **C** Docling MIT; pypdfium2 BSD/Apache; pdfplumber MIT; PyMuPDF AGPL or commercial; hishel BSD; stamina, aiolimiter, Splink MIT; OCRmyPDF MPL-2.0. |
| P1 | Docling meets the single-pass need on CPU | Docling and docling-core docs and source; Docling technical report (arXiv 2501.17887) | **C** for structure: every item has `page_no`, `bbox`, `charspan`; table cells; pictures with caption references; reading order; lossless JSON; a 26-class figure classifier (ONNX) that includes `engineering_drawing`, `geographical_map`, `topographical_map`, `photograph`. **U3** for speed: the report gives a mean of 3.1 s/page (median 0.79, p95 16.3) on 8 server vCPUs with OCR; four 2015-era cores are unmeasured. Docling's standard install requires torch (CPU wheel about 223 MB). S3 measures before S6 is built. |
| P2 | Other parsers | their repositories | **C** marker: weights under a revenue-limited licence. unstructured: Apache-2.0, torch and Tesseract, caption linking undocumented. MinerU: Apache-2.0 with added terms. PP-StructureV3: Apache-2.0, a credible second ML option not needed now. |
| P3 | Token-aware splitting and torch-free embedding | semantic-text-splitter, sentence-transformers, model2vec repositories | **C** `semantic-text-splitter` (MIT) splits by a Hugging Face tokenizer and returns character offsets. sentence-transformers has an ONNX backend but still requires torch. model2vec runs without torch. |
| U1 | An LMDB state directory restores on another machine | CocoIndex docs are silent | **U** Restore only into the same image and architecture; on any open error, discard it and reuse published rows instead. Tested when a second machine is added. |
| U2 | `num_unchanged` counts memo hits | docs unclear | **U** S1 asserts on our own producer-call counter, not on engine stats. |
| U4 | HF plan of the owner's account | not readable without a token | **U** Decides nothing in the plan; a PRO account would add a Space option only. |
| U8 | Public dataset storage stays free at tens of GB and beyond | HF storage docs state limits for private storage only | **U** Watched in `minetl status`; exit is section 14 row 1. |
| U11 | Uploaded files that no commit names are kept by the Hub | not documented | **U** Not relied on: each batch is committed. |
| U12 | CocoIndex runs synchronous functions off the event loop by itself | docs do not say | **U** We do not rely on it: CPU producers are dispatched to our own bounded pool. |
| U5 | Anonymous resolve limit is per client IP | header only | **U** A Worker shares Cloudflare's addresses. The Worker sends a read token (5,000 per 5 min for the account). |

## 11. Runtime: one image

One Dockerfile, `linux/amd64`, two targets from the same stages: **`net`** (landing, mapping, compaction,
publish; no model weights; about 0.4 GB) and **`doc`** (adds the parser with its models, OCR and the embedder; 2 to 4 GB with torch, unmeasured; smaller if the torch-free backend wins the S3 proof, in which case the two targets may merge).
The split is kept because a scheduled delta run that pulls 4 GB to fetch a few JSON pages wastes most of
its paid minute. Entry point `minetl run`; configuration by environment and flags; no state outside
`MINETL_WORK_DIR`; no platform branches in code. `minetl serve` is not built (section 12).

| Target | Free allowance | Limits | Beyond free | Fit |
|---|---|---|---|---|
| iMac (native `uv` for `net`; Colima for `doc`) | unlimited | 4 cores, 16 GB, slow disk | power | **Primary.** Heavy and model-session work. |
| HF Jobs `cpu-basic` | none (prepaid credit) | 2 vCPU, 16 GB, 50 GB; timeout settable; cron; bucket volumes | $0.01/h, about $1/month at 3 h/day | **Fallback** when the iMac is off. |
| GitHub Actions | 2,000 min/month private; free if public | 2 vCPU, 8 GB, 14 GB, 6 h/job | $0.008/min | Free fallback if the repository is public (owner treats minutes as metered, D-rule of AGENTS.md 3). |
| Cloud Run Jobs | 240k vCPU-s + 450k GiB-s/month (about 33 h at 2 vCPU) | 8 vCPU, 32 GB, 168 h/task, memory-backed disk | about $0.19/h at 2 vCPU, 8 GB | **Burst** for a backfill; needs a billing account. |
| Cloudflare Containers | none | needs Workers Paid | $5/month + usage | Not used. |
| AWS Lambda | 400k GB-s/month | 30 min, 10 GB | per ms | Not used: too short for a run. |
| HF Space (Docker) | none without PRO | 2 vCPU, 16 GB, sleeps | $9/month PRO | Not used. |

## 12. Online components

**Reads never materialise.** Everything a reader sees is a file written by a runner run. Nothing online
computes, so nothing online must stay up except the cache in front of the files.

| Component | Host | Free-tier limit that matters | Fallback |
|---|---|---|---|
| Facets, tables, blobs | Hugging Face datasets | 3,000 anonymous resolves per 5 min per client; 5,000 with a token | any fsspec store (R2, S3, GCS) by changing a URL |
| Blob links in pages | browser → `…/resolve/main/blobs/<aa>/<sha256>.<ext>` directly (owner decision) | per-visitor limit; no browser reuse across views | none needed |
| Page HTML | consumer's Worker, range-reading page packs on HF, caching in Cloudflare's cache | Workers free: 100k requests/day, 10 ms CPU; two subrequests on a cache miss | serve stale from cache; 503 with `Retry-After` |
| Claim intake (later) | the same Worker writing D1 | D1 free: 100k row writes/day | claims are optional by design; dropping them loses nothing |
| Ad-hoc queries | DuckDB on the client (CLI, MCP, wasm) reading HF | the reader's own limit | download the files |
| Inline fills | **none.** A fast lane instead: the runner reads claims each run | latency of minutes | `minetl serve` from the same image if a real need appears |

**Recommendation on fills while a reader waits: option (c), no inline path.** A procedural fill that is
cheap enough to do while someone waits is cheap enough to have done for every row already (the owner's
procedural-first rule). What is left is slow or paid, and belongs in a run.

**Pre-rendered pages on Hugging Face** (the lead's design input, checked):

- *It works.* A range read through the redirect returns 206. Measured from Brisbane: 0.7 to 1.0 s for both
  hops from the iMac, 2 to 5 s on a poor link. That is a cache-miss cost only; the edge cache carries the
  load. It is too slow to be the uncached path, so the Worker must cache by `page_hash` with a long TTL.
- *Spend one resolve per pack, not per page.* The signed URL lasts about an hour. The Worker keeps it in
  memory (never stored, never linked) and range-reads the CDN directly. 105k pages in packs of 500 is about
  210 packs: a full crawl costs 210 resolves an hour instead of 105k.
- *Rendering is the consumer's job, not minetl's.* The HTML depends on the app's templates, so the page
  compile runs the app's own renderer (Node) over facets, keyed by `page_hash = H(app version, row hashes)`.
  minetl provides the row hashes and the pack and index contract. It stays product-agnostic.
- *Why pre-render.* Measured on prospect in production (33 pages): an uncached site page costs p50 42 ms
  and p95 204 ms of CPU, a place page p50 65 and p95 196, against a 10 ms limit. A cached page is 1 to 3 ms,
  but 7 of 33 cache hits cost 100 to 229 ms with nothing rendered; the cause is unproven (start-up or data
  loading suspected). So pre-rendering is necessary and may not be sufficient: **the serving Worker must
  also be tiny**, with no renderer, no large bundle and no index loaded at start. It needs the pack index
  entry for one page, which it gets by a range read of a sorted index, not by loading the index.
- *Build cost.* 105k pages at 42 to 204 ms is 1.2 to 6 hours of one core; on the iMac's four cores, 20
  minutes to 1.5 hours, for a first build and for every app-version change. A data change renders only the pages
  whose row hashes changed. To keep app changes cheap, the app version in the key should be the hash of the
  templates a page type uses, not of the whole app.
- *Lists.* Filtered and paged views cannot all be pre-rendered and are not. The hub pages and the first
  pages of each canonical list are pre-rendered for indexing. Filters run in the browser over a small
  pre-materialised index facet (105k rows of id, name, kind, H3, a few sort keys: a few MB compressed).
  Filter combinations are not indexable pages and carry a canonical link to the hub.
- *Blobs.* Link `resolve/main/…`, never a commit and never the signed URL: the path is the content hash, so
  `main` cannot change under a link, and a pinned commit would break when history is squashed. Tiles must
  not be individual blobs: a tiled layer is one PMTiles or COG file read by range.

## 13. Portable contracts

The runner is Python and does not run in Workers. What crosses to the Worker or browser is data and rules, not code:

- JSON Schema for every record and enum of NAMING.md sections 6 and 7.
- A short written rule for every path, id and hash (NAMING.md sections 2 and 3), restricted to what Web Crypto
  has: SHA-256, hex, base32, RFC 8785 canonical JSON.
- **Conformance vectors**, run by the Python tests in S1 and by a TypeScript module when the first Worker
  consumer needs one. TypeScript types are generated from the schemas, never written.

Worker code is a consumer of these contracts and of nothing else: reading `manifest.json`, page-pack index lookup,
cache keys, claim dedupe by `cell_id`, acceptance checks on read. The CocoIndex Rust SDK does not change
this (section 10, C7).

## 16. Tests of the design

### 16.1 Coverage of the ideas inventory

Scope is not added; the table says how each group would be expressed.

| Group | Expressed as | When |
|---|---|---|
| A1 retrieval by meaning | facets (`chunk`, `chunk_embedding`, mentions); query on the client | S4 and S5 give the data; search is later |
| A2, A3 assays, plan tagging for all sites | producers over `table` and `figure` | later, after S6 |
| A4 to A7, A14 drill-down pages, lists, other states, MCP | consumer only; virtual facets; DuckDB on the client | later |
| A8 to A13 | out of scope or owner-closed | not planned |
| B1, B2, B5 (inputs), B7, B8 geology, geochemistry, cadastre, newspapers | sources + derived facets by spatial join | later |
| B3, B4, B9, B10 magnetics, LiDAR, historic maps and photos | raster sources (unit = tile) + blob facets + per-tile producers | after typed blobs |
| B5, B6 dispersion, water | derived facets over H3 partitions with neighbour reads | later |
| B11, B15 imagery markup, on-request analyses | producers with `inferred` cells + fill rules + claims | later |
| C guides to goldfields | consumer; evidence packs are virtual facets; prose is an inference producer | later, owner go/no-go |
| D weather | sources with a time partition + a fill rule whose scope picks sites | later |
| E 3D and geology | producers over plans and terrain; blobs for meshes | later |
| F1 to F6, F8 coverage | sources and mappings; staged enrichment is fill rules | S7 onward, per source |
| F7 DQ1 to DQ7 | ruled out by design (16.3) | S1, S2, S7 |
| G delivery | consumer; virtual facets; tiles as single range-read files | later |
| H stope | consumer + claims; design only | not planned |
| I inference cache and lessons | inference port (16.4) | first milestone that runs inference |

### 16.2 What the design cannot express as only a source, facet or rule

| Case | What is missing | Smallest addition |
|---|---|---|
| `time-layout`: gridded time series (weather, water year) | Layout knows `source` and `h3`; a series also needs time, and retention | A third layout key `time(<period>)` and a `retain:` rule. Append-only partitions are never recompacted. |
| `halo-reads`: models over an area (dispersion, prospectivity, depressions from LiDAR) | A producer for one H3 partition must read its neighbours | `reads: {facet: terrain, halo: 1}`: inputs include the ring's published files; their hashes enter the memo key. Reads are from one commit, so no second lease. |
| `review-source`: review queues for proposed values | A human decision has to enter the system | Decisions are a **source** (an append-only table written through the claim intake). Accepted values are a derived facet: proposal joined to decision. No new cell state. Needs the one online write path of section 12. |
| `query-embedding`: semantic plus spatial retrieval | A query vector at read time, and an index | Choose an embedding model that runs in the browser or a Worker (static class). Filter by H3 first, then exact search over the survivors; publish an ANN index file only if that proves too slow. This is the only case that could force an online compute component. |
| `routing-role`: drive-time reach | A routing engine and road graph | An ordinary producer in the `heavy` lane, but it needs a third image role with the engine. Isochrones per origin town are a facet; arbitrary origins are claims. |
| Rasters and LiDAR derivatives | Output is tiles, not rows | Covered by typed blobs: a facet row per tile pointing at a blob; the published layer is one COG or PMTiles file. No new concept, but compaction needs a raster variant. |
| Historic sheets with fit error | nothing | The transform and its RMS error are properties on the figure; the warp is a blob. |

These are **named later extensions**, not work of S1 to S8. Checked against the contracts frozen in S1:

| Extension | Touches a frozen contract? |
|---|---|
| `time-layout` | Yes, the partition name. **Reserved now:** NAMING.md admits `t<period>` partitions and two-level partitions; the layout enum reserves `time`. |
| `halo-reads` | No. `input_hash` already hashes any set of input hashes. |
| `review-source` | No. Decisions are an ordinary source; the claim record is unchanged. |
| `query-embedding` | No. `chunk_embedding` names its model; a second model is a second facet. |
| `routing-role` | No. An image target and a lane name. |
| raster outputs | Yes, the manifest. **Reserved now:** each file entry carries `media_type`, so a manifest can list a COG or PMTiles file beside Parquet. |

### 16.3 The dossier rerun bugs

| Bug | Why it cannot recur |
|---|---|
| DQ1 question depends on file order | Producer inputs are sets; `input_hash` hashes the sorted content hashes. Order is not an input. |
| DQ2 a run for other sites drops held requests | There is no per-run list. Pending work is a view over state, recomputed each run. |
| DQ3 re-driving a succeeded request needs hand edits | No request state machine. Replacing an input changes its hash; dependants rerun; nothing is marked failed. |
| DQ4 a changed answer does not invalidate its facet | An answer is a result with a content hash that is an argument of every producer that reads it. |
| DQ6 prompt change | The prompt version is part of the result key. |
| DQ5, DQ7 | Not architectural: a geometry rule and a wrong citation. DQ7's class becomes a deterministic check (a cited reference must appear in the citation list). |

### 16.4 Inference cache and lessons (contract only; built later)

- **Every call is a producer with `cost: paid` and a row of the `inference_call` table:** task, model,
  prompt version, input references, output, lesson ids, usage, cost. Its input hash covers model, prompt
  version, input hashes, output schema hash and **lessons hash**. Accepted values land in their own facets
  with a reference back to the call. A call is never made twice for the same input hash.
- **Lessons are data:** `scope`, `task`, `text`, `status` (`proposed`, `approved`, `retired`), `evidence`,
  `version`. Scope is an explicit path (`documents/plan/longitudinal-section`), not stemming. A call gets
  the approved lessons on its path, general first, capped in length, after the stable prompt prefix so
  provider prompt caching still applies. Tags are not part of scope in the first version.
- **A new lesson never re-buys old results.** The lessons hash is in the key, so old results are simply
  results under an older lesson set and stay valid, marked as such. Re-running them is a fill rule with a
  scope and a budget.
- **Approval.** Lessons are proposed by a failed check, a correction or a retry that worked, replayed on a
  pinned sample, and approved by a person. A lesson that can be a deterministic check becomes one and is
  retired.
- Reserved from S1: the `inference_call` record schema with `lessons_hash` and `lesson_ids`. The lessons table arrives later.
