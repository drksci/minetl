# Design

## Context

S1 writes compacted facets to a local `file://` store. S2 makes that store remote, bounded and atomic.
Hub facts used here are in PLAN.md section 10 (H3, H4, H6, H7, U11).

## Goals / Non-Goals

**Goals:**
- One visible switch per run per dataset; nothing partial is ever current.
- Scratch stays under a small cap; content is durable before its local copy is deleted.
- The dataset is browsable and loadable by facet name, with generated cards.

**Non-Goals:**
- Leases and several runners sharing work (later). The publish check that makes them safe is built here.
- `minetl status`, schedules, live change detection (S7).

## Decisions

### Publisher

```python
class Publisher(Protocol):
    async def head(self) -> str: ...
    async def upload(self, path: str, data: Path) -> None: ...   # durable; not visible until a commit names it
    async def commit(self, parent: str, add: Sequence[str], delete: Sequence[str], message: str) -> str: ...
        # raises Stale if parent is not the head

class HubPublisher:     # HfApi.preupload_lfs_files for upload; HfApi.create_commit(parent_commit=parent) for commit
class FilePublisher:    # upload = write under .staged/; commit = rename into place, then replace HEAD file by rename
```

- Any failure of `create_commit` whose cause is not clearly transient is treated as `Stale`: re-read the
  head and re-plan. *The exception type for a moved parent is undocumented; task 1.3 records what the Hub
  returns.*
- Regular (non-LFS) small files such as JSON go in the commit payload itself.

### Commit sequence of a run

1. `head = publisher.head()`; read `current.json` and the edition it names.
2. During fetch: every 64 units, 256 MB or 5 minutes, a **data commit**: new `raw/` and `blobs/` files
   and the snapshot in progress (`is_complete: false`). Add-only; no reader-visible change.
3. After compaction: upload facet files; then one **edition commit**: facet and history files, cards,
   `README.md`, `editions/<edition>.json`, `current.json`. Parent is the head after step 2.
4. Only after the edition commit returns are staging files deleted.

On `Stale` in step 3, nothing is lost: uploaded files are reused by hash on the retry.
The facets dataset has no data commits; it gets one edition commit per run.

### Scratch

`Scratch(cap_bytes)` with `async with scratch.file(size_hint)`; acquisition waits while the cap would be
exceeded. DuckDB compaction gets `temp_directory` inside scratch and a `memory_limit`. Parquet is written
with pyarrow using content-defined chunking so that re-uploads deduplicate (PLAN.md H7).

### Cards and catalogue tables

- Authored keys added to the catalogue models: `title`, `summary`, `caveats` on sources and facets;
  `summary`, `unit`, `values`, `content_type` on properties.
- Validation at load for entries marked published: description present; licence on a source; unit on a
  quantity; names obey NAMING.md section 1.
- The six `catalog_*` tables are built from the loaded catalogue and from measurements of the compacted
  facets, and published as facets with partition `all`.
- Cards are rendered from those tables only. The implementer first reads the existing card code (D156)
  and reports what was reused.
- `README.md` front matter has one `configs:` entry per facet with a `data_files` glob over its current
  part files (history excluded).

## Risks / Trade-offs

- **Data commits add history** during a long backfill. Bounded by the batch rule; squashing yearly.
- **Hub behaviour on concurrent commits** is documented only as "fails"; the test uses the file adapter
  for determinism and one live check with the owner's OK.
