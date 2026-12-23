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

Restated at the review of sprint 1 (`docs/minetl/rebuild/SPRINTS.md`, rulings 1 and 2). Fetching does not wait at the
cap: the local store is the buffer and a body stays in scratch until its snapshot is committed, so waiting would
never end.

- **Scratch.** It holds at most the bodies of the snapshot being fetched, to a cap (2 GB a source, `StoreRaw`). Past
  it the source fails as `resource` (`ScratchFullError`) and publishes nothing; `status` names the cap and the way
  out, which is to make the source a collection (an entry's `limits.max_scratch_bytes` caps one body, not the total, and never lets a download pass the source's cap). A collection commits a delta every 256 MB.
- **The work folder** holds only what a run can make again: engine state with its staged outputs, the scratch of a
  fetch in progress, the pages of a listing cut by the time cap. The run history and the lock are in the store (S7
  design section 1), so the folder can be deleted at any time.
- **Memory.** No stage's memory is to grow with the number of sources. Fetching does, with the hosts asked
  at once and slowly after that (task 2.2). Decoding and statements hold one source at a
  time. `site` holds every statement: 4.20 GB at 2,484,972 statements on the real store, about 1.7 GB a million. A
  build whose statements, at that rate, would pass half the machine's memory is refused as `resource` before it
  starts; the last good facets stay and `status` says so. On the 16 GB iMac that is about 4.5 million statements.
  The join is the frozen pipeline's (`registry/sites.py`) and is made to work in blocks after the cutover. A
  producer declared from sprint 2 on reads by part and by column.

Peak per stage, each in its own process, on the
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
- A catalogue without `facets.yaml` that has a facet to publish does not load, like one that lacks a summary. The
  partial catalogues of the tests copy the file (sprint 1 review, ruling 2; task 6.1).
- The `run` facet (NAMING.md section 7) is a declared producer over the run history (`runner/derived/history.py`),
  partition `all`, the last of the registry. Its step is keyed by the published content of every other declared facet,
  not by the history, so its rows go out with a commit that something else caused; alone it never makes one. Its cost
  is `cpu`, so with the engine's state lost the published file is reused. It reads the history through
  `derived.Reader.history`, the one thing read that is not published.
- A source card shows from it, dated by the newest row: last checked, last successful update, state, the latest error
  in plain words, the success rate over the 30 days to that date. A later failure shows in `status`, not on the card,
  until something else changes. The figures are `catalog_stat` rows of subject `fetch` (the `value` column). Thinning
  old rows waits until there are 90 days of them.
- A published row's `message` is our own words for its error class or for a hold; the watermark and the failed file
  ids are left out; the record's `status` is the column `outcome`, since a site has a `status` of its own, and
  `token_count` is `model_token_count`, since a chunk has one. The record's `run` is the column `run_id` and
  `started_at` and `ended_at` are UTC timestamps, as NAMING.md section 1 words an id and a time (review of sprint 2,
  finding 4). A row of the source `site` is the facets stage, not a source; the card says so.
- A facet whose partition is not a source counts its rows in `catalog_stat` by the source they name (`sources`,
  `source_id` or `source`), and by licence; its card lists the licences when the rows name no source.
- A card gives the citation of its dataset or source: the `urn:minetl:…` id with `@<commit>`, and where the commit is
  read. A card cannot name the commit it is part of. The resolver URL is added when there is a resolver.
- The six `catalog_*` tables (`runner/catalog_tables.py`) hold that and, in `catalog_stat`, counts measured from the
  facet files; they are facets with partition `all`. A published source is one whose statements are in the commit.
- Cards (`runner/facet_card.py`) are rendered from those tables only: `README.md`, one a source, one a facet.
  `README.md` front matter has one `configs:` entry per facet with a `data_files` glob over its part files.

The card code of the frozen pipeline (`minetl.cards`, D156) is built on edition manifests; the rebuild reuses none
of it.

### `docs.json`

The owner asked for documentation that writes itself and is read by the site (`drksci.com/dossier/minetl`). The
review of sprint 1 ruled a JSON copy out because nothing read it; the review of sprint 2 reversed that (ruling 9).
It is one more rendering of the tables the cards are rendered from, in the same commit, so it cannot say something
else than they do.

- **Where.** `docs.json` in the root of `drksci/minetl-facets`, beside `manifest.json`. Its address is the endpoint:
  `https://huggingface.co/datasets/drksci/minetl-facets/resolve/main/docs.json`. No server and no command.
- **Who writes it.** `publish_facets`, through `runner/docs_json.py`, as it writes the cards: from the `catalog_*`
  tables of the commit, the producers' specs and the registry, the runner's Typer app and the enumerations of
  `minetl.contracts`. `docs_json` imports the app inside the function that reads it, since `__main__` imports the
  cycle. It is validated against `contracts/schemas/docs.json`, published as `schemas/docs.json`, before the commit.
- **What it must not hold.** A time, a commit, the code's version, a path of this machine or any text written for
  it. Then its bytes change only when something it describes does, and alone it makes a commit only when the code's
  own words (a command's help) changed.
- **Shape.** One object. Every member is a list of objects sorted by `name` or `id`, each with a `summary`, so a page
  is drawn by walking it with no knowledge of minetl:

```json
{
  "datasets": [{"id": "drksci/minetl-facets", "url": "https://huggingface.co/datasets/drksci/minetl-facets",
                "summary": "…", "manifest": "manifest.json"}],
  "facets": [{"name": "site_document", "title": "…", "summary": "…", "caveats": "…",
              "producer": "resolve_mentions", "producer_version": 1, "origin": "derived",
              "partitioned_by": "all", "identity": ["id"], "row_count": 105207,
              "path": "facets/site_document", "card": "cards/facets/site_document.md",
              "properties": [{"name": "confidence", "type": "double", "summary": "…", "unit": null,
                              "values": null, "content_type": null, "filled_count": 103854}]}],
  "producers": [{"id": "resolve_mentions", "version": 1, "cost": "cpu", "summary": "…",
                 "reads": ["statement", "site"], "writes": ["site_document"]}],
  "sources": [{"id": "au_qld_minocc", "title": "…", "publisher": "…", "summary": "…", "kind": "arcgis",
               "url": "…", "cadence": "weekly", "licence": "CC-BY-4.0", "licence_url": "…", "attribution": "…",
               "card": "cards/sources/au_qld_minocc.md", "row_counts": {"statement": 1, "site": 1}}],
  "commands": [{"name": "run", "summary": "…", "options": [{"name": "--offline", "summary": "…"}]}],
  "enums": [{"name": "origin", "summary": "…", "values": ["source", "derived", "inferred"]}],
  "records": [{"name": "manifest", "summary": "…", "schema": "schemas/manifest.json"}]
}
```

- A facet's and a property's words are `catalog_facet`'s and `catalog_property`'s; counts are `catalog_stat`'s; a
  source is a row of `catalog_source` with its licence as its card gives it. The `catalog_*` tables are facets and
  are listed as such; `catalog_mapping` is not copied in, it is named. A producer's `summary` is the first line of
  its module's docstring, a command's the first line of its help, an enumeration's and a record's the first line of
  the class's docstring: where one is missing the load fails, as it does for a facet without a summary.
- The page is in another repository, frozen until the cutover. It needs this file and nothing else.

## Risks / Trade-offs

- **Commits add history** during a long backfill. A commit a source or a collection slice; squashing yearly.
- **Hub behaviour on concurrent commits** is documented only as "fails"; the test uses the file adapter
  for determinism and one live check with the owner's OK.
