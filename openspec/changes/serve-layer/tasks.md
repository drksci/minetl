# Tasks

**Proposed, not approved to build.** No task starts before the owner approves the change. Each group can be built,
shown and stopped on its own. Each task names its check.

## 0. Paper and measures

- [ ] 0.1 The owner has read `docs/guide/serve.md` and answered the questions of design section 15. Check: recorded in proposal.md.
- [ ] 0.2 Print one site's line and one shard from the real tables, at three widths. Check: sizes in design section 4; the width rule holds or is changed.
- [ ] 0.3 Measure the CPU of one answer, and of a GraphQL schema of the real size starting and answering one named operation, under `workerd` on the iMac. Check: the figures are in design section 16; over 5 ms at the 99th percentile changes the design.
- [ ] 0.4 Run LinkML's JSON Schema and GraphQL generators on the vocabulary file. Check: design section 12 says which is used; a generator of our own is an ADR and the owner's yes.
- [ ] 0.5 DuckDB's partitioned JSON writer; the Hub's call for a head commit; the dataset viewer's `/filter` on our tables: one request each, through the project's client. Check: each claim of design section 16 is verified or the design is changed.
- [ ] 0.6 Ask the unify layer for the five things of design section 17. Check: a change's proposal lists each.

## 1. The files

- [ ] 1.1 `Line`, `Cell`, `Value`, the shard width and the names of the serve files in `contracts`. Check: no bare string for an origin, a missing reason or a file name in `src/minetl/serve`.
- [ ] 1.2 A small repository in the repository: Oak Hill, its two records and its neighbours, as unified tables. Check: it is made by the unify layer's own code from fixtures, not typed.
- [ ] 1.3 `write_shards` and `write_parts`. Check: a test finds every thing of the fixture in exactly one shard and one part; a member record's line names its site; no part's box leaves a thing out.
- [ ] 1.4 `json_schema`, `graphql_schema` and the OpenAPI document, from the vocabulary. Check: every line of the fixture passes the JSON Schema; `graphql-core` builds the schema; a property added to the vocabulary appears in all three with no other file edited.
- [ ] 1.5 `coverage.json`, `source.json`, `rules.json`. Check: the counts equal a query of `cell`; a source with no stated licence says `not stated`.
- [ ] 1.6 `serve_step` in the run, into its one commit, memoised. Check: a second run writes nothing; a change to one site rewrites one shard and one part.
- [ ] 1.7 The named operations are validated at build. Check: an operation that names a field the schema lacks fails the build.

## 2. The service, locally

- [ ] 2.1 The Hono application with its two seams, `Repository` and `Store`. Check: it imports nothing of one host; `npm run local` serves the fixture from a folder.
- [ ] 2.2 Items by id, by member id and by box, with paging. Check: the vectors.
- [ ] 2.3 `shown`: the caller's filter. Check: a vector for each of the three forms of a cell and each missing reason.
- [ ] 2.4 Commit, attribution and the notice in every answer. Check: a test over every vector's body; none has a word of access.
- [ ] 2.9 `how`, `by`, `with`, `from` and `at` on a shown value. Check: a vector for each of the five kinds.
- [ ] 2.5 The pointer, the lifetimes and the ETags of design section 8. Check: vectors for `304`, for a pinned and a moving address, and for an error that is not stored.
- [ ] 2.6 A failing repository. Check: vectors for a cached shard that still answers, and for `503` with `Retry-After`.
- [ ] 2.7 The limits of design section 10. Check: a vector at each bound.
- [ ] 2.8 The OGC test suite against the local service. Check: its report; the guide says "conforms" only if it passes.

## 3. Named GraphQL operations

- [ ] 3.1 Only if 0.3 passed. Yoga with the schema of the commit and the persisted operations plugin, by `GET`. Check: the vectors of `Thing`, `Within` and `SiteWithDocuments`.
- [ ] 3.2 An operation that is not on the list, is refused. A `POST` is taken only with a budget. Check: vectors.
- [ ] 3.3 The `accept` argument gives what the REST parameters give. Check: one vector answered by both faces, equal.

## 4. Live

- [ ] 4.1 The owner's yes to a deploy, and to a read-only Hub token as a secret. Check: recorded in proposal.md.
- [ ] 4.2 Deploy as a new Worker with `wrangler` from the iMac, on the account the repository names. Check: one live `GET` of a real site.
- [ ] 4.3 Measure CPU and cache hits for a day. Check: `docs/COSTS.md`; `docs/minetl/rebuild/PARITY.md` rows O46, O47 and 22.
- [ ] 4.4 The guide page loses its Draft mark for what is live. Check: the docs build.

## 5. Claims

- [ ] 5.1 The run writes a rule's name on each missing cell that a rule of `mode: request` covers. Check: a cell outside every rule's scope has none.
- [ ] 5.2 `catalog/requests.yaml` and a rule of `mode: request` that reads it. Check: a claimed cell is filled by the next run inside the rule's limit; a cell no rule covers is reported and not filled.
- [ ] 5.3 Only with the owner's yes to D1: a read of one thing leaves a claim for each missing cell that carries a rule, after the answer is sent. Check: vectors with a counting list: the same read twice is one row; a cell with no rule, a page of many, and a cached answer write none; a failing list changes no answer.
- [ ] 5.4 The argument `budget` with a grant, and the answer given when the work is done. Check: no grant, no work; a budget that is too small leaves the gap.
- [ ] 5.7 `polyfills` on a gap and `budget` on every type: the plan. Check: vectors for a complete thing, a gap with two rules and one with none; the same question twice gives one number.
- [ ] 5.9 `@defer`, `@stream` and `steps`, and a facet read out of documents. Check: one vector for each, read part by part; the caller who leaves early, and finds the value later.
- [ ] 5.10 The owner's yes to a process that listens between runs. Check: recorded in proposal.md.
- [ ] 5.8 Grants: a command that signs one, the check in the Worker, and the budget in the run. Check: vectors for a false, an expired and a too narrow grant; a run whose grant has 10 left makes a fill of 10 and no more, and says so.
- [ ] 5.5 An anonymous claim never starts paid work. Check: a run with only anonymous claims fills nothing whose budget is above 0 and says so; with a claim that carries a grant it fills inside the smallest limit.
- [ ] 5.6 No read with a budget of 0 waits or works. Check: a test reads every address against a counting repository: no publisher is asked, no fill starts, and the only write is the claim.
