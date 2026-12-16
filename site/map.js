// The only file that names a map library (docs/SPEC-DEPLOY.md section 4.1, DECISIONS D39).
// config.json next to index.html picks the library at run time:
//   { "map": "mapbox" | "maplibre", "mapboxToken": "pk..." }
// A missing file, a missing or non-public token, or "maplibre" gives MapLibre with the
// OpenStreetMap raster style (desaturated, and inverted in dark mode, so the basemap stays
// achromatic). If Mapbox fails to start (bad or restricted token, CDN down), the map falls
// back to MapLibre instead of leaving the page blank. If no map can start at all (no WebGL, the
// library cannot load), createMap rejects and every other export here is a no-op: the explorer
// keeps its facets, results, search and drawer without a map (getView then reports the whole world).
//
// Mapbox terms (docs/research/mapbox-terms.md, PT 1.5, 1.6, 1.9, 1.10): Mapbox content is
// DISPLAY ONLY. Nothing here may read pixels or elevation from Mapbox tiles (no
// queryTerrainElevation, no canvas read-back, no preserveDrawingBuffer), cache or export
// them, or hand them to a PDF or other export. The Mapbox logo and attribution stay on.
//
// Our own data is drawn over whichever basemap is showing:
//   "dots"     every matching site as a small dot, for the zoomed-out entry view (state cards on top)
//   "sites"    the same points, clustered; clusters are HTML markers with a status ring, single
//              sites are circles coloured by status (pens), from mid zoom
//   "labels"   from site zoom (LABEL_ZOOM, above the zoom where clusters end), the matching sites in and
//              around the view, each labelled with its name and a second line of fine-stroke symbols for
//              its workings (planSiteLabels below; ROADMAP R2.4)
//   overlays   the selected site with its recorded accuracy, the hovered site, and a radius circle
import { tok } from "./ui.js";
import { SYMBOLS, symbolImage } from "./symbols.js";
import { MAX_SYMBOLS } from "./labels.js";

const LIBS = {
  maplibre: { js: "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.js", css: "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.css", global: "maplibregl" },
  mapbox: { js: "https://api.mapbox.com/mapbox-gl-js/v3.36.0/mapbox-gl.js", css: "https://api.mapbox.com/mapbox-gl-js/v3.36.0/mapbox-gl.css", global: "mapboxgl" },
};
// light-v11 and dark-v11: Mapbox's achromatic styles, so the pens on our points carry the only
// colour; satellite-streets-v12 for the Satellite toggle.
const MAPBOX_STYLES = { light: "mapbox://styles/mapbox/light-v11", dark: "mapbox://styles/mapbox/dark-v11", satellite: "mapbox://styles/mapbox/satellite-streets-v12" };
const START_TIMEOUT_MS = 20000;
const EMPTY = { type: "FeatureCollection", features: [] };
const LEGACY = { ABANDONED: "a", CLOSED: "c", REHABILITATED: "r" };

let lib, map, provider, ready, entryZoom = 4.6;
let clickFn = () => {}, hoverFn = () => {}, viewFn = () => {}, clusterHoverFn = () => {};
let data = EMPTY, dirty = { dots: false, sites: false };   // latest points; a source is refreshed only while it is visible
let basemap = "map";
let overlay = { sel: EMPTY, hover: EMPTY, radius: EMPTY };
let clusterMarkers = new Map(), onScreen = new Map(), entryMarkers = [], entryShown = false;
let picking = null;
let glyphs = null, labelFont = null;   // MapLibre only: a glyph server and font stack from config.json, if any
// Light by default, whatever the OS prefers (owner, R2.1): dark only when the page itself says so
// (<html data-theme="dark">); there is no toggle yet, so the theme does not change while open.
const dark = { get matches() { return document.documentElement.dataset.theme === "dark"; } };
const still = matchMedia("(prefers-reduced-motion: reduce)");

const loadLib = (kind) => new Promise((resolve, reject) => {
  const { js, css, global } = LIBS[kind];
  if (window[global]) return resolve(window[global]);
  const link = document.createElement("link"); link.rel = "stylesheet"; link.href = css; document.head.append(link);
  const s = document.createElement("script"); s.src = js;
  s.onload = () => (window[global] ? resolve(window[global]) : reject(new Error(`${global} missing after load`)));
  s.onerror = () => reject(new Error(`could not load ${js}`));
  document.head.append(s);
});

async function readConfig() {
  try {
    const r = await fetch(new URL("dossier-ama-assets/explore/config.json", location.href), { cache: "no-cache" });
    if (!r.ok) return {};
    const c = await r.json();
    return c && typeof c === "object" ? c : {};
  } catch { return {}; }
}

const isEntry = () => map.getZoom() < entryZoom;
// Pens for the legacy statuses, ink for every other status: no grey, nothing muted.
const statusColour = () => ["match", ["get", "s"], "ABANDONED", tok("--ds-pen-pink"), "CLOSED", tok("--ds-pen-amber"), "REHABILITATED", tok("--ds-pen-teal"), tok("--ds-color-ink")];
function paints() {
  const paper = tok("--ds-color-paper"), ink = tok("--ds-color-ink"), pink = tok("--ds-pen-pink");
  return {
    dots: { "circle-color": statusColour(), "circle-radius": ["interpolate", ["linear"], ["zoom"], 2, 0.9, 5, 1.7] },
    // single sites are drawn as plotter rings: a pen stroke on paper (drksci plot weights 1.6 to 2.4)
    sites: { "circle-color": paper, "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 3, 10, 5, 14, 7], "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 4, 1.6, 12, 2.4], "circle-stroke-color": statusColour() },
    "sel-acc-fill": { "fill-color": pink, "fill-opacity": 0.08 },
    "sel-acc-line": { "line-color": pink, "line-width": 1, "line-dasharray": [2, 2] },
    "sel-ring": { "circle-radius": 9, "circle-opacity": 0, "circle-stroke-width": 2, "circle-stroke-color": ink },
    "hover-ring": { "circle-radius": 8, "circle-opacity": 0, "circle-stroke-width": 1.5, "circle-stroke-color": ink, "circle-stroke-opacity": 0.7 },
    "radius-fill": { "fill-color": ink, "fill-opacity": 0.04 },
    "radius-line": { "line-color": pink, "line-width": 1.5, "line-dasharray": [3, 2] },
    "radius-centre": { "circle-radius": 3, "circle-color": pink, "circle-stroke-width": 1, "circle-stroke-color": paper },
  };
}
// The open fallback: OpenStreetMap's colourful raster, made achromatic (and inverted in dark mode).
const osmPaint = () => (dark.matches
  ? { "raster-saturation": -1, "raster-brightness-min": 0.88, "raster-brightness-max": 0.03, "raster-contrast": 0.1 }
  : { "raster-saturation": -1, "raster-brightness-min": 0.8, "raster-brightness-max": 1, "raster-contrast": -0.25 });

