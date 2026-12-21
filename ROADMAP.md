# Roadmap

Written by the lead on 2026-12-13 and adopted as the working plan (DECISIONS D59). Task
ids are those of [docs/DELEGATION.md](docs/DELEGATION.md).

## Rules

0. **This is a public website and index, not a service**: static pages, the explorer and
   downloadable files. No public API, accounts or keys (D61).

1. **Every milestone ends with something deployed to production and usable.**
2. **At most three items in progress at once, per track**: the milestone being built, the
   review or design for the next one, and one light chore.
3. **Specification work only for the next milestone.** Everything already specified
   beyond that is parked as proposed; no new specs for parked work.
4. **Design by Opus at high effort or the lead; Sonnet builds only against an approved
   design; Haiku does chores.** Filter with cheap deterministic steps before any model.
5. One delegated session per track (data, site), each inside its own directories.
6. Production deploys are run by the owner's parent session after a preview is checked.

Dates are estimates in working days from 2026-12-14 and assume the owner reacts to each
preview within a day. Nothing below has been timed before, so treat them as rough.

## Release cadence (owner, 2026-12-13)

Material progress is released and live as soon as it is ready, not saved for a milestone.

- Every merge that changes what a visitor sees (a data edition, or the site) is a release.
  Pushes to `main` deploy to workers.dev automatically; the lead checks that build and sends
  the parent session "release Rn: main SHA, what changed, what to check"; the parent runs
  the production deploy the same day.
- Work is cut so that each track has something releasable at least daily: a step that
  cannot ship in a day is split, and a pull request that is good enough ships with its
  defects listed for the next session.
- Fetchers page every service to the end and record the service's own count beside the
  rows fetched; a mismatch without a written reason fails the fetch.

