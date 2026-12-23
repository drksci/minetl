# minetl: the platform

**Status:** governing, 2026-12-22 (D168). This is the closed list of places where minetl and its
consumers are extended. Every piece of work is a catalogue file, or one plug-in module behind one
of the ports below, or both. Work that needs anything else (a new package, a second client, an edit
to `core/` or to another plug-in) stops, and its pull request says which port was missing.
[ARCHITECTURE.md](ARCHITECTURE.md) says what minetl is and why; this document says how it is
extended. Where a branch or another document differs, this governs.

## 1. Invariants

1. **Raw and materialised** (D149). Raw is what a publisher served, byte for byte, addressed by
   SHA-256, only added to. Materialised is everything expressed through the ontology, rebuilt from
   raw plus a pinned catalogue, never edited by hand.
2. **Provenance per value** (D77, D163). Every value is a statement with `origin` (`source`,
   `derived`, `inferred`), source or facet, version, confidence and retrieval time. Nothing computed
   overwrites a `source` value; two sources that disagree are two statements.
3. **One idempotency key per unit of work**: a hash of what was asked, the inputs' hashes and the
   version of the code that answers. Extraction (entry hash, probe), facets (`inputs_id`), requests
   (kind, targets, params, handler version, input edition), renditions (source sha, target type,
   converter version) and model calls (`custom_id`) all use it. The same key is the same record:
   work is never done or paid for twice.
4. **Editions** (D94, D117). Publication is an immutable manifest of files and hashes; the only
   mutable thing is the pointer to the current one. A request's result is published in an edition
   or stored as a content-addressed artifact; nothing is returned that is not also stored.
5. **One address** (D158, D164). A thing is named by `urn:minetl:<kind>:<id>[@<edition>]`. Store
   paths, Hub paths and page slugs are derived from the URN by one function each
   (`publish/layout.py`, `slug()`); nothing writes a path or a slug by hand.
6. **Supporting data lives in minetl.** Anything a second consumer could use (places, gazetteers,
   boundaries, distances, indexes, documents, renditions, analyses) is a source, a facet or a
   published artefact of minetl. A consumer holds presentation only: page rules, wording, layout,
   ranking for one reader, and its own derived files built from an edition.
7. **minetl knows no consumer.** No consumer name appears in `src/minetl` or in a data-service
   route. Consumers reach minetl through the data service only (service binding or HTTP), never
   the Hub directly, and never through a shared library.
8. **No compatibility layers.** No alias, redirect, shim, fallback path or second form of a thing.
   A superseded form is deleted in the pull request that supersedes it.
9. **One of each.** One HTTP client, one facet runner, one request engine, one usage ledger, one
   store layout, one Hub client, one model client, one slug function. A second is a defect.
10. **Source ids are data.** No source id, publisher name or host name appears in Python or
    TypeScript outside tests. What differs between sources is in the catalogue.

## 2. Layers and the dependency rule

A package imports only packages of strictly lower rank. `tests/minetl/test_minetl_architecture.py`
holds the table; a new package is added to it or the test fails.

| Rank | Package | Holds |
|---|---|---|
| 0 | `core` | ids, the value model, errors, editions, canonical JSON and Parquet writing, and the ports everything is handed: `HttpClient`, `ObjectStore`, telemetry (`emit`, `span`, `UsageSink`, `Budget`) |
| 1 | `services` | the only code that talks to the outside: `http`, `hf`, `claude`, `search`, `browser` |
| 2 | `connectors`, `checks`, `policy`, `publish`, `cards`, `usage` | one module per plug-in; the store, layout and edition; the ledger, price book and budget |
| 3 | `sources`, `registry`, `facets` | catalogue loading, the mapping interpreter, extraction; identity; the facet runner and executors |
| 4 | `requests` | the request engine, its handlers, renditions |
| 5 | `jobs` | composition roots: ports wired once (`jobs/wiring.py`), nothing imports them; `cli` calls only `jobs` |

