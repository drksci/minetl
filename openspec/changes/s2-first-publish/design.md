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
- Where large files live (a bucket or the dataset): S6 decides it with the PDFs.
- Leases and several runners sharing work (later). The publish check that makes them safe is built here.
- `minetl status`, schedules, live change detection (S7).

## Decisions

### Publisher

As built (`store/ports.py`), and as S7's design section 3 describes it:

```python
class Publisher(Protocol):          # reads are of the commit last returned by head or commit
    repo_id: str
    def ensure(self) -> None: ...
    def head(self) -> str | None: ...
    def tree(self) -> Mapping[str, RemoteFile]: ...
    def read(self, path: str) -> bytes: ...
    def open(self, path: str) -> BinaryIO: ...
    def fetch(self, path: str, folder: Path) -> Path: ...
    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str: ...
        # all or nothing; raises Stale if parent is not the head
```

- There is no separate `upload`: `huggingface_hub.create_commit(parent_commit=…)` uploads the files the commit
  names, LFS ones included, and `FilePublisher` stores them by hash before it replaces `HEAD`.
- `HubPublisher` (`runner/hub.py`) wraps `services.hf.HfRepo`. A refused commit other than 401 or 403 is `Stale`.
  *The exception the Hub raises for a moved parent is unconfirmed; task 1.3 records it.*

### Commit sequence of a run

The local store is the buffer (S7 design section 1), so there are no commits of a snapshot in progress:

1. A source is fetched into the store, decoded, then published to the source dataset: raw files, then tables, then
   snapshots, in commits of fewer than 100 files (`runner/publish.py`). A collection is published a slice at a time.
2. The facets are built from the store and published in one commit with `manifest.json` and the cards
   (`runner/publish_facets.py`). A dataset that moved meanwhile is read again and re-planned once.
3. Nothing durable is kept beside the datasets and the store, so the next run repairs a killed one. A listing cut
   short resumes from the pages kept in the work folder.

### Scratch

Not built as designed. `StoreRaw` has a hard cap per source (2 GB) and raises `ScratchFullError` past it; fetching
does not wait, and a body stays in scratch until its snapshot is committed. A whole listing larger than the cap
therefore fails. Waiting would deadlock unless a snapshot in progress can be committed, so backpressure needs that
first. Collections commit a delta every 256 MB.

Memory grows with the number of units, so the requirement is not met: a run over the ArcGIS fake peaked at 216 MB
with 2,000 rows (2 units) and 521 MB with 20,000 rows (20 units) on the iMac, 2026-12-23. Decode, statements and
sites each hold a whole source.

The engine's staging files stay in the work folder after a run: compaction reads them when a step is memoised. They
can be made again, and a run short of disk trims them.

### Cards and catalogue tables

As specified above, not yet on this branch:

- Authored keys added to the catalogue models: `title`, `summary`, `caveats` on sources and facets; `summary`,
  `unit`, `values`, `content_type` on properties; validated at load for published entries. Facets are declared in
  code, so this needs new catalogue files.
- The six `catalog_*` tables are built from the loaded catalogue and from measurements of the compacted facets, and
  published as facets with partition `all`. Cards are rendered from those tables only.
- `README.md` front matter has one `configs:` entry per facet with a `data_files` glob over its part files.

The card code of the frozen pipeline (`minetl.cards`, D156) is built on edition manifests; the rebuild reuses none
of it. `runner/card.py` (source dataset) and `runner/facet_card.py` (facets dataset) are what is extended.

## Risks / Trade-offs

- **Commits add history** during a long backfill. A commit a source or a collection slice; squashing yearly.
- **Hub behaviour on concurrent commits** is documented only as "fails"; the test uses the file adapter
  for determinism and one live check with the owner's OK.
