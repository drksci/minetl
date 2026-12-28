# minetl rebuild: source to facets on CocoIndex v1

**Status:** plan, 2026-12-23. S1 and S7 are built; [OPERATING.md](OPERATING.md)
has the state of each step, and where what is built differs from this plan. Specs: `openspec/changes/`. Words: [GLOSSARY.md](GLOSSARY.md).
Names, paths and keys: [NAMING.md](NAMING.md). Decisions: [adr/](adr/).

The core plan is sections 1 to 6. Sections 7 to 17 are the tables the brief asked for. A worked example
from source to published facet is in [EXAMPLE.md](EXAMPLE.md).

> **Design goal, which wins ties: it should just work.** It configures itself, runs itself and recovers by
> itself, with the fewest steps, little configuration and little upkeep. Section 1a holds the design to it.

## 1. Goals and non-goals

**Goals.**
1. Rebuild the data layer from source to facets as one incremental pipeline: a rerun does no work, a changed
   row reprocesses only what depends on it, and a failure leaves what was last valid in place.
2. Two public datasets: `drksci/minetl-source` (as published, with the snapshots that record each fetch) and `drksci/minetl-facets`
   (everything expressed through the ontology).
3. Adding a source, a facet or a producer is one catalogue entry and at most one small function.
4. One runner (section 2) that runs anywhere from one image, with no service that must stay up.
5. Built side by side with today's pipeline, compared on the same rows, until a cutover that is not part of
   this plan.

**Non-goals.** The prospect cutover; spending rules, claims and lanes (outlined, not specified); a new
ontology (the current `catalog/ontology` and `catalog/model` are the facet schema); a query service; any
change to today's datasets, Worker or jobs.

## 1a. It should just work

**Built (S7):** `run`, `status`, holds (a fetch under half, a column a facet reads, lost site ids) and recovery
from a kill or from engine state that cannot be read; `minetl` here is `python -m minetl.runner`. It has
published a source from the real store, across a kill (MEASUREMENTS.md, S7). `setup`, a separate `plan`
(`run --dry-run` does its work), alerts, limits and the licence-text hold below are not built.

**Built (S8 group A):** `add`, as described under *Adding a source*.

**Daily use is five commands.**

| Command | Does |
|---|---|
| `minetl setup` | Once per machine. Asks for the one credential, measures the machine, writes its limits. |
| `minetl add <url> --licence <id>` | Recognises a source, drafts its YAML and a mapping, checks them. A person reviews the mapping. |
| `minetl run` | The right next thing, with no flags: plan, fetch, produce, publish, clean up. |
| `minetl status` | What is live, what is stuck, and the exact next command for each stuck thing. |
| `minetl plan` | What `run` would do and what it would cost, without doing it. |

`pin`, `publish` and `card` are not separate commands: `add` proves a draft with `check`, `run` publishes and renders cards.
`--where`, `--until`, `--max-usd` and `--part` narrow a run; none is needed.

**Setup.** `minetl setup` detects cores, memory, free disk, whether a container runtime is present and
whether the credential can write, then writes `~/.config/minetl/runner.yaml` with derived limits (workers =
cores − 1, memory cap = half of RAM, scratch cap = the smaller of 2 GB and 5% of free disk, which lanes it can take).
Everything in that file is a default that can be edited and none of it must be. In a cloud
job there is no setup: the same detection runs at start, from environment only.

**Adding a source.** `add` recognises the kind from the address, else from one answer: ArcGIS, WFS, OGC API, a CKAN
dataset page, or a file GDAL or the `file` connector reads. A kind with no connector is named and nothing is drafted.
A server's layers are listed (through `discover`) until `--layer` names one. It writes an entry, with every value the
publisher stated (key, CRS, page size, title, summary, change marker) and the licence as the person gave it, and a
mapping whose every line is marked `suggested`, under `out/work/add/<id>/`; then it runs `check` on the entry in a
temporary copy of the catalogue. What it could not find is left out and named. It records no pin and writes no
judgement. A person decides what the columns mean and moves both files into `catalog/`.

**Configuration: what must be written.**