The rebuild (D173, `docs/minetl/rebuild/PLAN.md` section 2) adds seven packages beside these, ranked in the same
test: `contracts` 0, `store` 1, `landing` 3, `producers` 4, `engine` 5 (the only one that imports CocoIndex),
`runner` 6, `harness` 7. They import the frozen `core`, `services`, `connectors`, `sources` and `registry` and change
none of them.

Outside Python: `apps/minetl` (the Worker: page and data service; `src/data/` imports nothing from
the page code) reads only published editions; `drksci/prospect` and stope call only the data
service. Types cross a boundary as JSON Schema published in the edition (`schemas/`), from which
each side generates its own; no hand-written copy of another layer's shape.

Fixed, not extension points: the **Gate** (one policy, `redistribute` and sensitivity, it only
narrows), the **Jobs** (`minetl-ingest`, `minetl-enrich`, `minetl-weather`; each is a schedule over
the same request handlers), the **registry** (identity is one rule set, HARMONISE.md), and
CocoIndex as the engine (D116).

## 3. Extension points

Thirteen. For each: the port, the declaration, where the plug-in lives, an example.

### 3.1 Source

A catalogue entry and nothing else. Port: `sources/ports.py::Source`; model `SourceEntry`.

```yaml
# catalog/sources/au.yaml
au_qld_minocc:
  title: Queensland Mines and Mineral Occurrences (MINOCC)
  publisher: …            # with country, admin1
  kind: arcgis            # a connector kind (3.2): a protocol, never a source
  url: https://…/MapServer/12
  options: {page_size: 2000, geometry: point}   # the connector kind's own keys, validated by its model
  native_id: site_no
  priority: 20            # lower outranks in the registry view
  cadence: weekly
  licence: CC-BY-4.0      # with licence_url, attribution, redistribute, licence_evidence
  admission: {max_row_drop: 0.10, min_in_bbox: 0.99}
```

Several layers or files of one publication are one entry with `options.layers` or `options.files`,
not one entry and one code path each. Reference data (streams, boundaries, gazetteers, weather) is
a source like any other (D142); so is a document index.

### 3.2 Connector kind

One module per **protocol**, `connectors/<kind>.py`, registered with `@connector("<kind>")`.
Port (`connectors/ports.py`):

```python
class Connector(Protocol):
    def probe(self) -> Probe: ...              # cheap: did it change
    def count(self) -> int | None: ...
    def pages(self) -> Iterator[Page]: ...      # bodies as served: this is raw
    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]: ...   # raw -> source-layer tables
class Options(BaseModel): ...                   # the kind's keys under `options:`
```

