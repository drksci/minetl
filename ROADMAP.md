# Roadmap

Written by the lead on 2026-12-13 and adopted as the working plan (DECISIONS D59). Task
ids are those of [docs/DELEGATION.md](docs/DELEGATION.md).

## Rules

0. **This is a public website and index, not a service**: static pages, the explorer and
   downloadable files. No public API, accounts or keys (D61).

1. **Every milestone ends with something deployed to production and usable.**
2. **At most three items in progress at once**: the milestone being built, the review or
   design for the next one, and one light chore. Nothing else starts until one finishes.
3. **Specification work only for the next milestone.** Everything already specified
   beyond that is parked as proposed; no new specs for parked work.
4. **Design by Opus at high effort or the lead; Sonnet builds only against an approved
   design; Haiku does chores.** Filter with cheap deterministic steps before any model.
5. One delegated session works on the repository at a time.
6. Production deploys are run by the owner's parent session after a preview is checked.

Dates are estimates in working days from 2026-12-14 and assume the owner reacts to each
preview within a day. Nothing below has been timed before, so treat them as rough.

## In production now

AMA atlas at drksci.com/dossier-ama: 115,997 sites from 7 sources, opens over Australia,
first points in about a second, Mapbox basemap with MapLibre fallback (seen on the
preview by the owner's parent session at `29a5907`; production follows its next deploy).

## Milestones

### M1. An atlas that feels good  (in progress; target: preview day 2, production day 3)

The explorer redesigned on the merged map module with the Mapbox basemap.

| Scope | |
|---|---|
| Facet rail with live counts | commodity (grouped, include and exclude), status, state, year, has production, legacy; kind and interest tier where the data supports them, marked provisional |
| Area | state entry view with counts, breadcrumbs, one jump box (names, ids, coordinates), radius |
| Site drawer over the results | card facts, sources and provenance, nearby, open in maps |
| Paths | the explorer at `/dossier-ama/explore`; a small static landing at `/dossier-ama/`; old shared links forwarded |
| States | "Digging up…" loader with real steps, Site Induction on first run, empty states that say what to remove |
| Everything in the URL; phone layout; keyboard; light and dark |

Exit: the four tasks in SPEC-UX section 1 each done in under a minute on the preview;
smoke test and budgets pass (first points under 2 s, facet update under 100 ms);
desktop and phone screenshots reviewed by the lead; owner approves; production deploy.

| Work | Who | Model, effort |
|---|---|---|
| Design and build in `site/` (UX1 to UX4, the gold fields the facets need) | one delegated session | **Opus, high** |
| Review at the preview | lead | |

Left out of M1 on purpose: polygon drawing, density mode, district boundaries, overlays.
They join when their data exists.

### M2. The atlas is a site  (target: day 7)

`/dossier-ama/` is the landing page and the index of everything, branching into static,
crawlable pages (owner direction, DECISIONS D60). M1 already moves the explorer to
`/dossier-ama/explore` and ships a small static landing; M2 builds the rest.

| Scope | |
|---|---|
| Landing | what it is, live counts, state picker, featured sites, entry to the explorer, sources and licences; plain HTML |
| Index pages, static and interlinked, every URL one flat segment (`/dossier-ama/gold-in-queensland`) | by state; by commodity; by status; state by commodity ("gold in Queensland"); by district or goldfield as boundaries arrive; each paginated, with counts, breadcrumbs, a light map, and a link to the same selection in the explorer |
| One page per site | the card (provenance, licence, version), rendered by the Worker on request and cached, complete without JavaScript |
| Data section, static and generated from the pinned edition and the registry (Quinten's console adapted to a public reader, read-only) | `/data/` overview with editions, counts, downloads and how to cite; `/data/sources/` and one page per source (publisher, access, licence, cadence, sync history, row counts, field mappings, known issues); `/data/tables/` and one page per table (schema, keys, sample rows); `/data/ontology/` (vocabularies with each source's raw values and counts); `/data/pipeline/` (stages, versions, changelog); `/data/licences/` |
| Search visibility | canonical URLs from the id scheme, sitemap index split by type, JSON-LD (Place, Dataset, BreadcrumbList, ItemList), titles and descriptions generated from the data, no thin pages (an index with too few sites is merged upward or marked noindex), robots and llms.txt in line with drksci.com |

Tasks C1, S1, S2, S3. Exit: any site's URL and any index URL opens a complete page with
JavaScript off; the sitemap index validates and is submitted; every explorer selection
links to its index page and back; production deploy.
Design: Opus, high (page templates). Build: Sonnet, medium.

### M3. Data refreshes itself  (target: day 10)

The scheduled sync already runs; this adds the Hugging Face mirror with the licence gate,
dataset cards and edition manifest, and the site build reading a pinned edition.
Tasks H1, H3, V1 (stamps). Exit: a scheduled run publishes an edition with no hands; the
live atlas shows its edition; CI gates block a bad sync. Build: Sonnet, medium; Opus,
high, reviews the gate.

### M4. Goldspur v0  (target: day 15)

`/dossier-goldspur` live with a small set of goldfield map sheets for tier-1 Queensland
fields, each with its method and sources, and "Send to" exports (GPX, KML, GeoPDF).
Tasks P1 to P3 cut to what a first sheet needs, PM1, PM2, P7.
Exit: at least three sheets downloadable in production; entry on the drksci.com Dossiers
index. Design: Opus, high (cartography and scoring), lead review. Build: Sonnet, medium.

### M5. Conditions  (target: day 19)

Water forecast v1: event-driven, tier 1, on Goldspur and as badges on AMA site cards.
Tasks W1 to W4. Exit: a daily run in production for a week with its funnel counts and a
first score against gauges. Design: Opus, high. Build: Sonnet, medium.

## Backlog: specified, parked, not started

| Item | Tasks | Note |
|---|---|---|
| Document acquisition queue and the plans dataset | Q1, DS, PL1 to PL4 | NT and SA first; Queensland after its download test; company reports private until publishers answer |
| Imagery chips and per-site terrain | IM1 to IM4, T9 | |
| Resource registry; map overlays as static files, or a narrow pass-through where a licence forbids a copy | R1, R2 | no public API (D61) |
| Workings and hazards layer; district boundaries | T8, R1 subset | feeds M1's later refinements |
| Interest calibration | I1, I2 | M1 shows provisional tiers only |
| Identifier crosswalk and resolver | ID1, ID2 | |
| Guidebooks as PDF and EPUB | B1 to B4 | |
| 3D site models | T10 | |
| Claude pass on tier-1 documents | PL3 | |
| Tenements; other countries; Interlaken evaluation | T11, IM4, M2 (task) | |
| Switch the canonical store to Hugging Face; first public edition | H2 | |
| OpenSpec tree and generated roadmap | OS1 | light chore between milestones, never a blocker |
| Parked by decision | detecting integration; community notes and photos; inferred footprints; AntV L7 | |

## Waiting on the owner

| Item | Unblocks |
|---|---|
| South Australia's licence confirmed by the publisher; decision to make the repository public | any public dataset or public repository |
| Publishers' position on open-file company reports (QLD and SA first) | public plan images; Claude analysis of company reports |
| Test that Queensland report files download from a GitHub Actions runner | the first document adapter |
| Hugging Face credit or PRO | GPU jobs; viewer on private datasets |
| `ANTHROPIC_API_KEY` secret | stage 5.1 |
| Goldspur: formal trade mark and business-name checks | selling anything under the name |
| Run `openspec init --tools claude`, or approve it in the lead session | OpenSpec skills for agents (the rest does not need it) |
| drksci's real dark-theme token values | exact colours in dark mode |
| Production deploys | every release to drksci.com |
