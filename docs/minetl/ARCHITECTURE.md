# minetl: architecture

**Status:** design, 2026-12-21; slice 1 is built. This is the single description of minetl. Where
[PIPELINE.md](PIPELINE.md) differs, this document governs; PIPELINE is the detailed
reference for the parts this document names. **How minetl is extended (the ports, the catalogue
formats, the layer ranks, the only steps for adding anything) is [PLATFORM.md](PLATFORM.md), which
governs for those.** Delivery to consumers is [DELIVERY.md](DELIVERY.md). Names and permalinks are in
[IDENTIFIERS.md](IDENTIFIERS.md). Decisions are in [DECISIONS.md](../DECISIONS.md); the
order of work is [BACKLOG.md](../BACKLOG.md). Marks: [T] tested or read from the source on the date
given, [R] read in documentation, [U] not verified.

## 1. Purpose and scope

**minetl is a data product.** It takes open government data about mine sites, keeps what was
published exactly as it was published, and expresses it through one ontology as tables that anyone
can read from Hugging Face. It is run by scheduled Jobs, and it has one site,
`drksci.com/dossier/minetl`, a Worker that shows its status and what it holds by reading the Hub.
(D152, D153, D157)

**What it is not.** It is not the AMA site or explorer. **AMA is deprecated and removed** (owner, 2026-12-21: "leave AMA, it is deprecated"): it gets no
further development, its site keeps serving as it is, and minetl is the product. The repository is
`drksci/minetl` (renamed from `drksci/ama` on 2026-12-21; GitHub redirects the old URLs), and AMA's
last state is the annotated tag `ama-final`. (D153, D162)

**The boundary with AMA.** None. The only interface of minetl is the published edition: `editions/current.json` in
`drksci/minetl` names an immutable set of files with their schemas and hashes. Site identifiers keep
the form of IDENTIFIERS.md. Whether AMA's site or explorer is later reused as a consumer of minetl is undecided and not designed.

```mermaid
flowchart LR
  pub[Publishers: state and national agencies, catalogues, weather services] -->|plain requests| M
  subgraph M[minetl]
    jobs[Scheduled Jobs on Hugging Face]
  end
  M -->|editions| hub[(Hugging Face: datasets and buckets)]
  hub --> readers[Readers: people, DuckDB, the dataset viewer]
  hub -->|read on request, cached by commit| page[drksci.com/dossier/minetl: a Cloudflare Worker]
  claude[Claude API] <-->|inferred values only| M
```

## 2. The model: raw and materialised (D149)

Everything minetl stores is one of two kinds.

- **Raw**: what a publisher served, byte for byte, immutable, addressed by hash. It is the evidence.
- **Materialised**: everything expressed through the ontology. It carries ontology terms, provenance
  and confidence (D77), and is reproducible from raw plus a pinned catalogue version.

Three rules follow, and the rest of the design is these rules applied.

1. Raw is only added to. Materialised is never edited by hand, only rebuilt.
2. A value is `source`, `derived` or `inferred`, in separate columns, and nothing computed ever
   overwrites a `source` value. (D77, D125, D145)
3. An **edition** is the unit of publication: a manifest naming files, hashes, schema versions, the
   catalogue version and the code version. Readers follow `editions/current.json`. (D94, D117)

```mermaid
flowchart LR
  S[Source: catalogue entry] --> C[Connector] --> RAW[(raw: source layer, originals)]
  RAW --> H[harmonise: mappings, vocabularies] --> HAR[(harmonised)]
  HAR --> R[registry: identity, aliases] --> REG[(registry)]
  RAW & HAR & REG --> F[Facets, in dependency order] --> DER[(derived: facet tables)]
  F -->|candidates| ACQ[acquire originals] --> RAW
  HAR & REG & DER --> K[Checks] --> G[Gate] --> E[Edition] --> HUB[(Hugging Face)]
  E --> ST[status, cards, page]
```

## 3. The estate (D113, D149, D153)

One naming rule: the product's name is the root, a plural noun says what is inside, folders are
`<table>/<country>/<admin1>` or `<table>/<source_id>`, never `key=value`.

| Id | Type | Kind | Holds | Visibility | Created |
|---|---|---|---|---|---|
| `drksci/minetl` | dataset | materialised | the registry, ids and aliases, status, fill rates, edition manifests: the front door | public | slice 1 |
| `drksci/minetl-sources` | dataset | raw (`source/`) and materialised (`harmonised/`) | each source as served, and in our schema | public | slice 1 |
| `drksci/minetl` | bucket | raw | `originals/<product>/<sha256>.<ext>` | public | first staged source; fallback id `drksci/minetl-originals` if a bucket and a dataset cannot share an id [U] |
| `drksci/minetl-ops` | bucket | neither | state, lease, caches, run records, staged inputs | private | slice 1 |
| `drksci/minetl-documents`, `-plans`, `-imagery`, `-environment`, `-derived`, `-publications` | datasets | materialised (and `source/` in `-environment`) | text and parts; plans; image windows; outside datasets; facet outputs; assembled reports | public | each with its first data |
| `drksci/minetl` | collection | n/a | every public repository | public | slice 1 |
| `minetl-ingest`, `minetl-enrich`, `minetl-weather` | Jobs | n/a | section 6 | n/a | as built |
| `drksci/minetl-test-<purpose>` | scratch | n/a | deleted when the test is done | private | as needed |
| `drksci/ama-evidence` (bucket), `drksci/ama-slice-test` (dataset) | existing | n/a | **deprecated, kept.** `ama-evidence` is still read for the four staged Queensland sources until `minetl-ops/staged/` replaces it. The owner decides on deletion | private | exist |