// Mix two token colours (hex) in sRGB: t of a into b.
function mix(a, b, t) {
  const p = (h) => { h = h.replace("#", ""); if (h.length === 3) h = [...h].map((c) => c + c).join(""); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)); };
  const [x, y] = [p(a), p(b)];
  return `rgb(${x.map((v, i) => Math.round(v * t + y[i] * (1 - t))).join(",")})`;
}
// Mapbox's light and dark styles redrawn as a pen plot on paper (D68): no fills. What carries the
// map, heaviest first: the coastline (an ink line drawn from the water polygons), country borders
// in ink, state borders as a dashed mid-grey line, roads as grey strokes graded by class (major
// roads from the zoom the tiles carry them, smaller ones as you zoom in, names from zoom 12),
// place names graded city > town > suburb with paper halos so they read over points (capitals
// in full ink), and from zoom 11 contours from Mapbox Terrain (display only, D39), index lines
// heavier and labelled. Region names come from the basemap's own label layer (D67), shown only
// above the entry zoom, where our region cards are not. Our points, clusters and selection are
// added after all of this (addLayers), so they stay on top.
//
// Layer order, bottom to top, for whoever adds the next layer (site labels at site scale go in
// addLayers, after "sites" and before the selection layers):
//   basemap lines < plot-contour < roads < plot-water < basemap labels < plot-contour-label
//   (inserted before the first basemap label) < radius < dots < sites < selection < hover.
//
// planBasemap is pure (style JSON in, edits out) so the smoke test can check it without tiles.
const ROAD_MAJOR = ["motorway", "trunk", "motorway_link", "trunk_link"], ROAD_PRIMARY = ["primary", "primary_link"], ROAD_MID = ["secondary", "tertiary", "secondary_link", "tertiary_link"];
export function planBasemap(style, { ink, paper, entryZoom: ez = 4.6, contours = true } = {}) {
  const grey = (t) => mix(ink, paper, t);
  const edits = [];   // [kind, layer id, property, value]; kind: paint | layout | zoom (value: [min, max])
  const add = [];     // { layer, before }
  const sources = {};
  const paint = (id, k, v) => edits.push(["paint", id, k, v]);
  const layout = (id, k, v) => edits.push(["layout", id, k, v]);
  const hide = (id) => layout(id, "visibility", "none");
  const byClass = (major, primary, mid, minor) => ["match", ["get", "class"], ROAD_MAJOR, major, ROAD_PRIMARY, primary, ROAD_MID, mid, minor];
  const halo = (id, w = 1.6) => { paint(id, "text-halo-color", paper); paint(id, "text-halo-width", w); paint(id, "text-halo-blur", 0.4); paint(id, "icon-opacity", 0); };
  let firstSymbol, firstRoad, firstPlace, font;
  for (const l of style.layers || []) {
    const id = l.id, sl = l["source-layer"] || "";
    if (l.type === "symbol") { firstSymbol ||= id; if (!font && /settlement/.test(id) && l.layout && Array.isArray(l.layout["text-font"])) font = l.layout["text-font"]; }
    if (l.type === "line" && sl === "road") firstRoad ||= id;
    if (l.type === "symbol" && sl === "place_label") firstPlace ||= id;
    if (l.type === "background") paint(id, "background-color", paper);
    else if (l.type === "fill" && sl === "water") { paint(id, "fill-color", paper); paint(id, "fill-outline-color", paper); }
    else if (l.type === "fill" || l.type === "hillshade" || l.type === "fill-extrusion") hide(id);
    else if (l.type === "line" && sl === "admin") {
      if (/-bg$/.test(id)) { paint(id, "line-color", paper); paint(id, "line-opacity", 0.9); }
      else if (/admin-0/.test(id) && !/disputed/.test(id)) { paint(id, "line-color", ink); paint(id, "line-width", ["interpolate", ["linear"], ["zoom"], 2, 0.8, 6, 1.3, 12, 1.8]); paint(id, "line-opacity", 1); }
      else if (/admin-0/.test(id)) { paint(id, "line-color", grey(0.6)); }
      else { paint(id, "line-color", grey(0.55)); paint(id, "line-width", ["interpolate", ["linear"], ["zoom"], 2, 0.6, 6, 0.9, 12, 1.3]); paint(id, "line-dasharray", [3, 1.5]); paint(id, "line-opacity", 1); }
    } else if (l.type === "line" && sl === "road") {
      if (/case/.test(id)) { paint(id, "line-color", paper); }
      else if (/simple/.test(id)) {
        paint(id, "line-color", byClass(grey(0.5), grey(0.42), grey(0.32), grey(0.2)));
        paint(id, "line-width", ["interpolate", ["linear"], ["zoom"], 5, byClass(0.7, 0.5, 0.3, 0.2), 9, byClass(1.1, 0.9, 0.6, 0.3), 13, byClass(1.8, 1.5, 1.1, 0.7), 17, byClass(3.2, 2.8, 2.2, 1.6)]);
        paint(id, "line-opacity", 1);
      } else paint(id, "line-color", grey(/rail/.test(id) ? 0.3 : 0.16));
    } else if (l.type === "line") paint(id, "line-color", grey(sl === "waterway" ? 0.3 : 0.18));
    else if (l.type === "symbol") {
      if (/poi-label|continent-label|airport-label/.test(id)) { hide(id); continue; }
      halo(id);
      if (/settlement-major/.test(id)) paint(id, "text-color", ["case", ["to-boolean", ["get", "capital"]], ink, grey(0.85)]);
      else if (/settlement-minor/.test(id)) paint(id, "text-color", ["case", ["to-boolean", ["get", "capital"]], ink, grey(0.75)]);
      else if (/settlement-subdivision/.test(id)) paint(id, "text-color", grey(0.5));
      else if (/state-label/.test(id)) { paint(id, "text-color", grey(0.6)); edits.push(["zoom", id, null, [ez, 24]]); }
      else if (/country-label/.test(id)) paint(id, "text-color", grey(0.6));
      else if (/road-label/.test(id)) { paint(id, "text-color", grey(0.55)); edits.push(["zoom", id, null, [12, 24]]); }
      else paint(id, "text-color", grey(0.5));
    }
  }
  // the coastline and lake shores, from the water polygons, as the one ink line
  const streets = Object.entries(style.sources || {}).find(([, v]) => v.type === "vector" && /mapbox-streets/.test(v.url || ""));
  if (streets) add.push({ before: firstSymbol, layer: { id: "plot-water", type: "line", source: streets[0], "source-layer": "water", paint: { "line-color": ink, "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.7, 8, 0.9, 12, 1.2], "line-opacity": 0.85 } } });
  // contours from zoom 11 (Mapbox Terrain v2: index lines from zoom 9, full coverage from 12)
  if (streets) {
    // light-v11 and dark-v11 already carry Terrain v2 in their composite source: use it (no extra
    // request); a style without it gets its own source
    const terrain = (Object.entries(style.sources || {}).find(([, v]) => v.type === "vector" && /mapbox-terrain-v2/.test(v.url || "")) || [])[0];
    const tsrc = terrain || "plot-terrain";
    if (!terrain) sources["plot-terrain"] = { type: "vector", url: "mapbox://mapbox.mapbox-terrain-v2" };
    const vis = { visibility: contours ? "visible" : "none" };
    const index = ["match", ["get", "index"], [5, 10], true, false];
    // every second line from zoom 11 (index 2, 5 and 10), all of them from zoom 12. Dark and wide
    // enough to read under a town's grey streets: the first version (20 % ink, 0.35 px, all lines
    // only from 14) was all but invisible at zoom 13 over Charters Towers (lead, R2.2)
    const line = (id, minzoom, filter) => ({ before: firstRoad || firstSymbol, layer: { id, type: "line", source: tsrc, "source-layer": "contour", minzoom, filter, layout: { ...vis, "line-join": "round" },
      paint: { "line-color": ["case", index, grey(0.58), grey(0.36)], "line-width": ["interpolate", ["linear"], ["zoom"], 11, ["case", index, 0.8, 0.5], 13, ["case", index, 1.1, 0.7], 16, ["case", index, 1.5, 0.9]] } } });
    add.push(line("plot-contour", 11, ["match", ["get", "index"], [2, 5, 10], true, false]));
    add.push(line("plot-contour-fine", 12, ["==", ["get", "index"], 1]));
    // labels above road names (placed first where they collide) and below place names
    add.push({ before: firstPlace || firstSymbol, layer: { id: "plot-contour-label", type: "symbol", source: tsrc, "source-layer": "contour", minzoom: 12, filter: index,
      layout: { ...vis, "symbol-placement": "line", "symbol-spacing": 260, "text-max-angle": 40, "text-field": ["concat", ["to-string", ["get", "ele"]], " m"], "text-font": font || ["DIN Pro Regular", "Arial Unicode MS Regular"], "text-size": 10, "text-padding": 4 },
      paint: { "text-color": grey(0.62), "text-halo-color": paper, "text-halo-width": 1.5 } } });
  }
  return { edits, add, sources };
}
// ---- site labels at site zoom (ROADMAP R2.4)
// Clusters end at zoom 12 (clusterMaxZoom), so from 13 every site is its own point and can carry a label.
export const LABEL_ZOOM = 13;
const CLUSTER_MAX_ZOOM = LABEL_ZOOM - 1;
export const SYMBOL_PX = 13;   // a symbol's size on the label's second line, CSS px
const symbolId = (kind) => `ama-sym-${kind}`;
const NO_SYMBOL = "ama-sym-none";   // an empty slot on the second line (a format section must name an image)
const ROOM = "ama-sym-room";        // a clear square the size of a site's ring: rings keep labels off them
const ROOM_PX = 14;
// The label layer, pure (style facts in, layer out) so the smoke test can check it without tiles.
// With glyphs: the name, then a line of up to MAX_SYMBOLS symbols each with its short text, placed left or
// right of the point, the most significant site (lowest `k`, `symbol-sort-key`) placed first, so where two
// labels would collide the more significant one stays and the other is not drawn.
// A name-only label ends with an empty image too: MapLibre 4.7.1 decides whether a tile's labels hold
// images from the last label it lays out (symbol_bucket: `bucket.iconsInText` is overwritten per feature;
// fixed in 5.x), so one name-only label last in a tile made every symbol in that tile draw from the glyph
// atlas (stray letters in place of symbols over Herberton). With every label holding an image, it cannot.
// Without glyphs (MapLibre with no glyph server configured) the label is the site's first symbol alone,
// with the same collision rule.
// Every matching site in view also puts a clear box the size of its ring into the collision index
// ("site-label-room", placed before the labels because it sits above them), so a label is never drawn
// across another site's ring.
export const roomLayer = () => ({ id: "site-label-room", type: "symbol", source: "labels", minzoom: LABEL_ZOOM,
  layout: { "icon-image": ROOM, "icon-allow-overlap": true, "icon-ignore-placement": false, "icon-padding": 0 } });
export function planSiteLabels({ glyphs: hasGlyphs, font, ink, paper } = {}) {
  const sort = { "symbol-sort-key": ["get", "k"] };
  const base = { id: "site-labels", type: "symbol", source: "labels", minzoom: LABEL_ZOOM };
  if (!hasGlyphs) {
    return { ...base, filter: [">", ["get", "w"], 0],
      layout: { ...sort, "icon-image": ["get", "i0"], "icon-anchor": "left", "icon-offset": [10, 0], "icon-padding": 1 },
      paint: { "icon-opacity": 1 } };
  }
  const slots = [];
  for (let j = 0; j < MAX_SYMBOLS; j++) {
    slots.push(["image", ["coalesce", ["get", `i${j}`], NO_SYMBOL]], {},
      ["case", ["has", `i${j}`], ["concat", "\u2009", ["coalesce", ["get", `t${j}`], ""], j < MAX_SYMBOLS - 1 ? "\u2002" : ""], ""], { "font-scale": 0.9 });
  }
  return { ...base, filter: ["any", [">", ["get", "w"], 0], ["!=", ["get", "n"], ""]], layout: {
    ...sort,
    "text-field": ["case", [">", ["get", "w"], 0], ["format", ["get", "n"], {}, "\n", {}, ...slots], ["format", ["get", "n"], {}, ["image", NO_SYMBOL], {}]],
    "text-font": font || ["DIN Pro Medium", "Arial Unicode MS Regular"],
    "text-size": 11, "text-line-height": 1.35, "text-max-width": 16, "text-padding": 1.5,
    "text-variable-anchor": ["left", "right"], "text-radial-offset": 0.9, "text-justify": "auto",
  }, paint: { "text-color": ink, "text-halo-color": paper, "text-halo-width": 1.6, "text-halo-blur": 0.4 } };
}
let labelsFn = null, labelProvider = null, labelsAsked = false, labelsShown = false;
// The style's own label font: the font of its place names (Mapbox), or the configured one (MapLibre).
function styleFont() {
  if (provider !== "mapbox") return labelFont;
  const l = (map.getStyle().layers || []).find((x) => x.type === "symbol" && /settlement/.test(x.id) && x.layout && Array.isArray(x.layout["text-font"]));
  return l ? l.layout["text-font"] : null;
}
function addSymbols() {
  const ratio = Math.min(3, Math.max(1, Math.ceil(window.devicePixelRatio || 1)));
  const ink = tok("--ds-color-ink");
  for (const kind of Object.keys(SYMBOLS)) {
    const img = symbolImage(kind, { colour: ink, size: SYMBOL_PX, ratio });
    if (!img) continue;
    if (map.hasImage(symbolId(kind))) map.updateImage(symbolId(kind), img); else map.addImage(symbolId(kind), img, { pixelRatio: ratio });
  }
  if (!map.hasImage(NO_SYMBOL)) map.addImage(NO_SYMBOL, { width: 1, height: 1, data: new Uint8Array(4) }, { pixelRatio: ratio });
  if (!map.hasImage(ROOM)) map.addImage(ROOM, { width: ROOM_PX, height: ROOM_PX, data: new Uint8Array(ROOM_PX * ROOM_PX * 4) });
}
function addLabelLayer() {
  addSymbols();
  map.addSource("labels", { type: "geojson", data: EMPTY });
  const hasGlyphs = !!map.getStyle().glyphs;
  map.addLayer(planSiteLabels({ glyphs: hasGlyphs, font: styleFont(), ink: tok("--ds-color-ink"), paper: tok("--ds-color-paper") }));
  map.addLayer(roomLayer());
  document.body.dataset.siteLabels = hasGlyphs ? "text" : "symbols";
  labelsShown = false;
}
// The labelled sites: the matching points in the view and half a view around it, so a short pan
// does not empty the edges. Rebuilt after each move at site zoom and after each new set of points.
function refreshLabels() {
  if (!map || !map.getSource("labels")) return;
  if (map.getZoom() < LABEL_ZOOM - 0.5) {
    if (labelsShown) { map.getSource("labels").setData(EMPTY); labelsShown = false; }
    return;
  }
  if (!labelProvider) {
    if (labelsFn && !labelsAsked) {
      labelsAsked = true;
      labelsFn().then((fn) => { labelProvider = fn; refreshLabels(); }, (err) => console.warn("site labels:", err && err.message));
    }
    return;
  }
  const b = map.getBounds(), w = b.getEast() - b.getWest(), h = b.getNorth() - b.getSouth();
  const x0 = b.getWest() - w / 2, x1 = b.getEast() + w / 2, y0 = b.getSouth() - h / 2, y1 = b.getNorth() + h / 2;
  const fs = [];
  for (const f of data.features) {
    const [x, y] = f.geometry.coordinates;
    if (x < x0 || x > x1 || y < y0 || y > y1 || f.properties.i < 0) continue;
    const p = labelProvider(f.properties.i, symbolId) || { n: "", w: 0 };   // unlabelled: its ring still keeps labels off
    fs.push({ type: "Feature", geometry: f.geometry, properties: { ...p, ama_id: f.properties.ama_id, i: f.properties.i } });
  }
  const order = (f) => (f.properties.n || f.properties.w ? f.properties.k : Number.MAX_SAFE_INTEGER);
  fs.sort((a, b) => order(a) - order(b));   // most significant first: the placement order where labels collide
  map.getSource("labels").setData({ type: "FeatureCollection", features: fs });
  labelsShown = true;
  document.body.dataset.labelSites = fs.length;
}
// The app hands over how to label a site: `fn` resolves (once, when the reader first zooms to sites)
// to (row, imageId) => label properties or null (labels.js labelProps).
export function setSiteLabels(fn) {
  labelsFn = fn; labelProvider = null; labelsAsked = false;
  if (map) refreshLabels();
}

let contoursOn = true;
const CONTOUR_LAYERS = ["plot-contour", "plot-contour-fine", "plot-contour-label"];
function flattenBasemap() {
  if (provider !== "mapbox" || basemap !== "map" || !map.getStyle()) return;
  const plan = planBasemap(map.getStyle(), { ink: tok("--ds-color-ink"), paper: tok("--ds-color-paper"), entryZoom, contours: contoursOn });
  for (const [kind, id, k, v] of plan.edits) {
    try {
      if (kind === "paint") map.setPaintProperty(id, k, v);
      else if (kind === "layout") map.setLayoutProperty(id, k, v);
      else map.setLayerZoomRange(id, v[0], v[1]);
    } catch { /* a layer this style does not paint that way */ }
  }
  for (const [id, src] of Object.entries(plan.sources)) if (!map.getSource(id)) try { map.addSource(id, src); } catch { /* not available */ }
  for (const { layer, before } of plan.add) if (!map.getLayer(layer.id)) try { map.addLayer(layer, before && map.getLayer(before) ? before : undefined); } catch { /* style without that source layer */ }
}
// Contour lines (Mapbox only, map basemap only): on by default, shown from zoom 11.
export const hasContours = () => provider === "mapbox" && basemap === "map";
export function setContours(on) {
  contoursOn = !!on;
  if (!map) return;
  for (const id of CONTOUR_LAYERS) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", contoursOn ? "visible" : "none");
}

export function applyTheme() {   // for a future theme toggle: restyle the map to the page theme
  if (!map) return;
  if (provider === "mapbox" && basemap === "map") { map.setStyle(MAPBOX_STYLES[dark.matches ? "dark" : "light"]); return; }
  if (map.getLayer("osm")) for (const [k, v] of Object.entries(osmPaint())) map.setPaintProperty("osm", k, v);
  for (const [layer, p] of Object.entries(paints())) if (map.getLayer(layer)) for (const [k, v] of Object.entries(p)) map.setPaintProperty(layer, k, v);
  if (map.getLayer("site-labels")) {
    addSymbols();
    const l = planSiteLabels({ glyphs: !!map.getStyle().glyphs, font: styleFont(), ink: tok("--ds-color-ink"), paper: tok("--ds-color-paper") });
    for (const [k, v] of Object.entries(l.paint)) map.setPaintProperty("site-labels", k, v);
  }
}

// Our layers, added again after every style change (a style change drops them).
function addLayers() {
  if (map.getSource("sites")) return;
  const p = paints();
  map.addSource("dots", { type: "geojson", data: isEntry() ? data : EMPTY });
  map.addSource("sites", { type: "geojson", data: isEntry() ? EMPTY : data, cluster: true, clusterRadius: 46, clusterMaxZoom: CLUSTER_MAX_ZOOM,
    clusterProperties: Object.fromEntries(Object.entries(LEGACY).map(([s, k]) => [k, ["+", ["case", ["==", ["get", "s"], s], 1, 0]]])) });
  dirty = { dots: !isEntry(), sites: isEntry() };
  for (const k of ["sel", "hover", "radius"]) map.addSource(k, { type: "geojson", data: overlay[k] });
  const vis = (on) => ({ visibility: on ? "visible" : "none" });
  map.addLayer({ id: "radius-fill", type: "fill", source: "radius", filter: ["==", ["geometry-type"], "Polygon"], paint: p["radius-fill"] });
  map.addLayer({ id: "radius-line", type: "line", source: "radius", filter: ["==", ["geometry-type"], "Polygon"], paint: p["radius-line"] });
  map.addLayer({ id: "dots", type: "circle", source: "dots", layout: vis(isEntry()), paint: p.dots });
  map.addLayer({ id: "sites", type: "circle", source: "sites", filter: ["!", ["has", "point_count"]], layout: vis(!isEntry()), paint: p.sites });
  try { addLabelLayer(); } catch (err) { console.warn("site labels:", err && err.message); }   // labels are extra: the map works without them
  map.addLayer({ id: "sel-acc-fill", type: "fill", source: "sel", filter: ["==", ["geometry-type"], "Polygon"], paint: p["sel-acc-fill"] });
  map.addLayer({ id: "sel-acc-line", type: "line", source: "sel", filter: ["==", ["geometry-type"], "Polygon"], paint: p["sel-acc-line"] });
  map.addLayer({ id: "hover-ring", type: "circle", source: "hover", paint: p["hover-ring"] });
  map.addLayer({ id: "sel-ring", type: "circle", source: "sel", filter: ["==", ["geometry-type"], "Point"], paint: p["sel-ring"] });
  map.addLayer({ id: "radius-centre", type: "circle", source: "radius", filter: ["==", ["geometry-type"], "Point"], paint: p["radius-centre"] });
  clearClusters();
}

// ---- clusters as HTML markers: a count in the mono face inside a ring split by status share
function clusterEl(props) {
  const el = document.createElement("button");
  const n = props.point_count, a = props.a || 0, c = props.c || 0, r = props.r || 0;
  el.type = "button";
  el.className = `cl cl-${n < 100 ? "s" : n < 1000 ? "m" : n < 10000 ? "l" : "xl"}`;
  // ring drawn like a plot: pen arcs on a faint circle, each arc the share of one legacy status
  const arc = (cls, from, len) => (len > 0 ? `<circle class="${cls}" cx="18" cy="18" r="16" pathLength="100" stroke-dasharray="${len.toFixed(2)} ${(100 - len).toFixed(2)}" stroke-dashoffset="${(25 - from).toFixed(2)}"/>` : "");
  const pa = (100 * a) / n, pc = (100 * c) / n, pr = (100 * r) / n;
  el.innerHTML = `<svg viewBox="0 0 36 36" aria-hidden="true"><circle class="r-bg" cx="18" cy="18" r="16"/><circle class="r-o" cx="18" cy="18" r="16"/>${arc("r-a", 0, pa)}${arc("r-c", pa, pc)}${arc("r-r", pa + pc, pr)}</svg><span>${props.point_count_abbreviated ?? n}</span>`;
  el.setAttribute("aria-label", `${n} sites: ${a} abandoned, ${c} closed, ${r} rehabilitated, ${n - a - c - r} other; zoom in`);
  el.addEventListener("click", async (e) => {
    e.stopPropagation();
    const zoom = await expansionZoom(map.getSource("sites"), props.cluster_id);
    map.easeTo({ center: clusterMarkers.get(props.cluster_id)?.getLngLat() || map.getCenter(), zoom, duration: still.matches ? 0 : 400 });
  });
  el.addEventListener("mouseenter", () => clusterHoverFn({ n, abandoned: a, closed: c, rehabilitated: r }, el));
  el.addEventListener("mouseleave", () => clusterHoverFn(null, el));
  return el;
}
function clearClusters() { for (const m of onScreen.values()) m.remove(); onScreen = new Map(); clusterMarkers = new Map(); }
function updateClusters() {
  if (!map.getSource("sites") || isEntry()) { if (onScreen.size) { for (const m of onScreen.values()) m.remove(); onScreen = new Map(); } return; }
  if (!map.isSourceLoaded("sites")) return;
  const next = new Map();
  for (const f of map.querySourceFeatures("sites", { filter: ["has", "point_count"] })) {
    const id = f.properties.cluster_id;
    if (next.has(id)) continue;
    let m = clusterMarkers.get(id);
    if (!m) { m = new lib.Marker({ element: clusterEl(f.properties) }).setLngLat(f.geometry.coordinates); clusterMarkers.set(id, m); }
    next.set(id, m);
    if (!onScreen.has(id)) m.addTo(map);
  }
  for (const [id, m] of onScreen) if (!next.has(id)) m.remove();
  onScreen = next;
}

// ---- entry view: state cards (built by the app) shown while zoomed out
function updateEntry() {
  const on = isEntry();
  if (on !== entryShown) {
    entryShown = on;
    for (const m of entryMarkers) on ? m.addTo(map) : m.remove();
    if (map.getLayer("dots")) { map.setLayoutProperty("dots", "visibility", on ? "visible" : "none"); map.setLayoutProperty("sites", "visibility", on ? "none" : "visible"); }
  }
  if (on && dirty.dots) { map.getSource("dots").setData(data); dirty.dots = false; }
  if (!on && dirty.sites) { clearClusters(); map.getSource("sites").setData(data); dirty.sites = false; }
}

// MapLibre 4 returns a promise; Mapbox GL JS takes a callback.
const expansionZoom = (src, id) => new Promise((resolve, reject) => {
  const r = src.getClusterExpansionZoom(id, (err, z) => (err ? reject(err) : resolve(z)));
  if (r && typeof r.then === "function") r.then(resolve, reject);
});

const view = () => {
  const b = map.getBounds(), c = map.getCenter();
  return { bbox: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], center: [c.lng, c.lat], zoom: map.getZoom() };
};

function wireInteraction() {
  const quiet = () => picking || performance.now() - pickedAt < 400;   // a radius was just drawn or set here
  map.on("click", "sites", (e) => { if (!quiet()) clickFn(e.features[0].properties.ama_id, e.features[0].properties.i); });
  map.on("click", "dots", (e) => { if (!quiet()) clickFn(e.features[0].properties.ama_id, e.features[0].properties.i); });
  map.on("click", "site-labels", (e) => { if (!quiet() && !map.queryRenderedFeatures(e.point, { layers: ["sites"] }).length) clickFn(e.features[0].properties.ama_id, e.features[0].properties.i); });
  map.on("mouseenter", "site-labels", () => { if (!picking) map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseleave", "site-labels", () => { if (!picking) map.getCanvas().style.cursor = ""; });
  for (const l of ["sites", "dots"]) {
    map.on("mousemove", l, (e) => { if (picking) return; map.getCanvas().style.cursor = "pointer"; const f = e.features[0]; hoverFn({ i: f.properties.i, id: f.properties.ama_id, point: e.point }); });
    map.on("mouseleave", l, () => { if (!picking) map.getCanvas().style.cursor = ""; hoverFn(null); });
  }
  wireDraw();
  map.on("render", updateClusters);
  map.on("zoom", updateEntry);
  map.on("moveend", () => { updateEntry(); refreshLabels(); viewFn(view()); });
}

async function start(kind, container, bounds, token) {
  lib = await loadLib(kind);
  const opts = { container, bounds, fitBoundsOptions: { padding: 30, animate: false }, dragRotate: false, pitchWithRotate: false };
  if (kind === "mapbox") {
    Object.assign(opts, { accessToken: token, style: MAPBOX_STYLES[dark.matches ? "dark" : "light"], projection: "mercator" });
  } else {
    Object.assign(opts, { style: { version: 8,
      sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" } },
      layers: [{ id: "osm", type: "raster", source: "osm", paint: osmPaint() }], ...(glyphs ? { glyphs } : {}) } });
  }
  if (!bounds) Object.assign(opts, { center: [0, 0], zoom: 0 });
  const m = new lib.Map(opts);
  m.addControl(new lib.NavigationControl({ showCompass: false }), "top-right");
  m.addControl(new lib.ScaleControl({ unit: "metric" }), "bottom-right");
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`${kind} did not start in ${START_TIMEOUT_MS / 1000} s`)), START_TIMEOUT_MS);
    m.once("error", (e) => { if (!m.isStyleLoaded()) { clearTimeout(timer); reject(e.error || new Error(`${kind} failed to start`)); } });
    m.once("style.load", () => { clearTimeout(timer); resolve(); });
  }).catch((err) => { try { m.remove(); } catch { /* already gone */ } throw err; });
  map = m; provider = kind;
  m.on("style.load", () => { flattenBasemap(); addLayers(); entryShown = !isEntry(); updateEntry(); refreshLabels(); });   // later style changes
  flattenBasemap();
  addLayers();
  entryShown = !isEntry(); updateEntry();
  wireInteraction();
  window.amaMap = m; // read by tests/ui_smoke.mjs: getCenter() and getBounds()
  document.body.dataset.map = kind;
  return m;
}

