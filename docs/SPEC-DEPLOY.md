# Deployment and design integration: `drksci.com/dossier-ama`

AMA's interface is a static application served under `/dossier-ama`, the first of a
`/dossier-{application}` family. It is built and deployed from this repository, looks
like drksci.com, and does not couple its release cadence or data size to the main site.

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
- `wrangler.jsonc` declares a Worker named `dossier-ama` with static assets only: no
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
Domain, adding these two routes to the `dossier-ama` Worker sends exactly those paths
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

Not verified: the exact Wrangler environment syntax and commands (task T5 checks them
against current documentation before the first real deploy).

## 4. Deploy workflow and secrets

`.github/workflows/deploy.yml`: on push to `main` it builds and runs `wrangler deploy` (the
`workers.dev` preview Worker); on a pull request it builds and uploads a preview version;
a manual run with `production` ticked deploys the `production` environment, which is the
only thing that adds the drksci.com routes; with no secrets it builds and skips the
deploy with a notice. Deploys run from GitHub Actions, not from an agent session.

| Secret | Where | For |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | Actions secret in `drksci/ama` | token with Workers Scripts edit (and Workers Routes edit for variant 1) |
| `CLOUDFLARE_ACCOUNT_ID` | Actions secret in `drksci/ama` | account to deploy into |

No Mapbox key. The map is MapLibre with an open basemap. Mapbox is not a data source for
anything; if it is ever wanted as a basemap it is a public, URL-restricted client token
supplied at build time.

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
  cached briefly. Set with the static-assets headers file. Not yet configured and not
  verified against current Cloudflare documentation.
- The 25 MB per-file cap in this repository is also inside the static-assets per-file
  limit reported for Workers (not re-verified here).

## 7. Acceptance tests (task T5)

1. The built site loads at `/<base>/` and at `/` with no failed requests.
2. A deep link `#/site/<ama_id>` opens that site directly.
3. `site/` contains no absolute `/...` or `http://localhost` URL (a grep test).
4. On the preview URL a `Range` request for a Parquet file returns 206.
5. Screenshots at 1280 and 390 px in both themes, compared by eye with a drksci page.
