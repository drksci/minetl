# Explorer redesign

Status: design (owner feedback on the live atlas, 2026-12-13; DECISIONS D50, D51). A
working prototype and screenshots are in [ux/](ux/) once task UX0 lands. Prior art was
read in Quinten, latlng and the owner's Stope landing page
([research/ux-prior-art.md](research/ux-prior-art.md)).


> **Proposed successor (2026-12-21, D152, not built):** the single-segment `/dossier-ama…` URLs are replaced by
> three products under `drksci.com/dossier/`: `minetl` (the data product), `stope` (the explorer) and `mines`
> (index and site pages). Routes and the redirect table are in [SPEC-DEPLOY.md](SPEC-DEPLOY.md) section 8.

## 1. What is wrong today

Audited against four tasks:

| Task | Where it breaks |
|---|---|
| "Gold workings in the Palmer River goldfield" | no goldfield or district to pick, search matches site names only, no place jump; the map is panned by hand |
| "Abandoned copper mines within 20 km of here" | no point, radius or draw tool, no coordinate entry, no distance column |
| "Everything historic and large in north Queensland" | no size, era or year filter, no sub-region; "historic" is hidden behind a view toggle |
| "What does this record say and where did it come from" | the provenance table exists, but opening a site leaves the map; commodity codes are not expanded; source rows are not linked |

Underneath: five single-select dropdowns ANDed together; counts that ignore the other
filters; raw codes as labels; a list of the first 200 names that ignores the map; map
position and selection not in the URL; combinations that silently return nothing.

