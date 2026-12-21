# Deployment and design integration: `drksci.com/dossier-ama`

AMA's interface is a static application served under `/dossier-ama`, the first of a
`/dossier-{application}` family. It is built and deployed from this repository, looks
like drksci.com, and does not couple its release cadence or data size to the main site.

> **Changed by SPEC-APP slice 1 (2026-12-13).** The deployable is now `apps/web/` (TanStack Start on
> one Worker with static assets), not a static-only `dist/` from `scripts/build_site.sh`. Where this
> document differs, this box wins; the sections below describe the earlier layout and stay for history.
>
> - Build: `uv run python -m ama.pages` writes `apps/web/public/` (data files, the explorer copied from
>   `site/`, `_redirects`, `_headers`), then `npm ci && npm run build` in `apps/web` writes
>   `apps/web/dist/`. `scripts/build_site.sh` was removed in slice 3 (2026-12-16).
> - URLs are flat (D69): `/dossier-ama` (prerendered landing), `/dossier-ama-explore` (the explorer,
>   a route of the app since slice 3, still on `#/` state), files under `/dossier-ama-assets/`; old `/dossier-ama/...` paths
>   redirect (`_redirects`). Hashed app files are immutable; data is cached five minutes; pages revalidate.
> - Config is `apps/web/wrangler.jsonc`. Production routes are `drksci.com/dossier-ama`,
>   `drksci.com/dossier-ama-*` and `drksci.com/dossier-ama/*` (still owner-applied, manual run only).
>   Amended 2026-12-14: the three routes are now the single pattern `drksci.com/dossier-ama*`, because an exact route does
>   not match a URL with a query string (`/dossier-ama?utm_source=x` reached the main site and was a 404).
> - The Cloudflare Vite plugin picks the Wrangler environment **at build time**: `CLOUDFLARE_ENV=production
>   npm run build` writes the Worker `drksci-ama-dossier-production` with the routes into `dist/server/`;
>   `wrangler deploy --env production` against the default build changes nothing (the deploy config is
>   redirected to `dist/`). `deploy.yml` sets the variable only for the production run, and passes no `--env`.
> - Wrangler is the version pinned in `apps/web/package.json` (4.173.1), not `wrangler@4`.
> - Mapbox: `ama.pages` writes `config.json` for the explorer from the same `AMA_MAP` and
>   `MAPBOX_PUBLIC_TOKEN` variables, to a git-ignored file.

## 1. What was found

- **drksci.com is served by a Cloudflare Worker, `drksci-site`, built from
  `drksci/drksci-fumadocs`** (Next.js with fumadocs on OpenNext), with the whole hostname
  attached as a Custom Domain, deploys on merge to `main`, and preview URLs for other
  branches. This comes from the parent session's reading of that repository; this
  session could not attach it, so it is reported, not verified here.
- `drksci/drksci`, which this session did read, is the retired Astro site on Vercel.
- The site repository already proxies some first path segments to another origin (a
  multi-zone pattern), which would be the precedent for option (c) below.
- Verified in Cloudflare's documentation: a Worker on a **route** takes precedence over
  a Worker on a **Custom Domain** for the same hostname, and can pass requests on to it.
- The drksci design tools describe a token system (`--ds-*`), light and dark themes and
  a block catalogue.
- Quinten's `apps/web/app/dossier` is the precedent for the word: a map-led, curated,
  data-backed brief on one subject, built inside its host app with bundled JSON.

## 2. Pattern

| Option | Verdict |
|---|---|
| (a) Separate static-assets Worker, routed at `drksci.com/dossier-ama*` | **Chosen.** Independent deploys, no server code, nothing bundled into the main site |
| (b) Sub-app inside the main site build | Rejected: couples AMA's data size and releases to the site |
| (c) Main site proxies `/dossier-*` to other hosts | Fallback for the production route only, if the apex is not on Cloudflare's proxy |

How it works:

- `scripts/build_site.sh` assembles `dist/<base>/` (default base `dossier-ama`) with
  `index.html` and `data/gold/`. Because files sit under the base path inside `dist/`,
  request paths map straight to files with no rewriting.
