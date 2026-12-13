# Cartergraph: the publishing imprint for prospecting maps

**Status:** design only. Mockups: [cartergraph/mockups/](cartergraph/mockups/index.html). Mark
and wordmark: [cartergraph/cartergraph-mark.svg](cartergraph/cartergraph-mark.svg),
[cartergraph/cartergraph-wordmark.svg](cartergraph/cartergraph-wordmark.svg). The owner chose the name. The name check is in
[research/cartergraph-name.md](research/cartergraph-name.md) and DECISIONS D23; it is a
search, not legal clearance.

AMA at `/dossier-ama` is the atlas and data explorer. Cartergraph at `/dossier-cartergraph`
is the published front for prospecting maps: a series of sheets, each generated from
AMA's data by the prospecting module (SPEC-PROSPECTING), each an immutable edition with
its method, test results, sources and downloads.

## 1. Identity

**Positioning.** Cartergraph publishes prospecting maps that show their working.

**Voice.** A field guide written by someone careful: plain words, specific numbers,
the limits stated next to the claims. No hype, no "hot spots", no promises. Third
person. Australian English.

**Name and mark.** Cartergraph: a maker of maps, said the way the word is spoken. The
mark is three contour lines bending around a spur, with one dot at its head: a mark on
a map. The wordmark is CARTERGRAPH in the site's heavy sans with a small spaced
monospace line beneath.

**How far it departs from drksci.** Very little, by decision (D24). Cartergraph uses the
drksci tokens, type, spacing, square corners and blocks unchanged. Its own elements are
exactly three: the mark and wordmark; amber, one of the five drksci pens, as its single
brand colour (the dot, the prospectivity ramp, nothing else); and the sheet furniture
below. Everything else is the house style, so the two dossier apps read as siblings.

**Cartographic style.** As [CARTOGRAPHY.md](CARTOGRAPHY.md): a restrained basemap, one
sequential ramp for prospectivity, access as outline and hatch, hazards in the one
warning colour, confidence as texture. The ramp is chosen by the checklist test there,
not by brand preference.

**Publisher conventions.**

| Element | Rule |
|---|---|
| Series | Cartergraph Prospecting Series |
| Sheet id | `CG-<country>-<number>`, three digits, never reused: `CG-AU-001` |
| Title | the place name only: "Palmer River" |
| Edition | a whole number from 1; a new edition only when inputs, model or template change |
| Edition id | the first 12 hex characters of the manifest's sha256 |
| Date | the date of the newest input, not the build time, so editions are reproducible |
| Imprint | "Published by Cartergraph, an imprint of drksci." |
| Colophon | series and sheet id, edition, model and version, validation status, data versions, licences, the notice |
| Citation | Cartergraph (year). *Title*, map type. Cartergraph Prospecting Series `CG-AU-001`, edition n. URL |

## 2. Product

**Index.** A hero map and statement, filters (region, commodity, deposit model, map
type), search, and a shelf of sheets. Planned sheets are shown as planned, never as if
published.

**Map page.** One sheet, one edition: a large interactive preview (MapLibre with the
prospectivity, access, hazard and confidence layers), the "why here" summary, the
legend, method and confidence with the model's test results on the page, sources and
licences with attributions, edition history, and downloads: print PDF at A3 and A1
(georeferenced), the "Send to..." bundles (SPEC-EXPORT), and GeoJSON, GPX and KML.

**Also:** a method page, an access and safety page, a share image per map, and a feed
of new editions (JSON Feed and RSS), all generated.

## 3. Pipeline

Maps are generated, never hand-made. A sheet is a recipe:

```yaml
# catalog/sheets/cg-au-001.yaml
id: CG-AU-001
title: Palmer River
country: AU
admin1: AU-QLD
aoi: [143.7, -16.6, 144.4, -15.9]
map_type: prospectivity
model: alluvial_gold_v0
template: sheet-a3-landscape
scale: 50000
layers: [prospectivity, access, hazards, confidence, hillshade, contours]
status: draft            # draft | published
```

Running a recipe produces an edition under `ama://cartergraph/<sheet>/<edition>/`:
`manifest.json` (recipe, model and parameter hash, every input's source id, version and
licence, validation status, review record), `sheet-a3.pdf`, `sheet-a1.pdf`, the export
bundles, `preview/` tiles, `og.png`, `layers/*.parquet`. `ama://cartergraph/index.json`
lists sheets and editions; the feeds are built from it. An edition is immutable. The
CocoIndex component for a sheet is memoised on the recipe and input versions, so
nothing is rebuilt, and no new edition appears, unless something it depends on changed.
Large files go to object storage through the storage port; small ones ship as static
assets with the app.

## 4. Gates before a sheet is public

`status: published` is refused by the build unless the manifest records all of:

1. **Validation shown.** The scoring model's hold-out result (SPEC-PROSPECTING
   section 5) is on the sheet and the page. A model that has not beaten its baselines
   can be published only with the words "not yet validated" on the sheet.
2. **Cartographic review.** The checklist in CARTOGRAPHY.md, recorded with the
   reviewer's name and date, including a print at size.
3. **Licence check.** Every included layer comes from a source with
   `redistribute: true` and no condition that forbids the form; computed, not asserted.
4. **Notices.** The not-advice, land access, tenure, fossicking licence, heritage and
   old-workings safety text is on the sheet, the page and inside every download.

## 5. First series

Sheet 1 is the Palmer River fixture. Candidates for the next sheets, chosen as
well-known goldfields in regions whose mine data AMA already holds under CC BY 4.0.
None has been assessed for data sufficiency; a sheet is dropped if its hold-out set is
too small to test the model.

| Sheet | Area | Region | Note |
|---|---|---|---|
| CG-AU-001 | Palmer River | Queensland | fixture; 474 gold sites in AMA, 15 recorded alluvial workings |
| CG-AU-002 | Hill End and Sofala | New South Wales | NSW source has no commodity codes mapped yet |
| CG-AU-003 | Castlemaine | Victoria | Victorian source has no status field |
| CG-AU-004 | Echunga | South Australia | |
| CG-AU-005 | Pine Creek | Northern Territory | |
| CG-AU-006 | Coolgardie | Western Australia | |
| CG-AU-007 | Charters Towers | Queensland | lode-dominated; tests the gate |
| CG-AU-008 | Gympie | Queensland | |

## 6. Repository and the `/dossier-{application}` template

Cartergraph lives in this repository (D25): it is generated from AMA's data by AMA's
pipeline, and one repository keeps the recipe, the data and the app in step.

```
apps/ama/        index.html, app modules          (today: site/)
apps/cartergraph/   index.html, app modules, brand/
apps/_shared/    tokens.css (generated), shell.js (header, footer, notices), map.js, db.js
apps/<app>/app.json      { "name": "dossier-cartergraph", "base": "dossier-cartergraph", "title": "Cartergraph" }
apps/<app>/wrangler.jsonc
scripts/build_site.sh <app>     assembles dist/<base>/ from the app, _shared and its data
.github/workflows/deploy.yml    matrix over apps; preview by default; production only by manual run
```

A new dossier application is a folder with `app.json`, a `wrangler.jsonc` naming its
Worker and its two production routes, and its pages; routing, build, deploy and design
integration are shared (SPEC-DEPLOY). The move from `site/` to `apps/ama/` is part of
task CG2 and must leave AMA's page working at every commit. Both Workers deploy with the
same two secrets on this repository (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`).

## 7. Tasks

In DELEGATION.md as CG1 to CG5. Identity, cartographic design and reviews stay with
the lead or Opus; page build, PDF and export plumbing are Sonnet; chores are Haiku.
