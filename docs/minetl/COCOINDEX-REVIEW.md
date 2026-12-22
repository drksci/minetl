# minetl against CocoIndex v1: a review

**Status:** review, 2026-12-22, against `origin/main` at `bbdf2a4` and CocoIndex 1.4.0 (the version in `uv.lock`, and
the newest on PyPI on this date). It changes no code and decides nothing: section 8 lists what needs a decision.
Marks, as in ARCHITECTURE.md: [T] read in the code or run on the date above, [R] read in CocoIndex's documentation,
[U] not verified.

The owner's question: "what happened to using CocoIndex as our core, did we fully review the docs? It targets exactly
these use cases."

## 1. The answer

1. **CocoIndex is the engine, at table granularity only.** Extraction (one component a source), harmonise (one
   component for the whole set) and the facet runner (one component a facet) are memoised CocoIndex components, as
   D116 and ARCHITECTURE section 4 say [T]. Each is one `mount` of one function that declares whole Parquet files.
2. **Nothing below a table is on CocoIndex.** No source file calls `mount_each`, `use_mount`, `coco.map`, a nested
   memoised function, `deps`, `LogicDep`, batching, `RateLimiter`, `component_selector`, `preview`, `coco.timeout`, an
   exception handler or anything in `cocoindex.ops` [T: `git grep` over `src/`, zero files each]. The per-document,
   per-page, per-work-item and per-request caching in the dossier path is written by hand.
3. **The cause is one design choice, not neglect.** The facet runner opens one CocoIndex app and one state database
   per facet **and per scope**, and a scope's id is a hash of its set of sites (`facets/runner.py`, `Scope.scope_id`,
   `state/facets/<scope_id>/<group>/<id>`) [T]. Two requests over different site sets therefore share no memo. Four
   hand-written mechanisms exist to get back what that partition gives away: `outputs.accumulate`,
   `outputs.incremental` (`facets/spec.py`), the answer cache `ai/answers.jsonl` (`services/claude.py`), and the
   per-request result tables with manifests that `publish/results.py::materialise` merges by newest row a site.
   The manifest and table mismatch that blocked editions today is in the fourth.
4. **The documentation was not reviewed in full.** PIPELINE.md cites three features as read (custom memo state,
   per-component error isolation, `component_selector`) and `tests/minetl/test_cocoindex_assumptions.py` holds five
   behaviour tests, all at component level. No document in the repository mentions function-level memoisation and the placement rule, `LogicDep`,
   batching, the GPU runner, built-in embedding, entity resolution or custom target connectors. D151 lists
   "embeddings" under "not taken".
5. **The owner is right about fit.** A per-page index, versioned extractors re-run on candidates only, and local
   embeddings are the documented core use of CocoIndex v1 (sections 2 and 5). The page graph is half covered:
   its edges are ordinary derived rows; CocoIndex has nothing for nearest-neighbour edges and its graph targets
   need a server. HF publishing, editions, holds for model work and the request record are not covered (section 6).

## 2. What CocoIndex v1 provides

Read in full on 2026-12-22 from `https://cocoindex.io/docs/llms-full.txt` (every Python SDK page: Getting Started,
Programming Guide, Common Resources, the connector overview, Built-in Operations, Advanced Topics, CLI, FAQ; the
connector pages were read for what each stores, not line by line; v0 flow-builder material ignored). Every API named
below exists in the installed 1.4.0 package [T: `grep` of `site-packages/cocoindex`].