- `wrangler.jsonc` declares a Worker named `drksci-ama-dossier` with static assets only: no
  script, no bindings, no secrets at runtime.
- The app uses hash routes (`#/site/<ama_id>`), so deep links need no server fallback.
- Every URL in `site/` is relative. The data base is `new URL("data/", location.href)`.
- Large data never goes through Worker code. While it fits (files under 25 MB) it is a
  static asset; when a layer moves to object storage (SPEC section 8) the browser reads
  it from that bucket's own domain by range request.

Run so far: the build script, and the built `dist/dossier-ama/` served locally and
driven in headless Chromium (loads, filters, opens a site, no console errors).
**Not run: any deploy.** This session has no Cloudflare credentials.

## 3. Production route (prepared, not applied)

**Chosen: zone routes on AMA's own Worker.** Because a route outranks the site's Custom
Domain, adding these two routes to AMA's own Worker (`drksci-ama-dossier-production`, see below) sends exactly those paths
to AMA and leaves everything else with `drksci-site`. The site repository needs no
change, AMA deploys independently, and the same two lines generalise to
`/dossier-{application}`.

```jsonc
// wrangler.jsonc, env.production
"routes": [
  { "pattern": "drksci.com/dossier-ama",   "zone_name": "drksci.com" },
  { "pattern": "drksci.com/dossier-ama/*", "zone_name": "drksci.com" }
]
```

Two patterns, not `dossier-ama*`, which would also match `/dossier-amazing`.

The routes live only in the `production` environment of `wrangler.jsonc`. A normal
deploy publishes the preview Worker on `workers.dev` and touches nothing on drksci.com.
Production is a separate, manual run of the deploy workflow with `production` ticked,
after the preview has been checked. **It has not been run and must not be run without
the owner's go-ahead.** Rollback: delete the two routes (dashboard, or deploy with them
removed); the paths fall back to the main site at once.

Rejected for now: a service binding from `drksci-site` with a rewrite in the site
repository. It works and follows that repository's existing proxy pattern, but it needs
a change and a production deploy of the main site for every new application, and gains
nothing over a route. It becomes the better choice only if AMA needs the site's
sign-in or its header rendered by the site.

Checked in task T5 against Cloudflare's current Wrangler documentation (configuration,
environments, commands, Version URLs) and with `wrangler deploy --dry-run` (Wrangler 4.173.1,
no credentials; it parses the file, reads `dist/` and, for `--env production`, lists the two
routes). What that showed:

- A static-assets-only Worker needs only `name`, `compatibility_date` and `assets`; `main`
  is optional. The file was valid.
- `env.production` with `routes` is valid. `routes` is **not** inherited, so it must be
  there. `assets` **is** inherited, so the copy inside `env.production` was redundant and is
  removed (the dry run reads the same 24 files without it).
- **Correction:** an environment deploys a *separate Worker* named `{name}-{env}`, so
  production is `drksci-ama-dossier-production`, not `drksci-ama-dossier`. The routes belong to that
  Worker; the `workers.dev` Worker `drksci-ama-dossier` is unaffected.
- With routes present `workers_dev` defaults to false, so production has no `workers.dev`
  address. `preview_urls` is inheritable, so it is set false in `env.production`.
- Wrangler warns when environments exist and no `--env` is given; the workflow passes
  `--env ""` for the top-level Worker and `--env production` for production.
- The token that deploys routes needs Workers edit for the Worker and `Workers Routes Write`
  on every affected zone (documented under Workers authorization).

## 4. Deploy workflow and secrets

> **Proposed successor (2026-12-21, D150, not built):** once data lives on the Hub, production deploys are
> made by `ama deploy` on the owner's machine with the `wrangler` login already there, reading the latest
> Hub edition; by hand, a launchd timer or the self-hosted runner. No Cloudflare credential is held on
> Hugging Face. See [SPEC-PIPELINE.md](SPEC-PIPELINE.md) section 14.

