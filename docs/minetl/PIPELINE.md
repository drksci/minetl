# Pipeline, storage and enrichment

> **Removed paths.** References in this document to `src/ama`, `data/`, `site/`, `apps/web`, `tests/test_*.py`, `scripts/` and `docs/SPEC*.md` name AMA files removed in D166; read them at tag `ama-final` (`git show ama-final:<path>`). `SPEC-WATER` and `SPEC-ONTOLOGY` are `WATER.md` and `ONTOLOGY.md` here.

> **Read [ARCHITECTURE.md](ARCHITECTURE.md) first (D155).** It is the single description of
> minetl and it governs. This document is the detailed reference, written as the design grew, and is
> overridden in these respects: (1) code lives in `src/minetl/` and `catalog/minetl/`, not in a reshaped
> `src/ama/`; section 22.5's module moves and task S1.1 (PP1) do not happen; (2) nothing changes the AMA
> site, explorer or `data/`: slice 20, PP9 and the site build from a Hub edition are not part of minetl;
> (3) the site is the minetl page, deployed locally (section 14's note), and there is no deploy Job;
> (4) routines, streams, derivations, the funnel and modelling products of sections 11 and 12 are facets
> (section 24), and the abstractions are the seven of the architecture, not the ten of 22.1; (5) `is_legacy`
> never exists in minetl, and LG1 is part of S1.4; (6) who implements what follows D154, whatever a
> section says; (7) cards follow the architecture's section 12; (8) the site is a Worker reading the Hub on request (D157), so
> nothing here about building or deploying a site per edition applies; (9) names, edition ids and store
> addresses follow [IDENTIFIERS.md](IDENTIFIERS.md) (D158), not `ama://` or timestamped edition ids. The order of work is BACKLOG.md.

**Status:** design, 2026-12-21. Not built. Proposed successor to the pipeline and storage parts of
`SPEC.md` (sections 1 to 5, 8, 8.1, 11), to `SPEC-HF.md` sections 1, 2, 4 to 7,
and to the scheduling parts of `SPEC-INGEST.md` section 12. Section 19 lists exactly
what it replaces. Until the tasks of section 15 merge, those documents describe what runs.
The owner answered the open questions on 2026-12-21, in two rounds; the answers are D105 to D115 and
are folded in below (section 17 lists them). None is open. An independent review of the pull
request was answered the same day (D116 to D122); section 20 lists each finding and what changed.
Decisions are D91 to D163 in [DECISIONS.md](../DECISIONS.md); delivery is in slices, one source at a time (section 15.1), drawing on the tasks PP, NM, ES, EN and ON in
[DELEGATION.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/DELEGATION.md).

Facts are marked: **[T]** tested (in this session, or in the session named), **[R]** read in current
documentation on 2026-12-21, **[I]** inferred, **[U]** unverified. Section 18 collects them.

## 0. One-page summary

**What it is.** One pipeline with five stages and one name for each: `raw` (what the publisher
served), `source` (those rows as a table, nothing changed), `harmonised` (one canonical schema),
`registry` (resolved sites, their members and features), and `enrichment` (documents, plans, imagery
and links collated per site into a dossier). The words bronze, silver and gold are retired (D91).

**Where data lives.** Hugging Face is the storage of record now (D94). Every dataset repository is public (D107): the gate refuses only a source marked
`redistribute: false`, and there is none (D109). The originals as retrieved are public too, in the bucket `drksci/minetl` under `originals/` (until now
the private bucket `ama-evidence`; D113). One bucket stays private, `drksci/minetl-ops`, which is
operational (the code bundle of a private GitHub repository, CocoIndex state, caches) and not a
dataset. Git keeps code, the catalogue, mappings, vocabularies and test fixtures. Every repository follows
one standard: layout, generated card, configs, keys (section 6).

**How it runs.** A Hugging Face scheduled Job on CPU Basic, weekly, about one cent a run (D92). The code
arrives as a bundle in a private bucket, so the Job never reads the private GitHub repository. A
successful edition goes live with no person in the loop: the ingestion Job starts a second Job that
builds the site from the bundle and deploys it to Cloudflare (D115). The Jobs hold a Hugging Face
token and the Cloudflare credentials, and no GitHub token.

**What CocoIndex does.** More than today. Extraction becomes a memoised CocoIndex component per
source, with a freshness probe as its memo state; source and harmonised Parquet stay one component
per bucket; enrichment is one component per document and per site. Three features carry the design:
custom memo state, per-component error isolation, and `component_selector` (a partial run that does
not delete what it did not run). Publishing to the Hub stays outside CocoIndex. CocoIndex state is
not a disposable cache, whatever SPEC.md section 1 says: it decides deletions, so it is archived with
`raw/` and restored only for the edition it was saved from (D96).

**What happens when a source fails.** Nothing else stops. Each source is admitted or refused on its
own: a refused or unreachable source keeps its last good data, and the edition is published with the
rest. Thresholds are written down (section 5). Every edition carries a per-source status table; a failed
run still publishes its status, which the dataset card shows as a badge and a pinned Discussion
reports (D105).

**Editions.** One id pins every repository: a commit and a tag in each, listed in a manifest written
last to the registry. Rollback is one commit that moves a pointer. Publishing the same build twice
makes no commit.

**The product of enrichment** is a per-site dossier: every record, working, report, plan, image and
outside link we can find for a site, each with its source, licence, retrieval date, link method and
confidence, classified by the project's own vocabularies. The Vulcan tin mine at Irvinebank is the
worked example and the acceptance test (section 13).

**Order of work.** Rename, connectors, extraction in CocoIndex, publisher, Job, first public
edition, consumers off git; then the estate standard and enrichment. Fourteen pipeline and estate tasks, eight enrichment tasks and two ontology tasks, most with disjoint
files (section 15).

**Owner's answers.** The eight questions first put to the owner were answered on 2026-12-21 (D105 to
D112), and the three that followed from those answers the same day (D113 to D115): one naming rule for the estate, with the originals public and unredacted; report
files with no stated licence published; and the Job deploying the site itself. No Trove search was made: its `robots.txt`
disallows the browser route, and the API with a key is the route adopted (D108).

**Added on 2026-12-21, after the first summary.** Delivery is one source at a time (15.1), and the
order of everything is in [BACKLOG.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/BACKLOG.md). Enrichment is three layers, discover, triage and
streams, with bulk harvesting upfront, a research ladder R0 to R3 chosen per site by a published
score and a staged funnel, developed on Queensland exemplars with procedural code before any model
(11.10 to 11.15). 3D models, terrain, hydrology, water and prospecting are modelling products
downstream of the streams, built on maintained libraries (11.16, 11.17); weather is its own daily
Job (11.18); every outside dataset they use is a source like any other (11.19). The Irvinebank test
set is the acceptance, with a report page every run (13.5 to 13.9). Section 21 is the efficiency
pass and section 22 the module architecture.

## 1. Architecture

```
catalog/sources/<cc>.yaml      what to fetch, how, under what licence
        │
        ▼
┌─ app ama_extract (CocoIndex) ─────────────────────────────────────────────────┐
│ one component per source: probe → connector → admission checks                │
│ wfs · arcgis · arcgis_gappy · csv_zip · hub_staged                            │
└───────────────┬───────────────────────────────────────────────────────────────┘
                ▼
raw/<source>/bucket-NN.ndjson  + manifests/<source>.json        local; archived in the work bucket
                │
┌─ app ama_build (CocoIndex) ───────────────────────────────────────────────────┐
│ one memoised component per bucket                                             │
└───────────────┬───────────────────────────────────────────────────────────────┘
                ▼
data/source/<source>/bucket-NN.parquet               rows as published        → drksci/minetl-sources
data/harmonised/<source>/bucket-NN.parquet           canonical schema         → drksci/minetl-sources
data/harmonised_features/<source>/bucket-NN.parquet  workings and hazards     → drksci/minetl-sources
                │  ama.registry  (DuckDB; whole-dataset resolution)
                ▼
data/registry/sites/<country>/<admin1>.parquet, site_members, features        → drksci/minetl
                │  ama.quality.checks   (the edition gate: publish or publish nothing)
                ▼
        ama.hub.publish  ── one commit per repository, manifest last, tags ──►  EDITION <id>
                │
┌─ app ama_enrich (CocoIndex; its own Job and state) ───────────────────────────┐
│ document indexes → links → per document: file, text, figures                  │
│ per site: imagery, link-only searches → site_items, dossiers                  │
└───────────────┬───────────────────────────────────────────────────────────────┘
                ▼
drksci/minetl-documents · minetl-plans · minetl-imagery · minetl-derived  (+ site_dossiers, site_items in drksci/minetl)
                │
                ▼
site build and Worker deploy, in a Job the ingestion Job starts, from the edition it names (D115)
```

Design rules. They replace the seven of SPEC.md section 1 where they differ.

1. **The Hub is the store; an edition is the unit.** Nothing reads `main` of a data repository. Every
   reader names an edition, which resolves to commits.
2. **Every data file is deterministic.** The same raw bytes, catalogue, mappings and code versions
   give byte-identical Parquet. The clock appears only in manifests, status and run records (section
   2.3 lists the fields).
3. **CocoIndex state is part of the build, not a cache.** It travels with `raw/` and is tied to one
   edition (section 4.4).
4. **A source fails alone.** No source can stop another, and none can remove its own last good data
   by failing.
5. **One gate decides what is public.** Per source, per document, per item (section 9).
6. **Every cross-repository reference is a key, never a path** (section 6.4).
7. **No model in the ingestion path.** Enrichment may use one only in a named, budgeted, cached step
   whose output is marked inferred (sections 11.6 and 12.3; D86 stands for mapping rules).
8. Rules 5 to 7 of SPEC.md (nothing assumes a country; every row says where it came from; source
   fidelity) stand unchanged.

## 2. Stages

### 2.1 Names

| Old | New | Meaning | Local path | Schema constant |
|---|---|---|---|---|
| raw | `raw` | canonical JSON of what the publisher served, bucketed | `raw/<source>/bucket-NN.ndjson` | n/a |
| bronze | `source` | those rows as Parquet, every field under its own name | `data/source/<source>/bucket-NN.parquet` | n/a (per source) |
| silver | `harmonised` | one row per (source, native id) in the canonical schema | `data/harmonised/<source>/bucket-NN.parquet` | `schema.HARMONISED` |
| silver (features) | `harmonised_features` | the same for `entity: feature` sources | `data/harmonised_features/<source>/bucket-NN.parquet` | `schema.HARMONISED_FEATURES` |
| silver_full | `harmonised_full` | the compatibility table `registry` rebuilds from | `data/harmonised_full/<source>/` | unchanged |
| gold | `registry` | resolved sites, members, features | `data/registry/sites/<country>/<admin1>.parquet`, `data/registry/site_members.parquet`, `data/registry/features/<country>/<admin1>.parquet` | `schema.REGISTRY_SITES`, `REGISTRY_MEMBERS`, `REGISTRY_FEATURES` |
| (new) | `enrichment` | documents, pages, figures, imagery, links, dossiers | section 11 | section 11.3 |

`source` is also the word for a catalogue entry (`source_id`). The two do not collide in practice: the
layer is always a path or a config name (`data/source/…`, `source_<id>`), the entry is always an id.
Four published tables have a column called `source`; that column is theirs and nothing in the layout
may overwrite it (section 6.2).

**Originals.** The layer and bucket called "evidence" (every original as retrieved, addressed by hash)
become the layer `originals`, kept under `originals/` in the public bucket `drksci/minetl`
(`ama://originals/…`; D113, task NM1; the naming rule is in section 6.1). Where this document still
says "evidence" for that store, it means the originals; `licence_evidence` is a different thing and
keeps its name.

Module names follow: `gold.py` becomes `registry.py`; `GOLD = "ama://gold"` becomes
`ama://registry`; `config.silver_dir` becomes `config.harmonised_dir`. The word "stage" in
SPEC-INGEST ("stage and profile": lossless tables of a whole product) is unchanged and is not one of
these layers; its tables are the input of the `hub_staged` connector (section 3.4).

### 2.2 Contracts

| Stage | Input | Output | Grain and sort | Contract | Owner |
|---|---|---|---|---|---|
| extract | the catalogue entry; the publisher | `raw/<source>/bucket-NN.ndjson`, `manifests/<source>.json` | source row; native id, then canonical JSON | the connector pages, retries and converts coordinates only; it never renames, drops, adds or cleans a field; rows fetched equal the service's own count or the entry gives a written reason; admission checks pass (section 5.2) | `ama_extract` |
| build | one raw bucket, the manifest schema, the mapping, the attribute registry fingerprint | one `source` and one `harmonised` Parquet file per bucket | as SPEC.md section 3 | row counts equal the manifest; `site_uid` unique; every enum value mapped; provenance and licence on every row | `ama_build` |
| registry | every `harmonised` file of gate-passing site sources, pins | sites, members, features, index and app files | `ama_id` | SPEC.md section 7 unchanged; `tests/test_data_contract.py` | `ama.registry` |
| checks | all of the above | pass, or a list of errors | n/a | section 10 | `ama.quality.checks` |
| publish | the local tree, the Hub's file list | commits, manifest, tags | n/a | section 7 | `ama.hub.publish` |
| enrich | an edition of the registry; document systems; imagery services | item tables, link tables, dossiers | section 11.3 | every item has a key, a licence class, a link method and a confidence | `ama_enrich` |

### 2.3 Determinism and idempotence

- **Data files** (`source`, `harmonised`, `registry`, and every enrichment table) are byte-identical
  for identical inputs. Only `transform.to_parquet` writes Parquet. No clock, randomness or unordered
  iteration reaches them. This is SPEC.md rule 2 unchanged, and it was shown for the first source
  (SPEC.md section 14) [T, that session].
- **Fields that may hold a time**, and nothing else may: `fetched_at` and `last_failure` in a source
  manifest (written only when content changes or a failure is recorded); everything in
  `status/`, `editions/` and run records. These are excluded from byte comparison and are listed in
  the edition manifest under `not_deterministic`.
- **Extract is idempotent within a period.** A source is fetched at most once per cadence period
  unless forced (section 4.2), so a second run on the same day makes no request beyond the probe.
- **Publish is idempotent.** A file is uploaded only when its hash differs from the Hub's; a build
  that changes nothing makes no commit [T, hf-slice run, SPEC-HF section 9].
- **A run can be repeated after any failure.** Nothing is half-applied that the next run does not
  repair: CocoIndex reconciles forward [R], and an edition does not exist until its manifest does.

## 3. Connectors

### 3.1 Interface

One module per protocol under `src/ama/connectors/`. A connector is a class with three methods; the
catalogue names it by `kind`.

```python
class Probe(NamedTuple):
    token: str | None        # what the publisher says about freshness; None = no signal
    strength: str            # "strong" | "weak" | "none"
    reported_rows: int | None

class Connector(Protocol):
    kind: str
    def probe(self, src: Source, ctx: RunContext) -> Probe: ...
    def fetch(self, src: Source, ctx: RunContext) -> Iterator[Record]: ...     # {"geometry": [lon, lat] | None, "properties": {...}}
    def reported_count(self, src: Source, ctx: RunContext) -> int | None: ...

CONNECTORS: dict[str, Connector]      # replaces fetch.FETCHERS
```

`RunContext` carries the HTTP client, the per-source budget and a checkpoint directory. `Record` is
today's fetcher record, unchanged, so mappings and `transform.py` do not move. The fetcher contract of SPEC.md section 4 stands word for word, with one key withdrawn:
`redact_emails` (D113). Published data carries what the publisher published.

### 3.2 Kinds

| Kind | Used by | Probe | Strength | Fetch |
|---|---|---|---|---|
| `wfs` | SA, NSW, VIC (3), GA (4) | `numberMatched` from a `resultType=hits` request | weak: a count can stay equal while rows change | WFS 2.0 GeoJSON, `sortBy` the native id, `startIndex` paging; the page is halved on a timeout or 5xx and paging resumes from the last good offset |
| `arcgis` | QLD MINOCC, WA MINEDEX, TAS | `returnCountOnly`, plus the layer's `editingInfo.lastEditDate` where the layer has one | strong with an edit date, weak without | `/query`, `orderByFields` the native id, `resultOffset` paging; same halving |
| `arcgis_gappy` | QLD mine openings | as `arcgis` | as `arcgis` | attributes first, geometry in windows (`geometry_window`); today's behaviour |
| `csv_zip` | NT MODAT, WA abandoned mines | `ETag` and `Last-Modified` by a conditional request | strong | one download, one CSV member, all values as strings |
| `hub_staged` (was `staged`) | QLD coal, QLD database, QLD abandoned mines (2) | hash of the part-file hashes of the staged tables it reads, plus the entry's own keys | strong | reads staged tables; obtains them from the Hub when they are not on disk (section 3.4) |

To add later, when a source needs one (SPEC.md section 8.1): `ogcapi`, `stac`, `file`.

### 3.3 The HTTP client

One client for every connector: `src/ama/connectors/http.py`, taken from the unmerged
`claude/sources-robust` branch (`acquire/client.py`, 206 lines, with its tests) after review. What it
does: one request at a time per host with a pause; retries with exponential backoff and jitter on
408, 425, 429, 5xx, Cloudflare 52x, connection reset or refused, timeouts and a truncated or
unparseable body; `Retry-After` honoured up to a cap; conditional requests; counts of requests, bytes
and retries per host for the run record. TLS is always verified; the one exception is D70's pinned
intermediate for one Northern Territory host. That branch is **unverified** (its author stopped
mid-work); task PP2 runs its tests and reads it before anything is kept.

