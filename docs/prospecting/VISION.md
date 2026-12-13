# Prospecting in AMA: vision

**Status:** product direction for a prospecting module inside AMA. Nothing here is built.
The scores in the appendix are the lead's judgement, not measurements. The technical
design is [SPEC-PROSPECTING.md](../SPEC-PROSPECTING.md); mockups are in
[mockups/](mockups/index.html).

## Positioning

**An honest prospecting map: where gold could have travelled and settled, why the map
thinks so, how sure it is, and whether you are allowed to be there.**

Three things make it different from a heat map: every score opens into its evidence;
confidence and access are on the map with the same weight as prospectivity; and the
model publishes how well it finds occurrences it was not shown.

## Who it is for

Two primary personas share one core and differ in depth and language.

| | Weekend prospector or detectorist (amateur path) | Exploration geologist or consultant (professional path) |
|---|---|---|
| Job | Pick somewhere worthwhile and legal to go this weekend | Select areas and generate targets; justify them to someone else |
| Today | Forum hearsay, old maps, a state tenure viewer in another tab, a GPS app | Desktop GIS, a dozen government portals, manual compilation |
| Frustration | Cannot tell good ground from worked-out ground, or whether access is legal; nothing works in the field | Days of data wrangling before any thinking; provenance lost on the way |
| Delight | "Three places within two hours, why each, what you need to go there, and it is on my GPS" | "Every layer sourced, every threshold cited, exportable, and I can change the weights" |
| Language | plain words, a few numbers | units, thresholds, citations |

Secondary, served by the same data without their own features in v1: the fossicker
planning a legal trip (the access layer is theirs), the historian (site pages and
historic imagery), and whoever is responsible for safety around old workings (the
hazard layer).

## The product in v1: seven hero features

1. **Target cards that explain themselves.** A ranked list of places, each with a
   one-line reason, the three components that drove the score, a confidence grade, and
   an access verdict. Opening a card shows the full breakdown: each component's
   contribution, the inputs with source and licence, the thresholds with citations.
   Amateurs read the summary; professionals audit the detail and can re-weight.
2. **Follow the gold upstream.** Click any creek or any target and see the catchment
   above it, the known lodes and old workings inside it, and the path between. This is
   the mental model of alluvial prospecting, made clickable.
3. **Access first.** Tenure, fossicking areas, parks and reserves, and exclusion zones
   on the map, and a verdict on every target: allowed with a licence, permission
   needed, or not allowed. Where the data cannot say, the verdict is "unknown, check
   before you go", never a guess.
4. **Hazards.** Recorded shafts and workings with a stand-off distance, on the map and
   inside every export.
5. **Confidence and a scorecard.** A layer showing where the evidence is thin, and a
   published hindcast: of known occurrences withheld from the model, what share fell in
   its top-ranked ground. Unvalidated scores are labelled as hypotheses.
6. **Send to...** One action that puts the targets, access polygons, hazards and an
   offline overlay into the app or device the person already uses (GPX, KML/KMZ,
   georeferenced PDF, tile packs), with attribution and safety notes inside the files.
7. **A print-quality field map and evidence report** for an area: a georeferenced PDF
   that works on paper and in a phone map app, and a report a professional can attach.

## Not now

| Concept | Why not yet |
|---|---|
| Importing detector survey sessions; sending field plans to a phone app | Explicitly deferred. The data model keeps an extension point for user-supplied observation layers (SPEC-PROSPECTING) |
| Community observations and shared notes | Moderation, privacy and the incentive to keep finds secret; high risk for little early value |
| Alerts on saved areas | Needs accounts and a server; the atlas is static |
| Full offline app | Exports to existing apps cover the field in v1 |
| 3D "see under the ground" | The north star in SPEC-3D; prospecting overlays join it when it exists |
| Route planning, road and river conditions | External feeds and liability; link out instead |
| Other commodities and deposit models | Ship alluvial gold first; the model is built to take others |
| Tenement application and investor pack templates | The evidence report covers most of it; templates later |

## Responsible use

Part of being useful, not a footer.

- Access and hazards are shown before prospectivity on the amateur path.
- The product never suggests entering land where access is not allowed or unknown
  without saying so on the card and in the export.
- Heritage: recorded heritage places are exclusion zones; the text says not to disturb
  old workings, structures or artefacts.
- Every map, card, report and exported file carries: "This is not advice. A score is an
  estimate from public data. Check land access, tenure and fossicking rules for the
  place and date. Old mine workings are dangerous."

## Design principles

- **Shared core, two depths.** One map, one model; a switch between "Plain" and
  "Detailed" changes wording and how much is open, never the data.
- **Score, confidence and access are equal citizens.** Three properties of every
  target, always shown together.