## 2. Layout

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ AMA   [ Search sites, places, goldfields, coordinates…        ]   ◐  About   │
│ Australia › Queensland › Palmer River goldfield            536 sites  Share  │
├────────────┬─────────────────────────────────────────────┬───────────────────┤
│ FACETS     │                                             │ RESULTS  ▾ sort   │
│ Commodity  │                                             │ ▪ name  Au  ABAND │
│  ▸ Precious│                   MAP                       │ ▪ name  Cu  CLOSED│
│  ▸ Base    │        clusters · points · density          │ …  (virtual list, │
│ Status     │        draw ◯ ▭ ⬠   layers ▤                │  follows the map) │
│ Kind       │                                             ├───────────────────┤
│ Interest   │                                             │ SITE DRAWER       │
│ Era · Size │                                             │ card · provenance │
│ Source     │                                             │ nearby · imagery  │
│ [chips] ✕  │                                             │                   │
└────────────┴─────────────────────────────────────────────┴───────────────────┘
```

- Three columns on desktop: a collapsible facet rail, the map, results. The site opens
  as a **drawer over the results**, so the map never goes away.
- Phone: the map fills the screen; facets and results are bottom sheets with a count on
  the handle; the drawer is a full-height sheet.
- Every state is in the URL: filters, breadcrumb, map view, drawn shape, selected site,
  sort. "Share" copies it. Back and forward work.

## 3. Area: breadcrumbs, drill-down, shapes

- **Hierarchy, from the data (D67)**: country › region › mining district or goldfield ›
  locality › site. No list of states exists in the code; "Region" is what the interface says.
  Breadcrumbs show it and each crumb is a menu of its siblings with counts.
- **Entry view** (adapted from Stope): the current country drawn as its regions, each with its
  live count, with a country level above it; hover fills, click drills in. It is the zoomed-out state of the same map,
  not a separate page.
- **District level** needs boundary data (historic mining districts and goldfields, per
  state; SOURCES-REGISTRY group 1). Until a state's boundaries are in, that level is
  filled by gazetteer localities and a fixed grid, and says so.
- **Shapes**: radius from a point (click, coordinates, or "near me" only on request),
  rectangle and polygon. A shape is a filter like any other, with a chip.
- **Search box** is one jump box: site names and ids, place names, districts, tenement
  numbers and coordinates in any common format. Results are grouped by kind.

## 4. Facets

**Facets follow from [SPEC-UOD.md](SPEC-UOD.md) section 8** (D77): a facet is an attribute in the
registry that declares `facet`; its control comes from the attribute's type; every facet has an
explicit Unknown bucket (and Not applicable where it occurs), shows how its values are known
(source, derived, inferred, unknown), and obeys the two reader controls, minimum confidence and
include inferred. The table below is the current list of facet attributes; where it and SPEC-UOD
differ, SPEC-UOD wins.

Defined as data from the ontology (`catalog/ontology/*.yaml`), not hand-built:

| Facet | Values | Control |
|---|---|---|
| Commodity | 98 terms in 7 groups (precious, base, battery, rare earth, industrial, energy, other) | grouped tiles with names, search within, multi-select; each tile cycles include, exclude, off |
| Status | site status vocabulary, shown as one word each: Operating, Intermittent, Mothballed, Closed, Abandoned, Rehabilitated, Undeveloped, Other, Unknown (the `label` in `catalog/ontology/site_status.yaml`, the only place the words live; codes are never shown) | checklist |
| Kind | mine, prospect, occurrence, working, battery (needs `site_kind` in gold) | checklist |
| Interest | a scale chooser (Workings, Prospective, Notable; SPEC-INTEREST section 0, D74), then tiers 1 to 5 and unranked for the chosen scale, each with its description; shown when the scale's columns exist in gold | scale picker and checklist |
| Era and year | mining era; discovery-year range | range slider with a histogram |
| Size | size-class ladder | checklist |
| Evidence | has production, has documents, has plans, has imagery | toggles |
| Source and licence | each source; licence | checklist |

Rules:

- **Live counts** beside every value, computed against all *other* active facets, so a
  value that would return nothing is shown as zero and greyed, never offered silently.
- Within a facet, values are OR; between facets, AND; exclusions are AND NOT. The chip
  row states the query in words and each chip removes itself; "Clear all" is one click.
- Names first, codes second ("Gold · Au"). **Disused** (closed, abandoned or rehabilitated; not operating and not expected to restart; internally the legacy statuses, URL `leg=0` when off) is a default chip, not a hidden mode. The word is the vocabulary's `group` label, kept in one place. The word "legacy" is not shown to readers.
- **Nothing source-specific in facets or the UI** (owner, 2026-12-13): facets speak the
  ontology's words only. Coverage is said the same way everywhere, from the data ("known for
  N of M sites", with an Unknown bucket where a facet has values), never by naming a source or
  a state. Where a value comes from is shown only in the drawer's provenance and on the
  Sources page, because attribution is a licence condition. No per-source branch in `site/`.

## 5. Map

- Clusters at low zoom that show the dominant commodity group as a ring; points from
  mid zoom; a density (heat) mode toggle for "where is everything".
- Symbology: colour by status (default) or by commodity group or interest tier, chosen
  in a small legend that doubles as a filter. Always a text label or shape as well as colour.
- Hover gives a preview card; click selects and opens the drawer; the list highlights in step.
- Layers panel: basemap (Mapbox styles per D39, MapLibre and open tiles as fallback),
  and overlays as they land, as static files where licensed (SPEC-RESOURCES section 3) (geology,
  tenure, terrain, imagery by date).
- Basemap (R2.1, owner): the plotter look keeps the map readable: coastline and country
  border in ink, state borders dashed, roads graded by class from the zoom the tiles carry
  them (names from zoom 12), cities, towns and suburbs with halos (capitals marked), region
  names from the basemap only above the entry zoom, and contours from zoom 11 (Mapbox
  Terrain, display only; a Contours toggle in the map tools, on by default, remembered per
  device). Our points, clusters and selection draw above all of it. Details and measurements
  in `ux/DESIGN-NOTES.md`.
- Keyboard: every control reachable; arrow keys move through results and the map follows;
  `/` focuses search; `Esc` closes the drawer. Visible focus, WCAG AA contrast, reduced
  motion respected.

## 6. Site drawer

Header (name, id, status, kind, commodities in words), then tabs:

1. **Summary**: the card; key facts; mini-map with accuracy circle; open in Google or
   Apple Maps; send to a mapping app (SPEC-EXPORT).
2. **Sources**: each member record with its source, licence and attribution, the match
   rule and score, the publisher's own values (`status_raw`, `commodities_raw`), and a
   link to the publisher's page.
3. **Nearby**: sites within a chosen distance, with bearing and distance.
4. **Documents and plans**, **Imagery** (by date), **Terrain**: appear as those layers land.
5. **Versions**: what changed between editions.

The permalink page (SPEC-PERMALINKS) is the same content as a full page.

## 7. Loading, empty and first-run states

- **Loading** (adapted from Stope's "Digging up…" console): a short list of real steps
  ticking over as they complete, with real numbers: index, points, facets, query engine.
  It sits in the results column while the map is already usable; it is never a blocking
  splash.
- **Empty**: says which chip to remove to get results, with the count each removal gives.
- **First run: "Site induction"** (adopted from Stope): a one-screen safety and terms
  acknowledgment (old workings are dangerous; positions can be wrong; not for navigation;
  respect land access and cultural heritage; licences). Remembered on the device; always
  reachable from About. The persistent safety line stays.

## 8. Look

**Binding direction (D68):** the flat, sleek style of the drksci homepage; article colours
and components on white, never off-white or cream; dense, compact data, no overview hero
or filler; figures in the drksci articles' figure style from the site's own tokens,
blocks and plot kit. Where the paragraphs below differ, this wins.

**Light by default** (owner, R2.1): every AMA page, the map style, panels, sheets, induction
and drawer render light whatever the OS prefers. Dark is only ever an explicit, remembered
choice, and there is no toggle for it yet; the dark tokens stay, unused by default.

App-grade but drksci: the site's tokens, Inter and JetBrains Mono, square corners, hair
lines, achromatic backgrounds in light and dark, the five pens for meaning only. Motion
is short and functional (drawer, sheet, cluster expansion).

**Stope** (the owner's earlier landing page) is kept as personality, not as the palette:

| Element | Decision |
|---|---|
| State-picker map with counts | **adopt** as the entry view |
| "Digging up…" console sequence | **adapt** as the loading state, with real steps |
| "Site Induction" | **adopt** as first-run acknowledgment |
| Miner mascot in ASCII, block bullets, monospace console voice | **adapt**: loading, empty and induction screens only, drawn in the site's mono type and pens |
| Neon green and yellow on black, Press Start 2P | **leave** in the main interface (contrast and tokens); available as an optional "Stope" theme limited to those same screens, if the owner wants it |
| Barbie-pink headings | already close to the pink pen; pink stays for emphasis and the focus ring |

Where Stope elements appear, the credit is shown as in the original, with the owner's
approval: "Built by Buck and John c/o QLD Abandoned Mines", linking to
https://www.youtube.com/@qldabandonedmines.

## 9. Performance

- First paint stays as now: extent and points before anything heavy.
- Facets and counts do **not** wait for DuckDB: gold writes a compact columnar file per
  view (typed arrays of status, kind, tier, year, region, and commodity bitsets), and
  counts are computed in the browser over those arrays in a worker. Budget: under 50 ms
  per interaction for all sites on a mid-range phone; measured in the smoke test.
- DuckDB-WASM loads in the background for text search, the list's details and exports.
- Points become PMTiles when features and tenements push past what one file should carry.

Budgets asserted in CI: first points under 2 s on the preview; facet update under 100 ms
on the CI runner; no layout shift when the drawer opens.

## 10. Build order

M1 (map module, in progress) is the base. Then:

| Task | Content |
|---|---|
| UX0 | static prototype of sections 2 to 7 on real data, with desktop and phone screenshots, for the owner to react to before any build |
| UX1 | columnar facet file from gold; facet engine in a worker; chips; URL state |
| UX2 | layout, results list tied to the map, site drawer, keyboard and phone sheets |
| UX3 | area: state entry view, breadcrumbs, jump box, radius and polygon |
| UX4 | loading console, induction, empty states; density mode; symbology switch |
| UX5 | `site_kind`, size, era and commodity groups in gold (with O1) so their facets light up |

Each lands as its own pull request with Playwright screenshots at desktop and phone
widths on the workers.dev preview. Production deploys stay with the owner's parent session.