`sources/extract.py` looks the kind up in the registry and imports no connector. A source has one or
more named tables (`decode` returns them); extraction, admission, last-good and the memo key work per
source over all its tables, once, in `extract.py`. Geometry is one column, `geometry_wkb` (WKB in
the entry's `crs`), whatever the kind. Kinds: `arcgis`,
`arcgis_image` (an ImageServer read as native-resolution windows, captured by `minetl capture`, no tables),
`wfs`, `ogc_api`, `ckan`, `file`. `file` is any downloadable file or set of files, with
`options.format` naming its decoder (`mdb`, `csv`, `shp`, `gpkg`, `pdf`, …; `options.archive: zip`).
How bytes arrive is not a kind: every connector fetches through the one `HttpClient`, which applies
the access ladder of D83 (plain, alternate URL, headless browser, a pinned copy staged in
`minetl-ops/staged/` by SHA-256) from `catalog/minetl/fetch.yaml`. So there is no `staged`,
`hub_staged`, `csv_zip`, `arcgis_gappy` or per-source connector: those are `file` with a format, a
ladder rung, or an option.
The browser rung has two adapters (`services/browser.py`). The current pipeline starts one browser for one download. The
rebuild's commands keep one for the run, with an in-memory session for each host, give it the address with its query, and
record in the snapshot which step answered; `probe` has neither.
A host that serves only some networks is declared in `fetch.yaml`: `hosts:` gives its headers (an ordinary browser
User-Agent, `Accept-Language`) and the named `runtime` its paths need, and `runtimes:` says how to reach that
machine. `minetl run-on <runtime> <command>` syncs the tree to it over ssh and runs the command there, so the whole
Job runs on that network (no request is tunnelled); the client refuses such a URL anywhere else, saying where to run.
The bytes of a URL with no catalogue behind it are staged by the `url.fetch` request (`requests/handlers/url_fetch.py`):
content-addressed, always private under `minetl-ops/private/`, with a record (URL, rung, ladder log, hash, size) at
`fetched/by-url/<sha256 of the URL>.json`. `geoscience.data.qld.gov.au` pages and downloads answer 403 outside
Australia (an AWS load balancer rule, not a bot check: from an Australian address a plain request is redirected to a
presigned S3 URL, no cookie or browser), so they run on `home-imac-01`.

### 3.3 Mapping

`catalog/mappings/<source_id>.yaml` (format 2) plus `catalog/crosswalks/<source>.<field>.sssom.tsv`
and the vocabularies in `catalog/ontology/`. One interpreter, `sources/harmonise.py`, turns
source-layer tables into statements (HARMONISE.md). A mapping names **rules** by id and version
(`dimensions_v1`, `text_join_v1`); a rule is one pure function registered with `@rule("<id>", version)`
in `sources/rules/`. A document index, a feature layer and a register all map this way: there is no
second mapping interpreter.

```yaml
format: 2
product: au_qld_minocc_db
namespaces: {au_qld_minocc: {kind: site, native_id: SITE_NO, normalise: int_text}}
crosswalks: {mine_status: au_qld_minocc.mine_status}
tables:
  Location:
    columns:
      WORK_EXTENT: {attribute: depth_m, rule: dimensions_v1, args: {axis: depth}}
```

### 3.4 Facet

Everything computed from the data (D151). Declaration: `catalog/minetl/facets/<group>/<id>.yaml`,
model `facets/spec.py::FacetSpec`. Plug-in: an executor, one function registered with
`@executor(kind, name)` in `facets/<group>/`, kind one of `rule`, `gis`, `library`, `api`, `infer`,
tried in that order (D134). One runner, `facets/runner.py`: validates, orders by `depends_on`,
memoises on `inputs_id`, stamps provenance, writes one table or nothing.

```yaml
id: nearest_towns
group: geo
version: "1"
subject: site
inputs:
  - {name: sites, table: registry/sites}
  - {name: places, source: au_ga_gazetteer}
executors:
  - {kind: gis, name: nearest, params: {to: places, k: 5, max_km: 100}}
outputs: {table: nearest_places, key: [site_id, place_id], columns: {distance_km: float, bearing: string}}
budget: {level: null}      # a level of budgets.yaml when the facet spends
```

An `api` executor calls out only through `services/` and only for what ingestion could not have
fetched as a source (D142). An `infer` executor calls only `services/claude.py` (adapters `batch`
and `session`, D161). Linking documents, places or records to sites is a facet, not a module of its own.

### 3.5 Check

Port `checks/ports.py::Check` (`run(inputs) -> list[Finding]`, read-only). Declared in
`catalog/minetl/checks.yaml` with its level (`admission`, `schema`, `edition`) and thresholds; one
module `checks/<name>.py` registered with `@check("<name>")`. A `fail` quarantines a source or holds an
edition; a check never fixes anything.

```yaml
checks:
  - {id: row-drop, level: admission, params: {max: 0.10}}
  - {id: mapping-columns-present, level: schema}
```

### 3.6 Request handler

Anything outside the scheduled scope is a **request**: fetch a document, run facets for a site,
build a rendition, backfill a source, analyse, research. Port `requests/ports.py::Handler`:

```python
class Handler(Protocol):
    kind: str            # "document.fetch", "facet.run", "rendition.build", "source.backfill", …
    version: str         # in the idempotency key
    def validate(self, spec: RequestSpec) -> None: ...
    def estimate(self, spec: RequestSpec, ctx: Context) -> Estimate: ...   # free, no side effects
    def run(self, spec: RequestSpec, ctx: Context) -> HandlerResult: ...   # idempotent
```

One module `requests/handlers/<kind>.py`, registered in `jobs/wiring.py`. One engine
(`requests/engine.py`): submit is idempotent, a dry run returns the estimate, the budget is checked
against the ledger, state moves `queued → running → succeeded | failed | held | cancelled`,
sub-requests roll up, a callback is notified. The record is `urn:minetl:request:<hash>` in
`minetl-ops/requests/`. **The scheduled Jobs submit the same requests**, so scheduled and on-demand
work share one path and one result. A handler does no HTTP, pricing or storing of its own: it uses
`Context` (stores, progress, budget, `submit`) and the other ports.

```
POST /dossier/minetl/data/v1/requests
{"kind": "facet.run", "targets": ["urn:minetl:site:av7mt7wmsc"],
 "params": {"facets": ["workings/workings-from-documents"]}, "budget_usd": 0.50, "dry_run": true}
```

### 3.7 Rendition converter

One artifact, many representations, chosen by HTTP content negotiation (`Accept`, or `?format=` for
links; 406 when unsupported; 202 with the request's URL while it is built). Port
`requests/renditions.py::Converter`:

```python
class Converter(Protocol):
    sources: frozenset[str]    # media types it reads
    target: str                # the media type it writes
    version: str
    def convert(self, data: bytes, source_media_type: str) -> bytes: ...   # pure
```

One class in `requests/converters/<name>.py`, registered in the converter registry. A rendition is
built once by the `rendition.build` handler, keyed by source sha, target and version, and stored
beside its original. Example: `pdf_text` (`application/pdf` → `text/plain`, over `pypdf`).

### 3.8 Store

Two ports, by what the Hub offers, and one layout.

| Port | Is | Adapters | Holds |
|---|---|---|---|
| `publish/ports.py::Repository` | a versioned dataset: commit-if-parent, tag, read at a revision | `services/hf.py::HfRepo`; the Hub fake | everything an edition names |
| `core/objects.py::ObjectStore` | a bucket: `get`, `put(overwrite=False)`, `exists`, `list` | local directory; Hub bucket | originals and renditions by SHA-256 (public bucket), requests, ledger, traces, leases, staged inputs (`minetl-ops`) |

`publish/ports.py::Store` addresses both by URN through `publish/layout.py`, the only place a path
is built. Writes are content-addressed; different bytes at an existing address is
`StoreConflictError`. A new dataset or bucket is a line in `catalog/minetl/publish.yaml`; a new
backend is one adapter of one of the two ports.

```yaml
# catalog/minetl/publish.yaml
datasets: {registry: drksci/minetl, sources: drksci/minetl-sources, documents: drksci/minetl-documents}
buckets:  {originals: drksci/minetl, ops: drksci/minetl-ops}
kinds:    {registry: materialised, sources: raw, documents: materialised}
```

### Request outputs → next edition

An on-demand request that writes a request-only derived table (today `derived/terrain/site-scene-enhanced`, the model-derived
3D workings) leaves it under the request's working root. `minetl results-push --root <root> --table <table urn> --request
<request urn> --facet <facet id>` sends that file and one manifest to the blob store `drksci/minetl-documents` in one
commit, idempotently (the same bytes write nothing). Paths are built only by `publish/layout.py`:
`results/<table folder>/<request id>.parquet` (for example `results/facets/terrain/site-scene-enhanced/<id>.parquet`) and
`results/manifests/<table folder>/<request id>.json`, one per table a request wrote (request URN, facet id, table URN, site ids, sha256, created_at). `is_managed`
excludes `results/`, and the blob store is no edition dataset, so no edition publish lists, rewrites or deletes them.

The weekly Job declares the tables to read in `results:` of `catalog/minetl/publish.yaml`. Before the facets stage it reads
every manifest of each table, keeps the newest row of each `site_id` across requests (by `created_at`), and writes the
merge at the table's root path in its home, where the facet reads it as an optional input. The run notes say how many sites
came from how many requests. Request outputs reach an edition's tables through a facet that reads them, or, for a table
also listed in `results.publish`, as themselves: the Job publishes the merged file as `urn:minetl:table:<table>` in
`drksci/minetl-derived`, resting on every published source, and publishes nothing for it while no request has output.
Today that is `derived/dossier/site-dossier` (`facets/dossier/site-dossier/`, one row a site: `site_id`, `schema`
`minetl.site_dossier/1`, `sections`, `document` as JSON text, and the runner's stamps), which the atlas reads, and
`derived/dossier/dossier-prints` (the posters' rows, docs/minetl/PRINTS.md).

### 3.9 Usage ledger and tracing

One mechanism for cost, budgets and traces. Code that uses anything metered calls
`core.telemetry.emit(meter, quantity, unit, model=…)` inside a `span(...)`; it never prices,
counts or caps on its own. OpenTelemetry carries the trace (`traceparent` passes to sub-requests,
Jobs and the Worker); spans and usage events are appended as Parquet to `minetl-ops` (no paid
backend). `usage/ledger.py` prices each event from the price book; `usage/budget.py` answers
`authorise(level, estimate)` from the ledger's totals. The run record, a request's `usage`, and
COSTS.md are all read from the ledger.

Extension: a **meter** is a row in `catalog/minetl/prices.yaml`; a **cap** is a row in
`catalog/minetl/budgets.yaml`. A meter with no price is recorded unpriced, never guessed.

```yaml
# prices.yaml
version: "2026-12-22.1"
prices:
  - {meter: ai.input_tokens, model: claude-sonnet-5-5, per: 1000000, usd: 3.00}
  - {meter: http.request, per: 1, usd: 0}
# budgets.yaml
budgets:
  model:  {unit: usd, per_run: 2.0, per_month: 10.0}
  search: {unit: queries, per_run: 200, per_month: 2000}
consumers:
  prospect: {on_demand_usd_per_month: 5.0, requests_per_minute: 10}
```

### 3.10 Card and manifest generator

Everything the edge reads is a JSON artefact a Job writes from the edition (DELIVERY.md section 4):
cards, site-card shards, points, aggregates, name and grid indexes, the status manifest. Port
(`cards/ports.py`):

```python
class Artefact(Protocol):
    name: str                    # "site-cards", "points", "aggregates"
    schema: str                  # schemas/<name>.schema.json, published in the edition
    def build(self, edition: EditionInputs) -> Mapping[str, bytes]: ...   # path -> canonical JSON; deterministic
```

One module `cards/<name>.py`, listed under `artefacts:` in `publish.yaml`. The README of a dataset
and its page are two renderings of the same card data (D156); a number on any page comes from an
artefact, never from the edge.

### 3.11 Data service endpoint

The one way in for every consumer (DELIVERY.md; D167). One route module
`apps/minetl/src/data/routes/<name>.ts` exporting its path, parameters schema, response schema
(a `schemas/` name), cache rule and handler; the OpenAPI document at `/data/v1/openapi.json` and the
`DataService` binding's methods are generated from the route table. A handler reads artefacts and
byte ranges only: no Parquet, no scan, no consumer-specific branch.

```ts
export const route = defineRoute({
  path: "/sites/:id", params: SiteParams, response: "site-card",
  cache: "current",                                  // or "immutable", "none"
  handler: ({ id }, env) => readShard(env, "cards/sites", bucketOf(id), id),
});
```

Consumers: `/dossier/minetl` pages, `drksci-prospect` and `drksci-stope` by service binding,
anyone by HTTP. Stope's MCP server is stope's own and wraps these endpoints; minetl serves no MCP.

### 3.12 Consumer page type

In a consumer, a kind of page is a declaration, not a route or a component. In prospect:
`atlas/catalog/pages.yaml`, executed by one generator (the atlas build, over the tables an edition
publishes, listed under `contract:`) and laid out by one renderer from stock blocks.

```yaml
contract:
  site_places: [site_id, place_id, distance_km, bearing_deg]     # published by minetl's geo facets
types:
  - id: commodity-near-town
    entities: select … as key, … as name      # one row per candidate page
    members:  select key, site_id, distance_km, bearing_deg from …
    min_sites: 12
    min_substantial: 3
    slug: "{commodity}-{town}"
    headline: "{{n}} {{commodity}} sites within {{r}} km of {{town}}"
    indexable: [{sites: 12, with_substance: 3}]
    up: [town, commodity]
```

A page type that needs data minetl does not publish is first a source, a facet or an artefact in
minetl (invariant 6), then a column under `contract:` and a line here. The consumer computes no
geography, keeps no gazetteer and copies no vocabulary.

### 3.13 Site dossier

Every site's dossier is made by one workflow over one template; what differs between sites is data. Nothing in it
names a site, a source or a publisher.

| Part | Is | Lives in |
|---|---|---|
| Template | the stages, the sites a model may read (`sites`), the QA thresholds (`qa`), the tables pushed on success (`push`) | `catalog/minetl/dossier.yaml` |
| Request | `dossier.build`: runs the stages in order; a stage is facets, `fetch`, `figures`, `prints`, `private`, `scene` or `results` | `requests/handlers/dossier_build.py` |
| Facets | group `dossier`, request-only (`REQUEST_GROUPS`); procedural sections are `rule`, model-read ones `infer:work_item` | `catalog/minetl/facets/dossier/`, `facets/dossier/` |
| Infer kind | one versioned prompt with its answer schema; the generic executor `infer:work_item` asks it | `catalog/minetl/prompts/dossier/<kind>.yaml` |
| Site overrides | a reviewer's documents to include or exclude, plans to hold, tie hints, ground marks, aliases, notes, QA thresholds; read only through the rule facet `dossier/site_overrides`, which stages bind as an input | `catalog/dossier/sites/<site id>.yaml`, schema `catalog/minetl/schemas/site_overrides.schema.json` |
| QA gates | `dossier/qa`, pass, warn or hold per site; a held site is not published (`hold:` on `scene` and `results`) | `facets/dossier/qa.py` |
| Workflow | `minetl dossier run / items / answer / status`: one runner a root (a lock), re-entrant, pushes and verifies on success; `run --chunk N` is one request per N sites, in rank order | `jobs/dossier.py`, runbook `DOSSIER-RUNBOOK.md` |

A work item's answer is validated by one function, `services/claude.py::conform` (the full schema with
`reasoning_summary`, over-long strings trimmed to their `maxLength`), for every adapter and for `minetl dossier answer`.
Answers are cached by `custom_id`, a hash of the subject, the item's input, the prompt version and its pictures: a
rerun asks only the items whose input changed. A context a reviewer may add to a question is declared
`omit_empty: true`, so a site with no override is asked exactly as before.

A site's group `members` (another site a reviewer folds into its dossier, with a reason) are read by every stage, not
only for their documents (`facets/dossier/members.py`). The request still runs the lead alone: a facet binds the whole
`registry/sites` as `registry` beside the scoped `sites`, and finds each member's row and where it lies from the lead
(metres east and north, distance and bearing). A model work item declares `members: {overrides, registry, contexts,
tag}`: when the site has members its question gains a `members` list, each member with its registry row and the
named `record_*` contexts matched to its own record, every row tagged with `member_site_id`, distance and bearing; the
system prompt gains one fixed note and the answer arrays named in `tag` an optional `site_id`, so an opening or
element read from a member keeps its id through the dossier and the scene. A site with no members is asked exactly
as before, with the same cache key, so no prompt version changes for it. Placement takes `site_point:<member>` and
the members' recorded openings as tie targets, the surface chips draw the members' positions and openings, and the
dossier lists the group (`group`: lead, then each member with name, id, distance, bearing and reason).

## 4. How to add X

These are the only steps. Each ends with the fast tests and, where a metered service is touched,
the COSTS.md row.

| To add | Steps |
|---|---|
| **A source** of an existing kind | 1. entry in `catalog/sources/<cc>.yaml` with licence evidence. 2. `catalog/mappings/<source_id>.yaml` and any crosswalks. 3. a fixture page under `tests/fixtures/<source_id>/` and the expected row counts. No Python. |
| **A connector kind** | 1. confirm it is a protocol no kind covers (a new file format is a decoder of `file`). 2. `connectors/<kind>.py`: `Options`, the connector, `@connector`. 3. the connector contract test parametrised with it. Nothing in `sources/`, `cli` or `core` changes. |
| **A mapping rule** | 1. one pure function in `sources/rules/` with `@rule(id, version)`. 2. a golden test. 3. name it in the mapping. A changed behaviour is a new version, never an edit. |
| **A facet** | 1. `catalog/minetl/facets/<group>/<id>.yaml`. 2. if no registered executor fits, one function with `@executor`. 3. samples in the file (they are its test). 4. if it spends, a `budget.level`. Inputs it lacks are added as sources first. |
| **A check** | 1. `checks/<name>.py` with `@check`. 2. a line in `checks.yaml`. 3. one passing and one failing fixture. |
| **A request kind** | 1. `requests/handlers/<kind>.py` implementing `Handler`. 2. register it in `jobs/wiring.py`. 3. the handler contract test (estimate has no side effects; a second run is a hit). No new CLI command: `minetl request submit <kind>` already runs it. |
| **A rendition** | 1. one `Converter` in `requests/converters/`. 2. register it. 3. a golden file. |
| **A dataset or bucket** | 1. a line in `publish.yaml`. 2. its layout rule in `publish/layout.py` only if it holds a new URN kind (then IDENTIFIERS.md too). |
| **A storage backend** | 1. one adapter of `Repository` or `ObjectStore`. 2. the store contract test. |
| **A meter or a cap** | 1. a row in `prices.yaml` or `budgets.yaml`. 2. `emit` at the one call site in `services/`. 3. the COSTS.md row. |
| **A published artefact** | 1. `cards/<name>.py` implementing `Artefact`. 2. `schemas/<name>.schema.json`. 3. a line under `artefacts:` in `publish.yaml`. 4. a golden file. |
| **A data-service endpoint** | 1. `apps/minetl/src/data/routes/<name>.ts` with `defineRoute`. 2. the artefact it reads exists (else add that first). 3. a route test. OpenAPI and the binding follow from the table. |
| **A page type** (consumer) | 1. an entry under `types:` in the consumer's `pages.yaml`. 2. any new column under `contract:`, published by minetl first. 3. a new block only if no stock block fits, as a shadcn/ui composition. 4. a fixture page. |
| **A dossier stage** | 1. an entry under `stages:` in `dossier.yaml`: `facets:` (run in order, each stage only its own) or one of the handler's stage kinds. 2. a new stage kind only if none fits, as one method of `DossierBuildHandler` with a unit test. 3. keep stage ids and table paths stable: a live request resumes by them. 4. the end-to-end test (`tests/minetl/test_dossier_e2e.py`) still passes. |
| **A dossier infer kind** | 1. `catalog/minetl/prompts/dossier/<kind>.yaml` (`id`, `version`, `system`, `schema`, `max_tokens`). 2. `catalog/minetl/facets/dossier/<kind>.yaml` with the `infer:work_item` executor, its `context` and `attachments`, `columns_from: dossier_section`. 3. the facet in a stage. 4. a canned answer in the end-to-end test. A changed prompt is a new `version`; it asks every item again, so bump it only when the question changes. |
| **A site override** | 1. edit `catalog/dossier/sites/<site id>.yaml` (the schema validates it). 2. a new key only with a schema property, a `kind` in `facets/dossier/overrides.py` and the facet that applies it reading the table. 3. `minetl dossier run` again: the override is part of the request's key, so it is a new request whose unchanged steps are cache hits. |
| **A consumer** | 1. a service binding to `DataService`. 2. a bearer token and a row under `consumers:` in `budgets.yaml` if it submits requests. Nothing in minetl names it otherwise. |

**Not allowed without a decision:** a new top-level package in `src/minetl`; a module, class,
command or connector named after a source, a publisher or a consumer; a `fetch`, retry, sleep,
cache, counter or price outside `services/` and `usage/`; a CLI command per source or per dataset;
a second copy of a type, vocabulary or id rule; a decision number taken in a branch (the lead
numbers decisions at merge).