| Release | Date | main | What went live |
|---|---|---|---|
| R0 | 2026-12-13 | `e4f8541` | first production deploy: 115,997 sites, 7 sources |
| R1 | 2026-12-13 | `4a27aa0` (run 49115692493) | data: 136,563 sites, 12 sources (Tasmania, ACT, GA deposits and occurrences, Victorian mineral points); 1,184 national sites placed in regions |
| R2 | 2026-12-13 | `3e5e59c` (run 49117879619; #35 merged as `aa29395`) | redesigned explorer: query chips, breakdown rail, region entry view, site drawer, pen-plot Mapbox basemap, phone layout |
| R2.1 | 2026-12-13 | `1e78ab5` (run 49123853412; #47) | resizable and collapsible panels; light by default; basemap with country and state outlines, major roads, cities and towns; contour lines at site scale |
| R2.2 | 2026-12-13 | `76480ff` (run 49127169503; #52) | results and drawer show what matched the filters; radius set by dragging on the map; contours legible at town scale; R2.1 screenshots taken by a ruled-out route removed |
| R3 | 2026-12-13 | `1f72372` (run 49129331760; #55) | Depth facet: depth of workings (Queensland and Victoria records), copies counted once |
| R2.3 | 2026-12-13 | `5ef3162` (run 49131300483; #53) | one plain word per status (Mothballed), the status group "Disused", no source-specific facet notes, the search box marks what was typed |
| R2.4 | queued (owner, 2026-12-13) | fresh Opus high session after R2.1 | site labels at site scale: name, and a second line of fine-stroke feature icons with short text (shaft with depths, adit, decline, open cut, battery), with collision handling; the fine-stroke symbol set; drawn from the features layer and richer as attributes land |
| (data) | 2026-12-13, merged as `0809ab7`, not a visible release | A1.3 | workings and hazards layer in gold: WA 192,523 features, Victoria 29,246 shafts; a completeness check on every fetch. Queensland openings follow in A1.3b, linked to sites by key |
| R4 | 2026-12-13 | `8bf3478` (run 49134736527; #54) | flat root URLs (D69) and a landing page: `/dossier-ama` landing, the explorer at `/dossier-ama-explore`, old `/dossier-ama/` links and `#/` hashes redirect (slice 1 of SPEC-APP). Incident: for about 3 minutes after the deploy the edge served a cached 404 for `/dossier-ama-assets/explore/pages.js` and the explorer showed "Loading…"; it cleared on the default 404 TTL. Follow-up in slice 2: content-hashed or edition-versioned asset URLs, and `no-store` on 404s under `/dossier-ama-assets` |
| R4.1 | 2026-12-13 | `ad0efce` (run 49139599223; #59) | the landing page's footnote says "Disused" |
| R5a | 2026-12-13 | `c6f926b` (run 49141150595; #60) | the landing page's region links open static region pages; region, commodity and region-by-commodity index first pages (301) with counts, breadcrumbs, canonical, JSON-LD and "Open in the explorer"; the index sitemap (D80) |
| R5b-1 | 2026-12-13 | `6cb0450` (run 49149087706; #62) | site names on index pages open static site pages: 16,322 site pages (facts table, workings as aggregates, nearest sites, breadcrumbs, JSON-LD); other sites still open in the explorer; old site URLs redirect to the canonical one |
| R5b-2 | next, not started (owner, 2026-12-13: stop after R5b-1) | `docs/handoffs/2026-12-13-lead-4.md` | the remaining site pages from R2 with upload caps (SPEC-APP section 3a, D80); first upload only from the merged workflow |
| R5 | planned | A1.4 B2 and B3, attribute capture, A2 | ontology facets (kind, commodity groups); depth, production and size where sources carry them; the Workings scale with described tiers and its scale page (D74) |

## In production now

AMA atlas at drksci.com/dossier-ama (releases R1 to R5a verified on production by the parent session; R5b-1 verified there too): a landing page; the explorer over 135,963 sites from 12 sources with query chips, panels, a
basemap with outlines, roads and towns, match highlighting, radius select, a Depth facet and one-word statuses;
static region, commodity and region-by-commodity index pages; static site pages for the 16,322 sites those pages list.
Work stopped here on the owner's direction; first two live bugs, then R5b-2 (`docs/handoffs/2026-12-13-lead-4.md`).

**Current work (owner, 2026-12-13, D81 and D82): complete ingestion.** Full source data first, then map, as one
catalogue-driven layer with data on Hugging Face. Design and milestones M1 to M7: [docs/SPEC-INGEST.md](docs/SPEC-INGEST.md).
What is and is not ingested, per table and layer: [docs/SOURCE-COMPLETENESS.md](docs/SOURCE-COMPLETENESS.md).
This supersedes the order of A1.8 and H1 to H2 below; R5b-2 and the site track wait for M5.

## Two tracks, in parallel

The owner's order (2026-12-13, DECISIONS D64): **data ingestion is the top priority, and
the landing page and explorer continue at the same time.** One session per track, split
by directory so they do not collide; the limit on work in progress counts per track.

| | Track A: data | Track B: site |
|---|---|---|
| Owns | `src/ama/` (except `explore.py`), `catalog/`, `data/`, `tests/` for data, `sync.yml` and data workflows | `site/`, `apps/web/`, `src/ama/explore.py`, `src/ama/pages.py`, `tests/ui_smoke.mjs`, `deploy.yml` |
| Session | Sonnet, medium; lead reviews harmonisation and the licence gate | Opus, high |

**Contract between them.** The site reads gold only through `data/gold/index.json` and
the files it lists. Track A may **add** columns to gold and files to the index, never
rename or remove one without a version bump agreed here; Track B treats every column
beyond today's `schema.GOLD_SITES` as optional and shows a facet as disabled when its
column is absent. The explorer's compact file is written by `src/ama/explore.py` (Track
B) from the gold tables, so `gold.py` and `schema.py` have one owner (Track A). Ids are
`ama_id` as today. When Track A publishes a new edition, the site rebuilds from it with
no code change.

## Track A milestones

### A1. All data in  (in progress; target: day 6)

Every current mine, occurrence and deposit source for every jurisdiction ingesting end to
end, on a schedule, into a published edition.

| Step | Scope | Exit |
|---|---|---|
| A1.1 Reach test | from a GitHub Actions runner: Tasmania (MRT), NT geoserver, Queensland report files, Victoria's document search; each recorded as reachable, or as in progress with what was tried | a report in the pull request; **nothing is marked blocked without the owner's approval** |
| A1.2 Remaining site sources | Geoscience Australia EarthResource layers beyond the one in use (mineral deposits, operating mines, critical minerals); Tasmania through the State Growth ArcGIS service; Victoria's sibling layers; ACT recorded as having none | each passes the per-source data contract and floors |
| A1.3 Workings and hazards | WA abandoned mines inventory, Queensland abandoned mines, Victorian shafts, as the `feature` entity | gold features linked to sites |
| A1.4 Harmonise to the ontology | site kind, commodity groups, size class, era, added to silver and gold (additive) | mappings reviewed by the lead; counts per term published |
| A1.5 Naming layers that feed site records | Victorian goldfields, WA mineral fields, Queensland mining districts, the national gazetteer once its licence is settled | `district` on gold sites where a boundary exists |
| A1.6 Published editions | Hugging Face mirror on every clean sync: licence gate on (South Australia to the private repository), dataset cards, edition manifest and tag | a scheduled run publishes a tagged edition with no hands |
| A1.7 Operations | incremental sync, failure issue, drift and dedupe checks in CI, a generated status table per source | every source shows its last sync, rows and state |
| A1.8 Scale inputs and site attributes | every attribute a source publishes, captured per SPEC-UOD (capture list in SPEC-ATTRIBUTES, audit in SOURCE-ATTRIBUTES): depth and extent of workings, production, resources, size from related tables, years, operator, references, publisher page; inputs for the three scales of D74; calibration follows as A2 | the coverage of SOURCE-ATTRIBUTES per step |

**A1.8 steps**: the ranked capture list in SPEC-ATTRIBUTES (Queensland depth first: 10,340 sites from data
already committed, 13,125 with Victoria), each step per SPEC-UOD. A1.8c is the first data release (Depth facet).

Exit for A1: a scheduled run succeeds for every reachable source; a tagged edition
exists; the status table is live; the production atlas is rebuilt from that edition.

### A1.4 to A1.8 are built on the value model (D77)

[docs/SPEC-UOD.md](docs/SPEC-UOD.md) is the core data design: every record carries every
attribute; every value carries provenance, confidence, basis and its source record; unknown and
not applicable are explicit; inferred values are apart and opt-in. Build order (SPEC-UOD section
12): U1 the attribute registry, value-model module, companions on today's columns and the
contract; U2 the ontology columns (SPEC-ONTOLOGY B2 and B3) on that model; U3 the explorer's
Unknown buckets, coverage, provenance in the drawer and the minimum-confidence control; U4 onward
attribute capture per source (depth and workings first, Queensland first); inferred values last.

### A2. Scales and calibration  (target: day 8)   Opus, high.

The `workings`, `prospect` and `notable` scales of SPEC-INTEREST section 0, each with
described tiers defined as expressions (CEL or equivalent); `workings` first, calibrated on
Queensland. Exit: tiers per scale in gold, selectable in the explorer, and a scale page per
scale showing its rules against the data. Includes site text embeddings (H5) for concept
clauses and retrieval.
### A3. Refresh and editions as the canonical store  (H2; target: day 10)

## Track B milestones


### B1. An atlas that feels good  (in progress; target: preview day 2, production day 3)

The explorer redesigned on the merged map module with the Mapbox basemap.

| Scope | |
|---|---|
| Facet rail with live counts | commodity (grouped, include and exclude), status, state, year, has production, legacy; kind and interest tier where the data supports them, marked provisional |
| Area | state entry view with counts, breadcrumbs, one jump box (names, ids, coordinates), radius |
| Site drawer over the results | card facts, sources and provenance, nearby, open in maps |
| Paths | the explorer at `/dossier-ama-explore`; a small static landing at `/dossier-ama`; old shared links forwarded |
| States | "Digging up…" loader with real steps, Site Induction on first run, empty states that say what to remove |
| Everything in the URL; phone layout; keyboard; light and dark |

Exit: the four tasks in SPEC-UX section 1 each done in under a minute on the preview;
smoke test and budgets pass (first points under 2 s, facet update under 100 ms);
desktop and phone screenshots reviewed by the lead; owner approves; production deploy.

| Work | Who | Model, effort |
|---|---|---|
| Design and build in `site/` (UX1 to UX4, the gold fields the facets need) | one delegated session | **Opus, high** |
| Review at the preview | lead | |

Left out of B1 on purpose: polygon drawing, density mode, district boundaries, overlays.
They join when their data exists.

### B2. The atlas is a site  (target: day 7)

`/dossier-ama` is the landing page and the index of everything, branching into static,
crawlable pages (owner direction, DECISIONS D60). B1 already moves the explorer to
`/dossier-ama-explore` and ships a small static landing; M2 builds the rest.

| Scope | |
|---|---|
| Landing | what it is, live counts, state picker, featured sites, entry to the explorer, sources and licences; plain HTML |
| Index pages, static and interlinked, every URL one flat segment (`/dossier-ama-gold-in-queensland`) | by state; by commodity; by status; state by commodity ("gold in Queensland"); by district or goldfield as boundaries arrive; each paginated, with counts, breadcrumbs, a light map, and a link to the same selection in the explorer |
| One page per site | the card (provenance, licence, version), rendered by the Worker on request and cached, complete without JavaScript |
| Data section, static and generated from the pinned edition and the registry (Quinten's console adapted to a public reader, read-only) | `/data/` overview with editions, counts, downloads and how to cite; `/data/sources/` and one page per source (publisher, access, licence, cadence, sync history, row counts, field mappings, known issues); `/data/tables/` and one page per table (schema, keys, sample rows); `/data/ontology/` (vocabularies with each source's raw values and counts); `/data/pipeline/` (stages, versions, changelog); `/data/licences/` |
| Search visibility | canonical URLs from the id scheme, sitemap index split by type, JSON-LD (Place, Dataset, BreadcrumbList, ItemList), titles and descriptions generated from the data, no thin pages (an index with too few sites is merged upward or marked noindex), robots and llms.txt in line with drksci.com |

Tasks C1, S1, S2, S3. Exit: any site's URL and any index URL opens a complete page with
JavaScript off; the sitemap index validates and is submitted; every explorer selection
links to its index page and back; production deploy.
Design: Opus, high (page templates). Build: Sonnet, medium.

### B3. Goldspur v0  (target: day 15)

`/dossier-goldspur` live with a small set of goldfield map sheets for tier-1 Queensland
fields, each with its method and sources, and "Send to" exports (GPX, KML, GeoPDF).
Tasks P1 to P3 cut to what a first sheet needs, PM1, PM2, P7.
Exit: at least three sheets downloadable in production; entry on the drksci.com Dossiers
index. Design: Opus, high (cartography and scoring), lead review. Build: Sonnet, medium.

### B4. Conditions  (target: day 19)

Water forecast v1: event-driven, tier 1, on Goldspur and as badges on AMA site cards.
Tasks W1 to W4. Exit: a daily run in production for a week with its funnel counts and a
first score against gauges. Design: Opus, high. Build: Sonnet, medium.

### App slices and Stretch: VIP chat and portfolios  (proposed in docs/SPEC-APP.md; after R2)

The site moves to TanStack Start on the same Worker in releasable slices (SPEC-APP section 3):
new shell, flat URLs and static landing; a page per site; the explorer inside the app; results and
drawer in React; VIP sign-in (Cloudflare Access with Google); "Ask the atlas" for VIPs; index pages
and data section (B2); faster first load. **Stretch, sequenced last and never delaying the
slices:** a chat over the map that builds saved portfolios ("explorable mines within 200 km of
Cairns") with per-site facts, the tier clause and whatever analysis exists, requesting the rest.
Depends on A2 (workings scale), A1.3 (features), H5 (embeddings), IM1 to IM4 and T9 (parked).
Design: Opus, high (done in SPEC-APP); build: Sonnet, medium to high per slice.
State (2026-12-16): slice 1 shipped as R4; slices 2 and 7's index pages as R5a, R5b-1 and D87 (open: the drawer's
Share and old `#/site/` links to the site page; the data section); **slice 3 built** (branch `claude/app-slice-3`,
`docs/handoffs/2026-12-16-app-slice-3.md`), not released; slice 4 next; slices 5 and 6 wait on the owner's Access setup.

## Backlog: specified, parked, not started

**minetl**, the independent data product designed on 2026-12-21 (pipeline, Hugging Face estate, enrichment,
modelling), has its own architecture and backlog: [docs/minetl/ARCHITECTURE.md](docs/minetl/ARCHITECTURE.md)
and [docs/BACKLOG.md](docs/BACKLOG.md) (D153, D155). **AMA is deprecated (owner, 2026-12-21, D162):** no further development; its site keeps serving as it is.
The rows below are kept as the record of what was planned; where H2, Q1, DS, IM1 to IM4, T9, T10 and T11
overlap, minetl does that work for its own estate.


| Item | Tasks | Note |
|---|---|---|
| Document acquisition queue and the plans dataset | Q1, DS, PL1 to PL4 | NT and SA first; Queensland after its download test; company reports private until publishers answer |
| Imagery chips and per-site terrain | IM1 to IM4, T9 | |
| Resource registry; map overlays as static files, or a narrow pass-through where a licence forbids a copy | R1, R2 | no public API (D61) |
| Workings and hazards layer; district boundaries | T8, R1 subset | now in A1 |
| Interest calibration | I1, I2 | now A1.8 and A2 |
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
| Send the drafted email to the Geological Survey of Queensland (`docs/outreach/gsq-report-files.md`) | Queensland report files, which refuse automated download |
| Hugging Face credit or PRO | GPU jobs; viewer on private datasets |
| `ANTHROPIC_API_KEY` secret | stage 5.1 |
| Goldspur: formal trade mark and business-name checks | selling anything under the name |
| Run `openspec init --tools claude`, or approve it in the lead session | OpenSpec skills for agents (the rest does not need it) |
| drksci's real dark-theme token values | exact colours in dark mode |
| Production deploys | every release to drksci.com |
