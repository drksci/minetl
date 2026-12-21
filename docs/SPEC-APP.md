# The atlas as an app: TanStack, VIP chat, portfolios

**Status:** design (Track B, 2026-12-13). Owner direction: TanStack and TanStack AI for the
interface, progressive loading, then a VIP sign-in with a chat over the map that builds portfolios.
R2 (PR #35, vanilla) ships as it is; this is what follows. A spike in `spike/tanstack/` proved the
shape (results in its `measurements/README.md`); no further measurement is planned here.

## 1. Stack, and why

**TanStack Start (React) on the existing Cloudflare Worker**, with Router, Query, Table, Virtual
and TanStack AI (Anthropic adapter). Landing, index and data pages are prerendered to static files;
one page per site is rendered by the Worker on request and cached; the explorer is a client-only
route; the chat endpoint is a server route in the same Worker. **Python keeps writing all page data
as JSON; React only renders it.** Reason in one paragraph: the site card is the same content on the
site page, in the explorer's drawer and in index lists and portfolios (SPEC-UX section 6); Start
renders it with one component on the server and in the browser, keeps D71's resolution order in one
router, and puts the chat endpoint beside the pages. The alternative (TanStack libraries in a Vite
app, Python templates for pages, a hand-written Worker) renders the card three ways in two languages.
The spike showed the cost: about 96 KiB brotli of framework JavaScript per page (loaded async; pages
read without it), and it builds and dry-runs as one Worker with static assets.

Kept untouched by the port: the facet engine worker and its typed arrays, the explore file format,
`map.js` as the only file naming a map library (mounted by React, never re-rendered), DuckDB-WASM in
the background, the budgets (first points under 2 s, facet update under 100 ms), all state in the URL
with today's keys (`leg, st, a1, c, cx, y, pr, wt, k, q, r, sort, sel, v`, now typed search params
with a custom comma-list serializer), light and dark, phone layout, the smoke test's assertions.
One rule from the spike: TanStack Table is given only the rows in the virtual window, never all
135,963 (a full row model costs 23 to 60 ms per update).

Pins: those in `spike/tanstack/package.json` (Start 1.170.1, Router 1.171.0, Table 9.3.1, Virtual
3.14.34; add `@tanstack/ai` 1.13.1, `@tanstack/ai-anthropic` and `@tanstack/ai-react` 1.4.0), with
`@cloudflare/vite-plugin` held at **1.72.2** (2.x ignores `wrangler.jsonc` and needs the beta `cf`
CLI). API drift already met is listed in `spike/tanstack/README.md`.

## 2. URLs (D69, D71)

> **Proposed successor (2026-12-21, D152, not built):** the single-segment `/dossier-ama…` URLs are replaced by
> three products under `drksci.com/dossier/`: `minetl` (the data product), `stope` (the explorer) and `mines`
> (index and site pages). Routes and the redirect table are in [SPEC-DEPLOY.md](SPEC-DEPLOY.md) section 8.


| URL | Rendered | Access |
|---|---|---|
| `/dossier-ama` | prerendered `dossier-ama.html` | public |
| `/dossier-ama-explore?…` | shell prerendered, explorer in the browser | public |
| `/dossier-ama-about`, `/dossier-ama-data…`, index slugs | prerendered | public |
| `/dossier-ama-<description>-<id>` | Worker on request; Workers Caching (`"cache": {"enabled": true}`); 301 to the canonical description | public |
| `/dossier-ama-vip` | the explorer with the chat (client route) | **VIP (Cloudflare Access)** |
| `/dossier-ama-vip-ask` | chat endpoint, POST, SSE | **VIP** |
| `/dossier-ama-vip-portfolio-<description>-<id>` | Worker on request from stored portfolio | **VIP** |
| `/dossier-ama-assets/…` | built files and page data | public |
| `/dossier-ama/…` | `_redirects`, 301 to the flat URL | |

