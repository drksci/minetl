# Roadmap

Written by the lead on 2026-12-13 as the single prioritised plan across every dossier,
surface and platform component. Task ids are those of [docs/DELEGATION.md](docs/DELEGATION.md);
decisions are in [docs/DECISIONS.md](docs/DECISIONS.md). Once task OS1 lands this file is
generated from the OpenSpec change records and checked in CI, so it cannot drift.

Order of priority, and why:

1. **Make what is live good.** The atlas is public at drksci.com/dossier-ama and the owner
   finds it cumbersome. Fix that first.
2. **Lay the platform everything else stands on**: the data store, identifiers, cards,
   interest ranking. Interest ranking gates the order of all acquisition work.
3. **Ship the first Prospecta product** on one district, end to end.
4. **Add evidence layers** (imagery, terrain, documents, plans) in interest order.
5. **Depth**: 3D, guidebooks, paid analysis, more jurisdictions.

One delegated session works on the repository at a time, so stages are sequences, not
parallel tracks. Research and design run alongside.

## Where things stand

| Surface or component | State |
|---|---|
| **AMA atlas** (`/dossier-ama`) | **live in production**; 115,997 sites from 7 sources; opens over Australia, first points in about a second |
| Pipeline, 7 sources, entity resolution, storage port, licence bibliography | done (T1, T2, T3, T7, licences) |
| Deploy and CI, map module with optional Mapbox | done (T4, T5, M1); Mapbox mode not yet seen with a real token |
| Hugging Face | design done; private test slice published and read back (H0 slice) |
| Identifiers | grammar, validator and site and source mappings done; crosswalk and resolver to do |
| Specs written, nothing built | explorer redesign, live resources and proxy, source registry, imagery, plans dataset, water forecast, prospecting, maps and guides, cards, permalinks, interest, versioning, 3D, exports |
| **Prospecta** (`/dossier-prospecta`) | not started; name under review |
| drksci.com Dossiers index | AMA listed (owner's parent session); Prospecta to add when live |

## Stage 0. Housekeeping (now)

| # | Item | Task | Model, effort | State |
|---|---|---|---|---|
| 0.1 | OpenSpec tree, back-filled change records, generated roadmap, CI check | OS1 | Sonnet medium, Haiku low for back-fill | next to start |
| 0.2 | Settle the Prospecta name (or return to Goldspur) | lead | lead | in progress |
| 0.3 | README, notices | T6 | Haiku low | queued |

## Stage 1. An explorer people can use (AMA)

| # | Item | Task | Model, effort | Depends on |
|---|---|---|---|---|
| 1.1 | Clickable prototype on real data, then a design pass; owner reacts before any build | UX0 | Sonnet for plumbing, **Opus high** for design | in progress |
| 1.2 | Ontology in gold: site kind, commodity groups, size, era | O1, UX5 | Sonnet medium; Opus high reviews mappings | |
| 1.3 | Facet engine, chips, URL state | UX1 | Sonnet medium | 1.1 |
| 1.4 | Layout, results tied to the map, site drawer, phone sheets, keyboard | UX2 | Opus high design, Sonnet medium wiring | 1.3 |
| 1.5 | Area: state entry view, breadcrumbs, jump box, radius and polygon | UX3 | same | 1.4 |
| 1.6 | District and goldfield boundaries (VIC, WA, QLD), gazetteer for search | R1 subset | Sonnet medium | registry |
| 1.7 | Workings and hazards layer: WA abandoned mines, QLD abandoned mines, VIC shafts | T8 | Sonnet medium | |
| 1.8 | Loading console, Site Induction, empty states, density, symbology | UX4 | Opus high design, Sonnet wiring | 1.4 |

Outcome: the four audit tasks in SPEC-UX section 1 can each be done in under a minute.

## Stage 2. Platform

| # | Item | Task | Model, effort | Depends on |
|---|---|---|---|---|
| 2.1 | Interest inputs, then calibration (this orders every queue after it) | I1, I2 | Sonnet medium; Opus high for calibration | 1.2 |
| 2.2 | Cards for every entity | C1 | Sonnet medium | |
| 2.3 | Hugging Face mirror, licence gate, dataset cards, edition manifest | H1, H3 | Sonnet medium; Opus high reviews the gate | 2.2 |
| 2.4 | Permalink pages rendered by the Worker, sitemaps | S1 | Sonnet medium | 2.2 |
| 2.5 | Identifier crosswalk and resolver | ID1, ID2 | Sonnet medium | |
| 2.6 | Version stamps on every analysis output | V1 | Sonnet medium | |
| 2.7 | Resource registry as data, weekly health check | R1 | Haiku low entries, Sonnet medium checker | |

## Stage 3. Prospecta, first product: one district end to end

| # | Item | Task | Model, effort | Depends on |
|---|---|---|---|---|
| 3.1 | Prospecting module on the Palmer River fixture: evidence layers, deterministic scoring, validation | P1 to P3 | Opus high (scoring, validation), Sonnet medium (plumbing) | 2.1 |
| 3.2 | First map sheet as PDF, house cartography | PM1 | **Opus high** design, Sonnet medium build | 3.1 |
| 3.3 | `/dossier-prospecta` Worker, index and sheet pages (production route is the owner's) | PM2 | Sonnet medium | 3.2 |
| 3.4 | Send to Gaia, Garmin and other apps | export tasks | Sonnet medium | 3.1 |
| 3.5 | Weather port and wet-area footprint; five-site slice | W1 | Sonnet medium | |
| 3.6 | Catchments and runoff, reusing a maintained hydrology library | W2 | Opus high | 3.5, terrain |
| 3.7 | Forecast tables, archive and scoring; conditions view and card badges | W3, W4 | Sonnet medium; Opus high design | 3.6 |

## Stage 4. Evidence layers, in interest order

| # | Item | Task | Model, effort | Depends on |
|---|---|---|---|---|
| 4.1 | Per-site terrain and hydrology metrics | T9 | Opus high | |
| 4.2 | Imagery chips, historical and current, with provenance | IM1, IM3 | Sonnet medium | 2.3 |
| 4.3 | Acquisition queue; NT and SA document adapters; QLD after its download test | Q1, DS1 onward | Sonnet medium | 2.1, 2.3 |
| 4.4 | Plans pipeline: evaluation on a labelled sample, then stages 1 to 7 | PL1, PL2 | Opus high (evaluation), Sonnet medium | 4.3, GPU credit |
| 4.5 | Proxy for live resources; geology, tenure and hydrology overlays in the explorer | R2 | Sonnet medium; Opus high review | 2.4, 2.7 |
| 4.6 | Historical aerial photographs | IM2 | Sonnet medium; lead reads the licence | 4.2 |

## Stage 5. Depth

| # | Item | Task | Model, effort |
|---|---|---|---|
| 5.1 | Claude pass on tier-1 documents (departmental publications only until company-report terms are settled) | PL3 | Sonnet medium; lead reviews prompts and budget |
| 5.2 | Georeferenced and vectorised plans | PL4 | Opus high |
| 5.3 | 3D site model, levels 0 and 1 at the fixture | T10 | Opus high |
| 5.4 | Guidebooks as PDF and EPUB by locality, goldfield and region | B1 to B4 | Opus high design, Sonnet medium build |
| 5.5 | Tenements; remaining state adapters; other countries | T11, DS, IM4 | Sonnet medium |
| 5.6 | Switch the canonical store to Hugging Face; first public, citable edition | H2 | Sonnet medium; lead reviews |
| 5.7 | Interlaken evaluation (private) | M2 | Sonnet medium |

## Parked, with the reason

| Item | Why |
|---|---|
| Detecting integration (Goldfall, Goldray) | owner: not now; an extension point is kept in the prospecting spec |
| Community field notes and photos | needs moderation, privacy and licence design first |
| Inferred disturbance footprints | experimental; no accuracy evidence yet |
| AntV L7 | no gain at this scale; revisit when its version 3 is stable |
| Serving the public site from Mapbox Interlaken | its beta terms allow internal evaluation only |

## Waiting on the owner

| Item | Unblocks |
|---|---|
| South Australia's licence confirmed by the publisher; decision to make the repository public | any public dataset or public repository |
| Publishers' position on open-file company reports (QLD and SA first) | public plan images; Claude analysis of company reports |
| Test that Queensland report files download from a GitHub Actions runner | the first document adapter |
| Hugging Face credit or PRO | GPU jobs; viewer on private datasets |
| `ANTHROPIC_API_KEY` secret | stage 5.1 |
| Confirm a Mapbox style shows on the preview with the real token | switching the live map |
| Name: trademark and business-name checks | selling anything under the name |
| Run `openspec init --tools claude`, or approve it in the lead session | OpenSpec skills for agents (the rest does not need it) |
| drksci's real dark-theme token values | exact colours in dark mode |
| Production deploys | every release to drksci.com |
