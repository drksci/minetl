# Design: the serve layer

**Proposed, not approved to build.** A design and its documents only: no service code exists, nothing is deployed and
no account is changed by this change as it stands.

A claim about a library or a service is marked **verified** (with where, on 2026-12-29 unless a date is given) or
**unconfirmed** (with the test that settles it). Section 16 lists them.

## 1. What it is

minetl has two layers. **Source** keeps what each publisher served. **Unify** makes one vocabulary and one record a
site. Both end as open files in the repository, and a reader with DuckDB needs nothing else.

An application that shows one site, or the sites on a screen of a map, cannot scan Parquet for each view. It needs
one small answer, soon, from an address that is cached. The third layer gives that:

**Serve** answers a question about one thing or one area over HTTP, from small files the run has already made,
and adds nothing to the data.

A data service already runs for the frozen pipeline, and four decisions already speak of this layer. Section 18 and
the proposed ADR ([adr-proposed.md](adr-proposed.md)) say what is kept from each.

| | Source | Unify | Serve |
|---|---|---|---|
| Made by | the run | the run | the run makes its files; a small service reads them |
| Kept as | bytes, snapshots, tables | statements, links, one table a kind, `cell` | shards of JSON, schemas |
| Its rule | nothing the publisher said is changed | every value says where it came from | an answer adds nothing, and a read never waits and does no work |

