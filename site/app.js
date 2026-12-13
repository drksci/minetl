import { openDb, getJson, query } from "./db.js";
import { $, esc, n, mark, tok } from "./ui.js";
import { sitePage, sourcesPage, dataPage, aboutPage } from "./pages.js";

const FILTERS = ["q", "view", "status", "commodity", "country", "admin1"];
let conn, index, sources;

// ---- hash routing: #/  #/?q=..&status=..  #/site/<id>  #/sources  #/data  #/about
const parseHash = () => {
  const [path, qs = ""] = location.hash.replace(/^#/, "").split("?");
  return { parts: path.split("/").filter(Boolean), params: new URLSearchParams(qs) };
};
const setFilterHash = () => {
  const p = new URLSearchParams();
  for (const id of FILTERS) { const v = $(id).value.trim(); if (v && !(id === "view" && v === "legacy")) p.set(id, v); }
  const qs = p.toString();
  location.hash = `#/${qs ? "?" + qs : ""}`;
};

// ---- map
let map, mapReady;
function initMap() {
  map = new maplibregl.Map({
    container: "map", center: [0, 0], zoom: 0,
    style: { version: 8,
      sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } },
      layers: [{ id: "osm", type: "raster", source: "osm" }] },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  mapReady = new Promise((res) => map.on("load", res));
  window.amaMap = map; // read by tests/ui_smoke.mjs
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
async function addLayers() {
  await mapReady;
  map.addSource("sites", { type: "geojson", cluster: true, clusterRadius: 40, clusterMaxZoom: 11, data: { type: "FeatureCollection", features: [] } });
  map.addLayer({ id: "clusters", type: "circle", source: "sites", filter: ["has", "point_count"],
    paint: { "circle-color": tok("--ds-color-paper"), "circle-stroke-color": tok("--ds-color-ink"), "circle-stroke-width": 1.5,
      "circle-radius": ["step", ["get", "point_count"], 12, 100, 16, 1000, 22, 10000, 28] } });
  map.addLayer({ id: "sites", type: "circle", source: "sites", filter: ["!", ["has", "point_count"]], paint: sitePaint() });
  map.on("click", "sites", (e) => { location.hash = `#/site/${e.features[0].properties.ama_id}`; });
  map.on("click", "clusters", async (e) => {
    const f = e.features[0]; const z = await map.getSource("sites").getClusterExpansionZoom(f.properties.cluster_id);
    map.easeTo({ center: f.geometry.coordinates, zoom: z });
  });
  for (const l of ["sites", "clusters"]) { map.on("mouseenter", l, () => (map.getCanvas().style.cursor = "pointer")); map.on("mouseleave", l, () => (map.getCanvas().style.cursor = "")); }
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
}

// ---- atlas
function filterState(params) { const s = {}; for (const id of FILTERS) s[id] = params.get(id) || (id === "view" ? "legacy" : ""); return s; }
let lastKey = "", fitted = false;
async function showAtlas(params) {
  const f = filterState(params);
  for (const id of FILTERS) if ($(id).value !== f[id]) $(id).value = f[id];
  const key = JSON.stringify(f);
  if (key === lastKey) return;
  lastKey = key;
  const where = [], args = [];
  if (f.q) { where.push("(name ILIKE ? OR ama_id ILIKE ? OR array_to_string(alt_names, ' ') ILIKE ?)"); const p = `%${f.q}%`; args.push(p, p, p); }
  if (f.view === "legacy") where.push("is_legacy");
  if (f.status) { where.push("status = ?"); args.push(f.status); }
  if (f.commodity) { where.push("list_contains(commodity_codes, ?)"); args.push(f.commodity); }
  // Sites a national source lists outside every catalogued country are shown only on request.
  if (f.country === "_outside") where.push("country IS NULL");
  else if (f.country) { where.push("country = ?"); args.push(f.country); }
  else where.push("country IS NOT NULL");
  if (f.admin1) { where.push("admin1 = ?"); args.push(f.admin1); }
  const w = where.length ? "WHERE " + where.join(" AND ") : "";
  $("count").textContent = "Loading…";
  const all = await query(conn, `SELECT ama_id, name, status, array_to_string(commodity_codes, ', ') AS commodities, coalesce(admin1, country) AS region, lon, lat FROM sites ${w} ORDER BY name`, ...args);
  if (key !== lastKey) return;
  $("count").textContent = `${n(all.length)} sites shown`;
  $("count").dataset.count = all.length;
  $("msg").hidden = all.length > 0; $("msg").textContent = "No sites match these filters.";
  $("results").hidden = all.length === 0;
  $("rows").innerHTML = all.slice(0, 200).map((r) => `<tr data-id="${esc(r.ama_id)}"><td><a href="#/site/${esc(r.ama_id)}">${esc(r.name || "(unnamed)")}</a></td><td>${mark(r.status)}</td><td>${esc(r.commodities)}</td><td>${esc(r.region)}</td></tr>`).join("");
  $("limit").hidden = all.length <= 200; $("limit").textContent = `First 200 of ${n(all.length)} shown in the list; the map shows all.`;
  await mapReady;
  map.getSource("sites").setData({ type: "FeatureCollection", features: all.map((r) => ({ type: "Feature", geometry: { type: "Point", coordinates: [r.lon, r.lat] }, properties: { ama_id: r.ama_id, status: r.status } })) });
  if (all.length && (f.country || f.admin1 || !fitted)) { fitted = true; fit(all); }
}
function fit(all) {   // 2nd to 98th percentile, so a few stray points do not zoom the map out to the world
  const q = (k, p) => { const v = all.map((r) => r[k]).sort((a, b) => a - b); return v[Math.floor((v.length - 1) * p)]; };
  map.fitBounds([[q("lon", 0.02), q("lat", 0.02)], [q("lon", 0.98), q("lat", 0.98)]], { padding: 30, animate: false });   // no country is assumed
}

// ---- router
const NAV = { "": "atlas", sources: "sources", data: "data", about: "about" };
async function route() {
  const { parts, params } = parseHash();
  const head = parts[0] || "";
  const current = head === "site" ? "atlas" : NAV[head];
  document.querySelectorAll("nav a[data-nav]").forEach((a) => a.dataset.nav === current ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  const atlas = head === "";
  $("atlas").hidden = !atlas; $("page").hidden = atlas;
  if (atlas) { map.resize(); await showAtlas(params); document.title = "Abandoned Mines Atlas"; return; }
  const page = $("page"); page.innerHTML = `<div class="wrap"><p class="msg">Loading…</p></div>`; window.scrollTo(0, 0);
  try {
    let html, title;
    if (head === "site" && parts[1]) { html = await sitePage(conn, decodeURIComponent(parts[1]), sources); title = "Site"; }
    else if (head === "sources") { html = sourcesPage(sources); title = "Licences and sources"; }
    else if (head === "data") { html = await dataPage(index, sources); title = "Data"; }
    else if (head === "about") { html = aboutPage(sources); title = "About"; }
    else { html = `<h1>Not found</h1><p><a href="#/">Back to the atlas</a></p>`; title = "Not found"; }
    page.innerHTML = `<div class="wrap">${html}</div>`; document.title = `${title} · Abandoned Mines Atlas`;
  } catch (err) { console.error(err); page.innerHTML = `<div class="wrap"><h1>Error</h1><p class="msg">${esc(err)}</p></div>`; }
  page.dataset.ready = "1";
}

async function init() {
  try {
        const t0 = performance.now();
    initMap();
    [index, sources] = await Promise.all([getJson("index.json"), getJson("sources.json")]);
    // Open over the catalogued countries straight away; the extent comes from the data index.
    if (index.extent) { const [x0, y0, x1, y1] = index.extent; map.fitBounds([[x0, y0], [x1, y1]], { padding: 30, animate: false }); fitted = true; }
    await addLayers();
    // First paint: a compact points file, so the map is drawn before the query engine loads.
    if (index.points && !location.hash.replace(/^#\/?/, "")) {
      const p = await getJson(index.points.legacy.path);
      map.getSource("sites").setData({ type: "FeatureCollection", features: p.id.map((id, i) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon[i], p.lat[i]] }, properties: { ama_id: "AMA-" + id, status: p.status[p.s[i]] } })) });
      $("count").textContent = `${n(p.n)} sites shown`;
      document.body.dataset.firstPointsMs = Math.round(performance.now() - t0);
    }
    conn = await openDb(index);
    for (const [id, col, from] of [["status", "status", "sites"], ["commodity", "c", "(SELECT unnest(commodity_codes) AS c FROM sites)"], ["country", "country", "sites"], ["admin1", "admin1", "sites"]]) {
      const opts = await query(conn, `SELECT ${col}, count(*) AS n FROM ${from} GROUP BY 1 ORDER BY n DESC, 1`);
      $(id).insertAdjacentHTML("beforeend", opts.filter((o) => o[col] != null).map((o) => `<option value="${esc(o[col])}">${esc(o[col])} (${n(o.n)})</option>`).join(""));
    }
        $("country").insertAdjacentHTML("beforeend", `<option value="_outside">Outside catalogued countries</option>`);
    let t; for (const id of FILTERS) $(id).addEventListener("input", () => { clearTimeout(t); t = setTimeout(setFilterHash, 200); });
    window.addEventListener("hashchange", route);
    await route();
    document.body.dataset.ready = "1";
  } catch (err) { console.error(err); $("count").textContent = "Could not load data"; $("msg").hidden = false; $("msg").textContent = String(err); }
}
init();
