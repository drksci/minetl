// The only file that names a map library (docs/SPEC-DEPLOY.md section 4.1, DECISIONS D39).
// config.json next to index.html picks the library at run time:
//   { "map": "mapbox" | "maplibre", "mapboxToken": "pk..." }
// A missing file, a missing or non-public token, or "maplibre" gives MapLibre with the
// OpenStreetMap raster style (desaturated, and inverted in dark mode, so the basemap stays
// achromatic). If Mapbox fails to start (bad or restricted token, CDN down), the map falls
// back to MapLibre instead of leaving the page blank.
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
//   overlays   the selected site with its recorded accuracy, the hovered site, and a radius circle
import { tok } from "./ui.js";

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
const dark = matchMedia("(prefers-color-scheme: dark)");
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
    const r = await fetch(new URL("config.json", location.href), { cache: "no-cache" });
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
// Mapbox's light and dark styles redrawn as a pen plot on paper: no fills at all; the coast and
// lakes as an ink line, boundaries dashed, roads fine grey strokes, labels quiet. The only colour
// on the map is our pens. (The map language for later views too: plans, sections, 3D.)
function flattenBasemap() {
  if (provider !== "mapbox" || basemap !== "map" || !map.getStyle()) return;
  const paper = tok("--ds-color-paper"), ink = tok("--ds-color-ink");
  const fine = mix(ink, paper, 0.22), mid = mix(ink, paper, 0.5), label = mix(ink, paper, 0.62);
  let firstSymbol;
  for (const l of map.getStyle().layers) {
    if (l.source === "sites" || l.source === "dots" || ["sel", "hover", "radius"].includes(l.source)) continue;
    try {
      if (l.type === "background") map.setPaintProperty(l.id, "background-color", paper);
      else if (l.type === "fill" && /water/.test(l.id)) { map.setPaintProperty(l.id, "fill-color", paper); map.setPaintProperty(l.id, "fill-outline-color", paper); }
      else if (l.type === "fill" || l.type === "hillshade" || l.type === "fill-extrusion") map.setLayoutProperty(l.id, "visibility", "none");
      else if (l.type === "line" && /admin|boundary/.test(l.id)) { map.setPaintProperty(l.id, "line-color", mid); }
      else if (l.type === "line" && /water|river|stream|canal/.test(l.id)) map.setPaintProperty(l.id, "line-color", fine);
      else if (l.type === "line") map.setPaintProperty(l.id, "line-color", fine);
      else if (l.type === "symbol") { firstSymbol ||= l.id; map.setPaintProperty(l.id, "text-color", label); map.setPaintProperty(l.id, "text-halo-color", paper); map.setPaintProperty(l.id, "icon-opacity", 0); }
    } catch { /* a layer this style does not paint that way */ }
  }
  // the coastline and lake shores, drawn from the water polygons as one ink line
  const src = Object.entries(map.getStyle().sources).find(([, v]) => v.type === "vector" && /mapbox-streets/.test(v.url || ""));
  if (src && !map.getLayer("plot-water")) {
    try { map.addLayer({ id: "plot-water", type: "line", source: src[0], "source-layer": "water", paint: { "line-color": ink, "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.6, 10, 1.1], "line-opacity": 0.8 } }, firstSymbol); } catch { /* style without that layer */ }
  }
}

function applyTheme() {
  if (!map) return;
  if (provider === "mapbox" && basemap === "map") { map.setStyle(MAPBOX_STYLES[dark.matches ? "dark" : "light"]); return; }
  if (map.getLayer("osm")) for (const [k, v] of Object.entries(osmPaint())) map.setPaintProperty("osm", k, v);
  for (const [layer, p] of Object.entries(paints())) if (map.getLayer(layer)) for (const [k, v] of Object.entries(p)) map.setPaintProperty(layer, k, v);
}

// Our layers, added again after every style change (a style change drops them).
function addLayers() {
  if (map.getSource("sites")) return;
  const p = paints();
  map.addSource("dots", { type: "geojson", data: isEntry() ? data : EMPTY });
  map.addSource("sites", { type: "geojson", data: isEntry() ? EMPTY : data, cluster: true, clusterRadius: 46, clusterMaxZoom: 12,
    clusterProperties: Object.fromEntries(Object.entries(LEGACY).map(([s, k]) => [k, ["+", ["case", ["==", ["get", "s"], s], 1, 0]]])) });
  dirty = { dots: !isEntry(), sites: isEntry() };
  for (const k of ["sel", "hover", "radius"]) map.addSource(k, { type: "geojson", data: overlay[k] });
  const vis = (on) => ({ visibility: on ? "visible" : "none" });
  map.addLayer({ id: "radius-fill", type: "fill", source: "radius", filter: ["==", ["geometry-type"], "Polygon"], paint: p["radius-fill"] });
  map.addLayer({ id: "radius-line", type: "line", source: "radius", filter: ["==", ["geometry-type"], "Polygon"], paint: p["radius-line"] });
  map.addLayer({ id: "dots", type: "circle", source: "dots", layout: vis(isEntry()), paint: p.dots });
  map.addLayer({ id: "sites", type: "circle", source: "sites", filter: ["!", ["has", "point_count"]], layout: vis(!isEntry()), paint: p.sites });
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
  map.on("click", "sites", (e) => { if (!picking) clickFn(e.features[0].properties.ama_id, e.features[0].properties.i); });
  map.on("click", "dots", (e) => { if (!picking) clickFn(e.features[0].properties.ama_id, e.features[0].properties.i); });
  for (const l of ["sites", "dots"]) {
    map.on("mousemove", l, (e) => { if (picking) return; map.getCanvas().style.cursor = "pointer"; const f = e.features[0]; hoverFn({ i: f.properties.i, id: f.properties.ama_id, point: e.point }); });
    map.on("mouseleave", l, () => { if (!picking) map.getCanvas().style.cursor = ""; hoverFn(null); });
  }
  map.on("click", (e) => { if (picking) { const p = picking; picking = null; map.getCanvas().style.cursor = ""; p.resolve({ lon: e.lngLat.lng, lat: e.lngLat.lat }); } });
  map.on("render", updateClusters);
  map.on("zoom", updateEntry);
  map.on("moveend", () => { updateEntry(); viewFn(view()); });
  dark.addEventListener("change", applyTheme);
}

async function start(kind, container, bounds, token) {
  lib = await loadLib(kind);
  const opts = { container, bounds, fitBoundsOptions: { padding: 30, animate: false }, dragRotate: false, pitchWithRotate: false };
  if (kind === "mapbox") {
    Object.assign(opts, { accessToken: token, style: MAPBOX_STYLES[dark.matches ? "dark" : "light"], projection: "mercator" });
  } else {
    Object.assign(opts, { style: { version: 8,
      sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" } },
      layers: [{ id: "osm", type: "raster", source: "osm", paint: osmPaint() }] } });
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
  m.on("style.load", () => { flattenBasemap(); addLayers(); entryShown = !isEntry(); updateEntry(); });   // later style changes
  flattenBasemap();
  addLayers();
  entryShown = !isEntry(); updateEntry();
  wireInteraction();
  window.amaMap = m; // read by tests/ui_smoke.mjs: getCenter() and getBounds()
  document.body.dataset.map = kind;
  return m;
}

// Create the map fitted to extent [x0, y0, x1, y1]; resolves once the points layers exist.
// `entryZoom`: below this zoom the entry view (dots and state cards) shows instead of clusters.
export function createMap(container, { extent, entryZoom: ez } = {}) {
  if (ez) entryZoom = ez;
  const bounds = extent ? [[extent[0], extent[1]], [extent[2], extent[3]]] : undefined;
  ready = (async () => {
    const cfg = await readConfig();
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
  if (isEntry()) { map.getSource("dots").setData(data); dirty = { dots: false, sites: true }; }
  else { clearClusters(); map.getSource("sites").setData(data); dirty = { dots: true, sites: false }; }
};
const ease = () => (still.matches ? { animate: false } : { duration: 500 });
export const fit = (bounds, { animate = false, padding = 30, maxZoom = 13 } = {}) => map.fitBounds(bounds, { padding, maxZoom, ...(animate ? ease() : { animate: false }) });
export const setView = ({ center, zoom }, animate = false) => (animate ? map.easeTo({ center, zoom, ...ease() }) : map.jumpTo({ center, zoom }));
export const getView = () => view();
export const resize = () => map && map.resize();
export const onSiteClick = (fn) => { clickFn = fn; };
export const onSiteHover = (fn) => { hoverFn = fn; };
export const onClusterHover = (fn) => { clusterHoverFn = fn; };
export const onView = (fn) => { viewFn = fn; };
export const mapProvider = () => provider;
export const project = ([lon, lat]) => map.project([lon, lat]);
export const container = () => map.getContainer();

// Region cards for the entry view: [{ lon, lat, el }]. The app builds the elements.
export function setEntryCards(cards) {
  for (const m of entryMarkers) m.remove();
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
export const setRadius = (r) => setOverlay("radius", r ? { type: "FeatureCollection", features: [circle(r.lon, r.lat, r.km), pt(r.lon, r.lat)] } : EMPTY);
export const radiusBounds = (r) => { const ring = circle(r.lon, r.lat, r.km, 32).geometry.coordinates[0]; const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]); return [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]]; };

// One click on the map gives a point; cancelPick() abandons it.
export function pickPoint() {
  cancelPick();
  map.getCanvas().style.cursor = "crosshair";
  return new Promise((resolve, reject) => { picking = { resolve, reject }; });
}
export function cancelPick() { if (picking) { const p = picking; picking = null; map.getCanvas().style.cursor = ""; p.reject(new Error("cancelled")); } }

// Basemap: "map" or "satellite". Satellite is Mapbox only.
export const hasSatellite = () => provider === "mapbox";
export function setBasemap(kind) {
  if (!hasSatellite() || kind === basemap) return;
  basemap = kind;
  map.setStyle(kind === "satellite" ? MAPBOX_STYLES.satellite : MAPBOX_STYLES[dark.matches ? "dark" : "light"]);
}
export const getBasemap = () => basemap;
