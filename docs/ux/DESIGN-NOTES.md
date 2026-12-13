# Explorer redesign (M1): design notes

What was built against [SPEC-UX.md](../SPEC-UX.md), where it departs from it and why, the
basemap chosen, and what was measured. Screenshots are in [docs/img/m1/](../img/m1/).

## Direction

The owner's direction during the work (relayed 2026-12-13) was binding and sharpened the brief:
flat and crisp like the drksci.com homepage, pure white surfaces (no off-whites), dense data
with no overview hero, drksci tokens and plot style, and "beautiful, flat and stroke, not dull
muted colours". In practice:

- Surfaces are `--ds-color-paper` and `--ds-color-raised` only. The warm `--ds-color-sunken`
  (#f3f3f0) is not used; the one tint (hover, selection, safety line) is mixed from ink, so it
  is neutral grey in both themes. No shadows, gradients or rounded chrome.
- Sites are drawn as plotter rings: a pen stroke on paper (pink abandoned, amber closed, teal
  rehabilitated) at the plot kit's weights (1.6 to 2.4). Every other status is an **ink** ring,
  not grey. This departs from SPEC-DEPLOY section 5 ("ink at mute strength") on the owner's
  later word. Cluster rings are SVG arcs in the same pens, each arc a status share.
- After seeing the first preview the owner found it "bloated, clunky, heavy" and asked to
  "avoid all the borders": a shadcn- or Apple-like polish. Controls are now filled with a quiet
  ink tint instead of outlined; segmented controls are a tint track with a white active
  segment; panes, rows and facet sections are separated by space, not rules; labels are
  sentence case in Inter (mono is kept for numbers and ids); controls are 30 px and list rows
  48 px. Floating popovers (crumb menus, search suggestions) keep one hairline because they
  may not cast a shadow; table column heads keep their rule. Corners stay square, as the
  house rules require.
- Rounded corners (6 px controls, 12 px popovers) on the owner's instruction to diverge from
  drksci's square corners for a shadcn-like interface; the flat paper look stays (no shadows).
- The Mapbox basemap is redrawn as a **pen plot**: no fills, the coastline and lake shores as
  one ink line, boundaries in mid grey, roads as fine grey strokes, quiet labels. The owner
  asked for this plotter style for the map views and, later, the 3D views. The open fallback
  is a raster and can only be lightened, not redrawn.
- The status Mark is a dot, as in the drksci Mark block: filled pen dot for legacy statuses,
  ink ring for the rest, always beside the word.

## Changes from SPEC-UX, and why

| SPEC-UX | Built | Why |
|---|---|---|
| Chip row in the rail | One query bar: area crumbs, then chips, then the count and Share | Reads as one sentence ("Australia › Queensland · Legacy only · Gold · Au = 8,132 sites") and keeps the rail for choosing |
| State shown as a chip | State is the crumb, not a chip | It was said twice otherwise; the crumb is a menu of siblings with live counts |
| Entry view: state outlines | State cards at the median position of each state's sites, over every matching site as a dot | There are no boundary files in the repository; cards need none and still drill in (sets the State facet, fits to that state's sites) |
| Cluster ring: dominant commodity group | Ring split by legacy status | Status is the map's symbology everywhere else, and 23 % of commodity occurrences (28,218 of 120,594) are raw source codes outside the vocabulary, so a commodity-group ring would mislead |
| Density (heat) mode, symbology switch, layers panel | Not built | Outside this milestone's brief (SPEC-UX task UX4 and later) |
| Status in pen colours as text | Ink text with a pen dot | Pens as small text fail WCAG AA on white (pink and amber are each about 3.5:1) |
| Kind, Interest, Size, Era facets | A **Type** facet (shaft or underground, adit or tunnel, alluvial, diggings or rush, open cut or pit, quarry, battery or mill); depth, tonnage, size class, site kind and interest tier listed as "not in the source data yet" | The owner asked for types, depth, tonnage and years. Type is matched from the recorded working type (recorded only in SA and NT) or a word in the site name, and the facet says so; no source in gold records depth or tonnage, so nothing is offered for them |
| Facet sections with checklists in the rail | Filters live in the query bar as a sentence, one chip per facet ("Commodity · Gold, Copper · not Iron"); a chip opens that facet's **editor** (every value with its live count, search, and an explicit Include / Exclude switch for commodities); **+ Filter** opens a menu that searches every facet's values at once. The rail is a **breakdown** of the current results: small multiples of bars with live counts, where a click filters. It fits without scrolling (asserted at 1280×900) | The owner found successive versions clunky, wanted something "thought through", easy to modify, clear and add to, with no scrolling. The triple-click include/exclude cycle was hidden; an explicit switch replaces it |
| Facet coverage "shown disabled with the reason" | Year, Production and Working type say which states' sources record them | Discovery year and production are recorded only in South Australia; working type only in South Australia and the Northern Territory. Without the note a year range silently drops every other state |
| Commodity: 98 ontology terms | Ontology terms, plus a group "Source codes not in the vocabulary" (396 codes) | Gold keeps the publishers' codes. A code that spells a term's name (`GOLD`, `COPPER`, `TIN`) is folded into that term in the facet file; nothing fuzzier, since harmonising codes is the pipeline's job (task O1) |
| One results presentation | List (two lines a site) and Table (one line, sortable column heads, wider column) | The owner asked for two directions; both are useful, so both ship as a switch remembered per device |
| Legacy only and Status as separate facets | Choosing a non-legacy status turns Legacy only off | Otherwise the click returns nothing; the status facet says so while Legacy only is on |
| Name sort | Names that start with a letter first; "1001", "(unnamed)" last | The A–Z list otherwise opens on numbered prospects |
| Phone bottom sheets over the map | Sheets take the lower half and the map shrinks above them | The Mapbox logo and attribution stay on the visible map, as the terms require; the drawer is a full-height sheet |
| Facet budget 50 ms on a mid-range phone | 100 ms on the CI runner, asserted in the smoke test | The brief's figure; a phone was not measured |
| Publisher link per record | Link to the publisher's data service and to the source's page here | No source in gold carries a per-record web page |

