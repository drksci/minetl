# Hugging Face as data home: memo (2026-12-13)

Sources: huggingface.co/docs (huggingface_hub v2.7.0) fetched today, the pricing page, and live anonymous tests. No host blocked. **[V]** = read in current docs, **[T]** = tested live, **[U]** = unverified or my inference.

## 1. Storage

**HfFileSystem (fsspec)**
- `hf://datasets/<ns>/<name>[@<revision>]/<path>`; revision is a branch, tag or commit SHA. [V] Anonymous `info` and `open` with seek on a SHA-pinned Parquet file worked. [T]
- `ls`, `glob`, `find`, `info`, `open`, `cp`, `rm` are supported; append is not. Listings are cached (`refresh=True` to see a new commit). [V]
- **Each file write is its own commit**: closing a file calls `upload_file`; `rm` is one commit of deletes. fsspec transactions are "for buckets only". (Docs plus source on `main`.) [V]
- Tags: `create_tag(repo_id, tag, revision=...)` [V]; not exercised. [U]
- Atomic multi-file commit: `HfApi.create_commit(operations=[CommitOperationAdd | Delete | Copy], parent_commit=...)`; `parent_commit` fails the commit if the branch head moved. [V]
- `upload_folder` is **not guaranteed to be one commit**: with `hf_xet` (default) "folders with many files are automatically split into several commits". Threshold not stated. [V]
- Stable hashes: the commit SHA identifies an edition. Per file, `info()` returns `lfs.sha256` (SHA-256 of the bytes), `xet_hash`, `blob_id`; over HTTP, `X-Linked-ETag` is the sha256 and `X-Repo-Commit` the commit. [T]

**Backend and limits**
- Xet is the backend; Git LFS is legacy. Deduplication is content-defined chunking at about 64 KB. [V]
- Parquet deduplicates well only when written with `use_content_defined_chunking=True` (pyarrow >= 21). [V] Effect on our byte-determinism untested. [U]
- Hard 500 GB per file; < 100k files per repo; 10k entries per folder; about 50-100 files per manual commit; history degrades after "a few thousand commits". No per-repo size cap. [V] Loose tile pyramids break the file-count limits; use PMTiles or COG. [U]
- Storage plans: free public storage is "best-effort", private 100 GB. PRO ($9/month): up to 10 TB public, 1 TB private. Add-on public $12/TB/month, private $18/TB/month. Old versions in history count. [V]
- Rate limits per 5 minutes: anonymous 500 API / 3,000 resolver requests per IP; free user 1,000 / 5,000; PRO 2,500 / 12,000. [V] Commit limits exist but are undocumented. [V]
- A separate egress (bytes) allowance exists; anonymous traffic is metered per IP and may be "throttled or blocked" (`x-hf-warning` header seen from this shared IP). No figures published. [T][U]

**Browser access** (public 80 KB Parquet, `Origin: https://example.org`, `Range: bytes=0-99`) [T]
- `huggingface.co/.../resolve/main/...`: **302**, `accept-ranges: bytes`, `access-control-allow-origin: https://example.org` (echoed), `cache-control: no-store`; exposes `Accept-Ranges, Content-Range, ETag, X-Repo-Commit`.
- Preflight, `HEAD` and suffix ranges also pass on both hosts; a public bucket URL behaves the same.
- Redirect target is a signed URL on `us.aws.cdn.hf.co` (CloudFront): **206**, `content-range: bytes 0-99/80767`, `access-control-allow-origin: *`.
- So DuckDB-WASM on another origin can read public datasets. Every range request is two hops, the first uncacheable and counted against the visitor's resolver quota. Not tested in a real browser. [U]

**DuckDB, viewer, metadata**
- `hf://` reads are native since DuckDB 0.10.3; writes need the `hf` extension on DuckDB >= 2.0. [V] DuckDB 2.0.1 read `hf://datasets/...@main/ax/*.parquet` locally. [T]
- Viewer / Data Studio: automatic for Parquet, shown in full, with search, filter and sort on the first 5 GB. Private datasets need PRO or Team. [V]
- Multiple tables: README YAML `configs:`, one `config_name` per table, `data_files` as paths or globs with optional `split`. [V]
- Gated: automatic or manual approval. [V] Gating or private visibility would end anonymous browser reads. [U]
- DOI: generated from repo settings via DataCite for the current revision; new DOI per version. Condition: the repo is then locked against delete, rename and visibility change, and the owner's full name goes to DataCite. [V]
- Croissant JSON-LD is auto-generated; licence is `license:` in README YAML. [V]