// WebGL is what both libraries draw with; without it neither can start (no point loading them).
export function webglSupported() {
  try { const c = document.createElement("canvas"); return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl") || c.getContext("experimental-webgl"))); }
  catch { return false; }
}

// Create the map fitted to extent [x0, y0, x1, y1]; resolves once the points layers exist.
// `entryZoom`: below this zoom the entry view (dots and state cards) shows instead of clusters.
// Rejects when no map can start (the caller carries on without one).
export function createMap(container, { extent, entryZoom: ez } = {}) {
  if (ez) entryZoom = ez;
  const bounds = extent ? [[extent[0], extent[1]], [extent[2], extent[3]]] : undefined;
  ready = (async () => {
    if (!webglSupported()) throw Object.assign(new Error("WebGL is not available in this browser"), { code: "no-webgl" });
    const cfg = await readConfig();
    // MapLibre's fallback style has no glyphs of its own: a glyph server and font in config.json give its
    // labels text ({ "glyphs": "https://…/{fontstack}/{range}.pbf", "labelFont": ["…"] }); without them
    // site labels are drawn as symbols alone. Mapbox uses its style's own glyphs and font.
    if (typeof cfg.glyphs === "string" && /^https:\/\/.*\{fontstack\}.*\{range\}/.test(cfg.glyphs)) glyphs = cfg.glyphs;
    if (Array.isArray(cfg.labelFont) && cfg.labelFont.every((x) => typeof x === "string")) labelFont = cfg.labelFont;
    if (cfg.map === "mapbox" && typeof cfg.mapboxToken === "string" && cfg.mapboxToken.startsWith("pk.")) {
      try { return await start("mapbox", container, bounds, cfg.mapboxToken); }
      catch (err) { console.warn("Mapbox could not start; using MapLibre.", err && err.message ? String(err.message).split(cfg.mapboxToken).join("***") : ""); }
    }
    return start("maplibre", container, bounds);
  })();
  return ready;
}

// Points: a FeatureCollection whose features carry properties { ama_id, i, s } (i = row in the
// explorer's columns, s = status).
export const setPoints = (geojson) => {
  data = geojson;
  if (!map) return;
  if (isEntry()) { map.getSource("dots").setData(data); dirty = { dots: false, sites: true }; }
  else { clearClusters(); map.getSource("sites").setData(data); dirty = { dots: true, sites: false }; }
  refreshLabels();
};
const ease = () => (still.matches ? { animate: false } : { duration: 500 });
export const fit = (bounds, { animate = false, padding = 30, maxZoom = 13 } = {}) => map && map.fitBounds(bounds, { padding, maxZoom, ...(animate ? ease() : { animate: false }) });
export const setView = ({ center, zoom }, animate = false) => (!map ? undefined : animate ? map.easeTo({ center, zoom, ...ease() }) : map.jumpTo({ center, zoom }));
// with no map, the "view" is the whole world, so every matching site is listed
export const getView = () => (map ? view() : { bbox: [-180, -90, 180, 90], center: [0, 0], zoom: 0 });
export const resize = () => map && map.resize();
export const onSiteClick = (fn) => { clickFn = fn; };
export const onSiteHover = (fn) => { hoverFn = fn; };
export const onClusterHover = (fn) => { clusterHoverFn = fn; };
export const onView = (fn) => { viewFn = fn; };
export const mapProvider = () => provider;
export const project = ([lon, lat]) => (map ? map.project([lon, lat]) : { x: 0, y: 0 });
export const container = () => (map ? map.getContainer() : null);
export const hasMap = () => !!map;

// Region cards for the entry view: [{ lon, lat, el }]. The app builds the elements.
export function setEntryCards(cards) {
  for (const m of entryMarkers) m.remove();
  if (!map) { entryMarkers = []; return; }
  entryMarkers = cards.map((c) => new lib.Marker({ element: c.el, anchor: "center" }).setLngLat([c.lon, c.lat]));
  if (isEntry()) for (const m of entryMarkers) m.addTo(map);
  entryShown = isEntry();
}

// A circle of radius `km` around a point, as a polygon ring (spherical approximation).
function circle(lon, lat, km, steps = 96) {
  const R = 6371.0088, d = km / R, φ1 = (lat * Math.PI) / 180, λ1 = (lon * Math.PI) / 180, ring = [];
  for (let k = 0; k <= steps; k++) {
    const θ = (2 * Math.PI * k) / steps;
    const φ2 = Math.asin(Math.sin(φ1) * Math.cos(d) + Math.cos(φ1) * Math.sin(d) * Math.cos(θ));
    const λ2 = λ1 + Math.atan2(Math.sin(θ) * Math.sin(d) * Math.cos(φ1), Math.cos(d) - Math.sin(φ1) * Math.sin(φ2));
    ring.push([(λ2 * 180) / Math.PI, (φ2 * 180) / Math.PI]);
  }
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [ring] }, properties: {} };
}
const pt = (lon, lat) => ({ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: {} });
const setOverlay = (k, fc) => { overlay[k] = fc; map && map.getSource(k) && map.getSource(k).setData(fc); };