| | Required keys | Why each cannot be derived |
|---|---|---|
| Source | `url`, `licence` | where it is; whether we may publish it. (`id`, `adapter`, `resources`, `unit`, `watermark`, `rate` are drafted by `add` and stored; `title` and `summary` are required before publishing, drafted from the publisher's metadata.) |
| Facet | `id`, `summary`, `producer`, `properties` | its name; what a row means; what makes it; what it says. (`partition` defaults to `source`; version to 1; layout, sort and file size are derived.) |
| Property | `name`, `type` | plus `unit` for a quantity and `summary` before publishing. |

**Recovery: the next run fixes it, with no human step.**

| What happened | What the next run does |
|---|---|
| Crash or kill mid-fetch | Fetched units are already durable; it fetches the rest. The snapshot was not written, so nothing half-fetched is used. |
| Crash mid-produce | Staging files written so far are reused; the rest is produced. |
| Crash mid-publish | A publish is one commit: it happened or it did not. Uploaded files without a commit are unreferenced and are uploaded again or reused by hash. |
| Sleep, reboot | Start `minetl run` again; the lease it held has expired or is its own. |
| Network loss | Requests retry with backoff inside the run; then the source is skipped for this run and tried on the next. No alert until it has failed for a day. |
| Disk full | The run stops before writing (it checks the disk budget first), deletes transient files down to the budget, and continues or exits cleanly. Content is never deleted. |
| Engine state lost or unreadable | It is discarded; published rows are reused by input hash; only unpublished work is redone. |
| Another runner published first | The commit is refused; this runner re-plans from the new head. |
| One source fails | It is marked and skipped; every other partition proceeds and publishes. |

**A person is needed only for:** an expired credential; a source that changed shape or licence; a spending
limit; an ambiguous mapping. **Recovery never hides wrong data:** a source whose fetch drops to under half the
last one's bytes (`run --accept <source>` accepts it), whose columns change, or whose licence text
changes is *held*, its last good data stays live, and it waits for a person.

**Telling the owner.** Silent when healthy. `minetl status` is the one view. One alert per problem, raised
when a source becomes held or has failed for a day, and cleared when it recovers; never one per retry.

**Upkeep.** Each run ends by trimming transient files to the disk budget, oldest first. Dependency updates
are deliberate: a pull request that passes the pins.

**What was cut to meet this.** Separate `pin`, `publish`, `card` and `check` commands; a required runner
name (it is detected); required layout settings on a facet; a state-restore step a person must run.

**Tests of it:** S1 and S2, one source from a clean checkout to a published table in one command. S7, kill the run at eight
points and show the next run finishes correctly; `setup` and `status`. S8, `add` on a source it has not seen.

## 1b. Principles the build added

Owner rules given while S1 was built (2026-12-23). They are principles and four seams, not new machinery.

**One version, no legacy.** There is one implementation of everything. No alias, redirect, compatibility
column or second code path survives a pull request. The old pipeline is frozen, not maintained in parallel:
at cutover the old jobs, stores and publish code are deleted in the pull request that switches the reader.
Old data is not migrated into the new stores; it is compared with, then left behind.

**The peer test.** An expert who opens the code, the layout or a dataset cold should find it clear,
unsurprising and without redundancy. Each review asks once: what would a good peer find odd, duplicated or
over-built here? It is fixed, or justified in one line.

**Four seams hold every cross-cutting concern.** Each concern lives in exactly one, as ordinary composition.
A connector author writes three things: how to list units, how to fetch one, how to parse one.

| Seam | Where | Holds | In S1 | Places left, each a change to one file |
|---|---|---|---|---|
| Transport: every request to a publisher or store | `landing/transport.py`, `services/http.py`, `store/files.py` | retry, backoff, pause per host, Retry-After, conditional requests, the access ladder (one browser session for each host in a run), byte counts, replay from stored bytes | `Backoff` settings with defaults and per-source overrides; `Recording` and `Replay`; whole-or-absent writes | circuit breaker per host (S7, from run rows); one in-flight call per identical request; scratch cap (S2) |
| Producer runner: every computation | `engine/app.py` | input hash, memoised steps, reuse of published rows, stamping, call counts | all of these | batching, process pool, budget, a span per step with time, CPU, memory, tokens and cost |
| Publisher: every external write | `runner/compact.py`, then `store` | idempotent write (a file whose bytes are published is not written again), parent check, run row | idempotent compaction to a `file://` store | commit with parent check, the run table (S2) |
| Adapter base: every source | `landing/ports.py`, `landing/connector.py`, `landing/check.py`, `harness/adapter_contract.py` | `check`, units, change marker, error classes, storage mode | all but storage mode | storage mode per resource (S8) |

A seam with no second user by the end of the connector sprint is folded back in.

**Idempotency keys.** Anything with an effect outside the process (a publish, an upload, a paid inference
call, a claim, an alert) carries a key made from the existing input hash and producer version; for a publish,
the content and its parent commit. Repeating a call with the same key returns the first result and
never charges, posts or commits twice. For a paid call the key is recorded before sending, so a crash between
sending and saving is recognised and the result collected where the provider allows it.

**Care with resources, in this order.** Do not do it (unchanged input); do less (only the columns, ranges and
rows needed); do it once (share and batch); then do it cheaper (procedural before a model, a small model
before a large one). The run row records time, bytes, rows, CPU time, peak memory, tokens and cost, so waste
shows without a profiler, and a run that costs far more than that source's usual is flagged. Clear code wins
where the gain is small.

**Caching.** One key scheme, from `contracts/keys.py`: a content or input hash plus the producer version.
Content addressed by hash never goes stale; only pointers (a dataset's head commit, a source's change marker) have a
lifetime. In memory, bounded and per run: the parsed catalogue, compiled mappings, coordinate transformers,
clients with connection reuse, Parquet footers, loaded models (`functools` or `cachetools`, each with a cap;
no global state that leaks between tests). HTTP uses conditional requests through the existing client; where a
publisher's ETag cannot be trusted (ArcGIS changes it on every request) the change marker is used and the
fact is recorded on the source. For the later Worker: strong ETags from content hashes, `immutable` for
addressed files, a short lifetime with stale-while-revalidate for pointers. No cache service; another cache
is added only when the end-of-sprint profile points to it.

**Observability with standard tools.** Python's `logging` for local, structured, size-capped, rotated text
logs that are never published; OpenTelemetry spans around each seam's unit of work (a request, a step, a
commit) carrying the same measures as the run row, so `minetl plan` (the dry run) can explain what a run
would do and estimate what it would cost from the last runs' spans. The OpenTelemetry API is a no-op without
an exporter, so nothing is required to run. Messages come from error classes, never raw responses; no
secret, token, signed URL or personal detail appears in a log, a span or a run row. Published data is kept as the publisher
served it, names included (D176).

