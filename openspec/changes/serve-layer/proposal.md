# Proposal

**Status: proposed, not approved to build.** A design and its documents. No service code is written, nothing is
deployed and no account is changed until the owner has read `docs/guide/api/read.md`, `docs/guide/api/write.md` and `docs/guide/cache.md` and answered the questions of
[design.md](design.md) section 15.

## Why

minetl has two layers, Source and Unify, and both end as files. A reader with DuckDB needs nothing more. An
application that shows one site or one screen of a map does: a small answer, soon, from a cached address. Today the
frozen pipeline's Worker does a part of that for the old datasets (PARITY O46, O47), and no change says what does it
for the new ones (PARITY row 22: "needs a new change").

The owner described this layer on 21 and 22 December 2026: plain HTTP services that any application uses (D167);
GraphQL's interfaces and modifiers as the contract and the transport; a caller that chooses what provenance it
accepts and can ask what there is; fills that a rule allows upfront, later or on request; all of it cached through
Cloudflare on the free tier; "everything in structured, useful, standardised form". [design.md](design.md) section 15
sets every one of those asks beside what this design does.

## What Changes

- **A third layer, Serve.** The run writes small JSON files (shards) beside the unified tables, in the same commit.
  A small service finds one thing by its id or the things in a box by reading one or a few of them, and never opens
  Parquet.
- **Two faces, one vocabulary.** REST in the shape of OGC API Features, described by OpenAPI; and a GraphQL schema
  with named operations. Both, and the JSON Schema, are generated from the unify layer's vocabulary.
- **The caller says what it accepts** (`origin`, `confidence`). A value that is not there says why (`missing`), and
  a value the caller's filter left out says so (`excluded`).
- **Every answer** names its commit, credits each publisher with its licence, and carries the safety notice.
- **Running the query is the request.** A budget in the query has gaps filled, and `@defer` and `@stream` say how the caller waits.
- **Without a budget a read answers at once and does no work.** Where a rule allows it, a read of a missing value leaves a claim that
  the next run takes. The same claim twice is one row.
- **The budget first, and work with a budget needs a grant.** A dry run says how complete an answer is and the budget that the
  rest takes, as one number. A budget above 0 is used only for an application with a signed grant: which rules, how much, until when.
- **One proposed ADR** ([adr-proposed.md](adr-proposed.md)) says what is kept of the running data service and of
  D159, D167, D168 and D171, and where GraphQL sits beside "the files are the API".
- **Cached by commit**, with no store of our own: a lost service loses nothing.
- **Portable:** one application on the Fetch API, tested by contract vectors, run from a folder on a laptop.

**Out of scope:** any deploy or cutover; money; pages and applications; MCP (D167); arbitrary GraphQL; search,
tiles and online claims beyond their design (later milestones); the frozen pipeline.

## Milestones

Each stands on its own and can be the last one built. Nothing starts before approval.

| | Shows | Proved by | Time target | Implementer | Reviewer |
|---|---|---|---|---|---|
| 0 | **Paper and measures.** The size of a site's line and of a shard on the real tables; the CPU of one answer and of the GraphQL schema under `workerd`; LinkML's generators on the vocabulary; DuckDB's partitioned JSON; the Hub calls | figures in design section 16, each claim moved to verified or the design changed | 1 day | Sonnet | Opus |
| 1 | **The files.** `serve_step` writes shards, parts and the generated contracts into the run's commit, from a small repository kept in the repository | `pytest tests/minetl/rebuild/serve -q`; a second run writes nothing | 3 days | Sonnet | Opus |
| 2 | **The service, locally.** Items by id and by box, the filter, credit, the notice, caching headers, failure of the repository | the contract vectors, with no network; the OGC test suite | 3 days | Sonnet | Opus |
| 3 | **Named GraphQL operations**, if milestone 0 measured them inside the limit | the vectors of the operations; an operation not on the list is refused | 2 days | Sonnet | Opus |
| 4 | **Live, on the free plan** (the owner's yes) | measured CPU and cache hits in `docs/COSTS.md`; one live check | 1 day | Opus | Opus |
| 5 | **Claims online** (the owner's yes: D1) | a read of a missing cell that a rule covers leaves one row, once; a rule fills it inside its limit; an anonymous claim starts no paid work; no read waits | 2 days | Sonnet | Opus |
| 6 | Named, each a change of its own when wanted: tiles, search, a mirror | | | | |

**Success criteria** (each a command with a time limit):

- `pytest tests/minetl/rebuild/serve -q` passes in under 30 seconds with no network.
- `python -m minetl.runner serve --repository file://<fixture>` prints the shards written; a second run prints `0 shards written` in under 10 seconds.
- `npm test` in `serve/` passes every vector in under 30 seconds with no network.
- `MINETL_PUBLIC_STORE=file://<fixture> npm run local`, then one `GET` of Oak Hill, answers in under a second with its credit and the notice.
- Every answer in the vectors has `commit`, `attribution` and `notice`; none has a word of access.
- `openspec validate --all --strict` passes.

## Capabilities

### New Capabilities

- `serve`: the files the run makes for the service, its two faces, the caller's filter, claims, caching, limits,
  credit, safety and portability.

### Modified Capabilities

None.

## Impact

- **Files this change may touch when built:** `src/minetl/serve/**` (new), `src/minetl/contracts/**`,
  `src/minetl/runner/**` (one step), `serve/**` (new: the TypeScript service), `contracts/vectors/serve/**`,
  `catalog/operations/**`, `catalog/requests.yaml`, `tests/minetl/rebuild/serve/**`, `docs/guide/**`,
  `docs/minetl/rebuild/{PARITY,NAMING,OPERATING}.md`, `docs/minetl/rebuild/adr/**`, `docs/COSTS.md`. At the cutover,
  by the owner's word: `apps/minetl/src/data/**` is deleted. **Now, as a proposal:** this folder,
  `docs/guide/{api,caching,README,roadmap,glossary}.md`, `site/scripts/{pages,figures}.mjs`.
- **Owner decisions touched:** D159 (kept: the files are the API, and the service is the case it foresaw); D168
  (kept: one route module an endpoint); D171 (kept: credit, and the dataset of what rests on ODbL); ADR 0007 (kept:
  a claim is taken by the next run); D167 (kept); D157 (kept: the Worker never opens Parquet, and stays on the free plan);
  D174 (kept: no editions, no pointer store, files rebuilt and replaced); D176, D177 (kept, in every answer); D79
  (`docs/COSTS.md` is updated at milestone 4); the direction of 22 December on GraphQL (kept in the form then
  agreed; two questions put to the owner); DELIVERY.md (the frozen service: replaced at the cutover, not changed).
- **The unify layer** is asked for five things (design section 17), in a change of its own.
- **Questions for the owner:** ten, in design section 15. Two are money or a deploy; nothing of either happens
  before the answer.