- **Cartography that prints.** One sequential ramp for prospectivity that survives
  greyscale and colour-blind viewing; confidence as texture, not a second colour;
  access as outline and hatch. drksci tokens and pens only.
- **Field-readable.** High contrast, large touch targets, nothing that depends on hover.
- **Nothing a person cannot trace.** If the evidence panel cannot explain a pixel, the
  pixel is not drawn.

## Appendix: concepts considered

Scored 1 (poor) to 5 (good) on value to the two primary personas, data feasibility,
cost (5 = cheap), risk (5 = low) and fit with AMA. Judgement, not measurement.

| # | Concept | Value | Data | Cost | Risk | Fit | Total | Call |
|---|---|---|---|---|---|---|---|---|
| 1 | Explainable target cards | 5 | 4 | 3 | 4 | 5 | 21 | v1 |
| 2 | Re-weighting components (what-if) | 4 | 5 | 4 | 4 | 4 | 21 | v1, inside 1 |
| 3 | Audit trail per cell: inputs, thresholds, citations | 4 | 5 | 4 | 5 | 5 | 23 | v1, inside 1 |
| 4 | Access-first map and verdicts | 5 | 3 | 3 | 3 | 4 | 18 | v1 |
| 5 | Trip planner (driving, walking, permits checklist) | 4 | 2 | 2 | 2 | 3 | 13 | not now |
| 6 | Send to... exports | 5 | 5 | 3 | 4 | 4 | 21 | v1 |
| 7 | Print-quality georeferenced PDF | 4 | 5 | 3 | 4 | 4 | 20 | v1 |
| 8 | Offline field app | 4 | 4 | 1 | 3 | 3 | 15 | not now |
| 9 | Historic workings and imagery with a time slider | 4 | 3 | 3 | 3 | 5 | 18 | later, with SPEC-ANALYSIS |
| 10 | 3D view under the ground | 4 | 2 | 1 | 2 | 5 | 14 | north star |
| 11 | Hazard layer with stand-off distances | 4 | 4 | 4 | 4 | 5 | 21 | v1 |
| 12 | Saved areas and alerts | 3 | 4 | 2 | 3 | 2 | 14 | not now |
| 13 | Evidence report generator | 4 | 5 | 3 | 4 | 4 | 20 | v1, with 7 |
| 14 | Hindcast scorecard | 4 | 4 | 3 | 5 | 5 | 21 | v1 |
| 15 | Upstream-source trace from any point | 5 | 4 | 3 | 4 | 4 | 20 | v1 |
| 16 | Catchment explorer | 4 | 4 | 3 | 4 | 4 | 19 | v1, inside 15 |
| 17 | Terrace and old-channel finder | 4 | 2 | 2 | 3 | 4 | 15 | a model component, not a feature |
| 18 | Compare areas side by side | 3 | 5 | 4 | 5 | 3 | 20 | cheap follow-up |
| 19 | Private notes and field log, kept on the device | 3 | 5 | 3 | 4 | 3 | 18 | follow-up |
| 20 | Community observations | 3 | 2 | 2 | 1 | 2 | 10 | not now |
| 21 | User-supplied field observation layers | 4 | 3 | 2 | 3 | 3 | 15 | not now; extension point kept |
| 22 | Commodity and deposit-model switcher | 4 | 3 | 2 | 3 | 4 | 16 | later |
| 23 | Evidence-gap (confidence) layer | 4 | 5 | 4 | 5 | 5 | 23 | v1, inside 14 |
| 24 | Tenement and investor pack templates | 3 | 4 | 3 | 3 | 3 | 16 | later |
| 25 | Heritage mode: stories, no targeting | 3 | 3 | 3 | 4 | 4 | 17 | later |
| 26 | Bulk download of prospectivity layers | 3 | 5 | 5 | 4 | 5 | 22 | free with the data model |
| 27 | Conditions feeds: river levels, fire, closures | 3 | 2 | 2 | 2 | 2 | 11 | not now |
| 28 | Learning mode: how gold got here, tied to the map | 3 | 4 | 3 | 5 | 4 | 19 | follow-up; the explanations in 1 start it |

What each persona does today and what would change, in brief:

- **Exploration geologist.** Today: compiles layers by hand. Change: concepts 1 to 3,
  13, 14, 26.
- **Consultant preparing a pack.** Today: screenshots and manual citations. Change: 7,
  13, 24.
- **Weekend prospector or detectorist.** Today: hearsay plus a GPS app. Change: 1, 4,
  6, 11, 15.
- **Fossicker planning a legal trip.** Today: several state websites. Change: 4, 5.
- **Historian or heritage enthusiast.** Today: scattered archives. Change: 9, 25.
- **Safety around old workings.** Today: state registers, if any. Change: 11.
