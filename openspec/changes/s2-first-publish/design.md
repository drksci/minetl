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
- `HubPublisher` (`runner/hub.py`) wraps `services.hf.HfRepo`. A commit naming a parent that is no longer the head
  is answered `huggingface_hub.errors.HfHubHTTPError`, status 412 ("The branch was updated since you opened this
  page"), and is `Stale`; every other refusal is raised as it is. Confirmed on a private scratch dataset, since
  deleted, 2026-12-23 (task 1.3): the current parent moved the head, the earlier one changed neither the head nor the
  file list.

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

Memory grows with the number of units, so the requirement is not met. Peak per stage, each in its own process, on the
iMac, 2026-12-23, for 2,000 and 20,000 rows (2 and 20 units) over the ArcGIS fake, with 115 MB of imports in each:

| Stage | 2 units | 20 units | Grows by |
|---|---|---|---|
| land | 164 MB | 193 MB | |
| tables | 159 MB | 199 MB | |
| statements (`base`) | 183 MB | 284 MB | about 5.6 MB a unit of 1,000 rows |
| sites (`derived`) | 189 MB | 454 MB | about 15 MB a unit of 1,000 rows |
| publish facets | 156 MB | 200 MB | |

Statements are built from a whole source's tables at once (`sources/harmonise.py`, through `producers/statement.py`),
and sites from every statement of every source at once (`registry/sites.py`, through `producers/site.py`).

The engine's staging files stay in the work folder after a run: compaction reads them when a step is memoised. They
can be made again, and a run short of disk trims them.

### Cards and catalogue tables

- Facets and properties are authored in `catalog/minetl/rebuild/facets.yaml`: a facet's `title`, `summary`,
  `caveats`; a property, defined once by column name, `summary`, `unit`, `values`, `content_type`. A site attribute of
  the ontology takes its summary (its label) and unit from `catalog/ontology/attributes.yaml`.
- A source entry may say `summary` and `caveats`; none does yet.
- The load fails, and nothing is published, when a facet or property lacks a summary, a quantity (a name ending `_m`
  or `_usd`) lacks a unit, a name breaks NAMING.md section 1, a published column has no definition, or a source's
  string is not a string. A source with no licence is not refused: its card says not stated (D177).
- A catalogue without `facets.yaml` is published with no authored text: the partial catalogues of the cycle tests
  have none.
- The six `catalog_*` tables (`runner/catalog_tables.py`) hold that and, in `catalog_stat`, counts measured from the
  facet files; they are facets with partition `all`. A published source is one whose statements are in the commit.
- Cards (`runner/facet_card.py`) are rendered from those tables only: `README.md`, one a source, one a facet.
  `README.md` front matter has one `configs:` entry per facet with a `data_files` glob over its part files.

The card code of the frozen pipeline (`minetl.cards`, D156) is built on edition manifests; the rebuild reuses none
of it.

## Risks / Trade-offs

- **Commits add history** during a long backfill. A commit a source or a collection slice; squashing yearly.
- **Hub behaviour on concurrent commits** is documented only as "fails"; the test uses the file adapter
  for determinism and one live check with the owner's OK.