// The selected site, with a dashed circle of its recorded position accuracy when there is one.
// The pin is an HTML marker so it stays above the HTML clusters (a site inside a cluster is
// still shown where it is).
let selPin = null;
export function setSelection(s) {
  setOverlay("sel", s ? { type: "FeatureCollection", features: [...(s.accuracyM ? [circle(s.lon, s.lat, s.accuracyM / 1000, 48)] : []), pt(s.lon, s.lat)] } : EMPTY);
  if (!map) return;
  if (!s) { if (selPin) { selPin.remove(); selPin = null; } return; }
  if (!selPin) { const el = document.createElement("div"); el.className = "sel-pin"; el.setAttribute("aria-hidden", "true"); selPin = new lib.Marker({ element: el, anchor: "center" }); }
  selPin.setLngLat([s.lon, s.lat]).addTo(map);
}
export const setHover = (s) => setOverlay("hover", s ? { type: "FeatureCollection", features: [pt(s.lon, s.lat)] } : EMPTY);
export function setRadius(r) {
  radiusNow = r ? { lat: r.lat, lon: r.lon, km: r.km } : null;
  setOverlay("radius", r ? { type: "FeatureCollection", features: [circle(r.lon, r.lat, r.km), pt(r.lon, r.lat)] } : EMPTY);
  if (map) placeHandles(r);
}
export const radiusBounds = (r) => { const ring = circle(r.lon, r.lat, r.km, 32).geometry.coordinates[0]; const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]); return [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]]; };

