# Storage and source ports: library choice

Checked 2026-12-13 against PyPI JSON, cocoindex.io docs, Context7 (OWSLib) and a local venv. **[U]** = unverified (from memory or not tested). GitHub API was blocked in this session, so maintenance signal = PyPI release cadence only.

## 1. Comparison

| Library | Version / date | Licence | Ops covered | Backends | Integrations |
|---|---|---|---|---|---|
| **fsspec** (+ s3fs, HTTPFileSystem, GithubFileSystem) | 2026.9.0 / 2026-09-18 (s3fs same) | BSD-3 | list, read, write, exists, range (`cat_file(start,end)`) all ran. ETag: **not** in `info()` for file/memory (ran); s3fs gives ETag + `version_aware` [U for behaviour; parameter exists]. | local, memory, S3 (`endpoint_url` present, so R2/MinIO), HTTP read, `github://org:repo@sha/` = repo contents at a ref, **not release assets** | pyarrow `filesystem=fs` ran; DuckDB `con.register_filesystem(fs)` read **and** `COPY TO` ran; rasterio via file objects [U] |
| **obstore** | 0.12.1 / 2026-10-27 | MIT | list, get, put, head, `get_range(s)`, sign. `put`/`head` return `e_tag` and `version` on **every** store incl. Local and Memory (ran) | Local, Memory, S3 (R2 endpoint [U]), GCS, Azure, HTTP (read) | ships `obstore.fsspec.FsspecStore` adapter, so DuckDB/pyarrow reachable via fsspec [U not run]; 5.6 MB wheel, no deps |
| **OpenDAL** python | 0.48.0 / 2026-12-08 | Apache-2.0 | read/write/list/stat/exists/presign; `stat` exposes etag, version, checksum fields | fs, memory, s3 (endpoint kw accepted), http (read-only, no list), **github** (write-capable; repo contents) — all constructed locally | no pyarrow/DuckDB bridge found [U]; 23.5 MB wheel; pre-1.0 |
| **GDAL VSI** (/vsicurl, /vsis3) | GDAL 3.13.4 / 2026-12-11 (PyPI sdist only) | MIT | range reads, list; write on /vsis3 [U] | http, S3 (`AWS_S3_ENDPOINT`) [U] | native for rasterio/pyogrio; no pyarrow/DuckDB role |
| **DuckDB httpfs + secrets** | duckdb 2.0.1 / 2026-11-20 | MIT | read (range), write to S3, glob | `CREATE SECRET (TYPE r2, ACCOUNT_ID …, SCOPE …)` and `TYPE s3 … ENDPOINT/URL_STYLE` both accepted (ran, no network) | SQL-only; also what DuckDB-WASM uses over HTTP |
| **pystac / pystac-client / stac-geoparquet** | 1.16.1 / 0.9.1 / 0.9.0 (Oct–Nov 2026) | Apache-2 / Apache-2 / MIT | catalogue: asset hrefs, checksums (`file:checksum`), versions [U] | static JSON or Parquet anywhere | stac-geoparquet readable by DuckDB(-WASM) [U] |
| **zarr / kerchunk / virtualizarr** | 3.4.2 / 0.2.10 / 2.8.0 | MIT/MIT/Apache | n-d arrays | — | **Not relevant** (tabular Parquet + COG rasters) |
| **CocoIndex connectors** | 1.4.0 / 2026-12-08 (docs pages labelled v1.3.1) | Apache-2 | see below | | |

**CocoIndex v1 connectors (docs overview, verified).** Sources: localfs, amazon_s3 (S3-compatible: MinIO, Tigris; custom `endpoint_url`), azure_blob, google_drive, oci_object_storage, discord, postgres, kafka, iggy. Targets: postgres, doris, sqlite, snowflake, bigquery, lancedb, qdrant, turbopuffer, valkey, zvec, neo4j, falkordb, surrealdb, google_docs, kafka, iggy, localfs. **Only localfs writes files** (`declare_file`, `declare_dir_target`). **amazon_s3 is source-only: no built-in target writes files to S3.** Route is a custom target connector (documented) or a publish step outside the flow.

## 2. Recommendation

**One layering:**

1. **Bytes port = fsspec.** It is the only candidate that pyarrow and DuckDB-python both accept directly (both ran), has `memory://` for tests, and covers local, S3/R2 and HTTP read by URL. Use `fsspec.core.url_to_fs(base_url, **options)`; no adapter classes.
2. **ETag/content hash = ours, not the backend's.** fsspec `info()` has no ETag on local/memory. The port's `etag()` returns sha256 from a sidecar manifest, falling back to backend ETag. This is the one piece of home-made code, about 20 lines.
3. **Catalogue = one `manifest.parquet` per layer** (path, size, sha256, written_at, schema hash). Adopt **stac-geoparquet only for rasters / per-site assets**, where STAC's asset model earns it. No pystac-client server.
4. **CocoIndex**: keep `localfs` source + `localfs.declare_file` target writing to a local staging dir; a `publish` step copies staging to the layer's base URL through the port. Do not write a custom S3 target yet.
5. **Browser**: DuckDB-WASM reads plain HTTPS URLs. The same layer config emits a `public_url` per layer. R2 public bucket and GitHub release assets both serve as HTTP range [U for release assets].
6. **GitHub release assets**: read through `https://` HTTPFileSystem; write with `gh release upload` in CI. No library exposes release assets as a filesystem (fsspec and OpenDAL `github` are repo contents).

