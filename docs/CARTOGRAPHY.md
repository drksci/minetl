# Cartography guide

**Status:** guidance for the map tasks (T4, P5, P6, P7). Nothing here is built. Sources,
licences and what could not be verified are in [research/cartography.md](research/cartography.md),
which reviewed the repositories and topic pages the owner pointed to.

## What was looked at

| Item | Verdict | Why |
|---|---|---|
| CartoAgent | Borrow the idea only | A script and three prompts that recolour an existing Mapbox style from a reference image; needs OpenAI and Mapbox keys. The reusable part is its loop: propose a style, render it, review it against criteria |
| generative-ai-mapmaking | Skip | Generates raster tiles with a diffusion model; needs a GPU, is not reproducible, and has no licence file |
| GitHub topics `geography` and `map` | Mostly not relevant | Useful and permissively licensed: osmnx, contextily, prettymapp. Avoid: BlenderGIS (GPL), prettymaps (AGPL in its repository) |

| AntV L7 | Watch; not adopted | MIT, needs no key and can sit on MapLibre, but it adds to MapLibre instead of replacing it (about 300 kB gzipped more), uses the same clustering library so brings no gain for 120,000 points, and its version 3 rewrite is still alpha. Detail: [research/geoai-l7.md](research/geoai-l7.md) |

A language model may help at design time (for example, proposing a style), as in
CartoAgent's loop, only if the result is a committed file a person reviewed. Nothing
generated reaches a map at run time.

## Recommended stack

| Need | Choice | Notes |
|---|---|---|
| Web basemap, no key | A self-hosted Protomaps PMTiles extract, served through the storage port | replaces the public OpenStreetMap raster tiles used in the slice, which are not meant for production use |
| House style, light and dark | A MapLibre style built from the Protomaps base styles, edited in Maputnik, checked with the MapLibre style validator, recoloured with the `--ds-*` tokens | committed as two JSON files |
| Hillshade and contours on the web | MapLibre's hillshade layer plus `maplibre-contour`, from elevation tiles | computed in the browser |
| Hillshade and contours in print | GDAL (`gdaldem`, `gdal_contour`), precomputed per sheet | |
| Print sheet | Vector PDF first. Two routes to compare in task P6: GDAL's PDF driver with a composition file, which its documentation says writes georeferenced vector PDFs; or matplotlib with the georeferencing added afterwards | the second route is untested; the raster route via rasterio (SPEC-EXPORT) is the fallback that was tested |
| Prospectivity ramp | A perceptually uniform, colour-blind-safe sequential ramp (batlow or cividis) in five classes | the mockups use a single-hue amber ramp from the drksci pens; test both against the checklist and keep the one that survives greyscale |
| Plotter look for figures | Fixed pen widths and the five drksci pens | matches the site's figures |

Avoid: PyMuPDF and prettymaps (AGPL), simplekml (dormant), any Mapbox API in print or export paths (the live map may use Mapbox for display, DECISIONS D39).

## Design review checklist

Run before a map style or sheet layout is merged; record the result in the pull request.

1. Hierarchy: the thematic layer reads first and the basemap recedes.
2. Figure and ground: site and target symbols stand clear of the hillshade at arm's length.
3. Colour meaning: water, hazard and exclusion colours are intuitive and never reused.
4. Legend: every symbol, hatch and ramp class on the map is in the legend, and nothing else.
5. Scale bar, north arrow, grid labels, with the coordinate system and datum stated.
6. Labels: at least 6 point in print, a halo over relief, no collisions or clipped text.
7. Colour vision: classes stay distinguishable under simulated red-green deficiency.
8. Greyscale: ramp order and hatches survive a mono print.
9. Line weights: at least 0.1 mm in print; index contours distinct from intermediates.
10. Light and dark: same layers in the same order, contrast met in both.
11. Sources, licence attributions, date and data version are on the sheet.
12. Page: margins and size correct for A3 and A4; the georeferencing reads back within tolerance.
13. The not-advice and hazard notice is on the map, and access is shown beside the score.
