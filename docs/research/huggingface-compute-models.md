# Hugging Face: limits, compute and candidate models (read 2026-12-13)

For SPEC-HF.md. Read from Hugging Face documentation and pricing pages and the Hub API
on 2026-12-13 by a research agent; licences and parameter counts are the model-card and
Hub API values. Nothing here was benchmarked. It extends
[huggingface.md](huggingface.md); where the two differ, this one is later.

## Storage and viewer

- Free account or organisation: public storage "best-effort", 100 GB private. PRO: up
  to 10 TB public, 1 TB private. Team: 12 TB base plus 1 TB a seat public, 1 TB a seat
  private. Extra: $12 per TB a month public, $18 private. Old versions kept by history
  count. (The pricing page words PRO differently: "2x public", "10x private".)
- Limits: under 100,000 files a repository, under 10,000 entries a folder, 500 GB a
  file (hard), about 50 to 100 files per commit, history degrades after a few thousand
  commits. No per-repository size cap.
- Deduplication is by chunks of about 64 KB and works for Parquet only when written
  with `use_content_defined_chunking=True` and a page index.
- Viewer: configs via `configs:` (`config_name` required). **On a private dataset the
  viewer needs PRO or a Team or Enterprise organisation.** Parquet is shown as is;
  sort, filter and search cover the first 5 GB; keep row groups under 100 to 300 MB
  uncompressed. Images in Parquet: under 1 MB each, 100-row row groups. Files with a
  `metadata.parquet` that has a `file_name` column are recognised for images and PDFs;
  the metadata file must sit beside or above the files. Geometry or GeoParquet
  rendering: not found.
- Buckets: unversioned, S3-compatible gateway, same prices, no lifecycle rules, and no
  way yet to move data from a bucket to a repository without re-upload.
- Tokens: fine-grained tokens can be organisation-wide or per repository (up to 100);
  permissions `repo.content.read`, `repo.write`. **Trusted Publishers** let GitHub
  Actions push with a one-hour, single-repository token and no stored secret.
- Commit rate limits are undocumented. API quota: 1,000 requests per 5 minutes free,
  2,500 PRO, 3,000 Team.
- A DOI locks delete, rename and visibility; a later revision can get a new DOI.

## Compute prices

| Product | Price and limits | Use here |
|---|---|---|
| Jobs | any account with a positive credit balance; per minute; default timeout 30 minutes. Per hour: CPU basic $0.01, T4 small $0.40, L4 $0.80, A10G small $1.00, L40S $1.80, A100 $2.50 | batch OCR and image embeddings |
| Inference Providers | provider rates, no markup; no free credit on a free account, $2 a month on PRO. Embedding models are served; **none of the OCR models checked has a provider** | spot checks of embeddings only |
| ZeroGPU | Gradio Spaces only; 5 minutes a day free, 40 on PRO | not used |
| Inference Endpoints | smallest GPU (T4) $0.50 an hour, scale to zero after 15 minutes at the least | not used |

## Candidate models

Shortlist first; the rule in SPEC-HF section 4 excludes anything not clearly permissive.

| Job | Shortlist (repository, licence, parameters) | Excluded and why |
|---|---|---|
| OCR and layout of scanned reports | `ibm-granite/granite-docling-258M` (apache-2.0, 258M); `PaddlePaddle/PaddleOCR-VL-1.5` (apache-2.0, 0.96B); `lightonai/LightOnOCR-2-1B` (apache-2.0, 1.0B); `allenai/olmOCR-2-7B-1025` (apache-2.0, 8.3B); `deepseek-ai/DeepSeek-OCR-2` (apache-2.0, 3.4B); `zai-org/GLM-OCR` (mit, 1.3B) | Surya (cc-by-nc-sa), MinerU2.5 (agpl-3.0), Nanonets-OCR2 (no licence declared), chandra-ocr-2 (openrail), HunyuanOCR and OCRia (custom licences) |
| Text embeddings of site records | `nomic-ai/nomic-embed-text-v1.5` (apache-2.0, 137M, 768 dimensions); `BAAI/bge-m3` (mit, 1024); `Qwen/Qwen3-Embedding-0.6B` (apache-2.0, 1024); earlier memo: `BAAI/bge-small-en-v1.5` (mit, 33M) | `jinaai/jina-embeddings-v3` (cc-by-nc); `google/embeddinggemma-300m` (gated, Gemma terms) |
| Page-image retrieval | `vidore/colqwen2-v1.0` (apache-2.0 adapter; base licence not checked); `ibm-granite/granite-embedding-748m-vision-r2` (apache-2.0); `google/siglip2-base-patch16-224` (apache-2.0, 375M) | `jinaai/jina-embeddings-v4` (research licence) |
| Imagery and elevation | `ibm-nasa-geospatial/Prithvi-EO-2.0-300M` (apache-2.0); `ibm-esa-geospatial/TerraMind-1.0-base` (apache-2.0; inputs include Sentinel-2, Sentinel-1 and DEM); `made-with-clay/Clay` (apache-2.0) | DINOv3 satellite models (custom licence, gated); DOFA is cc-by-4.0 (usable with attribution). AlphaEarth weights: not found; a partial embeddings dataset exists (cc-by-4.0, "prototype") |

Handwriting quality, accuracy on historic typed reports, and throughput were not
assessed: task H4 measures two OCR candidates on the same pages before any is adopted.

## Not verified

Commit rate limits; CORS on bucket URLs; whether DuckDB-WASM accepts `hf://` (use the
`resolve` URL); base-model licences of the ColPali-family adapters; anything about
model quality.
