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
| Chip row in the rail | One query bar: area crumbs, then chips, then the count and Share | Reads as one sentence ("Australia › Queensland · Disused · Gold · Au = 8,132 sites") and keeps the rail for choosing |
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
| Disused (was Legacy only) and Status as separate facets | Choosing any other status turns Disused off | Otherwise the click returns nothing; the status facet says so while it is on |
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

Screenshots, 1440×900 at 2x, MapLibre from a local server: `desktop-panels-default.png`,
`desktop-panels-collapsed.png`, `desktop-panels-wide.png`. There are no Mapbox screenshots of
the new basemap: the token allows neither 127.0.0.1 nor a preview version host, and working
around that restriction is ruled out (see "Mapbox on previews"). They wait on a development
origin added to the token by the owner.

## Why a site matched, and the radius by dragging (R2.2)

Two owner requests, relayed 2026-12-13.

**Match highlighting** (`site/match.js`). In the table, the list and the drawer, each active
filter marks the value it matched:
- the commodity among a site's commodities (matched ones are listed first, so the mark is
  never cut off);
- the status, the region, the discovery year, the distance (with a radius);
- for the text search, the matched part of the name;
- for a Type filter, the matched word in the name, or the recorded working type when that is
  what matched.

How it looks and behaves:
- A matched value gets a fine pen underline; the matched part of a name gets a tint. No
  badges.
- The drawer marks in place (title, commodities, Summary rows) and adds a "Matched on" line
  in the chips' words ("Commodity Gold · Status Closed · Name contains “reef”").
- Nothing is marked when no filter is active. Disused, the default, does not count.
- The search box jumps rather than filters, so it marks separately: what is typed is marked
  in the names on screen (Table, List, suggestions) without filtering, and a site opened from
  the box marks the searched text in its drawer title with "Matched on Search “…”".
- Marks are computed only for the rows on screen and the open site, inside the existing render,
  so the facet budget check covers them: medians 11 ms locally with marks.
- The search matches names only (the facet file has no alternate names), so "which field
  matched" is always the name; when alternate names reach the facet file, `matchOf` is where
  to say so.

**Radius by direct manipulation** (`site/map.js`, still the only file naming a map library).
- **Draw**: with the Radius tool on, press on the map and drag outward. The press is the
  centre, the drag the distance, shown live beside the pointer. A plain click still sets only
  the centre (20 km, or the previous distance) and fits the map to it.
- **Edit**: once set, drag the centre handle (a pen ring) to move it, or the edge handle (a
  short bar due east on the circle) to resize it. While dragging only the drawing changes;
  the URL, the filter and the distance column update once, on release.
- **Clear**: Escape (when nothing else is open and no field has focus) or the chip's ×.
- **Touch**: hold for about half a second, then drag; a tap sets the centre. Until the hold
  fires, pan and pinch behave as usual. The smoke test drives this with CDP touch events.
- **Keyboard**: the radius panel (distance box, presets, Move centre) is unchanged.
- **Rectangle (shift-drag) selection**: not built. It needs a new area filter in the engine,
  the URL, a chip and the empty state; listed for later.

Screenshots (MapLibre from a local server, 2x): `desktop-match-results.png`,
`desktop-match-drawer.png`, `desktop-radius-drag.png`.

## Status words (owner, 2026-12-13)

- **One word for each status, everywhere:** Operating, Intermittent, Mothballed, Closed,
  Abandoned, Rehabilitated, Undeveloped, Other, Unknown. This covers the facet, legend, chips,
  table, list, drawer, hover card, site, sources and outside pages, and tooltips; a code is
  never shown.
- **One place:** the words live only in `catalog/ontology/site_status.yaml` (`label`; the
  `description` is the tooltip). `python -m ama.explore` writes them into
  `data/gold/explore/all.json` and `explore/index.json`, and the page reads the index at
  start-up (`setStatusVocab` in `ui.js`), so changing a word is a one-line edit plus a
  regenerate.
- **Mothballed** is the old "Care and maintenance": "Not operating, kept under care and
  maintenance by an operator; may restart".
- **"Legacy only" became "Disused"** (owner): one word for closed, abandoned or
  rehabilitated, "not operating and not expected to restart". It is the vocabulary's `group`
  label in the same file, so it is also a one-line change. An interim "Abandoned & closed"
  was dropped. "Abandoned" alone would clash with the Abandoned status.
- **No source-specific facet notes** (owner rule): "SA only" on Discovered and Production,
  the per-state wording in the Type tooltip, and the footer "No depth, tonnage or size in the
  sources yet" are gone. Coverage is "known for N of M" counted from the data, and missing
  values are the Unknown bucket (Production, Working type). Provenance stays in the drawer's
  Sources tab and on the Sources page.