Route files: `dossier-ama.tsx`, `dossier-ama-explore.tsx`, `dossier-ama-vip.tsx`,
`dossier-ama-vip-ask.ts`, `dossier-ama-vip-portfolio-{$slug}.tsx`, `dossier-ama-{$slug}.tsx` (static
routes outrank the prefix parameter route; verified in the spike). Inside `dossier-ama-{$slug}`: the
index table first, then a site by its trailing ten characters (`[a-z2-7]{10}`) that exists in its
card shard, else 404. Reserved words gain `vip` and everything beginning `vip-`: the page-data step
fails the build if any public slug starts with `vip` (a region-less site named "VIP" gets `site-`
prefixed), so no public page falls under the VIP path. Cache headers are chosen from the loader's
result (the spike showed a route's `headers()` also applies to its 404).

## 3. Slices

Each slice is one pull request that goes live and is visible to the owner. Sonnet builds against
this document; the lead reviews. Revert = revert the pull request and redeploy.

| # | Slice (what the owner sees live) | Done when |
|---|---|---|
| 1 | **New shell, flat URLs, static landing.** `drksci.com/dossier-ama` is a real landing page; the R2 explorer, unchanged, at `/dossier-ama-explore`; old links redirect (B1 items 1 and 2) | section 4 |
| 2 | **A page per site.** `/dossier-ama-<description>-<id>` with card, sources and licence, complete without JavaScript; the drawer's Share copies it (B1 item 4) | SPEC-PERMALINKS tests 1, 2, 7 on the preview; `tests/test_pages.py` |
| 3 | **Explorer inside the app.** Same explorer, now a React route; client navigation from the landing; `#/` links forwarded | smoke test unchanged and green; budgets met |
| 4 | **Results table and drawer in React**, the drawer showing the same `SiteCard` as the site page | text of drawer and page equal for 20 sampled sites; budgets met |
| 5 | **VIP sign-in.** "VIP" button; `/dossier-ama-vip` behind Cloudflare Access with Google (section 5); signed-in name shown | a non-allowlisted Google account is refused; Worker rejects requests without a valid Access token, including on workers.dev |
| 6 | **Ask the atlas (VIP).** Floating input over the map, side panel streaming the model's steps and answer, driving the explorer through client tools (section 6) | 30 questions written by the lead answered with numbers that match the engine; cost per question recorded from usage |
| 7 | **Index pages and the data section** (B2) | B2's exit tests |
| 8 | **Faster first load**: explore file split into core, names and ids (core carries map and counts in about 40 % of the bytes) | first points and facets sooner on a throttled profile; budgets met |
| S | **Stretch: portfolios** (section 7) | section 7 |

Symbology (B1 item 3) is `map.js` work in either code base: its own slice whenever there is room.

## 3a. R5: site pages and the index hierarchy (slices 2 and 7 together; owner, 2026-12-13)

The owner's direction: the landing page's region links open **static index pages**, not the explorer;
the index hierarchy runs down to **a page for every site**; all of it is generated from gold at build
time by templates, with no model call (D79). The page design is SPEC-PERMALINKS sections 1 to 6 and
SPEC-CARDS; this section fixes scope, hierarchy and cost for the release.

**Hierarchy and URLs** (flat slugs, D69 and D71; every level links up, down and into the explorer):

| Level | URL | Lists |
|---|---|---|
| Landing | `/dossier-ama` | regions with counts (links to the region pages), commodity groups |
| Region | `/dossier-ama-queensland` | counts by status and depth band; its commodities with counts; its goldfields and districts **when boundaries exist** (A1.5; until then the level is absent, never faked); its sites, paginated |
| Commodity | `/dossier-ama-gold` | regions with counts; its sites, paginated |
| Region by commodity | `/dossier-ama-gold-in-queensland` | its sites, paginated |
| Later pages | `…-page-2` | 200 sites a page, name order |
| Site | `/dossier-ama-queensland-burra-west-gold-shaft-2t645rto4x` | the card |

Rules:

- **Ontology only.** Titles, lists, counts and labels come from the ontology and vocabularies
  (status words and "Disused" from `site_status.yaml`, commodity names, depth bands, working types).
  No source id and no state named as a reason appears on an index page. A site page names its sources
  in one place only: the sources and attribution block, which is a licence condition.
- **Features in a site slug** are site attributes (commodity, working type), up to three, per D71.
  Individual openings and hazards still get no page and no sitemap entry (SPEC-PERMALINKS section 4).
- A list of fewer than ten sites gets no page of its own (merged into its parent). Sites from a
  source with `redistribute: false` get no page.
- Every page: one `h1`, breadcrumbs (Atlas, region, commodity where it applies, site), a canonical
  link on drksci.com, `noindex` on any other host, JSON-LD (`BreadcrumbList` on all; `Place` with
  coordinates on a site; `ItemList` on an index), the safety notice, and a link "Open in the
  explorer" carrying the same selection (`?a1=…&c=…`, or `?sel=<id>`). The explorer's drawer Share
  copies the site URL. Complete without JavaScript; no map on index pages in this release.
- Sitemaps at build time: an index, one file for index pages, site files by region, at most 50,000
  URLs each, canonical URLs only.
- Deterministic: the same edition gives byte-identical pages, cards and sitemaps (a test).

**Rendering and cost (D79, D80, D87).** Index pages are static. **Site pages are rendered per request by the
Worker from static data shards (D87, 2026-12-14), which replaces the static site HTML and the R2 route below for
site pages.**

- **Site payload** (`ama.pages`, Python): one JSON object per site of every region (none for a source with
  `redistribute: false`), presentation-generic, so the renderer knows no attribute: `{"v": 1, "id", "slug",
  "title", "subtitle"?, "breadcrumbs": [{label, href}], "place": {lat, lon, region}?, "status": {label, tone}?,
  "notices": [text], "sections": [{"id", "title", "blocks": [...]}], "sources": [{name, licence, attribution, url,
  retrieved}], "nearby": [{title, href, distance_km}], "explorer_href", "edition"}`. Blocks are only
  `{"t": "facts", "rows": [{"label", "value", "note"?, "doubtful"?: true, "source"?, "date"?}]}`,
  `{"t": "table", "caption"?, "columns": [...], "rows": [[...]], "more"?: n}` (at most 50 rows; `more` counts the
  rest), `{"t": "text", "paras": [...], "attribution"?}`, `{"t": "list", "items": [{"text", "href"?}]}` and
  `{"t": "note", "text"}`. Values are display strings, already formatted. A value a check flagged carries
  `doubtful: true` and its wording in `note`; it is never shown as fact. Persons' names and withheld texts
  (SPEC-MODEL M13, M14) never enter a payload. Sections, their order, labels and wording come from the attribute
  registry (`catalog/ontology/attributes.yaml` plus the `gold:` columns of `catalog/model/attributes.yaml`), the
  vocabularies and the related views (`data/gold/views/`).
- **Shards**: `<assets>/data/sites/<bucket>.json`, each `{ama_id: payload}`, sorted keys, deterministic bytes;
  `<assets>/data/sites/index.json` gives `{"v": 1, "n": <buckets>, "edition", "sites": <count>}`. The bucket of an
  id is `int(id[4:7] in base32) mod n`: the three characters after `AMA-` read as a big-endian number in the
  RFC 4648 alphabet (`A`-`Z` = 0-25, `2`-`7` = 26-31), so Python and TypeScript compute it identically; `n` is
  chosen by the generator so no shard exceeds about 250 KB, and is printed with the shard count, the largest
  shard and the total. The pages manifest records each shard's hash; a run rewrites only changed shards.
  Shard files are named by the bucket in decimal without padding (`<assets>/data/sites/17.json`); a shard's keys
  are the full upper-case id (`AMA-XXXXXXXXXX`), sorted. A site's URL is `/<base>-<slug>-<id10>`, where `id10` is
  the ten characters after `AMA-` in lower case (`/<base>-<id10>` for a site with no description); the payload's
  `slug` is the description part alone. Measured 2026-12-14: n = 4,831 shards, largest 249,848 bytes, total
  597,972,675 bytes for 136,376 payloads, about 7 minutes to generate. A payload may carry `"key_facts": [{label,
  value, doubtful?}]` (at most 6, in the order primary commodity, status, kind of site, depth, years worked,
  production or resource, document count, as the site has them).
- **Worker** (TypeScript, `apps/web`): resolves the trailing id of `/<base>-<slug>-<id>` (redirecting to the
  payload's `slug` when the description differs), reads the shard, renders the fixed template, and caches at the
  edge; an unknown id is a `no-store` 404. Fixtures for the renderer are in `apps/web/test/fixtures/site/`.
- Index pages and sitemaps stay static files; index pages link every site, and the sitemaps list every site with
  a page (50,000 URLs per file). The static site HTML files and the 17,000-page budget are retired once the
  renderer lands. What follows about R2 applies to nothing at present and is kept for list pages.

- **Generator** (`ama.pages`): deterministic templates over gold. For every page it records a
  content hash (the page's inputs, the template version and the edition's schema version) in a
  manifest committed with the data. A run renders only pages whose hash changed, removes pages for
  retired ids (a 301 to the successor where the alias table names one, otherwise 410), and
  regenerates the index and sitemap pages those changes touch. The run prints added, changed,
  removed and unchanged counts; `--dry-run` prints them and writes nothing.
- **Hosting.** The landing page and index first pages stay Worker static assets (the build prints
  the file count; it must stay under the plan's static-asset file limit, checked in Cloudflare's
  documentation, not assumed). Site pages and later list pages are too many for static assets, so
  the generated HTML goes to an **R2 bucket**, uploaded incrementally (changed objects only, by the
  manifest). The Worker is a thin passthrough for those URLs: resolve the canonical slug from the
  trailing id, `get` the object, return it with edge caching; no templating at request time.
  Objects are immutable per content hash, so a new edition is picked up without purging.
- **Schedule.** A GitHub Actions workflow runs weekly and after each data sync: dry-run report,
  then render and upload the changed pages. It reuses the caches of D79 and has no polling.
- **Credentials.** The bucket and its access are the owner's to create. Uploads use
  `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and `R2_ACCOUNT_ID` as repository secrets (or the
  existing Cloudflare token if it carries R2 write); the Worker reads through an R2 binding and
  needs no key. If they are missing the workflow reports it and stops; nothing is faked, and no
  page falls back to request-time rendering.
- A 404 under `/dossier-ama-assets` and for an unknown slug is sent `no-store`, and asset URLs
  carry the edition or a content hash, so a deploy cannot cache a miss (the R4 incident).
- The PR reports: static file count; object count and total bytes in R2; pages added, changed and
  removed on a second run against unchanged data (must be zero); Worker CPU for the passthrough
  (median and p99 over at least 200 requests on the preview) and the cache hit ratio on a second
  pass; `docs/COSTS.md` gains an R2 row (storage, write and read operations against the free
  allowance, verified in the documentation).

**Release in two steps, so the first ships without waiting on the bucket:**
R5a: the generator and manifest, the landing page's region links, region, commodity and
region-by-commodity index first pages as static assets, the index sitemap. R5b: site pages and
later list pages in R2 with the passthrough, the site sitemaps, the scheduled workflow.

**Site page content (owner, 2026-12-13, relayed by the parent session; part of D80).** Permanent
permalinks, content as rich as the data allows, built for search, with no model call. Every
sentence on a page is a template filled from fields; nothing is stated that the data does not hold.

- **Permalink:** the D71 URL, stable; the trailing id routes; a renamed or merged site 301s to the
  canonical URL.
- **Title:** `{Name}: {status word} {primary commodity} {kind}, {region}` ("New Queen Cross Lode:
  abandoned gold mine, Queensland"), dropping any part the data lacks. A locality ("near Charters
  Towers") is added only when the data carries one; there is no gazetteer yet, so none is invented.
  Titles and meta descriptions are unique across all pages: a clash is resolved by adding the next
  distinguishing fact (second commodity, working type, depth band), then the id. The meta
  description is one sentence from status, commodities, depth, era and workings.
- **Body, in this order:** `h1` name; a prose summary of two to four sentences chosen from sentence
  templates by which fields are known (kind and status, commodities, depth and how it is known,
  workings counts, era, position accuracy), so pages differ where their data differs; a facts table
  (attribute, value, how it is known: source, derived or unknown, with confidence as a word band);
  workings and features as counts by type with depth ranges (aggregates only: no positions of
  individual openings, SPEC-PERMALINKS section 4); commodities, each linking to its commodity page
  and its region-by-commodity page; nearby sites (the eight nearest within 25 km, name, distance,
  status, linked); sources and licences with the required attributions (the only place sources are
  named); "Open in the explorer"; the safety notice.
- **Breadcrumbs:** Atlas, region, primary commodity in region, site.
- **Map:** no per-view map cost (D79). A small inline SVG locator (region outline and a dot) if the
  repository already holds an outline simple enough to inline; otherwise no map in this release.
  Never a Mapbox request per page view.
- **Structured data and cards:** JSON-LD `Place` with `geo`, `BreadcrumbList`, and `isBasedOn`
  links to the source datasets; Open Graph and Twitter card tags (no image until share images
  exist); canonical. No hreflang.
- **Thin pages:** every site gets a page. A page is `noindex` (and left out of sitemaps) when the
  site has no known commodity, no status other than Unknown, no depth and no workings, that is,
  only a name and a position. The count of such pages is printed by the generator.
- **Index pages:** keyword-plain titles and an intro paragraph from aggregates (count, top
  commodities, deepest recorded sites, status split); links between region, commodity and
  region-by-commodity pages; later pages linked as previous and next; one sitemap per region and a
  sitemap index.
- **Checks in CI:** titles and meta descriptions unique across every generated page (a generator
  test, not a crawl); JSON-LD parses and matches the card on a sample; every indexable page is
  reachable from an index page or a sitemap; Lighthouse SEO at least 95 on three sample pages (one
  site, one region, one commodity), run once per pull request that touches the templates.

**Spend safeguards (owner, 2026-12-13, relayed by the parent session; binding, part of D79 and
D80).** Nothing here may cause spend the owner did not expect.

- **Uploads to R2** put only objects whose manifest hash changed; the manifest is the record of
  what is stored, and the job never lists the bucket in a loop. Before writing, the job checks
  three hard caps and fails with a report, uploading nothing, if any is exceeded: objects written
  in this run (the first full load is one declared run; after it a fixed maximum of changed
  objects per run), total objects stored, and total bytes stored. The caps are constants in the
  workflow, set from the measured first load with headroom, and changing one is a reviewed commit.
- **Worker passthrough:** every response is cached at the edge with a long lifetime, keyed by
  content hash, so reads from R2 stay low; no R2 list per request; a miss answers 404 with
  `no-store` and does no further work. If crawl bursts show in the usage figures, add a rate
  limiting rule; say in `docs/COSTS.md` how a crawler's requests are served (from the edge cache
  after the first read).
- **Workflow:** one concurrency group so runs never overlap, a job timeout, triggered weekly and
  on a data change only, and it exits early when the manifest diff is empty.
- **`docs/COSTS.md`** gains an R2 row with the current free allowance and prices taken from
  Cloudflare's documentation (not from memory), the estimated monthly storage, writes and reads
  against it, and the caps above. For every metered service already listed (Workers, Mapbox, the
  model API, Hugging Face, GitHub Actions) the table states its hard cap or budget alert, and
  which alerts are the owner's to switch on: Cloudflare billing and usage notifications for R2 and
  Workers, the GitHub Actions spending limit at zero.

**Service-wide, not only R2** (owner, same date). The safeguards cover every paid or metered
dependency: Cloudflare as a whole (Workers requests and CPU, R2, the Cache API or KV if used,
Access, rate-limit rules, logs), Mapbox (map loads, tiles, static images, geocoding), the model
API, Hugging Face, GitHub Actions (minutes, artifacts, caches) and upstream APIs. For each,
`docs/COSTS.md` states: what is metered; the free allowance, verified from the provider's
documentation; current and projected use; the guard in code (cap, cache, throttle); the owner-side
alert or limit; and a **kill switch**: one variable or flag per service that turns the metered path
off and falls back (the open map instead of Mapbox; index pages linking into the explorer instead
of site pages from R2; inference off), with how to flip it. A kill switch is added in the pull
request that introduces or next touches that service's metered path, not as a separate project;
R5b adds the ones for R2 and the Worker passthrough and fills the table's columns for every row.

**Not in R5:** status pages, district and goldfield pages, the data section pages, share images,
localities ("near" a town), the redirect map for merged ids (SPEC-PERMALINKS tests 3 and 4), Lighthouse
thresholds. Each is a later small release.

**Done when:** (R5a) every index page passes SPEC-PERMALINKS tests 1, 5, 6 and 7 on the preview;
(R5b) tests 1, 2, 5, 6 and 7 pass for a sample of 200 sites, and a second generator run on
unchanged data changes nothing; and for both: the landing page's region links go to region pages; no page text contains a
source id outside the attribution block or the retired words (Legacy); the explorer smoke test is
unchanged and green; the measurements above are in the PR.

## 4. Slice 1, concretely

Branch from main after #35 merges. Copy `spike/tanstack/` as the starting point; delete its explorer,
site route, card code and measurement scripts.

Files:

- `apps/web/package.json`, `package-lock.json` (pins of section 1; scripts `build` = `vite build`,
  `dryrun` = `wrangler deploy --dry-run`), `tsconfig.json`, `.gitignore` (`node_modules/`, `dist/`,
  `.wrangler/`, `public/dossier-ama-assets/data/`, `public/dossier-ama-assets/explore/`).
- `apps/web/vite.config.ts`: as the spike: `build.assetsDir: 'dossier-ama-assets/_app'`; plugins in
  the order `cloudflare({ viteEnvironment: { name: 'ssr' } })`, `tanstackStart({ prerender: {
  enabled: true, autoSubfolderIndex: false, autoStaticPathsDiscovery: false, crawlLinks: false,
  failOnError: true, filter: ({ path }) => path.startsWith('/dossier-ama') }, pages: [{ path:
  '/dossier-ama' }] })`, `viteReact()`.
- `apps/web/wrangler.jsonc`: **moved from the root** (delete the root file in the same PR). Keep
  `name`, `compatibility_date`, `preview_urls`, `env.production`; add `main:
  "@tanstack/react-start/server-entry"`, `compatibility_flags: ["nodejs_compat"]`, `assets: {
  binding: "ASSETS", html_handling: "drop-trailing-slash", not_found_handling: "none" }`, `cache: {
  enabled: true }`. Production routes: `drksci.com/dossier-ama`, `drksci.com/dossier-ama-*`,
  `drksci.com/dossier-ama/*` (applied by the owner's side at deploy).
- `apps/web/src/router.tsx`, `src/routes/__root.tsx` (html shell, `tokens.css`, safety line,
  `noindex` meta when `location.hostname !== 'drksci.com'` at render, and canonical links),
  `src/routes/dossier-ama.tsx` (landing).
- `src/ama/pages.py` (Track B; `python -m ama.pages`, after `ama.explore`): writes into
  `apps/web/public/`: `dossier-ama-assets/data/pages/summary.json` (edition, site count, regions with
  names and counts from `regions.json`, source count; sorted keys, no clock), `_redirects` and
  `_headers` (from `catalog/dossiers.yaml`: no base name written in code). It copies `site/` into
  `apps/web/public/dossier-ama-assets/explore/` and the `data/gold/` files the explorer reads into
  `apps/web/public/dossier-ama-assets/data/`, and writes `apps/web/public/dossier-ama-explore.html`
  from `site/index.html` with its `tokens.css`, `app.css` and `app.js` references rewritten to
  `dossier-ama-assets/explore/…`. The R2 explorer otherwise runs unchanged, except two lines in
  `site/`: `db.js` `DATA = new URL("dossier-ama-assets/data/", location.href)` and `map.js`'s
  `config.json` fetch from `dossier-ama-assets/explore/config.json` (`build_site.sh` keeps working
  if it writes its files to match). Not a `<base>` element: it would also resolve the explorer's
  `#/` history URLs against the assets path.
- `_redirects`: `/dossier-ama/explore /dossier-ama-explore 301`, `/dossier-ama/ /dossier-ama 301`,
  `/dossier-ama/* /dossier-ama-:splat 301`. `_headers`: `/dossier-ama-assets/_app/*` immutable for a
  year; `/dossier-ama-assets/data/*` `public, max-age=300, stale-while-revalidate=86400`;
  `*/index.json` and HTML `no-cache`; no overlapping rules.
- Landing content (prerendered, readable without JavaScript, D68 look from `tokens.css`): what the
  atlas is in two sentences; live counts; regions with counts, each linking to
  `/dossier-ama-explore?a1=<code>`; "Open the explorer"; the safety line; links to sources, data
  and about (about may stay the explorer's About until B2). A small inline script forwards old
  hashes: `#/site/<id>` → `/dossier-ama-explore?sel=<id>` (slice 2 changes it to the site page),
  `#/?…` → `/dossier-ama-explore?…`.
- `.github/workflows/deploy.yml` and `ci.yml`: set up Node 22, run `uv run python -m ama.pages`,
  `npm ci && npm run build` in `apps/web`, deploy with `wrangler deploy` from `apps/web` (the Vite
  plugin writes `.wrangler/deploy/config.json`; do not pass `--config`). The smoke test serves
  `apps/web/dist/client`. Keep `scripts/build_site.sh` until slice 3, unused.
- `tests/test_pages.py`: `ama.pages` output is byte-identical across two runs; summary counts equal
  gold's; `_redirects` lines are as above.

Acceptance (all in the PR, with output):

1. `uv run pytest -q`, `uv run python -m ama.checks`, smoke test against the built layout: green.
2. `/dossier-ama` complete with JavaScript disabled (Playwright, `javaScriptEnabled: false`): title,
   counts, region links, safety line present.
3. On the preview: 200 for `/dossier-ama` and `/dossier-ama-explore`; 301 for `/dossier-ama/` and
   `/dossier-ama/explore?st=ABANDONED` (query kept); no link containing `/dossier-ama/` in either
   page; canonical without a trailing slash; the `_headers` values seen on responses.
4. `npm run dryrun` lists the three production routes for `--env production`.
5. Desktop and phone screenshots of the landing for the lead.

## 5. VIP sign-in: Cloudflare Access with Google

No account system or list of ours. Access (Cloudflare One, Zero Trust) sits in front of the VIP
paths on `drksci.com`; the allowlist is individual Google accounts held **only in the Access
policy**. Addresses are never written in the repository, a workflow, a log or a test. Cloudflare One
is free for up to 50 users.

The Worker trusts nothing else: on every VIP request (page, endpoint, portfolio) it verifies the
`Cf-Access-Jwt-Assertion` header with `jose` (`createRemoteJWKSet` on
`${TEAM_DOMAIN}/cdn-cgi/access/certs`, `jwtVerify` with `issuer: TEAM_DOMAIN`, `audience:
POLICY_AUD`) and reads `email` from the payload. `ctx.access` cannot be used: Cloudflare documents
that Workers with static assets, TanStack Start among them, do not receive it. A request without a
valid token gets 403; this also closes the workers.dev host, which is not behind the drksci.com
Access application. `TEAM_DOMAIN` and `POLICY_AUD` are Worker vars (not secret). The email is used
only as the key for per-person limits and as a portfolio's owner, never logged.

Owner's steps (dashboard; once):

1. **Google OAuth client.** Google Cloud console → new project → APIs & Services → Credentials →
   Configure consent screen (Get started; app name; support email; Audience **External**; contact
   email; Create) → Create OAuth client → Web application. Authorized JavaScript origin
   `https://<team>.cloudflareaccess.com`; authorized redirect URI
   `https://<team>.cloudflareaccess.com/cdn-cgi/access/callback`. Copy the client ID and secret.
2. **Identity provider.** Cloudflare One → Integrations → Identity providers → Add → Google → paste
   the client ID and secret → Save → Test.
3. **Policy.** Access → Policies → Add: name "AMA VIP", action Allow, include rule **Emails** with
   each invited Google address. This list is the allowlist.
4. **Application.** Access → Applications → Add → Self-hosted. Destinations: `drksci.com/dossier-ama-vip`
   and `drksci.com/dossier-ama-vip-*` (if the dashboard does not accept the wildcard, add the three
   paths of section 2 separately). Policy "AMA VIP"; identity provider Google only; instant
   authentication on; session 24 h. Copy the application's **AUD tag** and the team domain into the
   Worker vars `POLICY_AUD` and `TEAM_DOMAIN` (they are not secret).
5. **Add or remove a person:** edit the "AMA VIP" policy's Emails rule. Removing someone takes
   effect at their next sign-in; to end a live session at once, revoke it under Access → Users.

Fallback only if path destinations fail on this zone: a separate host (`ama-vip.drksci.com`) as its
own Access application, served by the same Worker.

## 6. Ask the atlas (VIP)

A floating input over the map; a side panel that streams the steps as they happen (each tool call
with its arguments and result, e.g. "lookup Cairns → place, 16.92 S 145.77 E"; "radius 200 km";
"scale workings, tiers 1–2"; "1,284 sites → 37"), then a short answer that states what was set.
Client: `useChat` from `@tanstack/ai-react` with `fetchServerSentEvents('/dossier-ama-vip-ask')`.
Server: `chat({ adapter: createAnthropicChat('claude-haiku-5-5', env.ANTHROPIC_API_KEY), tools,
agentLoopStrategy: maxIterations(8), modelOptions: { max_tokens: 1024 } })` returned with
`toServerSentEventsResponse`. Model output is the one place SSE is used; static data stays cached
files. Draft prompt and tool schemas: `spike/tanstack/ask-draft/`.

**Client tools** (run in the browser against the engine and router; the server holds definitions
only): `lookup(text, kinds)` (regions, commodities, statuses, working types, site and place names
from the jump-box index; returns codes and coordinates), `set_filters({...})`, `set_area({lat, lon,
km} | clear)`, `set_scale({scale, tiers})` (registered only when the edition has scales), `get_counts({facet})`,
`select_site({id})`, `list_results({sort, limit ≤ 50})` (the current matches, ranked, with tier
and the clause that placed each).

**Server tools** (what the browser cannot do; each reads published files, never a database):
`search_records(query, ids?)` (retrieval over site embeddings and document text: needs H5),
`get_analysis(id)` (the analysis manifest of one site: which products exist, with provenance:
needs IM1 to IM4, T9), `save_portfolio({...})` (section 7).

Limits: per signed-in person 50 questions and US$1 a day; a global hard cap of US$3 a day in a
SQLite-backed Durable Object (`AskLedger`), reserved before each model call and settled from the
token usage on `RUN_FINISHED`; body at most 32 KiB; question at most 1,000 characters; a client-sent
`system` message or unknown tool is a 400; `forwardedProps` ignored (model and tools fixed
server-side); same-origin only, no CORS; `ASK_ENABLED` kill switch. Haiku 5.5 first (D49); the owner
may set Sonnet 5.5 in config for VIP use. Nothing stored except counters, unless the person saves a
portfolio. The Worker never logs message text. Secrets, set by the owner: `ANTHROPIC_API_KEY`.

Cost: about US$0.001 per simple question on Haiku 5.5 and a few times that for a multi-step
portfolio question, estimated from character counts of the drafted prompt and tools.

## 7. Stretch: portfolios

"Give me all explorable mines within 200 km of Cairns" → the chat sets the area, the `workings`
scale's top tiers (SPEC-INTEREST section 0), ranks, picks candidates and offers **Save portfolio**.

- **Page:** `/dossier-ama-vip-portfolio-<description>-<id>` (D71 style: description from the
  question, ten-character random base32 id; only the id routes). Lists the question, the steps, and
  per candidate: the card facts, the tier and the **clause that placed it** (the scale's expression,
  printed), and each analysis product that exists (imagery chips, terrain or lidar hillshade and
  derived features, plans, documents) with its source, date, licence and method. Products not yet
  made show as **pending**, never as placeholders that look like results. Analysis is never invented;
  every figure and image carries its provenance.
- **Storage and visibility:** one JSON document per portfolio in an R2 bucket bound to the Worker
  (question, steps, candidate ids, tier and clause per candidate, owner email, created date). Visible
  to signed-in VIPs only; publishing a portfolio publicly is a later owner decision (it would need
  every source to allow redistribution and nothing from the features layer).
- **Requesting missing analysis:** saving a portfolio appends its missing products to a request
  list (R2 `requests/`), which the analysis jobs (Track A; GPU and imagery jobs under D49 and D53)
  read on their schedule, order by interest tier and the requesting portfolio's rank, and run within
  a monthly compute budget; finished products are published to the analysis manifest, and the page
  fills them in on its next load.
- **Responsible indexing:** beside every result: "Explorable describes the records (recorded
  openings, depth, extent); it is not a statement about safety or legal access." Individual
  openings from the features layer still get no page; portfolios list sites only.

Dependencies, honestly: the chat, area and filters work after slice 6; ranking by "explorable" needs
the `workings` scale (A2); the printed clause needs the scale's expressions (A2); recorded openings
and depth come from the features layer (A1.3); `search_records` needs site embeddings (H5);
imagery chips and terrain need IM1 to IM4 and T9 (parked today), so until then a portfolio shows the
record and its clause, with every analysis product pending.

## 8. Not measured (one line each)

Worker CPU per site-page render and per streamed answer (Workers Free allows 10 ms; may need Paid).
`_redirects`, `_headers` and Workers Caching on a live Cloudflare response (seen only locally).
Token counts with `count_tokens`. Access wildcard destinations on this zone. Timings on a phone.

## 9. Amendments

Made on 2026-12-13 at the owner's request: SPEC section 10 and rule 13 now allow `apps/web/`,
and DECISIONS D78 records the VIP sign-in and the one model endpoint behind it (amends D61).
`spike/tanstack/` is kept only as slice 1's starting point; slice 1 moves what it needs into
`apps/web/` and deletes the spike.

Slice 1, as built (2026-12-13), differs from section 4 in these places: the production environment is
chosen when building (`CLOUDFLARE_ENV=production npm run build`), because with the Vite plugin
`wrangler deploy --env production` no longer reads `env.production`; `ama.pages` also writes the
explorer's `config.json` (the Mapbox switch of SPEC-DEPLOY 4.1) and adds one inline line to
`dossier-ama-explore.html` that moves a `?query` into the explorer's `#/?query` state, because the
unchanged explorer reads only the hash and the landing page's region links are `?a1=<code>`; every
file `ama.pages` writes is git-ignored (a committed copy would go stale when `site/` changes in
another pull request); `@tanstack/react-table` and `react-virtual` are left out of
`package.json` until the slice that uses them. Production still needs the owner's Cloudflare steps
listed in the slice 1 handoff.

**D87, the Worker side (2026-12-14).** For a GET or HEAD on `/<base>-<description>-<id>` the Worker
(`apps/web/src/site/handler.ts`) reads `<assets>/data/sites/index.json` (once per isolate) for `n`, computes the bucket
of `AMA-<ID>` (`apps/web/src/site/bucket.ts`, the twin of `ama.sitepayload.bucket`, with shared vectors), reads that
shard through the ASSETS binding, renders the payload with a plain string renderer (`render.ts`, no React; block types
`facts`, `table`, `text`, `list`, `note`; with four or more sections a section nav; a section of more than twelve table
and fact rows collapsed under its heading in `<details>`; another payload version renders a plain noindex fallback)
and answers (the shard files are named `<bucket>.json` with the bucket in decimal):

- **200** with `Cache-Control: public, max-age=300, s-maxage=86400` and `ETag: "<edition>-<id>"` (`-n` added off the
  canonical host, where the page also carries `noindex` and `X-Robots-Tag: noindex`). Why: the URL carries no edition,
  so nothing may be cached forever; the edge keeps a page a day, so a new edition reaches every page within a day of its
  deploy without a purge, and crawlers are served from the edge after the first render; browsers revalidate after five
  minutes and get a 304 from the ETag, which costs no render. A matching `If-None-Match` gets 304.
- **301** to the canonical URL (query kept, `public, max-age=86400`) when the description differs or the id is upper case.
- **404** with `no-store` when the shard or the id is missing.
- A missing or unreadable `index.json` makes every site URL a 404 (`no-store`) and is read again on the next request.

**The page (owner, 2026-12-14: "engaging, polished, visual, not walls of text and tables").** A hero with the name,
status, region and lede beside an inline SVG locator (a coarse outline of Australia, schematic, about seventy points, in
`src/site/locator.ts`; no request); the first facts block as key-fact tiles; a sticky section nav; sections as cards, long ones
collapsed; facts as label and value cards, a doubtful one hatched and flagged with its note; lists as chips; long
paragraphs open in place; nearby sites with distance bars. **Live map** (owner, 2026-12-14, amends D79's "never a Mapbox request per page view"): a Mapbox GL band at the head of the
page, centred on the site, satellite with labels and places in 3D terrain, a relief (hillshade) view and a terrain map,
switched by buttons. A small fixed inline script starts it only when the explorer's `config.json` names Mapbox with its
public token (the explorer's own switch); without it, or without JavaScript, the band stays hidden. One map load per page
view by a browser that runs JavaScript (crawlers mostly do not). Australian LiDAR (Geoscience Australia) as an overlay is
not built: its services refused requests from the build machine (CloudFront 403), so no endpoint was verified.

No site id is bundled into the Worker (the `canonical.json` lookup is gone). Parsed shards are kept in the isolate (eight
at most, keyed by edition and path). The `<assets>` folder is `<base>-assets`, as in the registry. A static file matching
a site URL is served before the Worker runs, so the data step must write no site HTML files. Slugs beginning `vip` are
never site pages.

**Slice 3, as built (2026-12-16).** The explorer is the route `src/routes/dossier-ama-explore.tsx`, prerendered to
`dossier-ama-explore.html` beside the landing page. Its markup stays in `site/index.html`, the one source:
`ama.pages` reads it with the standard library's HTML parser into `<assets>/data/pages/explorer.json` (title,
description, the body's attributes, each top-level body element with its inner HTML byte for byte), and the route
renders those elements as direct children of `<body>` (the explorer's CSS keys on `body[data-route]` and
`body > …`), with `data-route` set from the route's `staticData`. `ama.pages` refuses a `site/index.html` that holds
anything the route would drop (another script, another stylesheet, other head content, loose text). After React has
hydrated, the route adds the unchanged `site/app.js` (copied to `<assets>/explore/`) as a module script in `<head>`,
once per document; it is `modulepreload`ed, so it downloads while React loads. Measured locally (headless Chromium,
static server, six alternating loads each): navigation to first points, median 842 ms before and 914 ms after;
to facets ready, 2,129 and 2,327 ms. The `?query` to `#/?query` move is an inline head script (and the same function
on a client navigation). Stylesheets: each route links its own (`src/styles/app.css` for the landing page,
`site/app.css` for the explorer, both content-hashed now), because the two style the same elements; React 19 never
removes a stylesheet it inserted, so the explorer takes the landing page's out when it is reached by client
navigation, and leaving the explorer (back to the landing page) reloads the page (`onLeave`), since the explorer
never releases its map, worker and listeners. Not changed in this slice: old `#/site/<id>` links still forward to
the explorer (`?sel=`), not to the site page (slice 2's remainder, with the drawer's Share, both in `site/` and the
smoke test). `scripts/build_site.sh` is deleted, as section 4 planned.

**Drill-down on index pages (owner, 2026-12-16: "by working type ... and by depth or length in graduated bands";
"ideate first, then do").** Every region, commodity and region-by-commodity index page shows a row of working-type chips
with counts, each a link to a static page of that list's sites with that kind of working; a measured type's page adds a
row of band chips. The facets, their slugs and the bands are the vocabulary `catalog/ontology/working_facet.yaml`
(near-synonym working types merged: shafts with winzes and raises, declines with inclines, adits with portals, tunnels,
drives and crosscuts, trenches with costeans, alluvial workings with diggings, dumps with tailings). A site is in a facet
when gold's `workings_summary` view has a member stated present or a positioned opening linked to it, or its own
`working_type` is a member. Bands: shafts and declines by depth (under 10, 10 to 30, 30 to 100, 100 to 300, 300 m and
more), reading the deepest recorded working of the type, else the site's `depth_m`; adits and tunnels by length (under
30, 30 to 100, 100 to 300, 300 to 1,000, 1,000 m and more), reading the site's `length_m`; a site with neither is under
"Not recorded", which is a chip and a page like the others. A facet or band with fewer than ten sites has no chip (a
band is shown unlinked with its count) and no page, as MIN_LIST says for every list. URLs follow `<commodity>-in-<region>`:
`/dossier-ama-shafts-in-queensland`, `/dossier-ama-gold-shafts-in-queensland`, `/dossier-ama-gold-shafts`,
`/dossier-ama-shafts-100-to-300-m-deep-in-queensland`, `/dossier-ama-adits-and-tunnels-length-not-recorded-in-queensland`. 689 pages on 2026-12-16 (1,022 index pages in all), all in the pages sitemap.
"Open in the explorer" on these pages carries the parent list's selection: the explorer has no facet for these types yet.
On a phone each chip row scrolls sideways in one line and a one-line script brings the current chip into view.
