# Maps and plans dataset (`ama-plans`)

Status: specified, not built (owner request 2026-12-13; DECISIONS D48, D49). A dataset of
the maps, plans and sections found inside source documents: each one cropped, classified,
read, linked to its mine, and (where quality allows) georeferenced and vectorised. Called
`drksci/ama-plans`, to keep "maps" for the sheets we draw ourselves (SPEC-MAPS).

It exists for two uses, and the schema is judged against them:

- **(a) Redrawing**: turn good historic plans into printable maps in the house style.
- **(b) 3D**: infer shafts, levels and stopes from level plans and sections for the site
  model (SPEC-3D).

## 1. Pipeline

Acquisition (SPEC-RESOURCES sections 5 and 6) delivers documents in interest order.

**Filter before any model (D53).** Stage 0 narrows candidates with cheap deterministic
steps, and only what survives reaches a layout, OCR or language model:

| Filter | Signal |
|---|---|
| Document relevance, before download | title and keywords, report type, commodity, permit or tenement match to the site, date, publisher's own file labels ("plate", "plan", "map") |
| Duplicates | file hash; the same plate attached to several reports is processed once |
| Page triage, before any vision model | PDF structure (embedded image or text), page size and aspect ratio (plates are large or landscape), text density, ink and line density, existing captions ("Fig.", "Plate", "Plan of") |
| Tier | Claude only for tier-1 sites, and only where the source's terms allow third-party processing |

Each run records its funnel: documents found, after relevance, after dedupe, pages
rendered, pages passing triage, sent to each model, and cost. Filter thresholds are part
of the stage's versioned config.

Then, per surviving document:

| Stage | Does | Runs on | Output table |
|---|---|---|---|
| 1 Render | pages to images at source resolution | CPU | `pages` (in `ama-documents`) |
| 2 Detect | find figures and whole-page drawings; crop; keep a full-resolution master and a web derivative | open layout model, GPU job | `figures` |
| 3 OCR | all text on the figure with positions | open OCR model, GPU job | `figure_text` |
| 4 Classify | map type, quality tier, presence of scale, north arrow, grid, levels | rules on stage 3 first, then a model only where rules are unsure | `figure_class` |
| 5 Title block | mine, company, date, author, surveyor, scale, datum, sheet | open model for all; Claude for tier 1 (section 4) | `figure_titleblock` |
| 6 Link | to `ama_id`s, with evidence and confidence | rules and name matching; Claude for tier-1 ambiguity | `figure_sites` |
| 7 Embed | text and image embeddings for search | open models | `figure_embeddings` |
| 8 Georeference | control points, transform, residual, COG | tier A and B only; semi-automatic, human-confirmed | `figure_georef` |
| 9 Vectorise | workings as lines and polygons, levels with RL | tier A only; reviewed | `figure_features` |

Each stage is a component with its own `analysis_id` (SPEC-VERSIONING); a row never
changes in place, a new version sits beside the old.

## 2. Tables

A figure's id extends its document's: `ama://doc/au-qld/qdex/cr12345/p17/fig2`.

| Table | Key | Columns of note |
|---|---|---|
| `figures` | `figure_id` | `document_id`, `page`, `bbox_px`, `scan_dpi`, `width`, `height`, `master_artifact`, `web_artifact`, `licence`, `licence_evidence`, `publishable` |
| `figure_text` | `figure_id, n` | `text`, `bbox_px`, `confidence`, model stamps |
| `figure_class` | `figure_id` | `map_type`, `quality_tier`, `has_scale`, `scale_text`, `has_north`, `has_grid`, `datum_text`, `coords_legible`, `levels_shown`, `feature_flags` (shaft, adit, stope, drive, winze, orebody), `method` (`rule` or model), `confidence` |
| `figure_titleblock` | `figure_id` | `mine_name`, `company`, `date_text`, `year`, `author`, `surveyor`, `sheet`, `scale`, each with the text box it was read from |
| `figure_sites` | `figure_id, ama_id` | `evidence` (`document_metadata`, `title_block`, `ocr_name`, `coordinates`, `manual`), `confidence`, `review_status` |
| `figure_embeddings` | `figure_id` | text and image vectors |
| `figure_georef` | `figure_id` | `gcps` (pixel, world, source of each), `transform`, `crs`, `rmse_m`, `cog_artifact`, `confirmed_by` |
| `figure_features` | `figure_id, feature_id` | geometry in map coordinates, `feature_type` (ontology working type), `level_name`, `rl_m`, `provenance = DOCUMENTED`, `digitised_by` |
| `previews` | `figure_id` | small JPEG image column for the viewer |

