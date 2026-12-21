# Costs: metered services, limits and caching (D79)

**Rule (D79).** Anything expensive or metered is optimised and cached aggressively. Work that can
be done at build time is never done per request; nothing unchanged is fetched, computed, uploaded
or rendered twice. Every build session applies this to the service it touches and updates the
table below in the same pull request. No separate optimisation projects.

Limits in this file marked "verify" were written from memory on 2026-12-13 and have not been
checked against the provider's pricing page. Usage is "not measured" until someone reads the
provider's dashboard; nobody has yet.

## Services

> Scheduled work runs as Hugging Face Jobs (about $0.01 a run) once the token has `job.write`; until then the one workflow `minetl-ingest` runs on the owner's self-hosted runner (no metered minutes). Estimates are in [minetl/PIPELINE.md](minetl/PIPELINE.md) section 16. Each task updates this table in
> its own pull request (rule 7).

| Service | What is metered | Free allowance (verify) | Usage now | Caching in place | To build | Alert the owner can switch on |
|---|---|---|---|---|---|---|
| Cloudflare Workers (the minetl Worker `drksci-minetl-production` with its data service, and `drksci-prospect`; DELIVERY.md) | requests (100,000 a day for the whole account); CPU per request; Cron Triggers (5 an account) | Free plan: 100,000 requests a day, 10 ms CPU per request; static assets free; service-binding calls free while Workers Cache is off | not measured on the dashboard. Known fixed load: the atlas Job's pointer check, one `/current` request every 5 minutes from home-imac-01 (288 a day); the cron backstop, 96 runs a day (whether a Cron Trigger counts as a request is not verified). prospect's `hub` adapter calls `/current` over the binding at most once a minute per isolate, which costs no request | immutable content-addressed files in the Cache API (a Hub file is fetched once per data centre per commit); `current` views follow the pointer and need no purge; pages keyed by build and data commit (minetl) or build and atlas edition (prospect); misses and errors `no-store` | DL0 measurements: CPU per path, the account's daily count, Workers Cache against the Cache API | Cloudflare notification on Workers usage |
| Cloudflare KV `minetl-data` (the current-edition pointers; DELIVERY.md section 5) | reads, writes, deletes, lists; storage | Free: 100,000 reads, 1,000 writes a day; 1 GB | writes only when a pointer moves (one per dataset per edition, about 3 an edition) plus one per webhook delivery (`hook/<id>`, kept a day): a few to tens a day. Reads: one per isolate a minute (KV `cacheTtl` 60 s), plus the cron's 3 per run (288 a day) | each isolate keeps a pointer 60 s; a pointer that has not moved is not rewritten | n/a | none needed at this rate |
| Cloudflare R2 | storage, Class A and B operations | 10 GB-month, 1M A and 10M B a month | none: not used. Atlas editions go to the Hub dataset `drksci/prospect`, read through the data service | n/a | n/a | n/a |
| Hugging Face webhook (id `6b295b65fdb068b6a1104a63`, watching `drksci/minetl` and `drksci/prospect`, to `/dossier/minetl/data/v1/hooks/hub`) | triggers | 1,000 a day per webhook | one per push: a few per edition | replays ignored by `Webhook-Id` | n/a | n/a |
| Claude API (inference) | tokens in and out | none | zero; no inference runs yet | the AI port (D145, D161): results cached by input hash plus prompt and pipeline version; Message Batches and prompt caching; the cheapest adequate model; a hard per-run and monthly cap | the budget meter (EN1) | Anthropic Console: monthly spend limit and email alert |
| Claude API web search tool (`web_search_20260318`), proposed default search provider for enrichment discovery (PIPELINE 11.11, D135; not built) | searches, plus the tokens of the results | none | zero; nothing calls it | planned: results cached by query and provider; a query budget per site and per month (D133) | the provider interface, the cache and the budget ledger (EN1) | USD 10 per 1,000 searches, read from Anthropic's pricing documentation on 2026-12-21; the workspace spend limit in the Console |
| Claude API for enrichment (PIPELINE 11.20, D145; not built): Messages with structured outputs, Message Batches, prompt caching; Managed Agents for deep research | tokens in and out; batch requests at half price; cache writes at 1.25 times the input price and reads at 0.05 times (a tenth on Haiku 5.5); Managed Agents session time | none | zero; nothing calls it | planned: every call memoised on input hash, prompt version and model; batches for bulk steps; the system prompt and ontology cached; caps per level, run and month (D133); a session budget per deep-research site | the AI layer, the budget meter and one eval per task (EN1) | read 2026-12-21 from Anthropic's pricing page: Haiku 5.5 USD 0.10 / 0.50 per million tokens in / out for prompts up to 100,000 tokens (0.50 / 2.50 above), Sonnet 5.5 2 / 10, Opus 5.5 4 / 20; batches 50 %; Managed Agents session time USD 0.08 an hour plus tokens. Web fetch has no charge beyond tokens. The workspace spend limit in the Console |
| Queensland enrichment sources (EN1, DS1, GEO1: heritage register, SLQ and QSA CSVs, tenements, boundaries, place names, Wikidata SPARQL; the GSQ index belongs to the documents work) | requests to public hosts; no money | the shared polite client: one request at a time per host, a pause between | zero; 2026-12-22 first run: about 1,500 requests, 240 MB, plain requests only | probes before fetches; extraction memoised on the entry hash and probe, so a rerun in the same period fetches nothing; polygons fetched once and joined locally (no per-site query) | none | none needed |
| Model judgement of links (facet `discovery/link_judgement`, `infer`, adapter `session`) | tokens | none | zero: answered in a Claude Code session, recorded as `adapter: session`; the `batch` adapter is a stub until `ANTHROPIC_API_KEY` is set | answers memoised on (subject, input hash, prompt version); only links the rules could not settle by key are asked | the `batch` transport | Console spend limit |
| Inference by a Claude Code session, the `session` adapter (D161; not built) | none on the API: answered inside an agent session already in use | n/a | zero | testing only: evals, the first exemplar runs; results memoised, so the API adapter does not repeat them | EN1 | no API spend; session usage is within the owner's existing plan |
| Hugging Face Job `minetl-weather` (PIPELINE 11.18, D140; not built) | Job minutes on `cpu-basic` | none | zero | planned: eligible sites only; catchments and the cell index computed once; one grid read and one bulk gauge pull a day; no model run on a dry day; no publish on no change (D141) | WX1, which reports the eligible count and sites touched per day | estimate, not measured: a few minutes a day at $0.01 an hour is under USD 0.10 a month |
| Modelling libraries (PIPELINE 11.17, D139): pyflwdir, xarray-spatial, Landlab, LoopStructural, trimesh and others | none: open source, run in our own Jobs | n/a | not installed | n/a | each is added by the task that first uses it, with the Job image's size reported | none |
| Job `minetl-ingest` (S1.5), full run on the owner's iMac runner | CPU time on the owner's machine; no metered minutes | n/a | first full edition 2026-12-21.2: eight Queensland sources, 1.78 million harmonised and source rows; about 20 MB for the service sources, 2.3 MB openings, one 44.6 MB zip for the MINOCC database (the pinned copy, read from the ops bucket); extraction about 4 minutes in all; a repeat run fetches nothing (`unchanged`) | change detection by content hash and the memoised CocoIndex components; pinned inputs staged once; `home/` state kept in the private ops bucket | on `cpu-basic` the same run costs about $0.01 an hour; not run there yet, the token lacks `job.write` | none |
| Hugging Face | storage and bandwidth are free for public datasets; compute (Spaces hardware, Jobs) is paid | public dataset hosting free | none yet | none needed yet | upload only files whose content hash changed; one commit per release; no paid compute without a budget from the owner | none needed while no paid compute is used |
| Upstream source servers | not billed, but slow and shared | n/a | weekly Job | change detection by content hash (the shared HTTP client; these servers rarely send ETag or Last-Modified) | send If-None-Match or If-Modified-Since where a server does support it; one request at a time; honest User-Agent | n/a; minetl (`src/minetl/services/http.py`): one request at a time per host with a 0.5 s pause, backoff on 5xx, a metadata probe (one small request plus a count) before any fetch, a weak probe refetches once per cadence period, pages cached 12 h for resuming. MINOCC: 13 requests, about 19.6 MB a run |

## How it applies to planned builds

- **The Worker (DELIVERY.md):** content-addressed files are immutable; `current` views are short-lived; the
  slice reports Worker CPU per uncached request and the cache hit ratio. If the Free plan's limits are exceeded in
  steady state the numbers go to the owner, who switches plan.
- **Source fetchers:** unchanged sources are skipped by content hash; no new scheduled Job without a reason
  written in its definition.
- **Inferred values:** the funnel and cost per record are part of each facet's exit.
- **Imagery markup (BACKLOG MK1 to MK8, not built):** open scenes and DEM read once per area and kept as
  COGs; vision calls memoised by chip hash, model and prompt version, a coarse pass before any fine pass, the
  `session` adapter for the trial and the `batch` adapter after; MK2 records cost per km². Mapbox imagery is
  never an input (its terms forbid it), so it costs this stream nothing.

## Not done yet

Reading each provider's dashboard for real usage; verifying every allowance marked "verify";
switching on the alerts (owner actions, listed in the last column).