**Run history is data.** One small table, `run`: one row per source per run or check (NAMING.md section 7).
The pipeline reads it only to order sources, decide which are due and break the circuit on failing ones. It is published
with the facets as an ordinary table from S2 and kept in detail for about 90 days, then as one summary row
per source per month. A failed run is recorded even when nothing is published: rows are appended to a
local file at the root of the store and committed with the next data commit, or once a day when there was none,
never every 15 minutes. Cards show measured values only: last checked, last successful update, current state
(live, stale against that source's usual cadence, held, failing since), the latest error in plain words, the
success rate over 30 days. Alerts read the same table: one when a problem starts, one when it clears (S7).

**`check` on every adapter.** One cheap pass over a sample (`landing/check.py`): the change marker is
readable, a unit arrives, it parses, at least one record comes out and the expected columns are present. The
result is ok or an error class with a plain reason. It runs before a fetch, on `add`, and on demand.

**Mature libraries for common formats and protocols.** No hand-written parser or client for something a
maintained, widely used library already does. GDAL/OGR through `pyogrio` for vector files (shapefile,
GeoPackage, FileGDB, KML, GML), `rasterio` for rasters and COGs, OWSLib for WFS, WMS, WCS and OGC API
capabilities, `pystac-client` for STAC, DuckDB (with its spatial extension) and Arrow for tables, `osmium`
for OpenStreetMap extracts. The existing connectors are wrapped as they are (`ConnectorAdapter`), not
rewritten; a connector that hand-parses something one of these reads is replaced when it is next touched.

**Storage mode per resource** (S8). `storage` is a mode proposed by `add` from what it measures, written
into the YAML with its reason, and changeable by a person. The first question is whether the item builds the
corpus (documents, artefacts, data): if it has lasting value and the licence allows it, `keep`, even if it
could be requested again.

| Mode | Kept | For |
|---|---|---|
| `keep` | the raw bytes, for good | records, documents, anything of lasting value or that could change or vanish. WFS usually: it returns real features |
| `reference` | the link and metadata; the parts we use (a site's clip, a plan, a figure) are kept as our own artefacts with their origin | very large archives that someone else reliably keeps and that are read by range (COG, Copernicus); licences that forbid copies; responses with no value of their own once read |
| `never` | nothing | licence or privacy |

A resource whose raw bytes have no lasting value once read (rendered map tiles, query wrappers) is
`reference`: the link, request parameters, content hash and extracted rows are kept.

**Completion** is how much a backfill of a source fetches: `all`, `metadata` (records, not their files) or
`sample`.

Inputs to the choice: licence, total size, change rate, whether the same version can be asked for again,
range support, how likely the source is to disappear, the cost to refetch. When unsure, keep. A mode change
never deletes published content. Cache lifetimes come from the change marker or HTTP headers, not hand-set
numbers. For WMS, prefer the underlying WFS, WCS or file if one exists.

**Standards, by mapping.** Our own short columns stay; they carry enough to export the standards without
loss. Nothing heavy is adopted internally. S1's frozen columns have no gap.

| Ours | W3C PROV | Notes |
|---|---|---|
| a row (`id`, `row_hash`) | `prov:Entity` | at a commit: `urn:minetl:<kind>:<id>@<commit>` |
| `source` | `prov:Agent` (the publisher) and `prov:hadPrimarySource` | the source card carries publisher, licence (SPDX id) and the attribution text asked for |
| `unit_id`, `input_hash` | `prov:wasDerivedFrom` | the unit, and through the snapshot its stored bytes by SHA-256 |
| `producer`, `producer_version` | `prov:Activity` with `prov:wasAssociatedWith` a `prov:SoftwareAgent` | `prov:wasGeneratedBy` |
| `origin` | the kind of derivation | `source`: `prov:wasQuotedFrom`; `derived`: `prov:wasDerivedFrom`; `inferred`: derived by a model, with `confidence` |
| evidence (`page`, `bbox`, `span`) | W3C Web Annotation selectors | `FragmentSelector` (page, box) and `TextPositionSelector` (span) |
| snapshot (`snapshot_id`, `fetched_at`, `watermark`) | the source version | accessed date for a citation |
| commit | an immutable, citable version | `manifest.json` lists its files and their hashes |

Documents (S4) carry bibliographic properties that map to CSL-JSON and Dublin Core: title, authors (people or
organisations), publisher, issued date, type, report number, series, language, pages, identifiers, source
URL, accessed date; the publisher's wording is kept beside any cleaned value. A dataset, a source and a
document each carry `identifiers`, a list of `{scheme, value}`. Cards (S2) use DCAT and DataCite terms, with
Croissant for machines, and offer a ready citation for the dataset, a source, a document and a record at a
commit. **No DOI is created** (owner): the `urn:minetl:…` id with its commit and the resolver URL is the
citation; a DOI issued later is one more identifier beside the URN. Hugging Face can issue a DOI per dataset
revision; after that, deleting, renaming or changing visibility needs a support request (checked 2026-12-23).

**Files people can browse and cite** (to settle in S2, before any file is published; S1 keeps `blob_path`
behind one function). The owner's proposal is adopted: the path follows the URN
(`documents/au/qld/gsq-reports/cr015690/<publisher's file name, cleaned>`, derived files beside it in
`minetl-facets` under `figures/`, `plans/`, `text.md`; site artefacts under `sites/<id>/`), paths use ids and
page or sequence numbers and never titles, the hash stays in the blob table beside path, media type, size,
title, licence and origin, and raw fetch bodies keep hash paths under `raw/`. Hugging Face's documented limits
(checked 2026-12-23) decide where it lives: a dataset repository recommends under 100,000 files and allows at
most 10,000 entries in a folder, so 107,000 reports and one to two million derived images do not fit one
repository. **Recommended: one public bucket for the files** (no file-count limit, the same folder hierarchy,
a public URL per file at `/buckets/<owner>/<bucket>/resolve/<path>`), **with the blob table in the dataset
repository as the citable, versioned index** (path, SHA-256, size, licence, citation properties). Trade-off:
a bucket is unversioned and mutable, so a changed file is kept by writing the new one under a version folder
and never overwriting, and an old version is cited by its path and hash from the blob table, not
by a commit pin; public bucket storage is priced (about 12 USD per TB a month). The alternative, repositories
split by publisher, keeps versioning but needs 10 to 20 repositories and one publisher can still exceed a
folder. Unconfirmed, to test in S2 before choosing: that bucket URLs serve with CORS for page embedding, and
whether identical bytes at two paths count once (de-duplication is chunk-level, but quota accounting is not
documented). Each collection folder gets a small generated README and an index table.

**No region order.** A source goes in when its adapter works and it passes the checks, wherever it is.
Mapping, vocabularies, languages, units, coordinate systems and ids are region-neutral from the start, and
publishing goes source by source. Adapter work is ordered by how many sources a type unlocks and how rich
they are in underground detail. From the health snapshot of 2026-12-22 (589 entries; [source-health.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/research/source-health.md)):

| Adapter type | Entries | Answering | State | Unlocks |
|---|---|---|---|---|
| ArcGIS REST | 74 | 39 | works through the wrapper; 25 entries point at a portal or service root, not a layer | the most: resolving a service root to its layers recovers those 25 |
| file, zip, CSV (any OGR-readable file) | 22 | 17 | `file` works; other formats through `pyogrio` | many of the 394 `html` and `other` entries are download pages for such files |
| API (publisher-specific JSON) | 48 | 35 | none generic | case by case; CKAN (5) and OGC API Features (5) are the generic ones |
| COG, STAC | 28 | 24 | interface only | terrain and imagery, by reference |
| WFS | 12 | 10 | works through the wrapper | already mapped: 11 |
| `html`, `other` | 394 | 248 | no adapter: a page, not data | each needs `add` to find the data behind the page (S8) |

**Site selection is a facet, not a list** (after S5; outline in `later-shared-work`). The old top list
(Cairns within six hours, top 25, hand-ranked) is not ported and is configuration to replace, not output to
match. A derived facet over every site scores extensive underground mines from recorded evidence only:
working types (adit, decline, shaft, drives, levels), depth, total length, number of levels, production or
stope size, plan sheets, position certainty. It gives a score, a size class, the evidence behind each part
and what is missing; "unknown" stays different from "small". No region limit and no fixed count: consumers
choose their own cut-off. It reruns when data arrives, and expensive work (dossiers, plan digitising, 3D)
draws its order from it through fill rules within a budget. The public facet describes recorded extent,
never whether a mine is open, safe or enterable; any judgement about access stays private. Existing dossiers
and their URLs stay. The rule and thresholds are drafted when it is built, and the owner sees the counts and
a sample before it goes live.

## 2. Components

Eight modules and no queue. Each has one job and one boundary.

**The runner.** The owner asked for a Python daemon. What is built is a **runner**: the same Python
program, one start for each run, that exits when the run is done. This document says *runner* throughout.
- *Start.* By hand (README.md). There is no schedule, and none is added without the owner's decision. The
  design needs none: a run does whatever is due, however long ago the last one was.
- *An idle run is cheap.* One watermark request per due source, then exit; seconds, no writes.
- *Crash, sleep or reboot.* Nothing is resumed, because nothing is in flight that matters: landed units are
  durable before their snapshot is written, a publish is one commit that happened or did not, and a lease expires on
  its own (30 minutes, renewed while working). The next start plans from published state and the local work
  directory and does only what is still missing.
- *Why not a resident process.* It would add a thing to keep alive and to monitor, and would do nothing
  between runs.

| # | Module | Job | Boundary |
|---|---|---|---|
| 1 | `contracts` | Names, paths, keys, hashes, enums, record schemas, conformance vectors | Pure. No I/O. The only place a path or key is built. |
| 2 | catalogue *(existing, extended)* | Sources, parameters, mappings, facets, layouts, licences, workers | Data, validated at load. No code reads YAML except the loader. |
| 3 | `landing` | Probe, list, store raw, write the snapshot, by way of the connectors and `services/http` | Plain Python. Every request passes its one getter. Append-only. |
| 4 | `producers` | Producers: decode, map, parse, chunk, embed, extract, link | Plain functions over bytes and Arrow. No engine import, no network. |
| 5 | `engine` | CocoIndex apps: one component for each unit fetched, one for each producer input, memo, staging files | The only module that imports `cocoindex`. |
| 6 | `store` | Two narrow ports: files (fsspec URL) and publish (atomic commit) | The only module that knows Hugging Face exists. |
| 7 | `runner` | The plan, leases, the run loop, compaction, the CLI verbs | Orchestration only. No domain logic. |
| 8 | `harness` | Pins, replay, expectations; a pytest plugin | Runs the production path with the transport off. |

**Data flow of one run.**

```
catalogue ─► plan (DuckDB plan; resolve source parameters)
               │ per partition, under an advisory lease
               ▼
 publisher ─► engine: for each page / file ─► connector ─► body waiting in the work folder   (CocoIndex memo)
               ▼
            landing ─► raw/<sha256> + snapshot                        (plain Python, append-only)
               ▼
            engine: for each landed unit / blob / node ─► producer ─► staging file   (CocoIndex memo;
               │                                 before computing, reuse published rows with the same input hash)
               ▼
            compaction (DuckDB): staging files ─► sorted GeoParquet per facet partition
               ▼
            publish: one commit per dataset, parent-checked, carrying data + state + pointer
```

**The four rules that keep it simple.**

1. **CocoIndex fetches, and our commit stores** (ADR 0009). Each page or file of a source is one memoised component,
   known by its place, what is asked and the publisher's change marker, so a killed fetch goes on where it stopped. What
   CocoIndex tracks is a small record of each in the work folder. The store is written afterwards by `landing` and is
   never one of its target states, so it can delete nothing there. `check` and the pins use no engine.
2. **The published data is the product, and the only memory.** Every content output is a facet row or a
   typed blob with a blob-table row; each row records its producer, producer version and input hash. Before
   a producer runs, the engine looks for published rows with the same three values and reuses them. There
   is no separate cache holding content. Engine state is transient: losing it costs a lookup, never data
   and never money (section 2a).
3. **Correctness is in the commit, not the lease.** A publish is one commit whose parent must be the head
   the runner planned against. Leases only avoid wasted work.
4. **No application state.** Nothing durable exists beside the data: no status table, no watermark
   store, no queue of pending work, no retry counters. A run reads what is published (snapshots,
   facets), probes, and does what is missing. Every step is idempotent, so fault tolerance is asking
   again (NAMING.md section 2).

## 2a. Content and what is transient

The source data and the structured dataset built from it are the product. They are modelled, documented,
published and they grow. The rule: **anything not on the transient list is content.**

**Content** is a facet row, or a typed blob with a row in a blob table (what it is, what it came from,
producer and version, licence, size, media type). That covers landed bodies, source tables, parsed blocks,
tables, figures and crops, chunks, embeddings, mentions, digitised plans, scenes, posters, assay
extractions, inference calls and accepted model answers. No file holds content under an opaque key alone.

**Transient, exhaustively:** engine state (the LMDB directory); leases; temporary files of an unfinished
write; staging files, once compacted and published; the HTTP revalidation cache; downloaded model weights; the
plan; logs; rendered page packs (the consumer's rebuildable delivery files). A staging file may not be deleted before its rows are in a published file.

**History. The default is keep.**

| Event | What happens to the content |
|---|---|
| A source row changes | The new row replaces the old in the facet. The old value stays recoverable: the body that carried it is in `raw/` and the snapshot that named it is kept. |
| A source row or unit disappears | Its facet rows leave the facet. They stay in the dataset's earlier commits, and the snapshot and body that had them are kept. |
| A producer version is bumped, or a layout changes | The rows are rebuilt from the stored originals and replaced in one commit (D174). |
| A blob is no longer referenced | Nothing. Blobs are add-only. |
| A publisher or licence requires removal | The one true deletion: an explicit `minetl withdraw`, recorded in the commit message with its reason. |

Nothing in the tree keeps old rows. `super_squash_history` would remove earlier commits, and with them old rows, but
not the originals they can be rebuilt from. CocoIndex's reconciliation deletes staging files only.

**Not published, ever:** secrets and tokens (no record has a place for one); private judgements such as
walk-in verdicts (facets declared `visibility: private`, written to a private store with the same layout);
bytes a source licence does not let us redistribute (storage mode `reference` or `never`: the blob-table
row is published, the bytes are not).

**Each dataset is documented as a product: one definition, many views.** Cards are never written by hand.

- *Authored once,* in the catalogue: sources, facets and properties, with their short human text (`title`,
  `summary`, `caveats`). A property is defined once and reused by every facet that has it.
- *Metadata is data.* Each commit of the facets publishes `catalog_source`, `catalog_facet`, `catalog_property` and
  `catalog_mapping` (source column → facet property, with the expression) as ordinary facets, and
  `catalog_stat` with what was measured in that commit (row counts, fill rate per property overall and by
  source, last fetch, sizes). Authored and measured values never share a column.
- *Rendered from those tables:* the README of each dataset (index and viewer configs, so
  `load_dataset("drksci/minetl-facets", "site")` works), one Markdown card per source and per facet under
  `cards/`, and later the site's cards. The generated cards of D156 are the prior art to reuse.

| Card | Shows |
|---|---|
| Source | publisher, licence and attribution, coverage, refresh and last fetch, tables and row counts, mappings to facets, sample rows, known problems |
| Facet | what one row means, key, inputs and producer with version, lineage, row count, fill rate per property, feeding sources, sample rows, a ready-to-run DuckDB query, version history |
| Property | a row in the facet card's property table with an anchor: name, type, unit, meaning, allowed values, requirement, missing reasons, how derived, fill rate overall and by source. Only shared ontology properties get a page. |

- *Validation:* the catalogue does not load if a published source, facet or property lacks a description, a
  source lacks a licence, or a measured property lacks a unit.
- *Standards:* Croissant is exported only if it is free. Hugging Face generates Croissant for Parquet
  datasets itself (to be confirmed at S2, U10); no metadata standard is our internal format.
- *Scope:* S2 fixes the catalogue keys and the validation and renders one source card
  (`au_qld_minocc`) and one facet card (`site`). Each later step adds the cards of its facets.

**What this costs on Hugging Face, and where it bites.**
- *File count bites first.* A repository should stay under 100k files and 10k per folder. One file per
  figure crop would pass that within a few thousand reports. So only blobs that pages link to (renders,
  posters, selected plans, source PDFs) are individual files; bulk small blobs (crops, thumbnails) are rows
  of a blob-pack Parquet table with a bytes column, still one catalogue row each. Individual blobs get a
  budget of 60k files per dataset, watched by `minetl status`.
- *Size is second.* A 384-dimension float32 embedding is 1.5 KB. A million chunks is 1.5 GB; the whole GSQ
  report corpus could be tens of millions. Public storage is not metered for us today, but that is a policy
  and not a contract (unconfirmed, U8). Mitigations in order: embed only what is in scope (fill rules);
  float16; a smaller static model.
- *Commit rate does not change:* one commit per run per dataset.
- *History files grow without bound* by design. They are cold, compress well, and can move to an
  `archive/` prefix per year if a folder nears its limit.

## 2b. Async, streaming, and what is kept locally

**Async contracts.** Every port that does I/O is `async` from S1, with async iterators for units, bytes
and record batches, and there is no synchronous twin. Bounded queues give backpressure; every network call
has a timeout; cancelling a run cancels its tasks and leaves nothing half-written (writes are
temp-then-rename, uploads are invisible until committed). CPU work (decode, map, parse, embed, DuckDB)
stays plain synchronous functions, run in a bounded pool behind an async call, because async does not make
them faster. CocoIndex v1 components and functions can be async (`@coco.fn.as_async`, async `mount_each`),
so the engine awaits ports directly. The connectors are synchronous: each request runs in a worker thread, and one
page is in memory at a time in the whole process.

**Streaming by default.** Bytes go publisher → hash → store; rows travel as Arrow record batches; nothing
loads a whole dataset or mirrors one to disk. Producers read published Parquet by column and row-group
range from the store. A body under 8 MB is simply read whole: streaming it would cost more code than it
saves.

**A unit is processed while it is in hand.** One unit flows through fetch, store, decode, map and every
downstream producer in one pass; then its scratch file is deleted. A later run that needs it again (a new
parser version) reads it by SHA-256 from the store; a run that does not need it never downloads it.

**Bounded scratch.** One scratch directory, hard-capped (default: the smaller of 2 GB and 5% of free
disk; `minetl setup` measures). It holds only what needs a real file: a PDF being parsed, sort spill
during compaction, a file whose hash and size must be known before upload. When the cap is near, fetching
waits. A file is deleted as soon as its content is durable in the store.

**Durable before deleted, with one visible switch per run.**
- *Data commits* are add-only (`raw/`, `blobs/`, the snapshot in progress) and happen in batches during
  a run: every 64 units, 256 MB or 5 minutes, whichever is first. Add-only content named by no snapshot is
  invisible to readers. Blob bytes are uploaded ahead (`preupload_lfs_files`) and then named by the commit.
- *The facets commit* is one per run per dataset: facet files and `manifest.json` together.
  Readers see one atomic change.
- *A crash loses at most the units in flight since the last data commit.* The snapshot in progress
  (`is_complete: false`) is in each data commit, so the next run knows what is already stored.
- This raises the commit count above one per run for a large backfill (a few an hour while it lasts).
  Yearly squashing of history stays the remedy. *Unconfirmed (U11): how long the Hub keeps uploaded files
  that no commit names; we do not rely on it, we commit the batch.*

**Everything local, and its budget.**

| Item | Size | Lifetime |
|---|---|---|
| scratch | cap 2 GB (default) | emptied during and after each run |
| engine state (LMDB), per partition | tens of MB (unmeasured; S2 records it) | transient; trimmed oldest first |
| staging files | within the scratch cap | deleted after the commit |
| model weights | about 1 GB, `doc` runners only | transient cache in a named volume |
| container image | `net` about 0.4 GB; `doc` 2 to 4 GB (unmeasured) | pruned to the current one |
| container VM disk (iMac only) | capped at 20 GB, holds the image and weights | stopped with the job |
| pins | under 5 MB each in git; larger bodies are named by SHA-256 in the pin and fetched once into a 200 MB pin cache | test machines only |
| **Total** | **under 3 GB for a `net` runner; under 25 GB for the iMac with `doc`** | |

After a run, local disk is back to its starting size plus the declared engine state. That is a test.

## 3. Naming and hierarchy

Full rules and tables are in [NAMING.md](NAMING.md). In one view:

```
drksci/minetl-source   raw/<source>/<snapshot_id>-<n>.parquet     blobs/<aa>/<sha256>.<ext>
                       tables/<source>/<table>/part-*.parquet
                       snapshots/<source>/<snapshot_id>.json    blob/<source>/part-*.parquet
drksci/minetl-facets   facets/<facet>/<partition>/part-*.parquet   blobs/<aa>/<sha256>.<ext>
                       views/<facet>.sql   schemas/*.json   manifest.json
```

- A base facet is partitioned **by source**; a derived spatial facet **by H3 cell**. Inside a file rows are
  sorted by fine H3 then id, with a bbox column and small row groups, so a spatial read is a range read.
- Identity is structural (`<facet>/<id>/<property>`); content is a SHA-256. No key holds a time, a run,
  a version or a scope.
- CLI: `minetl setup | add | plan | run | status`. Runners: `imac`, `cloud`, `burst`.
- The version of a dataset is its commit (D174); there is no other word or number for it.

## 4. Steps

**The order and state of the remaining work are in [OPERATING.md](OPERATING.md).** The table below is the
plan as first written: S7 was built ahead of S3 to S6, and S4 to S6 and S8 have been cut to what S7 left to do.

Sequential except S3, which can run beside S1. Each ends in something that can be looked at and is one or
two reviewable pull requests; none is reworked by a later one. Work is done by agents, so a target is
**agent time** (derived from the task list: tasks of 5 to 15 minutes plus review) and the **machine time
that gates it**, marked where unmeasured. Specs: `openspec/changes/<step>/`.

| Step | Ends with | Agent time | Gating machine time (iMac) | Go/no-go | Who (D154) |
|---|---|---|---|---|---|
| **S1 first table** (built) | `contracts` with vectors; async ports; the adapter seam with `check` and its contract suite; every harmonised source → `statement` (the existing interpreter) → `site` (the existing registry, the previous edition as its memory), equal row for row to edition 2026-12-22.13; a second run does nothing | 3 h planned; about 1.5 h taken | `uv sync` once; the 22-source comparison about 4 min | zero differing rows on 22 sources and the four registry tables: met | Fable built it; Sonnet workers prove further adapters |
| **S2 first publish** | the same table streamed to a store in one commit with `manifest.json`, one source card and one facet card, from a scratch cap smaller than the data; kill mid-publish and recover | 2.5 h (14 tasks) | seconds | the first live publish needs the owner's OK; until then a `file://` store, same code | Sonnet; Opus reviews the commit sequence and runs the live publish |
| **S3 reader proof** | measurements: how much text needs no model (publisher text, text layer), how fast; then two layout backends judged on tables and figures | 1.5 h (9 tasks) | part A: fetching about 10 reports by the D83 route (unmeasured); part B: runtime, images and models 1 to 2 h (unmeasured) | part A decides whether S4 and S5 need a container; part B decides S6's backend | Sonnet runs; Opus decides |
| **S4 document text** | reports → text by tier (D102) → document, page, chunk with exact token counts, CPU embeddings; no file opened twice | 2.5 h (13 tasks) | native `uv`; a small model download | every page has a text origin or a missing reason; second run opens no file | Sonnet; Opus reviews the tier and anchor rules |
| **S5 links** | coordinate, map-sheet and place mentions with evidence; links to sites and places; places from OpenStreetMap | 2 h (11 tasks) | seconds | adding a site reruns only the join | Sonnet; Opus reviews patterns and scores |
| **S6 document layout** | tables, figures and OCR, only for pages and documents that need them | 2.5 h (13 tasks) | as measured in S3 | an unselected PDF is never opened | Sonnet; Opus reviews |
| **S7 live and self-healing** | live source, changes only; kill at five points and recover on one machine; `setup`; `status` | about 3 h (outline) | one polite full fetch, 20 to 40 min (unmeasured) | second run: one watermark request per source, nothing else | Sonnet; Opus reviews holds and kill tests |
| **S8 `add`** | `minetl add <url>` on a source it has not seen drafts YAML, mapping and pin | about 2 h (outline) | minutes | the draft loads and the pin replays | Sonnet; Opus reviews |
| Later | a second machine (leases, shared state, one image in the cloud); rules and claims; inference with lessons; blobs at scale; generated types; page compile; cutover; the extensions of 16.2 | outline | | only when needed | |

**On the targets.** The original ladder asked for a day each for the first two milestones. Cut this way,
S1 to S5 are about 11.5 hours of agent time in all, and the only real unknowns are machine time: fetching
reports through the access route, and the layout parser on four 2015-era cores. Both are measured in S3
before anything depends on them. The publish check (the parent commit) is built in S2 and kept; leases
wait until a second machine is needed.

**Containers on the iMac.** S1, S2, S4 and S5 need native `uv` only. A layout parser (S3 part B, S6) needs Linux: current ONNX Runtime,
OpenVINO and OpenCV no longer ship wheels that install on this machine (Intel, macOS 13), and torch stopped
at 2.2.2 (section 10, L1). The owner has agreed to a container runtime there. The default is **Colima**
(headless, no desktop app, explicit CPU, memory and disk; macOS 13 allows Apple's `vz` with virtiofs; the
image is `linux/amd64` on an Intel host, so nothing is emulated). Rules: started for the job through
`~/bin/imac-build` and stopped after; capped at 3 CPUs and 8 GB; model weights and working files in a named
volume inside the VM, not on a shared mount; free disk checked before a pull; only our own images pruned;
not started at login; the existing Docker Desktop installation is left alone. Our code depends on none of
this: one Dockerfile and the standard `docker` CLI. If Colima fails, the fallback for the proof is a prepaid
Hugging Face Job on `cpu-basic` (about $0.01 an hour, a few cents in all; it measures cloud cores).

## 5. Is this the best approach at this price?

**Yes, with five corrections to the design as handed over.** The shape is right: immutable landing,
content-addressed derivation, one incremental engine, Parquet on Hugging Face, a Worker that only reads. At
zero fixed cost there is no cheaper home for 100 GB of public data with a CDN, and no simpler engine that
gives memoisation and deletion for free. The corrections:

1. **A free Docker Space is no longer available** (creating one needs PRO), and Jobs need prepaid credit.
   The always-free runner is the iMac. The cloud runner is Hugging Face Jobs at about $1 a month, or
   GitHub Actions at $0 if the repository is public. Nothing in the design needs a service that stays up.
2. **CocoIndex has no retry, no per-host rate limit, no Parquet or object-store target, and its memo is
   scoped to a component.** So the retries and the pause stay our HTTP client's, inside the components that fetch
   (ADR 0009); outputs are staging files compacted by DuckDB; and reuse of published rows, not the memo, is what
   protects paid work.
3. **`preview` executes function bodies.** It cannot be the cost estimate for paid work. The estimate is a
   query over the plan and the published rows (`minetl plan`).
4. **Partition by source, not by coarse H3, for base facets.** One writer per file, licence per file, and
   no rewriting of a shared file when one source changes.
5. **The lease is advisory.** Fencing by the commit removes the need for a conditional-write lease store.

## 6. Gaps, risks and simplifications

**Gaps we had missed.**
- *Exact token counts are exact for one tokenizer.* S4 counts with the embedding model's tokenizer and names
  it in the facet. A count for a Claude model needs that provider's counter and is a separate, cached property.
- *Adaptive parameters can make a source depend on its own output.* They are evaluated against the last
  published edition only, once per run, and a shrinking parameter does not delete rows unless declared.
- *Hugging Face's CDN does not let a browser cache a blob.* The redirect is `no-store` and the signed URL
  differs on every call (measured). Repeat views fetch again. Thumbnails must be small and lazy.
- *Small text files on Hugging Face are served without open CORS and under a sandbox policy* (measured on
  SVG). They work as `<img>`; they do not work with `fetch` from another origin.
- *CocoIndex now does less than the baseline assumed.* Reuse comes from published rows, removal from a
  comparison with the snapshot. What it still gives is resuming a fetch (ADR 0009), scheduling, batching,
  a local memo for free producers and change detection of producer code. That is worth having and cheap to
  leave (section 14); S1 records whether it earns its place, and the answer is allowed to be no.
- *Git history.* One commit per run per dataset, plus data commits during backfills; history degrades after a few
  thousand. `super_squash_history` once a year is the documented remedy; pointers do not depend on history.
- *YAML reads `country: NO` as false.* The probe sweep found it. The catalogue loader must reject a
  non-string where a string is declared and say to quote it (S2).
- *Semantic search needs a query vector at read time.* That constrains the embedding model (section 12).
- *PyMuPDF is AGPL.* It is not used.

**Simplifications taken.** No lease service; no custom CocoIndex target; no VCR library; no second fixture
format; no per-licence namespace; no `serve` process; no schema registry (JSON Schema files in
the repository are the registry); one integer per facet for versioning.

**Top risks.** Section 10 lists every unconfirmed claim. The three that could change the plan: LMDB state
restored on a different machine (U1), the document parser's speed on four old cores (U3), and anonymous
rate limits seen from Cloudflare's shared addresses (U5).

---

## 7. Interfaces

Signatures are the contract; bodies are sketches. All live in `src/minetl/`.

```python
# contracts/types.py ------------------------------------------------------------------------
class Origin(StrEnum):  SOURCE; DERIVED; INFERRED
class Missing(StrEnum): NOT_ASKED; PENDING; ERROR; INVALID; NOT_FILLABLE

@dataclass(frozen=True)
class FetchUnit:
    key: str                  # stable: "au_qld_minocc/data/oid:0-1999"
    request: Mapping[str, str]  # what to ask for; no secrets
    expect: str | None = None # cheap fingerprint if the publisher gives one (ETag, max edit date)

@dataclass(frozen=True)
class Landed:                 # one entry of a snapshot's units
    unit_id: str; sha256: str; media_type: str; byte_count: int; status: UnitStatus

@dataclass(frozen=True)
class Cell:                   # how one property of one node is stored: three columns, not a struct
    value: Any | None; origin: Origin | None; missing: Missing | None
    # invariant: exactly one of value / missing is set

@dataclass(frozen=True)
class Anchor:  document_id: str; page: int; element: str | None; bbox: tuple[float, float, float, float] | None; span: tuple[int, int] | None
@dataclass(frozen=True)
class Link:    src: str; dst: str; kind: str; confidence: float; origin: Origin; anchors: tuple[Anchor, ...]
@dataclass(frozen=True)
class Blob:    sha256: str; media_type: str; byte_count: int; source: str; url: str | None; storage: Storage   # blob table row
@dataclass(frozen=True)

# landing/ports.py --------------------------------------------------------------------------
class Adapter(Protocol):                       # one per protocol; wraps today's Connector
    kind: ClassVar[str]
    async def probe(self, source: Source) -> Watermark: ...                    # one cheap request
    def units(self, source: Source, params: Params, since: Watermark | None) -> AsyncIterator[FetchUnit]: ...
    def fetch(self, unit: FetchUnit, http: Http) -> AsyncIterator[bytes]: ...  # body as served, streamed
    def parse(self, unit: FetchUnit, body: BinaryIO) -> Iterator[tuple[str, pa.RecordBatch]]: ...  # pure, sync, batches

class Raw(Protocol):                           # every I/O port is async; there is no sync twin
    async def has(self, unit: FetchUnit) -> Landed | None: ...
    async def put(self, unit: FetchUnit, body: AsyncIterator[bytes], media_type: str) -> Landed: ...  # hash while streaming
    def open(self, sha256: str) -> AsyncContextManager[BinaryIO]: ...                 # scratch if present, else fetched by hash
    async def snapshot(self, source: str) -> Snapshot | None: ...                     # the latest
    async def write(self, snapshot: Snapshot) -> None: ...                            # after the units it names are durable

async def land(source, adapter, raw, http, budget) -> Snapshot:
    mark = await adapter.probe(source)
    last = await raw.snapshot(source.id)
    if last and mark == last.watermark and last.is_complete: return last
    async for unit in budget.take(adapter.units(source, params, last and last.watermark)):
        if (seen := await raw.has(unit)) and seen_matches(seen, unit.expect): continue
        await raw.put(unit, adapter.fetch(unit, http), ...)     # retry, rate and timeout live in http
        yield_unit(unit)                                        # the engine processes it while it is in hand
    await raw.write(snapshot_of(...))                           # never before the bytes are durable

# producers/ports.py --------------------------------------------------------------------------
@dataclass(frozen=True)
class ProducerSpec:
    id: str; version: int           # version bump = the only way a logic change stops reuse of published rows
    reads: tuple[str, ...]          # facets or "unit" / "blob"
    writes: tuple[str, ...]         # facets, with the properties it owns
    cost: Literal["free", "cpu", "paid"]
    batch: int | None = None

Producer = Callable[[ProducerInput], Mapping[str, pa.Table]]   # pure, sync, CPU; run in a bounded pool behind an async call

def producer(spec: ProducerSpec) -> Callable[[Producer], Producer]: ...   # registers by spec.id

# store/ports.py ----------------------------------------------------------------------------
class Files(Protocol):              # fsspec behind it; the URL scheme picks the vendor
    async def read(self, path: str, start: int = 0, length: int | None = None) -> bytes: ...   # range reads
    def stream(self, path: str) -> AsyncIterator[bytes]: ...
    async def write(self, path: str, data: AsyncIterator[bytes] | Path) -> None: ...
    async def exists(self, path: str) -> bool: ...
    def list(self, prefix: str) -> AsyncIterator[str]: ...

class Publisher(Protocol):          # the commit primitive: all or nothing, parent-checked
    async def head(self) -> str: ...
    async def upload(self, path: str, data: Path) -> None: ...     # durable now, visible only after a commit names it
    async def commit(self, parent: str, add: Sequence[str], delete: Sequence[str], message: str) -> str: ...
        # raises Stale when parent is no longer the head

class Published(Protocol):          # reuse: a lookup on published data, not a cache
    def rows(self, facet: str, partition: str, producer: str, version: int, input_hashes: Sequence[str]) -> AsyncIterator[pa.RecordBatch]: ...   # by column and range

# runner/ports.py ------------------------------------------------------------------------------
class Lease(Protocol):
    async def acquire(self, partition: str, runner: str, ttl: timedelta) -> LeaseRecord | None: ...
    async def release(self, lease: LeaseRecord) -> None: ...

class Staging(Protocol):            # local, unpublished files the engine writes
    def put(self, facet: str, partition: str, key: str, rows: Iterator[pa.RecordBatch]) -> None: ...   # per component, in scratch
    async def compact(self, facet: str, partition: str) -> Sequence[Path]: ...   # merge with published rows, spill within the cap
```

**The engine, in full** (the only CocoIndex code):

```python
@coco.fn(memo=True)                                   # memo key: producer source + version + arg hashes
async def step(spec: ProducerSpec, inp: ProducerInput, staging: Staging) -> None:
    h = contracts.input_hash(inp.hashes, inp.params)
    out = reuse(spec, inp.partition, h) if spec.cost != "free" else None   # published rows: survives lost state, other machines
    if out is None:
        out = stamp(REGISTRY[spec.id](inp), producer=spec.id, producer_version=spec.version, input_hash=h)
    for facet, rows in out.items():
        localfs.declare_file(staging.path(facet, inp.partition, inp.key), to_parquet(rows))   # a staging file (staging)

@coco.fn
async def partition_main(partition: str) -> None:
    for spec in plan_for(partition):                               # topological order from reads/writes
        await coco.mount_each(step, inputs_of(spec, partition), spec, staging)
```

Compaction does not depend on CocoIndex to know what was removed. It reads the partition's published
current rows by range, keeps those whose `unit_id` is still in the snapshot and whose input was not
reprocessed, adds the new staging rows, and moves the rest to history (section 2a). Staging files are
deleted once the commit that contains their rows succeeds.

**Harness.** A pin is a small raw store. `harness.replay(source)` runs `land` with an `Http` that raises on
any request, then the engine, then compares the facets with `expect/*.json` (row counts, key sets, hashes
of named columns). `minetl add <source> --units N` is `land` against the real publisher with a budget of N
units and a local landing root. There is no other fixture format.

**Plugging in.**

```yaml
# a source: catalog/sources/au.yaml. Two keys are written by hand; `minetl add` drafts the rest.
au_qld_minocc:
  url: https://…/MiningResources/MapServer/12
  licence: CC-BY-4.0
  adapter: arcgis                                  # drafted from here down
  resources: {occurrence: {kind: table, media_type: application/json}}
  unit: {by: oid, size: 2000}
  watermark: max_edit_date
  rate: {per_second: 2, concurrent: 2}
```
```yaml
# a facet: catalog/minetl/facets/documents/mention_coordinate.yaml
id: mention_coordinate
summary: One coordinate as written in a document, before it is tied to a site.
producer: coordinates_from_text
properties:
  - {name: chunk_id, type: relation, to: chunk, required: true}
  - {name: site_id,  type: relation, to: site,  required: false}
  - {name: lon, type: double, unit: degree}
  - {name: lat, type: double, unit: degree}
  - {name: crs_as_written, type: string}
```
```python
# a producer: src/minetl/producers/coordinates.py
@producer(ProducerSpec(id="coordinates_from_text", version=1, reads=("chunk",), writes=("mention_coordinate",), cost="free"))
def coordinates_from_text(inp: ProducerInput) -> Mapping[str, pa.Table]:
    return {"mention_coordinate": parse_coordinates(inp.table("chunk"))}
```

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

## 14. No lock-in

Ports exist only where a second vendor is real. Formats are open: Parquet and GeoParquet, JSON, JSON Schema,
SQL, OCI, PMTiles or COG for tiles.

| Dependency | How we would leave | Effort |
|---|---|---|
| Hugging Face datasets (storage) | Change `MINETL_*_URL` to `s3://`, `r2://` or `gs://`; copy with `rclone` | hours, plus egress time |
| Hugging Face commit (publish) | Second `Publisher`: write files under a new prefix, then a conditional put of `manifest.json` | 1 day |
| Hugging Face Jobs (runtime) | Launch the same image elsewhere; one launch file per target | hours |
| CocoIndex (engine) | Replace `engine/` (about 150 lines): a loop over inputs that looks up published rows and writes staging files. Loses automatic deletion tracking, which a manifest diff replaces | 2 to 3 days |
| DuckDB (plan, compaction, views) | Views are SQL; compaction is a sort and a write, portable to pyarrow or Polars | 2 days |
| Docling (parser) | Second parser writing the same element facets; fallback already exists | 2 days, plus reparsing CPU |
| Embedding model | A catalogue value; a new model is a new facet version, built beside the old | CPU time only |
| Model provider (later) | The existing AI port (D161): one adapter per provider | 1 day per provider |
| Cloudflare (edge, consumer side) | Any CDN plus a small function; contracts are vendor-neutral | consumer's cost |
| GitHub (code, image registry) | Any git host; any OCI registry | hours |

Not abstracted, on purpose: Parquet, DuckDB SQL as the expression language, fsspec, Python.

## 15. Where this improves on the baseline

Each row holds or lowers time to the first proof, moving parts and running cost.

| Baseline | Proposal | Why better | Time / parts / cost |
|---|---|---|---|
| CocoIndex sources watch upstream; custom memo state per watermark kind | CocoIndex fetches each unit; the store is written by our commit (ADR 0009) | Its own memo resumes a fetch; partial runs cannot delete landed data; retry and politeness in one place | − / − / = |
| Separate test harness with recorded responses | A pin is a small raw store; replay is production with the transport off | One code path; `minetl pin` is `land` with a budget | − / − / = |
| New connectors and mapping engine | Wrap the existing `Connector`, `services/http` (D83 ladder) and `sources/harmonise` | Every existing source kind works on day one; old path deleted at cutover | − / − / = |
| Custom Parquet or HF target for CocoIndex | Staging files through the built-in file target, DuckDB compaction | No `TargetHandler`; deterministic files; sorted and sized per layout in one place | − / − / = |
| Coarse-H3 partitions for all facets | By source for base facets, by H3 for derived | One writer per file; licence per file; no cross-source rewrite | = / − / − |
| Lease store with compare-and-set | Advisory lease files; the check is in the publish commit | No conditional-write dependency; a stale runner cannot publish | = / − / = |
| `preview` as the cost estimate | `minetl plan`: SQL over the plan and published rows | Free, and correct for paid work | = / = / − |
| Licence namespaces (rejected by owner) | Licence per source in the catalogue, stamped in each file's metadata and the manifest; derived licence computed from inputs | One dataset; a consumer filters files by licence | = / − / = |
| `minetl serve` for claims and inline fills | No server; D1 intake later; fast lane | Nothing that must stay up | − / − / − |
| Global version in paths | None: the commit is the version (D174) | A breaking change rebuilds one facet, at the same path | = / = / − |
| Embedder through CocoIndex's wrapper | Tokenizer and embedder called directly in a batched producer | Token counts available; a static model needs no torch and can embed queries in a Worker or browser | − / = / − |

**Where the baseline is already best:** immutable snapshots with a pointer; content hashes that stop
cascades; fill rules as data being the only spenders; DuckDB SQL as the one expression language; one CLI.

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

## 17. Requirements traceability

| Owner requirement | Where |
|---|---|
| Two datasets, source and facets; source state in the source dataset | snapshots are that state, and the only one: §2 rule 4; NAMING §2 |
| Idempotent; as little durable state as possible beside the data; fault tolerance is asking again | §2 rule 4; §1a Recovery; NAMING §2 |
| Async ports, streaming by default, bounded scratch, local footprint accounted | §2b; §7; S1, S2 tests |
| Names: one clean pass, worked example, rules enforced | GLOSSARY.md, NAMING.md §1, EXAMPLE.md |
| No licence namespaces; another way | §15 row 8; ADR 0005 |
| Python daemon; TypeScript consumers with generated types | §2 (the runner: started by hand, exits when done), §13 |
| The ontology is derived from every source and the standards; today's lists are one input (2026-12-28, which overtakes "the current ontology is the facet schema") | `unify-layer` design §3 |
| Mapping, matching and execution of the layer above the sources | `unify-layer` design §4, §6, §10; they stand where §9 and this plan differ |
| Documents and report repositories are sources | §9; S4 |
| Mainstream libraries | §10 L rows; ADR 0003, 0006 |
| Lean tests; harness in the base adapter; pinned sample in seconds | §7 Harness; S1 |
| Dev on the iMac | §11; S3 |
| OpenSpec | `openspec/` |
| Documentation for an engineer joining cold; PRs update specs and docs | this folder; `openspec/config.yaml` rules |
| No lock-in; exit plan | §14 |
| One image, many targets, free-tier table | §11 |
| Edge contracts with conformance vectors | §13; NAMING §8; S1 |
| Interfaces and pseudocode; how things plug in | §7 |
| Documents in one pass; each artefact once; affinity; required/optional; parser evaluation | §9 |
| Source parameters, literal or SQL, recorded and validated | §8 |
| Beat the baseline | §15 |
| Where materialisation and serving run | §12 |
| Delta fetch, raw before snapshot, row hash, quarantine, hold | §2, §7 `land`; S7 |
| Rerun does nothing; a change reprocesses only dependants | §2 rule 2; S1 (pinned), S7 (live) |
| Leases, state save and restore, `run --where`, runners | later (`later-shared-work`); the publish check is in S2 |
| One commit per run; `minetl status` | §2 rule 3; S2; `status` in S7 |
| The commit is the version, no migration scripts | ADR 0004; D174 |
| Rules, claims, acceptance, lanes | later outlines; records reserved in NAMING §7 |
| Cells carry derivation and an absence reason | as `origin` (existing column, three values) and `missing`: §7 `Cell`; NAMING §6 |
| Blob links straight to Hugging Face | §12 |
| Pre-rendered pages on Hugging Face, no R2 | §12 |
| It should just work: setup, add, run, recovery, status, upkeep | §1a; tests in S2, S7, S8 |
| Inference cache and lessons | §16.4 |
| The data is the product: all content modelled and published; history kept; transient list | §2a |
| Source, facet and property cards from one definition; catalogue tables published | §2a; S2 |
| Parser and embedder behind ports; torch-free first, by measurement | §9; S3, S6 |
| Publisher's text first (D102); cheap path split from the slow one; companion resources | §9; S3 part A, S4 |
| Place names from OpenStreetMap; ODbL contained | §9; S5; `unify-layer` design §10 |
| Steps cut smaller, each something to look at | §4 |
| Container runtime on the iMac (Colima) | §4 |
| Model routing (D154) | §4; `openspec/config.yaml` |
| No queue, no broker, no service that must stay up, no second framework | §2, §12 |
| D83 ladder; a block stands unless the owner decides otherwise for that source (D175) | landing reuses `services/http` unchanged |
| Not reopened: prospect cutover, stope, print-on-demand, hero map | out of scope |
