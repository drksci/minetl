# Costs: metered services, limits and caching (D79)

**Rule (D79).** Anything expensive or metered is optimised and cached aggressively. Work that can
be done at build time is never done per request; nothing unchanged is fetched, computed, uploaded
or rendered twice. Every build session applies this to the service it touches and updates the
table below in the same pull request. No separate optimisation projects.

Limits in this file marked "verify" were written from memory on 2026-12-13 and have not been
checked against the provider's pricing page. Usage is "not measured" until someone reads the
provider's dashboard; nobody has yet.

## Services

| Service | What is metered | Free allowance (verify) | Usage now | Caching in place | To build | Alert the owner can switch on |
|---|---|---|---|---|---|---|
| Cloudflare Workers (site) | requests; CPU per request | Free plan: 100,000 requests a day, 10 ms CPU per request; static asset requests are free and unlimited | not measured; the landing page, the explorer and its data are static assets, so Worker CPU is zero; the Worker runs only for a path that is no file (a 404) | `_headers` from `ama.pages` (slice 1): the built app's files are content-hashed and immutable for a year; data files five minutes with a day's stale-while-revalidate; `index.json`, `sources.json`, the landing page and the explorer page revalidate. The landing page is a static file, so a visit runs no Worker code. The explorer's own JS and CSS are served unchanged and not hashed (default revalidation) | hashed names for the explorer's JS and CSS (slice 3); pre-render site pages at build (SPEC-APP slice 2); Worker-rendered pages in the Cache API keyed by edition with stale-while-revalidate; VIP routes are the only per-request work | Cloudflare dashboard: Workers usage notification |
| Mapbox | map loads (one per map initialisation), geocoding requests, static image requests | GL JS: 50,000 map loads a month; geocoding: 100,000 requests a month | not measured | one map instance per page; MapLibre fallback when no token | never re-create the map or reload the style on a filter, theme or panel change; place search for the smart search box uses a gazetteer file we publish, not the geocoding API; static thumbnails generated once per edition and served from our assets | Mapbox account: usage alert emails; token stays URL-restricted |
| Claude API (inference) | tokens in and out | none | zero; no inference runs yet | none yet | deterministic filters first (D49, D53); results cached by input hash plus prompt and pipeline version; Batch API and prompt caching for pipeline runs; cheapest adequate model; per-run limit and a hard monthly cap in the pipeline; chat (slice 6): per-person and global daily caps checked before each call, cached system prompt and tool definitions | Anthropic Console: monthly spend limit and email alert |
| Hugging Face | storage and bandwidth are free for public datasets; compute (Spaces hardware, Jobs) is paid | public dataset hosting free | one small fixture (`hf-slice.yml`) | none needed yet | upload only files whose content hash changed; one commit per release; no paid compute without a budget from the owner | none needed while no paid compute is used |
| GitHub Actions | runner minutes (private repository) | 2,000 minutes a month on the Free plan | not measured | `uv` cache and Playwright browser cache in `ci.yml`; `raw/` and the CocoIndex state cached together in `sync.yml`; weekly schedule, no polling | skip a source whose upstream count and content hash are unchanged; conditional requests where the server supports them; path filters so docs-only pull requests skip the browser job | GitHub: Actions spending limit (default is zero overage) and usage email |
| Upstream source servers | not billed, but slow and shared | n/a | weekly sync | change detection by content hash (`src/ama/fetch.py`; these servers rarely send ETag or Last-Modified) | send If-None-Match or If-Modified-Since where a server does support it; one request at a time; honest User-Agent | n/a |

## How it applies to planned builds

- **SPEC-APP slice 1:** asset URLs carry a content hash and are served immutable; the landing page
  is static.
- **SPEC-APP slice 2 (a page per site):** pages are pre-rendered or cached at the edge by edition;
  the slice reports Worker CPU per uncached render and the cache hit ratio on the preview. If the
  Free plan's CPU limit is exceeded on uncached renders, the numbers go to the owner, who switches
  plan.
- **SPEC-APP slice 6 (chat):** caps before every call, prompt caching on, cost per question
  recorded from the API's usage fields.
- **Explorer releases:** one map instance, no style reloads; any new place lookup uses our own
  gazetteer file.
- **Track A fetchers:** unchanged sources are skipped; no new scheduled workflow without a reason
  written in the workflow file.
- **Inferred values (SPEC-UOD U-last):** the funnel and cost per record are part of the exit.

## Not done yet

Reading each provider's dashboard for real usage; verifying every allowance marked "verify";
switching on the alerts (owner actions, listed in the last column).