**Storage buckets**
- A repo type: non-versioned, mutable, Xet-backed, public or private; no `@revision`, PRs or dataset card. [V]
- Access: `hf buckets sync/cp`, `hf://buckets/...`, fsspec transactions, an S3-compatible gateway (`https://<namespace>.s3.hf.co`), DuckDB 2.0. Same quotas and pricing as repos. [V]
- Use buckets for working layers; dataset repos for anything cited or tagged.

## 2. Compute

| Product | State today | Fit |
|---|---|---|
| Spaces | Static free. CPU Basic (2 vCPU, 16 GB) has no hourly cost, but **creating a Gradio or Docker Space needs a paid plan**. [V] | Demos |
| ZeroGPU | Free accounts 5 GPU-minutes a day, PRO 40. [V] | Interactive only |
| Inference Providers | Pay-as-you-go at provider rates; no free credits; PRO $2/month. `hf-inference` is mostly CPU models. [V] | Small per-request OCR |
| Inference Endpoints | Dedicated, hourly; CPU from $0.03/hour (pricing page; docs not read). [U] | Poor fit for batch |
| Jobs | `hf jobs uv run --flavor a10g-small script.py`, `hf jobs run <image> <cmd>`, or `run_uv_job` / `wait_for_job`; HTTP API; scheduled jobs. Per-minute billing, 30-minute default timeout, needs a positive credit balance. CPU Basic $0.01/hour, T4 small $0.40, L4 $0.80, A10G small $1.00. Datasets and buckets mount as volumes. [V] | Batch GPU from CI |

- OCR on scanned PDFs: a Jobs GPU run with an open OCR model; model choice not researched. [U]
- Embeddings for about 120k short records: no HF compute needed. `BAAI/bge-small-en-v1.5` (MIT, 33 M parameters) or `sentence-transformers/all-MiniLM-L6-v2` (Apache-2.0, 23 M); licences confirmed from the Hub API. [T] I expect minutes on a CPU GitHub runner; not benchmarked. [U]

## 3. Comparison

| | A: git | B: mirror | C: HF canonical |
|---|---|---|---|
| Repo-size pressure | Grows every scheduled commit; GB rasters do not fit | Unchanged | Removed |
| Diffs and review | PRs, opaque binary diffs | Same as A | No GitHub PR for data; needs a CI diff report |
| CI time | Clone grows | Clone grows plus upload | Small clone; only changed chunks upload |
| Citable editions | Git tags, no DOI | Both | SHA, tag, DOI, Croissant, viewer |
| Browser range reads | Same origin | Either | Cross-origin works; two hops; per-IP quotas |
| Cost | Free | Free | Free best-effort; $9/month for firm limits |
| Licence, visibility | Repo licence | Both | Licence field, gated, private |
| Lock-in | None | Low | Low to moderate: plain Parquet behind our port; URLs and DOIs would move |

**Recommendation: C, keeping the storage port as the only seam.** B leaves the growth in git and creates two sources of truth.

- Edition: one commit on `main` of the dataset repo plus an immutable tag `edition-<id>`. The app pins the commit SHA, never `main`.
- Publish: build the edition in a local staging directory, skip files whose SHA-256 equals the remote `lfs.sha256`, then one `HfApi.create_commit(repo_type="dataset", operations=[adds, deletes], parent_commit=<head read at start>)`, then `create_tag(revision=<returned oid>)`. Not HfFileSystem writes, not `upload_folder`. Pipeline reads can stay on fsspec.
- Stays in GitHub: code, specs, workflows, small fixtures, the dataset card source, and a manifest with the current edition SHA and file hashes.
- Secret: `HF_TOKEN` (GitHub Actions secret), a fine-grained token with write access to that one dataset repo's contents; add Jobs permission only if used. Reads need none.
- HF down during a scheduled sync: the commit is atomic, so the run fails with no partial edition and no tag, and the next run retries. The weakness is that the web app's reads and the pipeline's reads of prior state fail too; keep each edition as a release asset or front reads with the Worker.

## Not verified
- Any write path (commit, tag, DOI, token scopes).
- Egress allowance figures, commit rate limits, the `upload_folder` split threshold.
- DuckDB-WASM in a real browser against HF.
- Whether DOIs require a public repo; Inference Endpoints docs; embedding throughput; OCR model choice; how dependable "best-effort" free storage is.