`map_type`: `level_plan`, `longitudinal_section`, `cross_section`, `surface_plan`,
`locality_map`, `geological_map`, `assay_plan`, `lease_plan`, `other`, `not_a_map`.

`quality_tier`:

| Tier | Meaning | Qualifies for |
|---|---|---|
| A | legible at full size, drawn to a stated scale, has grid, coordinates or enough identifiable points | georeferencing, vectorising, redrawing, 3D |
| B | legible and scaled, but no usable control | redrawing as a figure; 3D only relative to a known shaft collar |
| C | readable in part, or no scale | search, linking and context only |
| D | unusable | kept as a record that it exists |

Minimum metadata each use needs:

| Use | Needs |
|---|---|
| (a) Redraw | tier A or B; `scale`; master at 300 dpi or better; title block; a licence that allows derivatives |
| (b) 3D | `level_plan` with `level_name` or `rl_m`, or a section with a vertical scale; tier A, or tier B plus a collar position from the registry; `figure_features` reviewed |

## 3. Licence

Many reports are company submissions released under state open-file terms, which are not
the same as an open licence. Per source system, the registry records whether **copies**
and **derivatives** may be redistributed. `publishable` on each figure follows from it:

- allowed: images, derivatives and metadata go to the public `ama-plans`;
- not allowed or unread: images stay in `ama-restricted`; the public dataset gets
  metadata, our own classification and a link back to the publisher's page only;
- redrawn maps and vectorised features are our derivative works and are published only
  where the source terms permit derivatives.

## 4. Models and routing

Cheapest model that meets a measured bar, per stage; escalate only the hard cases.

| Stage | First choice | Escalation | All tiers or tier 1 |
|---|---|---|---|
| Detect, OCR | open models on a Hugging Face GPU job (shortlist in research/huggingface-compute-models.md) | a second open model on low-confidence pages | all tiers |
| Classify | rules over OCR text and geometry | open vision-language model; Claude Haiku for tier 1 where still unsure | all; Claude only tier 1 |
| Title block | open model | Claude Haiku, then Sonnet on disagreement | all; Claude only tier 1 |
| Linking | name, id and location rules | Claude Sonnet for ambiguous tier-1 cases | all; Claude only tier 1 |
| Card narrative | template | Claude Sonnet | tier 1 only |
| Embeddings | open models | none | all tiers |

**Claude API (owner offer; tier 1 only for now).** Secret `ANTHROPIC_API_KEY` on
`drksci/ama`, checked for presence, never printed.

- Through the **Message Batches API** (half price, up to 100,000 requests a batch,
  results within 24 hours) with **prompt caching** of the fixed instructions and schema.
- Model per job by measurement: label a sample by hand, run the candidates, take the
  cheapest that meets the bar; published prices per million tokens today are Haiku 5.5
  $0.10 in and $0.50 out, Sonnet 5.5 $2 and $10, Opus 5.5 $4 and $20, before the batch
  discount. Opus is used only for cases the cheaper two disagree on.
- **Budget before the first run**: count tokens for a sample of real pages with the
  token-counting endpoint (image cost depends on size and is not guessed here), multiply
  out to all tier-1 sites, and put a hard cap in the workflow that stops submission when
  the estimate or the running total passes it. Actual cost is reported after the first batch.
- Every output row carries model id, prompt version and `analysis_id`.
- **Licence**: a document is sent to the API only where its source terms allow
  processing by a third-party service; recorded per source in the registry. Where they
  do not, only open models run in our own jobs. **As surveyed on 2026-12-13 no state's
  terms settle this for open-file company reports**, so until a publisher confirms, the
  Claude pass runs only on departmental publications with a stated open licence.
- Lower tiers get OCR, open embeddings and rules only, until the owner widens it.

## 5. Evaluation

Before any stage runs at scale: 300 pages from the first tier-1 Queensland documents
(the Palmer River goldfield is among them), labelled by hand for "is a map", map type and
tier. Report precision and recall of detection, accuracy of type and tier, and cost and
minutes per 1,000 pages for each candidate. A stage ships when it meets the bar written
in its task; otherwise the report says none is good enough.

## 6. Cards and links

Each figure has a card (provenance, licence, tier, type, the mine cards it links to,
versions) and a flat permalink `/dossier-ama-<slug>-plan-<short id>`, where the short id
is minted from the figure id. Low-confidence links wait in a review list and are not
shown as fact.
