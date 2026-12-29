# Proposed ADR: the serve layer beside "the files are the API"

**Status:** proposed with the change `serve-layer`, 2026-12-29. Not accepted. Its number is given by the lead at the
merge.

**Context.** Five things already speak of how minetl's data is read, and they have to hold together:

- D159: no service is needed to query minetl; the Hub's Parquet is the API. OGC API Features on a Worker only on
  evidence that a consumer needs it, over shards the run makes, after a spike on CPU.
- D167 and D168: minetl exposes plain HTTP services described by OpenAPI, each endpoint one plug-in; the MCP is a
  consumer's.
- D171: what rests on an ODbL source is published in its own dataset with its credit.
- A data service runs today for the frozen pipeline (`apps/minetl/src/data`, `docs/minetl/DELIVERY.md`): files by
  commit through a Worker, a pointer in KV moved by a webhook, editions.
- The owner's direction of 22 December 2026: GraphQL's interfaces and modifiers as the contract and the transport,
  named operations first, a live server only when a consumer asks.

**Decision.**

1. **The files stay the API** for any question, by anyone, with no service (D159, unchanged). The service has no
   query engine, no SQL and no arbitrary GraphQL.
2. **The serve layer is the service D159 foresaw:** OGC API Features Core over shards the run writes into the same
   commit, built only after the CPU of one answer is measured. Applications that show a site on every view are the
   consumer that needs it.
3. **GraphQL is the contract of the named questions, and one way to send them.** Its schema is generated from the
   vocabulary and published in every commit. Operations are catalogue files, validated at build, sent by name with
   `GET`. It is a second print of the same shards, not a second source of answers.
4. **Kept of the running service:** one module a route with OpenAPI generated from the modules (D168), the cache
   keyed by commit and path with nothing purged, the Hub client with a read-only token.
   **Not kept:** the proxy of files (links to the repository instead), editions, the KV pointer, the webhook and `/jobs`
   (D174: a commit is the version). Nothing is kept as an alias.
5. **A shard is a table for D171:** credit and licence travel in every answer, and a shard that rests on an ODbL
   source is written where its table is.
6. **A read answers at once and may leave a claim** where a rule allows it (ADR 0007). The claim's key is the cell.
   An anonymous claim never starts paid work.

**What is ours.** The shard layout (plain JSON lines chosen by a hash of the id), the filter of what a caller
accepts, and the claim. Everything else is a standard or a library: OGC API Features, OpenAPI, GraphQL Yoga with
persisted operations, Hono, the platform's two caches.

**Alternatives.** REST only (the owner asked for GraphQL, and one operation a view is a quarter of the requests).
GraphQL only (GIS programs read OGC with no code). An arbitrary GraphQL or SQL endpoint (D159; uncacheable; CPU).
Keeping the file proxy (spends the request allowance on bytes the repository serves). Packs with a byte index in place of
shards (a format of ours; named for kinds past a million things).

**Consequences.** Two faces to keep in step, held by one set of contract vectors. An application's ad hoc question
is not answered by the service. The service's limits are the free plan's: 100,000 requests a day for the account,
after which the owner switches plan or readers go to the files.