`.github/workflows/deploy.yml`: on push to `main` it builds and runs `wrangler deploy --env ""`
(the `workers.dev` Worker `drksci-ama-dossier`); on a pull request from this repository it builds and runs
`wrangler versions upload --env ""` (Version URL, needs preview URLs enabled, see below);
a manual run with `production` ticked deploys `--env production`, which is the only thing
that adds the drksci.com routes, and the workflow refuses any deploy not on `main`. Every run
first does `wrangler deploy --dry-run`, which needs no credentials. With no secrets
(or on a fork pull request) it builds, dry-runs, and skips the deploy with a notice. The
deployed URLs are written to the job summary. Wrangler is pinned to major version 4
(`wrangler@4`). Deploys run from GitHub Actions, not from an agent session.

Settings the owner must change by hand: the two secrets below; Cloudflare dashboard, Workers
and Pages, `drksci-ama-dossier`, Settings, Domains and routes: Version URLs (preview URLs) on (the
config also sets `preview_urls: true`; it takes effect on the first deploy) and a
`workers.dev` subdomain for the account; the first `wrangler deploy` must have created the
Worker before pull request previews can be uploaded to it (not verified that
`versions upload` can create a Worker).

| Secret | Where | For |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | Actions secret in `drksci/ama` | account API token from the "Edit Cloudflare Workers" template; scope it to the one account, and to the drksci.com zone only for the production run (Workers Routes Write) |
| `CLOUDFLARE_ACCOUNT_ID` | Actions secret in `drksci/ama` | account to deploy into |

### 4.1 Mapbox for display (DECISIONS D39; built in M1)

The explorer opens on MapLibre with OpenStreetMap tiles unless a public Mapbox token is
supplied at build time. The switch is DELEGATION M1 and does not gate the production route.

- **Map module.** `site/map.js` is the only file that names a map library. It exports
  `createMap(container, {extent})` (async; resolves once the point layers exist),
  `setPoints(geojson)`, `fit(bounds)`, `onSiteClick(fn)`, plus `resize()` and `mapProvider()`.
  It loads the chosen library itself (MapLibre 4.7.1 from jsDelivr; Mapbox GL JS 3.36.0 from
  `api.mapbox.com`), so `index.html` names no map library. The library is chosen at run time
  from `config.json` next to `index.html`: `{"map": "mapbox" | "maplibre", "mapboxToken": "pk..."}`.
  A missing file, a missing token or `"maplibre"` means MapLibre. If Mapbox fails to start
  (rejected or URL-restricted token, CDN down) the map falls back to MapLibre.
- **Build.** `scripts/build_site.sh` writes `dist/<base>/config.json` from `AMA_MAP` and
  `MAPBOX_PUBLIC_TOKEN` (an empty token forces `maplibre`) and adds a `no-cache` header rule for
  it. `deploy.yml` passes `vars.MAPBOX_PUBLIC_TOKEN` and sets `AMA_MAP=mapbox` only when the
  variable is non-empty; a step prints only "set" or "not set". The dev tree `site/` has no
  `config.json` and runs MapLibre.
- **Tests.** `tests/ui_smoke.mjs` runs against MapLibre and asserts no request goes to any
  `mapbox.com` host. When `MAPBOX_PUBLIC_TOKEN` is in the environment (CI passes the variable)
  it adds one pass in Mapbox mode with the same extent and first-points checks. A token
  URL-restricted to `drksci.com` is refused on `127.0.0.1`, so that pass reports "SKIP" rather
  than failing; to exercise it in CI the token must also allow the test origin, or the pass is
  run against a deployed preview by hand.
- **Token.** A public `pk.` token, URL-restricted to `drksci.com` and the workers.dev preview
  host (Mapbox does not support wildcards; a path may be added). It is a repository variable,
  never a secret and never committed. `secrets.MAPBOX_SECRET_TOKEN` is read only by the
  manually run Interlaken evaluation job, never by the site build.
- **Mapbox mode.** Style `outdoors-v12` with a Satellite toggle (`satellite-streets-v12`); our
  points are a clustered GeoJSON source added on every `style.load`, with the same colours.
  The Mapbox logo and attribution stay on. No code reads pixels or elevation from Mapbox
  tiles, or caches or exports them.
- **What Mapbox supplies.** Basemap, satellite and terrain styles, hillshade and 3D
  terrain in the live map, with the Mapbox logo and attribution left in place.