Everything is public except operational state; sensitivity (D31) and a publisher's licence can still
withhold a file or make a row link-only, and that is the gate's decision alone. (D107, D109, D114)

## 4. Abstractions (D143, D146, D151, D168)

The abstractions, their ports, declaration formats and invariants are the twelve extension points of
[PLATFORM.md](PLATFORM.md) section 3, with the Gate, the Jobs and the registry as its fixed parts.
Nothing else is a concept in the code, the catalogue or the page.

**Facets are the one unit of computation** (D151). Discovery routines, document triage, streams,
value derivation and inference, the staged funnel, modelling products and weather conditions are all
facets, grouped by a `group` field; PIPELINE sections 11.10 to 11.18 describe what each group
does. Executors are tried in the order `rule`, `gis`, `library`, `api`, `infer`: procedural first,
a model last. (D134) The exemplar experiment measured where rules suffice: a model is needed for five
cases only, and every document link carries a level (site, group, field, region). (D160)

**CocoIndex is the engine** (D116). A source's extraction and each facet compile to a memoised
CocoIndex component; its state gives change detection, isolation and deletes. minetl adds no second
orchestrator, queue or scheduler. (D146)

**Two distributions of one register are two sources, one record.** Queensland's MINOCC comes as a
web service and as a downloadable Access database; both are ingested, joined on the publisher's own
number, and each value keeps its source, so a disagreement is visible, not resolved by overwriting.
This is slice 1. (D163)

**Adding things** follows the checklists of PLATFORM.md section 4, and only those.

### 4.1 The cartographic stream (D166)

Historic map sheets and index grids are sources like any other: topographic and geological sheet
indexes (1:250,000 and 1:100,000), mining-field, goldfield and mineral-field boundaries with their
proclamations, historic parish and county maps, and gazetted mining districts. Each is ingested raw
and harmonised through the normal connector and mapping route, keeps its licence and gate, and
arrives as its own slice. They add no new abstraction.

- **Ontology.** `catalog/ontology/place_kind.yaml` already has the terms `MAP_SHEET`, `MINING_FIELD` and
  `MINING_DISTRICT`. The slice that first ingests each adds the harmonised table columns they need
  (sheet number and scale, series and edition, field or district name, proclamation date and gazette
  reference) in the registry and ontology, not as a side table.
- **Use 1, place sites.** A boundary source lets a `gis` facet attribute each site to a field or district by
  containment; links to documents about a whole field carry `link_level` `field` or `region` (D160),
  so a field-level report is never shown as about one site. A boundary dated after the site is
  recorded with its proclamation date, and the attribution says which edition placed it.
- **Use 2, point to sheets.** The sheet index lets a site card list the topographic and geological
  sheets that cover it (by containment of the point), with a link to the publisher's sheet and, where the
  licence allows, a scan. A sheet is a place and a pointer, never a copy of the map unless the gate allows it.
- **Candidates for Queensland** are in `catalog/enrich/sources/au.yaml` under `stream: maps`; those the
  survey already lists (`au_qld_spatial_catalogue`, `au_qld_data_portal`, `au_qld_state_archives`,
  `au_nla_catalogue`, `au_ga_portal`) are referenced, the rest are planned entries marked unverified.
  Items are CART1 to CART5 in BACKLOG.md.

## 5. Code (D155)

minetl is the package `src/minetl/`, the Worker `apps/minetl/` and the catalogue `catalog/`. The
packages, their ranks and the import rule are PLATFORM.md section 2; an import-graph test enforces
them. Ports are passed in by constructor and wired once per Job; tests pass fakes.

**Why this repository.** The sources, ontology and mappings are this repository's catalogue and
its history is here; a new repository would copy them and then drift. This repository is private and
cloud sessions were refused access through the GitHub App, so a second private repository doubles
that problem. **The path out**, if minetl is ever given its own repository: move `src/minetl`,
`catalog/` and `apps/minetl`; nothing else lives here, so that is a mechanical step.

**Removed AMA.** `src/ama`, `site/`, `apps/web`, AMA's workflows, `data/` and AMA's documents were removed in one
pull request (RM1, D166); each source arrives through its own connector slice, so nothing is imported. The removed
state is recoverable from the tag `ama-final`. (D162, D166)

