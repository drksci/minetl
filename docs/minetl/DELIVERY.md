# minetl: delivery

**Status:** DL1 built and live, 2026-12-22 (section 12 is the flow as built and where it differs from
this design). DL0's measurements and DL3's shards are not done. Part of [ARCHITECTURE.md](ARCHITECTURE.md); it extends
section 11 (the Worker that reads the Hub) into a delivery layer that every consumer shares: the
minetl page, `prospect` (the atlas, repository `drksci/prospect`), `stope` (map and chat, designed in
`drksci/prospect`, not built) and outside users. Names follow
[IDENTIFIERS.md](IDENTIFIERS.md). Marks: [T] tested or read from the source on the date given,
[R] read in documentation on 2026-12-22, [U] not verified.

Owner's direction (2026-12-21): "consider / map out how to cache / efficiently deliver all of this
through CF and serve it up cached etc. under free tier". And the boundary: "minetl ideally stays
generic / separate from other dossiers, functioning as more of a data layer".

## 1. The rule this document applies

1. **minetl is the data layer and stays generic.** Nothing in minetl knows about prospect or stope.
   Whatever minetl adds for delivery (shards, tiles, indexes, a data service, an enrichment request
   interface) is keyed by URN and useful to any consumer.
2. **Presentation lives in the product; supporting data lives in minetl** (PLATFORM.md invariant 6).
   Which pages exist, their slugs, wording, themed collections and suggested links are computed by
   prospect's own build from a published edition, published to prospect's own dataset, and served
   through the same delivery layer as files. The data under them (places, distances, boundaries,
   indexes) is published by minetl.
3. **Jobs compute, the edge serves.** A Worker reads JSON, images and byte ranges. It never parses
   Parquet and never scans a table (D157). Every number a page shows was computed by a Job.
4. **Everything is addressed by commit.** A file fetched from the Hub is named by repository,
   commit sha and path, so it is immutable and cacheable for good. Only one small thing is mutable:
   the pointer that says which edition is current.
5. **Analysis is a backfill of the data layer** (owner, 2026-12-22): "most of the analysis or
   anything it does is equivalent to backfilling data / enrichment of sites on demand, unless
   bespoke to the request". A consumer that needs a site analysed asks minetl to run the facet
   (section 9); the result is published for everyone. Only request-specific synthesis stays with the
   consumer.
6. **Everything consumed is cached, with a stated key, lifetime and store** (owner, 2026-12-22).
   Section 6 is the table.

## 2. What was verified, and what was not

Cloudflare limits were read in Cloudflare's documentation on 2026-12-22 (the pages are named in the
table). Hugging Face behaviour was read in its documentation and observed with four anonymous header
requests against a public dataset on the same day.