- **What it never supplies.** Any input to analysis; anything stored in a data layer;
  any basemap in a PDF, EPUB, static image, offline pack or "Send to" export. Those use
  open sources (research/mapbox-terms.md has the clauses).
- **Our data on the map.** Site points come from our own files (`points/*.json` now,
  PMTiles later), drawn as a layer over the Mapbox style. This works in both libraries.
- **Interlaken.** A beta, so internal evaluation only and not on the public site. The
  evaluation (DELEGATION M2) adds an `interlaken` publish adapter beside the storage
  port: gold Parquet to FlatGeobuf, upload, quote the tiling cost, publish to a private
  tileset, and report limits met. Parquet stays canonical because Interlaken has no export.
- **Cost.** 50,000 map loads a month are free, then $5.00 per 1,000; a load is counted
  on every map initialisation whatever the tile source. Tiling has a free monthly
  allowance (10,000 MB, 20 compute units) that one publish of our points should sit
  inside; not measured.

Rollback of a bad deploy: redeploy the previous commit (the build is deterministic from
the repository), or roll back the Worker version in the Cloudflare dashboard.

## 5. Looking like drksci.com

The drksci design system (read through its design tools) is flat and almost monochrome:
paper, ink, mute and hair colours; Inter for text and JetBrains Mono for labels; square
corners; no shadows or gradients; separation by space; five "plotter pen" hues as the
only colour, used only where colour carries meaning.

Rules for AMA's interface:

- Use the site's tokens by their own names (`--ds-color-paper`, `--ds-color-ink`,
  `--ds-color-mute`, `--ds-color-hair`, `--ds-pen-*`, `--ds-font-*`, `--ds-space-*`,
  `--ds-step-*`). No colour, size or spacing literal in `site/`.
- Tokens arrive as one generated file, `site/tokens.css`, written by a script from the
  design system's token export. It is a consumed artefact, regenerated, never edited.
  The better end state is a small tokens package or stylesheet published by the site
  that AMA links to; that needs a change in the site repository and is a follow-up.
