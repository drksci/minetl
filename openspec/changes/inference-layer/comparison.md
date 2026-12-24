# Side by side: the conversation, the specs, this design

The owner's words are verbatim, with the time (UTC) of the message, from the session transcripts of 21 to 25 December
2026. "Specs" is `PLAN.md`, `NAMING.md`, `DECISIONS.md` and `openspec/` at `cc87d556`. Verdicts: **kept**, **better** (this
design does more than was discussed, or does it with less), **fixed** (the specs were wrong or silent), **differs** (this
design departs from what was said: the owner decides), **elsewhere** (belongs to another change).

## A. What the owner asked for

| # | Owner, verbatim | Agreed in conversation | In the specs | This design | Verdict |
|---|---|---|---|---|---|
| 1 | "we need to polyfill lazy, missing, derived / inferred data, in a stanadrd way ontop of those" (22 Dec 14:57) | cells with five states, a planner, a ledger, grants | 1a, 12: outlines | One query finds what is wanted and unanswered (3). No cell store, ledger or planner service | better |
| 2 | "gated / 'head' / options spend on a given query ... needs to be measured first and either meet rules to accept / polyfill / deny" (14:57) | plan then run, grants bound to a plan id | "Spending" in `later-shared-work` | `run --dry-run` prints calls, tokens and the most it can cost; a rule's `limit` accepts or refuses (6) | kept |
| 3 | "either provice a completin type token / callback / poll, and or accept a token authorizing the idempotent operation to fill it" (14:57) | the cell key is the token | claim record reserved, NAMING 7 | `ask_key` is that token; its state is readable in `answer`. Requests from readers stay with claims | kept; intake elsewhere |
| 4 | "don't the polyfills kinda have to be baked into our ontolgoy via the nodes they arise from" (15:04) | fallback chain on the field | nothing | A question names the ontology attribute it answers; order is source, derived, inferred, for every attribute (5) | better: one order, not a chain for each field |
| 5 | "if one of them is backfileld hte othjer changes or updates idk" (15:07) | cascade by hashes | input hashes, built | An answer is a facet row; what reads it reruns as for any other | kept |
| 6 | "not sending many single backfills when ranging something" (15:14) | group by producer | nothing | Asks about one document go in one call (4) | kept |
| 7 | "each node ... is strongly typed and exposees its cost" (15:14) | provider manifests with cost models | `cost: paid` on a producer | A question has a typed answer; its price is counted from its own evidence, not declared | better |
| 8 | "still too complicated -- too muuch custom glue" (15:19) | SQL on top, CocoIndex below | the runner | Five nouns, one query, one port. What is ours is listed and needs the owner's agreement (9) | better |
| 9 | "the callee can select what provenance (including empty / sparse / whatever per above) that it would accept" (15:28) | acceptance profiles | `origin`, `confidence` | Every answer carries origin, confidence, evidence and a reason when empty; a reader filters by column. No profile language | kept |
| 10 | "get bungled together into a single inference pass ow ahtever to avoid reprossing something like that, and if added later they're just run as a ojnce off" (15:31) | multi-output producers; a delta for a new field | **broken:** the key covers the whole output schema, so an added field re-buys every old one | Answers are kept by question, not by call. An added question asks only itself (2) | **fixed** |
| 11 | "intermediates along the lines of tokenisation / embedding i.e. wher eit has a document data or arbitrary, and nodes couple to that i.e. an assay" (15:37) | chunk with tokens, embedding, keywords; the node links to chunks | S4 chunks and token counts; embeddings moved to later | Evidence is a chunk or a figure, and every answer points into it. Embeddings only if words miss too much (4) | kept; embeddings **differ**, see C1 |
| 12 | "factor caching keys and lifecycle" (15:38) | one key recipe; model output kept for good | 1b, 16.4 | Two keys with two jobs: what was asked, and how (2). Answers are never collected | **fixed** |
| 13 | "th rules and routing a erally simple and robust but versatily so we can express most use cases" (15:51) | three knobs, a routing algorithm | none | A rule is which questions, a SQL `where`, and a limit (3) | better |
| 14 | "the actual sorue adapter / provider specifies the rules and cost cal or whatever it supports itself" (15:52) | capability manifest | connector traits, built | The answerer port states its models, limits and prices; rules can only narrow them (6) | kept |
| 15 | "deduplcating multiple dependencies trying to lazyt load" (16:01) | one row per key | input hash | Two rules that want one ask make one row; the same text in two reports is asked once (2) | better |
| 16 | "what about idempotency if a backfill fails ... ideally we don't want to have to store that as quues" (16:02) | desired less actual, recomputed | PLAN 1a, for sources | The same, for asks. A call in flight is found again at the provider by its id (6) | kept |
| 17 | "want it to reject invalid configs only one valid live config" (16:03) | one catalogue, validated whole | catalogue load, built | A question, rule or lesson that does not check fails the load, by name (1, 3) | kept |
| 18 | "I thought just running the query would request that?" (16:10) | a read may file a claim that a rule honours | "Reads never materialise" | Unchanged: a read can ask, a rule decides, a run does it. Not in this change | elsewhere |
| 19 | "deep linking / graphing documents based on specified facets i..e the really slow part todaay" (16:12) | anchor first by cheap means, a model for the ambiguous rest | S5, `resolve_mentions` | S5 is unchanged. "Which of these is meant?" is one question over its undecided rows | kept |
| 20 | "batch coupled node / facet inference using cpu based tokenization (again lazy dexoupled from doc retrieval etc)" (16:20) | seven stages, each its own facet | S4 to S6 | Fetch, text, chunk, ask, answer are separate steps joined by stored tables; none waits in memory for another (4) | kept |
| 21 | "couldn't the planner just be a query and tables in cocoindex?" (16:34) | yes, mostly | not carried over | Yes: `wanted` less `answered` is one DuckDB query (3) | better |
| 22 | "base / abstracat classes ... that incoproate tokenisation from docs etc and somehow are affinitive / match / map to them" (17:16) | none designed | `ProducerSpec`, required and optional relations | `Question` is that class: what it reads, what it answers, which attribute it maps to (1) | **fixed** |
| 23 | "ineffecint multipass embedding / token / semnatic parsing and extraction i.e. if we want figures to be tagged and classfied or wahtecer, that gets done / extracted rught away" (17:16) | one pass per artefact | PLAN 9, S6 | Classes come from the parser where it gives them; the rest are questions in the same call (4) | kept |
| 24 | "use common sense practical model routing as a rule (formalise / persist)" (17:23) | cheapest that meets a measured bar | D49, D53, D154 | The cheapest model that passes a question's examples is the one it uses; it steps up once if a check fails (7) | better: measured, not chosen |
| 25 | "learning / lessons / best practices / optimisatin going on with inference calls too (which should be cached too btw) ... for a given task / workfloow key or context they might need that too and maybe inherit using stemming idk i.e. documents > document type or tag" (17:26) | lessons as data on a path, approved by a person | 16.4, **broken:** the lessons hash is in the key, so a lesson misses every old answer | Lessons inherit along the question's path, and are part of how, not what: old answers stay (2, 7) | **fixed** |
| 26 | "I guess idempotency keys too -- ... consumptin cpu io bw memory inference" (18:10) | key before sending | 1b | The key is the call's id at the provider, so a crash is recognised (6). Verified against the batch documentation | kept |
| 27 | "bilio and provenane et standards for all sources / records" (18:00) | PROV mapping | 1b | An answer maps to a PROV activity and a W3C text quote selector (5) | kept |
| 28 | "consider and chalenge self if there is a less-is-more smart way to do it that's simple and robust" (18:36) | | 1b, the peer test | Section 10: what was left out, and why | better |
| 29 | "confirm that automated / inference generated pattern mapping / backfill of missing fields is done too i.e. depth length type etc?" (21 Dec 12:11) | D125 | D125 only; nothing in the rebuild | The first three questions are working depth, length and type (tasks, group 4) | **fixed** |
| 30 | "see what can be autoamted with procedural code to offloat einfernce work, then expand to all other site / source once producing good results / well understood" (21 Dec 12:22) | D134 | principle only | An ask exists only where code left a gap (3); a rule widens after its examples pass (7) | kept |
| 31 | "for testing just run any inference yourself in session / job, before we set the anthropic api key" (21 Dec 13:01) | D161, two adapters | not in the rebuild | Same port, two adapters; answers name the one used (6) | kept |
| 32 | "the procedural versions automated as much as possible and selective ai /infernece enhanced (late)" (21 Dec 16:58) | | layer order | This layer waits for those below it | kept |
| 33 | "optimise / save heavy inference unless needed ... it really needs to b efreeform using inference for any type of user query" (21 Dec 14:11, 14:12, about stope) | stope is design only | none | An agent reads `answer` first and asks through the same port. Not built here | elsewhere |
| 34 | "would it be more effective to just run embeddings on all the documents and feature exraction in one pass then reag them? like quota / cost /effiiency wise?" (22 Dec 10:59) | | S4 | All questions about a document go in one pass; see C1 for embeddings | kept |