The facet file is JSON, not typed binary on the wire: Cloudflare compresses `application/json`
(brotli, 2.9 MB for 8.2 MB) but not `application/octet-stream`. The worker parses it once into
typed arrays and every count runs over those.

## Resizable and collapsible panels (R2.1)

Owner request, relayed 2026-12-13. Desktop only; the phone sheets are unchanged (the smoke test
compares the phone layout with and without stored desktop panel state, and it matched `main`
element for element at 390×844).

- **Resize**: each panel's inner edge is a handle (`site/panels.js`), invisible until hovered or
  focused, then a 1 px line (`--ink-22`; ink while dragging; a 2 px pink line on keyboard focus,
  the site's focus colour). Limits: filters 14 to 30 rem, results 18 to 60 rem, and either panel
  stops where the map would drop below 16 rem. Double-click the edge to reset the default.
- **Collapse**: the query bar's Filters toggle (left) and a new results toggle (right, the
  mirrored icon, after Share) fold their panel to a 40 px band: the panel's name set vertically
  in the muted sans, with its count in mono ink ("Filters 2", "Results 51,993"; the results count
  is the sites in the map view, as on the phone's sheet bar). Click the band to expand. No
  icon on the band: the toggle above it already carries one.
- **Keyboard**: each handle is `role="separator"` with `aria-valuenow/min/max` in pixels; arrows
  move 1 rem (Shift: 4 rem), Home and End go to the limits, Enter collapses (focus moves to the
  band; Enter there expands). Toggles and bands carry `aria-expanded` and `aria-controls`.
- **Remembered** per device in localStorage (`ama.rail`, `ama.side`, `ama.railW`, `ama.sideW`),
  read through `store`, which never throws; not in the URL. A stored width larger than the window
  allows is clamped for that window and kept for a wider one.
- **Drawer**: still opens over the results at any width (checked at the 288 px minimum). If the
  results are collapsed when a site is opened (from the map, search or a link), the panel opens
  for as long as the drawer is open and folds again when it closes, without changing what is
  remembered.
- **Table columns follow the panel's width** (`body[data-sw]`, set by a ResizeObserver on the
  results panel, thresholds 24 and 40 rem): narrow drops Commodities; wide shows Status beside
  Region and gives Commodities more room; the data rules (one region gives Status instead of
  Region, no years hides Year) are unchanged. Each cell now has its own grid track, so a hidden
  column is a zero track; a narrow panel also drops the words "in map view" after the count.
