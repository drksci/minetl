# The atlas as an app: TanStack, progressive loading, and "Ask the atlas"

**Status:** design (Track B, D72 design session, 2026-12-13), with a measured spike in
[`spike/tanstack/`](../spike/tanstack/). Nothing here is built into the site, the build or the
deploy. Owner direction (2026-12-13, to the lead): "can we use tanstack + tanstack ai for the ama
app / interface, and also sse / progressive loading / optimised". The lead's answer: yes, in
stages, without delaying release R2 (PR #35, vanilla ES modules, ships as it is). This document
designs what follows R2. Sonnet sessions build from it; where it says "must", a build session does
not choose.

Read with: SPEC-UX.md and docs/ux/DESIGN-NOTES.md (on `claude/m1-explorer-redesign` until #35
merges), SPEC-PERMALINKS.md, SPEC-DEPLOY.md, SPEC-INTEREST.md section 0, and DECISIONS D49, D53,
D59 to D61, D63, D67 to D69, D71, D74.

## 0. Decisions in one table

| # | Question | Decision | Rejected |
|---|---|---|---|
| 1 | Shape | **TanStack Start (React) on the existing Worker**: landing, index and data pages prerendered to static files at build; one page per site rendered by the Worker on request and cached by Workers Caching; the explorer a client-only route (`ssr: false`) whose shell is prerendered; "Ask the atlas" a server route in the same Worker. **Python keeps writing all page data as JSON** (it owns the data); React only renders it | Router/Query/Table/Virtual as libraries with the Python generator for pages and a hand-written Worker (section 1.3); prerendering every site page (file limit); staying vanilla |
| 2 | Kept untouched | The facet engine worker and its typed arrays, the explore file format, `site/map.js` as the only file naming a map library, DuckDB-WASM in the background, the budgets, all state in the URL (today's keys, now typed search params), light and dark, phone layout, the smoke test's assertions (section 2) | Rewriting the engine or the map in React |
| 3 | Progressive loading | Route-level code splitting (measured); explore file split into an eager core and deferred ids (measured: 1.3 MB of 3.0 MB brotli carries map and counts); prefetch on intent; immutable caching for hashed files; **SSE only for model output**, never for static data (section 5) | Range requests into one compressed file; SSE or streaming SSR for data |
| 4 | Ask the atlas | One same-origin POST endpoint `/dossier-ama-ask` streaming SSE through TanStack AI's Anthropic adapter; the model only calls **client-side tools** that set the explorer's filters, area, scale and selection and read counts from the in-browser engine; Haiku 5.5, fixed; Turnstile, per-visitor limits, a hard daily spend cap in a Durable Object, size limits, kill switch, nothing stored but counters (section 6). Needs a narrow amendment to D61 (draft row, section 6.9) | Server-side data tools (would be a data API); a model call per page view |
| 5 | Migration | Nine releasable steps of at most a day (section 7), B1 remainder folded in: flat URLs and the landing come from the framework in step 1, permalinks in step 2, symbology stays a `map.js` step on its own track | A big-bang rewrite |

**Needs the owner (judgement calls, also at the top of the pull request):**

1. **SPEC section 10 and rule 13 say "no build step, no framework, no npm" and "do not add a
   server".** Every TanStack option breaks that. Adopting this design means amending SPEC section
   10 and rule 13 for `apps/web/` only (the data pipeline keeps the rule). Draft wording in 6.9.
2. **Workers plan.** On Workers Free a request gets 10 ms of CPU. A React render of a site page and
   relaying a model stream may exceed it; the spike could not measure Worker CPU without a deploy.
   Step 2 measures it on a preview (`wrangler tail` shows CPU time); if it is over, either the
   Paid plan or site pages rendered by a string template instead of React (fallback in 7, step 2).
3. **D61 amendment for one model endpoint**, the model (Haiku 5.5), and the daily cap (proposed
   US$1 a day, about 1,000 questions; section 6.7). The owner's API key becomes a Worker secret.
4. **Cloudflare Vite plugin line.** Version 2 (npm `latest`, 2.0.3) no longer reads
   `wrangler.jsonc` and moves to the `cf` CLI and `cloudflare.config.ts`, which Cloudflare's own
   docs call beta. This design pins the 1.x line (`latest-1`, 1.72.2), which works with
   `wrangler.jsonc` and `wrangler deploy` as `deploy.yml` does today. Revisit when 2.x leaves beta.
5. **Page data is generated at build, not committed.** Site card shards are 32 MB for 135,963
   sites; committing them on every sync would bloat the repository. They are written by
   `python -m ama.pages` in CI from committed gold, deterministically, like `dist/` today.

## 1. Shape

### 1.1 What B2 needs, and what each option gives

| B2 needs | TanStack Start on the Worker (chosen) | Libraries only, Python pages, hand-written Worker |
|---|---|---|
| Landing, index and data pages complete without JavaScript, crawlable | `prerender` writes HTML at build. **Verified in the spike**: `/dossier-ama` → `dossier-ama.html` (with `autoSubfolderIndex: false`), complete text and links, no JS needed to read it | Jinja templates in Python write HTML; zero JS on those pages |
| One page per site, rendered on request and cached | A route with a loader; the Worker renders React to HTML; `headers()` sets `Cache-Control`; `"cache": {"enabled": true}` in `wrangler.jsonc` turns on Workers Caching (honours `Cache-Control`, collapses concurrent requests, tiered). **Verified in workerd**: 200 with the header for the canonical URL | A hand-written Worker with string templates and the Cache API or Workers Caching |
| D71: route by trailing id, any other description 301s to the canonical URL | The loader reads the trailing ten characters and throws `redirect({ statusCode: 301 })`. **Verified**: `/dossier-ama-6batd5sgjr` and `/dossier-ama-wrong-words-6batd5sgjr` both 301 to `/dossier-ama-victoria-barrets-gully-6batd5sgjr`; an unknown id is 404 | Same logic hand-written |
| D69: flat root URLs, one reserved assets segment | Route files `dossier-ama.tsx`, `dossier-ama-explore.tsx`, `dossier-ama-{$slug}.tsx` (TanStack Router's prefix parameters); static routes outrank the parameter route. Vite `build.assetsDir: 'dossier-ama-assets/_app'` puts every built file under the reserved segment. **Verified** | Files named by the generator; the Worker routes the rest |
| Old `/dossier-ama/…` paths 301 | `public/_redirects` in the static assets. **Verified locally** (workerd via the plugin): `/dossier-ama/explore?st=ABANDONED` → 301 `/dossier-ama-explore?st=ABANDONED`. Not yet seen on a live Cloudflare response | Same |
| The drawer and the site page show the same card (SPEC-UX section 6) | **One React component**, rendered on the server for the page and in the browser for the drawer | Three renderings of one card: Jinja (indexes), the Worker's string template (site page), vanilla JS (drawer) |
| The Ask endpoint | A server route in the same Worker | A route in the hand-written Worker; TanStack AI does not need Start |
| Typed URL state, code splitting, client navigation landing → explorer without a reload | Router built in | Router as a library in a Vite SPA; pages outside it are full reloads |

### 1.2 What it costs (measured in the spike unless marked)

| Cost | Figure |
|---|---|
| JavaScript on every page (React 19, Router, Start client) | 96.1 KiB brotli, 110.7 KiB gzip, 345.5 KiB raw (`index-*.js`) |
| Landing page JS | 96.5 KiB brotli. The page reads and works without it; it is loaded `async` at low priority |
| Explorer route JS (shell + route + explorer chunk + worker) | 113.9 KiB brotli, of which the explorer's own chunk (Table, Virtual, the component) is 17.0 KiB |
| Site page JS | 96.6 KiB brotli |
| Worker bundle | 728 KiB raw, 154 KiB gzip; the dry run's upload is 1,113 KiB / 250 KiB gzip with 1,040 asset files. Workers' script limit is 3 MiB gzip on Free (not re-verified this session) |
| Worker CPU per site page render | **not measured** (needs a deploy); see judgement call 2 |
| Toolchain | Node 22 and npm in CI beside uv; `apps/web/package.json` with exact pins |
| Churn | Two API drifts hit within the first hour: Start 1.170.1 has `createServerFn().validator(...)` where current docs say `.inputValidator(...)`; the Cloudflare plugin 2.0 dropped `wrangler.jsonc`. TanStack Table 9 needs `columnSizingFeature` for `column.getSize()`. Exact pins and deliberate upgrades are required |
| Build determinism | Prerendered HTML embeds a router timestamp (`u:` in the dehydrated state), so two builds differ byte for byte. The data files stay deterministic |

### 1.3 Why Start and not "libraries only"

Libraries only keeps zero JavaScript on the static pages and keeps HTML generation in Python, which
is real value. It loses on the thing B2 and SPEC-UX care about most: the card. The site page, the
drawer and the index lists are the same content; libraries-only renders it three ways in two
languages and keeps them in step by hand. Start renders it once. Routing is also in one place
(D71's resolution order is a loader, not a Python file layout plus a Worker plus an SPA router).
The 96 KiB is paid once per visitor (hashed, cached immutably) and does not block reading.

Rejected as well: prerendering one HTML file per site (136k files passes the 20,000-file Free and
100,000-file Paid static-asset limits in SPEC-DEPLOY section 6, and rebuilds everything on every
sync); staying vanilla (the owner asked for TanStack; vanilla remains the fallback if step 3 fails).

### 1.4 The rule that keeps the tracks apart

**Python writes data; React renders it.** No JavaScript in `apps/web/` reads Parquet or computes a
count. A new Track B module, `src/ama/pages.py` (`python -m ama.pages`, after `ama.explore`),
writes the page data under `apps/web/public/dossier-ama-assets/data/` at build time (section 3.3).
Track A's contract is unchanged: gold through `data/gold/index.json` and the files it lists.

## 2. What is kept untouched

| Kept | How |
|---|---|
| Facet engine (`site/engine.worker.js`) and its typed arrays | Moved byte for byte to `apps/web/src/explore/engine.worker.js` and loaded with `new Worker(new URL('./engine.worker.js', import.meta.url), { type: 'module' })` (Vite bundles it; verified with the spike's stand-in worker). The client `engine.js` keeps its API (`startEngine`, `runQuery`). React never iterates rows |
| Explore file format (`explore/all.json`, VERSION 1) | Unchanged until step 8, which adds an optional split (section 5.2) behind a version bump agreed in the pull request; `src/ama/explore.py` and `tests/test_explore.py` keep their contract |
| `site/map.js` as the only file naming a map library | Moved as `apps/web/src/explore/map.js` with the same exports. React mounts it in a `useEffect` into a container it never re-renders; the map is never a React component. The grep check that no other file names `maplibre` or `mapbox` moves with it |
| DuckDB-WASM in the background | `db.js` moved unchanged; started after first rows, as today. TanStack Query wraps its calls (cache, dedupe), not its engine |
| Budgets: first points under 2 s on the preview, facet update under 100 ms on the CI runner | Asserted by the smoke test at every step. The spike shows the risk and the fix: TanStack Table building a row model over all 135,963 rows costs 23 to 28 ms per update unthrottled and 36 to 60 ms at 4x CPU. **Rule: Table is given only the rows in the virtual window** (a `data` array of at most a few hundred row indices, recomputed on scroll), never the whole match list. Sorting stays in the engine |
| All state in the URL | Router search params with **today's keys and value format** (`leg, st, a1, c, cx, y, pr, wt, k, q, r, sort, sel, v`; comma lists; `leg=0` only when off). Typed by one `validateSearch` (section 4). Old `#/?…` links forward |
| Light and dark; phone layout; keyboard | `tokens.css` and `app.css` move unchanged and are imported once by the root route; class names stay, so the CSS keeps working as components move to React |
| Smoke test (`tests/ui_smoke.mjs`) | Assertions unchanged. It points at the built `apps/web` output; selectors change only where markup moves, and a step that changes a selector says so in its pull request. Weakening an assertion is a failed step |

## 3. Architecture

### 3.1 Files

```
apps/web/                       Track B. The only directory with npm.
  package.json, package-lock.json   exact versions (section 10)
  vite.config.ts                Start (prerender list from page data), Cloudflare plugin 1.x, React
  wrangler.jsonc                moves here from the root in step 1 (same name, routes, env.production)
  public/_redirects             old /dossier-ama/ paths (section 3.4)
  public/_headers               cache rules for static files (section 5.4)
  public/dossier-ama-assets/data/   written by `python -m ama.pages` at build; git-ignored
  src/router.tsx                createRouter with parseSearch/stringifySearch (section 4)
  src/routes/__root.tsx         html shell, tokens.css, app.css, safety line, noindex on non-canonical hosts
  src/routes/dossier-ama.tsx                landing (prerendered)
  src/routes/dossier-ama-explore.tsx        explorer (ssr: false, shell prerendered)
  src/routes/dossier-ama-about.tsx, dossier-ama-data*.tsx   static pages (B2)
  src/routes/dossier-ama-{$slug}.tsx        index pages by slug, then sites by trailing id (section 3.2)
  src/routes/dossier-ama-ask.ts             Ask endpoint, POST only (section 6)
  src/server/                   card and index loaders (read shards through env.ASSETS), ask guards
  src/components/               SiteCard (page and drawer), lists, crumbs, chips
  src/explore/                  engine.worker.js, engine.js, map.js, db.js, state.ts, Explorer.tsx …
src/ama/pages.py                Track B: page data from gold (section 3.3)
tests/test_pages.py             deterministic output, slug collisions, index-slug vs live-id check
```

`site/` stays the R2 explorer until step 3 replaces it; `scripts/build_site.sh` stays until step 2
has been in production for a day, so either build can be deployed (section 7).

### 3.2 Routes and how each is served

| URL | Route | Rendered | Served by | Cache |
|---|---|---|---|---|
| `/dossier-ama` | `dossier-ama.tsx` | prerendered at build | static asset, no Worker invocation | `no-cache` (revalidate) |
| `/dossier-ama-explore?…` | `dossier-ama-explore.tsx`, `ssr: false` | shell prerendered; component in the browser | static asset | `no-cache` |
| `/dossier-ama-about`, `/dossier-ama-data`, `/dossier-ama-data-sources`, `/dossier-ama-data-source-<id>`, … | one route file each | prerendered | static asset | `no-cache` |
| `/dossier-ama-<index slug>` (`-queensland`, `-gold-in-queensland`, `-gold-in-queensland-page-2`) | `dossier-ama-{$slug}.tsx` | prerendered for every slug in the index table (section 3.3); if the count passes 8,000 files, later pages are switched to on request (same component, a `prerender: false` entry) | static asset, or Worker | `no-cache`, or as site pages |
| `/dossier-ama-<description>-<id>` | `dossier-ama-{$slug}.tsx` | on request | Worker, then Workers Caching | `public, max-age=300, s-maxage=86400` on 200 only; 404 `max-age=60`; 301 `max-age=86400` |
| `/dossier-ama-ask` | `dossier-ama-ask.ts` (server route) | streamed | Worker | `no-store` |
| `/dossier-ama-assets/_app/*` | built JS and CSS (hashed) | | static asset | `public, max-age=31536000, immutable` |
| `/dossier-ama-assets/data/*` | page data, explore file, cards | | static asset | section 5.4 |
| `/dossier-ama/…` | `_redirects` | | static asset rules | 301 |

**Resolution inside `dossier-ama-{$slug}`** (SPEC-PERMALINKS 1a and D71, in this order):

1. Reserved words are separate route files and never reach this route: `explore`, `assets`,
   `about`, `ask`, `data` and `data-*`, `model-*`. **`ask` is added to the reserved list** in
   SPEC-PERMALINKS 1a and in the collision check of `ama.pages`.
2. The index table: if the slug is in `pages/index-slugs.json`, load that index page's data.
3. A site: the trailing ten characters must match `[a-z2-7]{10}` (optionally followed by
   `-v<n>`) and exist in its card shard; if the request's slug is not the card's canonical slug,
   throw `redirect({ href: '/dossier-ama-' + card.slug, statusCode: 301 })`.
4. Otherwise 404 with the site's not-found page (not cached long).

The Worker never takes a slug's shape as proof: `queensland` is ten valid id characters, so the
build fails if an index slug's last ten characters equal a live site id (already a rule in D71;
`tests/test_pages.py` asserts it).

The spike's `headers()` applied its `Cache-Control` to the 404 as well. The route must choose the
header from the loader result (pass a status in loader data, set headers from it) so a 404 or a
redirect is never cached for a day.

### 3.3 Page data written by Python

`python -m ama.pages` reads gold (and `explore/all.json` for slugs' region names), writes under
`apps/web/public/dossier-ama-assets/data/`, deterministically (sorted keys, no clock), and is run by
`deploy.yml` and the CI build job before `npm run build`:

| File | Content | Used by |
|---|---|---|
| `pages/summary.json` | edition, counts, regions with counts, featured site slugs | landing (imported at build) |
| `pages/index-slugs.json` | every index slug with its kind, title, count, page count, and parent | prerender list (read by `vite.config.ts`), router step 2, sitemaps |
| `pages/index/<slug>.json` | one index page: title, description, crumbs, sibling and child links, the page's site rows (name, slug, status, commodities, region), the explorer query it equals | index route loader |
| `cards/<first two id chars>.json` | 1,024 shards, about 133 cards each today: everything the site page and drawer show (card facts, members with source, licence, attribution and match rule, nearby ids, canonical slug, version) | site route loader (through `env.ASSETS.fetch`), drawer (through TanStack Query) |
| `sources/<id>.json`, `tables/<name>.json`, `ontology.json` | data section content (B2) | data routes |
| `explore/all.json` | as today, written by `ama.explore` | engine |

The canonical slug is computed once, in Python, by `ama.ids.site_slug`; no JavaScript port is
needed (B1 remainder item 4 shrinks to "the drawer's Share copies `card.slug`"). The explorer can
link to `/dossier-ama-<id>` before the card is loaded; the Worker's 301 makes that a valid permalink.

### 3.4 Redirects and headers

`apps/web/public/_redirects` (generated by `ama.pages` from `catalog/dossiers.yaml`, so the base
name is not written in code):

```
/dossier-ama/explore /dossier-ama-explore 301
/dossier-ama/ /dossier-ama 301
/dossier-ama/* /dossier-ama-:splat 301
```

The last rule's behaviour (splat placement inside a segment) must be checked on the preview in step
1; if Cloudflare does not support it, those paths go to the Worker (`run_worker_first:
["/dossier-ama/*"]`) and a three-line handler redirects them. `#/…` hashes, which no server sees,
are forwarded by a script in the landing route that runs before hydration: `#/site/<id>` →
`/dossier-ama-<id>`, `#/?…` → `/dossier-ama-explore?…`.

`wrangler.jsonc` (moved to `apps/web/`) keeps `name`, `compatibility_date`, `preview_urls` and
`env.production`, and gains `main: "@tanstack/react-start/server-entry"`, `compatibility_flags:
["nodejs_compat"]`, `assets.binding: "ASSETS"`, `assets.html_handling: "drop-trailing-slash"`,
`assets.not_found_handling: "none"` (the Worker renders 404s), and `cache.enabled: true`. Production
routes become `drksci.com/dossier-ama`, `drksci.com/dossier-ama-*` and `drksci.com/dossier-ama/*`
(D69; applied by the owner's side at deploy). Static assets are matched before the Worker runs, so
prerendered pages and data files never cost a Worker invocation.

Every response on a host other than `drksci.com` carries `X-Robots-Tag: noindex`, set in a custom
server entry for Worker responses and in `_headers` for static ones (SPEC-PERMALINKS section 4).

## 4. URL state as typed search params

`apps/web/src/explore/state.ts` is today's `site/state.js` with two changes: `serialize` returns a
query string (`?st=…`) instead of `#/?st=…`, and a `validateExploreSearch(raw)` wraps `parse` for
the route's `validateSearch`. The router is created with custom `parseSearch` (URLSearchParams into
plain strings, no JSON) and `stringifySearch` (arrays as comma lists, empty values dropped), so the
URL stays exactly as today's minus the `#/`. The spike's `src/explore/search.ts` is the pattern.

| Key | Type after validation | Default (not written) |
|---|---|---|
| `leg` | `boolean` (`"0"` means false) | `true` |
| `st`, `a1`, `c`, `cx`, `pr`, `wt`, `k` | `string[]` | `[]` |
| `y` | `[number \| null, number \| null] \| null` | `null` |
| `q` | `string` (at most 200 characters) | `""` |
| `r` | `{ lat, lon, km } \| null` | `null` |
| `sort` | one of `SORTS` | `distance` with `r`, else `name` |
| `sel` | `AMA-` + ten base32 characters, or `null` | `null` |
| `v` | `{ center: [lon, lat], zoom } \| null` | `null` |
| `sc`, `tr` (from A2) | scale id, tier list | none |

Map moves write `v` with `replace: true` (no history entry), as today; filter changes push.
Values that fail validation are dropped, never thrown (a shared link with a stale code still opens).

## 5. Progressive loading and optimisation

### 5.1 Measured starting point

Spike against the current explorer (#35), both served by the same local brotli server, headless
Chromium, three cold loads each, `spike/tanstack/measurements/`:

| | unthrottled | 4G (9 Mbit/s, 60 ms) and 4x CPU |
|---|---|---|
| Spike: first table row | 0.95, 1.01, 1.52 s | 4.67, 4.70, 4.84 s |
| Spike: explore file fetched and parsed in the worker | 0.21 to 0.74 s | 3.03 to 3.11 s |
| Spike: region change to table on screen | 71 to 87 ms | 109 to 160 ms |
| Current explorer: first points on the map | 0.50 to 0.85 s | 2.76 to 3.00 s |
| Current explorer: first results row (after map and facets) | 1.43 to 2.00 s | 5.73 to 6.24 s |
| Current explorer: facet update (its own `facetMs`) | 37 to 77 ms | 69 to 97 ms |

The spike's first row is not slower than today's; both are bound by the 3.0 MB explore file
(brotli q5 as served locally; about 2.9 MB from Cloudflare per DESIGN-NOTES). React and the
router add 96 KiB that load in parallel with it. Under the throttled profile neither meets 2 s, so
the file is the target.

### 5.2 The explore file (step 8)

Bytes per column group (`measurements/columns.md`):

| Group | raw | brotli q5 | brotli q11 |
|---|---:|---:|---:|
| map and counts core: lon, lat, status, admin1, country, legacy | 3,601 KiB | 1,123 KiB | 995 KiB |
| facets: year, production, working type, commodity | 1,564 KiB | 218 KiB | 179 KiB |
| id (random base32: near incompressible) | 1,726 KiB | 858 KiB | 647 KiB |
| name | 2,465 KiB | 820 KiB | 704 KiB |
| whole file | 9,355 KiB | 3,040 KiB | 2,523 KiB |

Design: `ama.explore` writes three files instead of one (`explore/core.json`, `explore/names.json`,
`explore/ids.json`), same row order, recorded in `explore/index.json` with VERSION 2. The worker
loads core first (map points and every count are ready on 40 % of the bytes), then names (results
rows), then ids (needed only for URLs, the drawer and selection; the drawer can open by row index
and fetch the id when needed). The engine's maths does not change; `load` becomes three fetches
that fill the same typed arrays, and queries that need names wait for them. Exit: first points and
facets ready on the throttled profile in at most 55 % of today's time, budgets unchanged.

Rejected: one file read by HTTP Range requests (Range and on-the-fly compression do not combine,
so ranges would travel uncompressed: more bytes, not fewer); splitting by region (every count is
national until the visitor picks a region, so all regions are needed at once anyway); typed binary
on the wire (Cloudflare compresses JSON but not `application/octet-stream`, DESIGN-NOTES).
Later, not now: quantised, delta-coded coordinates in core (smaller, but a format change Track B
should measure on its own).

### 5.3 Code splitting and prefetch

- Route-level splitting is automatic (verified: the explorer's chunk is separate, 17 KiB brotli;
  the landing loads none of it). The explorer route uses `lazyRouteComponent`.
- The map library stays loaded by `map.js` from its CDN, as today; DuckDB-WASM after first rows.
- `defaultPreload: 'intent'`: hovering "Open the explorer" on the landing preloads the explorer
  chunk. The landing also adds `<link rel="prefetch">` for `explore/core.json` (or `all.json`
  before step 8) at low priority, after `load`, so the explorer opens with its data in cache.
- The drawer prefetches a site's card shard on row hover through TanStack Query
  (`queryClient.prefetchQuery`, `staleTime: Infinity` within an edition).

### 5.4 Cache headers (`apps/web/public/_headers`, generated)

| Path | Header | Why |
|---|---|---|
| `/dossier-ama-assets/_app/*` | `public, max-age=31536000, immutable` | content-hashed names |
| `/dossier-ama-assets/data/explore/*`, `/dossier-ama-assets/data/cards/*`, `/dossier-ama-assets/data/pages/*` | `public, max-age=300, stale-while-revalidate=86400` | change only with an edition; short freshness, long stale |
| `/dossier-ama-assets/data/**/index.json` | `no-cache` | the pointer to the current edition |
| HTML (prerendered pages) | `no-cache` | revalidated on every visit; cheap |

Rules must not overlap (a header set twice is comma-joined; SPEC-DEPLOY section 6).

### 5.5 Where SSE belongs

SSE is the right tool for **model output**: a single long response produced token by token, to one
visitor, that cannot be cached. It is the wrong tool for the static files: they are the same for
every visitor, already compressed and cached at the edge, and a browser fetches them in parallel;
streaming them as events would defeat caching and compression. Streaming SSR (React rendering a
page in chunks) is also not used: pages are prerendered or small and cached, so there is nothing
slow to stream. The explorer's progress is shown by the existing "Digging up…" console from real
fetch and parse steps, not by a server stream.

## 6. Ask the atlas

### 6.1 What it is

A panel in the explorer where a visitor types a question ("abandoned gold workings near
Charters Towers"). The model answers by **changing the visitor's own explorer** through tools that
run in the browser, reads the counts back from the in-browser engine, and replies in two to four
sentences that say what it set. The visitor sees the map, chips and counts change; the reply never
states a number the engine did not return. No data leaves Cloudflare's static files except what the
visitor's browser already has; no data API is exposed.

### 6.2 Flow

1. The visitor opens the panel; only then is Turnstile's script loaded (no third-party script
   on page load) and a managed widget rendered.
2. Send: `useChat` (from `@tanstack/ai-react`) with
   `connection: fetchServerSentEvents('/dossier-ama-ask', () => ({ headers: { 'X-Turnstile': token } }))`
   and the six client tools (section 6.4) as `toolDefinition(...).client(fn)`.
3. The Worker validates (section 6.5), calls `chat({ adapter: createAnthropicChat('claude-haiku-5-5', env.ANTHROPIC_API_KEY), … })`
   with the six tool **definitions** (no server implementations), and returns
   `toServerSentEventsResponse(tap(stream))`.
4. When the model calls a tool, the server run ends with a client-tool interrupt (TanStack AI's
   documented flow); the browser runs the tool against the engine and the router, and
   `useChat` POSTs the tool result back as a resume. The Worker validates again and continues.
5. At most four model calls per question (`agentLoopStrategy: maxIterations(4)` on the server and a
   per-question call counter in the Durable Object, because each resume is a new request).

`tap(stream)` is an async generator that passes every chunk through and, on `RUN_FINISHED` or
`RUN_ERROR`, reads the token usage (TanStack AI carries `usage` on those events) and records the
cost in the Durable Object with `ctx.waitUntil`. It never logs message text.

### 6.3 The endpoint

`POST /dossier-ama-ask`, same origin only, undocumented, no CORS headers.

| Accepts | Limit |
|---|---|
| Method | `POST` only; anything else 405 |
| `Origin` | must equal the request's own origin, and that origin must be `https://drksci.com` or the workers.dev preview host (from config); `Sec-Fetch-Site`, when sent, must be `same-origin`; else 403 |
| `Content-Type` | `application/json`; else 415 |
| Body | at most 16 KiB, read with a capped reader (not trusting `Content-Length`); else 413 |
| Body shape | TanStack AI's request (`chatParamsFromRequest`): messages, `threadId`, `runId`. `forwardedProps` is **ignored**: model, `max_tokens`, tools and prompt are fixed on the server |
| Messages | at most 24; roles `user`, `assistant`, `tool` only (a client-sent `system` message is a 400); at most 6 user messages per thread; each user text at most 500 characters; each assistant text at most 2,000; each tool result names one of the six tools, is at most 2 KiB, and parses against that tool's output schema |
| `X-Turnstile` | required when the last message is a user message (a new question); verified with `siteverify` (secret, token, `remoteip`, `idempotency_key`), expected hostname checked; single use, 300 s |

| Returns | When |
|---|---|
| `200 text/event-stream`, `Cache-Control: no-store` | TanStack AI's SSE events: text deltas, client tool calls, `RUN_FINISHED` / `RUN_ERROR` |
| `400` JSON `{ "error": "<code>" }` | invalid shape or limits |
| `403` | origin or Turnstile failed |
| `429` with `Retry-After` | per-visitor limit |
| `503` with `{ "error": "resting" }` | daily cap reached, or `ASK_ENABLED` is not `"on"`; the panel says "Ask is resting until tomorrow" and the explorer is unaffected |

### 6.4 Tools (all client-side)

Draft definitions with JSON schemas: [`spike/tanstack/ask-draft/tools.json`](../spike/tanstack/ask-draft/tools.json);
system prompt: [`ask-draft/system-prompt.md`](../spike/tanstack/ask-draft/system-prompt.md). Each
tool's browser implementation validates its input again and returns at most 2 KiB.

| Tool | Does in the browser | Returns |
|---|---|---|
| `lookup(text, kinds?)` | searches the meta vocabularies (regions, commodities with their raw codes, statuses, working types) and the jump box's site and place index | up to 8 candidates per kind: code, label, count |
| `set_filters({...})` | builds a filter state from codes, drops unknown codes, navigates (one history entry) | match count, rejected values, coverage notes ("discovery year is recorded only in South Australia") |
| `set_area({lat, lon, km} \| {clear})` | sets `r`, fits the map | match count |
| `set_scale({scale, tiers?})` | sets `sc`/`tr`; **registered only when the edition has scales** (A2) | match count per tier |
| `get_counts({facet})` | reads the engine's live counts for the current filters | top 20 values with counts, and the total |
| `select_site({id})` | sets `sel`, opens the drawer | name, status, region, commodities |

The server holds the same definitions (shared module `src/ask/tools.ts`) without implementations;
that is what makes them client tools in TanStack AI.

### 6.5 Protections

| Risk | Protection |
|---|---|
| The key leaks | `ANTHROPIC_API_KEY` is a Worker secret on the production Worker only (`wrangler secret put`, by the owner; never in the repository, CI or a preview). Previews have no key, so Ask is off there unless the owner adds a separate capped key |
| Runaway spend | A hard daily cap in a SQLite-backed Durable Object `AskLedger` (one instance per UTC day, available on Workers Free): before every model call it reserves the worst case for one call (US$0.001 with Haiku 5.5 under the limits here) and refuses with 503 when `spent + reserved` would pass the cap; after the call `tap` settles the actual cost. Cap in `ASK_DAILY_CAP_USD` (proposed `1.00`). A second, independent limit on the Anthropic side (a workspace spend limit) is recommended where the owner's account offers one; not verified in this session |
| Cost per call | Haiku 5.5 only (D49: cheapest capable first); **no escalation** on the public endpoint, so spend is predictable. `max_tokens: 512`; effort `low`. If Haiku fails the step-A3 evaluation, the owner decides, not the code |
| Abuse by one visitor | Rate limiting binding (`ratelimits`, `simple`, period 60 s): 3 questions a minute per key; plus in `AskLedger`: 20 questions and 80 model calls a day per key. Key = SHA-256 of `CF-Connecting-IP` with a salt `ASK_HASH_SALT` (secret) and the UTC date, so it changes daily and cannot be reversed |
| Bots | Turnstile on every new question (section 6.3); tokens are single use |
| Cross-site use of the endpoint | same-origin `Origin` check; no CORS headers, so a browser on another site cannot read the stream |
| Prompt injection through forged history | the client holds the conversation, so assistant and tool messages can be forged; the caps above bound the cost, and the model's only powers are the six tools in the visitor's own browser |
| Size | body, message and tool-result limits in 6.3; questions over 500 characters are refused in the panel before sending |
| Unwanted answers | the system prompt confines the model to the atlas, forbids directions, access advice and safety assurances, and repeats that tiers describe records (D74) |
| Turning it off | `ASK_ENABLED` var (`"on"`/`"off"`), and the page data's `askEnabled` flag hides the panel at build. Off is the default until step A3 is approved |

**Nothing stored**: no accounts, no cookies, no conversation on the server. `AskLedger` keeps only
today's spend, per-key counters and the current question's call count, deleted when the day rolls
(an alarm deletes the previous day's instance). The Worker never logs message text; Workers Logs, if
on, record status and duration only. The panel states that questions are sent to Anthropic to be
answered and links Anthropic's API data policy.

### 6.6 Bindings and secrets

`wrangler.jsonc` additions (production env): `durable_objects.bindings: [{ name: "ASK_LEDGER",
class_name: "AskLedger" }]`, `migrations: [{ tag: "ask-v1", new_sqlite_classes: ["AskLedger"] }]`,
`ratelimits: [{ name: "ASK_RATE", namespace_id: "<owner picks>", simple: { limit: 3, period: 60 } }]`,
`vars: { ASK_ENABLED: "off", ASK_DAILY_CAP_USD: "1.00", TURNSTILE_SITE_KEY: "<public>" }`.
Secrets, set by the owner: `ANTHROPIC_API_KEY`, `TURNSTILE_SECRET`, `ASK_HASH_SALT`. A Turnstile
widget for `drksci.com` (and the workers.dev host if wanted) is created by the owner in the
Cloudflare dashboard. Durable Objects and the rate limiting binding are available on Workers Free
(Cloudflare docs read this session); the binding counts per Cloudflare location, which is why the
daily limits live in the Durable Object.

### 6.7 Cost per question

Counted from the drafted texts (`ask-draft/`): system prompt 2,216 characters (about 550 tokens at
4 characters a token), tool definitions 2,959 characters of JSON (about 990 tokens at 3); with the
API's own tool preamble, the fixed prefix is about 1,800 tokens. These are character estimates;
**`count_tokens` was not run** (no key in this session, and none should be). Step A3 replaces them
with counted tokens and the measured usage of 30 real questions.

A typical question takes three model calls (lookup, set filters, answer):

| Call | Input tokens | Output tokens |
|---|---:|---:|
| 1: question → `lookup` | 1,840 | 150 |
| 2: + lookup result → `set_filters` | 2,290 | 120 |
| 3: + filter result → answer | 2,560 | 120 |
| low-effort thinking, all calls (allowance) | | 300 |
| **Total** | **6,690** | **690** |

| Model (price per million tokens, input / output) | Typical question | Worst case under the limits (4 calls, 16 KiB of history, 512 output each) |
|---|---:|---:|
| **Haiku 5.5** (US$0.10 / US$0.50, prompts up to 100k) | **US$0.0010** | US$0.0034 |
| Sonnet 5.5 (US$2 / US$10), for comparison only | US$0.020 | US$0.068 |

So a cap of US$1 a day allows about 1,000 typical questions, and at least 290 worst-case ones; at
most about US$30 a month. Prompt caching would cut input cost further, but the prefix may be under
Haiku's minimum cacheable length; A3 checks `cache_read_input_tokens` and keeps the prefix stable
(no dates or ids in it) either way. Prices are from the Claude API reference cached 2026-11-03.

### 6.8 What it needs from D61

D61 says no public or broker API and no query endpoints. This endpoint is not a data API: it reads
no data, answers no query itself, and the only actions it can cause are in the visitor's own
browser. But it is a server endpoint on the public site that spends the owner's money, so it needs
the owner's explicit amendment.

### 6.9 Draft rows for the owner (unnumbered)

**DECISIONS row (Ask the atlas):**

| # | Decision | Options considered | Why | Evidence | To reverse |
|---|---|---|---|---|---|
| D? | **One model endpoint, "Ask the atlas", amends D61** (owner, date). The site may run exactly one server endpoint beyond page rendering: `POST /dossier-ama-ask`, same-origin, undocumented, which accepts a chat (a question of at most 500 characters and the explorer's own tool results) and returns the model's output as a server-sent event stream. The model can act only through six tools that run in the visitor's browser (set filters, area, scale and selection; look up codes; read counts from the in-browser engine); the endpoint reads no data and exposes no query capability. Model Claude Haiku 5.5, fixed, no escalation; the owner's API key is a Worker secret on production only; a hard daily spend cap (US$1 to start) enforced before every model call; Turnstile on every question; per-visitor limits keyed by a daily-salted hash of the address; body, message and output limits; no accounts, cookies or stored conversations; a kill switch, off until the owner approves an evaluation of 30 questions with measured cost. D61 otherwise stands: no data API, no accounts, no keys for visitors | A server-side data tool (a query API by another name); a larger model; no model at all | The owner asked for TanStack AI in the interface; client tools let the model use the engine the visitor already has, so nothing new is exposed and the cost per question is about a tenth of a cent | docs/SPEC-APP.md section 6; spike/tanstack/ask-draft/ | Set `ASK_ENABLED` to `off`, or delete the route and the secret |

**SPEC amendment (section 10 and rule 13), proposed text:** "`apps/web/` is a TanStack Start
application built with Vite and deployed as the site's Worker with static assets; it is the only
place with npm, a JS build step or a framework, and it renders data written by Python, never
computes it. The data pipeline (`src/ama/`, `catalog/`, `data/`) keeps every rule of this section.
The Worker may render pages and run the one model endpoint of DECISIONS D?; it may not hold a
database or answer data queries."

## 7. Migration plan

Each step is one pull request, at most a day, releasable on its own (a release in the ROADMAP
cadence), with its exit test. "Sonnet" means Sonnet at medium effort building against this spec,
reviewed by the lead (ROADMAP rule 4); steps marked high are where errors are quiet.

| Step | Scope | Exit test | Session | Revert |
|---|---|---|---|---|
| 1. App shell, flat URLs, landing (B1 items 1 and 2) | `apps/web/` from the spike's skeleton; `wrangler.jsonc` moved and extended (3.4); `ama.pages` writes `summary.json`, `_redirects`, `_headers`; landing prerendered from it; **the R2 explorer served unchanged** as a static page at `/dossier-ama-explore` (its files under `dossier-ama-assets/explore/`, its `data/` base changed to `dossier-ama-assets/data/`); `deploy.yml` and `ci.yml` build `apps/web` (Node 22, `npm ci`); smoke test pointed at the built layout | Smoke test passes on the built layout; landing complete with JavaScript disabled; 200s for every page, 301s for `/dossier-ama/` and `/dossier-ama/explore`, no `/dossier-ama/` in any link, canonical without trailing slash; `wrangler deploy --dry-run` lists the three production routes; `_redirects` and `_headers` seen on the preview | Sonnet, high | Redeploy the previous main (the old `build_site.sh` job is still there); routes fall back |
| 2. Site pages (B1 item 4, D71) | `ama.pages` writes card shards and the index-slug table; `dossier-ama-{$slug}` route with the resolution order of 3.2; `SiteCard` component; status-dependent cache headers; `noindex` off-canonical; the R2 drawer's Share uses `/dossier-ama-<id>` | SPEC-PERMALINKS tests 1, 2 and 7 on the preview; `test_pages.py` (deterministic, collisions, index slug vs live id); **Worker CPU per uncached render read from `wrangler tail`** and recorded; Workers Caching hit seen on a second request | Sonnet, high | Remove the route file: those URLs 404 as before |
| 3. Explorer inside the router | `Explorer.tsx` mounts the existing modules (`app.js` refactored to take state in and emit navigations out, through `state.ts`); search params typed (section 4); `#/` hashes forwarded; `site/` removed after this step, `build_site.sh` removed one day after | Smoke test unchanged and passing; budgets met on CI and the preview; every old hash URL in the smoke test's list lands on the same view | Sonnet, high; lead reviews budgets | Revert the PR; step 1's static R2 explorer returns |
| 4. Results as TanStack Table and Virtual | Replace `results.js`; Table gets only the visible window (section 2); sortable heads keep the engine's sort | Facet update median at or below step 3's on CI; scroll test of 135,963 rows without long tasks over 50 ms | Sonnet | Revert the PR |
| 5. Drawer as React, cards through TanStack Query | Drawer renders `SiteCard` from the card shard (prefetched on hover); DuckDB keeps the Sources tab's raw rows until cards carry them | The drawer and the site page show the same facts for 20 sampled sites (a test compares their text); no layout shift on open | Sonnet | Revert the PR |
| 6. Chips, editor, rail, crumbs as React | `facets.js` and `area.js` to components, same class names | Smoke test unchanged; facet update within budget | Sonnet, high | Revert the PR |
| 7. Index pages and data section (B2 C1, S1 to S3) | Prerendered from `pages/index/*.json`; sitemaps from `index-slugs.json` and cards; JSON-LD | B2's exit tests | Design of the page templates: Opus, high (B2); build: Sonnet | Remove routes; pages 404 |
| 8. Explore file split | Section 5.2, VERSION 2, engine loads three files | First points and facets on the throttled profile at most 55 % of step 3's time; `test_explore.py` updated for the split by the same session | Sonnet, high | Revert; VERSION 1 file still written until removed in a later PR |
| A1. Ask endpoint, guarded, no key | `dossier-ama-ask.ts`, guards of 6.3 and 6.5, `AskLedger`, rate limit, Turnstile verification; a test adapter replaces Anthropic in tests | Unit tests for every 4xx and 503 path; the cap refuses at the limit; no message text in logs (asserted); `ASK_ENABLED=off` default | Sonnet, high | Delete the route |
| A2. Ask panel and client tools | `useChat`, the six tools against the engine and router, Turnstile widget on open | Each tool's browser implementation tested against fixtures; the panel hidden when `askEnabled` is false | Sonnet | Hide with the flag |
| A3. Evaluation with the owner's key | 30 questions written by the lead; counted tokens (`count_tokens`) and measured usage; the owner approves model, cap and text | Every answer's numbers match the engine; median and worst cost recorded; the owner switches `ASK_ENABLED` on | lead with the owner | `ASK_ENABLED=off` |

Symbology (B1 item 3) is `map.js` work and is the same in both code bases; it runs as its own step
whenever the site track has room, before or after step 3, and is not re-done by the port.
R2 ships first; step 1 is release R4's replacement (flat URLs and the landing), and the ROADMAP's
R4 row should say so when this design is approved.

**What the port risks, plainly:** the budgets (React rendering on every facet change; mitigated by
keeping the engine, giving Table only the window, and measuring at every step); 96 KiB more
JavaScript on every page; Worker CPU on the Free plan for site pages; framework churn (exact pins,
deliberate upgrades); the smoke test's selectors drifting (assertions never change); and a second
toolchain in CI. Each step can be reverted by reverting its pull request; until step 3 lands, the
R2 explorer runs unchanged inside the new shell, and until a day after step 3, the old build can
still be deployed.

## 8. Not done here, on purpose

Model calls (no key; A3 does them with the owner); a deploy (dry run only); Worker CPU and Workers
Caching seen live (step 2); `count_tokens`; a phone; the map inside React (it stays `map.js`).

## 9. The spike

`spike/tanstack/` (not part of any build, CI or deploy; its `package.json` says so): TanStack Start
1.170.1 on the Cloudflare Vite plugin 1.72.2, with a prerendered landing (`/dossier-ama`), the
explorer as a client route that loads the real explore file (135,963 sites) in a worker and shows a
virtualised TanStack Table, and an on-request site page reading real card shards. Commands, in
`spike/tanstack/`: `npm ci && npm run data && npm run build && npm run dryrun`, then
`npm run sizes` and `node scripts/measure.mjs <path to a checkout's site/>`. Results:
[`measurements/README.md`](../spike/tanstack/measurements/README.md).

## 10. Libraries and documents read

Versions are the npm `latest` on 2026-12-13 unless stated; the spike pins them exactly.

| Package | Version | Published |
|---|---|---|
| `@tanstack/react-start` | 1.170.1 | 2026-12-05 |
| `@tanstack/react-router` | 1.171.0 | 2026-12-05 |
| `@tanstack/react-query` | 5.108.7 | (not used by the spike) |
| `@tanstack/react-table` | 9.3.1 | 2026-10-12 |
| `@tanstack/react-virtual` | 3.14.34 | 2026-12-10 |
| `@tanstack/ai` | 1.13.1 | 2026-12-09 |
| `@tanstack/ai-anthropic` | 1.4.0 | 2026-12-11 |
| `@tanstack/ai-react` | 1.4.0 | |
| `@cloudflare/vite-plugin` | 1.72.2 (`latest-1`; `latest` is 2.0.3) | 2026-12-10 (2.0.3) |
| `wrangler` | 4.173.1 | |
| `vite` | 8.4.2 | 2026-12-08 |
| `react`, `react-dom` | 19.3.1 | |

Pages read (through Context7 and the packages themselves):

- TanStack Start (React): Static Prerendering (`prerender`, `pages`, `autoSubfolderIndex`,
  `filter`); Selective SSR (`ssr: false`); Hosting, Cloudflare Workers (plugin order, `main:
  "@tanstack/react-start/server-entry"`, `nodejs_compat`); Server Routes; Server Functions
  (`createServerFn`, `setResponseHeaders`, `notFound`); ISR (route `headers`, `CDN-Cache-Control`); SEO.
- TanStack Router: Path Params (prefix and suffix, `{$param}`); Search Params (`validateSearch`,
  `stripSearchParams`, `retainSearchParams`); Custom Search Param Serialization
  (`parseSearchWith`, `stringifySearchWith`).
- TanStack Table 9: Quick Start, Tables guide (`tableFeatures`, `useTable`), Virtualization guide,
  the with-tanstack-virtual skill; `columnSizingFeature` found in the package.
- TanStack Virtual: through the Table virtualization guide (`useVirtualizer`).
- TanStack AI: Anthropic adapter (`anthropicText`, `createAnthropicChat`, `modelOptions`,
  prompt caching); Client Tools (sequence: server run ends with a client-tool interrupt, the
  browser posts the result); Agentic Cycle (`maxIterations`, `loopStopped`); Request Options
  (`fetchServerSentEvents` headers and `body` → `forwardedProps`, `chatParamsFromRequest`); token
  usage on `RUN_FINISHED`.
- Cloudflare: Workers Static Assets (binding, `run_worker_first`, `html_handling`); Wrangler
  configuration; Rate Limiting binding (`simple`, period 10 or 60 s, per location); Turnstile
  server-side validation (`siteverify`, single use, 300 s); Durable Objects on Workers Free
  (SQLite backend); Cache API and Workers Caching (`cache.enabled`, request collapsing, tiered);
  the `cf` CLI and `cloudflare.config.ts` (Vite plugin 2.0 beta).
- Claude API reference (the claude-api skill, pricing cached 2026-11-03): Haiku 5.5 and Sonnet
  5.5 prices; token counting endpoint.

Not checked against a live Cloudflare response: `_redirects` and `_headers` behaviour, Workers
Caching, Worker CPU time, the Workers script size limit. Step 1 and step 2 check them on the preview.