| Fact | Value | Source | Mark |
|---|---|---|---|
| Workers Free: requests | 100,000 a day **per account**, reset at 00:00 UTC; over the limit Cloudflare returns error 1027; a route fails open (the Worker is bypassed) or closed, by a setting on the route | `workers/platform/limits` | [R] |
| Workers Free: CPU | 10 ms per HTTP request and per Cron Trigger; waiting on `fetch`, KV or D1 does not count; "each isolate has some built-in flexibility" for an infrequent overrun | same | [R] |
| Workers Free: other | 128 MB memory; 50 external subrequests and 1,000 subrequests to Cloudflare services per request; 6 simultaneous outgoing connections; 5 Cron Triggers per account; 100 Workers; Worker size 64 MiB | same; changelog 2026-02-11 | [R] |
| Static Assets | 20,000 files per Worker version and 25 MiB a file on Free; requests to static assets are free and unlimited, **unless Workers Cache is enabled on that Worker** | `workers/platform/limits`, `workers/static-assets/billing-and-limitations`, `workers/cache` | [R] |
| Workers Cache (`cache.enabled` in the Wrangler file) | a read-through cache in front of the Worker, tiered across Cloudflare's network; honours `Cache-Control`, `CDN-Cache-Control` and `Cache-Tag`; `stale-while-revalidate` works with `max-age` but not with `s-maxage`; a hit does not run the Worker and uses no CPU, **but is counted as a request**; with it enabled, static asset requests and service-binding calls are counted too; `ctx.cache.purge()` and `ctx.cache.invalidate()` by tag or path prefix, at the Free purge rate limits; the Worker version is part of the cache key unless `cross_version_cache` is set; needs Wrangler 4.69 or later (4.107 for `cross_version_cache`) | `workers/cache/*` | [R]; the documentation states no plan restriction, and AMA's Worker set it (tag `ama-final`) |
| Cache API (`caches.default`) | local to one data centre, not tiered, no request collapsing; 512 MB an object; 50 calls a request on Free, sharing the subrequest quota; the Worker runs on every request | `workers/platform/limits`, `workers/reference/how-the-cache-works` | [R] |
| KV Free | 100,000 reads, 1,000 writes, 1,000 deletes and 1,000 lists a day; 1 GB; one write a second to the same key | `kv/platform/limits` | [R] |
| R2 Free | 10 GB-month; 1 million Class A and 10 million Class B operations a month; no egress charge | `r2/pricing` | [R] |
| D1 Free | 5 million rows read and 100,000 rows written a day; 5 GB; 10 databases; over the limit queries fail until 00:00 UTC (enforced since 2026-09-01) | `d1/platform/pricing`, changelog | [R] |
| Durable Objects Free | SQLite-backed only; 100,000 requests and 13,000 GB-s a day; 5 GB | `durable-objects/platform/pricing` | [R] |
| Remote MCP on Workers | `createMcpHandler` from `agents/mcp/server` is stateless, Streamable HTTP, and needs no Durable Object; `McpAgent` is deprecated | `agents/model-context-protocol/*` | [R] |
| Workers AI Free | 10,000 neurons a day | `workers-ai/platform/pricing`, read by the research agent | [R] |
| Hub rate limits | per 5 minutes: anonymous (per IP) 3,000 resolver and 500 API requests; a free user's token 5,000 and 1,000; over the limit the answer is 429 with `RateLimit` headers | `huggingface.co/docs/hub/rate-limits` | [R]; the anonymous resolver header `q=3000;w=300` was observed [T] |
| Hub `resolve` | `/datasets/<repo>/resolve/<sha>/<path>` answers 307 or 302 even when pinned to a sha, to a cache or CDN host; the redirect itself is `no-store`; the CDN answers a range request with 206, sends `access-control-allow-origin: *`, and an ETag equal to the content hash | observed | [T] 2026-12-22, four requests |
| Hub webhooks | scopes `repo`, `repo.content`, `repo.config`, `discussion`; payload `event{action,scope}`, `repo{type,name,headSha,…}`, `updatedRefs[{ref,oldSha,newSha}]`; the secret arrives in `X-Webhook-Secret`; `Webhook-Id` identifies a delivery; non-2xx is retried; order is not guaranteed; 1,000 triggers a day per webhook | `huggingface.co/docs/hub/webhooks` | [R] |
| Hub buckets | mutable, not versioned, no commit pinning | `huggingface.co/docs/hub/storage-buckets` | [R]: a dataset repository, not a bucket, is the origin for anything delivered |

