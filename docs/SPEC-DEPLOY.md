# Deployment and design integration: `drksci.com/dossier-ama`

AMA's interface is a static application served under `/dossier-ama`, the first of a
`/dossier-{application}` family. It is built and deployed from this repository, looks
like drksci.com, and does not couple its release cadence or data size to the main site.

## 1. What was found

- `drksci/drksci` (read on 2026-12-13) is an Astro 5 site deployed to **Vercel**, with
  Cloudflare used for DNS only in that repository's infrastructure code. It has no
  Worker, no `/dossier*` route and no published design package.
- The drksci design tools describe a different, Fumadocs-based system with `--ds-*`
  tokens, light and dark themes and a block catalogue. That points to
  `drksci/drksci-fumadocs` as the live site. **That repository could not be attached to
  this session, so what serves the apex today, and how, is unverified.**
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

Two variants, depending on what serves `drksci.com`:

1. **Apex is proxied by Cloudflare** (a Worker, or an orange-cloud record). Add to
   `wrangler.jsonc` and deploy:
   ```jsonc
   "routes": [
     { "pattern": "drksci.com/dossier-ama",   "zone_name": "drksci.com" },
     { "pattern": "drksci.com/dossier-ama/*", "zone_name": "drksci.com" }
   ]
   ```
   Two patterns, not `dossier-ama*`, which would also match `/dossier-amazing`. The
   main site needs no change. Rollback: remove the routes and deploy again; the path
   falls through to the main site.
2. **Apex is DNS-only on another host** (Vercel, per `drksci/drksci`). Worker routes do
   not fire on DNS-only records. Add one rewrite in the site repository that proxies
   `/dossier-ama` and `/dossier-ama/:path*` to the Worker's `workers.dev` host, through a
   reviewed pull request with a preview. Rollback: revert that pull request. Not verified:
   that range requests pass through such a rewrite.

Which variant applies must be checked in the repository that serves the apex. Neither
has been applied; see DECISIONS.md D8.

## 4. Deploy workflow and secrets

`.github/workflows/deploy.yml`: on push to `main` it builds and runs `wrangler deploy`;
on a pull request it builds and uploads a preview version; with no secrets it builds and
skips the deploy with a notice.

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
- Both themes: light and dark values come from the tokens.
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