// ---- radius by direct manipulation (owner, R2.2). With the tool on (pickPoint), press on the
// map and drag outward: the press is the centre, the drag the radius, the distance shown live; a
// plain click sets only the centre. On touch, touch and hold, then drag: until the hold fires,
// pan and pinch work as usual. Once a radius is set, two handles edit it: drag the centre to move
// it, the edge handle to resize it. Every finished gesture is reported once (onRadiusEdit or the
// pickPoint promise); while dragging only the drawing changes, so nothing is recounted.
let pickedAt = -1e9, live = null, radiusNow = null, handles = null, radiusEditFn = () => {};
export const onRadiusEdit = (fn) => { radiusEditFn = fn; };
const R_EARTH = 6371.0088, rad = Math.PI / 180;
export function kmBetween(a, b) {
  const h = Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lon - a.lon) * rad) / 2) ** 2;
  return 2 * R_EARTH * Math.asin(Math.min(1, Math.sqrt(h)));
}
function destination(lon, lat, km, bearing) {
  const d = km / R_EARTH, θ = bearing * rad, φ1 = lat * rad, λ1 = lon * rad;
  const φ2 = Math.asin(Math.sin(φ1) * Math.cos(d) + Math.cos(φ1) * Math.sin(d) * Math.cos(θ));
  const λ2 = λ1 + Math.atan2(Math.sin(θ) * Math.sin(d) * Math.cos(φ1), Math.cos(d) - Math.sin(φ1) * Math.sin(φ2));
  return { lon: λ2 / rad, lat: φ2 / rad };
}
const fmtKm = (k) => (k < 1 ? `${Math.round(k * 1000)} m` : k < 10 ? `${k.toFixed(2)} km` : k < 100 ? `${k.toFixed(1)} km` : `${Math.round(k)} km`);
const ll = (e) => ({ lon: e.lngLat.lng, lat: e.lngLat.lat });
// live drawing goes straight to the source; the set radius (overlay.radius) is put back after
const drawCircle = (c, km) => map.getSource("radius")?.setData({ type: "FeatureCollection", features: [circle(c.lon, c.lat, km), pt(c.lon, c.lat)] });
const restoreCircle = () => map.getSource("radius")?.setData(overlay.radius);
// the live distance, beside the pointer or the edge handle
function showLive(text, lngLat) {
  if (!live) { live = document.createElement("div"); live.className = "r-live"; live.setAttribute("role", "status"); map.getContainer().append(live); }
  const p = map.project([lngLat.lon, lngLat.lat]);
  live.textContent = text; live.hidden = false;
  live.style.transform = `translate(${Math.round(p.x)}px, ${Math.round(p.y)}px)`;
}
const hideLive = () => { if (live) live.hidden = true; };