CocoIndex has no HTTP retry helper [R], so this code stays ours. Its `RateLimiter` and
`max_inflight_components` [R] set how many sources run at once: four, and never two on one host (the
client's host lock enforces the second).

### 3.4 Staged sources and the access ladder

The four `staged` sources failed in every fresh environment because they read tables that exist only
where `ama.stage` last ran. Fix:

- `ama.stage` writes its part files, as now, and a new step copies them to the private work bucket
  under `stage/<product>/<table>/<sha256>.parquet`. They stay private: staged tables hold persons'
  names and withheld text (catalog/storage.yaml).
- The committed stage manifest (`data/manifests/stage/<product>.json`) already lists each part's
  hash. `hub_staged` takes a table as ready when every listed part is on disk with the right hash,
  and otherwise downloads exactly the missing parts from the bucket. No Access reader, no browser and
  no evidence download is needed in the Job.
- If a part is in neither place the source is `failed` with reason `staged_unavailable`, and keeps
  its last good data like any other failure.

The access ladder of D83 is unchanged and stays **outside the scheduled Job**. Steps 3 and 4 need a
browser, and a plain container has none; they also fail from cloud addresses for at least one host
(the Queensland portal answers a WAF challenge, docs/qld-report-files.md). So landing evidence
through the ladder is the `evidence.yml` workflow or a local run, as now; its output is pinned by
hash (SPEC-INGEST 4.4); and the Job reads pins. A scheduled run therefore never depends on a browser
step succeeding that day, which is what D83 already asks for.

### 3.5 Sources today

Nineteen catalogue entries, all built once (manifests of 2026-12-13 and 14). "Observed" is the owner's
report in the brief, not a measurement of this session; this session made no request to any source.

| Kind | Sources | Observed 2026-12-20 (scheduled run) | Observed 2026-12-21 (home connection) | Design response |
|---|---|---|---|---|
| `wfs` | au_sa_mindep | connection resets | not measured | backoff, page halving, last good kept |
| `wfs` | au_vic_minsite, au_vic_mineralp, au_vic_shafts | HTTP 504, intermittent | fetched in 15 to 53 s | the same; retry pass at the end of the run |
| `wfs` | au_nsw_mineview, au_nat_mineview, au_nat_deposits, au_nat_occurrences, au_act_minocc | not reported | fetched (four of five measured) | none needed |
| `arcgis` | au_qld_minocc, au_wa_minedex, au_tas_minocc | not reported | TAS fetched; others not measured | none needed |
| `arcgis_gappy` | au_qld_mineopenings | not reported | not measured | none needed |
| `csv_zip` | au_nt_modat | pyproj could not find its PROJ data on the runner | fetched | preflight sets and tests the PROJ data directory (section 8.2) |
| `csv_zip` | au_wa_wabmines | not reported | fetched | none needed |
| `staged` | au_qld_coal, au_qld_minocc_db, au_qld_am, au_qld_am_ugw | "not staged here" | not measured | `hub_staged` (section 3.4) |

Whether the Hugging Face Jobs network reaches every one of these hosts is **unverified**: cloud
addresses are refused by some government hosts. Task PP7's first act is a reach test from a Job, one
small request per host. What to do about a host that refuses the Job's address is decided when one does (D110); it is
not something to work around.

## 4. CocoIndex

Verified against the documentation of CocoIndex 1.4.0 [R]; the repository pins `cocoindex>=1.4,<2`.

**CocoIndex is the one framework, by default (D116).** The owner's reason is simplicity: one model of
incremental processing, state, error isolation and deletion across the project, where it would
otherwise have several written by hand. So extraction per source, source to harmonised, staged and
Hub inputs, stage, model and views, enrichment per site and per document, and classification are all
components. What stays outside is listed in 4.6, each with its reason, and is small. Plain Python in
place of a component is a contingency: only if PP0 disproves an assumption that cannot be worked
around, and then only for the piece affected.

### 4.1 Apps

Three apps, each a plain `coco.App`, run in order by `ama.job`. `ama_extract` and `ama_build` share
one environment and database (`.cocoindex/ingest`); `ama_enrich` has its own (`.cocoindex/enrich`),
because it runs in a different Job on a different rhythm and its state is far larger. Separate
environments with their own `db_path` are documented [R]. The existing stage and model apps keep
their own databases and are not changed here.

Two apps and not one for extract and build, because CocoIndex writes target states after a
component finishes [R]: a bucket component cannot read raw files that an extraction component in the
same update has only declared.

| App | Component path | Memoised on | Declares |
|---|---|---|---|
| `ama_extract` | `/extract/<source_id>` | the entry's connector keys (memo key) and the probe (memo state) | `raw/<source>/bucket-NN.ndjson`, `data/manifests/<source>.json` |
| `ama_build` | `/build/<source_id>/<bucket>` | raw bucket content, `source_cfg` (schema, mapping, registry fingerprint, provenance), `PIPELINE_VERSION` | one `source` and one `harmonised` file |
| `ama_enrich` | section 11.2 | section 11.2 | section 11.3 |

`ama_build` is today's `pipeline.py` with new paths. Its rule stands: any behaviour change in
`transform.py` or `process_bucket` bumps `PIPELINE_VERSION`, because `version=` replaces source
fingerprinting and undecorated helpers are invisible [R]. The official skill's rule that every
pipeline function carries `@coco.fn` [R] is adopted for new code; `transform.py` is left as it is
under the version number, since decorating it would change every memo key at once.

### 4.2 Extraction as a component

```python
class SourceProbe:
    """Memo key = identity; memo state = freshness. The pattern of the docs' object-store example [R]."""
    def __coco_memo_key__(self): return (self.source_id, self.connector_fingerprint)
    async def __coco_memo_state__(self, prev):
        new = await self.observe()           # Probe + the cadence period (ISO week or month)
        return coco.MemoStateOutcome(state=new, memo_valid=self.still_fresh(prev, new))

@coco.fn(memo=True, version=EXTRACT_VERSION)
async def extract_source(probe: SourceProbe, raw: localfs.DirTarget, manifests: localfs.DirTarget) -> None: ...
```

`still_fresh(prev, new)` is true, and the source is not fetched, when:

| Probe strength | Fresh when |
|---|---|
| strong | the token is unchanged (whatever the period) |
| weak | the token is unchanged **and** the cadence period is the same as at the last successful fetch |
| none | the cadence period is the same as at the last successful fetch |

So a weekly WFS source is fetched once a week even if its count never moves, and a re-run the same
day fetches nothing. A fetch whose content turns out identical declares identical bytes, CocoIndex
writes nothing, and every bucket below is a memo hit. `--refresh <source>` forces a fetch with
`full_reprocess=True` under a selector [R].

The cadence period is a clock value. It lives in memo state, never in a data file, so rule 2 holds.

The component fetches into memory (the largest source is 192,523 rows), runs the admission checks of
section 5.2, and only then declares its files. If the fetch or a check raises, nothing is declared.

**What this relies on, and the contingency.** The design assumes that when a component raises, the
target states it declared in earlier runs are kept (its raw buckets stay on disk). The documentation
says a failed child is logged, siblings continue, nothing is memoised and it is retried next update
[R]; it does not say in so many words that earlier target states survive [I]. Task PP0 tests this
before anything is built on it (it is running as this is written). The two branches:

- **PP0 passes (the default, D116).** Extraction is the component described above, for every source.
- **PP0 fails on the kept-target-states assumption.** First try the workaround inside CocoIndex: the
  component writes to `raw/_incoming/<source>/`, and a second, trivial component promotes a complete
  and admitted set to `raw/<source>/`, so a failure never touches the promoted files. Only if that
  cannot be made to hold does extraction for the affected sources keep today's shape: plain Python
  that swaps `raw/<source>/` atomically after the checks (the `sources-robust` branch has this), with
  CocoIndex starting at `raw/`.

Connectors, checks, status and everything downstream are the same in every branch; only
`ama_extract` differs. PP0 also gains a sixth test, from the review: a state archive restored beside
outputs that were downloaded again from the Hub gives memo hits and rewrites nothing.

A weak probe does not make the component pointless. Nine of the nineteen sources are WFS services
that rarely send `ETag` or `Last-Modified`, so they are fetched every week whatever the memo says.
They still get the same isolation, retries, timeout and error record as every other source, and
`ama_build` is keyed on the content hash of what was fetched, so an unchanged source rebuilds
nothing downstream.

Pages already received are kept in `raw/_partial/<source>/` for twelve hours so a retry resumes. That
is a cache beside the component, not a target state, and losing it costs only requests.

### 4.3 Deletion, partial runs and the selector

CocoIndex treats declarations as the truth: a target state no longer declared is deleted, and so is
the subtree of a component no longer mounted [R]. Today `app_main` skips a source whose `raw/` is
missing, which under warm state would delete its Parquet, hence the guard that refuses to run. That
guard is finding 4 of the earlier session: a built source with no `raw/` stops every later run.

Replacement, using documented behaviour:

- **Every app always mounts the full key set** of the catalogue. Nothing is skipped in `app_main`.
- **A partial run is a selector.** `app.update(component_selector=[...])` runs the chosen components;
  the rest are "not run, and not treated as gone: no target state changes" [R]. This is how
  `--sources a b` works, how a source with no raw bucket yet is left alone in `ama_build`, and how
  enrichment processes a budgeted slice (section 11.2).
- **Removing a source is deliberate.** A source deleted from the catalogue is unmounted and its files
  are removed. `ama.job` runs `app.update(preview=True)` first, which lists every action including
  deletions without applying them [R], and refuses to continue if the preview deletes any file of a
  source still in the catalogue, or any file of a removed source not named by `--allow-delete <source>`.
- **Cold state.** With no database, CocoIndex has no record of files already on disk and will not
  delete them [R]. A cold run rebuilds every source it can fetch; identical bytes overwrite identical
  bytes. Files of a source that fails to fetch on a cold run are left as restored from the edition,
  which is the last good data, and are adopted on that source's next successful run. Orphan buckets
  can only arise if a source's `buckets` changes while state is cold; the publisher's delete list
  (files in the repository that the build no longer has, restricted to sources that succeeded this
  run) removes them.

### 4.4 State across runs

Open-source CocoIndex keeps state in an embedded LMDB database at a local path; the documentation
says to keep it on storage that persists, and shared state in Postgres is a paid product [R]. A Job
container is ephemeral, so:

| What | Where | Rule |
|---|---|---|
| `raw/`, `.cocoindex/ingest/` | one archive `state/ingest/<lineage>.tar.zst` (named for the edition that produced the lineage) in the private bucket `drksci/minetl-ops`, with `state/ingest/current.json` (edition, code commit, `PIPELINE_VERSION`, `EXTRACT_VERSION`, archive sha256) | saved **only after** an edition is published to `main`, and for that edition |
| `data/source`, `data/harmonised*`, `data/registry`, manifests | the edition itself, by `snapshot_download` at its commits | every file's hash is checked against the manifest |
| restore | all three together or none | the archive is used only if its **ingestion lineage** equals the current one and its versions equal the code's; otherwise the run is cold. The lineage is the pair of commits named in the current edition's manifest for `minetl-sources` and for the ingestion-owned paths of `drksci/minetl` (7.5). An enrichment edition does not change it (D121) |

Why outputs must be restored with the state: CocoIndex records what it wrote, and a file it believes
exists is not rewritten [I, from the target-state model]. State without matching outputs would leave
holes; outputs without state only cost a rebuild.

The database is unpacked to the container's local disk, never opened on a mounted bucket: LMDB wants
a local filesystem with working locks [I]. Whether a memo restored on another machine hits is assumed
from SPEC.md section 5 (context keys keep absolute paths out of memo keys) and from the Actions cache
having worked; PP0 tests it across two directories.

The three most recent archives are kept. Losing all of them costs one cold run: about the time of a
full fetch, and no data.

### 4.5 Errors and statistics

A failing `mount_each` child does not stop its siblings [R]. `ama.job` registers an exception
handler, which receives the component's stable path [R], and turns each failure into a status row
(section 5.3). After every update it reads `stats.total.num_errors`: the documented `UpdateStats`
field is `num_errors`, though one example on the error-handling page prints `num_errored`; the
repository's code uses the former and has run [T, SPEC.md section 14]. `coco.timeout` [R] bounds each
source at its `max_minutes`.

### 4.6 What stays outside CocoIndex, and why

| Step | Why outside |
|---|---|
| Registry resolution | one whole-dataset DuckDB query with no per-item unit (D2 stands). Task PP10 wraps it in a single memoised component so an unchanged input skips it and CocoIndex removes stale region files; that is tidiness, not a dependency, and comes last |
| Checks | they read, they declare nothing |
| Publishing | CocoIndex's record of a target lives in its own database; sinks apply per component batch, so "exactly one commit per repository" cannot be promised; and whether a build is published at all is known only after the checks. Diffing against the Hub's file list needs no local state. The docs themselves say a memoised function is the simpler choice when change tracking is not needed [R]; here even that is not needed (finding 2 of the hf-store session, accepted) |
| Evidence landing (`ama.sync`), the access ladder | needs a browser and a non-cloud address; pinned by hash |

There is no CocoIndex connector for Hugging Face, Parquet, DuckDB or HTTP in 1.4.0; `localfs` is the
only file target and S3 is source-only [R]. A custom Hub target (`TargetHandler`) was considered and
not chosen, for the reasons in the table.

### 4.7 CocoIndex features relied on

| Feature | Used for | Mark |
|---|---|---|
| `@coco.fn(memo=True, version=N)`; `deps=` | every component; `deps` for the prompt and model id of model steps | R |
| `__coco_memo_key__`, `__coco_memo_state__`, `MemoStateOutcome` | the freshness probe; per-document freshness | R |
| `mount_each` over a keyed iterable; `component_subpath` | sources, buckets, documents, sites | R; in use today |
| `localfs.mount_dir_target`, `declare_file`, `walk_dir` | every output file | R; in use today |
| `ContextKey` in `lifespan` | directories, the HTTP client, the budget | R; in use today |
| `app.update(component_selector=…)` | partial runs, budgeted slices, sources without raw | R |
| `app.update(preview=True)` | the deletion guard | R |
| `full_reprocess=True` under a selector | `--refresh` | R |
| a failing child does not stop siblings; exception handler with `stable_path`; `UpdateStats` | isolation and the status table | R |
| a failing component keeps the target states of its earlier runs | last known good for raw | **I**; PP0 tests it; fallback in 4.2 |
| separate `Environment` with its own `db_path` | enrichment state apart from ingestion state | R |
| `coco.timeout`, `max_inflight_components`, `RateLimiter` | per-source time limit; four sources at once | R |
| state is local LMDB; restored state hits on another machine | the archive | R for the first half; **I** for the second; PP0 tests it |
| `cocoindex show --target-states` | debugging what CocoIndex believes it owns | R |

## 5. Failure policy and freshness

### 5.1 Principles

A run has three possible outcomes, decided after the checks:

| Outcome | When | Published | Job exit |
|---|---|---|---|
| `ok` | every source is `ok` or `unchanged`; checks pass | an edition, if anything changed | 0 |
| `degraded` | at least one source is `failed`, `quarantined` or past its freshness limit; checks pass | an edition with the remaining changes; the affected sources at their last good data | 0, and an alert |
| `failed` | a check reports an error; or more than half the sources failed; or preflight, restore or publish failed | nothing but the status files | 1, and an alert |

"More than half" is the signature of a fault on our side (network, environment, a bad release), and a
run in that state should not look like a success with stale data.

### 5.2 Admission checks

Run inside `extract_source`, on the fetched records, before any file is declared. A source that
fails one is **quarantined**: its candidate rows go to `quarantine/<source>/<run id>/` in the work
bucket with a report, its last good raw stays, and the run continues.

| Check | Threshold | On breach | Override |
|---|---|---|---|
| rows fetched equal the service's count | exact | quarantine (`count_mismatch`) | `count_mismatch_reason` in the catalogue (exists today) |
| row count against the last good fetch | a fall of more than 10 % | quarantine (`row_drop`) | `max_row_drop` per source; `--allow-shrink <source>` for one run |
| a native id on every row | all | quarantine (`missing_native_id`) | none |
| fields the mapping reads | all present | quarantine (`schema_removed_field`) | fix the mapping |
| type of a mapped field | unchanged, null aside | quarantine (`schema_retyped`) | fix the mapping |
| values of every mapped enum field | all in the mapping's map | quarantine (`unmapped_values`, with the values) | add the mapping lines |
| share of rows inside the country box | at least `min_in_bbox` (default 0.99) | quarantine (`out_of_bounds`) | `min_in_bbox` with a written reason (exists today) |
| new fields the mapping does not read | any | admitted; noted in status as `new_fields` | none needed: `source` keeps every column |

Today a schema change or an unmapped value anywhere sends the whole run to a branch and an issue
(D7). Under this design it holds back that one source, the others are published, and the candidate
is kept for whoever fixes the mapping. The 20 % row-drop error of `checks.py` becomes the 10 %
admission check (the figure the `sources-robust` branch chose); the owner may prefer 20 (it is one
constant).

### 5.3 Source status

One row per source per run, in `status/sources.parquet` of `drksci/minetl` and as JSON beside it.

| Column | Meaning |
|---|---|
| `source_id`, `connector_kind`, `edition`, `run_id` | identity |
| `status` | `ok` (fetched, changed), `unchanged` (probe fresh, or fetched and identical), `failed` (could not be fetched), `quarantined` (fetched, refused), `skipped` (not selected) |
| `reason_code`, `detail` | `timeout`, `http_5xx`, `connection_reset`, `tls`, `budget_exceeded`, `staged_unavailable`, `environment`, or a check's code; one line of detail, never a row of data |
| `attempted_at`, `last_success_at`, `age_days` | times |
| `max_age_days`, `stale` | section 5.4 |
| `rows`, `rows_previous`, `reported_rows`, `content_sha256`, `changed` | what was fetched |
| `requests`, `bytes`, `retries`, `seconds`, `access_step` | cost |
| `new_fields` | fields seen that no mapping reads |

### 5.4 Freshness

Each source has `cadence` (weekly or monthly, in the catalogue today). Its limit is
`max_age_days`, by default three periods: 21 days for weekly, 93 for monthly; a source may set its
own. A source older than its limit is `stale`: the run is `degraded` and the alert names it. Nothing
is ever unpublished for being stale; the dataset card and the site show each source's
`last_success_at` instead. A source that is `failed` or `quarantined` in three consecutive runs is
named in the alert as needing a person, whatever its age.

## 6. The Hugging Face estate and its standard

> **minetl is an independent data product with its own estate (D153, 2026-12-21).** The owner:
> "I mean just leave / deprecate for now -- come back to how to integrate this data with them later
> (ama, ama-*)". Every id in this document is therefore `drksci/minetl` or `drksci/minetl-<noun>`,
> by the same hierarchical rule; the `drksci/ama` and `ama-*` plan is deferred. **The existing AMA
> site, explorer and the data in this repository stay exactly as they are**: they keep building from
> `data/` in git and are not switched to the Hub. So, in this design: the site build reading a Hub
> edition (S1.6's second half, PP9's site part), slice 20 (`data/` out of git) and the removal of
> `is_legacy` from the existing explorer and committed data are **not part of minetl** and wait for
> the integration design. What minetl publishes has no `is_legacy` from its first edition (D148), and
> the Irvinebank test report is a minetl page. Integrating minetl's data with AMA is a later,
> separate design item: out of scope for now.

### 6.0 Two kinds of thing: raw and materialised (D149)

Everything on Hugging Face is one of two kinds.

1. **Raw.** What upstream published, byte for byte and immutable: the originals in the public
   bucket, addressed by SHA-256, and the per-source `source` layer in `minetl-sources` and
   `minetl-environment`. It is the evidence, and everything else can always be re-derived from it.
2. **Materialised.** Everything expressed through our ontology: the harmonised tables, the
   registry, the enrichment streams, derived and modelling products, and inferred values. Each
   carries ontology terms, provenance and confidence, and each is reproducible from the raw kind
   plus a pinned version of the catalogue and ontology, recorded in its edition.

**Materialised data is never edited by hand, only rebuilt.** A correction is a change to the
catalogue, a mapping, a rule or an override file, followed by a rebuild; raw data is never changed
at all, only added to.

| Where | Kind | Holds |
|---|---|---|
| bucket `drksci/minetl`, `originals/<product>/<sha256>.<ext>` | raw | files as fetched: documents, plans, zips, pages |
| `drksci/minetl-sources`, `source/<source_id>/` | raw | each mine source as its publisher served it |
| `drksci/minetl-environment`, `source/<dataset>/` | raw | rainfall, gauges, stream networks, grids as served |
| `drksci/minetl-sources`, `harmonised/<source_id>/` | materialised | each source in our schema and vocabularies |
| `drksci/minetl-environment`, `harmonised/<dataset>/` | materialised | COG or Zarr with index tables; time series as Parquet |
| `drksci/minetl` (dataset) | materialised | the registry, ids and aliases, status, fill rates, views |
| `drksci/minetl-documents`, `minetl-plans` | materialised | text, parts, classifications and stream tables read from the originals |
| `drksci/minetl-imagery` | materialised | windows cut and stored as COGs, with their index; the service that served them is the raw side, recorded by request and hash |
| `drksci/minetl-derived` | materialised | enrichment levels, scores, inferred values, conditions by weather, modelling products |
| `drksci/minetl-osm` | materialised | the OpenStreetMap extract as read and every table worked out from it, under ODbL (D171) |
| `drksci/minetl-publications` | materialised | dossiers and reports assembled from the above |
| bucket `drksci/minetl-ops` (private) | neither | state, leases, caches, run records: operational, rebuildable, not data |

A reader who wants the evidence goes to the first three rows; a reader who wants answers goes to
the rest, and every materialised row says which raw objects and which catalogue version it came from.

**The estate's own page: minetl (D152).** The pipeline and this estate are one product, named
**minetl**, with its page at `drksci.com/dossier/minetl`: status, dataset and table cards, and later
facet cards, the ontology, sources and licences. minetl is the product name and the site path only;
repository ids stay `drksci/minetl` and `drksci/minetl-sources` as the naming rule gives them. Every card
on the Hub says "part of minetl" and links there. Slice 1 builds a minimal page (SPEC-DEPLOY
section 8). The explorer and the existing pages are untouched and out of scope for now.

### 6.1 Repositories

All under the user account `drksci` (D52). Every dataset repository is public (D94, D107): a free account's
public storage is "best-effort" and its private storage allowance is 100 GB [R], and the dataset
viewer on a private repository needs a paid plan [R]. So public is both the owner's preference and
the cheaper side.

**The naming rule (D113; it replaces the names of D40 and SPEC-HF section 1).** The project's root
name is `drksci/minetl`. A reader who knows that name can guess every other.

| Kind | Name pattern | Visibility | Examples |
|---|---|---|---|
| Dataset, the entry point | `drksci/minetl` | public | the registry; `hf://datasets/drksci/minetl` |
| Dataset, any other | `drksci/minetl-<noun>`: one plain word, plural where the word has a plural, for what the repository holds | public | `minetl-sources`, `minetl-documents`, `minetl-plans`, `minetl-imagery`, `minetl-environment`, `minetl-derived`, `minetl-publications` |
| Bucket, public | `drksci/minetl`, the same name as the entry point; what it holds is a top-level prefix, never another bucket | public | `hf://buckets/drksci/minetl/originals/<product>/<sha256>.<ext>` |
| Bucket, operations | `drksci/minetl-ops`; prefixes `code/`, `state/`, `staged/`, `quarantine/`, `runs/`, `cache/` | private, the only private thing | `hf://buckets/drksci/minetl-ops/code/<git sha>.tar.gz` |
| Collection | `drksci/minetl` | public | lists every dataset and the public bucket |
| Job | `minetl-<verb>` | n/a | `minetl-ingest`, `minetl-enrich`, `minetl-weather` (the site is deployed from the owner's machine, D150, not by a Job) |
| Folder in a dataset | `<table>/<country>/<admin1>.parquet` by place, `<table>/<source_id>/…` by source; lower case, `snake_case`, the table's name equal to its viewer config; never `key=value` | | `sites/AU/AU-QLD.parquet`, `harmonised/au_sa_mindep/bucket-00.parquet` |
| Binary file in a dataset | `files/<aa>/<sha256>.<ext>` | | section 6.2 |
| Local layer (`catalog/storage.yaml`) | the same word as the remote folder or prefix it mirrors | | `raw`, `originals`, `source`, `harmonised`, `registry` |
| Scratch | `drksci/minetl-test-<purpose>`, deleted when the test is done | private | replaces the form of `ama-slice-test` |

Three rules behind the table. Hierarchy lives in folders and prefixes, not in more repository names:
a new kind of thing gets a repository only when it has its own readers, licence mix or size (the
test SPEC-HF section 1 already used). No name carries a layer's old metaphor, a version, a date or a
visibility word. A name is never reused for something else; a renamed repository keeps the Hub's
redirect [I].

Changes from the names used until now: originals go to a new public bucket `drksci/minetl`, under
`originals/`; the existing private bucket `ama-evidence` is deprecated and kept, not renamed (D153) (the layout below that prefix is SPEC-INGEST 4.5's, unchanged:
`originals/<product>/<sha256>.<ext>` and `originals/<product>/<table>/<sha256>.ndjson.zst`);
`ama-work` becomes `minetl-ops`; `ama-rasters` becomes `minetl-imagery`, the word a reader would look for,
with terrain products inside it and said so on the card; `ama-restricted` is not created (D107).

**A bucket and a dataset with the same id.** Not verified. The Hub's documentation read this session
gives buckets their own address space (`https://huggingface.co/buckets/<owner>/<name>`,
`/api/buckets/<owner>/<name>`, `hf://buckets/…`) [R] and says nothing on whether a bucket may share an
id with a dataset [U]; models, datasets and Spaces may share one across types. `huggingface_hub` 2.7.0
has `move_bucket(from_id, to_id)` [R, the installed library; not run], so the existing bucket can be
renamed and not copied. NM1's first step is that rename. If the Hub refuses the shared id, the bucket
is `drksci/minetl-originals` (the dataset pattern applied to the bucket: one plain plural noun) and its
objects sit at its root with no `originals/` prefix; nothing else in this document changes.

| Repository | Kind | Holds | Visibility | State |
|---|---|---|---|---|
| `drksci/minetl` | dataset | the registry: `sites`, `site_members`, `features`, `sources`, `ontology`, `site_items`, `site_dossiers`; app files; `status/`; `editions/` | public | **create now** (PP5), first data at PP7 |
| `drksci/minetl-sources` | dataset | `source` (one config per source), `harmonised`, `harmonised_features`, `harmonised_full`, `manifests` | public | **create now** (PP5), first data at PP7 |
| `drksci/minetl-imagery` | dataset | imagery chips, aerial frames, terrain products, with index tables | public; non-commercial items labelled per row and on the card (D107) | create with its card when ES2 starts (data exists today under `data/imagery`) |
| `drksci/minetl-documents` | dataset | `documents`, `document_sites`, `pages`, `page_previews`, files | public | create with its card when EN2 starts (the index lands first) |
| `drksci/minetl-plans` | dataset | figures and their tables (SPEC-MAPS-DATASET) | public | create when PL2 has its first figure |
| `drksci/minetl-environment` | dataset | outside datasets that modelling reads: rainfall, gauges, stream networks, regolith, geology, drillholes, geophysics (11.19) | public; forecast rows from a non-commercial feed labelled | create with its first source (EV1) |
| `drksci/minetl-derived` | dataset | analysis and model outputs keyed to sites | public | create when its first table exists |
| `drksci/minetl-publications` | dataset | map sheets, guides, card images | public | create with the first publication |
| `drksci/ama-restricted` | dataset | n/a | n/a | **not created** (D107). If a source is ever marked `redistribute: false` it is simply not published; where it would then be kept is decided at that time |
| `drksci/minetl` | bucket | `originals/`: every original as retrieved, content-addressed, immutable, unredacted | public (D113) | to create at slice 5 (NM1); fallback id `drksci/minetl-originals` if a bucket and a dataset cannot share an id [U] |
| `drksci/ama-evidence` | bucket | the originals and staged files of the four staged Queensland sources | private | **exists; deprecated (D153), kept**: still read as the source of those four until `minetl-ops/staged` replaces it; the owner decides on deletion |
| `drksci/minetl-ops` | bucket | code bundles, state archives, staged tables, quarantine, run records | **private**: operational, not a dataset (the one exception of D107) | **create now** (PP5) |
| `drksci/ama-slice-test` | dataset | the fixture of 2026-12-13 | private | **exists; deprecated (D153), kept**; the owner decides on deletion |

A repository that does not exist yet is named in the others' cards without a link, and gains one
when it is created; the cards are generated from one file, so this is a one-line change.

Why not create every repository empty today: an empty public dataset with a card is a broken promise
to whoever finds it, and the collection would be mostly placeholders. Each is created one task before
its first data.

### 6.2 Layout standard

1. **Plain folders, never `key=value`.** SPEC-HF section 2 asked for hive folders
   (`country=AU/admin1=AU-QLD/`, `source=<id>/`). DuckDB 2.0.1 reads such a folder key as a column
   that **overwrites** the file's own column of that name: registry sites with a null `admin1` read
   back as `'_'`, and four tables (`au_nat_mineview`, `au_nat_occurrences`, `au_nsw_mineview`,
   `au_vic_shafts`) have their own `source` column [T, hf-store session; not repeated here]. Every
   key a reader needs is a column inside the file.
2. **The repository path equals the local path** below the repository's root, so a pull is a copy
   and a hash comparison needs no mapping. `drksci/minetl` is rooted at `data/registry/`;
   `drksci/minetl-sources` at `data/`.
3. **One folder per table**, named as its config, for every table that is new. The registry
   repository's existing tree is today's `data/gold` tree, unchanged: the explorer reads those paths
   in the browser from `index.json`, and D64's contract is that entries are added, never renamed
   (D121). Its viewer configs are written by hand in the card's YAML [R] and point at the paths as they are. Files inside are `<country>/<admin1>.parquet` for
   tables partitioned by place, `<source_id>/bucket-NN.parquet` for tables partitioned by source,
   `part-NNNNN.parquet` otherwise.
4. **Few, larger files.** Under 10,000 entries a folder and 100,000 files a repository (SPEC-HF
   section 3). Binary files are content-addressed: `files/<aa>/<sha256>.<ext>`.
5. **Reserved top-level names**, the same in every repository: `README.md`, `editions/` (registry
   only), `status/` (registry only), `ids/` (registry only), `files/`.

```
drksci/minetl                               drksci/minetl-sources
  README.md                                README.md
  sites/AU/AU-QLD.parquet                  source/au_sa_mindep/bucket-00.parquet
  sites/AU/_.parquet                       harmonised/au_sa_mindep/bucket-00.parquet
  site_members.parquet                     harmonised_features/au_vic_shafts/bucket-00.parquet
  features/AU/AU-QLD.parquet               harmonised_full/au_qld_coal/part-00000.parquet
  views/*.parquet                          manifests/manifests.parquet
  ids/aliases.parquet                      manifests/au_sa_mindep.json
  site_items/AU/AU-QLD.parquet
  site_dossiers/AU/AU-QLD.parquet
  index.json, points/, explore/, regions.json, sources.json, attributes.json, …
  sources/sources.parquet, ontology/terms.parquet      (new, for the viewer)
  status/sources.parquet, status/run.json
  editions/<id>.json, editions/current.json
```

### 6.3 The card standard

Every `README.md` is generated by `ama.hub.cards` from one template and `catalog/publish.yaml`. No
card is edited by hand. The same sections, in the same order, in every repository:

| # | Section | Content |
|---|---|---|
| | YAML header | `license: other` (several source licences; never one it does not have), `pretty_name`, `tags` (fixed set: `mining`, `geoscience`, `australia`, `abandoned-mines`, `open-government-data`, plus per-repository ones), `size_categories`, `configs` (one per table, each with `data_files` globs and the single split `train`) |
| 1 | Summary | the status badge (section 8.4); two sentences; the edition id and its date |
| 2 | Tables | one row per config: grain, key, row count, what it is for |
| 3 | Keys | the keys this repository mints and the ones it references (section 6.4) |
| 4 | Vocabularies | the classification columns and the vocabulary each uses, linked to `ontology` in `drksci/minetl` (section 12) |
| 5 | Licence and attribution | one row per source or publisher: licence, evidence (`confirmed` or `inferred`; an inferred licence is flagged in this table and in the attribution line, D109), the exact attribution text, checked date; and the statement that upstream terms govern upstream data |
| 6 | Provenance | how a row is traced to its source row; what is inferred and how it is marked |
| 7 | Edition | id, commit, tag, pipeline versions; the per-source status table of this edition (registry) or a link to it |
| 8 | How to load | DuckDB over `hf://datasets/<repo>@<tag>/…`; `datasets.load_dataset(<repo>, <config>, revision=<tag>)` |
| 9 | Related datasets | one row per repository of the estate, with what joins to what and by which key; the collection link |
| 10 | Known gaps and safety | sources stale or held back; the safety notice |

`configs` with `data_files` globs is the Hub's documented manual configuration [R]. Whether
`**` globs over `<country>/<admin1>.parquet` resolve as intended is checked by the viewer API in PP7
(SPEC-HF section 8's test).

**Croissant.** The Hub generates Croissant JSON-LD for a dataset from its viewer metadata at
`https://huggingface.co/api/datasets/<repo>/croissant` [R]. Nothing is written by us; a public
repository with valid configs gets one. Whether `license: other` and per-table descriptions come
through in a useful form is **unverified**; ES1 reads the generated file for `drksci/minetl` and records
what it says. If it is poor, a hand-written `croissant.json` is not added: the card is the contract.

**Collection.** One Hub collection `drksci/minetl` lists the public repositories in the order of the
table in 6.1. The site footer and the GitHub README link to the collection, not to single
repositories. Creating and ordering a collection through `huggingface_hub` was not re-read this
session [U]; ES1 checks the call.

### 6.4 Keys and links

| Key | Form | Minted by | Referenced from |
|---|---|---|---|
| `ama_id` | `AMA-` + 10 base32 | registry | every repository |
| `site_uid` | `<source_id>:<native_id>` | harmonised | `site_members`, `source` tables |
| `feature_uid` | `<source_id>:<native_id>` | harmonised features | `features`, `site_items` |
| `source_id` | `au_qld_minocc` | catalogue | every table |
| `document_id` | `ama://doc/<jurisdiction>/<system>/<upstream id>` (SPEC-IDS) | document connectors | documents, plans, `site_items` |
| `figure_id` | `<document_id>/p<page>/fig<n>` | plans pipeline | plans, `site_items` |
| `artifact_id` | `ama://artifact/sha256/<hex>` | whichever step writes the bytes | rasters, documents, plans |
| `link_id` | `ama://link/<system>/<upstream id>` (new kind; SPEC-IDS gains a row) | link-only connectors | `site_items` |
| `edition` | section 7.1 | publish | everything |

A row never holds a path or a host of another repository. To find an item, a reader joins on the key
within the same edition; the manifest says which commit of which repository that is.

**Links a person can click.** Three forms exist in the Hub's documentation [R]; none was tested in
this session, and the site uses one only after ES1 has opened it for a real key:

| Form | Shape | Mark |
|---|---|---|
| Filter API | `https://datasets-server.huggingface.co/filter?dataset=drksci/minetl&config=sites&split=train&where="ama_id"='AMA-…'` (JSON) | R |
| SQL console share link | `https://huggingface.co/datasets/drksci/minetl?sql_console=true&sql=<encoded query>` | R; how configs are named inside the query is unverified |
| Embedded viewer | `https://huggingface.co/datasets/drksci/minetl/embed/viewer` with subset, split and filter parameters | R that the parameters exist; their spelling not read |

The "share a row" link (`…/viewer/<config>/<split>?p=<page>&row=<n>`) is positional and moves when
rows are added, so it is not used. Filtering and search work on the first 5 GB of a dataset [R], far
above the registry's size.

## 7. Editions

### 7.1 Identity

`<date>-<digest>`: the UTC date the run started and the first ten hex characters of the sha256 over
the sorted `(repository, path, file sha256)` of every data file in the edition. Two builds of the
same content on the same day have the same id; the same content on another day is detected before
any id is needed, because nothing changed and nothing is published.

### 7.2 Publishing

For each repository, in the order sources, registry, then the others:

1. read the head commit once; list its files at that commit with `list_repo_tree`, which gives each
   file's sha256 (LFS or Xet hash) [R, hf-store session];
2. keep the staged files whose hash differs, and the deletions (files there that the build no longer has, limited to sources that succeeded this run and to the
   paths this Job owns, 7.5);
3. the gate refuses any file a public repository may not hold (section 9);
4. if anything remains, one `create_commit` with `parent_commit=<head>`. The Hub refuses it with
   HTTP 412 if the branch moved [T, hf-slice run], and the run stops as `failed` having changed
   nothing in that repository.

Then, on the registry, a **second commit** that writes `editions/<id>.json`, `editions/current.json`
and `status/`. Then `create_tag("edition-<id>")` in every repository the edition touches: on the
registry at the manifest commit, elsewhere at the data commit.

This is two commits on the registry for one edition, where SPEC-HF asked for exactly one per
repository (finding 6). The manifest has to name the registry's own data commit, which cannot be
known before that commit exists; two commits is the plain way. An edition exists when its manifest
does. A run that dies between the data commits and the manifest leaves commits no reader resolves to;
the next run sees the files already there and writes only the manifest.

### 7.3 Manifest

`editions/<id>.json` (schema version 1):

| Field | Content |
|---|---|
| `edition`, `created_at`, `previous` | identity and the edition before |
| `code` | git commit of the bundle, `PIPELINE_VERSION`, `EXTRACT_VERSION`, registry and enrichment versions, `uv.lock` sha256 |
| `repositories` | for each: id, visibility, data commit, tag, and whether it changed in this edition. A repository an edition did not touch is listed with the commit and tag it last had, so **one edition id pins the whole estate** |
| `tables` | for each config: repository, row count, files with sha256 and bytes |
| `sources` | for each source: status, `content_sha256`, rows, `last_success_at`, gate decision and its basis |
| `analyses` | every `analysis_id` whose output is in the edition (SPEC-VERSIONING) |
| `not_deterministic` | the paths excluded from byte comparison (section 2.3) |
| `changes` | rows added, removed and changed per table and per source against `previous`: the changelog, and the list of pages to regenerate |

`editions/current.json` holds `{"edition": "<id>"}` and nothing else.

### 7.4 Rollback and retention

- **Roll back** by one commit on the registry that sets `editions/current.json` to an earlier
  edition (`python -m ama.ops rollback <id>`). Tags are immutable and consumers resolve editions to
  commits, so nothing else moves. The next run then sees `main` ahead of `current`; it restores from
  `current`, builds, and publishes over `main` as a normal diff.
- **Tags** of public editions are kept. History is squashed only past a few thousand commits (Hub
  guidance, SPEC-INGEST section 12); at one or two commits a week that is decades away.
- **State archives:** the last three. **Quarantine:** 90 days. **Run records:** all (kilobytes each).
- A **DOI** is minted only on the owner's word, because it locks the repository (SPEC-HF section 5).

### 7.5 Who writes what, held editions, and consistency (D117, D121)

Two Jobs publish. Each owns paths and neither writes or deletes outside its own.

| Job | `drksci/minetl` | Other repositories |
|---|---|---|
| `minetl-ingest` | `sites/`, `site_members.parquet`, `features/`, `points/`, `explore/`, `views/`, `index.json` and the other explorer files, `sources/`, `ontology/`, `ids/`, `catalog-overlay/ingest/` | `minetl-sources`, all of it |
| `minetl-enrich` | `links/`, `site_items/`, `site_dossiers/`, `catalog-overlay/enrich/` | `minetl-documents`, `minetl-plans`, `minetl-imagery`, `minetl-derived` |
| whichever holds the lease | `editions/`, `status/`, `README.md` | each repository's `README.md` |

**One lease.** `locks/publish.json` in `drksci/minetl-ops` is taken by either Job before its first
commit and released after its manifest; the other waits up to its timeout and then ends having
published nothing.

**Enrichment is stamped.** Every enrichment table carries `registry_edition`, the ingestion edition
whose `sites` it was built against. An edition check (section 10) asserts that every `ama_id` in
`site_items`, `site_dossiers`, `document_sites`, `figure_sites` and `artifact_sites` is a site of the
edition being published or an alias in `ids/aliases.parquet`. After an ingestion edition that merges
or retires sites, the enrichment rows are carried through the alias table in the same run, so the
check holds without waiting for enrichment.

**Held editions (D117).** Outcomes are now `ok`, `degraded`, `held` and `failed`.

| Outcome | Published | `current.json` moved | Deployed |
|---|---|---|---|
| `ok` | to `main` | yes | yes |
| `degraded`: only sources kept at last good or quarantined, and no id retired without an alias | to `main` | yes | yes; the stale sources are named on the site |
| `held`: any other warning or threshold crossed (a registry row fall, a mapping changed by the overlay that moved more values than its limit, an enrichment check) | to the revision `held/<edition>`, not `main` | no | no; badge amber, a Discussion comment with the reason; `ops release <id>` publishes it, or the next run supersedes it |
| `failed` | status only | no | no; badge red |

The thresholds start conservative, so early runs will hold more often than they need to, and are
tuned from the run history by pull request. **The site deploys at most once a day.** The deploy Job
is started only if the last deploy is older than 24 hours or the edition is an ingestion edition;
enrichment editions between deploys are batched into the next one.

**The site's cache key** is derived from the edition id, not from a hash of `index.json`
(`src/ama/pages.py`), so a change to a site dossier alone refreshes its page.

## 8. Orchestration on Hugging Face Jobs

### 8.1 The Job

| Setting | Value | Mark |
|---|---|---|
| Kind | scheduled Job, `create_scheduled_job` | R |
| Schedule | `17 18 * * 0` (UTC; Monday about 04:17 in Brisbane), as `sync.yml` today | n/a |
| Flavor | `cpu-basic`: 2 vCPU, 16 GB, 50 GB disk, $0.01 an hour, billed by the minute | R |
| Timeout | `2h`, set explicitly: the default is 30 minutes | R |
| Attempts | 1. A retry of the whole Job repeats every request; the run's own retry pass is the retry | R that `attempts` exists |
| Image | `python:3.12` with `uv` installed at start | I: any public image is accepted |
| Secret | `HF_TOKEN`: fine-grained, write to the `drksci/minetl*` repositories and buckets | R that Jobs take secrets |
| Cloudflare credentials | **none on Hugging Face** (D150, replacing D115): the site is deployed by `wrangler` already signed in on the owner's machine | D |
| Namespace | `drksci` | n/a |

Jobs need a positive credit balance [R]; the owner reports the account is funded.

### 8.2 Entry point

`python -m ama.job run`, the shape of the unmerged `claude/hf-store` branch's `job.py`, in this
order. Each step writes one line to the log and one entry to the run record.

1. **Boot.** A one-line container command downloads `code/current.json` and the bundle it names from
   `drksci/minetl-ops`, verifies the sha256, unpacks, and runs `uv sync --frozen`.
2. **Preflight.** Token valid and scoped; PROJ data directory set from `pyproj.datadir` and one
   transform checked against a known answer (the Northern Territory failure); the pinned certificate
   of D70 present and more than 30 days from expiry; free disk; DuckDB and pyarrow versions equal
   `uv.lock`. Any failure: run `failed`, nothing fetched.
3. **Lease.** Write `locks/ingest.json` (run id, expiry) to the work bucket if none is live. The real
   guard against two writers is `parent_commit`; the lease only saves a wasted run.
4. **Restore** the edition and, if it matches, the state archive (section 4.4).
5. **Extract** (`ama_extract`), then a retry pass for sources that failed for a transient reason.
6. **Build** (`ama_build`), with the deletion preview first (section 4.3).
7. **Registry**, licences, app files.
8. **Checks** (section 10). An error ends the run as `failed`.
9. **Publish** (section 7.2).
10. **Save state**, only if step 9 published to `main`.
11. **Record and report** (section 8.4).
12. **Deploy.** Not done by the Job (D150). The Job moves the `latest` pointer; `ama deploy` on the
    owner's machine sees the new edition and deploys it (section 14).

Time budget: 20 minutes a source by default (`max_minutes`), 90 minutes for extraction as a whole,
inside the 2-hour timeout.

### 8.3 Code delivery, and the bootstrap

The GitHub repository is private and the Job cannot read it; no Job holds a GitHub token (D115). `python -m ama.ops push-code`
builds a tarball of `src/`, `catalog/`, `pyproject.toml`, `uv.lock` and the stage manifests at a
clean commit, uploads it as `code/<git sha>.tar.gz`, and points `code/current.json` at it. It is run
by a person with a Hugging Face login (the owner now has one locally) or by the bootstrap workflow.
The Job records the commit it ran in the edition manifest. The review showed why that cannot be left to memory: a licence flag changed to `redistribute: false`
in git would go on being published until someone pushed a bundle. So `deploy.yml`, on a push to `main`
that touches `src/`, `catalog/`, `apps/web/` or `site/`, uploads the bundle as its last step, and
`ops status` fails when the bundle is behind `main` on those paths (D121). The bundle also carries
`tests/test_data_contract.py` and the ontology reference check (moved from `docs/ontology-proposed/`
into `src/ama/`), which the Job's checks run.

`bootstrap.yml` is one manual workflow on `ubuntu-latest` using the Actions secret
`HUGGINGFACE_TOKEN`: create the repositories and the work bucket, push the code bundle, upload the
staged tables, and create or replace the scheduled Job. It is run once, and again only to change the
schedule. Its minutes are metered (a few per run).

### 8.4 Run records, and how the owner learns of a failure

- Every run, whatever its outcome, writes `runs/<run id>.json` to the work bucket: steps with
  durations, per-source status, requests and bytes per host, what was published, cost estimate from
  minutes, and the last 200 log lines of a failed step.
- Every run commits `status/run.json` and `status/sources.parquet` to the registry, including a
  `failed` run that publishes no data. The site's data page and the dataset card read them.
- The Job exits non-zero only when `failed`, so the Jobs list shows it.
- **Badge (D105).** Every run also writes `status/latest.json` and `status/badge.json`. The second is
  in the shape a shields.io endpoint badge reads (`schemaVersion`, `label`, `message`, `color`): the
  message is the edition and its date, the colour green, amber or red for `ok`, `degraded`, `failed`.
  The registry's card shows the badge by pointing shields.io at the file's public `resolve/main` URL.
  Whether shields.io can read a file served through the Hub's redirect is **unverified**; ES1 tests
  it, and if it cannot, the Job writes `status/badge.svg` itself and the card embeds that. The site's
  pages and dossiers print "Data edition X, date; N sources stale" from `status/latest.json`.
- **Push (D105).** On a `degraded` or `failed` run the Job comments on one pinned Discussion,
  "Pipeline status", on `drksci/minetl` (opening it the first time): outcome, the sources affected and
  why. A weekly digest of automated vocabulary changes goes to the same Discussion (section 12.4).
  Whether Hugging Face notifies a repository's owner of a comment made with the owner's own token is
  **unverified**, and doubtful, since a person is not usually notified of their own posts; PP8 tests
  it. If it does not notify, the choices are a second account's token for the Job or the owner
  watching the badge, and that goes back to the owner.
- **A missed run** raises nothing by itself. `python -m ama.ops status` prints the age of the
  last run and of each source and exits non-zero past the limits; the site build runs it and fails loudly on a registry more than 15 days old.
  The badge is the passive signal for the same thing: it carries the date.

### 8.5 Other Jobs

| Job | Flavor | When | Section |
|---|---|---|---|
| `minetl-ingest` | `cpu-basic` | weekly | this one |
| (deploy) | not a Job: `ama deploy` on the owner's machine (D150) | by hand, or by a launchd timer or the self-hosted runner when `editions/current.json` changes | 14 |
| `minetl-enrich` | `cpu-basic` | after an edition, and nightly for backfill while a budget remains | 11 |
| `minetl-enrich-browser` | `cpu-basic`, an image with Chromium | on demand, for link-only connectors that need a browser and whose terms allow one | 11.7 |
| `ama-ocr` | a GPU flavor chosen by task H4 | on demand, under a budget | 11.5 |

## 9. The licence gate

One function, `ama.hub.gate.destination(item) -> "public" | "withheld" | "link_only"`, called by the
publisher for every file and by enrichment for every item. It only narrows. As decided by the owner on
2026-12-21 (D109, replacing the override list of D93; D107):

| Input | Outcome |
|---|---|
| a source with `redistribute: true` | **public**, whatever `licence_evidence` says |
| a source with `redistribute: false` | **withheld**: fetched and processed if useful, never published anywhere. None exists today |
| a document, figure or image whose licence allows redistribution, including non-commercial and share-alike terms | **public**, labelled with its `licence_class` on every row and file and called out on the card |
| a link-only item (terms allow discovery, not copying) | never copied: our catalogue fields and the permalink are published |
| a report file with no licence stated (class `OPEN_FILE`) | **public** (D114, superseding D55): copied and published like everything else, with `licence: not stated` on the row and shown on the card and the dossier |

**Evidence is shown, not gated.** `licence_evidence` (`confirmed` or `inferred`) is carried per source
into the published `sources` table, the card's licence section and the attribution line, where an
inferred licence is flagged as such ("licence inferred, not confirmed by the publisher"). South
Australia and Tasmania are the two today. There is no override list: `catalog/publish.yaml` has none,
and D93's mechanism is withdrawn.

**Non-commercial material** (Queensland's aerial photographs and 1 m LiDAR, CC BY-NC 4.0) is public
(D107). Each row and file carries `licence_class: OPEN_NON_COMMERCIAL` and the licence; the card of
`drksci/minetl-imagery` says in its licence section, before the table, that part of the repository may
not be used commercially and how to filter it out.

Tests: the publisher refuses every file of a source with `redistribute: false` before any network
call; an item of class `LINK_ONLY` never has bytes in any repository (Trove is the case today: its
`robots.txt` forbids automated search of the site and its content is not ours to hold); every published row has a
non-null `licence`, `licence_class` and `licence_evidence`; a card generated for a repository holding
non-commercial items contains the call-out.

**The registry is built from all sources** (D109, adjusting D99). With nothing restricted there is
one registry and one set of ids. D99's rule is kept in reserve, stated once: if a source is ever
marked `redistribute: false` its rows are left out of the registry build, and it must take a priority
number higher than every published source of its country so that leaving it out cannot change an
`ama_id`. PP5 keeps the test for that.

**Cards.** `license: other`, then the per-source table of section 6.3, generated from the catalogue
(`ama.licences` already produces the same content as `LICENCES.md` and `sources.json`).

**Sensitivity is a second input, and it is not a licence question (D31).** "Everything public" is
about licences. D31 stands: heritage places and restricted places are never published "even if a
source contains them", and SPEC-IMAGERY 5 rule 5 allows no public chip for a withheld site. The gate
therefore reads `sensitivity` per row and per site as well as the source's `redistribute`: a withheld
row is left out of every public table, and nothing derived from a withheld site (imagery, document
links, a site dossier) is published. SPEC-HF section 8's gate test, which expects an inferred-evidence
source to be refused and to land in `ama-restricted`, is replaced by the tests of this section.

**`commercial_use` (D119).** Every item carries `allowed`, `not_allowed` or `unknown`, derived from
its licence class: `OPEN` and `OPEN_SHARE_ALIKE` are `allowed`; `OPEN_NON_COMMERCIAL` is
`not_allowed`; `OPEN_FILE`, `LINK_ONLY`, `UNKNOWN`, and anything from a source whose licence evidence
is `inferred`, are `unknown`. The gate does not act on it. A product that is sold reads it and leaves
out everything not `allowed`. Whether anything will be sold is not decided.

## 10. Data quality

| Layer of defence | What | When | On failure |
|---|---|---|---|
| Admission | section 5.2 | per source, before raw is replaced | that source quarantined |
| Schema contract | `schema.HARMONISED` and the registry schemas, exact column order and types; the generated attribute registry | in `ama_build` and `ama.registry` | component error: that source keeps its last good files; the run is `degraded` |
| Edition checks (`ama.quality.checks`) | today's `checks.py` errors (unique `site_uid`, counts equal the manifest, enums, mapping reads only existing fields), plus the registry contract: every member has a harmonised row, `member_count` agrees, every located harmonised row is a member, files under 25 MB, the index lists exactly the files on disk | after the registry, before publish | run `failed`; nothing published |
| Drift report | registry row count against the previous edition (a fall of more than 2 % with no source `failed` or `quarantined` is an error); retired `ama_id`s: an id of the previous edition that is neither present, aliased in `ids/aliases.parquet` nor tombstoned is an **error at any rate** (D118) | with the edition checks | as stated |
| Referential check | every `ama_id` in an enrichment table is a site of this edition or an alias (7.5) | with the edition checks | `held` |
| Acceptance on the published edition | `tests/test_data_contract.py` run against a directory filled by `snapshot_download` of the edition | PP7 once; then by `python -m ama.ops verify <edition>` on demand and in the site build | the deploy step of the Job is skipped and the run is `failed` |

`tests/test_data_contract.py` reads paths through `config.DATA`. PP1 changes only the layer names in
it (`"bronze"` to `"source"`, `"silver"` to `"harmonised"`, `"gold"` to `"registry"`) and nothing
else; no assertion is removed or loosened (AGENTS.md). Pointing it at a published edition
needs no edit at all: `AMA_ROOT` already selects the tree.

The 2 % figure is a proposal with no history behind it. PP3 reports what the last
weeks' data would have triggered before they are fixed.

## 11. Enrichment and the dossier

### 11.1 What it is and when it runs

Enrichment starts from a published registry edition. For each site it retrieves and collates what
else exists: reports and their text, plans and sections, imagery and terrain, tenements, heritage and
archive records, links to outside collections. It writes each kind to its standard repository, writes
the links, and assembles one dossier per site.

It has three layers, **discover, triage and streams**, set out in 11.10 to 11.15 (D130 to D134).
Its default is bulk, automated and upfront: whole catalogues harvested and linked to every site,
files acquired in priority order, and research by a model only for the gaps that leaves. It is
developed on a Queensland exemplar set, procedural code before inference, and widened through
measured gates.

| Trigger | What is processed |
|---|---|
| after every registry edition | sites that are new or whose registry row changed (from the manifest's `changes`), and documents whose index row changed |
| backfill, nightly while a budget remains | sites not yet enriched, in the order of the acquisition queue: interest tier, jurisdiction rank, score, `ama_id` (SPEC-RESOURCES section 5; SPEC-INTEREST) |
| by hand | named sites: `python -m ama.enrich --sites AMA-AV7MT7WMSC` |

Its output is published as part of an edition: an enrichment run publishes a new edition whose
manifest carries the registry's commit unchanged and new commits for the repositories it wrote.

### 11.2 Components

`ama_enrich` is a CocoIndex app with its own environment. The pattern is the core pipeline's.

| Component path | Layer | Unit | Memoised on | Does |
|---|---|---|---|---|
| `/harvest/<system>` | discover | one catalogue (GSQ, QDEX, WAMEX, GEMIS, a heritage register, …) | connector keys; probe as memo state | lands the whole index through the connector, with admission checks |
| `/link/<system>/<admin1>` | discover | one system in one region | hashes of the index and of the region's registry file; `LINK_VERSION` | set-based linking in DuckDB (11.4); declares candidates and link rows for every site |
| `/research/<level>/<subject>` | discover | one site or group at one level (R1 to R3) | subject, level, prompt version, inputs hash | queries, or a model or agent run; declares candidates, facts and a `research_runs` row (11.11) |
| `/document/<document_id>` | triage | one document | index row hash; file sha256; `DOC_VERSION` | acquires the file if the gate and the budget allow; text (11.5); splits into parts; classifies each part to a stream (11.13) |
| `/stream/<stream>/<part_id>` | streams | one part in one stream | part hash; the stream's processor version | the stream's extraction; declares rows of the stream's table (11.14) |
| `/site/<ama_id>` | collate | one site or group | the site's registry row hash; the keys linked to it | score, target and level (11.15); declares the site's `site_items` and site dossier fragment |

Imagery and terrain are captured by selection (11.3, 11.9), not inside `/site/<ama_id>`.

Three CocoIndex behaviours make this work:

- **A budgeted slice is a selector, not a shorter list.** `app_main` always mounts every site and
  every document. Each run passes `component_selector` the paths of the slice it can afford. The
  rest are "not run, and not treated as gone" [R], so yesterday's output is not deleted because
  today's budget did not reach it. Mounting a shorter list instead would delete it.
- **A component that runs out of budget raises.** Nothing is memoised and it is retried next run
  [R]. Work already written to evidence is content-addressed and is not fetched again.
- **One item failing does not stop the others** [R]; failures become rows of an `enrich_status`
  table of the same shape as section 5.3.

Mounting 136,000 site components on every run, most of them unselected, has not been measured [U].
If it is slow, sites are mounted under a `component_subpath` per region and tier and the selector
names prefixes.

Components declare small per-item files (`localfs`); a plain, deterministic compaction step then
writes the published Parquet tables from them. CocoIndex has no Parquet target [R].

### 11.3 Tables

**Enrichment collates; it does not redefine (D121).** The table below was first written as new
tables. It is now a map of where each product's own tables are published. Each keeps the definition
of its specification: documents and their relations are SPEC-MODEL 9.3's `documents` view and
relations table (`link_rule`, `provenance`, `confidence`, int32 `basis`, all five provenance codes);
figures are SPEC-MAPS-DATASET section 2, `figure_sites` with its own columns and evidence values;
imagery is SPEC-IMAGERY section 4 with `imagery_scenes`, `analysis_id` and `inputs_id` (D37) and
D88's readings; the queue is the `acquisition_queue` of SPEC-RESOURCES 5 and D47. Where a
specification lacks the D77 companions or the classification columns, they are added in that
specification, once. `link_method` (section 12) is a published crosswalk of SPEC-MODEL's
`link_rule`, not a second column. `terrain_products` and `artifact_sites` are proposed additions to
SPEC-IMAGERY, not definitions made here. `site_items` is a deterministic union over those tables and
`site_dossiers` a summary of it; neither holds anything that is not in a product table.

**Scope.** Imagery is captured for the selections of `catalog/imagery/selections/` as D88 to D90 have
it, by interest tier (SPEC-IMAGERY 3), and is not captured inside every `/site/<ama_id>` component.
Documents and plans follow the acquisition queue's order: Vulcan first, then tier 1. The interest
scale used for ordering is the prototype tiers named in D47; because interest may later read
enrichment outputs (SPEC-INTEREST) and "drives nothing until it is calibrated" (D35), the queue reads
a tier frozen at the start of a run and never the tier that run is producing. Tile-grained analysis
(SPEC-ANALYSIS 2), prospecting per stream reach and daily water are not per-site work and are not
part of enrichment; `minetl-derived` holds them at their own grain with `ama_id` only as a join key.



| Repository | Config | Key | Notes |
|---|---|---|---|
| `minetl-documents` | `documents` | `document_id` | catalogue fields, licence fields, classification columns (12), `file_artifact_id` or null |
| | `document_sites` | `document_id, ama_id` | link columns (11.4) |
| | `pages` | `document_id, page` | text, `text_origin`, quality measures, stamps; **the same shape whichever path produced the text** |
| | `page_previews` | `document_id, page` | small JPEG, open documents only |
| `minetl-plans` | `figures`, `figure_sites`, … | `figure_id` | SPEC-MAPS-DATASET section 2, with the classification columns |
| `minetl-imagery` | `imagery_chips`, `aerial_frames`, `terrain_products`, `artifact_sites` | `artifact_id` | SPEC-IMAGERY section 4; `artifact_sites` is new and has the link columns |
| `ama` | `links` | `link_id` | link-only items: title, publication, date, page, system, permalink, query, rank; never text or images |
| | `site_items` | `ama_id, item_kind, item_id` | the collated view (11.8) |
| | `site_dossiers` | `ama_id` | one row per site (11.8) |

Every link table has the same columns: `ama_id`, the item key, `relation`, `link_method`,
`confidence`, `provenance` (`source`, `derived` or `inferred`, the value model's codes), `basis`
(what matched, in a few words), `review_status`, `linked_in_edition`. Every item table has `source_id`
or `system`, `licence`, `licence_class`, `licence_evidence`, `retrieved_at_edition` and the
classification columns of section 12.

`retrieved_at_edition` is an edition id, not a timestamp, so the tables stay deterministic; the
edition's manifest has the date.

### 11.4 Linking

Deterministic, in this order; a later method never replaces a link an earlier one made.

| Order | Method (`link_method`) | Example | Confidence ceiling |
|---|---|---|---|
| 1 | `SOURCE_KEY` | the Queensland database's `Company reports` and `Biblio` tables name the site number; Victoria's site-id field | 1.0 |
| 2 | `TENURE` | a report's permit number equals a tenement over the site | 0.8 |
| 3 | `COORDINATES` | the item states a position within tolerance | 0.9 |
| 4 | `FOOTPRINT` | the site is inside the report's or the listing's polygon | 0.7, lowered as the polygon grows |
| 5 | `NAME_PLACE` | the site's name and its locality or field both in the item's catalogue fields | 0.6 |
| 6 | `TEXT_MENTION` | the name in the item's text with a place qualifier | 0.5 |
| | `MODEL` | a budgeted model step (11.6) | 0.9, provenance `inferred` |
| | `MANUAL` | a pin in `catalog/pins/` | 1.0 |

A name alone never links: "Vulcan" names eight Queensland sites in the registry (section 13). Every link is shown, with its confidence, under one rule shared by the site page, the dossier and
the card (D111; section 11.8). Nothing is held back for review. The ceilings are proposals; EN2 calibrates them on Queensland, where the key links give
ground truth for the name and footprint methods.

### 11.5 Document text: the publisher's first

The owner's working assumption is that government portals mostly offer text already. The design uses
it without relying on it.

1. **Publisher text file.** If the record offers a separate text or OCR file, that is the text
   (`text_origin: PUBLISHER_TEXT_FILE`, provenance `source`).
2. **Publisher text layer.** Otherwise, if the PDF has an embedded text layer, extract it per page on
   CPU (`PUBLISHER_TEXT_LAYER`, provenance `source`).
3. **Usability test**, per page, cheap and deterministic, applied to whatever 1 or 2 gave: at least
   200 characters on a page that is not mostly a figure; at least 60 % of tokens alphabetic and of
   length 2 to 20; no more than 5 % replacement or control characters. The thresholds are in the
   step's versioned config and are first guesses.
4. **Our OCR** runs only on pages that fail the test or have no text at all, on a GPU Job, under a
   budget, with the model task H4 selects (`OCR_OURS`, provenance `inferred`, model id and revision
   on the row). A page waiting for it has `text_origin: NONE`.

The `pages` table is the same shape in every case, and a page keeps the publisher's text beside ours
if both exist (two rows distinguished by `text_origin`; the dossier prefers the publisher's when it
passed the test).

**What is known about coverage.** Not much, and it must be measured, not assumed:

- Queensland: one sample of 60 reports from the catalogue API (one request, this session; ordered by
  modification date, so not representative). 59 have files; 29 have a PDF; 24 have a separate
  `.docx`, `.txt` or OCR-named resource; the 60 hold 9,256 TIFF and 1,807 JPEG page scans against 807
  PDFs [T]. So a separate text file exists for about 40 % of that sample, and most pages are scans.
  All three reports found for the Vulcan mine have a `.docx` [T]. No file was opened: the share of
  PDFs with a usable text layer is unmeasured.
- WAMEX, SARIG, GEMIS, DIGS, GSV, MRT: **unverified**. No request was made.

The first step of task EN2 is that measurement: per system, 50 documents chosen at random across
decades, reporting the share with a publisher text file, with a text layer, and passing the test.
The OCR budget is set from its result.

### 11.6 Where a model may run

Not in ingestion. In enrichment, only in a step that is named in `catalog/enrich.yaml` with a model
id and revision, a prompt version, a token or minute budget and a cap, and whose output is cached by
a memoised function with `deps=` the prompt and model [R], so a rebuild never calls the model again.
A hard monthly cap, USD 10 by default and a key of `catalog/enrich.yaml`, is checked against the
month's recorded spend before every call, with the per-run caps of COSTS.md (D120, which supersedes
D15 for this Job only). Three such steps are foreseen and none is on by default: OCR (11.5), classification of items the
rules leave `unknown` (12.3), and link proposals for tier-1 sites. Output is always provenance
`inferred`, capped at confidence 0.9 by the value model, is written to the `__inferred` companion column of SPEC-UOD 4.4, never to a main column, and never
replaces a `source` or `derived` value. This is D86's and D49's rule applied to enrichment.

### 11.7 Link-only connectors

For collections whose terms allow discovery but not copying (newspapers, archives, libraries,
museums). A connector is declared in `catalog/enrich.yaml` with its `access` (`api`, `plain` or
`browser`), a per-site request budget, a per-run cap and a pause; it issues the site's queries, keeps
the catalogue fields named in section 11.3 and the permalink, scores relevance deterministically (the
site's name, its locality and field, the date window of its working life), and stores nothing else.

**Before a connector is written its host's `robots.txt` and terms are read and recorded in the
catalogue entry.** A path the host disallows is not fetched by any means, and a browser is not a way
round a rule that a plain request would break. This is D83's ladder with its limits, stated for
enrichment.

**Trove.** The owner asked for Trove's public web search to be automated with a browser, and to stop
if `robots.txt` disallows it. It does: `https://trove.nla.gov.au/robots.txt`, read on 2026-12-21
[T], has `Disallow: /api/search/*` for every user agent, and `Disallow: /` for `ClaudeBot`,
`Claude-Web` and `Claude-SearchBot` among other named AI agents. So no Trove search was run, by
browser or otherwise, no terms page was fetched, and `docs/research/vulcan-dossier-links.yaml`
records the category as `not_run` with zero items. Whether the search page's own requests go to the
disallowed path was not observed (that would have meant loading it) [I]. The route adopted (D108) is the National Library's own API: link-only, behind the
environment variable `TROVE_API_KEY`. EN5 builds the connector; with no key set it does nothing and
writes `not_searched: no API key` to the status and to the dossier's coverage, and no other
connector waits for it. The API's terms have not been read here and are read, and recorded in the
catalogue entry, before the connector is written. Registering the key is an owner action.

**A browser image.** Where a host's terms do allow a browser, the connector runs in the
`minetl-enrich-browser` Job, whose image includes Chromium (Microsoft's Playwright Python image is the
candidate; the tag is pinned by digest when the task is done) [U]. The ingestion Job and the main
enrichment Job stay on the plain image. No stealth plugin, no CAPTCHA solving, no login, one page at
a time.

### 11.8 The dossier as data

`site_items` is the one join a consumer needs: a long table in `drksci/minetl` with one row per item
linked to a site, across every repository.

| Column | Meaning |
|---|---|
| `ama_id` | the site |
| `item_kind` | `artifact_kind` vocabulary: `DOCUMENT`, `FIGURE`, `SATELLITE_CHIP`, `AERIAL_PHOTO`, `TERRAIN_PRODUCT`, `HERITAGE_LISTING`, `ARCHIVE_RECORD`, `TENEMENT_RECORD`, … |
| `item_id` | the item's key (`document_id`, `figure_id`, `artifact_id`, `link_id`, `feature_uid`, `tenement_uid`, `ama_id` for a related site) |
| `repository`, `config` | where the item's own row is, as names from `catalog/publish.yaml` (not a path) |
| `title`, `date_from`, `date_to` | enough to list the item without a second read |
| the link columns of 11.3 | relation, method, confidence, provenance, basis, review status |
| the classification columns of 12 | genre, subject, commodity, era, quality tier, licence class |
| `source_id` or `system`, `licence`, `attribution`, `retrieved_at_edition` | provenance |
| `access` | `held` (bytes in a public repository) or `link` (permalink only) |
| `url` | for `link` items, the publisher's permalink; otherwise null (the key resolves it) |

`site_dossiers` has one row per site: for each category of section 13.2, the count of items, the highest
confidence, and `coverage` (`searched_found`, `searched_none`, `not_searched`, `not_applicable`, with
the edition in which it was searched), so that an empty category says whether anyone looked. Also
`dossier_hash` (over the site's `site_items` rows), which is what decides whether the site's page and
card are regenerated (D80, D87).

**Rendering.** The site page's payload (D87) gains one section per category, built from `site_items`
in the fixed order of section 13.2: a table of items with title, date, type, source, licence and a
link, grouped by `relation`, with held images shown and link-only items shown as links. Confidence is shown by band, the same on the page, in the
dossier and on the card (D111), using the value model's confidence (D77): 0.8 and above is listed
plainly; 0.5 to below 0.8 is listed with its method ("linked by name and place"); below 0.5 is listed
under "Possibly related". Provenance `inferred` is always marked as such, whatever the band. The
bands are three constants in `catalog/enrich.yaml`. The card
(SPEC-CARDS) shows the counts. No wording is written per site.

### 11.9 Terrain: both LiDAR services, at native resolution (D124)

The owner saw that the terrain views look smoothed and asked that both Queensland LiDAR layers be
used. The lead's diagnosis at Vulcan, from `data/imagery/qld-tsv-cooktown/terrain.jsonl` and two light
requests (not repeated in this design pass):

| Cause | What happens today |
|---|---|
| Read resolution | the full 2,560 m view is read at 5 m (`read_res_m: 5`, 512 px) with bilinear resampling from a 1 m surface (`Elevation/DEM_TimeSeries_AllUsers`, item 272, Irvinebank 2011), which averages away shafts and dumps 2 to 4 m across |
| Preview size | previews are 256 px, so the 640 m detail view is about 2.5 m a pixel and the full view about 10 m |
| The second service | `Elevation/QldDem/ImageServer` (tile-cached LERC, 0.5 m pixel, the latest public 0.5 and 1 m LiDAR surfaces, drone captures included) is never read. Its point query returned no catalogue rows, so its coverage at a site is known only by exporting a window |

The design:

1. **Read both services for every site in a selection.** `QldDem` gives the latest and finest
   surface. The time series gives every dated epoch, and so change over time. Whether `QldDem` has
   data at a site is decided by a small export and a check for no-data, and the answer is recorded
   either way.
2. **Read at native resolution** (0.5 m or 1 m) for the whole site window, with nearest-neighbour or
   no resampling for anything that is analysed. A window larger than one request allows is read in
   tiles and mosaicked; the request budget per site is a key of `catalog/imagery.yaml`.
3. **The native surface is the product.** Each window is stored as a Cloud-Optimised GeoTIFF in
   `drksci/minetl-imagery` under `files/`, one per site, service and epoch, with a row in the terrain
   table: service, item, epoch date, native resolution, read resolution, resampling, no-data share,
   bounds, `licence_class: OPEN_NON_COMMERCIAL`, `commercial_use: not_allowed`. Public by D107.
4. **Views are derived from the native surface**, never from a resampled read: multi-directional
   hillshade, slope, a local relief model and sky-view factor, the last two because they make shafts
   and mullock heaps stand out where a single hillshade does not. Each is a derived product with its
   parameters and a D37 identity.
5. **Previews show the detail.** 1,024 px at least for the detail view, and the site page reads the
   COG itself, or a small tile pyramid cut from it, so a reader can zoom to 1 m.
6. **Fallbacks are marked as fallbacks.** GA 5 m and DEM-H are used only where neither Queensland
   service has data, and the row and the page say so.
7. **The epoch list is recorded per site**: every epoch found, on which service, at what resolution.
   Change between epochs is a later derived product; the list is what makes it possible.

Size is the cost. A 2,560 m window at 0.5 m is 5,120 px square, about 100 MB as float32 before
compression, per epoch. So this follows the tiers and selections of D88 to D90 and SPEC-IMAGERY 3,
not every site, and the task reports bytes per site before a selection is widened. Other states'
LiDAR services are found source by source as their slices arrive; the rule (finest public surface,
native read, every epoch, fallbacks marked) is the same.

`catalog/imagery.yaml` is amended in the task (IM1), not here.

### 11.10 The shape of enrichment: discover, triage, streams (D130)

The owner asked for "an explore / research pipeline (find docs available), then split those out into
standardised streams i.e. plans, geology etc generically for all sites". Enrichment therefore has
three layers, the same for every site, group and source. Sections 11.2 to 11.9 describe parts of
them and stand as detail; where they differ from 11.10 to 11.15, these govern.

```
 DISCOVER                    TRIAGE                        STREAMS                       COLLATE
 what exists, and            acquire, read,                one processor and one         site_items,
 which site it concerns      split, classify               table per stream              site_dossiers

 harvest whole catalogues    originals -> public bucket    workings and plans            (11.8)
 link to every site       -> text: publisher's first    -> geology                    ->
 R0 R1 for all sites         split into parts              production and resources
 R2 R3 for the gaps          classify part -> stream       history and people
                                                           photographs and imagery
 candidates, research_runs   documents, pages, parts       newspapers and archives
                                                           tenure
                                                           hazards and remediation
                                                           other
```

Each layer writes tables with fixed shapes, so a layer can be built, run and shown by itself, and a
new source or a new stream is added without touching the others. Every layer is CocoIndex components
(D116): per system for a harvest, per document for triage, per part for a stream, per site for
research and collation.

### 11.11 Discover: bulk and upfront first (D131)

The default posture is the owner's: "based on the sources we do have or are available, experiment
and automate as much as possible to be acquired upfront". Discovery is a harvest, not a search per
site.

**Harvest whole.** Every open catalogue we know of is harvested whole on a schedule, indexed, and
linked to **all** sites deterministically. The catalogues already landed under SPEC-INGEST (L1, L4a)
are the start: the GSQ CKAN report index (118,637 records), QDEX, NT GEMIS, SARIG, WA WAMEX and
DASC, Tasmania's MRT, Victoria's earth resources, NSW DIGS, Geoscience Australia; then heritage
registers, tenement registers, state archives and library catalogues where their terms allow a
harvest; every layer of Queensland's AbandonedMines service (13.6). Linking is the order of 11.4:
the publisher's own reference or id, tenure, coordinates and footprints, then names with place.
Document files and the publisher's text are then **acquired in bulk in priority order**: cheap and
small first, then by the interest order of the queue, within the byte and request budgets, not on
demand.

**The research ladder.** One ladder for every site. Levels differ in cost and reach, never in the
shape of what they write.

| Level | Method | Runs for | Cost |
|---|---|---|---|
| R0 | catalogue connectors, deterministic: the harvest above, linked to the site | every site, upfront | requests only |
| R1 | web search queries from templates (name, field, commodity, lease numbers, companies), through a search API; cached by query | sites whose target is R1 or above, in score order, within the query budget (section 21) | metered per query; budgeted |
| R2 | AI-assisted research: a pinned model reads the R0 and R1 results and the site's own documents, follows leads (report numbers cited in other reports, companies, leases), and proposes further candidates with reasons | the gaps bulk acquisition leaves, by score and target (11.15) | model calls; under the cap |
| R3 | deep research: a multi-step agent with web search and fetch produces a sourced research brief for a site or a mine group, with candidates and extracted facts, each fact cited | the highest targets, and on demand | its own cap, per site and per month |

What R1 to R3 look for is what catalogues miss: company websites and annual reports, stock-exchange
announcements and quarterlies, historical prospectuses, university theses, museum collections,
Wikipedia and Wikidata, Mindat. Each host's `robots.txt` and terms are read first and recorded (D104);
nothing is fetched against them, the access ladder of D83 applies, and where content may not be
copied the candidate is link-only. Leads from what is already held are a third source at every
level: references inside documents, report numbers cited by other reports, company names and lease
numbers from the sources.

**Discovery is a set of named, versioned routines (D135).** The owner: "this will likely include
specific routines / specific streams like company reports google search, documents / reports search".
Every way of finding material is a routine with one interface, registered in
`catalog/enrich/routines.yaml`, so a routine is added, measured and switched on per jurisdiction
with no code changed elsewhere.

| Part of the interface | What it is |
|---|---|
| input | a site or group with its names and former names, ids, leases, companies, coordinates and footprint, field, commodities, era |
| output | candidates in the standard shape below, each with a match method and a confidence |
| metadata, in the registry | version; cost class (R0 to R3); requests and cost per call; cache key; jurisdictions it is switched on for; licence handling (`copy` or `link_only`); the host's `robots.txt` and terms as read, with the date |
| report | yield and precision on the Queensland exemplar set, required before it is switched on statewide (11.12) |

The first routines, each its own small task:

| Routine | Class | Finds | Licence handling |
|---|---|---|---|
| `gsq_report_search` | R0 | GSQ reports through CKAN, by reference, keyword and location | copy |
| `qdex_reference_follow` | R0 | reports whose numbers are cited in sources and in documents already held | copy |
| `qld_abandoned_mines_layers` | R0 | every layer of the service for the site and its group (13.6) | copy |
| `tenement_history` | R0 | leases over the site, past and present | copy |
| `heritage_register` | R0 | register entries by boundary, then name | copy |
| `ozmin_references` | R0 | references and groupings in Geoscience Australia's deposit records | copy |
| `state_archives_search`, `state_library_search` | R0 or R1 by host | catalogue records | link_only |
| `trove_api` | R0 | newspaper articles through the official API; needs `TROVE_API_KEY` (D108) | link_only |
| `wikipedia_wikidata` | R0 | an article or item for the mine, field or company | link_only, with the licence recorded |
| `mindat` | R1 | a locality page | link_only |
| `company_report_web_search` | R1 | annual reports, prospectuses and company histories, by templated queries from company and lease names | per host |
| `asx_announcements_search` | R1 | exchange announcements and quarterlies naming the site or lease | per host |
| `thesis_search` | R1 | university repository theses | per host |

R2 and R3 are routines too (`assisted_research`, `deep_research`), with the same interface.

**The web search provider** sits behind one interface (`search(query, n) -> results`). The default
is the Claude API's server-side web search tool on the existing `ANTHROPIC_API_KEY`, so no new
account is needed: tool type `web_search_20260318`, **USD 10 per 1,000 searches plus the tokens of
the results** [R, Anthropic's pricing documentation, read 2026-12-21]. A Google Programmable Search
or Brave key can replace it by configuration. Results are cached by query and provider, so a query
is paid for once until its refresh interval passes.

**Discovery produces candidates, not downloads.** One shape, whatever found it:

| Table | Columns |
|---|---|
| `candidates` | `candidate_id`, `url`, `system`, `title`, `date`, `mime`, `size_bytes`, `licence_stated`, `licence_class`, `subject` (`ama_id` of a site or group), `match_method`, `confidence`, `reason`, `discovered_by` (connector, or level, model and prompt version), `discovered_in_edition`, `state` (`new`, `accepted`, `acquired`, `link_only`, `rejected` with the reason) |
| `facts` | `fact_id`, `subject`, `attribute`, `value`, `unit`, `citation` (an item id with page, or a URL with the date read), `provenance` (`inferred` for R2 and R3), `confidence`, `level`, `model`, `prompt_version`, `run_id` |
| `research_runs` | `run_id`, `subject`, `level`, `prompt_version`, `inputs_hash`, `model`, `started_in_edition`, `candidates`, `facts`, `requests`, `tokens`, `cost_usd`, `outcome` |

Accepted candidates go to the `acquisition_queue` of SPEC-RESOURCES 5 and D47, ordered by interest
tier and budget. A fact from research is a proposal: it reaches a site's values only through the
`__inferred` columns (12.5), and a research brief is published as our own text in `minetl-derived`,
every statement with its citation.

**Never paid twice.** Models and prompts are pinned in `catalog/enrich.yaml`. A run is a memoised
component keyed on (subject, level, prompt version, inputs hash); unchanged inputs are a memo hit and
cost nothing. Search results are cached by query. Cost is recorded per run.

### 11.12 Experiment first, on Queensland exemplars, procedural before inference (D131, D134)

The owner: "do an exploratory pass for good exemplar sites in QLD to start, and see what can be
automated with procedural code to offload inference work, then expand to all other sites/sources
once producing good results / well understood".

**The exemplar set.** Enrichment is developed on about 10 to 15 diverse, well-documented Queensland
sites and groups, the Irvinebank set among them. The set is being chosen in the research pull
request `claude/exp-irvinebank-yield`, as `docs/research/qld-exemplars.yaml`. That file and the
experiment's results had not arrived when this section was written, so no figure from them is used
here; the tasks read them when they land. The test report (13.9) covers the whole exemplar set.

**The experiment** is the first enrichment task and is a measurement, not a build. Per source: what
it yields per site (documents, pages, figures, by type); link precision on a labelled sample; bytes
and request counts for a full harvest; licence; refresh cadence; and whether its files can be
fetched from a Job at all. The bulk harvests are then built one source at a time **in yield order**.
Until it reports, the order assumed is GSQ CKAN and QDEX first, which serve the exemplars.

**Procedural first.** Every extraction is tried as code before a model is asked: patterns with units
(`pint`), publisher codes and crosswalks, cited references and report numbers, spatial and name
joins, table parsing. Each stream reports, per attribute, the share filled procedurally and the
remainder. A model step is written only for a measured remainder, and its prompt is sized to that
remainder, not to the whole task.

**Expansion is gated.** From the exemplars to all Queensland sites, and then to other states, each
step waits on explicit "good results" criteria measured on the exemplars: coverage (the share of
checklist items retrieved and of key attributes filled), precision on a labelled sample, and cost
per site. The research pull request proposes the thresholds; they are recorded in
`catalog/enrich/gates.yaml`, and a gate is passed by a pull request that shows the measurements.
This gates the stages that cost: file acquisition at scale, the streams, and R1 to R3. The
catalogue harvest and deterministic linking (R0) are cheap and run for all Queensland sites from the
start; other states' harvests follow their ingestion slices.

### 11.12a What the exemplar experiment found, and what it changes (D160)

EX1 landed as pull request 108 (`claude/exp-irvinebank-yield`): `docs/research/irvinebank-source-yield.md`,
`qld-procedural-extraction.md`, `qld-exemplars.yaml` (15 sites and the Irvinebank field) and
`irvinebank-candidates.yaml`. Read with git on 2026-12-21; its figures are the experiment's own
measurements, on small hand-checked samples, and are quoted, not reproduced.

| Finding | Consequence for the design |
|---|---|
| A title-phrase link is 3 of 3 right, but 114 of 123 "Irvinebank" title links are about the field, not a site | every link carries a **`link_level`**: `site`, `group`, `field` or `region` (a proposed vocabulary). Only `site` and `group` links appear in a site's "about" list; `field` links attach to the field as a place and are shown as context |
| Footprint matching is 1% strict under 1,000 km2 and useless above it | footprint is never evidence of a site-level link. It only proposes `field` or `region` candidates, and footprints over 1,000 km2 are ignored |
| The only key-based links to reports are `Biblio` and `Company reports` in the MINOCC database | link methods in order: key, title phrase, permit number, name with area text, footprint. The key links are the ground truth that calibrates the others, so the database comes before any text method |
| MINOCC `work_extent` regex: 96.6% coverage, 25 of 25 right; comparators `>` and `~` are lost | a `rule` executor; the comparator is kept as a bound (`depth_m__qualifier`: `exact`, `at_least`, `about`) |
| Document type from the catalogue's code, title rule agreeing 98% | `rule`; no model for document type |
| Working-type lexicon: 89% precision, 38% recall | used only to corroborate, never alone |
| Discovery year 87%, production figures 75%, narrative depth 80% on confirmed mine places and 60% otherwise | `rule`, each published only above its gate; production carries "ore or metal unknown" until resolved |
| Lease numbers from titles found in the lease index 1 time in 10 | accident and lease rows are linked by position, or name with district, not by lease number |
| A model is needed only for: conflicting depths (Vulcan 305 m against about 453 m), whether a report is about a site or only its field, ore against metal tonnes, unnamed plan scans, grouping unnamed workings | these five are the `infer` executors of the first facets, and nothing else calls a model. A rough bound is 150 sites by about 10 candidate documents. Conflicts are **flagged with every candidate value and its evidence, not resolved** by a rule |
| The OCR text files (DOCX) are about 0.30 TB (mostly pictures; about 2 GB of text) and several days at one request per 3 s; with PDFs, scans and archives the report files are about 2.4 TB (sample of 2,400 packages, 2026-12-23); map collections about 380 GB | not harvested in bulk. Text is fetched by tier (D136); map collections are link-only. This narrows D131's "bulk upfront" to indexes and small files |
| The GSQ file store and the MINOCC database zip refused the agent's address (a datacentre) | a Job will probably be refused too. They are obtained by D83's last step: staged once from the owner's connection with `minetl stage`, into `minetl-ops/staged/`, and read by the `hub_staged` connector. An owner action |
| Wikipedia answered 429 at a 2.5 s gap; 42,000 searches would take 12 hours | one SPARQL query for all Queensland mines |

**Harvest order**, by yield per cost, as the experiment recommends and this design adopts for DS1:
the heritage register (1 request, 28 MB, the best narrative text per request); the remaining
abandoned-mines layers, joining layer 45 on `minocc_id`; the accident and lease CSVs; the report
catalogue's slim index (108 requests, 24 MB), with full records only for reports whose title or
permit matches; the MINOCC database from the staged copy; current tenements; Wikidata by SPARQL;
report text by tier; search facets once keys and terms are in hand; Mindat, the archives search and
the library catalogue not until their terms are read.

**Gate GT1** takes the experiment's criteria as its thresholds in `catalog/minetl/gates.yaml`: every
exemplar has each lookup run with a recorded status; link precision at least 90% for links shown at
confidence 0.6 or more, on at least 100 hand-checked links, with field-level links labelled; numeric
extraction at least 90% on at least 50 values per type; the staged database and files obtained, so
key links exist as ground truth; a rerun with no new requests reproduces the same tables; blockers
recorded with the ladder step reached. Then widen: Queensland sites with a key link, then by
position only, then other states one source family at a time.

### 11.13 Triage

For each accepted candidate, in queue order:

1. **Acquire.** The original goes to the public bucket under `originals/` by hash (D113), through the
   gate; a link-only candidate is recorded and not fetched.
2. **Text.** The publisher's text first, then our OCR for pages with none (11.5).
3. **Split into parts.** A report becomes its text sections, figures, plans, tables and photographs;
   a part has a `part_id`, a `part_kind` (the `artifact_kind` and `figure_type` vocabularies), its
   pages, and its parent. SPEC-MAPS-DATASET's figure detection is the splitter for figures.
4. **Classify each part into a stream** by the ontology: deterministic rules first (publisher type
   codes, title and caption patterns, figure type), a model only for what stays unknown, under the
   cap, stamped `inferred` (12.3). A part can feed more than one stream.

Output: `documents`, `pages`, `parts` and `part_streams` in `minetl-documents`.

### 11.14 Streams

A stream is standard and generic for every site. Each has one processor, one output table in its
standard repository, and the dossier section it fills. The names are a proposed vocabulary,
`catalog/ontology/proposed/stream.yaml`.

| Stream | Takes parts of kind | Produces | Table (repository) | Dossier section |
|---|---|---|---|---|
| `WORKINGS_AND_PLANS` | plans, sections, longitudinal sections, tables and text describing workings | georeferenced figures; workings as features: adits, portals, declines, shafts, levels, stopes, with dimensions (13.8) | `figures`, `figure_sites` (`minetl-plans`); `features_documented` (`drksci/minetl`) | workings; plans, sections, maps |
| `GEOLOGY` | geological text, maps, logs, assay tables | host units, structure, mineralisation, assays | `geology` (`minetl-derived`) | geology and occurrence context |
| `PRODUCTION_AND_RESOURCES` | production tables, resource statements, returns | tonnes, grades, years, units normalised (`pint`) | `measures_documented` (`minetl-derived`), in the shape of SPEC-MODEL's measures view | production and history |
| `HISTORY_AND_PEOPLE` | narrative history, company and ownership passages | dates, companies, owners, events: a site timeline | `events`, `parties_documented` (`minetl-derived`) | production and history |
| `PHOTOGRAPHS_AND_IMAGERY` | photographs in documents; captured imagery and terrain (11.9) | images with caption, date, subject | SPEC-IMAGERY's tables (`minetl-imagery`) | imagery; photographs |
| `NEWSPAPERS_AND_ARCHIVES` | link-only candidates | links with metadata, never text or images (11.7) | `links` (`drksci/minetl`) | newspapers; archives; library |
| `TENURE` | tenement registers, lease references in documents | leases over time | `tenures_documented` (`minetl-derived`), in the shape of SPEC-MODEL's tenures view | tenements |
| `HAZARDS_AND_REMEDIATION` | inspection and remediation records and passages | hazards, remediation works and their status | `hazards` (`minetl-derived`) | access, land tenure, safety |
| `OTHER` | anything unclassified | nothing extracted; the part is listed | `parts` only | "other material" |

**The contract every stream keeps**, which is what lets a stream be added without changing the
others:

- input: parts whose `part_streams` row names it; nothing else;
- output: one table, keyed by its own id and the subject (`ama_id`, or a `feature_uid`), every value
  with the D77 companions (`provenance`, `confidence`, `basis`), `commercial_use`, and
  `evidence_part_ids`; a value read by a rule from a table or title block is `derived`, one read by
  a model is `inferred`;
- a processor version, so a change reprocesses its own parts only;
- a row in `stream_status` per run: parts in, values out, by provenance, and cost;
- a line in `catalog/enrich/streams.yaml` giving its part kinds, table, repository and dossier
  section, from which `site_items`, the cards and the site page sections are generated.

Where a product specification already defines the table (D121), the stream writes that table and
defines nothing new; the `_documented` tables are the same shape as the model's views, kept apart
because the enrichment Job owns them (7.5), and united in `site_items`.

### 11.15 Score, target, triggers and budgets (D132, D133)

**The capability for expensive work is there, and what gets it is decided in advance by a written
rule.** The owner: "the ability to trigger backfill or grade sites based on predefined /
standardised criteria for when to fetch in advance".

**The trigger is a staged funnel (D136).** The owner: "perhaps the triggers are multi stage too i.e.
parametric, then imagery retrieval and analysis (layers), then decision". Each stage is a memoised
component per site, so only a site whose inputs changed runs again, and each stage has its own
budget.

| Stage | Runs for | Reads | Writes | Cost |
|---|---|---|---|---|
| 1. Parametric | every site, every build | registry values only: interest, evidence gaps, significance signals, documents held, staleness | `score_parametric` | none |
| 2. Evidence from layers and imagery | sites above a stage-1 threshold | cheap retrieval and **procedural** analysis: every AbandonedMines layer and outline (13.6); tenement history; LiDAR at native resolution from both services (11.9), with local relief and sky-view analysis to count shaft-like depressions and dumps, disturbed area and linear features; satellite and aerial chips (`ama.imagery`) | measured indicators, provenance `derived`: `detected_workings_count`, `disturbed_area_m2`, `linear_features_m`, `lidar_available`, `lidar_epochs`, `outline_present`, …; and `score_evidence` | requests and compute; its own budget |
| 3. Decision | every site with a score | both components, through `catalog/enrich/targets.yaml` | `enrichment_target` | none |

Stage 2 is where imagery tiers come from. D88 to D90 capture imagery for hand-picked selections;
stage 2's threshold is a measured selection that can replace them, once the exemplars show it picks
at least what a person would. Its indicators are also evidence in their own right: they are
published, feed the derivation rules of 12.5, and appear in the site dossier. No model runs in
stages 1 to 3. An escalation above R1 is logged with the indicators that caused it. On-demand
requests and events can enter at any stage.

**Three published fields per site**, in `site_enrichment` (`drksci/minetl`):

| Field | What it is |
|---|---|
| `enrichment_score` | 0 to 1, computed deterministically; published with its two components, `score_parametric` (stage 1) and `score_evidence` (stage 2, null where stage 2 has not run), and every input |
| `enrichment_target` | the research level (R0 to R3) and refresh interval the score earns under the versioned rules file `catalog/enrich/targets.yaml`, with the rule version |
| `enrichment_level` | the level actually reached, with the date and edition |

The stage-1 criteria, all from published values:

| Input | From |
|---|---|
| interest tier and score | SPEC-INTEREST (the tier frozen at the start of the run, 11.3) |
| evidence gaps | the fill of key attributes: depth, length, working type, era, production (12.5) |
| size and significance | production recorded; deposit or occurrence; number of workings; membership of a group (13.7) |
| what is already held | document count; levels already run |
| jurisdiction | which catalogues exist for it |
| availability | licence and whether files can be fetched |
| staleness | time since the last research at each level |

`catalog/enrich/targets.yaml` holds the weights that make the score, the stage-1 threshold, and the
explicit, versioned thresholds that map the combined evidence to a target. The starting rule, to be tuned on the exemplars: the top band earns R3 once and R1
quarterly; the middle band R2; the long tail R0 and R1. Because the inputs and the rule version are
published, a reader can see why a site got the research it did. **A trigger fires when
`enrichment_level` is below `enrichment_target`, or is older than the target's refresh interval.**

**Triggers.**

| Trigger | What happens |
|---|---|
| scheduled backfill | the enrichment Job works through sites whose level is below target or stale, in order of `enrichment_score`, until the run's or the month's budget is spent |
| on demand | the owner requests a level for a site, group, field or list: `python -m ama.ops research --level R3 --sites …`, or a request file in `drksci/minetl-ops/requests/`, or a command in the "Pipeline status" Discussion read from the owner's account only. It jumps the queue within a separate on-demand budget. There is no public API (D61) |
| event | a site whose registry row changes materially, or a new document that cites it, is re-scored, and re-queued if its level is now below target |

**Budgets.** Per level, per run and per month, in `catalog/enrich.yaml`. D120's cap is generalised:
USD 10 a month by default for model steps (R2, classification, extraction, inferred values); deep
research (R3) has its own caps, a maximum per site and a maximum per month, **conservative by
default until the owner raises them**; the search API has a query budget per site and per month;
on-demand requests have their own monthly budget. Before each batch a dry run prints an estimate, as
`imagery_analyse.py` already does, and a batch whose estimate exceeds what is left does not start.
Stage 2 of the funnel has its own request and byte budget per run. Costs are recorded per run in
`research_runs`, summed in the status table, and listed in `docs/COSTS.md` (D79).

**Acceptance on the test set.** Discovery finds the three GSQ reports already known for Vulcan from
the harvest alone, with no model. Every site of the set has a score, a target and a level, and the score is explained by
its inputs. Vulcan, Governor Norman and Great Southern reach R3 on demand. The streams yield
Governor Norman's adits, portals and declines from documents. The test report (13.9) shows, per
exemplar: the funnel's choice at each stage with the indicators behind it, each routine's yield,
level reached, cost, candidates, facts, and what each stream produced.

### 11.16 Modelling products, downstream of the streams (D137, D138)

The owner: "there was also a 3d / feature modelling stream too, i.e. orebody, paleogeology (where it
might have been and eroded), strike, depth, length, as well as 3d reconstruction (low poly /
wireframe of surface, regolith (wireframe see-through) and shaft / adit / decline features etc.)
inferred from plans or whatever provenance can be used … also streams / weather / etc. -- a bunch of
that was already discussed and covered in docs". It is, and nothing here redesigns it:
`SPEC-3D.md` (the per-site model and its ladder L0 to L4), `SPEC-ANALYSIS.md`
(terrain, hydrology and imagery products), [WATER.md](WATER.md) (weather and event-driven
runoff), `SPEC-PROSPECTING.md` (the hydrology engine, scoring, lode geometry)
and `docs/research/3d-modelling.md`. This section places them in the pipeline: they are **modelling
products**, a fourth layer that reads the streams and the registry and writes nothing back into
them.

```
 registry + features      streams (11.14)             public geodata              MODELLING PRODUCTS
 depth, length,           workings and plans          regolith depth grid         3D site model, L0 to L4 (SPEC-3D)
 strike, dip, type   +    geology                 +   geological maps,        ->  paleo-surface / eroded extent
 linked workings          production                  structures, drillholes,     terrain, hydrology (SPEC-ANALYSIS)
 LiDAR native DEMs        tenure, hazards             geophysics, weather         water conditions (SPEC-WATER)
 (11.9)                                                                           prospecting (SPEC-PROSPECTING)
```

**What each product consumes.**

| Product (specification) | From the registry and features | From streams | From public geodata |
|---|---|---|---|
| L0 surface (SPEC-3D) | site position and window | n/a | the native LiDAR windows of 11.9; the national DEM as a marked fallback |
| L1 disturbance and visible features (SPEC-3D) | linked features with type, depth, length, direction (13.6); stage-2 indicators (11.15) | photographs and imagery | imagery, LiDAR derivatives |
| L2 regolith base and thickness (SPEC-3D) | n/a | geology: logged regolith depths where a document gives them | the national depth-of-regolith grid as a prior |
| L3 orebody surfaces (SPEC-3D) | strike, dip, depth and length where a source records them | geology: host units, strike and dip, orebody descriptions, assays; production: tonnes and grades as a check on volume | geological maps, mapped structures, drillhole collars, surveys and intercepts, geophysics |
| L4 workings (SPEC-3D) | shafts, adits, portals, declines with recorded depths and extents | workings and plans: features with depths and azimuths, levels, stopes; georeferenced figures | n/a |
| Lode plane and outcrop trace (SPEC-PROSPECTING 7) | strike and dip with each source's convention | geology | the L0 surface |
| Paleo-surface and eroded extent (new, D138) | depth extents | geology: strike, dip, plunge, orebody descriptions | the L2 regolith base as an erosion surface; the L0 surface |
| Terrain statistics, hydrology (SPEC-ANALYSIS) | site position | n/a | DEMs, the hydrography network; per 1-degree tile, not per site |
| Water conditions (SPEC-WATER) | site position, tier | hazards and remediation | SILO and the other weather sources; event-driven |
| Prospecting scores (SPEC-PROSPECTING) | commodity, deposit type | geology, production | the hydrology engine's outputs; access and hazard layers |

Public geodata that has no catalogue entry yet (the national regolith depth grid, geological maps and
structures, drillhole databases, geophysics grids) is added as registered resources (D46) and, where
it is discovered per site, as R0 routines in `catalog/enrich/routines.yaml` (11.11). That is task MD1.

**Procedural first** (D134 applied to modelling). What is pure geometry from published values is a
deterministic product with value-model provenance `derived`, built for every site that has the
inputs:

| Deterministic, `derived` | Later, `inferred`, with a person where SPEC-3D requires one |
|---|---|
| surface mesh, low-poly, from the native DEM | orebody surfaces interpolated from drillholes and orientations (L3) |
| shaft as a vertical cylinder from collar and recorded depth | plan georeferencing with ground control points, and vectorising workings from plans (L4) |
| adit or decline as a line from portal, direction, inclination where stated, and length | the paleo-surface and eroded extent |
| regolith base as a surface from the national grid | anything read by a model from text or figures |
| lode plane from recorded strike and dip, and its outcrop trace on the surface | |

Two vocabularies sit side by side and neither replaces the other: SPEC-3D's element class
(`DOCUMENTED`, `MEASURED`, `INFERRED`), which says how good the geometry is, and the value model's
provenance (`source`, `derived`, `inferred`) with its confidence (D77), which says how the value was
produced. A shaft cylinder drawn from a register's depth is `derived` and `MEASURED`; the regolith
base from the national grid is `derived` and, as SPEC-3D already says, `INFERRED`, because the grid is
coarse. Every element keeps the ids of the features, parts and grids it was built from.

**Paleo-surface and eroded extent (D138).** An addition to SPEC-3D's ladder, made here by pointer:
where the orebody or the mined zone plausibly extended before erosion. It projects the lode or
orebody geometry (strike, dip, plunge, depth extents) up-dip above the present surface to a
reconstructed earlier surface, taken from the regolith base and the regional erosion surface where
one is mapped. It is always `inferred` and `INFERRED`, is published with an uncertainty envelope and
the assumptions behind it, is drawn in the wireframe as a distinct, see-through element, and is never
shown without that marking. It needs L2 and at least a lode plane, so it follows them.

**Storage and names.** The naming rule (6.1) gives modelling no repository of its own: models are
analysis outputs keyed to sites and go in `drksci/minetl-derived`. SPEC-3D's assets keep their names:
`model/<ama_id>/manifest.json`, `elements.parquet`, `surfaces.parquet`, `solids.parquet`, the control
points, and the delivery `*.glb` under `files/`. SPEC-3D's "git" and "object storage" in its storage
table both become that repository (D94). Should the meshes outgrow it, `drksci/ama-models` is the name
the rule gives. Every row and asset carries the stamps of SPEC-VERSIONING (`analysis_id`,
`inputs_id`). The site dossier gains a model section: a rendered preview, the see-through wireframe
(surface, regolith base, workings, and orebody and paleo-extent where they exist), the levels reached,
and each element's provenance. SPEC-ANALYSIS, SPEC-WATER and SPEC-PROSPECTING tables go to
`minetl-derived` at their own grain, as 11.3 says.

**Triggers.** Stage 3 of the funnel (11.15) sets a modelling target as well as a research target:
`modelling_target` and `modelling_level` are published beside the enrichment fields, and
`catalog/enrich/targets.yaml` holds the rule. The starting rule: L0 and L1 for every site with linked
workings and a DEM; L2 as a prior wherever the grid covers; L3, L4 and the paleo-extent by
`enrichment_target`, since they need what R2 and R3 and the streams bring. Each level is a memoised
component per site, keyed on the versions of its inputs, as SPEC-3D section 3 already requires.

**Schedules of the other products.** They are products with their own rhythm, not steps of
enrichment, and after D121 they run as Jobs and not as Actions on the home runner:

| Product | Rhythm | Job |
|---|---|---|
| terrain statistics and hydrology (SPEC-ANALYSIS) | after an ingestion edition that changes site positions; per tile | a step of `minetl-enrich`, or `minetl-analyse` if its time needs it |
| water conditions (SPEC-WATER 6) | daily after the weather file updates, weekly summary; event-driven, tier 1 always, lower tiers within a budget | `minetl-weather`, scheduled daily; CPU, no model (11.18) |
| prospecting (SPEC-PROSPECTING) | when its inputs or parameters change | a step of `minetl-analyse` |
| 3D models | when a site's inputs change, by the funnel's target | a step of `minetl-enrich` |

SPEC-WATER's "there are no on-demand runs" stands for the public; the owner's `ops` requests of 11.15
are not a public endpoint.

**Acceptance.** SPEC-3D's fixture, Burra, stays the test of L3 and L4. The Irvinebank set is the
acceptance of what is procedural: for Vulcan (the lead gives its recorded extent as 453 m), the
Governor Norman group and Great Southern with its portals, a wireframe with the surface from native
LiDAR, the regolith base, and every working that has a depth, a length or a direction, each element
with its provenance; shown in the test report (13.9).

### 11.17 Adopt, do not build: the components (D139)

The owner: "ideally we'd use historic / weather data, streamlines / data and flow / erosion
modelling libraries, hydrology or whatever already available on GitHub / actively maintained, not
build our own". The rule for all modelling and analysis: **adopt an actively maintained open-source
library or a public data service, and write only the glue**. A hand-written algorithm needs a line
in the pull request saying which libraries were checked and why none fits.

How a component is chosen: a release within about a year; a licence that lets us publish the
**outputs** freely; wheels for Python 3.13 on Linux and macOS, or pure Python; one choice and one
fallback per need. A GPL, AGPL or EUPL library is acceptable as a code dependency of our own
pipeline, since its licence binds code we distribute, not data we compute with it; it is flagged so
that nobody vendors or modifies it by accident. The choices of SPEC-WATER, SPEC-3D and
`docs/research/hydrology-libraries.md` are kept unless outdated.

Versions, dates, licences and wheels below were read from PyPI on 2026-12-21 [T]. Commit activity
on GitHub was **not** checked [U]; the release date is the evidence of maintenance used here. Data
services marked [S] are as their specification read them on 2026-12-13, not re-read today.

| Need | Chosen | Evidence | Fallback | Not chosen, and why |
|---|---|---|---|---|
| Flow direction, accumulation, basins, stream order on DEMs | **pyflwdir** (Deltares), MIT | 0.6.0, 2026-11-10; pure Python on numba (0.68.1, 2026-10-27, cp313 wheels); Python >= 3.11. Already the choice of SPEC-WATER and the research memo | **xarray-spatial**, MIT, 0.10.20, 2026-10-27 (hydrology coverage not verified); then **whitebox**, MIT wrapper 2.3.6, 2025-02-23, around a downloaded binary whose terms are unread | pysheds 0.5, 2025-08-14, GPLv3+ (usable as a dependency; no reason to prefer it); richdem 0.3.4, 2018, source only: stale; topotoolbox 0.0.12, 2026-06-01, GPL, early |
| Hillshade, slope, aspect, curvature | **xarray-spatial**, MIT | as above | rasterio with numpy, for slope only | n/a |
| Local relief model, sky-view factor (11.9; stage 2 of the funnel) | **rvt-py** (Relief Visualization Toolbox) run in its own Python 3.11 environment by `uv` | 2.2.3, 2025-07-04; requires Python < 3.12, so it cannot be a dependency of the main environment | WhiteboxTools, if it has both tools (not verified) | writing our own: only if both fail, with the reason recorded |
| Landscape evolution, erosion, the paleo-surface (D138) | **Landlab**, MIT: stream power, hillslope diffusion, flow routing components | 2.12.0, 2026-12-03; cp313 and cp314 wheels, Linux and macOS; Python >= 3.12 | none maintained was found | xarray-simlab 0.5.0, 2021; fastscape 0.1.0, 2023: both stale |
| Geological 3D modelling (L2, L3) | **LoopStructural**, MIT | 1.13.0, 2026-12-18; pure Python. SPEC-3D's choice | **GemPy** as a cross-check, EUPL-1.2 (copyleft; dependency only), 2026.2.0, 2026-12-20. SPEC-3D's choice | n/a |
| Meshes, wireframes, GLB | **trimesh**, MIT, for tables to GLB; **PyVista**, MIT, for surfaces and previews | trimesh 5.2.5, 2026-12-12; PyVista 0.49.3, 2026-11-24, on vtk 9.7.3 (2026-12-21, cp313 wheels) | n/a | meshio 5.3.5, 2024-01: not needed beside trimesh |
| Point clouds | none at first: the surfaces come from image services as rasters | n/a | **laspy** 2.7.0, BSD, with lazrs 0.9.0 (cp313 wheels), if a point cloud is ever read | the PDAL Python package 3.5.5 is source only and needs the native library; kept out of the Job image unless SPEC-3D's L0 needs it |
| Raster and array I/O | **rasterio** (already a dependency), **rioxarray**, **xarray** | rasterio 1.5.2, 2026-09-30, cp313 wheels; rioxarray 0.25.2, 2026-12-01, Python >= 3.13; xarray 2026.12.0 | n/a | n/a |
| Vector | **geopandas**, **shapely** (already a dependency) | geopandas 1.2.1, 2026-12-02 | DuckDB spatial, already used | n/a |
| Units | **pint** (already a dependency) | 0.26.2, 2026-10-19 | n/a | n/a |
| Observed rain, history to 1889 | **SILO** gridded daily rainfall, CC BY 4.0 [S] | SPEC-WATER 1 | Open-Meteo historical API | n/a |
| Forecast rain and ensemble spread | **Open-Meteo** forecast and ensemble APIs [S]; the free API is non-commercial, so its rows carry `commercial_use: not_allowed` (D119) | SPEC-WATER 1 | **ECMWF open data** read directly, CC BY 4.0 with no such condition [S] | bom.gov.au pages and FTP products: the Bureau's terms forbid it [S] |
| Gauged streamflow and rain gauges | **Bureau of Meteorology Water Data Online** [S: CC BY, the service answered]; **Queensland water monitoring portal** [U: terms and API unread] | SPEC-WATER 1 | SILO's point data, which is itself built from station observations | n/a |
| Rainfall to runoff | SPEC-WATER 3's curve-number and recession rules stay: they are a few lines of arithmetic, not a model worth a dependency | SPEC-WATER 3 | **hydrogr** (GR4J family), 1.2.2, 2025-10-18, cp313 wheels, licence not stated on PyPI: to be read before use; superflexpy 1.3.3, LGPL, source only | awra_cms: custom licence [S] |
| Calibration and scoring | **spotpy**, MIT, 1.6.7, 2026-02-16; **HydroErr**, MIT, 2.1.0, 2026-12-03 | the research memo's choices | n/a | hydroeval: GPLv3, 2021 |

**Prototype code to replace.** `docs/research/prototypes/terrain_site.py` computes terrain statistics
and the nearest-stream lookup by hand with rasterio, numpy and shapely. When SPEC-ANALYSIS's task is
built, slope, aspect and relief become xarray-spatial calls, and upstream area and the stream network
become pyflwdir calls; its window reading and STAC listing are glue and stay. Nothing is added to
`pyproject.toml` by this design; each library is added by the task that first uses it, with the Job
image's size reported.

### 11.18 Weather: the `minetl-weather` Job (D140)

The owner: "current weather and rainfall might use nearby rain gauges / whatever data we can access,
and be a scheduled job that just determines sites with a probability of running or pooled water or
erosion events, downselecting before processing them and updating that 'prospectability by weather'
type stream / dataset". That is SPEC-WATER, whose design stands (its section 2 is already an
event-driven funnel). What this section adds is where it runs and what it publishes.

| | |
|---|---|
| Job | `minetl-weather`, scheduled daily after the SILO file updates; `cpu-basic`; no model and no GPU. At $0.01 an hour [R] a run of some minutes a day is cents a month |
| Inputs | gridded rainfall: SILO (observed), Open-Meteo history and forecast, ECMWF open data as the fallback; gauges and observations: Water Data Online, and the Queensland water monitoring portal once its terms are read; all through SPEC-WATER's one weather port, chosen by 11.17 |
| Stage A, cheap downselect | SPEC-WATER 2 stages 1 to 4: only grid cells and catchments with rain above their thresholds in the recent window, or in the forecast, yield candidate sites; everything else is carried forward by the recession rule with no weather call |
| Stage B, model | only for the surviving catchments: SPEC-WATER 3's runoff model with pyflwdir for the catchment geometry; per site, the likelihood that the creek is running, that water is pooled, and of an erosion or fresh-exposure event, with time windows and confidence |
| Output | SPEC-WATER 4's tables in `drksci/minetl-derived`: `site_water_daily` (keyed `ama_id` and date, written only when something changed), `site_water_state`, `water_weekly`, `wet_footprint_daily`, every forecast kept; each row with provenance, `weather_run`, `analysis_id` and `inputs_id` |
| The layer | "prospectability by weather": `site_water_state` joined to the prospecting scores, read by SPEC-PROSPECTING, the site card and its badges |
| Editions | the Job publishes its own small daily editions under the shared lease (7.5); it owns only its tables. The site is **not** redeployed daily: a deploy is started only if a badge value changed, and then within D117's limit of one a day |

**Not every site, not every day** (the owner: "we don't want to run it on every site every day").

1. **Once, offline and memoised**, per eligible site: its catchment, upstream area, nearest gauges
   and response thresholds; and one zonal index, grid cell to catchments, so the daily work is array
   arithmetic. It is rebuilt only for sites whose position or DEM changed.
2. **Eligibility is narrow.** Only sites where weather matters: alluvial and placer sites,
   workings beside a creek, the kinds prospecting uses, by interest tier. Not the 136,000. The
   eligible count is the first number task WX1 reports.
3. **Daily, one bulk read.** One gridded rainfall file for the area (SILO publishes a file a year),
   the forecast for the cells that hold eligible catchments in a few batched requests, and one bulk
   gauge pull for the state. No request per site.
4. **One array pass** gives catchment rainfall from the index. Only catchments over their threshold,
   in the recent window or the forecast, go on. On most days that is none or few.
5. **The runoff model runs only for those.** A row is written only where a likelihood changed, and
   **nothing is published when nothing changed**.
6. **What to expect, as an estimate to be replaced by WX1's measurement:** zero sites on a dry day,
   tens to a few hundred after a rain band, more in a wet-season week. The cost is the Job's minutes:
   a few minutes a day is under USD 0.10 a month; the data services are free within their limits.

On "nearby rain gauges": SPEC-WATER found that the Bureau's web pages and FTP products may not be
used. So station rain comes through Water Data Online and the Queensland portal where their terms
allow, and otherwise through SILO, whose grid is built from the station observations. Developed on
exemplar catchments first: Palmer River and the Irvinebank catchments. Acceptance is SPEC-WATER
section 7, unchanged.

### 11.19 Environmental datasets are sources like any other (D142)

The owner: "suggest we automate ETL / ingestion of streams, weather, hydro etc like anything else".
Every external dataset that modelling and analysis use is a catalogued **source** in the same
pipeline as the mine registers, and no modelling Job fetches upstream itself.

| Dataset | Kind of connector | `harmonised` form | Cadence |
|---|---|---|---|
| Gridded rainfall, observed (SILO) | `netcdf` (a file a year) | Zarr or COG by day, with an index table | daily |
| Forecast rain and ensembles (Open-Meteo; ECMWF open data) | `timeseries_api`, `grib` | Parquet by cell and run | daily |
| Rain and stream gauges (Water Data Online; the Queensland portal once its terms are read) | `timeseries_api` | station table; observations as Parquet | stations weekly; observations daily |
| Stream networks and catchments (the Geofabric; Queensland drainage) | `wfs`, `arcgis`, or a file | GeoParquet | yearly |
| National depth-of-regolith grid | `cog` or `wcs` | COG with an index table | yearly |
| Geological maps and structures | `wfs`, `arcgis` | GeoParquet | yearly |
| Drillholes | `wfs`, `arcgis`, `csv_zip` | GeoParquet; intervals as Parquet | monthly |
| Geophysics grids | `cog`, `wcs` | COG with an index table | yearly |
| DEM and LiDAR coverage indexes | `arcgis`, `stac` | GeoParquet footprints; windows as COGs (11.9) | monthly |
| Tenements | `wfs`, `arcgis` | GeoParquet, with history | weekly |

Each has what a mine source has: an entry in `catalog/sources/` (kind, url, licence, cadence), a
connector for its protocol, extraction as a CocoIndex component with change detection, `source` and
`harmonised` layers, admission checks, the gate, a row in the status table, editions and a card. New
connector kinds are needed for grids (`cog`, `netcdf`, `zarr`, `wcs`, `grib`) and for time series;
they implement the same interface as 3.1, with a window or a time range where a tabular connector
has a page. Rasters are stored as COGs or Zarr with an index table that the viewer can show; time
series as Parquet.

**Where they live.** Under the naming rule (6.1), one repository: `drksci/minetl-environment`, public,
with one folder per dataset. It is separate from `minetl-sources` because its readers, cadence and
sizes differ, which is the rule's test for a new repository. Model outputs stay in `minetl-derived`.

**Schedules follow cadence, not consumers.** One small scheduled Job per cadence class
(`minetl-ingest` gains `--cadence daily|weekly|yearly`), each fetching only sources of that cadence
whose probe changed. `minetl-weather`, the hydrology and prospecting steps and the 3D levels **read
harmonised datasets only**; the weather port of SPEC-WATER becomes a reader of `minetl-environment`.
This also removes duplicate fetching: SILO is read once a day by ingestion, not once by each
consumer.

**In the plan** they are ordinary slices, after the mine sources they serve: weather grids and
gauges just before the conditions Job; stream networks before hydrology; the regolith grid and
geology before modelling level 2; tenements with the tenure stream.

### 11.20 The AI layer: Claude through the official SDKs, as proper workflows (D145)

The owner: "for AI use the Claude harness / SDK so we can do any cognitive stuff as proper
workflows". Every model call in the project goes through one layer, behind one port
(`services/claude.py`, with the tasks, prompts, schemas and evals in `enrich/ai/`), and always
through an official Anthropic SDK, never hand-written HTTP. Three tiers, matched to the work.

| Tier | Work | Surface | Why |
|---|---|---|---|
| 1. Bulk cognitive steps | classifying parts into streams and vocabulary terms (11.13, 12.3); extracting workings, depths and dates from text (11.14); value proposals (12.5); the vocabulary proposer (12.4) | the Messages API with **structured outputs** (`client.messages.parse`, schemas generated from our Pydantic and ontology types); **Message Batches** for anything not needed within the run; **prompt caching** of the stable system prompt and ontology | one request, one validated answer; batches are asynchronous and half the price, which suits a Job; the ontology is a long stable prefix, which is what caching is for |
| 2. Assisted research, R2 | a workflow per site whose steps our code controls | the Messages API with the server tools `web_search_20260318` and `web_fetch_20260318` (allow and block lists per routine from `routines.yaml`), our own tools for registry and catalogue lookups, the SDK's tool runner, and a task budget | the loop is short and its order is ours; no hosted agent is needed |
| 3. Deep research, R3, and other multi-step agentic work | a sourced brief for a site or group; "is this dossier complete" | **Claude Managed Agents**: Anthropic hosts the loop and the sandbox; an **outcome** with a rubric ("dossier complete": every category searched or explained, every fact cited); multi-agent workflows for the fan-out across sources; a **session budget** as a hard dollar cap | a Job with 2 vCPUs is a poor place to host an agent loop and its tools; the session budget is the per-site cap D133 asks for; the rubric is the acceptance, graded by a separate grader |

**Before the API key is set (D161)** the same port has a `session` adapter with the Batch contract:
requests written as JSONL, answered by a Claude Code session, imported as `inferred` with
`adapter: session`. The architecture's section 7 has the contract and its two guards.

**The choice for tier 3, and its fallback.** Managed Agents is chosen. It is in beta, bills session
running time on top of tokens, and keeps session history until it is deleted; our inputs are public
data, so retention is not a concern, and deletion is part of the task. The fallback, if it does not
fit or is withdrawn, is the tier-2 workflow widened (more steps, the same tools, the task budget as
the cap), which needs nothing new. The Claude Agent SDK inside a Hugging Face Job is the second
fallback, kept for the case where the loop must run on our own compute. Agent definitions are files
in the repository, applied to the platform by its CLI; they are created once and referenced by id,
never created per run.

**Models.** Named in `catalog/enrich.yaml` per task and measured in EX1 before anything is fixed.
The starting point is the cheapest model that passes the task's eval: Haiku 5.5 or Sonnet 5.5 for
bulk steps, Opus 5.5 where the eval shows it is needed. Current models reject forced tool choice and
fixed thinking budgets, so a structured answer comes from structured outputs and depth from the
effort setting; the task briefs point at the SDK documentation and guess nothing.

**The same rules for every call, implemented once:**

- the run record and the budget meter get the model id, the prompt version, the input hashes and
  the cost from the response's usage; the meter is checked before the call (D133);
- the output lands as provenance `inferred` with a confidence (D77), in `__inferred` columns or in
  the `facts` and `candidates` tables, and never overwrites a `source` or `derived` value;
- the call is inside a CocoIndex memoised function keyed on the input hash, the prompt version and
  the model, so a rerun costs nothing (D116);
- the stop reason is read before the content: a refusal or a truncated answer is recorded as such
  and produces no value;
- **an eval per cognitive task gates every change of prompt or model**: a small labelled set drawn
  from the Irvinebank and exemplar fixtures, committed with the prompt. A change that lowers the
  score is not merged. An uncalibrated task publishes nothing (SPEC-UOD 7).

**How this squares with "no LLM in the scheduled path".** SPEC.md rule 4 and D15 were written when
mappings were the only thing a model could touch, and they still hold where they were aimed:
**ingestion calls no model, and a model never writes a `source` value or a mapping that ingestion
trusts unchecked.** The owner has since directed that vocabulary evolution, classification and value
backfill be automated (D112, D125) and that expensive research be available (D131). The resolution,
stated once: model work is automated in the enrichment Job only; it is published as `inferred`, in
separate columns and tables, with its model, prompt version, confidence and evidence; it passes
deterministic checks and an eval before it is published and is audited after; it is capped (D133);
and it is never promoted to `source`. A person's approval is replaced by those gates and by the
audit trail, not by nothing. D120 already superseded D15 for the enrichment Job; this confirms the
scope.

**Prices, as read on 2026-12-21** from Anthropic's pricing page [T]: web search USD 10 per 1,000
searches plus tokens; web fetch no charge beyond the tokens of what it fetches; Message Batches at
half the token price; a five-minute cache write at 1.25 times the input price, and a cache read at
0.05 times it on Opus 5.5 and Sonnet 5.5 and a tenth on Haiku 5.5; per million tokens in and out,
Haiku 5.5 USD 0.10 and 0.50 for prompts up to 100,000 tokens (0.50 and 2.50 above that, so bulk
prompts are kept under it), Sonnet 5.5 2 and 10, Opus 5.5 4 and 20; a Managed Agents session's
running time USD 0.08 an hour on top of tokens. `docs/COSTS.md` has the rows.

## 12. Classification

### 12.1 The rule

Every item row in every repository carries the same classification columns, each a term of a
controlled vocabulary, each with the value model's companions (`__provenance`, `__confidence`,
`__basis`; D77), and `UNKNOWN` or `NOT_APPLICABLE` stated, never null. No free-text tags.

| Column | Vocabulary | Exists? |
|---|---|---|
| `artifact_kind` | `artifact_kind` | **proposed** |
| `subject_kind` (with the key it points at) | `artifact_subject` | **proposed** |
| `document_type` (genre) | `document_type` | exists; five terms **proposed** to add |
| `figure_type` | `figure_type` | **proposed** (the list of SPEC-MAPS-DATASET) |
| `quality_tier` | `quality_tier` | **proposed** (the tiers of SPEC-MAPS-DATASET) |
| `commodities` | `commodity`, `commodity_group` | exists |
| `era`, `date_from`, `date_to`, `period_type` | `mining_era`, `period_type` | exists |
| `country`, `admin1`, `place_kind`, `place_id` | catalogue; `place_kind` | exists; a names-only `places` table of fields and districts is added by ON1 (D112) |
| `working_types` | `working_type`, `working_realm` | exists |
| `licence_class` | `licence_class` | **proposed** |
| `text_origin` (pages) | `text_origin` | **proposed** |
| `relation`, `link_method` (link tables) | `link_relation`, `link_method` | **proposed** |

The proposals are files in `catalog/ontology/proposed/`, in the format of the existing vocabularies.
Nothing loads that folder today. They go live by the automated acceptance checks of section 12.4, not
by a person's sign-off (D112); the term lists are the designer's reading of the specs named in each
file, and a person changes them afterwards by editing and pinning.

A names-only table of mining fields and districts is accepted to start (D112): `places`
(`place_id`, `place_kind`, name, `admin1`, source) from the field names the sources carry, with no
boundaries until a boundary source is chosen.

### 12.2 Published

The `ontology` config of `drksci/minetl` (`ontology/terms.parquet`: vocabulary, term, label,
description, version, and the vocabulary's own attributes) is the published form. Section 4 of every
card lists the repository's classification columns with a link to it.

### 12.3 Method

In order; a later step fills only what an earlier one left `UNKNOWN`.

1. **Publisher metadata through crosswalks.** A system's own type codes map to our terms by an SSSOM
   file in `catalog/crosswalks/`, as the Queensland mappings already do (for example GSQ's
   `georesource_report_type` and `earth_science_data_category`, both present on the records read this
   session, to `document_type`). Provenance `source`.
2. **Layer semantics.** An item from the abandoned-mines layer is a working; a chip from a Sentinel
   collection is a `SATELLITE_CHIP`. Provenance `derived`, with the rule's name as basis.
3. **Title and file-name rules.** Ordered regular expressions in `catalog/enrich/rules/`, each with a
   confidence ("ANNUAL REPORT FOR PERIOD ENDING" gives `COMPANY_REPORT`; "Plate", "Plan of" give
   `PLAN`). Provenance `derived`.
4. **Inherited values.** A figure takes its document's commodity and era; an item linked to exactly
   one site by `SOURCE_KEY` takes the site's commodity. Provenance `derived`, confidence multiplied by
   the link's.
5. **A model, where enabled** (11.6), for what is still `UNKNOWN`. Provenance `inferred`, the model's
   id and revision on the row, never promoted without a pin.

Each run reports, per column and per system, the share filled by each step and the share left
`UNKNOWN`. That table is the measure of the rules and the case for or against switching the model on.

### 12.4 Automated evolution of vocabularies and mappings (D112)

The owner's direction of 2026-12-21: evolving the vocabularies and the mappings is meant to be
automatic, with a person reviewing afterwards. This supersedes SPEC.md section 1 rule 4 ("anything a
model proposes lands as a file a human approves") and, for the enrichment Job only, the rule against
a model in a scheduled path. Ingestion still calls no model.

| | Deterministic proposer | Model-assisted proposer |
|---|---|---|
| Runs in | the weekly ingestion Job, between extraction and build | the enrichment Job, under its budget and cap |
| Input | raw tokens the mappings do not cover (the `unmapped_values` and `new_fields` of section 5) | what the deterministic proposer could not place |
| Method | aliases and SSSOM crosswalks to existing terms; normalised-token equality; a new term only when the source's own code list defines one | a pinned model and prompt, cached by a memoised function |
| Output | new mapping lines, new terms, a vocabulary version bump, a changelog entry | the same |
| Provenance of values that result | `derived` | `inferred`, with confidence and the model's id and revision |

**Acceptance checks**, all of which must pass or the proposal is dropped and the source is quarantined
as before (`unmapped_values`): no conflict with an existing rule (a raw token maps to exactly one
term); coverage is exhaustive (every value of every mapped enum field is mapped after the change);
`docs/ontology-proposed/reference.py` agrees on every record it covers; the data contract and the
edition checks pass on the build made with the change; no existing term is renamed, removed or given
a new meaning; and nothing in a block marked `pinned: true` is touched.

**Where the change lives.** The Job has no way to commit to the private GitHub repository, and should
not gain one for this. Accepted changes are written as overlay files (`catalog-overlay/mappings/…`,
`catalog-overlay/ontology/…`) published in `drksci/minetl` with the edition, and loaded after the
repository's catalogue on the next run; the edition manifest lists the overlay's hash, so a rebuild is
still byte-identical. A person folds the overlay into `catalog/` by an ordinary pull request when
convenient, at which point the overlay entry disappears. Pinning a line in `catalog/`, or reverting an
overlay entry, overrides the automation.

**Review after the fact.** A weekly digest in the status Discussion lists what was applied: terms
added, mapping lines added, versions bumped, and what was dropped and why.

The nine proposed vocabularies follow the same path (task ES3): accepted when they pass the checks,
not by a human gate.

Two cautions that the tasks must respect. A proposer that maps an unknown token to a wrong term
produces a quiet error, which is what admission quarantine existed to stop; the reference records and
the conflict check are the guard, and ON1 reports how many past quarantines it would have resolved and
how many of those resolutions a person agrees with before it is switched on. And the automation
changes what a published value means only by adding: a change to an existing term's meaning is never
automatic.

**Amended by D120 and D121.** "Reverting" an overlay entry means deprecating it: a term an edition
has published is never removed or reused. Model output is written to `__inferred` columns. The site
build, the facet generator and the tests load the overlay named in the edition's manifest after the
catalogue in git, so they know every term the data uses. The checks include the repository's own
ontology tests, which is where a proposal with no `version`, or a term defined in three
vocabularies, is caught before it goes live.

### 12.5 Filling missing attribute values (D125)

Sections 12.3 and 12.4 classify items and evolve vocabularies. Neither fills a missing **value** on a
site or a feature: depth, length, working type, era. This stage does, in the two steps the value
model already defines (SPEC-UOD sections 6 and 7), and it reports what it achieved.

**(a) Derived, on every build.** A deterministic step of the registry build runs the rules registered
in `catalog/ontology/derivations.yaml`. Those there today stay (among them `era_from_discovery_year`,
`depth_phrase`, `working_types`, `dimensions`, `size_band`, and SPEC-UOD's `region_from_boundary`,
`kind_from_features`, `kind_from_name_tokens`, `size_from_production`, `depth_from_text_band`). New
rules, each registered with a version, a reliability and tests:

| Rule | Output | From | Notes |
|---|---|---|---|
| depth from linked features | `depth_m` (maximum, and the count it rests on) | shaft depths in the openings, WABMINES and Victorian shaft layers linked to the site | reliability multiplied by the link's confidence |
| length from linked features | `length_m` | adit and drive lengths in the same layers | as above |
| length from geometry | `length_m` on a feature | a line feature's geometry, measured on the ellipsoid | never for points |
| working type from feature types | `working_type` on the site | the types of its linked features | extends `working_types` |
| working type from text patterns | `working_type` | name and remark tokens ("shaft", "adit", "open cut", "costean") | a pattern table in `catalog/`, not code |
| depth and length parsed from remarks | `depth_m`, `length_m` | remark text with units: feet, fathoms, metres, chains | units converted with `pint`; the phrase kept as the basis; a bare number with no unit is not parsed |

Every value so produced has provenance `derived`, the rule id and version in its basis, and a
confidence from the rule's reliability. A rule never overwrites a `source` value. A rule changed
without a version bump fails the tests (SPEC-UOD 6). Reliabilities are hypotheses until checked on a
labelled sample, and are reported with it.

It runs from slice 1, on whatever the registry then holds. Rules that read linked features do nothing
until feature sources arrive (slice 4 on), and their fill rates rise slice by slice, which the report
below shows.

**(b) Inferred, in the enrichment Job.** For attributes marked `inferable`, on records whose value is
still `unknown` after (a): extraction from the site's own text, from linked document pages (publisher
text first, 11.5) and from link-only metadata (a Trove or archive title, never fetched text), by a
pinned model under the monthly cap of D120. Written only to the `__inferred` companion columns, with
the confidence, the model id and revision, the prompt version, and the ids of the evidence items the
value came from. Calibrated per prompt version on a labelled sample committed with the prompt; an
uncalibrated prompt's output is not published (SPEC-UOD 7, unchanged). Deterministic filters first,
tier 1 first.

**(c) Fill rates, per run.** For every attribute of sites and features, the share of records whose
value is known from a source, derived, inferred, unknown or not applicable, by source and in total,
published as `status/fill_rates.parquet` and summarised on the registry card. A fall in an
attribute's `source` share of more than its threshold holds the edition (7.5).

**(d) Display.** Derived and inferred values are shown by default, each marked with its provenance
and its confidence band (0.8 and 0.5, D111), on the site page, the site dossier and the card. This
supersedes two defaults of SPEC-UOD: section 7's "the reader opts in" and section 8's "Include
inferred" toggle being off. The toggle stays, on by default, so a reader can still hide inferred
values; the minimum-confidence control is unchanged. Facet counts include derived values as they do
now, and include inferred values only while the toggle is on. The storage rule does not change:
an inferred value is never copied into a main column.

**(e) Vulcan.** Depth, length, working type and era are each filled or explicitly `unknown`, with
provenance (13.4).

## 13. Exemplar: Vulcan mine, Irvinebank

The Vulcan tin mine, 0.9 km west of Irvinebank in north Queensland, is the worked example and the
acceptance target for enrichment. What follows was read from the data in this repository (aggregates
and ids only) and from three small requests; the notes are in
`docs/research/vulcan-dossier-links.yaml` (removed since; at commit `87f006b7`).

### 13.1 In the registry today

| Fact | Value |
|---|---|
| `ama_id` | `AMA-AV7MT7WMSC`, name `VULCAN TIN`, status `ABANDONED` |
| Position | 145.196235 E, 17.426785 S; locality "0.9 KM W OF IRVINEBANK." |
| Members | `au_qld_minocc:37000` (anchor) and `au_nat_occurrences:337160` (matched by name and position, score 0.92) |
| Commodities | tin first; bismuth, copper, lead, tungsten |
| Depth | 453 m; production recorded; host unit Hodgkinson Formation |
| Features linked to the site | 37: 13 shafts and 2 adits from the underground-workings layer, 12 shafts and 2 adits from the mine-openings layer, and 4 dumps, 3 pits and 1 shaft from the abandoned-mines layer |
| Features within about 2 km | 223, of which 206 are shafts of the underground-workings layer |
| Sites within about 2 km | 112 |
| Same-name sites nearby | Vulcan West, Vulcan Hope?, Vulcan Hope Extended?, Little Vulcan, and a second "Vulcan" (`AMA-WOQWXEPM2Z`) about 330 m north that is not merged with this one |
| Imagery | 2 satellite chips, 1 aerial photograph, 2 terrain views, already committed under `data/imagery/qld-tsv-cooktown` |

Two things the dossier must handle, visible already: the two openings layers probably describe the
same shafts (13 and 12, 2 and 2) and must not be added together; and the second "Vulcan" record is
either a duplicate for the resolver or a related site, and the dossier should say which is unknown
until it is settled.

### 13.2 What a full dossier collates

"Auto" means the scheduled pipeline can retrieve it with no person and no model. For Vulcan, **found**
means checked in this session; **unverified** means believed to exist, not checked.

| # | Category | Where it comes from | For Vulcan | Retrieval | Licence class | Linked by |
|---|---|---|---|---|---|---|
| 1 | Registry and source records | `sites`, `site_members`, `source` tables | **found**: 2 source rows | auto (ingestion) | OPEN | key |
| 2 | Workings, openings, hazards | `features` (QLD abandoned mines, underground workings, mine openings) | **found**: 37 linked | auto (ingestion) | OPEN | publisher's site reference, then distance |
| 3 | Production and history | the Queensland database's production, resources and text tables (staged) | unverified: `has_production` is true; the tables were not queried for site 37000 | auto once SPEC-MODEL's views are published | OPEN | key |
| 4 | Geology and occurrence context | registry attributes; later, surface geology as a live resource (D46) | **found** in the registry row | auto | OPEN | key |
| 5 | Tenements, past and present | a tenement source (SPEC.md section 9; not built) | unverified: report titles name ML 201821, ML 3845, ML 4018, EPM 14741, EPM 107 | auto when the source exists | OPEN (to confirm) | polygon, then number |
| 6 | Company and survey reports | GSQ catalogue API | **found**: 3 by keyword (1 titled for the Vulcan prospect, 2 covering the field); all labelled CC BY by the portal, whose terms exclude third-party material (D55) | index: auto. Files: not from a cloud address (WAF); needs the owner's connection or the publisher's answer | OPEN_FILE; published (D114) | key (not run), then tenure, footprint, name and place |
| 7 | Report text | publisher's `.docx`, then text layer, then our OCR | **found**: all 3 offer a `.docx`; quality unmeasured | auto for publisher text; OCR is a budgeted GPU step | OPEN_FILE; published (D114) | follows the report |
| 8 | Plans, sections, maps | figures detected in the reports (SPEC-MAPS-DATASET) | unverified: the three reports hold 12 TIFF and 26 JPEG pages, unopened | detection and OCR are GPU steps; georeferencing needs a person | OPEN_FILE; published (D114) | follows the report; title block |
| 9 | Satellite imagery | Digital Earth Australia | **found**: 2 chips | auto | OPEN | position |
| 10 | Aerial photographs | Queensland Latest State Program | **found**: 1 | auto | OPEN_NON_COMMERCIAL; public and labelled (D107) | position |
| 11 | LiDAR terrain | Queensland 1 m, GA 5 m | **found**: 2 views | auto | OPEN_NON_COMMERCIAL for Queensland 1 m; OPEN for GA | position |
| 12 | Heritage listings | Queensland Heritage Register (data.qld.gov.au, CC BY 4.0, XML and boundaries) | unverified: the datasets exist [T]; no entry was looked up | auto: a boundary join | OPEN | footprint, then name |
| 13 | Newspapers | Trove | **not run**: `robots.txt` disallows the browser route (section 11.7) | auto through the Trove API once a key is set (D108) | LINK_ONLY | name and place, date window |
| 14 | State archives | Queensland State Archives catalogue | unverified; terms unread | to be determined per host | LINK_ONLY | name and place |
| 15 | Library and museum photographs | State Library of Queensland, museums | unverified; terms unread | to be determined per host | LINK_ONLY unless a record states an open licence | name and place |
| 16 | Related sites | registry: same name family, same field, shared tenement, shared company | **found**: 5 by name; 112 within 2 km | auto | OPEN | derived |
| 17 | Access, land tenure, safety | cadastre and protected areas as live resources (D46); hazard features from category 2 | unverified | auto where a registered resource exists | per resource | position |

### 13.3 Vulcan's items, classified

How the items found so far would be classified under section 12. The values are worked by hand from
the rules, to show the shape; none is pipeline output.

| Item | `artifact_kind` | `document_type` / `figure_type` | `subject_kind` | `relation` | `link_method` | Confidence | `licence_class` | Era, commodity |
|---|---|---|---|---|---|---|---|---|
| `au_qld_minocc:37000` | DATASET (a record) | n/a | SITE | SAME_AS | SOURCE_KEY | 1.0 | OPEN | SN |
| 13 shafts, underground-workings layer | DATASET (records) | n/a | WORKING | PART_OF | SOURCE_KEY or COORDINATES | per row | OPEN | `working_type` SHAFT |
| report cr015690, "Report on the Vulcan tin prospect, Irvinebank" | DOCUMENT | COMPANY_REPORT (title rule; publisher type code to be crosswalked) | SITE | ABOUT | NAME_PLACE now; SOURCE_KEY if the database names it | 0.6 now | OPEN_FILE | SN; era from the report's own period, UNKNOWN until read |
| report cr065329, EPM 14741 annual report | DOCUMENT | COMPANY_REPORT | FIELD | COVERS | TENURE once tenements exist; TEXT_MENTION now | 0.5 | OPEN_FILE | UNKNOWN |
| report cr000235, EPM 107 annual report 1958 | DOCUMENT | COMPANY_REPORT | FIELD | COVERS | TEXT_MENTION | 0.5 | OPEN_FILE | date 1958 |
| pages of those reports | PAGE | n/a | follows the document | follows | follows | follows | OPEN_FILE | `text_origin` PUBLISHER_TEXT_FILE if the `.docx` passes the test |
| satellite chip, earliest | SATELLITE_CHIP | n/a | SITE | DEPICTS | COORDINATES | 0.9 | OPEN | date of acquisition |
| aerial photograph | AERIAL_PHOTO | n/a | SITE | DEPICTS | COORDINATES | 0.9 | OPEN_NON_COMMERCIAL | date of the frame |
| hillshade, 1 m | TERRAIN_PRODUCT | n/a | SITE | DEPICTS | COORDINATES | 0.9 | OPEN_NON_COMMERCIAL | n/a |
| Vulcan West (`AMA-XRG7YLSAXX`) | DATASET (a site) | n/a | SITE | NEAR | derived: name family and distance | 0.7 | OPEN | n/a |

### 13.4 Acceptance

"Build the Vulcan dossier end to end" is the done-when of the enrichment tasks:

1. `python -m ama.enrich --sites AMA-AV7MT7WMSC` runs from a clean checkout against a published
   edition and exits 0; a second run does no work (every component a memo hit) and makes no commit.
2. The `site_dossiers` row for the site has a `coverage` value for all 17 categories, none of them null,
   and `not_searched` only for categories whose source is not built, each with the reason.
3. `site_items` for the site holds at least: the 2 member records, the 37 features counted once per
   physical opening, the 3 reports, their pages with a `text_origin` each, the 5 imagery items, and
   the 5 related sites; every row has a licence class, a link method, a confidence and no null
   classification value.
4. The Queensland database key join for site 37000 has run, and the number of reports it finds is
   reported beside the 3 the keyword search found.
5. Every item carries its licence, licence class and evidence; no `LINK_ONLY` item has bytes in any
   repository; non-commercial items are labelled and called out on the card (the gate tests).
6. The site page renders the dossier from `site_items` alone, with link-only categories shown as links or as "not searched", and links shown by the confidence
   bands of section 11.8.
7. The numbers in section 13.1 are reproduced by the pipeline's own output, or the difference is
   explained.
8. Terrain (D124): both Queensland LiDAR services were tried for the site and the result of each is
   recorded; the native windows are in `minetl-imagery` as COGs with their epoch list; and Vulcan's
   shafts are visible in the detail view derived from them, shown beside today's view in the pull
   request.
9. Values (D125): `depth_m`, `length_m`, `working_type` and `era` on the site are each filled or
   explicitly `unknown`, with provenance, rule or model, and confidence; the 13 shafts and 2 adits
   of the underground-workings layer contribute where they carry a depth or a length.

### 13.5 The Irvinebank test set (D129)

Vulcan alone was too kind a test. The owner named two more, both near Irvinebank: Governor Norman
and the group around it, "which actually had adits, portals, declines, lots of stuff that was
missed", and Great Southern; and asked for "a test case for detail retrieved as well as enrichment
and show me". So the acceptance fixture is now a set, and it tests two things: what is retrieved
from sources, and what enrichment adds.

The set: **Vulcan** (`AMA-AV7MT7WMSC`), **Governor Norman** (`AMA-CXS2XQ2XDJ`) and **Great Southern
Tin** (`AMA-KDCNUEQVIU`), each with its group and neighbours (Lady Norman, Lady Norman South, Vulcan
West, Little Vulcan, Vulcan Hope and Vulcan Hope Extended, the last two uncertain).

What the lead found, from the committed data and light requests to Queensland's AbandonedMines
MapServer (the lead's baseline, not re-checked in this design pass):

| Fault | Evidence | Fixed by |
|---|---|---|
| Workings linked to the wrong site | Governor Norman has depth 80 and length 120 from its source and **no** linked feature. Within 1.3 km the workings are linked by `nearest` to 16 small registry sites (Rebound 15, Divine 9, Rosey Rose Line 6, and others), none to Governor Norman. Statewide the feature link rules are `nearest` 8,412, `ref` 6,402, `none` 7,060 | 13.6 points 3 and 4; 13.7 |
| No level above the site | "The Governor Norman group" does not exist as an entity, so nothing can roll up to it | 13.7 |
| Layers not ingested | 62 "Underground workings outline" (275 polygons), 44 "Mine openings vent (survey)", 60 "Mine openings remediation (survey)", 14 "Program sites", 25 "Urban remediation areas" | 13.6 point 1 |
| The same opening counted twice | Great Southern's 9 openings appear in both `au_qld_am_ugw` and `au_qld_mineopenings` | 13.6 point 5 |
| A layer that cannot be queried by place | layer 45 returns 0 to spatial queries because the server fails geometry for most rows; by `minocc_id` it returns Great Southern 9 (Portal 3, Vertical shaft 6), Vulcan 14 (Portal 2, Vertical shaft 12), Governor Norman 0 | 13.6 point 3 |
| Fields dropped | layer 45's `direction` and `commodity` | 13.6 point 2 |
| Terms collapsed | the source's "Portal" is mapped to `ADIT`, though `PORTAL` is already a term of `working_type` | 13.6 point 6 |
| Workings in no GIS layer at all | the adits, portals and declines the owner knows at Governor Norman | 13.8 |
| Values not filled | the three sites and their neighbours have `site_kind` UNKNOWN and `working_type` null | 12.5 |

### 13.6 Retrieval of source detail (D126)

1. **Every layer of a service is catalogued.** For a map service the catalogue lists every layer with
   one of three states: ingested, not relevant with the reason, or not yet ingested with the task.
   A layer the service gains is reported by the weekly run. For AbandonedMines that adds 62, 44, 60,
   14 and 25. This is the completeness matrix of SPEC-INGEST applied to layers.
2. **Geometry and fields are kept.** A feature keeps its source geometry type: point, line or
   polygon (layer 62's outlines are polygons, and a decline or drive may be a line). The point used
   on maps is derived from it and marked `derived`. Every source field is kept in the `source` and
   `harmonised_full` tables; fields with a home in the model are mapped (`direction`, `commodity`,
   `rem_status`), and the rest are carried and counted as unmapped, never dropped (SPEC-MODEL's
   dispositions).
3. **Link by key first.** A feature that carries the site's own key (`minocc_id`) is linked by it,
   `link_rule: key`, before any spatial rule is tried. A layer whose geometry fails on the server is
   read by attribute and object id, never by a spatial query.
4. **Then by place, with the hierarchy in mind.** `within` an outline or a lease polygon beats
   `nearest`. `nearest` chooses among sites weighted by what they are: a mine with recorded depth,
   production or a group outranks an unnamed occurrence at the same distance. The distance, the
   runner-up and its distance are kept, so a doubtful link is visible and has a lower confidence.
   A feature linked to a small site still rolls up to that site's group (13.7).
5. **One opening, one feature.** The same physical opening in two layers (45 and 63) is one feature
   with two source records: a working-working `same_as` relation, which SPEC-MODEL 4 already
   provides, decided by key where both carry one and otherwise by distance within the layers' stated
   accuracy and agreeing type. Counts are of physical openings. Both records stay in `source`.
6. **The source's terms are kept apart.** Portal, adit, decline, vent, winze and stope are distinct
   terms of `working_type` and are mapped one to one from the source's own values; a portal is the
   entrance of an adit or decline and is related to it (`part_of`), not renamed as it. Where a
   crosswalk merged terms that the vocabulary keeps apart, that is an error the checks report.

### 13.7 Sites, groups and fields (D127)

The levels: lease or working, then mine (the site), then **mine group**, then field or district.

What the model already provides, so that nothing is invented twice: SPEC-MODEL 4 has site-site
relations `same_as`, `part_of`, `parent_of` and `duplicate_of`, and working-working `same_as`,
`part_of` and `survey_of`; `place_kind` has `MINING_FIELD`, `MINING_DISTRICT` and `PROGRAM_SITE`; the
attribute `site_group` and the rule `mining_field_v1` (163 field names from Queensland's texts)
exist. Fields and districts are therefore places already, and a site's field is a relation to a
place. What is missing is the group as an entity, and anything that builds or uses these relations
beyond `same_as`.

The design: **a group is a site**, with `site_kind: MINE_GROUP` (a proposed term) and its own
`ama_id`, related to its members by `parent_of` and `part_of`. It has no source record of its own
unless a source names it; its values are derived from its members. Being a site, it has a permalink,
a page, a site dossier and a card with no new machinery, and `site_items` for a group is the union of
its members' items, each counted once.

Groups are proposed from, in order: a source's own relations (OZMIN deposit groupings, Queensland
MINOCC parent and related fields, `site_group`); shared name stems ("Lady Norman", "Lady Norman
South"; "Vulcan", "Vulcan West", "Little Vulcan"); a shared outline, lease or program site; spatial
clustering within a field; and, in enrichment, documents that describe mines together. Each
membership is a relation with a method, a confidence and a basis, shown by the bands of D111. A group
from names and distance alone is `derived` with a modest confidence and is listed as such. Group ids
are stable under SPEC-IDS and aliased like any site's (D118).

### 13.8 Workings from documents and plans (D128)

Some workings are in no GIS layer. For the test set, enrichment extracts them from report text and
from plans and sections: adits, portals, declines, shafts with depths, levels and stopes. Each
becomes a feature with `working_type`, whatever dimensions the document gives (with units, through
the same parsing as 12.5), provenance `derived` where a table or a title block states it outright
and `inferred` where a model read it, a confidence, and the ids of the pages or figures it came
from. A feature from a document has a position only if the document gives one or the plan is
georeferenced (SPEC-MAPS-DATASET; a person is needed for that today); otherwise it is linked to its
site with no geometry and says so. It is matched against GIS features first, so a shaft known to
both is one feature with two kinds of evidence. Model steps run under the cap of D120.

### 13.9 The fixture, the test and the report

**The fixture** is `tests/fixtures/irvinebank/expected.yaml`, committed with this design: per site,
every layer and record expected to hold something, the counts above, the openings by `minocc_id`,
the duplicates to collapse, the fields to keep, the values to be filled, the group members and
candidates, the documents. Each expectation says from which slice it applies, so an early edition is
not failed for what it cannot yet hold. Its numbers are the lead's baseline and are marked so; a
number is marked verified when the test first reproduces it, or corrected with the reason.

**The test** (`tests/test_irvinebank.py`, task TS1) runs against every edition, as an edition check:
an expectation that applies and is not met makes the edition `held` (7.5).

**The report** is how the owner is shown. Each run renders one page for the set, published to the
preview site and linked from the status table and the Discussion comment. For each test site and
group it shows four things: what was retrieved from sources, layer by layer and record by record,
against the checklist; what enrichment added, with provenance and confidence; what is still missing,
each with the slice or task that will supply it; and the site dossier itself. It carries the edition id and is kept per edition, so two runs can be compared. From the first
enrichment task it covers the whole Queensland exemplar set (11.12), and shows for each site its
`enrichment_score` with inputs, target, level reached, cost, candidates, facts, and what each stream
produced, with the share done by procedural code. The same data is published as
`status/testsets/irvinebank.json`.

Slice 1 produces the first report: the three sites from `au_qld_minocc` live, with nearly everything
else under "still missing". Slice 4 fills in the openings by `minocc_id`. Slices 5 to 8 bring the
AbandonedMines layers, the new layers, cross-layer identity and the groups. Enrichment brings the
documents, the workings read from them, the terrain and the inferred values. The acceptance of 13.4
now reads on the whole set: its points hold for each of the three sites, and for each group's
dossier.

## 14. Consumers, and what stays in git

> **Deploy is local (D150, 2026-12-21), replacing the `ama-deploy` Job described below.** The owner:
> "why do we need CF to deploy? just use local wrangler if needed". The site is deployed by
> `ama deploy` on the owner's machine: it reads `editions/current.json` on the Hub with a conditional
> request, and if the edition is new and deployable by D117's rules (`ok`, or `degraded` within its
> limits; never `held` or `failed`; at most one a day), it downloads the edition, runs the page
> build, builds `apps/web` and runs the pinned `wrangler deploy` with the login that machine already
> has. It is run by hand, or by a launchd timer or the existing self-hosted runner. **No Cloudflare
> credential leaves that machine**: nothing is copied into Hugging Face secrets, the bootstrap step
> that did so is removed, and the owner action to narrow the token goes with it. **The trade-off:**
> a deploy happens only when that machine is on, so the site may lag an edition by hours or days;
> the data editions on the Hub stay fully cloud-scheduled and are never late for that reason. The
> status badge shows the edition the site was built from beside the latest one. Where the text
> below says the deploy Job, read `ama deploy`.

| Consumer | Reads | How it is pinned |
|---|---|---|
| Site build (`deploy.yml`, `ama.pages`) | registry tables and app files | the edition id passed as the workflow's input by the Job, or `editions/current.json` when run by hand. The build downloads that edition (`snapshot_download` at the manifest's commits) into `data/`, proceeds as now, and writes the edition id and date into the built site (`config.json`, and the footer line of section 8.4). The Worker never reads the Hub at run time (D33 stands) |
| Tests | fixtures in git; an edition on demand | `tests/fixtures/`; `AMA_ROOT` for a downloaded edition |
| Enrichment | a registry edition | the edition id it was started with |
| People and other programs | `hf://datasets/drksci/minetl@edition-<id>/…` | the tag |

**Every reader of `data/` today, and where it reads after the move** (the review's finding 3):

| Reader | Reads today | After |
|---|---|---|
| Explorer, in the browser (`site/db.js`) | Parquet from its own origin at paths listed in `index.json` (`site_members.parquet`, `sites/AU/…`) | the same paths: the registry tree is unchanged (6.2), and the deploy copies it to the site as now |
| Site payloads and the explorer drawer | `data/gold/views/` (activities, documents, parties, measures, texts, tenures), built by `model.yml` | `views/` in `drksci/minetl`, built by the ingestion Job's stage, model and views steps (D121) |
| `ama.model`, `ama.stage` | local `stage/`, `canonical/` | the same local layers inside the Job, saved to `drksci/minetl-ops` with the state archive; `harmonised_full` is written because the Job does build `canonical/` |
| `model.yml` | commits views and manifests to git | retired with `sync.yml`; its steps are steps of `minetl-ingest` (a sibling Job `ama-model` if the time needs it) |
| `imagery.yml`, `imagery/display.py` | `data/imagery/<selection>/*.jsonl` in git | stays a manual, capped workflow (D88); writes `selections/<selection>/…` in `minetl-imagery`; `display.py` reads the edition's copy (ES2) |
| Pages manifest (`tests/test_pages.py`) | a committed manifest compared with the generator | written into the edition by the deploy build; the test compares the generator with a fixture edition under `tests/fixtures/` |
| Tests reading `config.DATA` (fifteen files) | `data/` | fixtures; `AMA_DATA` selects a downloaded edition without moving the catalogue or `apps/web/public`, which `AMA_ROOT` moves today |
| Site build | `data/gold`, `data/imagery` | the edition named in `editions/current.json` |

PP9's test changes with this. A byte-identical site is asked only of the same data: the edition is
published from the commit whose `data/` is in git, and the two builds are compared by a hash of
`apps/web/public/` with the edition stamp left out.

**A successful edition goes live by itself (D106, as amended by D115).** After publishing, the
ingestion Job moves `editions/current.json` (the `latest` pointer) and starts the `ama-deploy` Job
with the edition id. That Job downloads the same code bundle, downloads the edition, runs
`python -m ama.pages`, builds `apps/web` with Node, and runs the Worker deploy against Cloudflare,
writing the edition id and date into the built site. There is no pin committed to git, no pull
request, no GitHub token in any Job and no dependence on the owner's self-hosted runner for a data
deploy. A `failed` run publishes nothing and deploys nothing. A `degraded` run deploys: the stale
sources are named on the site.

It is a separate Job, not a step of ingestion, so that a slow or failed deploy cannot turn a published
edition into a failed run, and so that its timeout is its own: `deploy.yml` allows 120 minutes today
because about 4,900 shards (600 MB) are written and uploaded (D87). The deploy Job's timeout is set to
3 hours and its measured time is recorded in the first run's handoff.

**Code changes still deploy through `deploy.yml`**, on a push to `main`, as now. Two things follow
and are handled in PP8: both paths must build from the same edition (`deploy.yml` reads
`editions/current.json`), and the bundle the deploy Job uses must include `apps/web/`, `site/` and the
Node lockfile, so a site change reaches data deploys only when a new bundle is pushed. The deploy Job
records the bundle's commit in the built site beside the edition id, so a page says exactly which code
and which data made it.

What this means, stated plainly: the public site changes with no person looking first, and the
Cloudflare credentials now also live in Hugging Face Job secrets. DECISIONS.md already notes that the
existing Cloudflare token reportedly carries more permission than a deploy needs (it includes R2).
Copying it widens where that token lives; a token limited to Workers Scripts edit and Workers Routes
edit on the one zone would be the better one to copy. That is a recommendation, not a blocker. The
guards on the content are the edition checks, the acceptance run on the published edition (section 10)
and rollback: `ops rollback <id>` followed by `ops deploy <id>`.

`deploy.yml` loses its `data/gold/**` and `data/imagery/**` path triggers, which can no longer fire
(finding 7).

**In git after the migration:** code, `catalog/` (sources, mappings, ontology, crosswalks, pins,
`publish.yaml`, `enrich.yaml`), `docs/`, tests and `tests/fixtures/` (the Palmer River slice and small
per-connector samples), workflows. `data/manifests/stage/`, `products/`, `relations/` and `ledger/`
stay for now: they are written by the evidence workflow, which runs where it can commit, and
`hub_staged` reads them from the bundle.

**Leaving git:** `data/source`, `data/harmonised*`, `data/registry`, `data/manifests/<source>.json`,
`data/pages`, `data/imagery`. About 170 MB in 1,200 files today [T, counted in this checkout].
History is not rewritten.

`docs/LICENCES.md` stays generated and committed, but by a person's pull request when the catalogue
changes, not by the Job.

## 15. Migration

Each step is one pull request, reversible, with its verification. Briefs are in
[DELEGATION.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/DELEGATION.md) under "Pipeline, estate and enrichment". Steps on one line of the
"After" column can run in parallel.

The prioritised order of every task, with what each delivers, is [BACKLOG.md](https://github.com/drksci/minetl/blob/a84ac6d7/docs/BACKLOG.md) (D144).

### 15.1 Delivery in slices, one source at a time (D122)

**Slice 1 is both MINOCC distributions (D163).** `au_qld_minocc` (the ArcGIS service) and
`au_qld_minocc_db` (the Access database in the publisher's zip) are both live in slice 1, harmonised
into one set of tables: every database table raw in `source/` through a new `access` connector
(`mdbtools`), sites joined on the occurrence number normalised as `int_text`, one record a site with
provenance per value, disagreements kept as statements. The zip is obtained by D83's ladder, since a
plain request is refused. Seventeen sources, not eighteen, are imported once; the slice that was to
migrate `au_qld_minocc_db` (slice 8) is part of slice 1. Tasks S1.2a, S1.2b, S1.2c and S1.4 in
BACKLOG.md replace S1.2 and S1.4 as tabled below.

**Before the first public edition: no legacy flag (D148, task LG1).** Every site is shown, and the
only lifecycle field is `status` from the `site_status` vocabulary. `is_legacy`, `LEGACY_STATUS`,
the Legacy attribute and its derivation, the `legacy` key in `site_status.yaml`, `points/legacy.json`
and the explorer's legacy facet and default are removed; the default map is all sites coloured by
status. LG1 runs after S1.1 and before S1.5 publishes, so the flag never appears on the Hub. Where
this document or SPEC.md still says `is_legacy`, D148 governs.

The owner wants delivery one source at a time. So the plan is cut vertically: each slice takes one
source through every stage to a published, scheduled, deployed result, and is finished before the
next starts. At most three tasks are in progress at once (D59), and briefs are written only for the
next slice. The PP, NM, ES, EN and ON tasks of 15.2 remain as the inventory the slices draw on; a
slice names the parts of them it builds.

**Slice 1: `au_qld_minocc`, live and production grade on Hugging Face.** An ArcGIS layer, 16 buckets,
the anchor source of the Vulcan exemplar.

| Task | What | Draws on | After | Done when |
|---|---|---|---|---|
| S1.0 | CocoIndex behaviour tests | PP0 | none (running) | six behaviours pass or fail, written down; the branch of 4.2 named |
| S1.1 | Names: the layers renamed; `catalog/publish.yaml` with every repository, bucket and Job id by the rule of 6.1, and a test of it | PP1, NM1 (names) | none | full suite once; data files pure renames; the naming test passes |
| S1.2 | The `arcgis` connector, the HTTP client, and the extraction component for this source with admission checks, quarantine and status | PP2, PP3 | S1.0, S1.1 | recorded-response tests; one live run; a fake failing each check is quarantined with last good raw kept |
| S1.3 | Publisher, gate (licence, sensitivity, `commercial_use`), editions with `held`, cards for `drksci/minetl` and `minetl-sources`, the collection | PP5, ES1 | S1.1 | fake-Hub tests: idempotence, stale parent, the gate tests, owned paths only; one scratch repository `drksci/minetl-test-publish`, then deleted |
| S1.4 | Registry from the published sources (one, here), `ids/aliases.parquet`, the edition checks with the alias rule | PP5, D118 | S1.2 | registry bytes for this source's sites equal a build from today's data restricted to it; a forced merge writes an alias; a forced retirement without one fails |
| S1.4b | The one-time import: today's harmonised files for the other eighteen sources, published to `minetl-sources` as they are and marked `stale: not yet migrated` in the status table and on the cards (D123) | PP7 | S1.3, S1.4 | every imported file's hash equals git's; the registry built from one live and eighteen imported sources equals today's registry for those eighteen sources' sites; `tests/test_data_contract.py` passes on the scratch edition |
| S1.4c | Derived values on the registry build: the registered rules, the parsing of depth and length from remarks, and the fill-rate report (D125; the first part of VF1) | VF1 | S1.4 | every rule has tests and a version; `status/fill_rates.parquet` published; no `source` value overwritten |
| S1.5 | The Job: entry point, lease, state archive by lineage, `ops`, the bootstrap workflow, the bundle uploaded on push to `main`; first public edition; the weekly schedule; badge and Discussion | PP6, PP7, PP8 | S1.3, S1.4 | reach test from a Job; a local double run with the fake Hub does nothing the second time; the viewer API reports every config valid; round trip of every table |
| S1.6 | `ama deploy` from the owner's machine with local `wrangler` (D150); the site build reads the edition | PP8, PP9 (the site build's part), D115, D117 | S1.5 | the Hub edition built and deployed by the Job to the preview environment, compared with the site built from git, then to production; measured minutes in the handoff; no secret in a log |
| S1.6b | The Irvinebank test set: the edition test over `tests/fixtures/irvinebank/expected.yaml` and the first report page on the preview site (D129; the first part of TS1) | TS1 | S1.5 | the report shows the three sites from this source, with everything not yet expected listed as missing and why; linked from the status table |
| S1.7 | Slice acceptance (the lead) | n/a | S1.6 | two consecutive scheduled runs, the second publishing nothing if the source is unchanged; a forced source failure publishes status only and keeps the last edition; a forced registry fall ends `held`; cost in COSTS.md |

Run order under the limit of three: S1.1 with S1.0 finishing; then S1.2 and S1.3 together; then S1.4
and S1.4b; then S1.4c with S1.5; then S1.6 with S1.6b; then S1.7.

**Slice 1 goes to production with a full registry (D123, the lead's decision).** A one-source
registry on drksci.com would take eighteen sources off the public site. So slice 1 imports, once,
today's harmonised files for the other eighteen sources from git into `minetl-sources`, unchanged, and
the registry is built from all nineteen: one live, eighteen imported.

- An imported source has the status `stale: not yet migrated` in `status/sources.parquet`, on the
  cards and on the site, with the date of the git data it came from. It is not `degraded`: the run
  is `ok`, and the freshness limit of section 5.4 does not apply to it.
- The scheduled Job does not fetch an imported source. Its files are carried from edition to edition
  by hash, and `sync.yml` stops writing it once the import is made, so there is one copy of the truth.
- Each later slice replaces one imported source with its live pipeline. The slice is accepted when
  the live source's harmonised table has been compared with the imported one (row counts, keys and
  the fields that differ, as aggregates) and the registry's change is explained.
- `tests/test_data_contract.py` runs on the published edition from slice 1 onward, because the
  edition holds every catalogued source.
- The import copies files that were built with e-mail redaction (`au_vic_shafts`); its own slice
  rebuilds it without (D113). Staged Queensland sources are imported as harmonised files like the
  rest; their staged tables move in their slices.

What waits for the last slice is smaller than before: `data/` leaves git, and `sync.yml`, `model.yml`
and `fetch.py` are retired. `views/` is imported with the registry tree at slice 1 and is built by the
Job from slice 6.

**Later slices.** Each adds one source through the same path and ends with its own acceptance: the
source published, the registry rebuilt with it, two scheduled runs clean. The order proves each
connector kind early and then follows catalogue priority.

| Slice | Source | Kind | What is new in it |
|---|---|---|---|
| 2 | `au_sa_mindep` | wfs | the WFS connector and a weak probe; public by the owner's override on an inferred licence; cross-source resolution with two sources |
| 3 | `au_nt_modat` | csv_zip | the archive connector |
| 4 | `au_qld_mineopenings` | arcgis_gappy | the first feature source: `features`, `harmonised_features`; the derivation rules that read linked features start to fill (VF1); read by `minocc_id` and object id, `direction` and `commodity` kept, Portal kept distinct (RD1); the test report gains the openings |
| 5 | `au_qld_am` | staged | `hub_staged` and the staged tables in `drksci/minetl-ops` (PP4); the originals bucket under its new name (NM1's second part); every AbandonedMines layer catalogued, with 62, 44, 60, 14 and 25 ingested and geometry types kept (RD1) |
| 6 to 8 | `au_qld_am_ugw`, `au_qld_coal`, `au_qld_minocc_db` | staged | stage, model and views in the Job; `views/` published (D121); cross-layer identity of openings (RD1). Queensland is complete, which is what the Irvinebank set needs. Groups (GR1) follow slice 8 as their own task before slice 9 |
| 9 to 19 | `au_nsw_mineview`, `au_wa_minedex`, `au_vic_minsite`, `au_nat_mineview`, `au_tas_minocc`, `au_nat_deposits`, `au_nat_occurrences`, `au_act_minocc`, `au_vic_mineralp`, `au_wa_wabmines`, `au_vic_shafts` | wfs, arcgis, csv_zip | nothing new in kind; `au_vic_shafts` is rebuilt without redaction (D113) |
| 20 | git retired as a data store | n/a | the rest of PP9: `data/` leaves git, `sync.yml`, `model.yml` and `fetch.py` retired; ON1 switched on after its replay. Production has read the Hub since slice 1 |

Enrichment follows the last ingestion slice. It is cut by layer and shown one piece at a time on the
Queensland exemplar set (15.3): the Irvinebank test set first (the
acceptance of 13.4), then the tier-1 queue. ES2, IM1, ES3, EN1 to EN10, ON2 and PP10 are not started
before then. IM1 follows ES2 and takes Vulcan's selection first.

### 15.2 The task inventory

| Task | What | After | Verified by | To undo |
|---|---|---|---|---|
| PP0 | CocoIndex behaviour tests | none | five behaviours pass or fail, written down | delete the test file |
| PP1 | Rename the layers | none | full test suite; the data contract with only names changed; no data byte differs | revert |
| PP2 | Connectors and the HTTP client | PP1 | connector tests on recorded responses; one live source of each kind | revert |
| PP3 | Extraction, admission checks, status | PP0, PP2 | a fake source failing each check is quarantined and its last good raw kept | revert; `fetch.py` still present until PP9 |
| PP4 | `hub_staged` and staged tables in the bucket | PP2 | the four Queensland sources build in an empty directory | revert |
| PP5 | Publisher, gate, cards, editions | PP1 | fake-Hub tests: idempotence, stale parent, the gate tests of section 9; a real private scratch repository | delete the scratch repository |
| PP6 | Job entry point, state archive, `ops`, bootstrap workflow | PP3, PP5 | a local run in an empty directory with the fake Hub, twice: the second does nothing | revert |
| PP7 | First public edition | PP4, PP6, ES1 | reach test from a Job; round trip of every table; the data contract on the published edition; the viewer API reports every config valid | make the repositories private or delete them |
| PP8 | Schedule the Job; badge, Discussion, the deploy Job | PP7 | two consecutive scheduled runs, one with a source forced to fail; the site deployed to Cloudflare by the deploy Job | suspend the scheduled Job |
| NM1 | The naming rule applied: `evidence` becomes `originals` in the public bucket `drksci/minetl`; e-mail redaction dropped | PP1 | every object present under `originals/` with its hash before the old paths are removed; `au_vic_shafts` rebuilt with a stated one-time change | rename the bucket back; restore the `redact_emails` key |
| PP9 | Consumers off git; `data/` leaves git; `sync.yml` retired | PP8 has run twice | the site built from a pinned edition equals the site built from git | revert: the last git copy of `data/` is one revert away |
| PP10 | Registry as one memoised component | PP9 | identical registry bytes | revert |
| ES1 | Estate standard: card template, collection, Croissant and link checks | PP5 | the cards of two repositories differ only in data | revert |
| ES2 | Imagery to `minetl-imagery`, public and labelled | ES1 | the site's imagery section built from the repository equals today's | revert; `data/imagery` stays until verified |
| IM1 | Terrain from both LiDAR services at native resolution; COGs, derived views, large previews, epoch list | ES2 | Vulcan's shafts visible in the detail view, both services tried and recorded; bytes per site reported | revert; today's views stay until verified |
| RD1 | Retrieval of source detail: every layer, geometry and fields kept, key before place, one opening one feature, terms kept apart | slices 4 to 8 | the retrieval expectations of the Irvinebank fixture | per layer: remove it from the catalogue |
| GR1 | Mine groups as sites; features roll up; group dossiers | slice 8, RD1 | the three groups of the fixture exist with members, methods and confidences | remove the `MINE_GROUP` rows; site ids are unaffected |
| TS1 | The Irvinebank test, the report page, `status/testsets/` | S1.5; extended each slice | the report published for every edition | drop the check |
| EN10 | Workings from documents and plans, as features with evidence | EN3, EN4, GR1 | Governor Norman's adits, portals and declines present with evidence ids, or the report says what was read and not found | switch it off |
| VF1 | Derived values: the new rules, `pint` parsing, fill-rate report | S1.4, then extended each slice | every rule tested and versioned; fill rates published; no `source` value overwritten | switch a rule off in `derivations.yaml` |
| MD1 to MD8 | Modelling products downstream of the streams (11.16; 15.3) | ST1, the geology stream, IM1 | a wireframe with surface, regolith base and workings for each Irvinebank site | each writes only its own assets |
| EN9 | Inferred values for `inferable` attributes, under the monthly cap | EN3, EN6, VF1 | calibrated on a labelled sample; `__inferred` columns only; Vulcan's four attributes filled or `unknown` | switch it off |
| ES3 | Vocabularies accepted by the automated checks and published | ON1 | `ontology` config lists them | move the files back |
| EX1, EN1, DS1 to DS4, SC1, TR1 to TR3, ST1 to ST9, EN8, EN9 | Enrichment, re-cut by layer (15.3); the briefs EN2 to EN7 and EN10 stand as detail inside them | the last ingestion slice | the acceptance of 13.4 and 11.15 on the exemplar set | each writes only its own tables |
| ON1 | Deterministic ontology and mapping proposer in the weekly Job; the names-only fields table | PP3, PP5 | on recorded history: quarantines it would have resolved, and how many a person agrees with | switch it off: quarantine as before |
| ON2 | Model-assisted proposer in the enrichment Job | ON1, EN6 | estimate, cap and actual cost of the first batch; every accepted value stamped | switch it off |

**The switch has no mirror period.** SPEC-HF section 6 wanted git to stay the source of truth while a
mirror ran "for several syncs". The owner has decided the Hub is the store now (D94). The safety the
mirror gave is kept another way: from PP7 to PP9, git still holds the last committed data and the
site still builds from it; PP9 removes it only after two scheduled runs and a byte comparison of the
built site.

### 15.3 Enrichment, re-cut by layer (D130 to D136)

After the ingestion slices. Every task is built and shown on the Queensland exemplar set first
(11.12), with its numbers in the test report, and widens only through a gate. At most three in
progress (D59). The earlier briefs EN2 to EN7 and EN10 are not thrown away: each is the detail of
the task named beside it.

| Order | Task | What | Replaces or uses | Shown by |
|---|---|---|---|---|
| 1 | EX1 | The experiment: per source, yield per site, link precision on a labelled sample, bytes and requests for a full harvest, licence, cadence, reachability from a Job; the exemplar set and the gate thresholds adopted from the research pull request | new; reads `docs/research/` | a table per source, and the harvest order |
| 2 | EN1 | Framework: the app, the candidate, fact and run shapes, the routine interface and registry, budgets, the search provider interface, `site_items` and `site_dossiers` | EN1 | a toy routine and stream end to end on one exemplar |
| 3 | DS1.x | Bulk harvests, one catalogue each, in yield order, with deterministic linking to all sites: `gsq_report_search` and `qdex_reference_follow` first, then `qld_abandoned_mines_layers`, `tenement_history`, `heritage_register`, `ozmin_references`, then other states' catalogues | EN2, EN5, EN7 | the Vulcan reports found with no model; yield and precision per routine |
| 4 | SC1 | The staged funnel: `score_parametric`, the stage-2 indicators from layers, LiDAR and imagery, `enrichment_score`, `enrichment_target`, `enrichment_level`, `targets.yaml`, triggers, the `ops research` command and request file | new; uses IM1, RD1 | each exemplar's funnel choices with their indicators |
| 5 | TR1 | Triage: bulk acquisition in priority order, publisher text, splitting into parts | EN3 | parts per document, text origin shares, bytes |
| 6 | TR2 | Our OCR for pages with no usable text | EN4 | the share of pages that needed it; quality on a sample |
| 7 | TR3 | Classifying parts into streams: rules first, a model for the remainder | EN6, ES3 | share placed by rule, by model, and left `OTHER` |
| 8 | ST1 | Stream: workings and plans | EN10, SPEC-MAPS-DATASET | Governor Norman's adits, portals and declines |
| 9 | ST2 to ST8 | Streams, one task each: geology; production and resources; history and people; photographs and imagery; newspapers and archives; tenure; hazards and remediation | EN5, EN7, IM1, ES2 | each stream's dossier section on the exemplars, with the procedural share |
| 10 | ST9 | Stream: other, and the report of what lands there | new | what kinds of part are unplaced, as input to new streams |
| 11 | DS2.x | R1 routines, one each: `company_report_web_search`, `asx_announcements_search`, `thesis_search`, `mindat`, the archive and library searches, `trove_api` when a key is set | EN5 | yield, precision and cost per site per routine |
| 12 | DS3 | R2, assisted research, for the gaps | new | candidates no R0 or R1 routine found, with reasons and cost |
| 13 | DS4 | R3, deep research, on demand and for the highest targets | new | a cited brief for each of the three Irvinebank sites, with cost |
| 14 | EN9 | Inferred values from stream facts and research facts | EN9 | Vulcan's four attributes filled or `unknown` |
| 15 | EN8 | Site and group dossiers, cards, site page | EN8 | the acceptance of 13.4 and 11.15 on the exemplar set |
| 16 | MD1 | Public geodata as registered resources and R0 routines: national regolith depth grid, geological maps and structures, drillholes, geophysics | SPEC-3D 2, D46 | coverage of each over the exemplars |
| 17 | MD2 | L0 surface mesh, low-poly, from the native LiDAR windows | SPEC-3D, IM1 | the three Irvinebank surfaces |
| 18 | MD3 | L1 and procedural workings: shaft cylinders, adit and decline lines, from features and the workings stream | SPEC-3D, RD1, ST1 | Vulcan's shafts and Great Southern's portals as elements with provenance |
| 19 | MD4 | L2 regolith base from the national grid, as a marked prior | SPEC-3D, MD1 | the base under each Irvinebank site |
| 20 | MD5 | Assembly: manifest, tables, GLB, the see-through wireframe in the dossier and the viewer; `modelling_target` in the funnel | SPEC-3D 3 and 6, SC1 | the Irvinebank acceptance of 11.16 |
| 21 | MD6 | Lode plane and outcrop trace; orebody surfaces (L3) where drillholes and orientations exist | SPEC-PROSPECTING 7, SPEC-3D, the geology stream | Burra for L3; a lode plane wherever strike and dip are recorded |
| 22 | MD7 | Paleo-surface and eroded extent, with uncertainty | D138 | one exemplar with strike, dip and a regolith base |
| 23 | MD8 | L4 from plans: control points, vectorising, a person in the loop | SPEC-3D 3 and 4, ST1 | Burra, partial; one Irvinebank plan if one is found |
| 24 | AN1 | SPEC-ANALYSIS, SPEC-WATER and SPEC-PROSPECTING products as scheduled Jobs writing to `minetl-derived` | T9, P1 to P4, the water tasks | each on its own schedule, with cost in COSTS.md |
| with their consumers | EV1 to EV5 | Environmental sources as ordinary slices into `minetl-environment` (11.19): EV1 rainfall grids, forecasts and gauges, before WX1; EV2 stream networks and catchments; EV3 regolith grid and geology, before MD4; EV4 drillholes and geophysics; EV5 tenements | new | a card and a status row each; a no-change run fetches nothing |
| after the exemplars | WX1 | `minetl-weather` on the Palmer River and Irvinebank catchments (11.18) | SPEC-WATER | SPEC-WATER section 7; the eligible count and sites per day |
| gate | GT1, GT2 | Widening: exemplars to all Queensland sites; Queensland to other states | new | the measurements of `catalog/enrich/gates.yaml`, in a pull request |

R0 harvesting and linking (DS1.x) run for every Queensland site from the start, since they are cheap
and deterministic. Everything that costs (bulk file acquisition beyond the exemplars, the streams,
R1 to R3) waits for GT1.

## 16. Costs

| Item | Estimate | Basis |
|---|---|---|
| Ingestion Job | about $0.01 a run, $0.50 a year | weekly; under an hour at $0.01 an hour [R]; sources fetched in 10 to 53 s each from a home connection (the owner's figures) |
| Deploy Job | about $0.02 to $0.03 a run | up to 3 hours at $0.01 an hour [R]; `deploy.yml` allows 120 minutes today |
| Enrichment Job, CPU | $0.24 a day if it ran around the clock | $0.01 an hour [R]; it will not run that much |
| OCR Job | unknown until EN2 measures the pages that need it and H4 picks a model | T4 small is $0.40 an hour, L4 $0.80 [R] |
| Public storage | no charge; "best-effort" on a free account | [R] |
| Private storage | 100 GB included on a free account | [R]. Evidence is the item to watch: the Queensland report files alone would exceed it. Open-licensed files go to public repositories, which is one more reason for D94 |
| Bucket pricing | **unverified** | the documentation points to a pricing page that was not read |
| GitHub Actions | the bootstrap, a few minutes, once; the site build as now | |
| Upstream servers | fewer requests than today: one probe for a fresh source, no fetch | section 4.2 |

`docs/COSTS.md` gains these rows when the tasks that incur them merge (D79); this pull
request only marks which of its rows are superseded.

## 17. Questions for the owner

### Resolved (owner, 2026-12-21)

| # | Question | Answer adopted | Decision |
|---|---|---|---|
| 1 | How should a failure reach the owner? | a status badge on the registry's card and a line on site pages and dossiers, from `status/latest.json`; a comment on one pinned "Pipeline status" Discussion on a degraded or failed run | D105 |
| 2 | Should a new edition reach the site by itself? | yes, fully automatic: the Job publishes, moves the pointer and starts `deploy.yml` with a narrowly scoped GitHub token; no pin in git | D106 |
| 3 | May non-commercial imagery be public? | yes: every dataset repository is public, non-commercial items labelled per row and on the card; `ama-restricted` is not created; only the operational bucket `minetl-ops` is private | D107 |
| 4 | Trove | link-only through the official API behind `TROVE_API_KEY`; skipped cleanly with a status note when no key is set; nothing else waits for it | D108 |
| 5 | South Australia and Tasmania in the first public edition | yes, and more generally: the gate no longer reads licence evidence; every `redistribute: true` source is public, with inferred licences flagged | D109 |
| 6 | A host that refuses Hugging Face's network | deferred: PP7 records reachability per host; decided when it happens | D110 |
| 7 | Low-confidence links | shown, by confidence band, one rule for page, dossier and card | D111 |
| 8 | Names-only table of mining fields | yes; and vocabulary and mapping evolution is automatic, reviewed after the fact | D112 |

### Resolved in a second round (owner, 2026-12-21)

| # | Question | Answer adopted | Decision |
|---|---|---|---|
| A | Evidence in public: as it is, redacted, or in part? | public as it is, unredacted ("no need to strip since it's all public data"); the e-mail redaction of published data is dropped too. The name "evidence" goes: one naming rule for the whole estate (section 6.1), under which the originals sit in the public bucket `drksci/minetl` at `originals/` and the private bucket is `drksci/minetl-ops` | D113 |
| B | Report files with no stated licence | "everything public means everything": copied and published, with `licence: not stated` shown on the card and the dossier; no link-only fallback. Trove stays link-only through its API | D114 |
| C | Automatic deploys and the home runner | the Job deploys the site itself, directly to Cloudflare, with the existing Cloudflare credentials copied into its secrets; no GitHub token in the Job; code changes still deploy through `deploy.yml` | D115 |

### Open

None.

### Owner actions

- Optional: register a Trove API key and set `TROVE_API_KEY` as a secret of the enrichment Job (D108).
  Until then newspapers are `not_searched`.
- Pin the "Pipeline status" Discussion once the Job has opened it (pinning through the API was not
  checked).
- Withdrawn by D150 (no Cloudflare credential is used outside the owner's machine). Was: replace the Cloudflare token with one limited to what a Worker deploy
  needs before the bootstrap copies it into the Job's secrets (section 14).

## 18. What was verified, and what was not

**Done in this session (2026-12-21).** Read the documents and code the brief names, and the two
unmerged branches. Read CocoIndex's documentation (the full text and the skill) and the Hub's pages
on storage limits, Jobs, buckets, the viewer, the SQL console, the filter API, Croissant and manual
configuration. Queried the data in this checkout for the Vulcan site (aggregates and ids). Made four
requests to outside hosts: two to the GSQ catalogue API, one to data.qld.gov.au's catalogue API, one
for Trove's `robots.txt`, and none to any source of the pipeline.

**Not done.** No pipeline run, no test run, no fetch of any source, no write to the Hub, no Job. No
code changed.

| Claim | Mark |
|---|---|
| CocoIndex behaviours in section 4.7 | R, except the two marked I |
| Hive folder keys overwrite same-named columns in DuckDB 2.0.1 | T by the hf-store session; not repeated |
| `create_commit` with a stale parent is refused with 412; a repeated publish makes no commit | T by the hf-slice run of 2026-12-13 |
| `list_repo_tree` gives a sha256 for each file | reported by the hf-store session; not re-read |
| Jobs: flavors and prices, default timeout, `attempts`, secrets, scheduled Jobs, bucket volumes writable | R |
| Free account: public storage best-effort, private 100 GB; viewer on private repositories needs a paid plan | R |
| Croissant endpoint; SQL console share link; filter API; embedded viewer parameters | R; none tested |
| Hub collections API; whether the Hub emails on a failed Job; bucket pricing; the Playwright image | U |
| shields.io can read a badge file through the Hub's `resolve` redirect | U; ES1 |
| The Hub notifies a repository's owner of a Discussion comment made with the owner's own token | U, and doubtful; PP8 |
| A Worker deploy (Node, the app build, the upload of about 4,900 shards) runs inside a Hugging Face Job within its timeout; a Job can start another Job with the token it holds | U; PP8 |
| A bucket and a dataset may share the id `drksci/minetl` | U; NM1's first step, with `drksci/minetl-originals` as the fallback |
| `move_bucket` renames a bucket in place and objects can be re-prefixed by the batch call's `copyFile` | R that both exist (the library, the bucket documentation); not run |
| Trove API terms | not read; read before EN5 writes the connector |
| The Jobs network reaches every source host | U; PP7 |
| The `sources-robust` and `hf-store` branches work | U; their authors stopped before testing against real services |
| Mounting 136,000 mostly unselected components is fast enough | U; EN1 |
| Publisher text coverage outside one Queensland sample | U; EN2 |
| Trove's terms of use | not read; `robots.txt` read |
| Vulcan's heritage, archive, library, tenement and production items | U |

## 19. What this document supersedes

| Document | Sections | Replaced by |
|---|---|---|
| SPEC.md | 1 (architecture, rules 1 and 3), 2 (paths and commands that name layers), 3 (layer names and paths; "raw is cached in CI"), 5 (state as a disposable cache; the state guard), 8.1 (introduction by mirror then switch), 11 (`sync.yml`), 13 (the rule to mark a source blocked, already amended by D83) | sections 1 to 8 and 14 here |
| SPEC.md | 4 (catalogue entry and fetcher contract), 6, 7, 9, 10, 12 | **not** replaced; section 4 gains `kind: hub_staged`, `max_row_drop`, `max_age_days`, `max_minutes` |
| SPEC-HF.md | 1 (the table's states), 2 (hive partition folders; config paths), 4 (the orchestrator), 5 (one commit per repository), 6 (migration order), 7 (the gate's rule: evidence is shown, not gated on, D109) | sections 6 to 9 and 15 here |
| SPEC-HF.md | 3 (large binaries), 8 (acceptance tests), 9 (what was run) | not replaced |
| SPEC-INGEST.md | 12 (where things are stored; the edition lock), and "ACQUIRE is outside CocoIndex" in 3 as far as the registry sources go | sections 4, 6 and 7 here |
| SPEC-INGEST.md | everything else, including the canonical model and the ladder | not replaced |
| COSTS.md | the GitHub Actions row's `sync.yml` caching; the Hugging Face row's "no paid compute" | section 16 here |
| DELEGATION.md | H1, H2, H3; the L5 row | PP5 to PP9, ES1 |
| AGENTS.md | the header line ("Parquet committed to this repository … run from GitHub Actions") | sections 1 and 8 here; reworded by PP9 |
| SPEC.md | rule 2 ("no git diff" as the test of an unchanged run), and section 13's line on LLM calls | section 2.3 (no new edition); D120 |
| SPEC-INGEST.md | 11 (stage, map and views as components with a Hub Parquet target; `sync.yml` as the one scheduled workflow) | kept in substance: the components run in the Job (D116, D121); the workflow is replaced |
| SPEC-HF.md | 3 (`cog/` paths against `files/<aa>/…`); 8 (the gate test that expects `ama-restricted`) | sections 6.2 and 9 here |
| DECISIONS | D7, D8, D15, D55; ROADMAP rule 6 for data deploys | D97; D117; D120; D114; D117 |

## 20. Response to review

An independent reading review was posted on pull request 106 against commit `6e6b62f`
(2026-12-21). Its findings are answered here, each with what changed and where. The lead supplied
answers to the reviewer's seven questions for the owner under the owner's "figure out the rest"; the
owner's own words are quoted where there are any. Decisions are D116 to D122.

| # | Finding | Answer | Where |
|---|---|---|---|
| 1 | Automatic publish, deploy and catalogue change run ahead of their guards | **Changed.** An `ok` edition deploys. A `degraded` one deploys only when the degradation is sources kept at last good or quarantined and no id is retired without an alias; anything else is `held` on a revision that is not `main` and is not deployed. The review asked for `ok` only; that would stop the site updating whenever one source stays down, which is the ordinary case and safe to show. Thresholds start conservative. The site deploys at most once a day, batching enrichment editions. The GitHub token is gone (D115); the Cloudflare token's scope is checked and narrowed before it is copied. The reference check and the contract test travel in the bundle. The site build and tests load the overlay named in the edition. "Revert" means deprecate. Model output stays in `__inferred` columns. D15 is superseded for the enrichment Job only, with a hard monthly cap of USD 10. D8 and ROADMAP rule 6 are amended by name for data deploys | D117, D120; 7.5, 8.3, 11.6, 12.4, 19 |
| 2 | The edition and state model breaks once enrichment publishes editions | **Changed** as proposed. State is keyed to the ingestion lineage. Each Job owns declared paths under one lease. Enrichment tables carry the registry edition they were built against, and a referential check is an edition check. The site's cache key comes from the edition id. `deploy.yml` uploads the bundle on a push to `main`, and `ops status` fails when the bundle is behind | D121; 4.4, 7.5, 8.3, 10 |
| 3 | Section 14 misses several readers of `data/` | **Changed.** One row per reader. The registry tree is today's `data/gold` tree unchanged, so the explorer's browser paths hold and D64 is kept. Stage, model and views run in the ingestion Job; `views/` is published in `drksci/minetl`. `imagery.yml` stays manual and writes to `minetl-imagery`. The pages manifest and `AMA_DATA` are covered. PP9's test is restated. Nothing remains on the home runner or in `sync.yml` | D121; 6.2, 14; the PP9 brief |
| 4 | Retired ids are tolerated; the specifications require aliases | **Changed.** `ids/aliases.parquet` is part of the registry, computed from the previous edition's `site_members`; a retired id with no alias or tombstone is an error at any rate. `link_id` and `tenement_uid` get their forms in SPEC-IDS in the task that first writes them (EN1, EN7), not in this pull request, because SPEC-IDS was not re-read for it. On the storage layer `source` against the id kind `source`: the owner chose the layer name (D91); S1.1 checks `tests/test_ids.py` and reports if the two meet anywhere | D118; 6.2, 10; S1.4 |
| 5 | Licence handling: four things left | **Changed.** Question B covers Queensland's company reports: everything is public (D114 supersedes D55), and section 13 now classes the Vulcan reports, their text and figures `OPEN_FILE`, with the portal's CC BY label and D55's reading of its terms both recorded. The gate takes sensitivity per row and per site: D31 and SPEC-IMAGERY 5 rule 5 stand. SPEC-HF 8's gate test is replaced. On cost: the report files are public, so they do not count against the 100 GB private allowance | D114; 9, 13.2, 13.3, 19 |
| 6 | Enrichment redefines tables the product specifications define, and its scope exceeds them | **Changed.** Enrichment is a collation layer. Each product keeps its own tables and the acquisition queue; `site_items` is a union over them. Imagery stays tiered and selected (D88 to D90). The ordering loop with interest is cut by reading a tier frozen at the start of a run. Tile, reach and daily products are not per-site work. The per-site product is the site dossier, table `site_dossiers`, so it does not collide with `catalog/dossiers.yaml` | D121; 11.3 |
| 7 | CocoIndex extraction buys little and makes state load-bearing | **Not adopted**, on the owner's word: "cocoindex leverage helps keep the project / arch simple". CocoIndex is the default and the one framework. Sources with a weak probe are still fetched weekly, as the review says; they gain uniform isolation and error handling, and everything downstream of them is skipped when the fetched content is unchanged. The decision on extraction stays open until PP0 reports, and both branches are written out, with a workaround inside CocoIndex tried before any plain-Python piece. The review's extra test is added to PP0. State being load-bearing is accepted and bounded: losing it costs one cold run and no data | D116; 4, 4.2; the PP0 brief |
| 8 | Process and bookkeeping | **Changed.** The plan is re-cut as vertical slices, one source at a time, on the owner's instruction: slice 1 is `au_qld_minocc` end to end, going to production with the other eighteen sources imported once as `stale: not yet migrated` (D123). Three tasks in progress at most; briefs only for the next slice. Sections 11 to 13 stay in the document as design, and none of their tasks starts before the last ingestion slice. PP1's edit of `tests/test_data_contract.py` is names-only and is allowed by this design's task brief ("may be adapted to renamed paths only, never weakened"); the brief now says so. The `git mv` is kept: a rename at 100 % similarity adds no blob. Section 19 gains the omitted rows. The proposed vocabulary files are not loaded by anything; the checks that would make them live include the ontology tests that catch a missing `version` and a term in three vocabularies. The badge on site pages is written at build time; only the card's badge is read live | D122; 15.1, 19, 12.4 |
| 9 | No field says whether an item may be used in something sold | **Changed.** `commercial_use` (`allowed`, `not_allowed`, `unknown`) is derived from the licence class and carried on every item. Whether anything is sold under Goldspur is not decided by the owner, and nothing else changes now | D119; 9 |

**The reviewer's questions for the owner**, as answered by the lead:

| # | Question | Answer |
|---|---|---|
| 1 | Does B include Queensland's company reports? | yes (D114) |
| 2 | Should a `degraded` edition deploy by itself before thresholds have history? | only when limited to stale or quarantined sources with no unaliased retirement; otherwise `held` (D117) |
| 3 | Every enrichment edition deployed, or one a week? | at most one deploy a day (D117) |
| 4 | Is a token that can start any workflow acceptable in a Job secret? | there is none; the Job deploys to Cloudflare with a Workers-scoped token (D115, D117) |
| 5 | Will anything be sold under Goldspur? | not decided; `commercial_use` makes either answer mechanical (D119) |
| 6 | The monthly cap for model steps in the scheduled enrichment Job? | USD 10 by default, configurable, checked before every call (D120) |
| 7 | Who runs stage, model and views? | the ingestion Job, or a sibling Job if its time needs it (D121) |

**Not taken up, and why.** The review thought the ten-section card, seven repositories and seventeen
dossier categories more than is needed now. The owner asked for the estate standard and the full
dossier by name, so they stay in the design; the slices mean none of it is built before it is
needed, and slice 1 creates two repositories. Cards (SPEC-CARDS's version counter), embeddings for
search and SPEC-EXPORT are outside this design; `commercial_use` is the one hook left for exports.

## 21. Efficiency (D141)

D79 applied to the whole design, on the owner's "ensure the design is optimised to be efficient and
pragmatic / sensible". One rule: **work is proportional to what changed, not to the number of
sites.** Seven habits carry it, and every Job is checked against them below.

1. Memoised components keyed on content hashes (CocoIndex, D116): unchanged input, no work.
2. Conditional requests and probes before a fetch; a bulk or batched read, never a call per item,
   wherever the publisher offers one.
3. Indexes computed once and reused (catchments, zonal cells, link candidates).
4. A cheap threshold before every expensive step.
5. Caches by query, by hash and by (subject, level, prompt version, inputs).
6. No publish when nothing changed, and no deploy when nothing a reader sees changed.
7. A budget and a dry-run estimate before anything metered.

| Job or stage | Work is proportional to | The guard |
|---|---|---|
| `minetl-ingest`, extraction | sources whose probe or content hash changed; weak-probe sources are fetched but rebuild nothing downstream if the hash is the same | 4.2; a run with no change publishes no edition (2.3) |
| `minetl-ingest`, build, registry, derived values | changed buckets; changed sites | memo keys; the registry is rebuilt whole today and that is measured before PP10 is considered |
| Publishing | files whose hash differs | 7.2 |
| `ama deploy` (local, D150) | editions that change what the site shows; at most one a day; a conditional request when nothing is new | D117; uploading only changed shards is not designed and is noted for PP8 to measure |
| Harvest (R0) | catalogue pages that changed | whole-catalogue harvest with a probe, never a query per site |
| Linking | changed index rows and changed registry regions | set-based in DuckDB per system and region |
| Research R1 | **sites whose target is R1 or above, in score order, within the query budget** | see the correction below |
| Research R2, R3 | sites whose target calls for it | the funnel; caps; memoised runs |
| Triage | accepted candidates, cheapest first | byte and request budgets; hash-addressed originals are never fetched twice |
| Streams | parts classified to the stream, at its processor version | a version bump reprocesses only that stream |
| Funnel stage 1 | sites whose registry row changed | memo |
| Funnel stage 2 | sites above the stage-1 threshold whose inputs changed | threshold; its own budget; relief and sky-view only here |
| Modelling | sites whose inputs changed, at their target level | memo per level |
| `minetl-weather` | catchments over a rain threshold that day, among eligible sites only | 11.18 |
| Test report | the exemplar set | fixed and small |

**A correction this pass made.** Section 11.11 first said R1 web search runs "for every site,
upfront". At USD 10 per 1,000 searches, three queries for each of 136,000 sites is about USD 4,000,
most of it on sites with nothing to find. R1 now runs for sites whose `enrichment_target` is R1 or
above, in score order, within the monthly query budget; R0, which costs requests only and is a bulk
harvest, is what runs for every site upfront. D131 is amended accordingly.

**Simplified or deferred.** Each is moved to a later backlog item, not built now.

| What | Was | Now |
|---|---|---|
| Card standard | ten sections, Croissant check and three link forms from the first repository | slice 1 ships the card with its licence table, configs and status badge; the Croissant and link checks wait until a repository has outside readers (ES1b) |
| Repositories | seven named | two are created in slice 1; each other with its first data |
| Browser Job image (Playwright) | proposed for Trove | dropped: Trove is through its API (D108) |
| Registry as one memoised component | PP10 | only if the measured registry build time warrants it; last milestone |
| Dossier categories | seventeen sections | a section is built when a routine or stream fills it; the rest show "not searched" from one generic template |
| LiDAR tile pyramid | a zoomable tile pyramid per site | the site page reads the COG directly; a pyramid only if that proves slow |
| Streams | nine built | built in the order of yield EX1 measures on the exemplars; a stream with nothing on the exemplars stays in the backlog |
| R1 for all sites | every site upfront | by target and budget (above) |
| Model-assisted vocabulary proposer | ON2 with enrichment | after the exemplars are enriched |
| Orebody surfaces, plans to workings, paleo-extent | with modelling | after the procedural levels are shown on the exemplars (MD6 to MD8) |
| Previews | PyVista renders | wireframes and GLB from the tables with trimesh; PyVista only where a render is needed |
| Other states' enrichment | designed alongside Queensland | last milestone, behind gate GT2 |
| Weather | all sites daily | eligible sites, wet catchments only (11.18) |

## 22. Module architecture (D143)

The owner: "try to keep it modular and enterprise-architected / use patterns, abstractions,
encapsulation etc." This section makes the boundaries explicit. It is deliberately small, and one test decides what goes in (D146, the owner: "you can use
frameworks if they are well suited and fitted"; "you can use DI -- less is more as in it has to be
valuable and improve the end result").

**The value test.** A framework, a pattern or an abstraction is adopted only where it measurably
improves the result: tests that are easier to write, an adapter that can be swapped (the fake Hub
for the real one), fewer lines, fewer bugs, a clearer way to extend. The benefit is named where the
thing is listed (22.4, 22.6, and the component table of 11.17). Where no benefit can be named, the
plain form is used. An abstract layer with one implementation and no second in sight fails the test.

### 22.1 Core abstractions

> **Amended by D151 (section 24):** Stage component, Routine, Stream processor and Modelling product
> become one abstraction, the **Facet**; seven remain. The table below is kept as the record of what
> was folded.

Ten, each with one interface. Every implementation is a plug-in registered from the catalogue.

| Abstraction | Interface, in a line | Registered in | Section |
|---|---|---|---|
| **Connector** | `probe()`, `count()`, `pages()` (or windows, or a time range) for one protocol | by `kind` in `catalog/sources/` | 3 |
| **Source** | a catalogue entry, its connector and its mapping | `catalog/sources/` | 3, 11.19 |
| **Stage component** | a memoised CocoIndex unit: inputs by hash in, declared target states out | the app that mounts it | 4 |
| **Check** | `run(inputs) -> findings`; admission, schema, edition, test set | `catalog/checks.yaml` | 5, 10 |
| **Gate** | `destination(item) -> public | withheld | link_only`, from licence and sensitivity | one policy object | 9 |
| **Store** | read, write, list, hash by `ama://<layer>/<path>`; local and Hub adapters | `catalog/storage.yaml` | 6, 7 |
| **Routine** | `run(subject) -> candidates` | `catalog/enrich/routines.yaml` | 11.11 |
| **Stream processor** | `run(part) -> rows of the stream's table` | `catalog/enrich/streams.yaml` | 11.14 |
| **Modelling product** | `build(subject, level) -> assets`, reading harmonised data and stream tables only | `catalog/enrich/products.yaml` | 11.16 |
| **Job** | an entry point that composes stages, takes the lease, publishes and records the run | `catalog/publish.yaml` | 8 |

**The rule that follows.** A new source, routine, stream or product is added by a catalogue entry
and one plug-in module. If adding one requires editing `core/` or another plug-in, the design is
wrong and the pull request says so.

### 22.2 Package layout

```
src/ama/
  core/         ids, the value model and provenance, schemas, status, editions, config and overlays
  connectors/   one module per protocol: wfs, arcgis, csv_zip, hub_staged, cog, netcdf, timeseries_api, …
  sources/      catalogue loading, mappings, harmonise
  stages/       extract, build, registry, derive, stage, model (the canonical model), views
  checks/       admission, schema, edition, testsets
  policy/       the gate, licences, sensitivity, commercial_use
  publish/      the store port; adapters: local, hub; editions, cards, status
  enrich/
    discover/   the routine registry and routines/
    triage/     acquire, text, split, classify
    streams/    one module per stream
        score/      the funnel
    ai/         cognitive tasks: prompts, schemas, evals (the SDK adapter is services/claude.py)
  modelling/    products: model3d, terrain, hydrology, water, prospecting
  services/     adapters for everything outside: http, hf, cloudflare, claude, search
  jobs/         ingest, enrich, weather, deploy, ops
  site/         pages, payloads, the test report
```

**Dependency direction.** `core` imports nothing of ours. `connectors`, `policy`, `checks`,
`publish` and `services` import `core` only. `sources` and `stages` import those. `enrich` and
`modelling` import `stages`' outputs through the store, never its code. `jobs` compose and are
imported by nothing. No module reaches into another's internals: each package exports its interface
from `__init__` and a test (`tests/test_architecture.py`, an import-graph check) fails on a
forbidden import. An outside service is called only from `services/`: Hugging Face, Cloudflare, the
Claude API, the search provider, and plain HTTP.

`modelling/` is named so, and not `models/`, because `model` already means the canonical data model
(SPEC-MODEL).

### 22.3 Cross-cutting concerns, implemented once

| Concern | Where | Used by |
|---|---|---|
| HTTP client: politeness, retries, timeouts, the access ladder's first step | `services/http.py` | every connector and routine |
| Caching: by hash, by query, by run key | CocoIndex memo; `services/cache.py` for query caches | routines, research, search |
| Budgets and cost metering: per level, run and month; dry-run estimates | `core/budget.py` | every metered call |
| Provenance stamping: value model companions, `analysis_id`, `inputs_id` | `core/values.py`, `core/stamps.py` | every table writer |
| Logging and run records | `core/runlog.py` | every Job |
| Config loading and overlays | `core/config.py` | everything |

### 22.4 Patterns, where they earn their place

| Pattern | Where it is used, and why |
|---|---|
| Ports and adapters | storage (local and Hub behind one port) and every outside service: they are what tests must fake and what may be replaced |
| Registry and plug-in | connectors, routines, streams, products, checks: the things that grow in number |
| Pipeline and stage | the CocoIndex apps: the framework already is this pattern, so nothing is built on top of it |
| Strategy | link match methods, resampling, the search provider: several interchangeable algorithms behind one call |
| Policy object | the gate: one place where licence and sensitivity decide |

| Dependency injection, by constructor | every port a component needs (store, HTTP client, AI client, clock, budget meter) is passed in, and each Job wires them in one composition root (`jobs/<name>.py`): tests pass fakes with no patching. A DI library is adopted only if that wiring becomes a real burden, which five ports do not make it |

Not used, because no benefit could be named: a repository layer over Parquet (DuckDB and the store
port are enough), an event bus, a plug-in loader beyond a dictionary built from the catalogue.

### 22.6 Frameworks

A framework is adopted where it fits a need well and is maintained. One limit: nothing that
duplicates CocoIndex's role or brings a second orchestration model (no second workflow engine, task
queue or scheduler beside CocoIndex and Hugging Face Jobs).

| Framework | For | The benefit named | State |
|---|---|---|---|
| CocoIndex | incremental processing, state, isolation, deletes | one model of all four (D116) | in use |
| DuckDB | set-based joins, linking, checks | SQL over Parquet with no server | in use |
| Pydantic | typed records for catalogue entries, candidates, facts, and the schemas of structured model outputs | validation at the boundary; the AI layer's schemas come from the same types | to adopt, with the first task that needs it (S1.3 or EN1) |
| Typer | the `ops` command line and Job entry points | subcommands and help from type hints, fewer lines than argparse | to adopt in S1.5 if `ops` grows past a few commands; argparse until then |
| The Anthropic SDK and Managed Agents | every model call (11.20) | structured outputs, batches, retries, typed errors, a hosted agent loop | to adopt in EN1 |
| Landlab, LoopStructural, pyflwdir, trimesh, PyVista and the rest of 11.17 | modelling | maintained algorithms we do not write | to adopt per task |

### 22.5 From today's modules, slice by slice

The move is incremental. A module moves in the slice that first rewrites it, and is otherwise left
where it is; no slice is a refactor alone.

| Today | Becomes | Moves in |
|---|---|---|
| `ids.py`, `values.py`, `schema.py`, `config.py`, `scales.py` | `core/` | S1.1, with the layer rename (import paths only) |
| `fetch.py` | `connectors/` (one module per kind) and `services/http.py` | S1.2 for `arcgis`; each other kind in the slice of its first source; deleted at slice 20 |
| `pipeline.py` | `stages/extract.py`, `stages/build.py` | S1.2 |
| `transform.py`, `harmonise.py`, `attributes.py`, `measure.py` | `sources/` | S1.2, unchanged in behaviour |
| `gold.py` | `stages/registry.py`; `stages/derive/` for the rules | S1.4, S1.4c |
| `store.py` | `publish/store.py` (the port) with `publish/local.py`, `publish/hub.py` | S1.3 |
| `publish_slice.py`, `acquire/hub.py` | `publish/hub.py`, `services/hf.py` | S1.3 |
| `licences.py` | `policy/` | S1.3 |
| `checks.py`, `completeness.py` | `checks/` | S1.2 (admission), S1.4 (edition) |
| `sync.py` | `jobs/ingest.py` | S1.5 |
| `acquire/` (catalog, evidence, ladder, manifest, adapters) | `connectors/` (adapters), `publish/` (originals), `services/` (ladder) | slice 5, with NM1 |
| `stage/`, `model/` | `stages/stage/`, `stages/model/` | slices 6 to 8 |
| `imagery/` | `modelling/terrain` and `enrich/streams/imagery`; its `port.py` to `services/` | ES2, IM1 |
| `pages.py`, `sitepages.py`, `sitepayload.py`, `pagehtml.py`, `explore.py` | `site/` | S1.6 (the build reads an edition) |
| `qld_links.py`, `reach.py` | `enrich/discover/routines/`, `jobs/ops.py` | DS1, S1.5 |

Where a brief in DELEGATION.md names an older path (`src/ama/hub/`, `src/ama/quality/`,
`src/ama/derive/`, `src/ama/job.py`, `src/ama/report/`), this layout governs: `publish/`, `checks/`,
`stages/derive/`, `jobs/ingest.py`, `site/`.

## 23. Engineering standards (D147)

The owner: "use professional software architecture / design / coding skills -- not vibe coded, but
avoid any heavy slow unit testing -- keep things moving fast". These apply to every task below
section 15 and are referred to from each brief.

**Code.**

- Typed: Pydantic models at the boundaries (catalogue entries, connector pages, candidates, facts,
  model outputs), type hints throughout; `ruff` and `pyright` clean on the files a task touches.
- Small modules behind the ports of section 22. A connector, routine or stream shares its base and
  repeats nothing from a sibling; a second copy of a block is a reason to move it to the base.
- Explicit errors: no bare `except`, no silent fallback. A fallback is a named branch that is
  logged and shows in the status table.
- Transforms are pure functions of their inputs. Configuration lives in the catalogue's YAML, not
  in code.
- A docstring where the reason is not obvious from the code, and not otherwise.
- **The pull request states its design in a few lines before the code**: which abstraction it adds
  to or implements, what it depends on, what it deliberately leaves out.

**Review.** Every pull request gets a design review against section 22 (boundaries, dependency
direction, the value test) and a `/code-review` at a level stated in the pull request: medium by
default, high for the gate, the publisher, linking and anything that spends money.

**Tests: fast by default.** Three tiers, by pytest marker.

| Marker | What | When it runs | Budget |
|---|---|---|---|
| `fast` (the default run) | contract tests on small fixtures; the fake Hub; golden files for deterministic outputs; the import-graph check; property tests only where they are cheap | on every change, locally | the whole tier under about 30 seconds |
| `slow` | full rebuilds, big data, the real Hub, anything on the network | once per pull request that touches shared code, by its author or the lead, with the result written in the pull request (AGENTS.md) | measured and recorded |
| `live` | probes of upstream services | only in the scheduled Job | within each host's limits |

Few tests of high value are preferred to many small ones: a contract test per abstraction, a golden
file per deterministic output, and the end-to-end run on the Irvinebank fixture. A test that only
restates the implementation is not written, and one found is deleted. The suite's time is measured
and recorded in each pull request that changes it (`pytest --durations=20`).

**Existing tests.** Any test over about 5 seconds is marked `slow` or slimmed. The list comes from
the full run that S1.1 (PP1) makes; that run was not available to this design pass and the suite was
not run for it, so no test is named here. S1.1's pull request carries the durations and the
markings. `tests/test_data_contract.py` is marked `slow` if it is slow, and nothing else about it
changes: its assertions and meaning are untouched (AGENTS.md).

## 24. Facets: one unit for everything that computes from the data (D151)

The owner asked for the architecture and model to be thought through against prior art, namely
Quinten's facets. Read for this section, in `drksci-labs-quinten`: `packages/database/src/schema/facets.ts`,
`packages/database/src/ontology/quintology/facet-types.ts` and `facet-extension.ts`,
`docs/HIERARCHICAL_ONTOLOGY.md` and `packages/ai/EVOLUTIONARY_LOOP.md` [T: read, not run].

### 24.1 What Quinten's facet was, and what AMA re-grew

A Quinten facet was one versioned, declarative unit: an input schema; bindings of those inputs to
each source's columns, with confidence, origin and review status; dependencies on other facets; an
executor (`llm`, `gis`, `api`, `mapping`, `custom`); an output schema writing ontology attributes or
new features; samples and validation rules; estimated and actual cost; and presentation (map layer,
filters, detail panel section, API, views). SPEC.md section 12 cut "the facet system", for a good
reason at the time: the definitions lived in Postgres, the default executor was a model, and the
bindings were generated by an agent and never executed.

Since then AMA has grown the same idea back in eight pieces, each with its own file format and
runner: extraction facets (SPEC-INGEST 7.3, SPEC-MODEL 6.7), derivations (12.5), discovery
routines (11.11), stream processors (11.14), the funnel's stages (11.15), modelling products
(11.16), weather conditions (11.18), and the attribute `facet:` key that drives the explorer's
controls (SPEC-UOD 8). Each declares inputs, a method, outputs with provenance, a version, a cost
and a place on the page. That is one abstraction written eight times.

**Verdict: it holds up, and it is adopted**, with Quinten's failures designed out.

### 24.2 The facet

A **facet** is a YAML file in `catalog/facets/` that declares one capability: what it reads, how it
computes, what it writes, how it is checked, what it may cost, and how its result is shown. A generic
runner compiles each facet into a memoised CocoIndex component (D116). The explorer's control, today
called `facet:`, is renamed **filter**.

| Field | Meaning |
|---|---|
| `id`, `version` | the version is part of the memo key and of every output's stamp |
| `subject` | the kind it runs for (`site`, `working`, `document_part`, `catchment`, `group`), with an optional `when` condition |
| `inputs` | ontology attributes and tables it reads; `bindings` per source where a source needs its own column or pattern, each with a confidence |
| `depends_on` | other facets; together they form a directed acyclic graph that the runner orders and a test checks |
| `executor` | `rule`, `gis`, `library`, `api` or `infer`, tried in that order where several are listed: procedural first (D134) |
| `outputs` | ontology attributes, or new features and relations, with provenance and confidence (D77); never a `source` value |
| `samples` | labelled cases, from the exemplar fixtures; the eval that gates a change (D145) |
| `budget`, `stage` | the cap (D133) and where in the funnel it may run (D136): `always`, `stage1`, `stage2`, `on_target`, `on_request` |
| `presentation` | filter control, map layer, card fields, dossier section, published table |

A facet reads raw or materialised data and writes **materialised** data only (D149). Code for an
executor is one plug-in module named by the facet; the YAML holds no code.

**Kept from Quinten:** the unit; bindings with confidence; samples; estimated and actual cost;
presentation declared with processing; conditional application (`when`, its "specialised facets").
**Not taken:** definitions in a database (files in git, reviewed); a model as the default executor
(`infer` is last); agent-generated bindings that never run (a binding is used by the runner or a
test fails); embeddings on facets; Postgres.

### 24.3 Two worked examples

```yaml
# catalog/facets/workings_from_documents.yaml
id: workings_from_documents
version: 1
subject: document_part
when: stream in [PLANS, WORKINGS, GEOLOGY]
inputs:
  tables: [document_parts, part_text]
  attributes: [site.name, site.alt_names, group.members]
depends_on: [part_text, part_stream]            # triage facets
executor:
  - rule:  {module: enrich.streams.workings.patterns}     # "No. 2 shaft, 180 ft", "adit driven 240 ft"
  - infer: {task: workings_extract, model: from_catalogue, batch: true}   # only parts the rules left unread
outputs:
  features:
    kind: working
    attributes: [working_type, name, depth_m, length_m, bearing_deg, dip_deg, year]
    relation: {site-working: by name and group, document-working: evidence}
  provenance: {rule: derived, infer: inferred}
  confidence: per row
samples: tests/fixtures/irvinebank/expected.yaml#workings    # Governor Norman, Great Southern, Vulcan
budget: {level: R0, usd_per_site: 0.05}
stage: on_target
presentation:
  dossier_section: workings
  map_layer: {kind: working, style: by working_type}
  card_fields: [working_count, deepest_m]
  table: minetl-derived/workings_from_documents
```

```yaml
# catalog/facets/depth_backfill.yaml
id: depth_backfill
version: 1
subject: site
when: depth_m is null
inputs:
  attributes: [working.depth_m, working.working_type, site.max_depth_text, site.mine_type]
  bindings:
    au_qld_minocc: {max_depth_text: {column: mine_comments, confidence: 0.6}}
depends_on: [workings_from_documents]
executor:
  - rule: {derivation: depth_from_deepest_working_v1}      # max of related shafts' depth
  - rule: {derivation: depth_from_text_v1, units: pint}    # "worked to 300 ft" -> 91.4 m
outputs:
  attributes: {depth_m__derived: float, depth_m__inferred: float}
  provenance: derived
  confidence: by rule
samples: tests/fixtures/derivations/depth.yaml
budget: {level: R0, usd_per_site: 0}
stage: always
presentation:
  filter: {attribute: depth_m, control: range, shows: derived by default}
  card_fields: [depth_m]
  fill_rate: true
```

### 24.4 Every existing piece, as a facet

| Today | Becomes | Executor |
|---|---|---|
| Extraction facets (SPEC-INGEST 7.3, SPEC-MODEL 6.7) | facets with `subject` a source row | `rule` |
| Derivations (`derivations.yaml`, 12.5): depth, length, type, era, `has_production`, `has_resource` | one facet each or one per attribute | `rule` |
| Inferred values (EN9) | the `infer` step of the same facet | `infer` |
| Discovery routines (11.11): `gsq_report_search`, `qdex_reference_follow`, `tenement_history`, company reports, web search | facets whose output is `candidates` | `api`, `rule` |
| Triage: publisher text, parts, classification to stream (11.13) | facets on `document` and `document_part` | `library`, `rule`, then `infer` |
| Streams (11.14): workings and plans, geology, production, tenure, history, hazards, environment, imagery, other | one facet or a few per stream; the stream is the facet's `dossier_section` | `rule`, `infer` |
| Funnel stage 1 and stage 2, score, target (11.15) | facets on `site`; the target is an attribute other facets' `stage` reads | `rule`, `gis` |
| Imagery indicators: relief, sky-view, LiDAR windows (11.9) | facets | `gis`, `library` |
| Modelling products L0 to L4, paleo-surface (11.16) | facets with `subject` site or group, outputs as assets | `library` |
| Terrain, hydrology, prospecting (SPEC-ANALYSIS, SPEC-PROSPECTING) | facets | `gis`, `library` |
| Weather conditions (11.18) | facets on `catchment` then `site`; `stage` is the rain threshold | `library`, `rule` |
| Vocabulary proposer (12.4) | a facet on `term` | `rule`, then `infer` |
| Attribute `facet:` key (SPEC-UOD 8) | `presentation.filter` on the facet or attribute; the key is renamed `filter` | n/a |

**Not facets.** Connectors and sources (they write raw), acquisition of originals (it writes raw),
the registry's resolution of identity (one fixed algorithm, not a plug-in), publishing, the gate and
checks. A facet never fetches an original itself; it asks for one through a candidate.

### 24.5 What it simplifies

- D143's ten abstractions become seven: **Connector, Source, Facet, Store, Job, Gate, Check**.
  Stage component, Routine, Stream processor and Modelling product are all Facet.
- One file format, one runner, one registry and one test harness in place of
  `routines.yaml`, `streams.yaml`, `products.yaml`, `derivations.yaml` and the extraction facet
  syntax. Those names survive only as values of a facet's `group`.
- One place for budgets, memo keys, stamps, evals and run records, since the runner applies them.
- The page is generated from `presentation`: a new facet brings its own filter, layer, card field
  and dossier section, and nothing in `site/` is edited.
- The package layout of 22.2 loses a level: `enrich/discover`, `enrich/streams` and `modelling`
  become `facets/<group>/` holding executor modules; `facets/runner.py` is the generic runner.

**What it costs, and the guard.** A single abstraction invites forcing things into it. The test of
D146 applies: something is a facet only if it has declared inputs and outputs in the ontology and
can be memoised per subject. The runner is built in EN1 with two facets, the two above, and the
others are moved to it as their tasks come up; nothing already built is rewritten for its own sake.
The names of 11.10 to 11.18 stay as the description of what the facets do.

### 24.6 Quinten's feature hierarchy beside SPEC-MODEL

Quinten planned a base `Feature` (id, source, name, alternate names, metadata) with typed kinds
inheriting from it (mineral occurrence, mine site, mine shaft, tenement, drill hole, sample point,
geological unit, structural feature), and facets attached universally, by type, or by condition.

SPEC-MODEL covers the same ground differently and more fully: nine kinds (`site`, `working`,
`activity`, `measure`, `party`, `tenure`, `document`, `place`, `term`), a statement table that gives
every kind the same common fields with provenance and validity in place of inheritance, and typed
relations between kinds. Groups are sites of type `MINE_GROUP` with `part_of` relations (D127).
Quinten had no activities, measures, parties, documents or relations with evidence; AMA has.

Still missing, or worth deciding:

| Gap | Position |
|---|---|
| Drill holes, sample points, geological units, structures: cut in SPEC.md 12, now arriving as environmental sources (D142) | they stay harmonised datasets in `minetl-environment`, not model kinds, until a facet needs a relation to one (a drill hole inside a site's model at L3). Then the kind is added with that facet. Decided at EV4 and MD6 |
| A `catchment` subject, used by weather and hydrology | not a kind today; added as a `place` kind (`place_kind: catchment`) by EV2 |
| Facets by condition | covered by `when` |
| A group as a first-class kind | not needed: a site type with relations does it, and a facet takes `subject: group` by that type |
| Attributes declared per kind, as Quinten's typed kinds had | SPEC-MODEL section 4 has them (`entity:` on each attribute); nothing to add |
