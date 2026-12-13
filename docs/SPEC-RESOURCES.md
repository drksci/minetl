# Live resources and artifacts

Status: specified, not built (owner direction 2026-12-13; DECISIONS D46, D47). The source
registry itself, with every source checked live, is [SOURCES-REGISTRY.md](SOURCES-REGISTRY.md).

## 1. Two kinds of thing

| | **Live resource** | **Artifact** |
|---|---|---|
| What | a service someone else runs: WMS, WMTS, WFS, WCS, ArcGIS REST, STAC, XYZ tiles, a REST API | bytes we hold: source data files, documents, maps, plans, images, and everything we compute from them |
| Examples | national geophysics grids, cadastre, tenure, surface geology, hydrology, climate | bronze, silver and gold tables; report PDFs; extracted plans; imagery chips; OCR text; embeddings; terrain metrics; cards; the queue and this registry |
| Stored on Hugging Face | **no**: only a record describing it | **yes**, with checksum and provenance; the licence gate picks public or private |
| Id | `ama://resource/<jurisdiction>/<custodian>/<name>` | `ama://artifact/sha256/<hex>`, pointed at from a logical id (`ama://doc/…`, a table row) |
| Reached through | our pipelines' adapters; never a public API (section 3) | the storage port (SPEC-HF section 3) |

The rule for analysis: a per-site job asks a live resource only for the window it needs,
when it needs it, and stores **the derived result**, never the source layer, with the
resource id, the exact request parameters, the capabilities hash and the date in the run
record. Imagery chips (SPEC-IMAGERY) and the site datasets we already ingest are
artifacts because we deliberately take a copy under an open licence.

## 2. Resource record

`catalog/resources/<jurisdiction>.yaml`, one entry per resource, published as the table
`resources` in `drksci/ama`:

| Field | Meaning |
|---|---|
| `id` | the `ama://resource/…` id |
| `title`, `custodian`, `jurisdiction`, `theme` | what and whose; `theme` is one of the registry groups |
| `endpoint`, `protocol`, `layers`, `crs`, `formats` | how to call it |
| `auth` | `none`, `key` (name of our secret, never the value) or `login` (not usable) |
| `licence`, `licence_url`, `licence_evidence`, `attribution` | as for sources; `licence_evidence` is `confirmed`, `inferred` or `unread` |
| `terms` | what the terms say about caching, bulk requests and rate limits, with the URL |
| `sensitivity` | `none`, `privacy`, `cultural`, `safety`; anything but `none` is never proxied to the public |
| `capabilities_hash`, `capabilities_checked` | hash and date of the last GetCapabilities or service-root document |
| `health`, `health_checked` | `ok`, `degraded`, `down`, `blocked` from the scheduled check |
| `used_by`, `priority` | products that use it; `now`, `next`, `later` |
| `adapter`, `status` | adapter kind; `exists`, `planned`, `blocked`, `rejected` with the reason |
| `snapshot` | null, or the artifact id, date and reason of an archived copy (section 4) |

A scheduled Action re-fetches each capabilities document weekly, updates the hash, health
and dates, and opens an issue when a resource changes or goes down. A changed hash is how
we learn a layer was renamed before a map breaks.

## 3. Reaching live resources (internal plumbing only)

**AMA and Goldspur are a public website and index, not a service** (owner, DECISIONS
D61): no public API, no query endpoints for third parties, no accounts or keys, no
client library. People get static pages, the explorer, and downloadable files.

So "the proxy" is not a product. Live resources are reached in two ways only:

1. **By our build and pipelines**, through the resource adapters, from GitHub Actions.
   Nothing public is involved.
2. **By our own pages, only where an overlay cannot be shipped as a file.** The first
   choice for any map overlay is a static artifact we are licensed to hold (PMTiles, a
   cloud-optimised raster) served with the site. Where the licence allows display but
   not a copy, a narrow same-origin pass-through may serve tiles or images for that one
   registered layer: fixed request shapes, our origins only, no free-form parameters, no
   documentation, no listing. It refuses everything else.