The name is one verb, like the two before it, and says what the layer does. `Edge` was the other candidate; it names
a place (one vendor's word for it), and the layer has to run on a laptop too.

## 2. The boundary with the files

The files stay the truth, and stay readable by anyone without us. The service is a convenience in front of them.

| The service adds | How |
|---|---|
| one thing by its id, without a scan | a shard file chosen by a hash of the id (section 4) |
| the things in a box | part files with their boxes listed (section 4) |
| the caller's choice of what it accepts | a filter over values the run already ranked (section 6) |
| credit and licence in every answer | joined from the catalogue's rows of the same commit (section 11) |
| one cached address | the edge cache, keyed by commit (section 8) |
| a way to ask for a fill | a claim, one row a cell, that the next run takes; only a rule spends (section 7) |

| The service never | Because |
|---|---|
| holds a fact that is not in the repository | the repository is the only memory; a lost service loses nothing |
| computes a value, a match or a choice | that is the unify layer's, and would be a second implementation |
| proxies Parquet, blobs or tiles | the repository serves them with range reads and CORS; each proxied byte would spend our request allowance (agreed 22 December 15:42) |
| fetches or fills on a read | a read answers at once; work is the run's (ADR 0007). At most a read leaves a claim, where a rule allows it |
| knows an application | D167; one generic service, any consumer |

Bulk reads and ad hoc questions across tables stay with DuckDB over the files (`data.md`), with the generated
`views.sql` of the unify layer. The service has no SQL endpoint.

## 3. Protocols

| Face | Decision | Reason |
|---|---|---|
| REST | **OGC API Features, Part 1 Core**, described by OpenAPI 3.1 | D159 named it for the day a consumer needs a service, over shards the run makes, after a spike on CPU (milestone 0). It is the open standard for exactly this (collections of things, one by id, many by `bbox`, paged), QGIS, GDAL and ArcGIS read it with no code of ours, and it saves inventing a REST shape. Verified: paths, `bbox`, `limit`, `next` links, GeoJSON recommended, CRS84 by default (docs.ogc.org/is/17-069r4) |
| GraphQL | **the schema is generated and published with every commit; the service answers named operations sent with `GET`** | the owner's direction of 22 December, in the form then agreed (section 5) |
| Files | **links to the repository at the answer's commit**, never a proxy | Hugging Face already serves them: range reads, CORS `*`, ETag (verified 2026-12-22, `later-shared-work` H8) |
| Tiles and GIS files | **not in the service.** FlatGeobuf beside the GeoParquet (D159, first) and one PMTiles file a kind in the repository, made by `tippecanoe` in the run, read by the map client with range requests | a tile is bytes that the repository serves; verified that PMTiles needs only range requests and CORS (docs.protomaps.com/pmtiles/cloud-storage). Later milestone |
| Search | **not first.** Hugging Face's dataset viewer already answers `/search` and `/filter` over a Parquet dataset; the guide points to it | verified that it exists, takes `where` and `orderby`, returns at most 100 rows, and that it cannot pin a commit (huggingface.co/docs/dataset-viewer/filter). Unconfirmed that it indexes our tables as laid out: one request settles it. Our own name shards are a later milestone |
| Dropped | a SQL endpoint; aggregates; `/jobs`; edition and `current` paths; the Hub webhook and the KV pointer; content negotiation beyond JSON; MCP | DuckDB on the client; the `run` table; D174 (a commit is the version); a pointer that expires needs no state; first ask; D167 |

A thing with no position (a party, an event, most documents) is a feature whose `geometry` is `null`, which GeoJSON
allows. So one face serves every kind.

Conformance to OGC is claimed only after the OGC test suite (`ets-ogcapi-features10`) passes; until then the page
says "in the shape of".

### Paths

```
GET /                                         landing: links, the commit, the notice
GET /conformance
GET /collections                              one collection a kind
GET /collections/{kind}
GET /collections/{kind}/schema                JSON Schema of the kind (generated)
GET /collections/{kind}/coverage              for each property: how many values of each origin, how many missing for each reason
GET /collections/{kind}/items?bbox=&limit=&origin=&confidence=&commit=
GET /collections/{kind}/items/{id}?origin=&confidence=&commit=
GET /graphql?id=<operation>&variables=<json>  a named operation (section 5)
GET /openapi.json    GET /schema.graphql
```

`{id}` is the thing's URN (`urn:minetl:site:<key space>/<key>`), percent-encoded by the client as any path part is.
The id of a record that is part of a site answers `308` to the site, from the `member` table: no alias list exists
or is made.

## 4. Finding a row inside 10 ms

The Worker never opens Parquet (D157, and 10 ms of CPU). The run writes **shards**: small plain files, each read
whole. There is no index format of our own and no byte offset to keep right.

| File in `minetl-facets`, at every commit | Holds | Chosen by |
|---|---|---|
| `serve/manifest.json` | the kinds, the shard width of each, the vocabulary hash, the notice | fixed name |
| `serve/<kind>/id/<abc>.ndjson` | one line a thing: its whole answer; and one line a member record that names its site | the first hex characters of `sha256(id)`; the width is in the manifest |
| `serve/<kind>/area/index.json` | every part: its file, its box, its count | fixed name |
| `serve/<kind>/area/<area>-<n>.ndjson` | one short line a thing: id, name, position, the kind's few listed properties | the boxes in the index that meet the caller's box |
| `serve/source.json` | for each source: publisher, licence as stated, the words of credit | joined into every answer |
| `serve/schema.graphql`, `schema.json`, `openapi.json`, `operations/*.graphql`, `coverage.json`, `rules.json` | the generated contracts and what is published about fills | fixed names |

- **By id.** One fetch of one shard, then the line is found by searching the text for the id and only that line is
  parsed. The width is chosen by the run so that a shard stays under 256 KB; with the 145,234 sites measured in the
  unify work and three hex characters (4,096 shards) that is about 35 sites a shard. The size of one site's line is
  not measured yet (milestone 0).
- **By area.** The unify layer already writes each kind by area (country, then a coarse H3 cell), sorted by a fine H3
  cell, with a box column. The serve step cuts each area's sorted rows into parts of at most 2,000 things and lists
  every part with its box. The Worker compares boxes: it needs no H3 library and no grid of its own. A page reads at
  most 4 parts; a wider box is paged by its `next` link.
- **A second form, named and not built:** when a kind passes about a million things, 256 KB shards would be more
  files than a Hugging Face repository should hold (under 100,000, and 10,000 a folder: `later-shared-work` H6). Then
  the shards become packs read by range with a small sorted index, as agreed on 22 December 16:36. The addresses of
  the service do not change; the files are rebuilt (D174).

The run writes shards with DuckDB (`COPY … TO … (FORMAT json, PARTITION_BY shard)`), from `site` and the other kind
tables, `cell`, `statement`, `member` and the catalogue. Unconfirmed that the partitioned JSON writer gives one file
a shard without a rename step; a ten-line test settles it. Work whose inputs did not change is not done again: the
step is memoised on the content hashes of the area files it read, like every other step (CocoIndex), and an
unchanged shard is the same bytes, so it is not uploaded again.

**Rejected:** reading Parquet at the edge with a JavaScript reader (CPU unmeasured, and D157); one file a thing
(file limits); the shards as Static Assets of the Worker (20,000 files a version would fit, but every run would be a
deploy); D1 or KV as the index (state to keep in step with the repository; 100,000 rows written a day and 1,000 KV writes
a day are below one rebuild).

### One line of a shard

```json
{"id":"urn:minetl:site:xx_survey/4417","kind":"site","hash":"b41f…",
 "geometry":{"type":"Point","coordinates":[146.031,-17.262]},
 "properties":{"name":"Oak Hill Mine","status":"CLOSED","depth_m":45,"ore_tonnes":null},
 "cells":{"depth_m":{"said":2,"values":[
     {"value":45,"origin":"source","source":"xx_register","confidence":1,"statement":"…"},
     {"value":36.6,"origin":"source","source":"xx_survey","confidence":1,"statement":"…"}]},
   "ore_tonnes":{"missing":"not_asked","rule":"tonnage-of-deep-sites"}}}
```

`values` is in the unify layer's published order of choice, the shown one first, at most five, with `said` giving
the count of all. `properties` is the first of each, so a GIS client sees plain columns. `rule` is set by the run on
a missing cell that a rule of `mode: request` covers: the edge cannot evaluate a rule's scope, so the run does.
Oak Hill is made up.

## 5. GraphQL

### What was agreed, and what stands

On 22 December 2026 the owner chose GraphQL's own words for the contract (15:55), set it in the stack between the
tables and the application (16:07), asked for "the simplest form" with its modifiers and interfaces (16:08), and
asked to move to it as the transport first, without the consistency semantics (16:42). The answers agreed then:
one schema with `Node` and `Spatial` interfaces and a `_cells` field; pages are **named operations run ahead of
time**; a live server only when an outside consumer asks.

Two parts of that were later overtaken, none by withdrawing GraphQL, and a third was settled:

| Part | Overtaken by |
|---|---|
| the schema file as the place the vocabulary is written | 23 December: the vocabulary is one file in LinkML's shape; the unify design (sections 3, 15) generates everything from it |
| resolvers that are DuckDB, behind a `serve` process | the same day, 17:22: nothing materialises on a read and no `serve` process is run; DuckDB does not fit a free Worker (15:55) |
| a read that asks for a fill (16:10) | kept, as decided by the lead on 29 December: the read answers at once and leaves a claim where a rule allows it; nothing is filled inline (17:22, ADR 0007) |

So this design builds the agreed form that stands:

1. **The schema is a contract, generated.** `serve/schema.graphql` is made from the vocabulary at every commit:
   `interface Node { id: ID! }`, `interface Spatial`, one type a kind, one field a property, and `cells`.
   The shard line of section 4 has exactly the shape of the kind's type, so the JSON, the JSON Schema and the
   GraphQL type are three prints of one vocabulary.
2. **Operations are named and kept in the repository** (`catalog/operations/*.graphql`): generic ones such as `Thing`,
   `Within` and `SiteWithDocuments`. They are validated against the schema when the run builds, and a build with an
   operation the schema refuses fails.
3. **The service answers a named operation sent with `GET`.** GraphQL Yoga with its persisted operations plugin;
   an operation that is not on the list is refused (`PersistedQueryOnly`). Verified: Yoga runs on Workers
   (`export default { fetch: yoga.fetch }`), the plugin exists, refuses others by default, and the id can be read
   from the URL (the-guild.dev/graphql/yoga-server). A `GET` is cached like any other answer; a `POST` is not
   (verified: Workers Cache never caches `POST`).
4. **Resolvers read shards.** The line already has the type's shape, so only `node`, `within` and the fields that
   lead to another thing have a resolver. One operation may read at most 20 files.
5. **What the caller accepts is an argument** (`accept: { origin: [SOURCE, CURATED], confidence: 0.8 }`), not a
   directive. This differs in form from `@accept` of 16:08: an argument is checked and typed by GraphQL itself and
   by every code generator, and an executable directive needs code of ours in the server and in each client.
6. **The modifiers come one at a time**, as agreed at 16:42. None is in the schema until the service implements it.
   `@defer` and `@stream` are not first: every answer is one small file read, so there is nothing to wait for.

### Does it earn its place

Honestly weighed, for this service:

| For | Against |
|---|---|
| one request for a site with its workings and documents, where REST takes three or four: that is the request allowance, which is the tightest limit (section 14) | a second face to test and keep in step |
| field selection: a map asks for three properties, not sixty | about 100 KB more code, and the CPU of building the schema in a new isolate is unmeasured |
| typed clients from one file, for TypeScript consumers | OpenAPI and JSON Schema give the same types |
| the owner asked for it, four times in one afternoon | arbitrary queries cannot be cached and need cost analysis |

**Recommendation.** GraphQL stays, in the agreed form: the schema from milestone 1, named operations at the edge
in milestone 3. **For the owner** (section 15): arbitrary GraphQL at the edge is not offered, as agreed ("only if an
outside consumer asks"); and milestone 3 is built only if milestone 0 measures the schema's start and one operation
under the CPU limit. If it does not, the schema and the operations stay as the contract, and the run prints each
operation's answer into the repository, which is the form of 16:08. Dropping GraphQL altogether is not recommended and
would be the owner's decision.

## 6. What the caller accepts, and why a value is missing

Every value published has an origin (`source`, `curated`, `derived`, `inferred`) and a confidence. A caller says
what it accepts:

| Parameter | Means | Default |
|---|---|---|
| `origin=source,curated` | only values of these origins | all four |
| `confidence=0.8` | only values at least this sure | 0 |

They are query parameters and not a `Prefer` header (the model of 22 December 15:28), because the cache keys on the
address and not on headers (verified: Workers Cache cache keys).

The filter is one pure function: **the first of the published values that the caller accepts.** It never reorders
and never computes. An answer has one of three forms for each property:

```json
"depth_m":    {"value": 45, "origin": "source", "source": "xx_register", "confidence": 1, "said": 2}
"ore_tonnes": {"value": null, "missing": "not_asked"}
"operator":   {"value": null, "excluded": "inferred"}
```

**How it was made (owner, 29 December 2026).** A shown value also carries `how`, `by` and `from`, with `with` and `at`, in the sense of PROV's `wasGeneratedBy`,
`wasAttributedTo`, `wasDerivedFrom`, `used` and `endedAtTime`. All five are read off its statement, and nothing new is stored: `how` is the kind of the mapping row, rule or erratum that made it
(`stated`, `corrected`, `formula`, `read`, `model`), `by` is the publisher, the person, or the rule with its model, `with` is the formula, the reader or the model with its prompt's version, `from` is its `evidence`, and `at` is when it was made.
The other values in `values` keep the statement's id alone, so that a line stays small.

- `missing` is the unify layer's reason, one of its seven, unchanged: the data has nothing, and says why.
- `excluded` says a value exists and the caller's own filter left it out, and names its origin. It is not a
  missing reason: the data is not short, the question was narrow.

**What is available** is asked without reading a thing: `/collections/{kind}/coverage` gives, for each property,
the count of values of each origin and of each missing reason, made by the run from `cell`.

"Acceptance profiles" as a named thing do not come back (unify design, section 15): two parameters are the profile.

## 7. Asking for a fill

Decided by the lead on 29 December 2026, the owner having left it to the lead: **a read may request a fill, only
where a rule allows it.** The read still answers at once with the reason the value is missing. The request is a
**claim** that the next run takes (ADR 0007: "a reader's request for work is a claim taken by the next run").
Nothing is fetched or filled while a caller waits.

```
read of one thing
    answer at once: {"value": null, "missing": "not_asked"}          always, cached
    if the cell carries a rule (set by the run) and the answer was not served from the cache:
        claim(cell, who)                                             one row a cell; again is the same row
next run
    for each rule of mode request: wanted = its scope ∩ claims it may take;  work = wanted − have, inside its limit
```

| Rule of the design | How |
|---|---|
| only where a rule allows | the run writes the rule's name on each missing cell the rule's scope covers; a cell without one never makes a claim |
| repeat requests merge | the claim's key is the cell (`id`, `property`): `INSERT OR IGNORE`. A thousand readers are one row |
| an anonymous reader never draws on a budget | a claim records `who`: `anonymous`, or the `jti` of the grant it came with. A fill with a budget above 0 takes only claims that carry a grant with enough left; a fill of 0 (a file already held, text already read) takes both |
| the read is not slowed | the claim is written after the answer is sent (`waitUntil`); if it fails, the answer stands and the claim is made by a later read |
| a claim spends nothing | only the rule does, inside its limit, at the run |
| a crawler cannot flood the list | only a read of one thing claims, never a page of many; a cached answer makes no claim; one key a cell; the list stops taking rows at a daily count below the platform's |

**Running the query is the request (owner, 22 December 16:10, and again on 29 December 2026: "I thought we were just using the existing GraphQL lazy
vs async vs sync loading semantics").** There is no address for requests. A query has an argument `budget`, 0 by default, and GraphQL's own directives
say how its caller waits:

| | `budget` | Directive | What happens |
|---|---|---|---|
| lazy | 0 | none | the read above: known values, gaps with their polyfills, at most a claim |
| sync | above 0 | none | the answer is given when the gaps are filled |
| async | above 0 | `@defer`, `@stream` | known values first, each fill in the same answer when it is done (incremental delivery) |

- A gap carries `polyfills`: for each rule that could fill it `how`, `by`, `with`, `from` and `budget`, lowest first. A proposal is a value that is not made yet.
- `steps @stream` is a list of what the work did (`did`, `on`, `result`), printed from the run's own OpenTelemetry spans. A server for agents passes it on.
- A facet read out of documents, one row or more a page, is a list like any other, and `@stream` sends its rows page by page. A page with nothing in it is
  recorded as read.
- Above 0 a query is sent with `POST`, needs a grant, and is not cached. What it filled is published, so the next read of it is an ordinary one.
- Where the filling takes longer than an answer may stay open, the cell says `pending` and the claim stands.

**Not settled, and the owner's to agree before milestone 5:** where the work runs between runs. The Worker can wait for an answer and pass it on, at
almost no CPU, but it cannot do the work: a minetl process has to be listening. ADR 0007 ("taken by the next run") stands until then, and a budget above
0 answers `pending`. `@defer` and `@stream` are not yet in the published GraphQL specification; Yoga has them as a plugin (unconfirmed under `workerd`).

**What tells the caller:** the thing's own cell. It goes from `not_asked` to `pending`, then to a value, `error` or
`not_fillable`; the caller reads the thing again with `If-None-Match`. There is no status store and no callback.

**Where the claims are kept.**

| Form | Kept in | Needs |
|---|---|---|
| first, with no service | `catalog/requests.yaml`, rows added by pull request | nothing |
| online | a D1 table whose key is the cell; each run reads it into the repository's `request` table and removes the rows it has answered | the owner's yes: a change to the Cloudflare account |

D1 is state, and optional by design: if it is lost, the next reads claim again and the repository has lost nothing
(`later-shared-work`, section 11). Until it exists the service answers exactly the same and claims nothing.

Grouping of fills that share an input, their order and their dependencies are the reconciler's (unify design,
section 9). The cost of a rule is worked out by the run's `--plan` before it starts.

**The budget before asking (agreed on 22 December at 14:58 and 15:02).** A query that selects `cells` without `value` is the plan: what is known and how,
and for each gap its polyfills and their budget. It starts nothing. A dry run, `HEAD` with headers of our own and `OPTIONS` were in earlier drafts of this section;
the owner prefers all of it in the data (29 December 2026).

A budget is one whole number, and the only word and figure that rules, grants and the API have for the size of work (owner, 29 December
2026: "it's all just budget", "deterministic", "not directly linked" to the services below; it "might be calculated using those
other things", at the level of the polyfill). Each producer works out the budget of a fill from what it uses: requests, pages, tokens or
money. Those parts stay with the producer and in the run's own record. The same inputs and version of a producer give the same number. The run
writes the budget of each fillable cell's rules beside the cell, and the service adds them up. The totals of a kind are in `/coverage`.

**A budget for each record (owner, 29 December 2026).** Every type of the GraphQL schema has a field `budget`: the sum, over the fields the
operation selects on that record, of the lowest budget among the rules that could fill each missing one. A page has the sum of its records. Operations are
named and kept, so the fields are known when one is registered. It is read from the published cells, starts nothing and is cached as the answer is. A caller, such as
an agent behind an MCP tool of its own, narrows its question until the budget fits. That choice is the caller's: the service offers no
"fit to my budget".

**Grants.** A grant is a JWT (RFC 7519), signed with EdDSA by the owner's private key, which is never in the service. The Worker holds
the public key and checks the signature with Web Crypto. Its claims: `sub` (the application), `exp`, `jti`, `rules` (names of rules)
and `budget` (the most it may use in all). The Worker refuses a grant that is false or has expired (`401`), and a rule outside it (`403`).

The budget is kept by the run and not by the Worker, which has no ledger. Before each fill the run adds up what was used
under the `jti`, reserves the fill's budget, and stops where the grant's or the rule's budget would be passed. A source's limits on requests hold as well. What does not
fit stays `not_asked`, with the reason in the run's report. A grant is ended early by listing its `jti` in the catalogue, which the
next run obeys. Several claims for one cell are one fill, charged to the first grant that has room.

A grant can commit money, so issuing one is the owner's act. Not taken from what was said on 22 December: a grant bound to the hash
of one plan (a budget and a list of rules is simpler, and safe when the plan changes), and a webhook (the cell is the state).

## 8. Caching

| Answer | Key | Lifetime |
|---|---|---|
| the head commit of the dataset | fixed | 5 minutes, then asked again; the last one is used for 7 days if the Hub does not answer |
| a shard, a part, a contract file | commit and path | 30 days at the edge; never purged, it stops being asked for |
| an answer with `commit=` | the address | `public, max-age=86400` |
| an answer without | the address | `public, max-age=300, stale-while-revalidate=86400, stale-if-error=604800` |
| an error | none | `no-store` |

- **ETag.** One thing: the `hash` the run wrote in its line, with the filter. A page or an operation: a hash of the
  hashes of everything it read (the composite key agreed at 15:39). So a thing that did not change answers `304`
  across commits, and nothing is hashed at the edge but a short string.
- **A pinned answer lives a day, not a year.** A source that is taken down has to leave every cache we control
  within a day, with no purge machinery. This differs from "immutable for a year" (15:38) and is why.
- **Two caches of the platform, no store of ours.** Workers Cache in front (tiered; a hit does not run the Worker;
  verified, and verified that a hit still counts as a request), with `cross_version_cache` so that a deploy does not
  empty it. The Cache API inside, for shards and the pointer. Unconfirmed that Workers Cache is offered on the Free
  plan (the page says only that it has no separate price); if not, the Cache API alone is used, as the frozen
  service does today.
- No KV, no webhook, no purge, no timestamps in a key.

## 9. Freshness

A commit is the version (D174). The Worker asks the Hub for the head commit of `minetl-facets` at most every five
minutes and reads everything at that commit, so an answer never mixes two commits. A new commit is visible within
five minutes, plus the five of an answer's own lifetime. Every answer names its commit, and `commit=` pins one for
work that has to be repeatable.

The serve files are part of the run's one commit (unify design, section 10: all of a run's files, or none), so a
commit that has the tables has their shards.

## 10. Limits

| Limit | Value | Why |
|---|---|---|
| `limit` of a page | 100, default 10 | the OGC default; a part holds 2,000 short lines |
| files read for one request | 20 | 2 subrequests a file through the Hub's redirect, under the 50 of the Free plan (verified) |
| depth of an operation | 4, and lists of 100 | bounded by the named operations themselves |
| `bbox` | any; paged at 4 parts a page | no query is refused for being wide, it is slow to page |
| per client | one Cloudflare rate limiting rule by IP | unconfirmed what the Free plan's one rule allows; read its page before the deploy |
| per day, for the whole account | 100,000 requests | section 14 |

Reads need no token. There is nothing to protect: every byte is public in the repository.

## 11. Failure, credit, safety

**Hugging Face fails.** A cached shard answers. The pointer is the last one known. With nothing cached: `503`,
`Retry-After`, an RFC 9457 problem document that names the repository's address. A `429` of the Hub is passed on as `503`
with its wait. A mirror of `serve/` on a second host (`MINETL_PUBLIC_STORE` already allows a folder or S3) is named and not
built.

**Credit.** Every answer carries `attribution`: for each source whose value is in it, the publisher, the licence
as the publisher states it or `not stated`, and the words of credit, from the catalogue of the same commit (D177).
An answer of many things carries it once. Source data is not altered on the way (D176): a value is the unify
layer's, byte for byte.

**Safety.** Every answer carries one fixed `notice`: the data is not for navigation or safety, and a record says
nothing about whether a site may be entered. The service has no field, parameter, sort or filter about access. A
term the vocabulary marks `judgement` is not in the public repository, so it cannot be served. The words of the notice are
one constant.

**Withdrawal.** A source taken down leaves the repository by the existing `withdrawal` capability; the edge follows within
a day by the lifetimes of section 8.

## 12. Contracts, generated once

```
catalog/ontology/minetl.yaml  +  applied changes   (the vocabulary, as the unify layer loads it)
        │  python: minetl.serve.contracts
        ├── serve/schema.json       JSON Schema, one a kind; the shard line is checked against it
        ├── serve/schema.graphql    the same types, Node, Spatial, cells
        ├── serve/openapi.json      the fixed paths of section 3, with the kinds' schemas as components
        └── serve/coverage.json, source.json, rules.json   data, from the tables
```

The Worker has no kind and no property compiled into it: it reads the manifest and the contract files of the
commit. A change of the vocabulary needs no deploy. Consumers make their TypeScript types from the published files
with `openapi-typescript` or `graphql-codegen` (the mainstream generators); minetl publishes no package and no
version.

**Before our own generator:** LinkML has generators for JSON Schema and GraphQL, and the vocabulary is in LinkML's
shape. Unconfirmed that they can print the `cells` companion; milestone 0 runs them on the file. If they can, they
are used at build time. If not, a generator of our own (about 150 lines, checked with `graphql-core`'s
`build_schema`) is a bespoke build and the owner's to agree (section 15).

```python
class Value(BaseModel):
    value: JsonValue
    origin: Origin
    source: str
    confidence: float
    statement: str
    how: How | None = None            # these five on the shown value only
    by: str | None = None
    with_: str | None = None          # printed as `with`
    from_: list[Evidence] = []        # printed as `from`
    at: datetime | None = None

class Cell(BaseModel):
    said: int = 0
    values: list[Value] = []          # in the published order of choice, at most MAX_VALUES
    missing: Missing | None = None    # set when values is empty

class Line(BaseModel):
    id: str
    kind: Kind
    hash: str                         # of the line without this field, RFC 8785
    geometry: dict[str, JsonValue] | None
    properties: dict[str, JsonValue]
    cells: dict[str, Cell]

def shard_of(thing_id: str, width: int) -> str: ...            # sha256(id) in hex, its first `width` characters
def write_shards(con: DuckDBPyConnection, kind: Kind, to: Path, width: int) -> list[Path]: ...
def write_parts(con: DuckDBPyConnection, kind: Kind, to: Path, most: int) -> list[Part]: ...
def json_schema(vocabulary: Vocabulary) -> dict[str, JsonValue]: ...
def graphql_schema(vocabulary: Vocabulary) -> str: ...
def serve_step(staged: Path, vocabulary: Vocabulary) -> Manifest: ...   # the files of section 4, into the run's one commit
```

```ts
interface Repository  { head(): Promise<string>; read(commit: string, path: string): Promise<Response> }
interface Store { get(key: string): Promise<Response | undefined>; put(key: string, r: Response, seconds: number): Promise<void> }
type Accept = { origin: readonly Origin[]; confidence: number }
function shown(cell: Cell, accept: Accept): Shown        // the first value the caller accepts, or missing, or excluded
```

```
item(kind, id, accept, commit?):
    commit  = commit ?? pointer()                         # memory, then Store, then Repository.head()
    text    = shard(commit, kind, shard_of(id, width))    # Store, then Repository.read()
    line    = the line of text whose id is id             # none: 404; a member line: 308 to its site
    answer  = feature(line, each cell through shown(), attribution from source.json, notice, commit)
    etag    = line.hash + "." + key(accept)

items(kind, bbox, limit, cursor, accept):
    parts   = index(commit, kind) whose box meets bbox, from the cursor, at most 4
    rows    = lines of those parts inside bbox, limit of them
    next    = a link with commit and the cursor after the last row
```

## 13. Portability and tests

- **No lock-in.** The service is one Hono application (verified: `@hono/zod-openapi` makes the OpenAPI document from
  the route definitions and runs on Workers) that uses only the Fetch API. `Repository` and `Store` are its two seams.
  On Cloudflare: the Hub and the Cache API. Locally: `node` with a folder and a map in memory. On another host
  (Deno, Bun, a container): the same file with that host's adapter. Nothing of Cloudflare's is in an address, a
  key or a file.
- **Local run.** `MINETL_PUBLIC_STORE=file:///…` and one command serve a built repository from a laptop with no account.
- **Contract vectors.** `contracts/vectors/serve/*.json`: a request, and the status, headers and body it must get,
  over a small repository kept in the repository (Oak Hill and its neighbours). The Python side is tested to print that
  repository's shards from its tables; the TypeScript side to give each vector's answer from those shards, with no
  network. A second implementation of the service has to pass the same vectors and nothing else.
- The vectors cover: each of the three forms of a cell; every missing reason; a member id; a box across two parts;
  the cursor; `304`; attribution and the notice on every answer; a failing repository; a refused operation.

## 14. Cost on the free plan

The limits, verified on Cloudflare's and Hugging Face's pages on 2026-12-29:

| Limit | Free | What uses it |
|---|---|---|
| Worker requests | 100,000 a day for the **whole account**, cache hits included; over it, error 1027 until 00:00 UTC | every call; the account's other Workers count too |
| CPU | 10 ms a request; waiting on a fetch is not counted | find a line, filter, print |
| subrequests | 50 a request | 2 a file |
| Hub resolves, with a free token | 5,000 in 5 minutes (1.44 million a day) | cold reads only |
| D1 (later) | 100,000 rows written a day | one row a new request |

The arithmetic:

- **Requests are the limit that binds.** If the serve layer may use half the account, 50,000 a day is one every
  1.7 seconds through the day. An application that shows a site with one named operation spends one request a view
  (REST: three or four), so that is about 50,000 views of a site a day, or about 12,000 by REST alone.
- **CPU.** One answer is: decode at most 256 KB of text, find one line, parse about 4 KB, filter, print. Estimated
  1 to 2 ms, not measured. Milestone 0 measures it under `workerd`; the bound to pass is 5 ms at the 99th
  percentile.
- **Hub.** Even if every one of 100,000 requests were cold and read 20 files, that is 2 million resolves a day
  against 1.44 million: so the cap of 20 is only reached by operations, and a cold read is the exception. At one
  file a request, 100,000 cold reads are 7% of the allowance.
- **Storage.** Free for a public dataset. About 4,100 shards and 1,500 parts a kind for sites.

**Where money is needed.** Workers Paid, 5 US dollars a month (10 million requests a month), when the account's
traffic stays above about 100,000 requests a day, or if a path cannot be brought under 10 ms. Nothing else in this
design has a price. It is the owner's switch, with the measured figures (`docs/COSTS.md`).

## 15. For the owner

| Decision | Whose, and why | Recommendation |
|---|---|---|
| Deploying the service, and pointing any application at it | a deploy and a cutover | after milestones 0 to 3 pass locally; as a new Worker beside the frozen one, which is deleted at the cutover |
| Workers Paid | money | not now; switch at a sustained 80,000 requests a day, with the figures |
| A read-only Hub token in the Worker | a secret, and the account | yes: anonymous limits are per IP, and a Worker shares Cloudflare's addresses |
| D1 for claims (milestone 5) | a change to the account; state | yes, at milestone 5: it is what lets a read leave a claim. Until then the service claims nothing and the file by pull request serves |
| Arbitrary GraphQL at the edge | changes what was agreed on 22 December | no: named operations only, as agreed |
| GraphQL at the edge at all, if milestone 0 measures it over the CPU limit | the owner's direction | keep the schema and the operations as the contract, print their answers in the run, and do not pay for CPU to run a server |
| A generator of our own for the schemas, if LinkML's cannot print `cells` | bespoke in place of a framework's way; an ADR | yes, about 150 lines, after the test |
| Shards read whole, not packs with an index | differs from 22 December 16:36 | yes: no format of ours, and anyone can read a shard with `curl` |
| OGC API Features as the REST face | D159: only on evidence, when a consumer needs a service, after a CPU spike | yes: the applications are that consumer, and milestone 0 is the spike |
| The address of the service at the cutover | a cutover | the frozen service's base address, with its routes replaced and none kept as an alias (D174) |

### What was asked of this layer, and what the design does

From the owner's discussion of this layer on 21 December (13:55 to 15:00) and 22 December (14:50 to 18:15) 2026,
read in full. Times are of the owner's message. "Agrees" means the design does what was agreed then.

| When | Asked | Agreed then | This design | |
|---|---|---|---|---|
| 21 14:01 | cached, efficient delivery through Cloudflare, on the free tier | one data service, files pinned by commit, a KV pointer, a webhook | the edge cache keyed by commit; the pointer is asked for every 5 minutes | differs: no KV or webhook, because an expiring pointer needs no state; and D174 removed editions |
| 21 14:11 | analysis for an application is a backfill of the data layer, cached for all | a generic request, deduplicated, with its budget known first; results published | section 7: `dry_run` and grants | agrees |
| 22 15:02 | where a costly fill is authorised | a plan, then a grant with a cap, an expiry and a principal | section 7: grants | agrees; bound to rules and a budget, not to one plan |
| 21 14:37 | fetch and keep linked documents on demand | `GET /documents/<urn>`, `budget` in the query | documents are a collection; their bytes are links to the repository; requests in section 7 | agrees |
| 21 14:41 | one way to show work that is not done yet, by callback or poll | `202`, a status address, states | `202` with the thing's own address; its cell is the state | differs: no status store and no callback; the state is already in the repository |
| 21 14:42 | several formats | content negotiation | JSON and GeoJSON only | differs: first ask; another format is one more print of the same line |
| 21 14:42 | cost traced and rolled up | traces, a private ledger, cost headers | `Server-Timing`; spending is in the run's own tables | out of this layer: the service spends nothing |
| 21 14:55 | the MCP is for the application only and uses data-layer services | D167 | plain HTTP, no MCP | agrees |
| 22 14:57 | a query layer with few moving parts; a standard interface; measure a huge query first | cell keys; plan then run; a thin HTTP face when a second consumer needs it | one Worker, two caches, no store; limits of section 10 | agrees |
| 22 14:59 | documents near a site without costly materialisation; shards by H3, cheap to cache | index shards and payloads, by coarse H3 sorted by fine H3, KV for pointers only | section 4: parts from the unify layer's areas | agrees, with no KV |
| 22 15:02 | where a query that needs a backfill is caught, run and told | a planner, grants, a ledger, poll | caught at the read of one thing, as a claim; run by the next run under a rule; told by the cell's own state | agrees, without grants or a ledger: the cell is the key, and nothing runs inline (17:22) |
| 22 15:14 | dependency chains; many small fills as one; cost and size known first | batching in rounds, a cost vector, a sample mode | the reconciler groups and orders; `--plan` prices; a request call takes 100 cells | agrees; in the unify layer |
| 22 15:19 | too much glue | missing is an ordinary column; a fill request is a query | `missing` is a field of the cell | agrees |
| 22 15:23 | a standard for why a value is absent, how it was made, how sure | separate axes; HTTP's own statuses | `missing`, `origin`, `confidence`; `202`, `304`, `503`, RFC 9457 | agrees |
| 22 15:28 | a rules engine: the caller chooses what provenance it accepts, or asks what there is | acceptance as data; a header like `Accept`; a version for each field; poll with `If-None-Match` | `origin` and `confidence` parameters; `/coverage`; ETag from the thing's hash | differs in form: parameters, because the cache keys on the address |
| 22 15:31 | fields that share an input filled in one pass | grouped fills | the reconciler | agrees; in the unify layer |
| 22 15:38 | one recipe for cache keys and lifetimes | no timestamps in keys; pointers short, the rest a year | section 8 | differs: a day, so that a withdrawal reaches every cache |
| 22 15:39 | cache at the edge everything a page reads, by several keys or ETags | a key that is a hash of all that was read; never purge | ETag of a page or operation is a hash of the hashes it read; nothing is purged | agrees |
| 22 15:42 | what DuckDB is for; ad hoc queries, not from the site; light and free | DuckDB wherever the question is asked, never in the Worker; bulk straight from the repository | section 2 | agrees |
| 22 15:47 | clients that read Parquet directly; a query across several views | many clients; generated `views.sql`; no fill inside a query | DuckDB and `views.sql`; no SQL endpoint | agrees |
| 22 15:50 | a fill may be upfront, latent, or on request | modes, later moved from the reader to the rule | `mode: upfront`, `background`, `request` on the rule | agrees with the later form |
| 22 15:52 | rules and cost published, well known | the catalogue as data; a well-known address; schemas | landing page, `/collections`, `/schema`, `/coverage`, `rules.json`, OpenAPI | agrees; the landing page is the well-known address |
| 22 15:53 | modifiers for eventual consistency | `@defer`, `@stream`, staleness | `@defer` and `@stream`, for a query with a budget (milestone 5) | agrees |
| 22 15:55 | which GraphQL keywords | `@defer`, `@stream`, `@key`, `@cost`, `@cacheControl`; a generated schema; a server only if asked | a generated schema; none of the directives yet | agrees on the schema; directives one at a time |
| 22 15:55 | DuckDB in the Worker, or a local connector with the same API | not on the free plan; one generated contract, several back ends | one service, two seams, the same vectors anywhere | agrees |
| 22 15:56 | Hugging Face serverless options; what to cache on the free plan, falling through to the Hub | browser, edge, the Hub, stale on error; Spaces and Jobs cost money (17:18) | section 8 and 11; no Space, no Job | agrees |
| 22 16:01 | sources say what is lazy; rules in tables; only some requests trigger a fill | reading and filling are separate decisions | sections 6 and 7 | agrees |
| 22 16:07 | the stack: tables, DuckDB, GraphQL, edge and application | two paths: pages from materialised files through the Worker; queries by DuckDB; GraphQL is the contract | the same two paths | agrees |
| 22 16:08 | use GraphQL's modifiers and interfaces; the simplest stack; where rules are evaluated | one schema file as the catalogue; resolvers are DuckDB; pages are named operations | section 5 | agrees on interfaces, `cells` and named operations; the schema is generated (overtaken 23 December); resolvers read shards (overtaken 17:22) |
| 22 16:09 | the caller says what it prefers | an argument of preference; a `requestFill` mutation | `accept` argument; `budget` in the query | differs: no mutation, so that no `POST` reaches GraphQL and every operation can be cached |
| 22 16:10 | running the query is the request | yes, under rules of who and how much | yes: `budget` in the query, with `@defer` and `@stream`; without one, at most a claim | agrees |
| 22 16:11 | which request comes first | one key a cell, the rule's order | one row a cell | agrees |
| 22 16:17 | serverless options; lazy by default | Cloudflare serves, and does no data work (16:19) | the Worker reads and prints | agrees |
| 22 16:21, 16:36 | the working envelope of the free tiers | 100,000 requests, 10 ms; bytes bypass the Worker; packs, not a file a site | section 14 | agrees; shards in place of packs (section 4) |
| 22 16:23 | a queue of requests, for dedupe | a table keyed by the cell; no queue | the same | agrees |
| 22 16:40 | blobs are a source like any other | typed blob tables; the final address in the JSON | links to the repository | agrees |
| 22 16:42 | move to the GraphQL transport first, the rest gradually | named operations first, semantics one at a time, each step deletes what it replaces | milestones 1 to 3; the frozen service is deleted at the cutover | agrees |
| 22 16:44 | fast local tests, set and forget | a sample, recorded answers | the repository in the repository and the vectors | agrees |
| 22 17:07 | it can target TypeScript or WASM | portable contracts with vectors, not a portable daemon | section 13 | agrees |
| 22 17:22 | where materialisation runs | nowhere on a read; a claim is the only online write, and optional | the same | agrees |
| 22 18:08 | never say open or safe | public pages say nothing of access | the notice; no field of access | agrees |
| 22 18:09 | standard cache keys and strong ETags | content hashes | section 8 | agrees |

Not for this layer, and so not in the table: naming of the datasets, the vocabulary's source form, connectors, the
runner, bibliographic standards and posters. The unify design (section 17) and `later-shared-work` answer them.

## 16. Claims

| Claim | State |
|---|---|
| Free plan: 100,000 requests a day, 10 ms CPU, 50 subrequests, 128 MB, error 1027 | verified, developers.cloudflare.com/workers/platform/limits |
| A script may be 64 MiB uncompressed on Free (an earlier note said 3 MB) | verified, same page |
| Workers Cache: tiered, a hit does not run the Worker and counts as a request, keyed by path and query string, never `POST`, `cross_version_cache` | verified, developers.cloudflare.com/workers/cache |
| Workers Cache is offered on the Free plan | unconfirmed: the page gives no plan. Test: `wrangler deploy --dry-run` and the dashboard, at the deploy |
| Static asset requests are free; with Workers Cache on they are counted | verified, workers/static-assets/billing-and-limitations, workers/cache |
| D1 Free: 100,000 rows written and 5 million read a day; queries fail over it | verified, developers.cloudflare.com/d1/platform/pricing |
| Hub: 5,000 resolves and 1,000 API calls in 5 minutes with a free token; `429` with `RateLimit` headers | verified, huggingface.co/docs/hub/rate-limits |
| The Hub counts a Worker's requests by token and not by Cloudflare's address | unconfirmed. Test: 100 reads from a deployed Worker, reading the `RateLimit` header |
| `resolve/<commit>/<path>` redirects, answers ranges, CORS `*` | verified 2026-12-22 (`later-shared-work`, H8) |
| The head commit is read from the Hub's API in one call | unconfirmed in this form. Test: one call, from the project's client |
| GraphQL Yoga on Workers; persisted operations; others refused; the id from the URL | verified, the-guild.dev/graphql/yoga-server |
| Yoga with a schema of this size starts and answers inside 10 ms | unconfirmed. Test: milestone 0, under `workerd` |
| `@hono/zod-openapi` gives the OpenAPI document from routes, on Workers | verified, hono.dev/examples/zod-openapi; which OpenAPI version it prints is unconfirmed |
| OGC API Features Core: paths, `bbox`, `limit`, `next`, GeoJSON recommended | verified, docs.ogc.org/is/17-069r4. How `datetime` must treat a feature with no time: unconfirmed, the test suite settles it |
| PMTiles is read by range from any static host | verified, docs.protomaps.com |
| The dataset viewer's `/filter` and `/search` work on our tables | unconfirmed. Test: one request |
| LinkML's generators can print the `cells` companion | unconfirmed. Test: milestone 0 |
| DuckDB writes one JSON file a shard with `PARTITION_BY` | unconfirmed. Test: ten lines |
| One line of a site is about 4 KB; one answer costs 1 to 2 ms | unmeasured. Test: milestone 0 |

## 17. What the unify layer has to give

Asked of it, in a change of its own (never as tasks added to another change):

1. The serve files in the run's one commit, so that no commit has tables without their shards.
2. A hash for each thing that changes only when what is shown or said of it changes (`row_hash` exists for rows;
   unconfirmed that it covers the cell's other values).
3. For each area file, its box, in the manifest; the serve step then needs no read to list parts.
4. The rules of `mode: request`, published as rows (name, fields, limit, and whether a claim of an anonymous reader
   counts, which is never so for a rule that spends money); the rule's name on each missing cell it covers; and a
   `request` table of claims that the reconciler reads.
5. The catalogue's licence and credit for each source at the same commit (published today as `catalog_source`).

What it already gives and this layer uses unchanged: the kind tables by area, sorted, with boxes; `cell` with
origin, confidence and counts; `statement`; `member`; the missing reasons; the order of choice; the vocabulary hash
in the manifest; one commit a run.

## 18. What exists, and what is kept

A data service runs today at `https://drksci.com/dossier/minetl/data/v1`, for the frozen pipeline's datasets
(`apps/minetl/src/data`, 831 lines; `docs/minetl/DELIVERY.md`). Read: DELIVERY.md in full; of the code, its file
list only.

| Of the running service | Kept | Not kept, and why |
|---|---|---|
| one module a route, and OpenAPI generated from the modules | yes, as the form of the new service (D168: a data service endpoint is one plug-in) | |
| the cache keyed by repository, commit and path, nothing purged; errors `no-store` | yes | |
| one client for the Hub, with a read-only token | yes | |
| files by commit, with range reads, through the Worker | | a link to the repository at the commit: D159, and the request allowance |
| `current`, editions, the KV pointer, the webhook, the cron backstop | | D174: a commit is the version; a pointer that expires needs no state |
| `/jobs` | | the `run` table |

| Decision | Says | Kept |
|---|---|---|
| D159 | no service is needed to query: the Hub's Parquet is the API; GIS files first; OGC API Features on the Worker only on evidence, over shards the run makes, after a CPU spike | all of it. The files stay the API for questions. The service is the case D159 foresaw, in the form it named |
| D167 | plain HTTP services described by OpenAPI; no MCP | all of it. Of its list: site detail, nearby and documents are items and `bbox`; requests are claims; files are links; query and aggregate are DuckDB on the client; search is later |
| D168 | everything is a catalogue file or one plug-in behind a fixed extension point | an endpoint is one route module; an operation is one catalogue file. Its "editions" invariant was overtaken by D174 |
| D171 | what rests on an ODbL source is published in its own dataset, with its credit | a shard is a table for this purpose: one whose values rest on such a source is written in that dataset, and every answer carries the credit. Unconfirmed how the rebuild's repository lays this out today |

**GraphQL beside "the files are the API".** They answer different questions and neither replaces the other: the
files answer any question, by anyone, with no service; the service answers the few named questions an application
asks on every view. GraphQL is the contract of those named questions and one way to send them. It is not a query
engine over the data, which D159 rules out and this design does not build. The proposed ADR records this.

| PARITY row | Today | Replaced by |
|---|---|---|
| O46, files by `current`, edition or commit, with range reads | the running Worker proxies files | links to the repository at a commit; `commit=` on every address. Editions are not needed (O45, D174) |
| O46, jobs | `/jobs` | the `run` table in the repository |
| O46, the Hub webhook | moves a KV pointer | not needed: the pointer expires |
| O47, pages at `/dossier/minetl` | pages inside minetl's Worker, from cards and a bundled snapshot | not minetl's: pages are a consumer. What they read (one site, sites in a box, documents of a site) is answered by sections 3 and 5 |
| row 22 | "needs a new change" | this change, when approved; the two rows are edited then |

The cutover and the deletion of `apps/minetl/src/data` are the owner's to start.

## 19. Not built first

Arbitrary GraphQL; search of our own; tiles and FlatGeobuf; any proxy of files; claims online (milestone 5); a mirror; formats other
than JSON; callbacks; tokens for reads; an SQL or aggregate endpoint; anything that knows an application.