**Not verified, each to be measured by the first task that touches it (DL0):** this account's
present daily request count (the main site `drksci-site` and AMA's Worker share the 100,000);
CPU per request of the Worker's real paths; whether Workers Cache treats a query string as part of
the key; Hub rate limits as seen from Cloudflare's shared egress addresses; whether Cron Trigger
runs count against the daily request limit; `cdn-cache-control` behaviour in Workers Cache beyond
what its configuration page states.

## 3. Shape

```mermaid
flowchart LR
  subgraph HF[Hugging Face: the origin]
    R1[(drksci/minetl: editions, cards, shards)]
    R2[(drksci/minetl-sources, -documents, …)]
    R3[(drksci/prospect: atlas pages, built by prospect)]
  end
  J[minetl Jobs] -->|edition| R1 & R2
  PJ[prospect atlas build] -->|reads an edition| R1
  PJ --> R3
  R1 & R3 -. webhook on push .-> DS
  subgraph CF[Cloudflare, one account, free plan]
    DS[Worker drksci-minetl: pages + data service<br/>Workers Cache, KV pointer]
    PW[Worker drksci-prospect: SSR + static assets]
    SW[Worker drksci-stope: later]
  end
  DS -->|sha-pinned reads, once per file| HF
  PW -->|service binding| DS
  SW -->|service binding| DS
  B[Browsers, crawlers, QGIS, agents] --> PW & DS & SW
  B -. large files by range, direct .-> HF
```

**One shared microservice: the data service.** It is a second face of the existing Worker
`drksci-minetl` (D157, and D159's "one Worker, not two"), in this repository at
`apps/minetl/src/data/`. It is a caching reader of sha-pinned Hub files for an allow-list of
`drksci/*` repositories, plus the current-edition pointer, the webhook and, later, the query and
enrichment-request endpoints. It has three ways in:

| Way in | For | Cost in requests |
|---|---|---|
| `https://drksci.com/dossier/minetl/data/v1/…` | browsers, outside users, agents | one a call |
| a service binding to the named entrypoint `DataService` | `drksci-prospect`, `drksci-stope` (same account) | none while Workers Cache is off on the data Worker; one a call when it is on (section 5) |
| the Worker's own pages | `/dossier/minetl` | the page's own request |

**Why inside the minetl Worker and not a new one.** The page and the service share all of it: the
pointer, the Hub reader, the cache rules, the webhook. The daily request limit is per account, so a
second Worker buys no quota. If it is ever split out, the service is one folder with no import from
the page code; an import-graph test holds that.

**Why not a shared library in each consumer.** Three Workers each reading the Hub would hold three
pointers, three caches and three sets of rate-limit behaviour. One service means a file is fetched
from the Hub once.

**Types across repositories.** Every delivered JSON artefact has a JSON Schema published in the
edition (`schemas/<name>.schema.json`). A consumer generates its types from the schema; there is no
shared npm package to version.

## 4. What is precomputed, and what the edge does

| Thing | Made by | Shape | Read by the edge as |
|---|---|---|---|
| Edition manifest and `editions/current.json` | `minetl-ingest` | JSON; per repository the **commit sha**, and per file its path, size and sha256; schema versions | the pointer; nothing else is mutable |
| Card data (`cards/<urn>.json`) | the Job (architecture 12) | JSON, one a thing | one fetch a page |
| **Site cards** `cards/sites/<bucket>.json` | the Job | JSON array of full site records (values, provenance, licences, attribution), bucketed by the three characters after the id's prefix read as base32, modulo `n` from `cards/sites/index.json` (AMA's proven scheme: 4,831 shards, largest 250 KB) | one fetch and one small parse for any site by id |
| **Points** `points/<country>.json` and `points/<country>/<admin1>.json` | the Job | compact arrays: id, lon, lat (5 decimals), and indexes into small dictionaries for kind, status, primary commodity, size class, realm | one file; a web map draws every site from it with client-side clustering. Queensland is 22,090 points [T, AMA's table at tag `ama-final`], about 0.3 MB compressed; all of Australia is 136,376 |
| **Aggregates** `aggregates/<dimension>.json` and `aggregates/<a>-by-<b>.json` | the Job | counts by ontology term, by `admin1`, and pairs | one fetch; no counting at the edge |
| **Name index** `index/names/<prefix>.json` | the Job | per two-character prefix of a folded name token: id, name, alternate names, `admin1`, kind | one or two fetches a search; ranking of at most a few hundred rows |
| **Grid index** `index/grid/<z>/<x>-<y>.json` | the Job | per cell of a fixed grid (zoom 7 first): compact site rows | a bounding box or a radius is at most a handful of cells |
| FlatGeobuf beside each spatial table (API1, D159) | the Job | one file with its own spatial index | not read by the Worker; GIS clients range-read it from the Hub |
| PMTiles `tiles/<layer>.pmtiles` | the Job, **only when a layer needs tiles** (lines, polygons, or more points than one file carries well) | one archive | range reads, by the browser direct from the Hub's CDN where possible; a `{z}/{x}/{y}` endpoint on the data service only if a client cannot range-read |
| SVG visuals under `assets/` | the Job | static | passed through |
| Rendering HTML, choosing which shard, ranking a few hundred search rows, checking a webhook, moving the pointer | **the edge** | | well under 10 ms |
| Filtering or sorting a whole table, joins, geometry, drive time, anything over Parquet | **never the edge on the free plan**: a Job precomputes it, or a later query service does it in D1 (section 10) | | |

Points instead of tiles is the first choice because it is simpler and costs no Worker requests per
tile: AMA's explorer already draws all of Australia from one points file. D159's "PMTiles when a map
first needs them" stands.

All of the above is generic. A consumer's own derived pages (prospect's atlas) are files in the
consumer's own dataset, with the same manifest form, served by the same routes.

## 5. Requests, keys and invalidation

**Routes of the data service** (under `/dossier/minetl/data/v1`):

| Route | Answers | Cache headers |
|---|---|---|
| `/current` | `{dataset → {edition, sha}}` for every allowed repository | `max-age=60, stale-while-revalidate=3600`, tag `pointer` |
| `/<dataset>/@<edition>/<path>` and `/<dataset>/sha/<sha>/<path>` | the file, streamed from the Hub at that commit | `public, max-age=31536000, immutable`; ETag is the file's sha256 from the manifest |
| `/<dataset>/current/<path>` | the same file at the current edition, served directly (no redirect: a redirect would cost a second request) | `max-age=60, stale-while-revalidate=86400`, tags `current`, `<dataset>` |
| `/jobs` | how the last scheduled edition run ended: `status/jobs.json` (`outcome`, `edition`, `reason`, `trigger`, `seconds`, and the last 20 `runs`) at the head of the `status` branch of `drksci/minetl`, asked once a minute per isolate; 404 before the first run | `max-age=60, stale-while-revalidate=86400` |
| `/blobs/<sha256>.<ext>` | a content-addressed public file (dossier figure, plan sheet) of the blob store `drksci/minetl-documents` (`blobs` in `publish.yaml`; path `blobs/<aa>/<sha256>.<ext>`, `layout.blob_path`), read at the store's head commit (asked once a minute per isolate). No edition publish touches the store; `minetl blobs-push` adds what it lacks and checks every file answers 200 here before a consumer cites it | `public, max-age=31536000, immutable`; a miss is `no-store` |
| `/sites/<id>` | one site card, cut from its bucket | as `current`, or immutable with `@<edition>` |
| `/hooks/hub` (POST) | checks `X-Webhook-Secret` in constant time, ignores a repeated `Webhook-Id`, reads the new `editions/current.json` at `headSha`, writes the pointer, purges the tags `pointer` and `current` | `no-store` |
| later: `/search`, `/nearby`, `/requests` | sections 9 and 10 | keyed by normalised query and edition |

`<dataset>` is the URN id of an allowed dataset (`registry`, `sources`, later `documents`, …) or an
allowed consumer dataset (`prospect`). An unknown dataset, a path outside the manifest, or a path
the gate marked `withheld` is a 404 with `no-store` (AMA's incident R4: a cached miss).

**The pointer.** One KV key per dataset, `current/<dataset>`, holding edition id, commit sha and
manifest hash. KV is global, so a webhook handled in one data centre moves the pointer everywhere
within KV's propagation time (about a minute). Each isolate keeps the value for 60 seconds, so KV
reads are a small fraction of requests. This settles architecture section 11's open point ("KV only
if the Cache API proves not to hold the current-commit entry reliably"): the Cache API is local to
a data centre [R], so it cannot hold a pointer a webhook must move. **Backstop:** a Cron Trigger
every 15 minutes re-reads `editions/current.json` from the Hub and moves the pointer if the webhook
was lost. A `held` edition never becomes current (D117), so the pointer never moves to it.
**Rollback:** `wrangler kv key put` from the owner's machine sets the pointer to an earlier edition;
every file of that edition is still immutable on the Hub.

**Which cache.** Workers Cache is the HTTP cache for the data service's file routes: it is tiered,
so a file is fetched from the Hub about once per edition for the whole network instead of once per
data centre, and a hit uses no CPU. `cross_version_cache` is on for the data routes, because their
keys are content-addressed and a deploy must not empty them. Its price is that every request to
that Worker counts, cached or not, including calls over a service binding. Section 7 budgets for
it, and DL0 measures the alternative (Workers Cache off, Cache API inside the Worker, binding calls
free) before DL1 is built. The pages of `/dossier/minetl` keep the commit in their cache key as
D157 says.

**Reading the Hub.** `fetch` of `https://huggingface.co/datasets/<repo>/resolve/<sha>/<path>`,
following the redirect: two external subrequests a file [T], of the 50 allowed. A page needs at
most three files. The Worker sends a read-only fine-grained Hub token held as a Worker secret, as
its rate-limit identity: anonymous limits are per IP and a Worker's egress addresses are shared
with other Cloudflare customers [U], while a free account's token has its own 5,000 resolver
requests per 5 minutes [R]. This amends architecture 8's "reads the Hub without a token": the token
can read public repositories only, and everything stays readable without one.

**Large files go around the Worker.** A browser or QGIS reading a PMTiles archive, a FlatGeobuf or
Parquet by range goes to the Hub directly: the CDN allows cross-origin range requests [T]. Each
range read costs the reader one resolver request against their own address's limit, and costs this
account nothing. The data service publishes the sha-pinned Hub URL for each such file in `/current`.

## 6. Caches: what is kept, where, under what key, for how long

| Consumed thing | Store | Key | Lifetime and invalidation |
|---|---|---|---|
| A Hub file at a commit | Workers Cache (tiered); the browser | dataset, sha, path | a year, immutable; never invalidated |
| "Current" views of a file | Workers Cache | dataset, `current`, path | 60 s fresh, a day stale-while-revalidate; purged by tag on the webhook |
| The pointer | KV; 60 s in each isolate | `current/<dataset>` | moved by the webhook; re-checked by cron every 15 minutes |
| Parsed manifests and the last few parsed shards | isolate memory (an LRU of 8, as AMA's handler) | sha, path | the isolate's life |
| A rendered minetl page | Cache API; the browser | build, path and data commit (D157) | 5 minutes in the Worker; the browser is told `no-cache` and revalidates on the document's hash. An open tab asks `/dossier/minetl/_version` (`no-store`); it takes new data at its next navigation, and a new build also by a reload once idle (never while someone types, a dialog is open or anything is full screen) (`apps/minetl/src/lib/release.ts`); hashed built files are immutable |
| A search or nearby answer (later) | Workers Cache | route, normalised query (sorted keys, folded case, rounded coordinates), edition | immutable per edition |
| A request (section 9) | the request record itself | hash of kind, targets, params, handler version and input edition | idempotent for good: the same request is the same record |
| A facet's result | the published edition; CocoIndex's memo (architecture 4) | input hash, facet version, model | until an input or the version changes |
| Model calls inside facets | the Batch contract's `custom_id` (URN, input hash, prompt version, D161) | | nothing is asked twice |
| Upstream documents, imagery and LiDAR | the raw layer and the originals bucket, by sha256 (D149) | content hash | for good; fetched once |
| Webhook deliveries | KV, `hook/<Webhook-Id>` | the id | a day, to ignore repeats |

**Privacy.** No cache above holds anything about a person. Keys are built from data identifiers and
normalised query parameters only. The data service keeps no request log beyond Cloudflare's own
aggregate metrics, sets no cookie, and does not record addresses. A consumer that caches model
output keeps to its own rules (stope's are in its design); the shared layer holds data-derived
results only.

## 7. Budget, in numbers

The limit that binds is **100,000 requests a day for the whole account** [R]. The main site, AMA's
Worker, the minetl page, prospect and stope all draw on it. What the account uses today is not
known [U]: DL0 reads it from the dashboard before any allocation is fixed.

| Consumer | Daily allowance (proposed) | What a unit costs |
|---|---|---|
| Main site and AMA (existing) | 15,000 | unknown until measured |
| minetl page and outside users of the data service | 10,000 | 1 a page or file |
| prospect | 60,000 | 1 an HTML page; first visit about 7 more for scripts and styles if Workers Cache is on for that Worker (0 if off); 1 a client navigation; an uncached render adds 1 to 3 data-service calls |
| stope (later) | 10,000 | a chat turn is a handful |
| Headroom | 5,000 | |

So prospect's allowance is about 60,000 crawler page fetches a day, or about 5,000 human sessions
of four pages, or a mix. A crawler that fetches every indexable Queensland page once is a day's
allowance at most; `Crawl-delay` is not honoured by all, so the prospect Worker answers 429 with
`Retry-After` to any single client over a per-minute ceiling once the day's count passes 80%.

| Other limit | Expected use | Headroom |
|---|---|---|
| CPU 10 ms | data service: a cache hit 0 ms; a miss streams the body, under 2 ms; `/sites/<id>` parses one bucket of at most 256 KB, about 1 to 2 ms [U, DL0 measures] | large |
| Subrequests 50 | at most 3 files a page, 2 each | large |
| Hub resolver requests | one per file per edition, network-wide, plus refetches after eviction; a whole edition's delivered files are a few thousand; the limit is 5,000 per 5 minutes with a token | large; a cold start after a purge is spread by serving stale |
| KV | reads: one per isolate a minute, a few thousand a day; writes: one or two an edition plus one a webhook delivery | of 100,000 and 1,000 |
| Cron Triggers | 1 of 5 | |
| Hub webhooks | one a push; a few a week | of 1,000 a day |
| Money | none. Cloudflare free plan; the Hub's public storage. If the day's requests or the CPU limit are exceeded in steady state, the only step is Workers Paid at USD 5 a month (10 million requests, 30 million CPU ms): the owner's decision, already foreseen for AMA in D78 | |

## 8. Failure modes

| Failure | What happens | What a reader sees |
|---|---|---|
| The Hub is down or slow | cached immutable files keep serving; `current` views serve stale for up to a day; an uncached file fails | pages already seen keep working; a new one gets a 503 with `Retry-After`, and D157's "stale since" banner on rendered pages |
| The Hub answers 429 | the data service stops fetching for the `Retry-After` time (a flag in isolate memory and a short KV key), serves stale | as above |
| A webhook is lost or arrives out of order | cron moves the pointer within 15 minutes; an older `headSha` than the pointer's edition is ignored (edition ids order) | the new edition shows up to 15 minutes late |
| A forged webhook | secret compared in constant time; the body is never trusted: the Worker re-reads `editions/current.json` from the Hub at the named commit | nothing |
| A bad edition | the Job marks it `held` and it never becomes current; if one slips through, the owner sets the pointer back | the last good edition |
| KV is unavailable | the isolate's last value, then the baked-in fallback: resolve `current` by one Hub API call for the default branch head | a little latency |
| The daily request limit is reached | error 1027. The data and page routes are set to **fail closed**, so the main site's 404 is not shown in their place; static assets of a Worker without Workers Cache keep serving | an error page until 00:00 UTC. The 80% throttle above makes this rare |
| CPU limit exceeded on a request | error 1102 for that request | one failed page; the run record of DL6 counts them |
| A deploy empties the page cache | by design only for rendered pages; data routes use `cross_version_cache` | first views re-render |
| A cached miss | never cached: every 404 and 5xx is `no-store` | |
| A crawler loop over query strings | unknown parameters are dropped before the cache key where the platform allows it [U], else the route answers 301 to the bare URL | |
| A file is withdrawn by the gate | it leaves the next manifest; the unversioned route answers 410 with the reason; versioned routes keep serving the old edition unless the gate marks the withdrawal retroactive, in which case its path is put on a deny-list in KV | 410 |

## 9. Analysis on demand is a request to the data layer

This section amends D132 (on-demand enrichment "by the owner … with no public API") only as far as
a **generic, authenticated request interface**: a consumer may ask for what the owner could already
ask for, inside a budget the owner sets. It is proposed here and built late (OD1), so nothing in
slice 1 waits on it.

**The request** is the one request mechanism of [PLATFORM.md](PLATFORM.md) section 3.6: a `kind`
(the handler), `targets` (URNs), `params`, `budget_usd` and `dry_run`. Enrichment is the kind
`facet.run`; a document, a rendition or a backfill is another kind through the same route. The
record is `urn:minetl:request:<hash>`, the same for anyone who asks the same thing. A dry run
answers with an estimate (cost; latency `instant`, `minutes` or `long`; `known` when the result
already exists). States: `queued`, `running`, `succeeded`, `failed`, `held` (budget, licence or
approval: it waits for a person), `cancelled`. The record carries progress, usage and the URNs of
its results.

**How it runs.** The Worker writes the record to `minetl-ops/requests/<hash>.json` (the request file
D132 already names) with a token that can write only that path, and starts `minetl-enrich` for it
through the Hub's Jobs API [U: the call and its permissions]. The Job runs the named facets through
the ordinary runner: memoised, budgeted, evaluated, gated. Values come out `derived` or `inferred`
with provenance and confidence, in a new edition (`<date>.<n>`), and the webhook moves the pointer.
A value whose eval does not pass, or that the gate withholds, is not published; the request's
results say which and why. Nothing is ever returned to the requester that is not also published.

**Reading progress.** `GET /requests/<hash>` (cached 5 s) and `GET /requests/<hash>/events` as
server-sent events fed by the Job's run record, so a chat can show "being researched now".

**Who may ask, and how much.** A bearer token per consumer, held as that consumer's Worker secret.
Per consumer: requests a minute, and a monthly on-demand budget in `catalog/minetl/budgets.yaml`
(D133 already separates the on-demand budget). A request over what is left is `held` with the
figure. No anonymous requests. A human in the consumer's interface confirms any request whose
estimate is not zero; that rule is the consumer's to enforce and the budget is minetl's.

**The data service surface** (OD1; spec only until DL1 builds the Worker). `POST /requests` answers `202` with
`Location: /requests/<id>` (AIP-151; `Prefer: respond-async`, or `Prefer: wait=<s>` to wait); a dry run (`?dry_run=true`) returns the estimate
and stores nothing; a repeat of the same request returns the existing record (the hash is the key). `GET /requests/<id>`
polls; `GET /requests/<id>/events` streams the same state as server-sent events; a request may carry a `callback` that is
sent HMAC-SHA256-signed (`X-Minetl-Signature`) through the same HTTP client. `GET /documents/<urn>` answers `200` with the
stored bytes, or `303` to a rendition, or `202` with the request that will fetch it; `Accept` or `?format=` picks the
rendition (`text/plain`, `text/markdown`, `application/json` for documents; JSON, CSV, Parquet for tables), `406` names what
exists, and available renditions are linked. Responses carry `traceparent`, `Server-Timing` and `X-Minetl-Cost` (this
request's cost, `0` for a cached one). The published `requests` index (`index/requests.parquet`) lists requests per target
URN and never names a consumer. The ledger behind the cost is private.

**What stays with the consumer.** Ranking for one person's criteria, an itinerary, a comparison
narrative, an answer that combines sites. That is synthesis over published values and is cached by
the consumer.

## 10. Later faces of the same service

| Face | When | Note |
|---|---|---|
| `/search`, `/nearby`, `/sites/<id>` over the precomputed indexes | with DL3 | no engine; shards only |
| OGC API Features Core (API2, D159) | only if a consumer needs it | served from the grid and card shards |
| A query engine: the registry in D1, loaded per edition, indexed for facet, bounding-box and ordered queries | when stope is approved, after a spike | D1's CPU is not the Worker's; the binding limit is 5 million rows read a day, so every query must be indexed and capped. Loading 136,376 rows with indexes exceeds 100,000 rows written a day, so the first load is a `wrangler d1 import` from the owner's machine or spread over days [U] |
| `/query` and `/aggregate` over the query engine, described by an OpenAPI document at `/dossier/minetl/data/v1/openapi.json` | with the query engine | plain HTTP for any consumer. minetl serves no MCP: stope's own MCP server wraps these endpoints as its tools (D167) |

## 11. Decisions proposed by this document

To be numbered by the lead when this is merged (the next free numbers follow D163).

| Proposed | Replaces or amends |
|---|---|
| **The delivery layer is the data service on the `drksci-minetl` Worker**: an allow-listed, caching reader of sha-pinned Hub files, with a KV pointer, a webhook, a cron backstop and a service-binding entrypoint; consumers do not read the Hub themselves | extends D157, D159 |
| **The current-edition pointer lives in KV**, not the Cache API | settles architecture 11's open point |
| **The Worker reads the Hub with a read-only token** as its rate-limit identity | amends architecture 8 ("without a token") |
| **Jobs publish generic delivery shards**: site cards by id bucket, points, aggregates, name and grid indexes, each with a JSON Schema; PMTiles only when a layer needs tiles | extends D159 |
| **Consumers' derived datasets are served by the same service** through the allow-list, and are never computed by minetl | the owner's boundary, 2026-12-22 |
| **On-demand enrichment has a generic, authenticated request interface with idempotent requests, an estimate before any spend, and per-consumer budgets** | amends D132 and D61 for this interface only |
| **Workers Cache for file routes, with `cross_version_cache`**, subject to DL0's measurement against the Cache API | extends D157 |

### Request outputs → next edition

An on-demand request that writes a request-only derived table (today `derived/terrain/site-scene-enhanced`, the model-derived
3D workings) leaves it under the request's working root. `minetl results-push --root <root> --table <table urn> --request
<request urn> --facet <facet id>` sends that file and one manifest to the blob store `drksci/minetl-documents` in one
commit, idempotently (the same bytes write nothing). Paths are built only by `publish/layout.py`:
`results/<table folder>/<request id>.parquet` (for example `results/facets/terrain/site-scene-enhanced/<id>.parquet`) and
`results/manifests/<table folder>/<request id>.json`, one per table a request wrote (request URN, facet id, table URN, site ids, sha256, created_at). `is_managed`
excludes `results/`, and the blob store is no edition dataset, so no edition publish lists, rewrites or deletes them.

The Job declares the tables to read in `results:` of `catalog/minetl/publish.yaml`. Before the facets stage it reads
every manifest of each table, keeps the newest row of each `site_id` across requests (by `created_at`), and writes the
merge at the table's root path in its home, where the facet reads it as an optional input. The run notes say how many sites
came from how many requests. Request outputs reach an edition's tables through a facet that reads them, or, for a table
also listed in `results.publish`, as themselves: the Job publishes the merged file as `urn:minetl:table:<table>` in
`drksci/minetl-derived`, resting on every published source, and publishes nothing for it while no request has output.
Today that is `derived/dossier/site-dossier` (`facets/dossier/site-dossier/`, one row a site: `site_id`, `schema`
`minetl.site_dossier/1`, `sections`, `document` as JSON text, and the runner's stamps), which the atlas reads.

## 12. The flow as built (2026-12-22)

The edition Job starts only from the scheduled job on home-imac-01 (ARCHITECTURE.md section 6.1): a merge to main that changes data, a
request-results push, or six hours passing. **Never start `minetl job ingest` by hand to publish**; merge to main or
push request results instead. A status commit goes to the `status` branch, so it moves no pointer.

```mermaid
sequenceDiagram
  autonumber
  participant J as minetl edition Job (home-imac-01)
  participant H as Hub drksci/minetl, drksci/minetl-sources
  participant W as drksci-minetl-production (data service)
  participant K as KV minetl-data
  participant P as drksci-prospect
  participant A as atlas Job (home-imac-01, launchd 5 min)
  participant HP as Hub drksci/prospect
  J->>H: files of both repositories, then editions/current.json last (the edition event)
  H-->>W: webhook POST /data/v1/hooks/hub (secret, Webhook-Id)
  Note over W: cron */15 re-reads the same file if a delivery is lost
  W->>H: head commit, editions/current.json at the head
  W->>K: current/registry, current/sources (only if moved)
  Note over W: pages key their cache by the data commit: the next view renders the new edition
  A->>W: GET /data/v1/current (pointer), editions/<ed>.json (manifest)
  A->>H: contract tables by sha-pinned URL (around the Worker)
  A->>HP: one commit: atlas files, editions/<ed+aN>.json, editions/current.json
  HP-->>W: webhook: current/prospect moves
  P->>W: DATA binding: /current once a minute, then prospect/sha/<sha>/<path>
  Note over P: the atlas edition is in the page cache key: new pages with no deploy
```

As built, in `apps/minetl/src/data/` (route modules under `routes/`; the table, OpenAPI document at
`/dossier/minetl/data/v1/openapi.json` and the `DataService` methods are generated from them):

- **Routes:** `/current`, `/jobs`, `/<dataset>/current/<path>`, `/<dataset>/sha/<sha>/<path>`,
  `/<dataset>/@<edition>/<path>`, `POST /hooks/hub`, `/openapi.json`. The allow-list is the Worker
  variable `DATA_DATASETS`: `registry` (`drksci/minetl`), `sources` (`drksci/minetl-sources`, whose
  commit the registry's `editions/current.json` names) and `prospect` (`drksci/prospect`). `/sites/<id>`
  waits for DL3's shards.
- **Pointer:** `editions/current.json` is read at the repository's **head**, not at the payload's
  `headSha`. The body only names the repository, so a forged, repeated or out-of-order delivery
  cannot move a pointer backwards, and a pointer never moves to an older edition. For the publishing
  repository the pointer's sha is the head commit (it holds the files, the cards and `current.json`).
  For a repository whose files are published elsewhere, the sha comes from `commits`. KV is written
  only when a pointer moves. **Rollback** is `wrangler kv key put current/<dataset>` with
  `"pinned": true`; the webhook and the cron then leave that pointer alone until the key is put back
  without the flag.
- **Webhook:** id `6b295b65fdb068b6a1104a63`. It watches every repository of `drksci`, so a consumer
  dataset created later (`drksci/prospect`) is covered without editing the webhook. Repositories that
  are not on the allow-list get a 202 and nothing else happens.
- **Which cache:** the Cache API (`caches.default`), not Workers Cache, pending DL0. Files are keyed by
  repository, sha and path, and a `current` view looks up the same immutable entry through the
  pointer, so a moved pointer is visible at once and **nothing is purged**. Service-binding calls stay
  free. The pages of `/dossier/minetl` key their cache by build and data commit.
- **Dossier pages:** the status manifest overlays source and dataset statuses. The index lists every
  table of the edition card. Any URN the edition has a card for and the bundle has no page for
  (a new source, table, enrichment or the edition itself) renders through one generic card page and
  is added to the sitemap.
- **Not built:** the read-only Hub token (the Worker reads anonymously; `HF_TOKEN` is optional); the
  80% throttle and fail-closed routes; manifest membership as the file gate (cards and status files
  are not in the edition manifest's `files` yet, DL2, so a path is served if the Hub has it at that
  commit); `/sites`, `/search`, `/nearby`.