## 6. Jobs and schedules (D92, D121, D140, D142, D150)

| Job | Does | Schedule | Hardware |
|---|---|---|---|
| `minetl-ingest` | probe, extract, harmonise, registry, deterministic facets, checks, gate, publish | on a merge that changes data, on new request results, and every six hours (6.1) | the owner's iMac; `cpu-basic` once on Hugging Face |
| `minetl-enrich` | discovery, triage and inference facets, within budgets | after an ingest edition; on request | `cpu-basic`; GPU only for OCR |
| `minetl-weather` | conditions for eligible sites in catchments over a rain threshold | daily | `cpu-basic` |
| `minetl deploy` (not a Job) | deploys the Worker with local `wrangler` | **only when the Worker's code changes**; never per edition (D157) | the owner's machine |

### 6.1 Where a Job runs, and the edition event

A Job is one command, `minetl job <name>` (today `minetl job ingest`), and it runs the same wherever it is started.
It takes `HF_TOKEN` from the environment and nothing else is specific to a runtime. The Job needs `mdbtools` and PROJ
on `PATH` (the iMac keeps them in a micromamba environment). Local runs on a developer machine are sampled
(`--limit N`, rows a table): a sampled run is marked `.sampled` in its directory and in its run record, touches neither
the ops bucket nor the Hub, and can never produce an edition. `--no-publish` is the dry run of a full read.

**Editions are built only from main** (lead, 2026-12-22). A publishing run from a git checkout refuses unless the
checkout is the branch `main`, at `origin/main`, with no uncommitted changes (`jobs/source_tree.py`); a pull request's
branch is never published, however urgent. A Hub Job runs the code bundle, which has no checkout;
`scripts/minetl-bootstrap.sh bundle` applies the same check before it uploads one.

**Editions run only from the scheduled job on the owner's iMac**, which stands in for a scheduled Hugging Face Job
(`scripts/minetl-bootstrap.sh run|schedule`) until the token has `job.write`. Nobody, agent or person, starts
`minetl job ingest` by hand to publish: **to get an edition, merge the change or push request results** (`minetl
results-push`). The rest is automatic: the edition, the Hub webhook that moves the pointer, the atlas Job, the pages.

launchd (`ops/launchd/space.drksci.minetl-edition.plist`) runs `scripts/minetl-edition-cron.sh` from the dedicated
clone `~/minetl-runs/minetl` every minute. When idle it keeps the clone at origin/main, and it runs
`scripts/minetl-edition.sh` (the Job on `~/minetl-runs/home-edition`) when `minetl job due` names a trigger:

| Trigger | When |
|---|---|
| `a` | origin/main differs from the commit last built **in what an edition is made from**: `src/minetl/`, `catalog/`, `pyproject.toml`, `uv.lock`, `scripts/minetl-edition.sh`, less the request-only configuration and the scheduler (`DATA_PATHS`, `NOT_DATA` in `jobs/edition_schedule.py`). A merge of docs, tests or apps starts nothing |
| `b` | a newer commit under `results/` in `drksci/minetl-documents` than the one last built from |
| `c` | otherwise, six hours since the last run started (upstream sources move on their own) |

A run is started within a minute of its cause when the scheduler is idle. Only one runs at a time, and everything that
arrives during a run is answered by the one run that follows it (`ab` when both kinds arrived). A run notes the results
commit it saw when it started, so results pushed during it always get that following run.

A run that ends without the Job reporting an outcome (the clone could not be updated, publishing refused, the lease
held, a crash) keeps its trigger and is tried again after an hour, or at once if main moves.

- **Lock:** `~/minetl-runs/edition-state/lock`, a directory with the holder's pid; a dead holder's lock is cleared. A
  publishing `minetl job ingest` already running on the machine also counts as busy. The Job's own lease in the ops
  bucket stands behind both.
- **State:** `~/minetl-runs/edition-state/state.json` (what was built). Deleting it costs one run.
- **Logs:** `~/minetl-runs/logs/edition-<UTC stamp>.log`, first line naming the trigger; the newest 30 are kept.
  `edition-launchd.log` beside them has one line a run and any scheduler error.
- **Status:** `minetl job record-run` writes `jobs/minetl-edition/last.json` to the ops bucket, and for a non-zero exit
  or a `failed` outcome also `jobs/minetl-edition/failures/<stamp>.json` with the last 40 log lines, credentials
  removed. After every run it commits `status/jobs.json` (the outcome, and the last 20 runs with their trigger and
  seconds) to the **`status` branch** of
  `drksci/minetl`, which the data service serves at `/jobs`. It is a branch because a commit on `main` would move the
  registry pointer's sha and the next edition would delete the file.

