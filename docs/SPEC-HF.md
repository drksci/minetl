# Hugging Face dataset architecture

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) sections 6 to 9 and 15 propose to replace sections 1, 2
> (partition folders and config paths), 4 (the orchestrator), 5 (one commit per repository), 6 (migration) and
> 7 (the gate, extended by owner overrides) of this document. Sections 3, 8 and 9 stand.

Status: designed, not built. Builds on SPEC.md section 8.1 and DECISIONS D33 (Hugging
Face becomes the canonical data store) and replaces the single-repository picture there
with the topology below (DECISIONS D40 to D43). Facts about the Hub are from
[research/huggingface.md](research/huggingface.md) and
[research/huggingface-compute-models.md](research/huggingface-compute-models.md), each
marked there as read, tested or unverified. The only write made so far is the private
slice of section 9.

## 1. Repositories

> **Proposed (2026-12-21, D153, not built):** the pipeline's data product is **minetl**, with its own estate:
> `drksci/minetl`, `drksci/minetl-sources`, the bucket `drksci/minetl`, the private bucket `drksci/minetl-ops`.
> `drksci/ama-slice-test` and `drksci/ama-evidence` are deprecated and kept. The `drksci/ama` plan below is
> deferred until integration with AMA is designed.

> **Proposed framing (2026-12-21, D149, not built):** the estate holds two kinds of thing. **Raw**:
> what upstream published, byte for byte and immutable (originals in the public bucket by SHA-256; the
> per-source `source` layer). **Materialised**: everything expressed through our ontology (harmonised
> tables, the registry, enrichment streams, derived and modelling products, inferred values), carrying
> terms, provenance and confidence, reproducible from the raw kind plus a pinned catalogue and ontology
> version, and never edited by hand, only rebuilt. The table mapping every repository and bucket prefix
> to one kind is [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 6.0.

> **Proposed successor (2026-12-21, not built):** the names below are replaced by one naming rule
> ([SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 6.1, D113): `ama-rasters` becomes `minetl-imagery`,
> `ama-work` becomes `minetl-ops`, the evidence bucket becomes the public bucket `drksci/minetl` (prefix
> `originals/`), and `ama-restricted` is not created.


All under the Hugging Face **user account `drksci`** (owner decision, D52; no
organisation). Everything is created **private** and a
repository is made public only when every source in it passes the licence gate
(section 7) and the owner says so.

| Repository | Kind | Holds | Changes | Target visibility |
|---|---|---|---|---|
| `drksci/ama` | dataset | The registry: gold sites, members, features, tenements, sources, ontology, cards | each sync | public |
| `drksci/ama-sources` | dataset | Silver and bronze per source, manifests | each sync | public |
| `drksci/ama-derived` | dataset | Model and analysis outputs keyed to sites: terrain metrics, interest, prospectivity, 3D summaries, embeddings | when an analysis version or an edition changes | public |
| `drksci/ama-documents` | dataset | Reports and plans: files, page text from OCR, links to sites, page embeddings | as documents are harvested | public |
| `drksci/ama-plans` | dataset | Maps, plans and sections extracted from documents: figures, OCR, type and quality tier, links to sites, georeferencing, vectorised workings (SPEC-MAPS-DATASET.md) | as documents are processed | public where source terms allow; otherwise metadata only |
| `drksci/ama-rasters` | dataset | Cited raster and point-cloud products: per-site COG clips, overlays, COPC subsets, hillshades, and the dated imagery chips and aerial frames of SPEC-IMAGERY.md | when terrain analysis runs | public |
| `drksci/ama-publications` | dataset | Map sheets, guidebooks, card images: PDF, PNG, EPUB with an index | per publication edition | public |
| `drksci/ama-restricted` | dataset | The same layouts for anything that must not be redistributed or whose licence is unconfirmed | as above | **private, always** |
| `drksci/ama-work` | storage bucket | Unversioned working files: raw fetch cache, staging, rebuildable tile packs (PMTiles) | constantly | private |

A Hub **collection** `drksci/ama` lists the public ones. No model repository and no
Space exist until there is something to put in them: a fine-tuned footprint model
(task F1) would get `drksci/ama-footprints`; a Space is not needed because the explorer
is the Worker.

Why this split, by the four tests asked for:

- **Licence.** A dataset repository has one visibility. Anything not redistributable is
  routed to `ama-restricted` by the gate, per source and per document, so the public
  repositories never need a mixed state. Today that means South Australia (licence
  inferred, D5) until the publisher confirms.
- **Cadence.** Registry and sources change every sync; derived outputs change when a
  component's version changes; documents and rasters accrete; publications are
  editions. Separate histories keep each repository well under the point where history
  degrades (a few thousand commits) and let an analysis be re-run without a data edition.
- **Size.** Megabytes for the registry, tens of megabytes for sources, gigabytes for
  documents and rasters. Someone who wants the registry never clones scans.
- **Audience.** Most readers want `ama` only. Researchers checking a mapping want
  `ama-sources`. Model builders want `ama-derived` and `ama-documents`.

Not chosen: one repository with everything (one visibility, one history, viewer cluttered
with dozens of configs); one repository per source (seven and growing, with identical
schema for silver, and gold would still need its own).

## 2. Tables

> **Proposed successor (2026-12-21, not built):** the `key=value` partition folders below are not used. DuckDB 2.0.1 reads a folder key as a
> column that overwrites the same-named column in the file; layout and config paths are in
> [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 6.2 (D95). The table and key definitions stand, with
> `silver` and `bronze` renamed `harmonised` and `source` (D91).

Every table is a **config** in its repository's README YAML (`configs:` with
`data_files` globs), so the viewer shows one tab per table and
`load_dataset("drksci/ama", "sites")` works. Splits are not used for train/test; every
config has the single split `train`, because these are reference tables.

Partition folders are plain (`country=AU/admin1=AU-QLD/part-0.parquet`), so DuckDB and
`datasets` both read the keys with hive partitioning.

### `drksci/ama`

| Config | Path | Key | Notes |
|---|---|---|---|
| `sites` | `sites/country=*/admin1=*/*.parquet` | `ama_id` | `schema.GOLD_SITES`; `admin1=_` where unknown |
| `site_members` | `site_members/*.parquet` | `ama_id, site_uid` | which source rows make each site, and by which rule |
| `features` | `features/country=*/admin1=*/*.parquet` | `feature_uid` | workings and hazards; `ama_id` nullable |
| `tenements` | `tenements/country=*/*.parquet` | `tenement_uid` | GeoParquet, WKB geometry |
| `resources` | `resources/resources.parquet` | resource id | the live-resource registry of SPEC-RESOURCES |
| `sources` | `sources/sources.parquet` | `source_id` | the licence bibliography as a table (publisher, licence, evidence, attribution, checked date) |
| `ontology` | `ontology/terms.parquet` | `vocabulary, term` | the universe of discourse, flattened |
| `cards` | `cards/kind=*/*.parquet` | `card_id` | one row per card with its JSON body, per SPEC-CARDS |
| `points` | `points/*.json` | | the map's first-paint files; not a viewer table |

### `drksci/ama-sources`

| Config | Path | Key |
|---|---|---|
| `silver` | `silver/source=*/bucket-*.parquet` | `site_uid` (= `source_id:native_id`) |
| `bronze_<source_id>` | `bronze/source=<source_id>/bucket-*.parquet` | `native_id` |
| `manifests` | `manifests/manifests.parquet` | `source_id, fetched_at` |

Bronze is one config per source because each source has its own columns; one config
would give the viewer a table that is mostly nulls.

### `drksci/ama-derived`

Every row carries `analysis_id` and `inputs_id` (SPEC-VERSIONING), and every model
output also `model_id`, `model_revision` (the Hub commit hash of the model),
`model_licence` and `prompt_or_config_hash`. Path:
`<table>/analysis=<component>-<semver>/…parquet`, so two versions sit side by side and
an old one is deleted by removing a folder.

| Config | Key | Content |
|---|---|---|
| `site_terrain` | `ama_id` | slope, relief, drainage and similar metrics (SPEC-ANALYSIS) |
| `site_interest` | `ama_id` | tier, score, components, confidence (SPEC-INTEREST) |
| `site_prospectivity` | `ama_id, commodity` | score and evidence (SPEC-PROSPECTING) |
| `site_model3d` | `ama_id` | summary of the wireframe model and where its file is |
| `site_text_embeddings` | `ama_id` | fixed-size float32 list of a site's descriptive text |
| `site_image_embeddings` | `ama_id, artifact_id` | embedding of an imagery chip, open imagery only |
| `footprints` | `ama_id, footprint_id` | inferred disturbance polygons, always `provenance = INFERRED` |

### `drksci/ama-documents`

| Config | Key | Content |
|---|---|---|
| `documents` | `document_id` | title, publisher, year, licence, source URL, sha256, bytes, page count, `file_path` |
| `document_sites` | `document_id, ama_id` | relation, how it was linked (source reference, name match), confidence |
| `pages` | `document_id, page` | OCR or born-digital text, layout JSON, stamps as in `ama-derived` |
| `page_embeddings` | `document_id, page` | text and page-image embeddings |
| `page_previews` | `document_id, page` | a small JPEG per page as an image column, for the viewer |

Files: `files/<aa>/<sha256>.pdf`, where `<aa>` is the first two characters of the hash, which keeps every folder under 10,000 entries. The
`documents` table carries a `file_name` column and sits above `files/`, which is the
convention the Hub recognises for PDF and image files.

### `drksci/ama-rasters` and `drksci/ama-publications`

File-based with an index table each (`artifacts`, key `artifact_id`): kind, format,
`ama_id` or sheet id, bounds, CRS, resolution, sha256, bytes, licence, sources used,
`analysis_id`, `file_path`. Publications also carry a `previews` config with a PNG image
column so sheets can be browsed in the viewer.

### Keys

| Key | Form | Minted by |
|---|---|---|
| `ama_id` | `AMA-` + 10 base32 characters | gold (SPEC section 7); stable across syncs |
| `site_uid` | `<source_id>:<native_id>` | silver |
| `source_id` | `au_qld_minocc` | catalogue |
| `document_id` | the logical id of SPEC-IDS, e.g. `ama://doc/au-qld/qdex/cr12345`; pages and figures extend it | harvest, from the issuer's own id |
| `artifact_id` | `ama://artifact/sha256/<hex>` of the file bytes | whichever job writes the file |
| `card_id` | as SPEC-CARDS | cards |
| `analysis_id`, `inputs_id` | as SPEC-VERSIONING | each component |
| `edition` | as SPEC-VERSIONING | publish |

Every cross-repository reference is one of these keys, never a path. Provenance for a
row is reachable in two joins: row → `site_members` → `silver` → `sources`; for a model
output, row → `analysis_id` → the run record → `inputs_id`.

## 3. Large binaries

**Rule.** A binary goes in a Parquet column only when it is small and exists to be
looked at in the viewer (page previews, sheet previews, card images: under about 200 KB
each, written in 100-row row groups as the Hub recommends for images). Everything else is a file with a row in an index table.

| Kind | Format | Where | Why |
|---|---|---|---|
| Scanned reports | original PDF | `ama-documents/files/` | keep the source bytes; hashable; citable |
| Rasters | Cloud-Optimised GeoTIFF | `ama-rasters/cog/` | range-readable; one file per product, not tile pyramids |
| Point clouds | COPC | `ama-rasters/copc/` | range-readable subsets, only where licence allows |
| Vector tiles for the app | PMTiles | bucket `ama-work`, served by the Worker or R2 | rebuildable, one file, no need for history |
| Map sheets, books | PDF, PNG, EPUB | `ama-publications/` | editions are cited |

Loose tile pyramids are never stored: they break the limits of 10,000 entries a folder
and 100,000 files a repository.

**Xet.** The Hub stores files in content-defined chunks, so a Parquet file whose rows
mostly did not change uploads only the changed chunks, but only if it is written with
content-defined chunking. Whether turning that on in `transform.to_parquet` keeps our
byte-for-byte reproducibility is **untested** and is the first thing task H1 measures;
if it does not, determinism wins and uploads are simply whole files (the registry is
tens of megabytes).

**What stays off Hugging Face.** The explorer's serving copy (Worker assets, later R2):
the app never reads the Hub at run time (D33). Raw fetch responses beyond the working
bucket. Anything from Mapbox, which may not be stored at all (D39).

**How `ama://` resolves.** `catalog/storage.yaml` maps each layer to a base; the code
never names a host.

```yaml
layers:
  gold:         hf://datasets/drksci/ama@{edition}/
  silver:       hf://datasets/drksci/ama-sources@{edition}/silver/
  bronze:       hf://datasets/drksci/ama-sources@{edition}/bronze/
  derived:      hf://datasets/drksci/ama-derived@{edition}/
  documents:    hf://datasets/drksci/ama-documents@{edition}/
  rasters:      hf://datasets/drksci/ama-rasters@{edition}/
  publications: hf://datasets/drksci/ama-publications@{edition}/
  work:         hf://buckets/drksci/ama-work/
restricted:     hf://datasets/drksci/ama-restricted@{edition}/{layer}/
```

Reads go through fsspec (`HfFileSystem`) or DuckDB's native `hf://` reader, pinned to a
commit, never to `main`. Writes never go through fsspec, because each file write there
is its own commit: a publish stages locally and makes **one** `create_commit` per
repository against the parent commit it read at the start (section 5). A row whose
source is restricted resolves to the `restricted` base; a reader without access gets a
clear "restricted source" error, not a missing-file error.

## 4. Models and compute

> **Proposed successor (2026-12-21, not built):** "The orchestrator stays GitHub Actions" no longer holds: ingestion and enrichment run as
> Hugging Face Jobs ([SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 8; D92). The model rules 1 to 6 stand.

The orchestrator stays GitHub Actions. Hugging Face runs a model only when a job needs
a GPU; the Action submits the job, waits, and publishes the result table.

| Work | Where it runs | Why |
|---|---|---|
| Text embeddings of about 120,000 short site records | the Actions runner, on CPU | small model, minutes; no account or credit needed |
| OCR and layout of scanned reports | Hugging Face **Jobs** on a GPU, submitted from Actions, reading and writing the dataset repositories as volumes | batch, billed per minute, no idle cost |
| Page-image and imagery-chip embeddings | Jobs on a GPU | batch |
| Footprint proposals (F1, experimental) | Jobs on a GPU | batch; isolated from the core pipeline (D34) |
| One-off checks of a few pages | Inference Providers | per request; never for bulk |

Not used: ZeroGPU and Spaces (interactive, minutes a day), Inference Endpoints (hourly,
idle cost).

Model choices, licences and prices are in
[research/huggingface-compute-models.md](research/huggingface-compute-models.md) and
are recorded there, not here, because they date quickly. The rules that do not date:

1. Only models whose licence allows our use and whose licence is recorded on every
   output row. A model with a non-commercial or research-only licence is not used for
   anything published.
2. A model is pinned by repository id **and commit hash**; the hash is in every row.
3. Each model job is a component in the sense of SPEC-VERSIONING: its `analysis_id`
   covers the code, the config, the model hash and the prompt. Changing any of them is
   a version bump, and the old outputs stay until the new ones are accepted.
4. Model outputs are evidence with provenance `INFERRED` (or `MEASURED` for OCR text
   with a confidence), never silently merged into the registry. A human pin can
   promote one.
5. Inputs to a model are open data only. No Mapbox content (D39), no restricted source
   unless the output also goes to `ama-restricted`.
6. Every job writes a run record: hardware, minutes, cost, rows in and out. A budget
   per job is set in the workflow and the job is cancelled past it.

## 5. Editions and releases

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 7: two commits on the registry per edition, a
> `current.json` pointer, rollback and retention (D98). Cards: its section 6.3.

- An **edition** is one id (SPEC-VERSIONING) and, in each repository it touches, one
  commit and one immutable tag `edition-<id>`.
- Publishing has no cross-repository transaction, so the commit point is a manifest:
  `editions/<id>.json` in `drksci/ama`, written **last**, listing every repository's
  commit hash, each table's row count and file hashes, the pipeline version and every
  `analysis_id`. An edition without a manifest does not exist; a reader resolves
  `{edition}` through the manifest to commit hashes. A copy of the manifest is committed
  to GitHub under `data/editions/`, which is how CI and the site build pin data.
- Each repository's README is a **dataset card generated from our card schema**
  (SPEC-CARDS): YAML with `license`, `configs`, tags, size; then per-source attribution,
  licence and evidence from `sources`, the changelog, known gaps and the safety notice.
  A public repository with several source licences declares `license: other` and lists
  each one; it never claims a single licence it does not have.
- `CHANGELOG.md` in each repository is generated from the diff between manifests: rows
  added, removed and changed per table and per source.
- A DOI is minted only for a public edition the owner chooses to cite, because minting
  locks the repository against deletion, renaming and visibility change.

## 6. Migration

> **Proposed successor (2026-12-21, not built):** [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 15; there is no mirror period (D94).

GitHub keeps code, specs, workflows, the catalogue, pins, small fixtures and the
edition manifests. Order, each step reversible:

| Step | What | Rollback |
|---|---|---|
| 0 | Token made a secret (section 7); namespace chosen; repositories created private | delete the empty repositories |
| 1 | **Slice.** Publish the Palmer River fixture to a private test dataset and read it back with DuckDB and `datasets` | delete the test dataset |
| 2 | **Mirror** registry and sources after each clean sync (task H1). Git stays the source of truth | stop the step |
| 3 | Derived, documents, rasters and publications are **born on the Hub**: they never enter git | nothing to undo in git |
| 4 | **Switch** (task H2): `catalog/storage.yaml` defaults to the Hub; syncs publish editions instead of committing data; `data/` in git shrinks to fixtures; CI and the site build read a pinned edition | set the default back to local; the last git copy of `data/` is one revert away |
| 5 | Make repositories public one at a time, after the licence gate passes for each | set to private (not possible after a DOI) |

Step 4 happens only after the mirror has run cleanly for several syncs and the owner
agrees. History in git is not rewritten.

## 7. Security and the licence gate

> **Proposed successor (2026-12-21, not built):** the gate gains recorded owner overrides and a rule for the registry
> ([SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 9; D93, D99). The token guidance stands.

**Viewer on private repositories needs a paid plan** (PRO, or a Team organisation).
Without one, the viewer test of section 8 can only run on a public repository.

**Token.** The owner created `HUGGINGFACE_TOKEN` as an Actions **variable**. A variable
is stored and shown in plain text to anyone who can read the repository settings and
can appear in logs, so that token must be treated as exposed:

1. **Revoke it** on Hugging Face, not just move it.
2. Create a new **fine-grained** token limited to the chosen organisation's
   repositories (write to repository contents; Jobs permission only when task H4
   needs it).
3. Store it as the Actions **secret** `HUGGINGFACE_TOKEN` and delete the variable.

The owner reports this was done on 2026-12-13 (the slice run saw a fine-grained token
as a secret; whether the first token was revoked cannot be seen from here). A better
end state is Hugging Face **Trusted Publishers**: GitHub Actions gets a one-hour token
for one repository through OIDC and no long-lived secret is stored (task H3 evaluates
it). Workflows pass the secret to steps as the environment variable
`HF_TOKEN` (the name the client library reads) and never print it. Pull requests from
forks get no token; publish steps run only on `main` and on manual dispatch.

**Licence gate.** One function decides where a row or file may go:
`destination(source) = public` only if the catalogue entry has `redistribute: true`
**and** `licence_evidence: confirmed`; otherwise `restricted`. Documents carry their own
licence fields and pass through the same function. The publisher refuses to write
anything else to a public repository, and a test proves it by trying.

## 8. Acceptance tests

| Test | Proves |
|---|---|
| Publish to a scratch private dataset, then read every table back by `hf://…@<commit>` with DuckDB and with `datasets.load_dataset`; row counts and SHA-256 of each file equal the local build | round trip |
| The Hub's viewer API reports every config as valid | the viewer renders |
| A source marked not redistributable, and one with inferred evidence, are both refused by a publish to a public repository and land in `ama-restricted` | the gate |
| Publishing the same build twice makes no second commit | idempotence |
| A publish started from a stale parent commit fails without writing | no lost update |
| A model-output table without `model_id`, `model_revision`, `model_licence` and `analysis_id` fails the checks | stamping |
| An edition manifest resolves to commits that exist, in every repository it names | an edition can be rebuilt |

Tasks are H0 to H5 in DELEGATION.md.

## 9. What was run (2026-12-13)

`src/ama/publish_slice.py`, run by `.github/workflows/hf-slice.yml` with the secret:

- The token is set, is fine-grained, and belongs to a **user** account named `drksci`,
  not an organisation.
- Created the private dataset `drksci/ama-slice-test` and published the Palmer River
  fixture in one commit with a tag: 537 gold sites, 537 member rows, 537 silver rows
  from two sources (Queensland and the national layer, both confirmed licences).
- Read back pinned to the commit: row counts through DuckDB `hf://` equal the local
  build for every table, and every file's SHA-256 equals the local bytes.
- Not yet shown: the viewer (private repository, plan unknown), `datasets.load_dataset`,
  content-defined chunking, and anything at full size.
- A second run of the same build made **no new commit** (0 of 5 files changed, same
  commit hash). A commit attempted against an old parent was refused by the Hub with
  HTTP 412, the branch head did not move and the probe file was not written.
