# Spike measurements (2026-12-13)

SPIKE ONLY: see [docs/SPEC-APP.md](../../../docs/SPEC-APP.md) section 9. Taken in the agent's cloud
sandbox (Linux, headless Chromium from the preinstalled Playwright), not on a phone or a home
connection.

## Build output

`npm run build` then `npm run sizes` ([sizes.md](sizes.md)). JS per route, brotli quality 11:

| Route | How it is served | JS brotli | JS gzip | JS raw |
|---|---|---:|---:|---:|
| `/dossier-ama` landing | prerendered `dossier-ama.html` (static asset) | 96.5 KiB | 111.1 KiB | 346.3 KiB |
| `/dossier-ama-explore` explorer | prerendered shell, component client-only, worker | 113.9 KiB | 130.3 KiB | 412.0 KiB |
| `/dossier-ama-{slug}` site page | Worker, on request | 96.6 KiB | 111.2 KiB | 346.5 KiB |

The shared entry (`index-*.js`: React 19, Router, Start client) is 96.1 KiB brotli of every figure.
The explorer's own chunk (Table 9, Virtual, the component) is 17.0 KiB brotli; the worker 0.6 KiB.
Worker bundle `dist/server/index.js`: 728 KiB raw, 154 KiB gzip.

## Dry run

`npm run dryrun` = `wrangler deploy --dry-run` (Wrangler 4.173.1, no credentials, nothing deployed):
see [dryrun.txt](dryrun.txt). It read 1,040 asset files (two pages, built JS, the explore file,
1,024 card shards), total upload 1,113 KiB / 250 KiB gzip, binding `env.ASSETS`, and accepted
`"cache": { "enabled": true }`. **It deploys as one Worker with static assets.**

## Routing, checked in `vite preview` (workerd through the Cloudflare plugin)

| Request | Result |
|---|---|
| `/dossier-ama` | 200, static |
| `/dossier-ama-explore`, `/dossier-ama-explore?a1=AU-QLD` | 200, static shell |
| `/dossier-ama-victoria-barrets-gully-6batd5sgjr` | 200, rendered by the Worker, `Cache-Control: public, max-age=300, s-maxage=86400`, complete HTML |
| `/dossier-ama-6batd5sgjr`, `/dossier-ama-wrong-words-6batd5sgjr` | 301 to the canonical URL |
| `/dossier-ama-aaaaaaaaaa`, `/dossier-ama-queensland` (no index table in the spike) | 404 (with the route's cache header: a defect the design fixes, SPEC-APP 3.2) |
| `/dossier-ama/` | 307 to `/dossier-ama` from `html_handling` alone; 301 once `_redirects` has the rule |
| `/dossier-ama/explore?st=ABANDONED` with `_redirects` | 301 to `/dossier-ama-explore?st=ABANDONED` |

## Time to first row ([first-row.json](first-row.json))

`node scripts/measure.mjs <checkout of claude/m1-explorer-redesign>/site`. Both apps served by
[`scripts/serve.mjs`](../scripts/serve.mjs) (brotli quality 5, `no-store`), cold context each run,
viewport 1280×900. "4G and 4x CPU" = Chrome DevTools Protocol network emulation (9 Mbit/s down,
1.5 up, 60 ms latency) and CPU throttling rate 4. First row = the first results row in the DOM
(MutationObserver from navigation start).

| | profile | run 1 | run 2 | run 3 |
|---|---|---:|---:|---:|
| Spike: first table row | unthrottled | 1,523 ms | 1,007 ms | 945 ms |
| Spike: first table row | 4G and 4x CPU | 4,698 ms | 4,667 ms | 4,836 ms |
| Spike: explore file fetched and parsed in the worker | unthrottled | 741 | 271 | 214 |
| Spike: same | 4G and 4x CPU | 3,049 | 3,026 | 3,113 |
| Spike: region change → table on screen | unthrottled | 71 | 87 | 82 |
| Spike: same | 4G and 4x CPU | 127 | 160 | 109 |
| Spike: Table row model over all matching rows (part of the above) | unthrottled | 23 | 28 | 26 |
| Spike: same | 4G and 4x CPU | 48 | 60 | 36 |
| Current explorer (#35): first points | unthrottled | 852 | 496 | 555 |
| Current explorer: first points | 4G and 4x CPU | 2,763 | 3,000 | 2,901 |
| Current explorer: first results row | unthrottled | 1,998 | 1,426 | 1,499 |
| Current explorer: first results row | 4G and 4x CPU | 6,238 | 5,871 | 5,728 |
| Current explorer: facet update (`facetMs`) | unthrottled | 77 | 40 | 37 |
| Current explorer: same | 4G and 4x CPU | 80 | 97 | 69 |

Not like for like: the current explorer also starts MapLibre (from its CDN, through the sandbox
proxy), draws points and builds the breakdown rail before its first row; the spike has no map.
What the comparison does show: the framework does not delay the first row, and both are bound by
the explore file (3,040 KiB at brotli q5). The Table cost is why SPEC-APP section 2 gives Table only
the virtual window.

## Explore file by column group ([columns.md](columns.md))

`node scripts/columns.mjs`: map and counts core 1,123 KiB brotli q5, facets 218, ids 858, names 820,
whole 3,040. Basis of SPEC-APP section 5.2.