- **Unchanged, so data and shared links still work:** the stored codes, the `status`,
  `status_raw` and `is_legacy` columns, state keys, the URL parameter `leg=0`, and file names
  such as `points.legacy`.

## Basemap

- **Light by default** (owner, R2.1): every AMA page renders light whatever the OS prefers
  (`<html data-theme="light">`; `map.js` reads the page's theme, not `prefers-color-scheme`).
  There is no theme toggle, so dark is not offered; the dark tokens and `dark-v11` stay in place
  for a later toggle (`applyTheme()` in `map.js` restyles the map). The smoke test checks a
  first render with `prefers-color-scheme: dark` emulated: page, panels and induction white,
  basemap light.
- **Mapbox**: `light-v11` (and `dark-v11` only if the page is set dark), `satellite-streets-v12` for Satellite. These are Mapbox's achromatic
  styles: quiet grey line work and labels, so the pens on our rings are the only colour and
  the data reads first. `outdoors-v12` (the M1 default) was dropped: its greens, browns and
  hillshade compete with the pens. Mapbox Standard with its monochrome theme was considered;
  the classic styles were kept because they are flat (no 3D buildings or lighting) and behave
  predictably across `setStyle` for the satellite and theme switches.
- **Outlines, roads, places (owner, R2.1).** The first pen-plot repaint read as coastline and
  points with little else. `planBasemap()` in `map.js` (pure: style in, edits out, checked by
  the smoke test without tiles) now keeps the plotter look (no fills, white paper) and grades
  the line work, heaviest first:
  - coastline and lake shores: one ink line drawn from the water polygons;
  - country borders: ink, 0.8 to 1.8 px by zoom (Australia has no land border, so its outline
    is the coastline); state borders: dashed mid grey, 0.6 to 1.3 px, below the country line;
  - roads from the Mapbox Streets `road` layer, graded by class: motorway and trunk darkest and
    widest, then primary, then secondary and tertiary, then streets, which the tiles carry only
    from about zoom 11; road names from zoom 12 (light-v11 has no shield layer); paths and rail
    as faint lines; no points of interest;
  - places from the basemap's own `place_label` layers (D67: nothing hard-coded): cities, then
    towns, then suburbs, in ink grading from 85 % to 50 %, capitals in full ink, all with paper
    halos so they read over our points; region names (`state-label`) only above the entry zoom
    (4.6), so they never collide with our region cards, which are the region labels below it.
  - Labels use the style's own font (DIN Pro). The site's Inter cannot be used in Mapbox's glyph
    server without uploading it to the account (owner's side).
- **Contours (owner, R2.1)** from Mapbox Terrain v2 (`contour` layer: `ele` in metres; `index`
  marks every 2nd, 5th and 10th line; full coverage from zoom 12, index lines from 9; interval
  50 m at z12, 20 m at z13, 10 m from z14). They are read from the composite source `light-v11`
  already loads, so there is no extra request. Every second line from zoom 11, all lines from
  zoom 12, mid grey (36 % ink, 0.5 to 0.9 px) under the roads; index lines (5th and 10th)
  darker (58 %, 0.8 to 1.5 px) and labelled "420 m" along the line, above road names and
  under place names. (R2.1 shipped them at 20 % ink, 0.35 px and all lines only from zoom 14:
  at zoom 13 over Charters Towers they were all but invisible among the streets; fixed in R2.2.) A **Contours** toggle in the map
  tools (Mapbox map basemap only), on by default and remembered per device (`ama.contours`).
  Display use only, which D39 and the terms allow (PT 1.6 and 1.9 forbid deriving or storing,
  not drawing). The contour density was halved below z14 after a frame-rate comparison taken
  through a route since ruled out (see the R2.1 handoff); the frame rate has to be measured
  again on an allowed origin, and on a real GPU.
- **MapLibre fallback** (no token, or Mapbox fails): OpenStreetMap raster, desaturated and
  lifted to a near-white line drawing (inverted only in dark). It already shows borders, roads
  and place names, but as OpenStreetMap draws them: their weights and label density cannot be
  changed, region names may collide with our cards, and there are **no contours** (no free
  vector contour source is wired in; none added without the lead's say).
- **Outlines we do not have**: goldfield, mining-district or mineral-field boundaries are not
  in any basemap; they need our own boundary data (roadmap A1.5), so none are drawn.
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
tiles (HTTP 403) and the map shows Mapbox's empty background. The M1 Mapbox screenshots in
`docs/img/m1/` were taken by opening the stable host in the test browser and answering every
request under it from the pull request's version. **The lead ruled this out on 2026-12-13**
(it works around the token's URL restriction, an access control the owner set), together with
serving local files under that origin or faking the origin or referrer in any way. Mapbox
screenshots and measurements now need an origin the token allows: a `--preview-alias` per
branch in `deploy.yml` added to the token's allowed URLs, or a development origin; both are the
owner's to add.