- **Budgets**: the grid follows two CSS variables written once per animation frame while
  dragging. The map follows its container through the existing ResizeObserver (at most once a
  frame); its view events are held during the drag and one refresh follows the drop. The results
  list repaints only when its height changes, not its width. The smoke test counts zero facet
  round trips and zero row repaints over an eight-step drag with pauses longer than the view
  debounce; the facet update median is unchanged (22 to 24 ms locally).

Two layout changes came with this, both visible only away from 1280×900:

- The header and query bar share the panels' columns, but the middle (search, crumbs, chips)
  keeps at least 25.5 rem (`--qb-mid-min`); the results column of the bar gives way first. So a
  very wide results panel no longer lines up with the count above it, and between 961 and 1237 px
  wide the bar's middle no longer shrinks with the map (on `main` the search box was 142 px wide
  at 1000 px).
- The bars above the explorer no longer shrink. On `main` the explorer's content height
  squeezed the header to between 30 and 48 px depending on the window (43 px at 850×800, 30 px at
  1280×900), so collapsing a panel would have moved the header. It is now always its content
  height, 30 px, as at 1280×900.

Screenshots (MapLibre unless noted in the handoff): `desktop-panels-default.png`,
`desktop-panels-collapsed.png`, `desktop-panels-wide.png`.

## Basemap

- **Mapbox**: `light-v11` in light mode and `dark-v11` in dark mode (following
  `prefers-color-scheme`), `satellite-streets-v12` for Satellite. These are Mapbox's achromatic
  styles: quiet grey line work and labels, so the pens on our rings are the only colour and
  the data reads first. `outdoors-v12` (the M1 default) was dropped: its greens, browns and
  hillshade compete with the pens. Mapbox Standard with its monochrome theme was considered;
  the classic styles were kept because they are flat (no 3D buildings or lighting) and behave
  predictably across `setStyle` for the satellite and theme switches.
- **MapLibre fallback** (no token, or Mapbox fails): OpenStreetMap raster, desaturated and
  lifted to a near-white line drawing in light mode, inverted to near-black in dark mode.
- Mapbox content stays display only; the logo and attribution are never hidden or covered.

## Measured

| What | Where | Result |
|---|---|---|
| First points drawn | local | 0.4–0.6 s |
| First points drawn | preview (version 263714c1, 135,601 sites after main's #36), Mapbox, from the agent sandbox, 3 cold loads | 1.00, 1.24, 1.25 s |
| Facets usable | preview, same runs | 1.25, 1.52, 1.60 s |
| Query engine (DuckDB-WASM) ready, in the background | preview, same runs | 7.4, 7.5, 8.1 s |
| Facet update (filter change to counts, chips and results on screen) | local smoke test | median 15–19 ms (after the rail was made incremental) |
| Facet update | CI runner, first commit (before the incremental rail) | median 49–58 ms, worst 98 ms |
| Facet update | CI runner, final head (after the single-paint results list; 135,963 sites) | median 45–46 ms |
| Facet update | preview, 18 toggles | median 25 ms, worst 70 ms (the first toggle of a page) |
| Worker count pass over all sites | local | 2–25 ms |
| Map redraw handed to the map's worker | preview | 5–45 ms (`dataset.mapMs`, measured apart from the facet update) |
| Facet file | `explore/all.json` | 9.6 MB raw, about 3 MB brotli as served |

`document.body.dataset` exposes `firstPointsMs`, `facetsReadyMs`, `dbReadyMs`, `facetMs`,
`facetComputeMs` and `mapMs`.

The preview figures come from Playwright in the agent's cloud sandbox, over its proxy, not
from a phone or a home connection.

## Mapbox on previews

Pull request previews are Cloudflare version URLs (`<version>-drksci-ama-dossier.<account>.workers.dev`).
The Mapbox token's URL restriction allows the stable workers.dev host but not these version
hosts (Mapbox has no wildcards), so on a version URL Mapbox loads its style and then refuses
tiles (HTTP 403) and the map shows Mapbox's empty background. The Mapbox screenshots in
`docs/img/m1/` were therefore taken by opening the stable host in the test browser and
answering every request under it from the pull request's version, byte for byte. A
`--preview-alias` per branch in `deploy.yml`, added to the token's allowed URLs, would make
previews show Mapbox directly; that is a deploy change left to the owner.