The Job reads the catalogue (`catalog/minetl/publish.yaml` lists the sources; each source's connector `kind` picks its
extractor, and every source with a format-2 mapping goes through the one interpreter and the registry, HARMONISE.md),
so a source added to the catalogue flows in on the next run with no change to the Job. **The edition event:** a publish is complete when `editions/current.json` in the datasets
repository `drksci/minetl` moves; it moves last, after both dataset repositories hold the edition's files, and
each repository is tagged with the edition id. A consumer (the Worker pointer, the prospect atlas rebuild) hangs off a
Hub webhook on `drksci/minetl` and reads `editions/current.json` (`edition`, `content_id`, `commits`). A run that
changes nothing publishes nothing and fires nothing.

After harmonising, the Job runs every procedural facet the catalogue declares, over every site, on the shared runner
(`jobs/facet_stage.py`; `facets: true` in `publish.yaml`). A facet is planned unless one of its executors is `infer`
(AI facets run only as on-demand requests), it reads a table the Job does not build, or a source it reads has no
extractor; whatever depends on an unplanned facet is unplanned, and the log says why. The sources the planned facets
read are extracted too, so they flow in with the facets. Each output is published as the table
`urn:minetl:table:derived/<group>/<facet>` in the third dataset, `drksci/minetl-derived`, at `facets/<group>/<facet>/`
(`publish/layout.py`, with the schema of its columns in the edition manifest like any table). The gate asks every source
a derived table rests on whether it may be redistributed.
Request-result tables listed in `results.publish` of `publish.yaml` are published the same way, as materialised
(PLATFORM, "Request outputs → next edition"): today `derived/dossier/site-dossier`, one row a site.
A table resting on a share-alike source (`share_alike` in `publish.yaml`: OpenStreetMap's ODbL) keeps that URN and is
held instead in that licence's dataset, `drksci/minetl-osm`; the manifest names each file's repository (D171).

`derive/site_profile` (`rule:site_profile`, `facets/derive/profile.py`) turns the harmonised statements into one row a
site: alternative names, whether production or a resource is recorded, working types and realms (with origin and
confidence), first and last worked year, deposit types, styles and forms, ore minerals, host lithology, unit and age,
and mineralisation age. Each is a rule of `catalog/ontology/derivations.yaml` named in the facet file, so a new column is
YAML. A flag is true or unknown, never false. `registry/sources` (id, title, publisher, licence, attribution) is built
from the catalogue each run. Not yet derivable from what the sources say: a site kind, a discovery year, a size basis,
whether the location was field checked, the location method, and web links from documents (the GSQ source has no
extractor).

Each Job owns its paths, holds the one lease while it publishes, and makes no upstream request that
ingestion could have made for it: facets and modelling read harmonised data only. (D142)

## 7. The AI layer (D145)

One port, `services/claude.py`, on the official Anthropic SDK. Three tiers: structured outputs with
batches and prompt caching for bulk steps; a code-controlled workflow with the web search and web
fetch tools for assisted research; Managed Agents with a session budget for deep research. Every
call is inside a facet's `infer` executor, so it inherits the facet's memo key, budget, eval samples
and stamps. Output is `inferred`, with confidence, and is never promoted. Ingestion calls no model.

**Two adapters behind the port, one contract** (D161). The contract is the Message Batches shape:
the runner writes `runs/<run>/ai/requests.jsonl`, one request a line with a `custom_id` (URN, input
hash, prompt version), the system prompt, the input and the output JSON schema, and reads
`responses.jsonl`, each line validated against its schema.

| Adapter | Who answers | Use |
|---|---|---|
| `batch` | the Message Batches API | production, once `ANTHROPIC_API_KEY` is set |
| `session` | a Claude Code agent session (Sonnet tier) reading the requests file and writing the responses file | testing now, before the key is set: evals, follow-ups to the experiment, the first exemplar runs |

Session answers are imported as `inferred`, with `model` recorded as the session's model and
`adapter: session`, and memoise exactly as API answers do, so nothing is asked twice and moving to
`batch` is a change of configuration. Two guards: a task's eval is scored per adapter and model, and
a value is published only where that eval passes; and search facets run in a session (using the
session's own web search) are flagged and **not used for published values** until the API adapter
has rerun them.

## 8. Quality attributes

| Attribute | How the design meets it |
|---|---|
| Lineage and reproducibility | every materialised row carries its source record or facet version, `inputs_id` and provenance; an edition pins raw hashes, catalogue version and code bundle; rebuilding from them gives the same files (checked by hash in a `slow` test) |
| Idempotence and recovery | memoised components; content-addressed writes; the pointer moves last; a failed run leaves the last good edition current; a source failure degrades one source; anomalies hold an edition instead of publishing it (D97, D117) |
| Observability | one run record per Job run (outcome, per-source status, counts, durations, cost) in `status/`; fill rates; a badge and a pinned Discussion comment on change of outcome; the page shows all of it. Traces and usage are OpenTelemetry spans and ledger events written as Parquet to `minetl-ops` (PLATFORM.md 3.9). No metrics service |
| Security and secrets | two secrets, held only as Job secrets: a Hugging Face write token and the Claude API key. The Worker holds a webhook secret and a read-only Hub token used only as its rate-limit identity (DELIVERY.md section 5). No Cloudflare credential off the owner's machine (D150). No secret in the bundle, logs or run records (a test greps for them). Read paths need no token |
| Licensing and compliance | licence and evidence per source in the catalogue; the gate decides per item; `commercial_use` per row where a feed is non-commercial (D119); robots.txt and terms read before any automated use, never a CAPTCHA or login (D83); attribution generated on every card |
| Cost governance | one usage ledger, priced from one price book; a budget authorised from it before every metered call; caps per level, run, month and consumer (D133; PLATFORM.md 3.9); estimates before a run; work proportional to change (D141) |
| Versioning and deprecation | editions are immutable and dated; schema changes are additive within a major schema version; a column or table is removed only after one edition that marks it deprecated on its card; ids are never reused and retirements leave an alias (D118) |
| Freshness (targets, proposed) | registers: an edition within 8 days of the last; a source older than two cadences shows `stale`; weather: conditions by 24 hours after the rainfall file updates. Misses show on the status page; nothing pages anyone |
| Change management | every change is a pull request with its design stated, a review against this document and a `/code-review`; catalogue and prompt changes pass their evals; the `fast` test tier under about 30 seconds gates every change (D147) |
| Replaceability | Hugging Face, Cloudflare, the Claude API, the search provider and CocoIndex's state store are each behind one adapter of one port (PLATFORM.md) |

### 8.1 Secrets, and where each lives

| Secret | Needed by | Reaches it by |
|---|---|---|
| Hugging Face write token | the Jobs, to publish | `--secrets NAME` when the bootstrap creates the scheduled Job |
| `ANTHROPIC_API_KEY` | `minetl-enrich`, for `infer` executors | the same |
| `TROVE_API_KEY` (optional) | one discovery facet | the same, if the owner supplies it |
| Webhook secret | the Worker, to check the Hub's webhook | `wrangler secret put`; the same value in the Hub's webhook settings |
| Cloudflare account and API token | deploying the Worker | the local `wrangler` login (D150); never on Hugging Face |
| Mapbox tokens | nothing in minetl (D159) | not used |

**Where the values are kept (owner, 2026-12-21):** in the owner's macOS Keychain, under the service
`minetl`, one item per name. The bootstrap command, run on that machine, reads each value from the
Keychain into the environment for the one command that needs it and passes it to the Job by name
with `--secrets NAME`, so no value is written to a file, an argument list, a log or the repository.
[U: the `--secrets` flag is as the lead gave it; the bootstrap task checks it against the CLI's
current help before use.] Rotating a secret is: change the Keychain item, re-run the bootstrap.

The GitHub repository also holds `ANTHROPIC_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`,
`CLOUDFLARE_API_TOKEN`, `HUGGINGFACE_TOKEN` and `MAPBOX_SECRET_TOKEN` as secrets and
`MAPBOX_PUBLIC_TOKEN` as a variable (names only were seen; no value was read). A GitHub secret
cannot be read back, so none is copied from there: the Keychain is the store minetl uses, and the
owner puts the Hugging Face token and the Claude API key into it once.

## 9. Efficiency (D79, D141)

Work is proportional to what changed. Probes before fetches; bulk reads over per-item calls; indexes
computed once; a threshold before every expensive step; no edition when nothing changed; no deploy
when nothing a reader sees changed. Research that costs money runs by target and budget, never for
every site.

### 9.1 What is not fetched upfront is a request

One principle: the scheduled run fetches only what its criteria name (catalogues and facts for every site; bytes and research
for named targets). Everything else is reachable only as a **request** that runs the same handler the schedule uses, so the
bytes, the record, the price and the provenance are identical either way ([PLATFORM.md](PLATFORM.md) 3.6; DELIVERY section 9).
Documents are the first user: catalogues are `ckan` sources (metadata only), classification and linking are facets over YAML
rules, and `document.fetch` persists a file content-addressed (`originals/<product>/<sha256>.<ext>` with a `.prov.json`,
or under `private/` in the ops bucket when the gate withholds it), then serves it from the store. Access to a refusing host
climbs the ladder of D83 inside the one HTTP client. Cost and usage are metered through `core.telemetry.emit` into one
append-only ledger priced only from `catalog/minetl/prices.yaml` (PLATFORM 3.9); the ledger is private, a result carries only its own summary.

## 10. Engineering standards (D147, D154)

Typed code with Pydantic at the boundaries; `ruff` and `pyright` clean; explicit errors; pure
transforms; configuration in the catalogue. Tests in three tiers: `fast` (default, under about 30
seconds), `slow` (once per pull request that touches shared code), `live` (only in the scheduled
Job). Few tests of high value: one contract test per abstraction, golden files, and the Irvinebank
fixture end to end. Implementation is done by Sonnet 5.5, mechanical edits by Haiku 5.5; Opus 5.5
writes briefs, integrates and reviews.

## 11. The site: a Worker that reads the Hub (D150, D152, D157, D159)

`drksci.com/dossier/minetl` is one Cloudflare Worker, `drksci-minetl`, on the route
`drksci.com/dossier/minetl*`. It holds no data. On a request it resolves the permalink to a URN,
reads what that page needs from Hugging Face, renders, and caches.

| Reads | For |
|---|---|
| the Hub API: a repository's commit and last-modified time | "which commit is current" |
| `editions/current.json` and the edition manifest | status, build block, changelog |
| `cards/<urn>.json`, the card data the Job writes with every edition | every card page |
| the SVGs under `assets/` | visuals, passed through |

**The Worker reads JSON and images only. It never parses Parquet.** Every number a page shows is in
the card data, computed by the Job; that keeps a request far inside the free plan's CPU limit and
makes the card on the Hub and the page here two renderings of the same fields (section 12).

**Caching, the pointer and the webhook** are DELIVERY.md sections 5 and 6: Workers Cache for files
and rendered pages keyed by commit, the current-edition pointer in KV, moved by the Hub webhook with
a cron backstop.

**When the Hub is down** the Worker serves the last render it has, with a "stale since" banner.

**Deploys** happen only when the Worker's code changes, from the owner's machine. No edition causes
a deploy, so D117's limit of one a day no longer applies to this site; D117's `held` still does,
because a held edition never becomes current.

**Not verified:** DELIVERY.md section 2 lists what DL0 measures.

### 11.1 A service interface over the data (D159)

The owner asked whether to wrap the data layer in a lightweight WFS or similar. Decided as follows.

| Option | Decision | Why |
|---|---|---|
| Nothing more: Parquet and GeoParquet on the Hub, read with DuckDB, pandas or `hf://` | **this is the API for analysis**, now | it is complete, free, versioned by commit, and needs no service |
| A FlatGeobuf file per spatial table beside the GeoParquet | **first increment** (API1, after slice 1) | QGIS and GDAL open it straight from its URL and fetch only the bounding box they need, by range requests on the file's own spatial index: a GIS user gets WFS-like behaviour with no server at all |
| OGC API Features (Core: collections, items, `bbox`, `limit`, an item by id) on the same Worker | **second increment, only on evidence** (API2, after M-B) | it serves clients that need a service (web maps, ArcGIS Online). The Worker cannot scan Parquet in 10 ms of CPU, so it would serve precomputed shards (items grouped by grid cell and by id prefix) written by the Job, cached by commit. A spike measures CPU per request first; if it does not fit the free plan it is not built |
| CQL2 filters, transactions | no | they need a query engine in the request path |
| WFS 2.0 | no | QGIS and ArcGIS read OGC API Features; no consumer needs the XML service |
| Vector tiles as PMTiles on the Hub | when a map first needs them | one static file read by range requests; no service |
| A static STAC catalogue for `minetl-imagery` | with ES2 | STAC is what raster tools expect; static JSON written by the Job |
| The Hub's dataset viewer and its SQL console | used as they are | linked from every card |
| **Mapbox Interlaken** (a managed, versioned geospatial database with a spatial query API and tiling; read from Mapbox's documentation on 2026-12-21 [R]) | **not adopted for minetl's interface; kept as a possible downstream sink** for a Mapbox map, to be looked at again with the AMA integration and once it leaves beta | see below |

**On Mapbox Interlaken.** Evaluated from the page the owner supplied,
`docs.mapbox.com/api/maps/interlaken`, read on 2026-12-21, with its guide and pricing pages. What
they say: it is in public beta and "the APIs may change
before general availability"; storage, uploads and queries are free during the beta and the price
afterwards is not stated; tiling is billed at Mapbox Tiling Service rates. It takes GeoJSON,
line-delimited GeoJSON, GeoJSON text sequences, TopoJSON, FlatGeobuf, uncompressed KML and GPX, one
file an upload, up to 300 MB, in WGS84 only; **GeoParquet, Shapefile, GeoPackage and CSV are not
accepted** and must be converted first. Vector only, with immutable versions and branches. Its query endpoint takes a bounding box, intersection,
containment or distance, with property filters, returning GeoJSON at up to 1,000 features a request
with paging, at 100 queries a minute per token (more through sales), a request body of at most 1 MiB, and its
responses are marked `no-store`. Every request needs a token of the account that owns the
datasource; public access is not described, and the page states no terms for the data held. No export of a whole datasource is documented, and
Mapbox itself advises keeping the original copy elsewhere during the preview.

Why not as minetl's interface: it is a proprietary API that QGIS and ArcGIS do not read, where
FlatGeobuf and OGC API Features are what they do read; it needs a token, where everything else in
minetl is open without one; its answers cannot be cached, where everything else is cached by
commit; its price after the beta is unknown; and a public dataset served through one vendor's
account is a dependency the product does not need. Lock-in itself is low, since the Hub stays the
source of truth and an upload is one command. What it would be good for is feeding a Mapbox GL map
with tiles that update incrementally, which is a need of AMA's explorer, not of minetl. The FlatGeobuf
files of API1 are a format it accepts as they are, so sending a table there later is one upload
with no conversion. Mapbox's terms on re-serving hosted open data are not on these pages and were
not read [U].

One Worker, not two. Collections are `table` URNs and items are `site` (or feature) URNs, so
`/dossier/minetl/api/collections/sites/items/av7mt7wmsc` and `urn:minetl:site:av7mt7wmsc` name the
same thing, and the landing page of the interface is `/dossier/minetl/api`.

## 12. Cards (D95, D156)

Every dataset card on the Hub (`README.md` with its YAML metadata) and its twin page on
`/dossier/minetl` are two renderings of **one card-data file per thing** (`cards/<urn>.json`, written
by the Job from the edition manifest): the Job renders the README, the Worker renders the page, and
a contract test holds both to the same fields. No card is
written by hand; a hand edit is overwritten by the next edition, and optional human notes live in
`catalog/minetl/notes/<edition>.md`. A card has seven parts, always in this order.

| Part | Carries |
|---|---|
| 1. Header | name; one-line purpose; raw or materialised; badges: status, data version, edition, last updated, rows, licence, freshness against its target |
| 2. Build | edition id; data version; build time; code commit; catalogue and ontology versions; versions of CocoIndex and the main libraries; link to the run record |
| 3. Changelog | newest first, also as `CHANGELOG.md` in the repository: per edition, rows added, changed and removed per table; schema changes; sources changed; vocabulary changes; notes. Generated from the difference between two edition manifests and their tables |
| 4. Contents | each table: schema, rows, column descriptions from the ontology, coverage of provenance and confidence |
| 5. Visuals | lineage diagram; coverage map; counts by status, kind and commodity; provenance mix; edition timeline |
| 6. Usage | load snippets for `datasets`, DuckDB, pandas and `hf://`; citation; licence and attribution per source |
| 7. Links | the collection, sibling repositories, the minetl page, each source's page |

**Data version.** `MAJOR.MINOR.PATCH`, beside the edition id: MAJOR when a column or table is removed
or changes meaning; MINOR when a source, table or column is added; PATCH when only data changed. It
is computed from the schema and source difference, not chosen.

**Visuals** are rendered at build as static SVG, committed with the card under `assets/`, by one
small charting module with one palette that is legible on light and dark backgrounds, labelled axes
and no decoration. The coverage map is a static image of point density, not tiles. Images are
**deterministic**: fixed sizes, fonts, ordering and float formatting, no timestamps inside, so
identical inputs give identical bytes and an unchanged edition produces no difference. The lineage
diagram is Mermaid where the Hub renders it [U: not verified for dataset cards] and the same diagram
as SVG otherwise. The dataset viewer's configs are declared in the card's YAML so every table is
browsable; Croissant metadata is what the Hub generates for viewer-readable datasets [U], and our
check that it validates is a later item.

**Mock: the card of `drksci/minetl`.**

````markdown
---
license: other
pretty_name: minetl registry
tags: [mining, geospatial, open-government-data, australia]   # one tag per country in the edition, generated
configs:
  - {config_name: sites,   data_files: "registry/sites/**/*.parquet"}
  - {config_name: aliases, data_files: "ids/aliases.parquet"}
  - {config_name: status,  data_files: "status/sources.parquet"}
---
# minetl registry

Every mine site that the governments in its sources publish, resolved to one record each. **Materialised**
from the raw data in [minetl-sources](https://huggingface.co/datasets/drksci/minetl-sources).

![status: ok](assets/badge-status.svg) ![data 1.0.0](assets/badge-version.svg)
![edition 2027-01-04.1](assets/badge-edition.svg) ![136,214 sites](assets/badge-rows.svg)
![fresh: 2 days](assets/badge-fresh.svg) ![licences: 6, all open](assets/badge-licence.svg)

## Build
| | |
|---|---|
| Edition | `2027-01-04.1` · `urn:minetl:edition:2027-01-04.1` (run record: status/runs/…json) |
| Data version | 1.0.0 |
| Code | `minetl@4c1e2ab` · catalogue `9d02…` · ontology `0.14` · CocoIndex 1.4.0 |
| Sources | 1 live, 0 failed |

## What changed
**1.0.0, 2027-01-04.** First edition. `au_qld_minocc` live; eighteen sources imported once.
Full history: [CHANGELOG.md](CHANGELOG.md)

## How it is made
```mermaid
flowchart LR
  A[19 sources] --> B[raw: minetl-sources/source] --> C[harmonised] --> D[registry: this dataset]
```

## What is in it
| Table | Rows | What a row is |
|---|---|---|
| `sites` | 136,214 | one site, with status, commodities, position, sources, licences |
| `aliases` | 0 | a retired id and the id that replaced it |
| `status` | 19 | one source: outcome, rows, last retrieved |

![sites by status](assets/sites-by-status.svg) ![where the sites are](assets/coverage.svg)
![where values come from](assets/provenance-mix.svg) ![editions](assets/editions.svg)

Columns, with their meaning from the ontology: [sites](#sites) · [aliases](#aliases) · [status](#status)

## Use it
```python
from datasets import load_dataset
sites = load_dataset("drksci/minetl", "sites")
```
```sql
SELECT status, count(*) FROM 'hf://datasets/drksci/minetl/registry/sites/**/*.parquet' GROUP BY 1;
```

## Licence and attribution
One row per source: publisher, licence, the attribution to give. Rows carry `licences`.

## More
[The minetl page](https://drksci.com/dossier/minetl) · [collection](https://huggingface.co/collections/drksci/minetl) · [minetl-sources](https://huggingface.co/datasets/drksci/minetl-sources)
````

Numbers in the mock are placeholders, not measurements. Slice 1 ships parts 1 to 4, 6 and 7 and two
visuals (lineage, sites by status); the map, the provenance mix and the timeline follow when there
is more than one edition and more than one live source to show.

## 13. Costs

Expected running cost is small and capped: Job minutes on `cpu-basic` at about USD 0.01 an hour [R];
public storage on the Hub at no charge within its limits [R]; model steps capped at USD 10 a month by
default with separate caps for deep research (D133); web search USD 10 per 1,000 searches [T
2026-12-21]. [COSTS.md](../COSTS.md) has every row and what is measured.

## 14. Contradictions between decisions, resolved

| Between | Resolution |
|---|---|
| D94, D113 (`drksci/ama*` ids) and D153 | ids are `drksci/minetl*`; the rule of D113 stands; `ama-evidence` and `ama-slice-test` deprecated, kept |
| D106, D115 (a Job deploys to Cloudflare) and D150 | deploy is local; D115 superseded; D117's rules on what deploys stay |
| D122, D123 slice 20 and the site build reading the Hub, and D153 | not part of minetl; deferred to the AMA integration design. |
| D91 (rename AMA's layers, task PP1) and D153, D162 | minetl uses `source`, `harmonised`, `registry`, `derived` from birth. AMA is deprecated and is not renamed: PP1 is stopped and does not resume (owner, 2026-12-21) |
| D3, D148 (`is_legacy`) and D153, D162 | minetl never has the flag. It stays in AMA as it is (owner, 2026-12-21) |
| D143 (ten abstractions; modules of `src/ama` moved slice by slice) and D151, D155 | seven abstractions; minetl is a new package born in its layout; no AMA module is moved |
| D143 ("no framework, no DI") and D146 | a value test; constructor injection is the default |
| D153 ("the package and CLI keep the name `ama`") and D155 | superseded the same day: the package and CLI are `minetl` |
| D155 (minetl imports listed pure modules from `ama`) and D162 (AMA deprecated) | minetl imports nothing from `ama`; needed modules are copied in, slice by slice |
| D131 (R1 search for every site) and D141 | R1 by target and budget; R0 for every site |
| SPEC.md rule 4, D15 (no model in the scheduled path) and D112, D120, D125, D145 | ingestion calls no model; enrichment's model work is automated, `inferred`, gated by evals and caps, never promoted |
| SPEC.md 12 (facets cut) and D151 | the facet returns as files in git with procedural executors first |
| WATER (its weather port fetches upstream) and D142 | weather and gauges are ingested as sources; the model reads harmonised data |
| D63, D69 (one hyphenated URL segment) and D152 | `/dossier/minetl` is an exception for this product |
| D152 as first written (three products, redirects) and its narrowing | minetl only; the rest is out of scope, with no design |
| D141 (Croissant and link checks deferred) and D156 (cards carry Croissant) | the Hub's generated Croissant is linked from the first card; our validation of it stays a later item |
| D150 (deploy when an edition appears) and D117 (one deploy a day), and D157 | the site reads the Hub on request; it is deployed only on code change; neither rule applies to it any more |
| D156 as first written (pages generated at build) and D157 | pages are rendered on request from the same card data |
| SPEC-IDS's `ama://` store addresses and D158 | minetl names things by URN and derives locations; site identifiers themselves are unchanged |

## 15. Not verified

A bucket and a dataset sharing one id; the route pattern for the site; the Hub's webhooks and
rate limits as seen from a Worker; range requests against Hub files for FlatGeobuf; whether a Job reaches every
source host (measured in slice 1); GitHub commit activity of the modelling libraries; the terms of
hosts not yet used; the Irvinebank baseline numbers, which are the lead's.
