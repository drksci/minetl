// The only file that names a map library (docs/SPEC-DEPLOY.md section 4.1, DECISIONS D39).
// config.json next to index.html picks the library at run time:
//   { "map": "mapbox" | "maplibre", "mapboxToken": "pk..." }
// A missing file, a missing or non-public token, or "maplibre" gives MapLibre with the
// OpenStreetMap raster style. If Mapbox fails to start (bad or restricted token, CDN down),
// the map falls back to MapLibre instead of leaving the page blank.
//
// Mapbox terms (docs/research/mapbox-terms.md, PT 1.5, 1.6, 1.9, 1.10): Mapbox content is
// DISPLAY ONLY. Nothing here may read pixels or elevation from Mapbox tiles (no
// queryTerrainElevation, no canvas read-back, no preserveDrawingBuffer), cache or export
// them, or hand them to a PDF or other export. The Mapbox logo and attribution stay on.
import { tok } from "./ui.js";

const LIBS = {
  maplibre: { js: "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.js", css: "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.css", global: "maplibregl" },
  mapbox: { js: "https://api.mapbox.com/mapbox-gl-js/v3.36.0/mapbox-gl.js", css: "https://api.mapbox.com/mapbox-gl-js/v3.36.0/mapbox-gl.css", global: "mapboxgl" },
};
const MAPBOX_STYLES = { map: "mapbox://styles/mapbox/outdoors-v12", satellite: "mapbox://styles/mapbox/satellite-streets-v12" };
const START_TIMEOUT_MS = 20000;

let lib, map, provider, ready, clickFn = () => {};
let data = { type: "FeatureCollection", features: [] };   // latest points, re-applied after a style change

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

function sitePaint() {
  return { "circle-color": ["match", ["get", "status"], "ABANDONED", tok("--ds-pen-pink"), "CLOSED", tok("--ds-pen-amber"), "REHABILITATED", tok("--ds-pen-teal"), tok("--ds-color-mute")],
    "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 2, 10, 5], "circle-stroke-width": 1, "circle-stroke-color": tok("--ds-color-paper") };
}
function applyTheme() {
  if (!map || !map.getLayer("sites")) return;
  for (const [k, v] of Object.entries(sitePaint())) map.setPaintProperty("sites", k, v);
  map.setPaintProperty("clusters", "circle-color", tok("--ds-color-paper"));
  map.setPaintProperty("clusters", "circle-stroke-color", tok("--ds-color-ink"));
}

// Our own points, as a clustered GeoJSON source over whichever basemap is showing.
function addSiteLayers() {
  if (map.getSource("sites")) return;
  map.addSource("sites", { type: "geojson", cluster: true, clusterRadius: 40, clusterMaxZoom: 11, data });
  map.addLayer({ id: "clusters", type: "circle", source: "sites", filter: ["has", "point_count"],
    paint: { "circle-color": tok("--ds-color-paper"), "circle-stroke-color": tok("--ds-color-ink"), "circle-stroke-width": 1.5,
      "circle-radius": ["step", ["get", "point_count"], 12, 100, 16, 1000, 22, 10000, 28] } });
  map.addLayer({ id: "sites", type: "circle", source: "sites", filter: ["!", ["has", "point_count"]], paint: sitePaint() });
}

// MapLibre 4 returns a promise; Mapbox GL JS takes a callback.
const expansionZoom = (src, id) => new Promise((resolve, reject) => {
  const r = src.getClusterExpansionZoom(id, (err, z) => (err ? reject(err) : resolve(z)));
  if (r && typeof r.then === "function") r.then(resolve, reject);
});

function wireInteraction() {
  map.on("click", "sites", (e) => clickFn(e.features[0].properties.ama_id));
  map.on("click", "clusters", async (e) => {
    const f = e.features[0];
    map.easeTo({ center: f.geometry.coordinates, zoom: await expansionZoom(map.getSource("sites"), f.properties.cluster_id) });
  });
  for (const l of ["sites", "clusters"]) { map.on("mouseenter", l, () => (map.getCanvas().style.cursor = "pointer")); map.on("mouseleave", l, () => (map.getCanvas().style.cursor = "")); }
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
}

// Street and satellite toggle (Mapbox only). A style change drops our layers, so they are
// added again on every style.load.
function satelliteControl() {
  let sat = false, btn;
  return {
    onAdd(m) {
      const el = document.createElement("div"); el.className = "mapboxgl-ctrl mapboxgl-ctrl-group";
      btn = document.createElement("button"); btn.type = "button"; btn.textContent = "Satellite"; btn.setAttribute("aria-pressed", "false"); btn.style.width = "auto"; btn.style.padding = "0 8px";
      btn.onclick = () => { sat = !sat; btn.setAttribute("aria-pressed", String(sat)); btn.textContent = sat ? "Map" : "Satellite"; m.setStyle(MAPBOX_STYLES[sat ? "satellite" : "map"]); };
      el.append(btn); return el;
    },
    onRemove() { btn = null; },
  };
}

async function start(kind, container, bounds, token) {
  lib = await loadLib(kind);
  const opts = { container, bounds, fitBoundsOptions: { padding: 30, animate: false } };
  if (kind === "mapbox") {
    Object.assign(opts, { accessToken: token, style: MAPBOX_STYLES.map });
  } else {
    Object.assign(opts, { style: { version: 8,
      sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } },
      layers: [{ id: "osm", type: "raster", source: "osm" }] } });
  }
  if (!bounds) Object.assign(opts, { center: [0, 0], zoom: 0 });
  const m = new lib.Map(opts);
  m.addControl(new lib.NavigationControl({ showCompass: false }), "top-right");
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`${kind} did not start in ${START_TIMEOUT_MS / 1000} s`)), START_TIMEOUT_MS);
    m.once("error", (e) => { if (!m.isStyleLoaded()) { clearTimeout(timer); reject(e.error || new Error(`${kind} failed to start`)); } });
    m.once("style.load", () => { clearTimeout(timer); resolve(); });
  }).catch((err) => { try { m.remove(); } catch { /* already gone */ } throw err; });
  map = m; provider = kind;
  if (kind === "mapbox") m.addControl(satelliteControl(), "top-right");
  m.on("style.load", addSiteLayers);   // later style changes
  addSiteLayers();
  wireInteraction();
  window.amaMap = m; // read by tests/ui_smoke.mjs: getCenter() and getBounds()
  document.body.dataset.map = kind;
  return m;
}

// Create the map fitted to extent [x0, y0, x1, y1]; resolves once the points layers exist.
export function createMap(container, { extent } = {}) {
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
export const setPoints = (geojson) => { data = geojson; map.getSource("sites").setData(data); };
export const fit = (bounds) => map.fitBounds(bounds, { padding: 30, animate: false });
export const resize = () => map && map.resize();
export const onSiteClick = (fn) => { clickFn = fn; };
export const mapProvider = () => provider;