Either way the rules of the registry hold: caching only as far as the source's terms
allow, a descriptive user agent, attribution shown with the layer, keys never sent to
the browser, sensitive and unread-licence resources never shown publicly, and Mapbox
never proxied (D39). Swapping or adding a fallback for a resource is a registry edit.

## 4. Snapshots

A live resource may be archived as an artifact **only** when all of these hold, and the
record says which reason applied:

1. the licence allows a copy (`licence_evidence: confirmed` and redistribution, or a
   private copy the licence permits);
2. one of: the source has announced it is being withdrawn; a **published** map or book
   depends on it and must be reproducible (then only the window used); or the service is
   too unreliable for a scheduled job and its terms permit a mirror;
3. the snapshot is the smallest that serves the reason, is recorded with date, request
   and capabilities hash, and goes through the licence gate like any artifact.

Convenience is not a reason. A snapshot never replaces the live record; the record keeps
both.

## 5. The acquisition queue

Documents and maps are acquired for **every** site, in descending order of interest
(owner direction; replaces the Palmer River pilot). One queue, one row per
`(ama_id, system)`:

| Column | Meaning |
|---|---|
| `ama_id`, `system` | the site and the document system (`ama://source/au-qld/qdex`, …) |
| `tier`, `score`, `interest_analysis_id` | from SPEC-INTEREST, with the version used, so a re-sort is traceable |
| `jurisdiction_rank` | the state order below |
| `priority` | derived: `(tier, jurisdiction_rank, -score, ama_id)`; lower sorts first |
| `status` | `queued`, `blocked_no_adapter`, `blocked_licence`, `fetching`, `fetched`, `extracted`, `classified`, `linked`, `failed` |
| `reason`, `attempts`, `next_attempt_after` | for `blocked_*` and `failed`; backoff doubles from one hour |
| `documents_found`, `maps_found` | filled as stages complete |

- The queue is the table `acquisition_queue` in `drksci/ama-documents`, written at the
  end of each batch in one commit, so it survives restarts. Per-item timestamps live in
  run records, not in the table.
- **Order.** All tier 1 first, then tier 2, and so on. Within a tier, states are taken
  in the order of `jurisdiction_rank`: Queensland first (owner), then by tier-1 site
  count among states whose adapter exists. With the prototype tiers that is QLD
  (1,022), VIC (502), NT (228), SA (225), then WA, NSW and the national layer, which
  have no size data and so no trustworthy tiers yet. Recorded in D47; re-derived when
  interest is calibrated.
- A site whose state has no adapter is `blocked_no_adapter` and keeps its place; nothing
  is reordered around it. Adapters are built in the order the queue needs them: QDEX first.
- **Politeness.** One worker per portal, a per-portal request rate from its terms or
  robots rules (default one request every two seconds), conditional requests
  (`If-Modified-Since`, ETag), a cache of what was already fetched, and parallelism
  across portals only.
- Batches run as scheduled Actions with a time and request budget; GPU steps run as
  Hugging Face Jobs. Each batch appends to a progress table by tier and state, and the
  first batches report throughput and cost per 1,000 documents.
- Until interest is calibrated the prototype tiers are used and the queue is re-sorted
  when calibration lands; work already done is kept.

## 6. Document-source port

One adapter per document system, registered like fetchers:

```python
class DocumentSource(Protocol):
    id: str                                   # ama://source/au-qld/qdex
    def find(self, site: SiteRef) -> Iterable[DocumentRef]: ...     # by state site id, tenement, name and location
    def describe(self, ref: DocumentRef) -> DocumentRecord: ...     # title, year, authors, licence, files
    def fetch(self, file: FileRef) -> bytes: ...                    # one file, politely
```

Every fetched file gets a provenance row: logical id, the publisher's URL, HTTP validators,
size, sha256, licence and evidence, and how it was linked to the site (shared id, tenement,
or name match with a score). The per-state survey of systems, access and licences is in
[SOURCES-REGISTRY.md](SOURCES-REGISTRY.md) section 2.