- Both themes: light and dark values come from the tokens. **Backgrounds are
  achromatic in both**: paper, sunken, raised and hair are neutral greys, near-white in
  light and near-black in dark. No tinted or coloured background anywhere; colour is
  only ever a pen on a mark, a line or a word. (The design sheet reported navy dark
  values; the owner confirmed those are not the drksci backgrounds, so they are not
  used. The site's `--ds-color-*` roles resolve to its own background tokens, which is
  why linking the site's stylesheet is the end state.)
- Status colour uses pens only: abandoned = pink, closed = amber, rehabilitated = teal;
  every other status is ink at mute strength. Each has a text label and a mark.
- No rounded corners, shadows or gradients.

Component inventory, reuse before invent:

| AMA element | drksci block or rule | Notes |
|---|---|---|
| Filter bar and panels | `Window` (title-bar frame for interface content) | plain controls, one-pixel edges |
| Result list, sources table, status map | `Table` with `Mark` for status cells | numeric columns aligned |
| Headline counts | `Stat` | number, label, the condition it holds under |
| Site description, provenance footer | `Prose`, `Colophon` | provenance set small in mono |
| Map, 3D view, time slider | `Frame` and `Player` (stage plus floating bars) | the one frame for anything interactive |
| Not-yet-built panels | `Pending` | |
| New: map legend, attribution strip | none exists | small, token-only |

These blocks are React components inside the site; AMA is a static page, so it
reproduces their look in plain CSS from the tokens, and does not import them.
Shared header and footer: copy the site's markup into the page shell as a generated
partial, and link back to drksci.com; do not iframe.

Making `/dossier-{application}` a template: the build script already takes the base
path from `AMA_BASE_PATH`; the Worker name, route pair and tokens file are the only
other per-application values. Extracting `scripts/build_site.sh`, `wrangler.jsonc`, the
deploy workflow and the shell partial into a template repository makes the next
application configuration.

## 6. Headers, caching, limits

- Same origin for page and data, so no CORS today. A bucket on its own domain must
  allow `Range` and expose `Content-Range` and `Accept-Ranges`.
- `index.json` and `sources.json` must not be cached for long; Parquet files can be
  cached briefly. Verified: `_headers` is supported natively by Workers static assets.
  It is a plain text file named `_headers` at the root of the assets directory (not
  served itself); each block is a URL path then indented `Name: value` lines; one `*`
  splat per pattern; matching rules are additive and a header set twice is comma-joined,
  so rules must not overlap; it does not apply to responses generated by Worker code
  (there is none here); at most 100 rules, 2,000 characters a line. `scripts/build_site.sh`
  writes `dist/_headers` (paths include the base path): `Cache-Control: no-cache` (stored,
  revalidated on every request) for `index.html`, `index.json` and `sources.json`, and
  `public, max-age=300` for Parquet. Everything else keeps Cloudflare's default.
  Not exercised: the headers were not seen on a live response; Wrangler's dry run does not
  report them.
- Static-assets limits (Cloudflare Workers limits page): **25 MiB per file** on both plans;
  **20,000 files per Worker version on Free, 100,000 on Paid** (the higher count needs
  Wrangler 4.34.0 or later). This repository's 25 MB cap is inside the per-file limit.
  The built site is 24 files today.

## 7. Acceptance tests (task T5)

1. The built site loads at `/<base>/` and at `/` with no failed requests.
2. A deep link `#/site/<ama_id>` opens that site directly.
3. `site/` contains no absolute `/...` or `http://localhost` URL (a grep test).
4. On the preview URL a `Range` request for a Parquet file returns 206.
5. Screenshots at 1280 and 390 px in both themes, compared by eye with a drksci page.

## 8. Three products under `drksci.com/dossier/` (D152, 2026-12-21; proposed, not built)

The owner: "split out these dossiers -- the data product (everything in HF) goes under
drksci.com/dossier/minetl, and we just show status and dataset / table cards there, facets etc.; the
explorer becomes /dossier/stope, and the index pages / other project become /dossier/mines or
something -- spec and doc it, but only build what's required to produce progress now".

This replaces, for these three products, the rule of D63 and D69 that every page is one hyphenated
segment with no nested path. That is a reversal of a recorded owner decision and is stated here as
such; SPEC-PERMALINKS section 1 carries a pointer. Goldspur's `/dossier-goldspur-…` pages are not
covered by the owner's words and are left as they are until the owner says.

### 8.1 Products and routes

| Product | Prefix | What it is | Rendering |
|---|---|---|---|
| **minetl** | `/dossier/minetl` | the data product: the pipeline and the Hugging Face estate | static, generated from edition manifests and the catalogue at build |
| **stope** | `/dossier/stope` | the explorer: today's map and filter rail | static shell, application in the browser |
| **mines** | `/dossier/mines` | the atlas reader: index pages, site pages, dossiers | index pages prerendered; site pages by the Worker on request, as today |

On the name `mines`: the naming rule (plural noun for what is inside) gives `mines`, and it is kept.
`atlas` was considered, as the project's own word, and not chosen: `mines` says what a reader finds.

| Route | Page |
|---|---|
| `/dossier/minetl` | status: latest edition, each source, each Job, badges |
| `/dossier/minetl/datasets/<repo>` | a card per repository and bucket, raw or materialised (D149), with its Hub link |
| `/dossier/minetl/tables/<repo>/<table>` | a table card: schema, rows, licence, kind, edition |
| `/dossier/minetl/sources/<source_id>` | a source: publisher, licence, cadence, status history |
| `/dossier/minetl/facets/<facet_id>` | a facet card (D151): inputs, executor, outputs, eval score, cost |
| `/dossier/minetl/ontology/<vocabulary>` | vocabularies and attributes |
| `/dossier/minetl/licences`, `/costs`, `/progress` | licences, COSTS.md, the backlog |
| `/dossier/stope` | the explorer; state in the query string and hash as today |
| `/dossier/stope/vip…` | the VIP routes of SPEC-APP, behind Cloudflare Access |
| `/dossier/mines` | landing |
| `/dossier/mines/<index slug>` | country, region, field, commodity-in-region and group index pages |
| `/dossier/mines/site/<description>-<id>` | a site page and its dossier; only the trailing id routes (D71 unchanged); `-v<n>` for a version |
| `/dossier/mines/model/<model id>` | a 3D model page |
| `/dossier/<product>/assets/…` | each product's built files and page data |

**The name minetl** is the product name of the pipeline and data product. It appears in the titles
of that site and on every Hugging Face card ("part of minetl", with a link to `/dossier/minetl`);
minetl links to every repository. Repository ids stay as D113 (`drksci/ama`, `drksci/ama-*`): they
name the data, are already cited in this design, and a rename buys nothing a card title does not.

### 8.2 Mechanics

The same static-assets Worker pattern and the same build script, with the base path as a parameter
(`--base /dossier/minetl`). One Worker and one route per product, so each is deployed on its own by
`ama deploy <product>` with local `wrangler` (D150). Route patterns follow the finding of
2026-12-14 (an exact route does not match a URL with a query string): `drksci.com/dossier/minetl*`,
`drksci.com/dossier/stope*`, `drksci.com/dossier/mines*`. [U: not dry-run for these patterns.]
`drksci.com/dossier` itself belongs to the main site and is outside this specification.

### 8.3 Redirects

Every existing `drksci.com/dossier-ama*` URL answers **301** to its new home, in one hop, from one
table (`apps/web/redirects.yaml`), which generates the Worker's rules and the tests. The old route
`drksci.com/dossier-ama*` stays bound, to the `mines` Worker, for as long as the redirects are served.

| Old | New | Note |
|---|---|---|
| `/dossier-ama` | `/dossier/mines` | |
| `/dossier-ama-explore`, `/dossier-ama-explore.html`, `/dossier-ama/explore` | `/dossier/stope` | query string kept; the browser keeps the `#` state |
| `/dossier-ama-<anything>-<id>`, `/dossier-ama-<id>` | `/dossier/mines/site/<canonical description>-<id>` | the id at the end routes, as now; one hop straight to the canonical form |
| the same with `-v<n>` | `/dossier/mines/site/…-<id>-v<n>` | |
| `/dossier-ama-<region>`, `/dossier-ama-<commodity>-in-<region>`, other index slugs | `/dossier/mines/<slug>` | slug unchanged |
| `/dossier-ama-about` | `/dossier/mines/about` | |
| `/dossier-ama-data`, `/dossier-ama-data-source-<source id>` | `/dossier/minetl`, `/dossier/minetl/sources/<source id>` | |
| `/dossier-ama-model-<model id>` | `/dossier/mines/model/<model id>` | |
| `/dossier-ama-vip`, `-vip-ask`, `-vip-portfolio-…` | `/dossier/stope/vip…` | the Cloudflare Access policy must cover the new paths first |
| `/dossier-ama/<path>` (already redirected) | the new home directly | no chain through the flat URL |
| `/dossier-ama-assets/…` | served unchanged until both stope and mines have moved, then 301 to the product's assets | cached pages keep working meanwhile |

An unmatched `/dossier-ama…` path answers 404, not a redirect to a landing page. Sitemaps, canonical
links, Open Graph URLs, the permalinks written into Hub cards and into published tables (`url`
columns), and the 22 or more references in the repository change with the move that owns them. Tests
for the table are in the `fast` tier: every row, a query string, a version suffix, an unknown path.

### 8.4 What is built now, and what later

**Now, with slice 1 (S1.6 and S1.7), only this:** a minimal `/dossier/minetl`: the status of the one
live source and the eighteen imported ones, the dataset cards for `drksci/ama` and `ama-sources`,
and the table cards for `au_qld_minocc`, generated from the edition's manifests at build. The
explorer and the reader stay where they are.

**Later, as two small items before `data/` leaves git:** the explorer to `/dossier/stope` (RT1) and
the reader to `/dossier/mines` (RT2), each with its rows of the redirect table. They are placed
after the Queensland slices, where no slice is changing the page build.

**Everything else on minetl** is added by the task that creates the thing it describes: a facet card
by EN1, the ontology pages by ON1, costs and progress pages when a reader asks for them.
