# Handoff 2026-12-16: site labels and feature symbols on the explorer map (R2.4)

ROADMAP R2.4 (queued by the owner, 2026-12-13): site labels at site scale, the name and a second line of fine-stroke
feature symbols with short text, with collision handling. Branch `map-labels-icons`, draft PR.

## What was done

- **Data** (`ama.explore`): `data/gold/explore/labels.json` (37,633 sites, 246 KB gzipped), listed in
  `explore/index.json`. Per site: the workings by kind with their counts (stated count or positioned features, the
  larger) and the site's depth on the first shaft or decline, plus a significance rank. The rank is the imagery
  selection's order: workings-scale tier (`ama.scales`), then deepest recorded depth, longest, size class, openings,
  surface workings, name. Rows refer to `all.json` by row, so the explorer joins them without ids.
- **Symbols** (`site/symbols.js`): nine line drawings on a 16-unit grid, stroke 1.15: shaft (headframe), decline,
  adit (portal), open cut, trench, alluvial, tailings, dump, battery. Drawn with Path2D into map images in the ink
  token's colour at the device pixel ratio, and redrawn on a theme change.
- **Map** (`site/map.js`, `site/labels.js`, `site/app.js`): from zoom 13 (the clusters end at 12) a `labels` source
  holds the sites in and around the view. Label: the name, then up to four symbols with text such as "3 · 120 m".
  `symbol-sort-key` is the rank and the features are sorted by it, so the most significant site is placed first and
  wins a collision. A clear 14 px box at every site (`site-label-room`) keeps labels off other sites' rings. Labels
  sit left or right of the point. The labels file is fetched once, only when the map first reaches site zoom; clicking
  a label opens the site.
- **Two libraries**: Mapbox uses its style's glyphs and the settlement label font. The MapLibre fallback has no
  glyphs, so there it shows the first symbol alone beside each site. `config.json` may name `glyphs` (an https URL
  template) and `labelFont` to give MapLibre full text labels.
- **Tests**: `tests/test_explore.py` (file current, ranks, text rules), `tests/ui_smoke.mjs` `checkSiteLabels`
  (not fetched below site zoom, drawn at 14.4 over Charters Towers, top site keeps its label, none at zoom 10),
  `scripts/explorer_domcheck.mjs` (no map, no labels fetch). The harness's `routeCdn` had its Mapbox routes in the
  wrong order (Playwright runs the last route first, so mapbox-gl.js was answered 401); fixed.

## Decisions

- Symbols are coloured images, not SDF: an image inside a text label cannot be recoloured in either library.
- INCLINE is drawn as a decline and PORTAL counted as an adit (the workings scale's own opening groups). A battery
  comes from the site's name (the kinds bit the explorer already has), as no source records batteries as workings.
- MapLibre 4.7.1 bug: `bucket.iconsInText` is overwritten per feature, so a tile whose last feature has no image
  draws every inline image from the glyph atlas (stray letters for symbols). Fixed in MapLibre 5.x (5.24.2 checked).
  Work-around here: a name-only label ends with a 1 px empty image. Remove it when MapLibre is upgraded.

## Open items

- Owner to look at the Mapbox render on real tiles with DIN Pro (only checked here with Noto Sans and no tiles).
- A legend for the symbols (the drawer or the map's legend).
- Label density at zoom 13 in the densest fields; the room boxes may be too strict there.
- MapLibre 5 upgrade, then drop the empty-image work-around.
- The ROADMAP R2.4 row: the lead fills it in on release.

## Next step

Review the draft PR's screenshots, then check one Mapbox build with the production token.