function wireDraw() {
  let start = null, startPx = null, drawing = false, hold = 0, touchStartPx = null;
  const MOVE_PX = 6;
  const update = (e) => {
    const k = kmBetween(start, ll(e));
    drawCircle(start, k); showLive(fmtKm(k), ll(e));
  };
  const finish = (e) => {
    const p = picking; picking = null; pickedAt = performance.now();
    const moved = drawing && e && Math.hypot(e.point.x - startPx.x, e.point.y - startPx.y) > MOVE_PX;
    const r = moved ? { ...start, km: kmBetween(start, ll(e)) } : start;
    start = null; drawing = false; hideLive(); map.getCanvas().style.cursor = "";
    map.dragPan.enable();
    if (!moved) restoreCircle();
    p && p.resolve(r);
  };
  // mouse: the press starts the drawing (and stops the map from panning)
  map.on("mousedown", (e) => {
    if (!picking || e.originalEvent.button !== 0) return;
    e.preventDefault();
    start = ll(e); startPx = e.point; drawing = true;
  });
  map.on("mousemove", (e) => {
    if (!drawing || !start || e.originalEvent.type.startsWith("touch")) return;
    if (Math.hypot(e.point.x - startPx.x, e.point.y - startPx.y) > MOVE_PX) update(e);
  });
  map.on("mouseup", (e) => { if (picking && drawing) finish(e); });
  // touch: hold still, then drag; a tap sets the centre
  map.on("touchstart", (e) => {
    if (!picking) return;
    clearTimeout(hold);
    if (e.points.length !== 1) return;   // pinch: leave it to the map
    touchStartPx = e.point; const at = ll(e);
    hold = setTimeout(() => { start = at; startPx = touchStartPx; drawing = true; map.dragPan.disable(); showLive("0 m", at); }, 450);
  });
  map.on("touchmove", (e) => {
    if (!picking) return;
    if (!drawing) { if (touchStartPx && Math.hypot(e.point.x - touchStartPx.x, e.point.y - touchStartPx.y) > MOVE_PX * 2) clearTimeout(hold); return; }
    e.preventDefault(); update(e);
  });
  map.on("touchend", (e) => {
    if (!picking) return;
    clearTimeout(hold);
    if (drawing) { finish(e); return; }
    if (touchStartPx && e.points.length === 0 && Math.hypot(e.point.x - touchStartPx.x, e.point.y - touchStartPx.y) <= MOVE_PX * 2) { start = ll(e); startPx = e.point; finish(null); }
    touchStartPx = null;
  });
  map.on("touchcancel", () => { clearTimeout(hold); if (drawing) { drawing = false; start = null; hideLive(); map.dragPan.enable(); restoreCircle(); } });
}