## B. What was agreed in conversation and is deliberately smaller here

| Agreed then | Here | Why |
|---|---|---|
| Six fill modes (upfront, inline, latent, batched, on request, never) | one: the next run | There is one runner and no online compute (PLAN 12). A reader's request is a claim, later |
| A ledger with leases, attempts and next try | none | Desired less actual, as fetching does; the provider holds what is in flight |
| Cost models declared by each provider and calibrated | counted | The evidence is stored, so its tokens can be counted before sending |
| Per-field fallback chains, `accept` lists, `extends`, a router | one order for all | No case found where an attribute needs another order |
| Six derivations (observed, mapped, derived, inferred, interpreted, estimated) | the three in force | See C2 |
| GraphQL directives as the catalogue | YAML, as built | The plan had already dropped it |
| Rollout modes for a changed prompt or model | one word on a rule, `refresh` | See design, section 2 |

## C. Where this design departs from the owner's words or a recorded decision. The owner decides

| # | Said | Proposed | Reason |
|---|---|---|---|
| C1 | Tokenise and embed first, to couple facets to documents (15:37, 16:20, 17:07) | Tokenise now. Embed only if a measured search by words misses too much | Embeddings were to save model cost by picking passages. The 32,894 chunks stored on 25 December hold 11.8 million tokens by the chunker's count. At the batch price of the cheapest model that is about one US dollar to read them all once (estimate; the model's own count will differ). Embeddings for search by meaning are a separate wish, and stay in `later-shared-work` |
| C2 | Readers choose by six kinds of provenance (15:23, 15:28) | Three (`source`, `derived`, `inferred`) plus the question's name and confidence | An "estimate" is an inferred answer to a question that asks for an estimate. A column that repeats it can disagree with it |
| C3 | Exact token counts by a local tokeniser (assistant, 15:37, 16:20) | An estimate offline, the provider's free counting call before sending | Wrong when said: the provider documents an endpoint, not a local tokeniser, and calls its count an estimate |
| C4 | CocoIndex memoises every model call (D145) | CocoIndex runs every step around the call. The published `answer` table, not engine state, decides whether to pay | Engine state is a cache that may be deleted (ADR 0002). Losing it must not cost money |
| C5 | A person approves each lesson (22 Dec, recorded in 16.4) | Kept: a person approves, after the examples pass | Nothing automatic can spend or change answers. If the owner wants it automatic, one line changes |