| Primitive | What it gives | Page |
|---|---|---|
| App, `app.update()` | catch-up run: only what changed re-executes; `full_reprocess`, `preview` (target actions, nothing applied), `component_selector` (run some component paths, leave the rest untouched and not deleted) | [app](https://cocoindex.io/docs/programming_guide/app/) |
| Processing component, `mount`, `use_mount`, `mount_each`, `coco.map` | one unit per source item at a stable path; its target states sync when it finishes, alone; a failure of one does not touch its siblings; an item that disappears has its outputs deleted | [processing_component](https://cocoindex.io/docs/programming_guide/processing_component/) |
| Target state | declared output (a file, a row); CocoIndex creates, updates and deletes to match; writes happen only after processing succeeds; no rollback, convergent roll-forward | [target_state](https://cocoindex.io/docs/programming_guide/target_state/) |
| `@coco.fn(memo=True)` | result cached on logic, arguments and read context; logic fingerprints propagate up the runtime call chain; an exception writes no entry | [function](https://cocoindex.io/docs/programming_guide/function/) |
| `version`, `deps`, `logic_tracking`, `LogicDep` / `use_logic_dep` | explicit invalidation: an integer per function; module values such as a prompt or model id; **a dependency decided per call**, so a new version of one parser re-runs only the items that used it | [function, change detection scope](https://cocoindex.io/docs/programming_guide/function/#controlling-change-detection-scope) |
| Placement rule and cost | memoise a boundary only if its key can hit while every enclosing boundary misses; an entry stores the return value, so "declare large values as target states; don't return them" | [when to memoize](https://cocoindex.io/docs/programming_guide/function/#when-to-memoize) |
| Memoisation keys and states | `__coco_memo_key__` (identity), `__coco_memo_state__` (freshness: mtime then hash, an ETag, async), `memo_key=` per function, stable type ids, `NotMemoKeyable` | [memoization_keys](https://cocoindex.io/docs/advanced_topics/memoization_keys/) |
| Batching, `runner=coco.GPU` | concurrent single calls grouped into batches (`max_batch_size`, `max_in_flight`, `RetryWithSmallerBatch`); a GPU pool | [function, execution](https://cocoindex.io/docs/programming_guide/function/#batching) |
| Concurrency, rate limiting, timeouts | `max_inflight_components` (default 1024); a token-bucket `RateLimiter` shared by context key; cooperative `coco.timeout()` | [concurrency_control](https://cocoindex.io/docs/advanced_topics/concurrency_control/), [rate_limiting](https://cocoindex.io/docs/common_resources/rate_limiting/), [timeouts](https://cocoindex.io/docs/advanced_topics/timeouts/) |
| Context | typed shared resources; `detect_change=True` makes a model or config part of every memo that read it | [context](https://cocoindex.io/docs/programming_guide/context/) |
| Errors, progress | failure isolation, exception handlers, crash recovery from all possible previous states; `UpdateHandle.stats()` with error counts | [exception_handlers](https://cocoindex.io/docs/advanced_topics/exception_handlers/), [progress_monitoring](https://cocoindex.io/docs/advanced_topics/progress_monitoring/) |
| Internal storage | one LMDB database a `db_path`, one process at a time; the memo cache is usually its bulk; readable with `cocoindex show` and `cocoindex.inspect` | [internal_storage](https://cocoindex.io/docs/advanced_topics/internal_storage/) |
| Live mode, live components, `auto_refresh`, `LiveMap` | a long-running process that reacts to a watcher or a feed, or re-runs on an interval | [live_mode](https://cocoindex.io/docs/programming_guide/live_mode/), [live_component](https://cocoindex.io/docs/advanced_topics/live_component/) |
| Custom target connector | `TargetHandler.reconcile` (pure), a tracking record, an action sink; containers with children | [custom_target_connector](https://cocoindex.io/docs/advanced_topics/custom_target_connector/) |
| Connectors | sources: local files, S3, Azure Blob, OCI, Google Drive, Discord, Postgres, Kafka, Iggy. Targets: Postgres, Doris, SQLite, Snowflake, BigQuery; LanceDB, Qdrant, Turbopuffer, Valkey, zvec; Neo4j, FalkorDB, SurrealDB; local files. **No Parquet, DuckDB, Iceberg or Hugging Face target or source** [T: no such word in the SDK pages] | [connectors](https://cocoindex.io/docs/connectors/) |
| `ops.sentence_transformers` | local embeddings, no key; `embed()` is batched and memoised per distinct text | [sentence_transformers](https://cocoindex.io/docs/ops/sentence_transformers/) |
| `ops.litellm` | hosted embeddings and transcription with one retry and timeout loop. Embedding and speech only: it is not a chat or structured-output client | [litellm](https://cocoindex.io/docs/ops/litellm/) |
| `ops.entity_resolution` | a set of names to a canonical map: FAISS neighbours, then a pair resolver (an LLM through LiteLLM, or any async callable); `is_existing_canonical` with `PINNED` keeps known names fixed; decisions memoised | [entity_resolution](https://cocoindex.io/docs/ops/entity_resolution/) |
| `ops.text` | `RecursiveSplitter` and `SeparatorSplitter` returning chunks with positions | [text](https://cocoindex.io/docs/ops/text/) |
| Stable ids | `generate_id`, `IdGenerator`: the same input gives the same id across runs | [id_generation](https://cocoindex.io/docs/common_resources/id_generation/) |

## 3. How minetl uses it today [T]

| Where | Components | Memo | Declares |
|---|---|---|---|
| `sources/extract.py` | `/extract/<source_id>`, one app and state database a source | key: the catalogue entry; state: the freshness probe (`__coco_memo_state__`) | the source's Parquet files in `source/` |
| `connectors/access.py` | `/table/<slug>` a table of one Access file | `sha256`, table, `VERSION` as arguments | one Parquet file a table |
| `jobs/harmonise.py` | `/harmonise`, one component for everything | `version=HARMONISE_VERSION`, input digests | every harmonised and registry file, together |
| `facets/runner.py` | `/facet/<group>/<id>`, **one app and state database a facet and a scope** | key: facet, version, spec hash, scope id, model; state: `inputs_id`, a hash of every input file | one Parquet file a facet |

Three things follow from the last row.

- The dependency order between facets is a Python loop over apps; a facet learns that an upstream facet changed by
  hashing its output file, not from CocoIndex. That works and is tested.
- A facet's executor (`rule:page_text`, `infer:work_item`, every dossier facet) is one opaque function to CocoIndex.
  One page that fails to read fails the facet; one new document re-runs the executor over the whole binding and the
  executor skips what it has by its own bookkeeping.
- The runner passes `builder._context_provider`, a private attribute, to each `Environment` (four files). The
  documented route for several apps sharing resources is one environment
  ([multiple_environments](https://cocoindex.io/docs/advanced_topics/multiple_environments/)).

## 4. Each mechanism against the primitive that covers it

The benefit column is the D146 test: what would be measured, and it is a claim to check, not a result.

| minetl mechanism | Where | CocoIndex primitive | Verdict | Benefit to measure |
|---|---|---|---|---|
| Extraction a source, with a probe | `sources/extract.py` | memoised component, memo state | **already on CocoIndex** | none to add |
| Harmonise as one unit that checks before it declares | `jobs/harmonise.py` | one coarse memoised component | **already on CocoIndex**; keep coarse, because the checks must pass for the set | none |
| Facet runner (statewide facets) | `facets/runner.py` | component a facet | **already on CocoIndex**; keep for table-shaped facets (a `gis` join over all sites has no per-item unit) | none |
| Facet runner, per-item facets (pages, documents, work items) | the same, with `accumulate` and `incremental` | `mount_each` over the items, inner `@coco.fn(memo=True)` | **should move**, starting with the page index (section 5) | lines deleted (`_prior`, `_accumulated`, the two `Outputs` flags and each executor's skip logic); failures counted per document, not per facet; rows of a withdrawn file deleted without code (an accumulating table never deletes today) |
| `page_text` and OCR caching by file SHA-256 | `facets/dossier/page_text.py`, `outputs.accumulate` | component at `/read/<sha256>`, `version` = reader version | **should move**; first step | it already never reads a file twice, so OCR time does not change; the gain is one small file written a new document instead of the whole table rewritten, and isolation |
| Answer cache by input hash | `services/claude.py::_AnswerCache`, `ai/answers.jsonl`, key (`custom_id`, adapter, model). (`requests/answers.py` is not this: it is the data service's HTTP answers.) | `@coco.fn(memo=True, deps={prompt, model})` | **keep bespoke** | none: the cache is also where an answer that arrives later, from a session or a batch, enters. A memoised function has no way to accept a result it did not compute (6.1) |
| Work items and `custom_id` | `facets/dossier/work_item.py`, `jobs/dossier.py` (`items`, `answer`) | none | **keep bespoke** | none |
| Holds: `FacetPendingError`, request state `held`, `HeldError` for a spent budget | `facets/runner_errors.py`, `requests/engine.py`, `core/errors.py` | none; a raising function writes no entry and the next update runs it again | **keep bespoke**; the retry-on-next-update half is already CocoIndex's | none |
| Request engine: idempotent submit, estimate, budget, states, callbacks, sub-requests, the public record | `requests/engine.py`, `model.py`, `store.py`, `index.py` | partly: `component_selector` (run these items), `preview` (what would be written) | **keep bespoke** as the record of what was asked and paid; it is an API and a ledger, not incremental processing | none |
| Request scope as a partition of state and outputs | `Scope.scope_id`, `derived/scopes/<scope_id>/` | one app, items at stable paths, a request = `component_selector` over its sites' paths | **should move**, after the page index proves the pattern (step 4) | cache hits across requests with overlapping sites, measured as executor calls on a second request that shares a site |
| Results tables and manifests, merged by newest row a site | `publish/results.py`, `jobs/dossier.py::missing_manifests`, `results/manifests/<table>/<request>.json` | target-state ownership: a site's rows belong to that site's component, whoever asked | **should move**, with the row above | the manifest is deleted, so a manifest that disagrees with its table cannot exist; `materialise` and `missing_manifests` go |
| Fetch index and its merge | `requests/handlers/dossier_build.py::_indexed`, `_merge_index` | component a fetched file, declared rows | **should move**, with the page index | the same deletion; a file the triage drops leaves by ownership, not by `_merge_index` |
| Model call pacing, HTTP retry, host lock | `services/http.py`, `services/claude.py` | `RateLimiter`; no HTTP retry helper | **keep bespoke** (PIPELINE 3.3 already says so) | none |
| Edition scheduler and triggers `a`, `b`, `c` | `jobs/edition_schedule.py`, launchd | live mode, `auto_refresh` | **keep bespoke**; catch-up `update()` under launchd is the documented batch mode, and the triggers are git and Hub commits that no CocoIndex source watches | none |
| Publish, edition manifest, gate, lease | `publish/`, `policy/` | none (section 6) | **keep bespoke**, as D116 already says | none |
| Run records and statuses | `FacetRunRecord`, `services.statuses` | `UpdateHandle.stats()`, exception handlers | **keep**, but read failures from an exception handler when components become per-item | small |

## 5. The page index, the page graph and versioned extractors as components

One app, `minetl_pages`, one state database, in the ops bucket beside the others. Its source is the set of fetched
originals, keyed by SHA-256, which is already how they are addressed. All outputs are Parquet files declared through
`localfs` in the working root, exactly as today; the publish step sends them to the Hub and DuckDB reads them. No
new store.

```
(root)
├── read/<sha256>                 reader component: text layer, else OCR; layout measures
├── index/<sha256>                embeddings and cheap labels of that file's pages
├── extract/<extractor>/<sha256>  one extractor over that file's candidate pages
└── graph/<kind>                  coarse components: one table of edges a kind
```

A sketch, not run; names are placeholders and the executor functions are today's.

```python
EMBEDDER = coco.ContextKey[SentenceTransformerEmbedder]("minetl_page_embedder", detect_change=True)
EXTRACTOR = {x.id: coco.LogicDep(("extractor", x.id, x.version)) for x in load_extractors()}  # at import

@coco.fn(memo=True, version=READER_VERSION)          # mounted: /read/<sha256>
async def read_file(original: Original, out: localfs.DirTarget) -> None:
    rows = await read_pages(original)                 # today's text_layer / ocr_engine / measures
    out.declare_file(filename=f"{original.sha256}.parquet", content=parquet_bytes(rows), create_parent_dirs=True)

@coco.fn(memo=True, version=INDEX_VERSION)           # mounted: /index/<sha256>
async def index_file(pages: PageFile, out: localfs.DirTarget) -> None:
    embedder = coco.use_context(EMBEDDER)
    vectors = await asyncio.gather(*(embedder.embed(p.text) for p in pages.rows()))  # memoised by the op
    out.declare_file(...)                              # page_id, labels by rule, vector

@coco.fn(memo=True, logic_tracking="self", version=1)  # mounted: /extract/<extractor>/<sha256>
async def extract_file(pages: PageFile, extractor_id: str, out: localfs.DirTarget) -> None:
    coco.use_logic_dep(EXTRACTOR[extractor_id])        # a new version re-runs this extractor's files only
    rows = [r for p in candidates(pages, extractor_id) for r in await extract_page(p, extractor_id)]
    out.declare_file(...)
```

### 5.1 Page index

- **Reader** (`/read/<sha256>`): today's `rule:page_text` body, one file at a time. The component path is the content
  hash, so by the placement rule a per-page memo inside it could only hit when the reader's version changes, which is
  when every page should be read again anyway. So: no inner memo; a failed file is retried whole. Add a per-page memo
  only if retries of long reports are measured to hurt.
- **Layout and tables**: Docling runs here as a second reader for the pages a rule marks as tabular, in the same
  component or as `/layout/<sha256>`. CocoIndex's own quickstart is Docling inside a memoised per-file component
  ([quickstart](https://cocoindex.io/docs/getting_started/quickstart/)). Docling is a new, heavy dependency: D146.
- **Embeddings**: `SentenceTransformerEmbedder`, local, no key, no metered cost. Its `embed()` is memoised and cannot
  be switched off at the call site (upstream issue 2275, named in the LiteLLM page). Under a path keyed by content
  hash that memo is redundant except when `INDEX_VERSION` moves, which is the case that matters here: adding a label
  re-runs `index_file` and every vector is a hit. Its cost is one vector a distinct page text in LMDB: 384 float32 is
  1,536 bytes, about 154 MB for 100,000 pages. The page count of the corpus is not known to this review [U].
- **Cheap labels**: rules over the text and the image measures (`figure`, `table`, `assay-like`, `plan`), plain
  `@coco.fn` helpers so their logic is tracked.
- **Concurrency**: `AppConfig(max_inflight_components=N)`; OCR and embedding share a machine, so N is small on the
  iMac. `runner=coco.GPU` only if a GPU reader is adopted.
- **Published shape**: one small Parquet a file in the working root is right for CocoIndex and wrong for the Hub
  (tens of thousands of small files). The publish step compacts them into shards by hash prefix
  (`pages/<2 hex>.parquet`, 256 files); only shards whose members changed get new bytes. That is a pure function in
  `publish/`, outside CocoIndex, like the rest of publishing.

### 5.2 Page graph

Edges are derived rows in Parquet: `page_edges(src, dst, kind, weight, basis, version)`, one table a kind.

| Edge kind | Built as | CocoIndex's part |
|---|---|---|
| Structural: same report, adjacent pages, figure to text | rows declared by `index_file`, per file | per-item component; nothing global |
| Spatial: document footprint to sites | a `gis` facet over footprints and `registry/sites`, as today | a coarse component a table (the existing runner) |
| Entity: mine, shaft and lease mentions to registry site ids | mentions extracted per page (an extractor, 5.3); resolution as a join to the registry's names and aliases inside the document's footprint | per-file extraction; resolution coarse |
| Semantic: embedding nearest neighbours | one coarse component over all vectors (FAISS or DuckDB `array_cosine_similarity`), rebuilt when the set of vector files changes | memo on the input files' hashes only; CocoIndex has no neighbour-graph primitive |

**Entity resolution, honestly.** `resolve_entities` deduplicates a set of name strings into canonical names. minetl's
problem is different in two ways: the target is a known registry, not an open set, and one name is many sites
("Lady Jane" in several fields), so a string cannot be the key. It fits one sub-problem: clustering spelling
variants of a mention within one field, with registry names `PINNED` and a rule-based `PairResolver` (no model;
`LlmPairResolver` goes through LiteLLM, outside the AI port of D145, and is not to be used). The assignment of a
cluster to a site id stays a rule join, because identity is one rule set (PLATFORM section 2, "fixed"). Adopt it only
if, on the Irvinebank fixture, it links mentions the rule join misses; it needs the `entity_resolution` extra
(FAISS), a new dependency.

**No vector or graph target earns its place yet.** Neo4j, FalkorDB, SurrealDB, Qdrant, Turbopuffer, Valkey and
Postgres need a running service, which ARCHITECTURE 11.1 rules out for the data layer. LanceDB and zvec are embedded,
but they add a second on-disk format beside Parquet for one query (nearest pages) that a precomputed edge table
already answers, and the Worker reads JSON only. Revisit LanceDB if a consumer needs free-text semantic search at
request time; that would be a data-service endpoint and a decision.

### 5.3 Versioned extractors (assays first)

- An extractor is a catalogue file (id, version, the candidate rule, the executor), like a facet. `LogicDep` values
  are built from the catalogue at import, one an extractor, and `use_logic_dep` records the one a call used: this is
  the documented per-call dependency, whose own example is a parser version per language. Raising the assays
  extractor's version re-runs `/extract/assays/*` and nothing else.
- **Candidates only**: `candidates()` is a rule over the page index's labels. A file with no candidate page declares
  an empty result and costs one label read.
- **Procedural first**: Docling's table structure, then rules for sample type (chip, core, grab, costean), units and
  element columns. The model is asked only to map headers and context that the rules could not, through the AI port
  as a work item. While that answer is missing the component raises, writes nothing and keeps its previous rows;
  the next update, after the answer is in `ai/answers.jsonl`, completes it. That is today's hold, one file at a time
  instead of one facet at a time.
- Open pull request 164 ("assays stream, phase 1") builds `site_assays` on the current runner. This review does not
  ask for it to change; step 3 below moves it once the pattern is proven.

## 6. What CocoIndex does not cover, and what moving costs

1. **Model work answered later.** A memoised function either returns or raises; there is no suspended state and no
   way to hand it a result. The session adapter (D161) and the Message Batches API both answer out of band. So the
   request and response files, `custom_id`, `conform`, the answer cache, `minetl dossier items / answer` and the
   request's `held` state stay as they are. CocoIndex contributes only "raise now, run again next update".
   `DataDep` / `use_data_dep` could make a component re-run exactly when its answer arrives, but it is marked
   experimental and outside the compatibility promise; not to be used.
2. **Hugging Face.** No source or target. Commit-if-parent, tags, the lease, the code bundle and the ops bucket stay
   in `services/hf.py` and `publish/`. A custom target connector writing to the Hub per component is possible and
   wrong: it would commit a component at a time, and an edition is one commit set whose pointer moves last.
3. **Edition semantics.** Target states sync per component, with no transaction across components or targets (FAQ).
   An edition is all-or-nothing behind a gate and checks. CocoIndex therefore stops at the working root, and
   everything from checks to pointer is minetl's. This is the existing boundary; nothing in the docs moves it.
4. **Budgets, estimates, the usage ledger, licences and the gate.** Not concepts in CocoIndex. `preview` lists target
   actions, not cost.
5. **State is one LMDB database, one process a path.** Moving requests onto a shared app (step 4) means a request and
   the edition Job cannot write the same state at once: requests would queue behind the lease, or run on a copy and
   push results as now. Test 4 of the assumptions file shows a copied database still hits; concurrent writers are not
   possible. This is the real cost of deleting the manifests, and it needs measuring before step 4 is taken.
6. **State size.** The memo cache stores return values. Follow "declare, don't return": every component above returns
   `None`. Vectors are the one large memo (5.1). The ops bucket restore grows by that much.
7. **Nearest neighbours and graph queries.** Not provided except through a served database.
8. **Code-change sensitivity.** With the default `logic_tracking="full"`, editing any `@coco.fn` in a call chain
   re-runs its callers. For OCR and model-backed steps that is expensive by accident, so those functions take
   an explicit `version` (as `run_facet` and `extract_source` already do) and `logic_tracking="self"`.
9. **Two documented cautions that bite here.** A `LogicDep` must be constructed at import, never on first use;
   adopting tracking on a function that already has memo entries does not re-store them, so adoption ships with a
   version bump.

## 7. Migration order

Nothing below touches extraction, harmonise, the statewide facets, the request engine or publishing until its step,
and steps 1 to 3 add tables without replacing any. Each step is one pull request with the fast tests.

| Step | What | Disturbs | Done when |
|---|---|---|---|
| 0 | Extend `tests/minetl/test_cocoindex_assumptions.py` with three behaviours on toy data: `mount_each` deletes a removed item's file and leaves the rest; an inner memoised function hits when its component re-runs after a `version` bump; a `LogicDep` change re-runs only the calls that used it. No source change | nothing | three tests pass, or an `xfail` records what CocoIndex did |
| 1 | App `minetl_pages`, components `/read/<sha256>` and `/index/<sha256>` without embeddings, writing a **new** table beside `dossier/page_text`, over the files already fetched. The dossier keeps reading the old table | nothing | the new table equals the old one row for row for the same files; a second run executes zero components |
| 2 | Embeddings (needs section 8, item 1) and the structural and semantic edge tables | nothing published until the tables are listed in `publish.yaml` | LMDB size and run time recorded in COSTS.md |
| 3 | Extractors as `/extract/<extractor>/<sha256>` with `LogicDep`; assays first, taking over from the facet of pull request 164 | the assays table's producer | bumping one extractor's version re-runs only its components (the step 0 test, on real files) |
| 4 | `dossier/page_text` readers switch to the new table; `outputs.accumulate` and `_accumulated` are deleted (invariant 8: no second form) | the dossier's `scan` stage | the dossier end-to-end test passes unchanged |
| 5 | Decide, on step 1 to 4's numbers, whether per-site dossier facets move to one app with `component_selector` a request, deleting scopes, `results/manifests/` and `materialise` | the request path and the next edition's inputs | a written decision; not started here |

The smallest first step is step 0: one test file, no dependency, no behaviour change.

## 8. For the lead and the owner

1. **D151 lists embeddings as not taken.** The page index needs them. This review does not assume the answer; a
   decision amends D151 or the index ships without the semantic edges.
2. **New dependencies**, each under D146: `sentence-transformers` (and a model, downloaded once), Docling, and FAISS
   only if entity resolution passes its test. None is metered; COSTS.md gets a row for the model download and the
   state size.
3. **The private `_context_provider`** in four files should become one shared environment; small, separate.
4. **The brief's "answers.py" is the HTTP answer module**; the answer cache is in `services/claude.py`. The table in
   section 4 uses the real locations.
5. **Not verified here:** the corpus's page count; LMDB size with vectors; run time of `SentenceTransformerEmbedder`
   on the iMac; whether Docling's table structure is good enough on scanned Queensland reports; every sketch in
   section 5 (none was run).