**Cut:** OpenDAL (no pyarrow/DuckDB bridge, pre-1.0, overlapping), kerchunk/zarr/xarray, GDAL VSI as a port (leave it inside rasterio only), pystac-client, DuckDB secrets in Python (use fsspec there; keep secrets for ad-hoc SQL).

**Held in reserve:** obstore. Better primitives (uniform e_tag/version, faster), and swappable under the same Protocol via its fsspec adapter. Not first because DuckDB registration goes through fsspec anyway.

**Lock-in and cost:** fsspec — low; pure Python, calendar-versioned, s3fs pulls aiobotocore (pinning pain with boto3). obstore — low; 5.6 MB. OpenDAL — medium. GDAL — high (33–39 MB wheels via pyogrio/rasterio). STAC — data format only, no runtime lock-in.

## 3. Narrow port

```python
class Store(Protocol):
    def list(self, prefix: str) -> Iterator[ObjectInfo]: ...   # uri, size, etag
    def exists(self, uri: str) -> bool: ...
    def read(self, uri: str) -> bytes: ...
    def read_range(self, uri: str, start: int, end: int) -> bytes: ...
    def write(self, uri: str, data: bytes, *, if_absent: bool = False) -> ObjectInfo: ...
    def etag(self, uri: str) -> str: ...                      # "sha256:<hex>"
    def resolve(self, uri: str) -> tuple[AbstractFileSystem, str]: ...  # for pq/duckdb
    def public_url(self, uri: str) -> str | None: ...
```

Logical URI: `ama://<layer>/<source>/<partition>/<file>`; optional `?v=<sha256-prefix>` for a pinned version.

```yaml
# (a) everything in the git checkout
default: {base: "file://${REPO}/data", public: "/data"}
layers: {raw: {}, curated: {}, rasters: {}}
```
```yaml
# (b) rasters moved to R2 — config only
default: {base: "file://${REPO}/data", public: "/data"}
layers:
  raw: {}
  curated: {}
  rasters:
    base: "s3://ama-rasters"
    options: {endpoint_url: "https://${R2_ACCOUNT}.r2.cloudflarestorage.com"}  # creds from env
    public: "https://rasters.example.org"
```

## 4. Contract tests (pytest, parametrised: `memory://`, tmp `file://`; MinIO opt-in by env)

1. write then read returns identical bytes
2. exists false, then true after write
3. list returns exactly the written keys under a prefix, sorted, no directories
4. read_range head/tail = `PAR1`; out-of-bounds raises
5. etag equals sha256 of content; changes on overwrite; stable on rewrite of the same bytes
6. `if_absent=True` raises on existing key
7. missing key raises `FileNotFoundError` for read, range and etag
8. Parquet round-trip via `resolve()` + pyarrow
9. DuckDB `read_parquet` via registered filesystem
10. moving a layer: same `ama://` URI resolves after a config swap (copy memory to file)
11. `public_url` mapping; `?v=` mismatch raises
12. read-only adapter (HTTP): write raises a typed error

## 5. Source providers

```python
class SourceProvider(Protocol):
    def discover(self) -> Iterable[SourceItem]: ...       # id, url, updated, hint
    def fetch(self, item: SourceItem, dest: Store, uri: str) -> ObjectInfo: ...
    def checksum(self, item: SourceItem) -> str | None: ...  # remote etag/last-modified
    def schema_snapshot(self, item: SourceItem) -> dict: ...
```

**Keep thin urllib fetchers.** OWSLib 0.36.0 (BSD-3, 0.2 MB, needs lxml/requests/pyyaml, Python ≥3.12) exposes `startindex`/`maxfeatures` on WFS 2.0 `getfeature` but **does not loop for you** (docs and signature checked); it would replace URL building and capabilities parsing, not the paging loop, so it saves little of 60 lines. Its `ogcapi.features` client likewise returns one page. pyogrio 0.13.0 (MIT, 33 MB GDAL wheel) would replace paging via GDAL's WFS and ESRIJSON drivers [U: auto-paging behaviour], and is justified only if GDAL is already in the image for rasters. Use OWSLib solely for `schema_snapshot` (DescribeFeatureType) if XML parsing becomes painful. pystac-client only if a real STAC API source appears.

## 6. Not verified

- GitHub repo activity, issue counts (API blocked); GDAL docs for VSI and WFS/ESRIJSON paging.
- Any real network backend: S3, R2, MinIO, HTTP range, GitHub release range requests.
- s3fs ETag/versioning behaviour; obstore fsspec adapter with DuckDB; rasterio with fsspec objects.
- stac-geoparquet in DuckDB-WASM; CocoIndex 1.4.0 delta vs the v1.3.1-labelled docs.

**What ran** (`/tmp/claude-0/s/819758459140/scratchpad/ports/test_ports.py`, 5 passed; fsspec 2026.9.0, pyarrow 26.0.1, duckdb 2.0.1, obstore 0.12.1): identical Parquet write/read/list/range code over `file://` and `memory://`; DuckDB read and `COPY TO` through a registered fsspec memory filesystem; obstore Local/Memory put, head, range, list. Note: DuckDB 2.0 relations no longer have `fetchone()`; use `fetchall()`.