// Handles on a set radius: the centre (move) and a point on its edge, due east (resize).
function placeHandles(r) {
  if (!r) { if (handles) { handles.c.remove(); handles.e.remove(); handles = null; } return; }
  if (!handles) {
    const el = (cls, label) => { const d = document.createElement("div"); d.className = `r-handle ${cls}`; d.title = label; d.setAttribute("aria-hidden", "true"); return d; };
    const c = new lib.Marker({ element: el("r-c", "Drag to move the centre"), draggable: true, anchor: "center" });
    const e = new lib.Marker({ element: el("r-e", "Drag to change the distance"), draggable: true, anchor: "center" });
    const centreAt = () => { const p = c.getLngLat(); return { lon: p.lng, lat: p.lat }; };
    c.on("drag", () => { const o = centreAt(), d = destination(o.lon, o.lat, radiusNow.km, 90); e.setLngLat([d.lon, d.lat]); drawCircle(o, radiusNow.km); showLive(fmtKm(radiusNow.km), d); });
    c.on("dragend", () => { hideLive(); pickedAt = performance.now(); radiusEditFn({ ...centreAt(), km: radiusNow.km }); });
    const kmNow = () => { const p = e.getLngLat(); return kmBetween(radiusNow, { lon: p.lng, lat: p.lat }); };
    e.on("drag", () => { const k = kmNow(), p = e.getLngLat(); drawCircle(radiusNow, k); showLive(fmtKm(k), { lon: p.lng, lat: p.lat }); });
    e.on("dragend", () => { hideLive(); pickedAt = performance.now(); radiusEditFn({ lat: radiusNow.lat, lon: radiusNow.lon, km: Math.max(0.05, kmNow()) }); });
    handles = { c, e };
  }
  const d = destination(r.lon, r.lat, r.km, 90);
  handles.c.setLngLat([r.lon, r.lat]).addTo(map);
  handles.e.setLngLat([d.lon, d.lat]).addTo(map);
}

// Tool on: resolves with { lon, lat } for a click, or { lon, lat, km } for a drawn radius.
export function pickPoint() {
  if (!map) return Promise.reject(new Error("no map"));
  cancelPick();
  map.getCanvas().style.cursor = "crosshair";
  return new Promise((resolve, reject) => { picking = { resolve, reject }; });
}
export function cancelPick() { if (picking) { const p = picking; picking = null; hideLive(); map.dragPan.enable(); restoreCircle(); map.getCanvas().style.cursor = ""; p.reject(new Error("cancelled")); } }

// Basemap: "map" or "satellite". Satellite is Mapbox only.
export const hasSatellite = () => provider === "mapbox";
export function setBasemap(kind) {
  if (!hasSatellite() || kind === basemap) return;
  basemap = kind;
  map.setStyle(kind === "satellite" ? MAPBOX_STYLES.satellite : MAPBOX_STYLES[dark.matches ? "dark" : "light"]);
}
export const getBasemap = () => basemap;
