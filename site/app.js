// The explorer (docs/SPEC-UX.md; DECISIONS D38, D50, D51). Order of work on load:
//   1. index.json and sources.json; the map opens over the catalogued extent
//   2. the compact points file is drawn (first paint), while
//   3. the facet engine (a worker) reads explore/all.json: facets, counts, results, URL state
//   4. DuckDB-WASM loads in the background, for the drawer's source rows and the full pages
import { openDb, getJson, query, siteDetail, DATA } from "./db.js";
import { $, esc, n, mark, debounce, km, store, reducedMotion, setStatusVocab, groupLabel } from "./ui.js";
import { sitePage, sourcesPage, dataPage, aboutPage, outsidePage } from "./pages.js";
import * as M from "./map.js";
import { startEngine, runQuery } from "./engine.js";
import { defaults, parse, serialize, filterKey, isDefaultFilter, SORTS } from "./state.js";
import { buildRail, renderChips, clearFacet, fmtLL } from "./facets.js";
import { VirtualList } from "./results.js";
import { Drawer } from "./drawer.js";
import { renderCrumbs, wireJump, renderRadius, stateCards, updateStateCards, closeMenus } from "./area.js";
import { Loader, induction } from "./stope.js";
import { initPanels, setCounts as setBandCounts, peek } from "./panels.js";
import { matchOf, hl, hit } from "./match.js";
import { loadLabels, labelProps } from "./labels.js";
import { lexicon } from "./smart.js";

// The reader's theme, kept on this device, before anything is drawn by this module (light otherwise: R2.1).
if (store.get("ama.theme") === "dark") document.documentElement.dataset.theme = "dark";
const ENTRY_ZOOM = 4.6;   // below this the map shows the entry view: every site as a dot, a card per state
let index, sources, conn = null, dbPromise = null;
let X = null, meta = null, features = null, idIndex = null, totals = null;
let allCounts = null, lex = null;
let S = defaults(), R = null, lastMaskKey = "", loader, vlist, drawer, updateRail, cards = [], active = -1;
let resizing = false, viewChanged = () => {};
// the search box jumps, it does not filter: what is typed is marked in the names on screen, and a
// site opened from it shows the searched text in its drawer (match.js `look`)
let jump = null;
const look = () => { const t = ($("q").value || "").trim(); return { typed: t.length >= 2 ? t : "", jump }; };   // while a panel edge is dragged, view changes wait for the drop
const ready = { map: null, engine: null };
const phone = matchMedia("(max-width: 760px)");

// ---- helpers over the facet file's columns
const idOf = (i) => "AMA-" + X.ids[i];
const statusOf = (i) => ({ code: meta.status.values[X.status[i]], label: meta.status.labels[X.status[i]] });
const commodities = (i) => { const out = []; for (let k = X.coff[i]; k < X.coff[i + 1]; k++) out.push(meta.commodity.values[X.cval[k]]); return out; };
const findId = (id) => { if (!idIndex) { idIndex = new Map(); X.ids.forEach((v, i) => idIndex.set(v, i)); } const i = idIndex.get(String(id).replace(/^AMA-/, "")); return i ?? -1; };
const inFilter = (i) => !R || !!R.mask[i];
const padding = () => (phone.matches ? { top: 60, bottom: 90, left: 24, right: 24 } : 48);
const engineFilter = (s) => ({ legacy: s.legacy, status: s.status, admin1: s.admin1, cInc: s.cInc, cExc: s.cExc, year: s.year, prod: s.prod, wtype: s.wtype, depth: s.depth, kind: s.kind, q: s.q, radius: s.radius });

// Bounds of a set of rows, 2nd to 98th percentile so a few stray points do not zoom out to the world.
function boundsOf(rows) {
  if (!rows.length) return null;
  const q = (arr, p) => arr[Math.floor((arr.length - 1) * p)];
  const xs = rows.map((i) => X.lon[i]).sort((a, b) => a - b), ys = rows.map((i) => X.lat[i]).sort((a, b) => a - b);
  const lo = rows.length > 50 ? 0.02 : 0, hi = rows.length > 50 ? 0.98 : 1;
  return [[q(xs, lo), q(ys, lo)], [q(xs, hi), q(ys, hi)]];
}
const matchedRows = (pred = () => true) => { const out = []; for (let i = 0; i < R.mask.length; i++) if (R.mask[i] && pred(i)) out.push(i); return out; };
function fitTo(rows) { const b = boundsOf(rows); if (b) M.fit(b, { animate: true, padding: padding() }); }

// ---- URL
function writeUrl(push) {
  const url = serialize(S);
  if (url === location.hash || (url === "#/" && !location.hash)) return;
  history[push ? "pushState" : "replaceState"](null, "", url);
  routed = location.href;
}
let routed = "";   // the URL the screen shows; back, forward and edits that change it are routed
// Change the state: mutate a copy, record it in the URL (a history entry), and refresh.
function act(mut, opts = {}) {
  const s = structuredClone(S);
  mut(s);
  if (!s.radius && s.sort === "distance") s.sort = "name";
  return commit(s, opts);
}
function commit(s, { push = true, fitRadius = false } = {}) {
  S = s;
  writeUrl(push);
  if (fitRadius && S.radius) M.fit(M.radiusBounds(S.radius), { animate: true, padding: padding() });
  M.setRadius(S.radius);
  renderRadius($("radius-panel"), S, act, moveRadius);
  $("sort").value = S.sort;
  $("sort").querySelector('[value="distance"]').disabled = !S.radius;
  return refresh();
}

// ---- engine round trip and render
async function refresh() {
  if (!X || !updateRail) return;
  const t0 = performance.now();
  const v = M.getView();
  const r = await runQuery(engineFilter(S), v.bbox, S.sort);
  if (!r) return;
  R = r;
  render();
  // facetMs: from the filter change to updated counts, chips and results on screen. The map
  // redraw that follows (handing the points to the map's own worker) is measured as mapMs.
  document.body.dataset.facetMs = Math.round(performance.now() - t0);
  document.body.dataset.facetComputeMs = r.ms.total;
  redrawMap(r);
}

function render() {
  const c = R.counts;
  $("count").textContent = `${n(R.total)} ${R.total === 1 ? "site matches" : "sites match"}`;
  $("count").title = "Sites matching the filters, wherever they are";
  $("count").dataset.count = R.total;
  const listed = !M.hasMap();
  $("inview").innerHTML = !R.total ? "No results" : `<b>${n(R.inView)}</b><span class="iv-l"> ${listed ? "listed" : "in map view"}</span>`;
  $("inview").title = listed ? `${n(R.total)} matching sites; there is no map, so every one is listed` : `${n(R.inView)} of ${n(R.total)} matching sites are inside the map view`;
  tableColumns();
  paintThead();
  $("sb-results").textContent = n(R.inView);
  const nf = S.status.length + S.admin1.length + S.cInc.length + S.cExc.length + (S.year ? 1 : 0) + S.prod.length + S.wtype.length + S.depth.length + S.kind.length + (S.q ? 1 : 0) + (S.radius ? 1 : 0) + (S.legacy ? 0 : 1);
  $("sb-filters").textContent = nf ? String(nf) : "";
  setBandCounts(nf, n(R.inView));
  updateRail(S, c);
  const fk = filterKey(S), ck = fk + Array.from(c.admin1).join();
  if (fk !== render.chips) { render.chips = fk; renderChips($("chips"), S, meta, act, { clearable: !isDefaultFilter(S), rail: updateRail }); }
  if (ck !== render.crumbs) { render.crumbs = ck; renderCrumbs($("crumbs"), S, { meta, counts: c, outside: index.outside, onCountry: () => { act((s) => { s.admin1 = []; }); M.fit([[index.extent[0], index.extent[1]], [index.extent[2], index.extent[3]]], { animate: true, padding: padding() }); }, onState: pickState }); }
  updateStateCards(cards, c, S);
  renderLegend(c);
  requestAnimationFrame(layoutCards);   // reads layout, so it runs after the update is on screen
  // results follow the filters and the view
  vlist.set(R.results, S.sel ? findId(S.sel) : -1, active);
  renderEmpty();
  if (drawer.i >= 0) { drawer.position(); drawer.paintNearby(); drawer.repaintMatch(); }
}

// Region cards in the entry view: a region with no matching site is not labelled (unless it is
// chosen), and where two labels would overlap the one with more sites stays.
function layoutCards() {
  if (!cards.length || !R || !cards[0].el.isConnected) return;   // cards are on the map only in the entry view
  const placed = [], pad = 4;
  for (const c of [...cards].sort((a, b) => R.counts.admin1[b.a] - R.counts.admin1[a.a])) {
    const chosen = S.admin1.includes(c.code);
    c.el.classList.toggle("hide", R.counts.admin1[c.a] === 0 && !chosen);
    if (c.el.classList.contains("hide")) continue;
    const r = c.el.getBoundingClientRect();
    if (!r.width) continue;
    const hit = placed.some((p) => r.left < p.right + pad && r.right > p.left - pad && r.top < p.bottom + pad && r.bottom > p.top - pad);
    if (hit && !chosen) { c.el.classList.add("hide"); continue; }
    placed.push(r);
  }
}

// Map points follow the filters (not the view), redrawn after the facets are on screen.
function redrawMap(r) {
  const key = filterKey(S);
  if (key === lastMaskKey) return;
  lastMaskKey = key;
  requestAnimationFrame(() => {
    if (R !== r) { lastMaskKey = ""; return; }
    const t0 = performance.now(), fs = [];
    for (let i = 0; i < r.mask.length; i++) if (r.mask[i]) fs.push(features[i]);
    M.setPoints({ type: "FeatureCollection", features: fs });
    document.body.dataset.mapMs = Math.round(performance.now() - t0);
  });
}

// The legend doubles as a filter (SPEC-UX section 5): each legacy status with its live count is a
// toggle, and "Other" lifts Legacy only. A status that is filtered out is shown struck through.
function renderLegend(c) {
  const el = $("legend"), st = meta.status;
  const key = `${Array.from(c.status).join()}|${S.status.join()}|${S.legacy}|${c.legacyPass}|${c.legacyIn}`;
  if (key === renderLegend.key) return;
  renderLegend.key = key;
  const some = S.status.length > 0;
  let other = 0;
  st.values.forEach((v, i) => { if (!st.legacy[i]) other += c.status[i]; });
  if (S.legacy) other = some ? null : c.legacyPass - c.legacyIn;   // behind two filters the count is not known
  const otherOn = !S.legacy && (!some || S.status.some((v) => !st.legacy[st.values.indexOf(v)]));
  el.innerHTML = st.values.map((v, i) => (st.legacy[i] ? `<button type="button" class="lg${some && !S.status.includes(v) ? " out" : ""}" data-st="${esc(v)}" aria-pressed="${S.status.includes(v)}" title="${esc(st.labels[i])}: ${n(c.status[i])} sites. Click to show only these, click again to lift"><span class="mark ${esc(v)}">${esc(st.labels[i])}</span><span class="lg-n">${n(c.status[i])}</span></button>` : "")).join("")
    + `<button type="button" class="lg${otherOn ? "" : " out"}" data-st="" aria-pressed="${!S.legacy}" title="${S.legacy ? "Sites with any other status are hidden. Click to show every status" : `Every status is shown. Click for ${esc(groupLabel().toLowerCase())} sites only`}"><span class="mark">Other</span><span class="lg-n">${other == null ? "" : n(other)}</span></button>`;
}

const GROUP = { get legacy() { return groupLabel(); }, status: "Status", admin1: "Region", commodity: "Commodity", kind: "Type", year: "Discovery year", production: "Production", wtype: "Working type", depth: "Depth", q: "Name contains", radius: "Radius" };
function renderEmpty() {
  const el = $("empty");
  if (R.total && R.inView) { el.hidden = true; $("results").hidden = false; return; }
  $("results").hidden = true; el.hidden = false;
  if (!R.total) {
    const active = Object.keys(GROUP).filter((g) => (g === "legacy" ? S.legacy : g === "commodity" ? S.cInc.length + S.cExc.length : g === "year" ? S.year : g === "production" ? S.prod.length : g === "wtype" ? S.wtype.length : g === "kind" ? S.kind.length : g === "q" ? S.q : g === "radius" ? S.radius : S[g].length));
    const opts = active.map((g) => ({ g, k: R.gain[g] })).sort((a, b) => b.k - a.k);
    el.innerHTML = `<div class="empty"><pre class="miner sm" aria-hidden="true">  ?  \n (o.o)\n /|_|\\</pre><h3>Nothing matches all of these</h3>
      <p class="hint">Each filter below is the only one standing in the way of the sites beside it. Remove one:</p>
      <ul class="gains">${opts.map((o) => `<li><button type="button" class="gain" data-g="${o.g}"${o.k ? "" : " disabled"}><span>Remove <b>${GROUP[o.g]}</b></span><span class="mono">${o.k ? `→ ${n(o.k)} ${o.k === 1 ? "site" : "sites"}` : "not enough alone"}</span></button></li>`).join("")}</ul>
      <button type="button" class="btn-s" data-g="all">Clear all filters</button></div>`;
  } else {
    el.innerHTML = `<div class="empty"><h3>None in this view</h3><p class="hint">${n(R.total)} ${R.total === 1 ? "site matches" : "sites match"} the filters, outside the map view.</p><button type="button" class="btn-s" data-g="fit">Show all ${n(R.total)} on the map</button></div>`;
  }
  el.onclick = (e) => {
    const g = e.target.closest("[data-g]")?.dataset.g;
    if (!g) return;
    if (g === "fit") return fitTo(matchedRows());
    if (g === "all") return act((s) => Object.assign(s, { ...defaults(), sort: "name", sel: s.sel, view: s.view }));
    act((s) => { if (g === "legacy") s.legacy = false; else if (g === "q") s.q = ""; else if (g === "radius") s.radius = null; else clearFacet(s, g === "production" ? "production" : g); });
  };
}

// Table columns earn their place: the region column shows status instead when every row is in
// one region, and the year column goes when no row has a year (unless a radius gives distance).
// The panel's width decides the rest in CSS (body[data-sw], set by an observer in wireStatic):
// a narrow panel drops commodities, a wide one shows status beside region.
function tableColumns() {
  let a1 = -1, many = false, years = false;
  for (const i of R.results) { if (a1 < 0) a1 = X.admin1[i]; else if (X.admin1[i] !== a1) many = true; if (X.year[i]) years = true; if (many && years) break; }
  document.body.dataset.tcol = many ? "region" : "status";
  document.body.dataset.tlast = S.radius || years ? "1" : "0";
}
function paintThead() {
  const last = $("thead").querySelector(".num");
  last.dataset.sort = S.radius ? "distance" : S.sort === "year" ? "yeardesc" : "year";
  last.textContent = S.radius ? "Dist." : "Year";
  for (const b of $("thead").querySelectorAll("button")) {
    const on = ["name", "state", "status", "commodities"].includes(b.dataset.sort) ? S.sort === b.dataset.sort : S.radius ? S.sort === "distance" : S.sort === "year" || S.sort === "yeardesc";
    b.setAttribute("aria-sort", on ? (S.sort === "yeardesc" ? "descending" : "ascending") : "none");
  }
}
function rowHtml(i, sel, act) {
  const st = statusOf(i), m = matchOf(i, S, X, meta, R && R.dist, look());
  // matched commodities first, so the mark is in sight even where the list is cut short
  let cs = commodities(i);
  if (m && m.comm.size) cs = [...cs.filter((v) => m.comm.has(v.code)), ...cs.filter((v) => !m.comm.has(v.code))];
  const cn = (v) => (v.name || v.code), cm = (v, t) => (m && m.comm.has(v.code) ? `<span class="hit">${esc(t)}</span>` : esc(t));
  const right = S.radius && R && R.dist ? km(R.dist[i]) : X.year[i] || "";
  const rightHit = m && (m.dist || (m.year && !S.radius)) ? " hit" : "";
  const a1 = meta.admin1.values[X.admin1[i]], name = X.name[i] || "(unnamed)";
  const nm = X.name[i] ? hl(name, m && m.name) : esc(name);
  if (document.body.dataset.density === "table")
    return `<div class="row t${sel ? " sel" : ""}${act ? " act" : ""}" role="option" aria-selected="${sel}" id="row-${i}" data-i="${i}" data-id="${idOf(i)}">
      <span class="t-n"><i class="dot ${st.code}" title="${esc(st.label)}"></i><span>${nm}</span></span>
      <span class="t-c" title="${esc(cs.map(cn).join(", "))}">${cs.map((v) => cm(v, v.name ? v.code.length <= 2 ? v.code[0] + v.code.slice(1).toLowerCase() : v.name : v.code)).join(" ")}</span>
      <span class="t-s${hit(m && m.status)}">${esc(st.label)}</span><span class="t-r mono mute" title="${esc(meta.admin1.names[X.admin1[i]] || "")}"><span class="${hit(m && m.region)}">${esc(a1 ? a1.split("-").pop() : "")}</span></span><span class="num"><span class="${rightHit}">${right}</span></span></div>`;
  return `<div class="row${sel ? " sel" : ""}${act ? " act" : ""}" role="option" aria-selected="${sel}" id="row-${i}" data-i="${i}" data-id="${idOf(i)}">
    <div class="row-1"><span class="row-n">${nm}</span><span class="row-r mono${rightHit}">${right}</span></div>
    <div class="row-2">${m && m.status ? mark(st.code, st.label).replace('class="mark ', 'class="mark hit ') : mark(st.code, st.label)}<span class="row-c">${cs.slice(0, 3).map((v) => cm(v, cn(v))).join(", ")}${cs.length > 3 ? ` +${cs.length - 3}` : ""}</span><span class="row-s mono${hit(m && m.region)}">${esc(a1 ? a1.split("-")[1] : "")}</span></div></div>`;
}

// ---- selection and the drawer
// The sites opened lately on this device, newest first, for the empty search box.
const RECENT = "ama.recent";
const recentIds = () => { try { const a = JSON.parse(store.get(RECENT) || "[]"); return Array.isArray(a) ? a.filter((x) => typeof x === "string") : []; } catch { return []; } };
function remember(id) { store.set(RECENT, JSON.stringify([id, ...recentIds().filter((x) => x !== id)].slice(0, 5))); }
// A short message over the map; with ms = 0 it stays until the next one.
function toast(msg, ms = 4000) {
  const el = $("toast");
  clearTimeout(toast.t);
  el.textContent = msg; el.hidden = !msg;
  if (msg && ms) toast.t = setTimeout(() => { el.hidden = true; }, ms);
}
// The reader's position, only when they ask for it (SPEC-UX section 3); null when it is not given.
const locate = () => new Promise((resolve) => {
  if (!navigator.geolocation) { toast("This browser cannot share a location. Use Radius to click a centre instead."); return resolve(null); }
  toast("Asking the browser for your location…", 0);
  navigator.geolocation.getCurrentPosition(
    (p) => { toast(""); resolve({ lat: p.coords.latitude, lon: p.coords.longitude }); },
    () => { toast("Location was not shared. Use Radius to click a centre instead."); resolve(null); },
    { maximumAge: 600000, timeout: 15000 });
});
function select(i, { pan = false, fly = false, push = true } = {}) {
  if (i < 0) return;
  closeHover();
  S = { ...S, sel: idOf(i) };
  writeUrl(push);
  peek(true);
  remember(X.ids[i]);
  drawer.open(i);
  document.body.dataset.drawer = "open";
  M.setSelection({ lon: X.lon[i], lat: X.lat[i] });
  active = i;
  vlist.mark(i, i);
  const k = vlist.indexOf(i);
  if (k >= 0) vlist.reveal(k);
  const v = M.getView(), [w, s, e, nn] = v.bbox, lon = X.lon[i], lat = X.lat[i];
  const out = lon < w || lon > e || lat < s || lat > nn;
  if (fly) M.setView({ center: [lon, lat], zoom: Math.max(v.zoom, 12) }, true);
  else if (pan && out) M.setView({ center: [lon, lat], zoom: v.zoom < 8 ? 11 : v.zoom }, true);
}
function closeDrawer({ push = true } = {}) {
  if (drawer.i < 0 && !S.sel) return;
  const i = drawer.i;
  drawer.close();
  delete document.body.dataset.drawer;
  peek(false);
  M.setSelection(null);
  S = { ...S, sel: null };
  writeUrl(push);
  vlist.mark(-1, active);
  const row = i >= 0 && document.getElementById(`row-${i}`);
  if (row) row.focus?.();
}
function step(d) {
  const items = vlist.items;
  if (!items.length) return;
  const cur = drawer.i >= 0 ? drawer.i : active;
  let k = vlist.indexOf(cur);
  k = k < 0 ? (d > 0 ? 0 : items.length - 1) : Math.max(0, Math.min(items.length - 1, k + d));
  const i = items[k];
  if (drawer.i >= 0) select(i, { push: false });
  else { active = i; vlist.mark(-1, i); vlist.reveal(k); M.setHover({ lon: X.lon[i], lat: X.lat[i] }); }
}

// ---- area actions
function pickState(code) {
  act((s) => { s.admin1 = code ? [code] : []; });
  const a = code ? meta.admin1.values.indexOf(code === "_none" ? null : code) : -1;
  setTimeout(() => fitTo(matchedRows((i) => a < 0 || X.admin1[i] === a)), 0);
}
async function moveRadius() {
  $("pick-hint").hidden = false;
  if (phone.matches) document.body.dataset.sheet = "";
  try {
    const p = await M.pickPoint();
    // drawn: keep the view the radius was drawn in; clicked: the centre only, then fit
    act((s) => { s.radius = { lat: p.lat, lon: p.lon, km: p.km ? Math.min(1000, Math.max(0.05, p.km)) : s.radius ? s.radius.km : 20 }; s.sort = "distance"; }, { fitRadius: !p.km });
  } catch { /* cancelled */ } finally { $("pick-hint").hidden = true; }
}

// ---- hover card (map points and clusters)
function closeHover() { $("hovercard").hidden = true; }
function placeCard(x, y) {
  const card = $("hovercard"), wrap = card.parentElement.getBoundingClientRect(), r = card.getBoundingClientRect();
  const gap = 14;
  let left = x + gap, top = y + gap;
  if (left + r.width > wrap.width - 8) left = x - r.width - gap;
  if (top + r.height > wrap.height - 8) top = y - r.height - gap;
  left = Math.min(Math.max(8, left), wrap.width - r.width - 8);
  top = Math.min(Math.max(8, top), wrap.height - r.height - 8);
  card.style.transform = `translate(${left}px, ${top}px)`;
}
function hoverSite(h) {
  if (!h || !X) { closeHover(); M.setHover(active >= 0 && drawer.i < 0 ? { lon: X.lon[active], lat: X.lat[active] } : null); return; }
  const i = h.i >= 0 ? h.i : findId(h.id);
  if (i < 0) return;
  const st = statusOf(i), cs = commodities(i);
  const card = $("hovercard");
  card.innerHTML = `<div class="hc-n">${esc(X.name[i] || "(unnamed)")}</div>
    <div class="hc-m">${mark(st.code, st.label)}<span class="mute">${esc(meta.admin1.names[X.admin1[i]] || "")}${X.year[i] ? ` · ${X.year[i]}` : ""}</span></div>
    ${cs.length ? `<div class="hc-c">${esc(cs.slice(0, 4).map((v) => v.name || v.code).join(", "))}${cs.length > 4 ? ` +${cs.length - 4}` : ""}</div>` : ""}
    <div class="hc-f mono">Click to open</div>`;
  card.hidden = false;
  placeCard(h.point.x, h.point.y);
}
function hoverCluster(c, el) {
  if (!c) return closeHover();
  const other = c.n - c.abandoned - c.closed - c.rehabilitated;
  const card = $("hovercard");
  card.innerHTML = `<div class="hc-n">${n(c.n)} sites</div><ul class="hc-l">
    ${[["ABANDONED", "Abandoned", c.abandoned], ["CLOSED", "Closed", c.closed], ["REHABILITATED", "Rehabilitated", c.rehabilitated], ["OTHER", "Other statuses", other]].filter((x) => x[2]).map(([k, l, v]) => `<li>${mark(k, l)}<span class="mono">${n(v)}</span></li>`).join("")}</ul>
    <div class="hc-f mono">Click to zoom in</div>`;
  card.hidden = false;
  const wrap = card.parentElement.getBoundingClientRect(), r = el.getBoundingClientRect();
  placeCard(r.left - wrap.left + r.width / 2, r.top - wrap.top + r.height / 2);
}

// ---- routing: #/ is the atlas; #/site/<id>, #/sources, #/data, #/about, #/outside are pages
const parseHash = () => {
  const [path, qs = ""] = location.hash.replace(/^#/, "").split("?");
  return { parts: path.split("/").filter(Boolean), params: new URLSearchParams(qs) };
};
const NAV = { "": "atlas", sources: "sources", data: "data", about: "about", outside: "atlas" };
const db = () => (dbPromise ||= startDb());
async function route() {
  const { parts, params } = parseHash();
  const head = parts[0] || "";
  const current = head === "site" ? "atlas" : NAV[head];
  document.querySelectorAll("nav a[data-nav]").forEach((a) => (a.dataset.nav === current ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const atlas = head === "";
  document.body.dataset.route = atlas ? "atlas" : "page";
  $("atlas").hidden = !atlas; $("page").hidden = atlas;
  if (atlas) {
    document.title = "Abandoned Mines Atlas";
    M.resize();
    if (X) applyUrl(parse(params));
    return;
  }
  closeHover();
  const page = $("page"); delete page.dataset.ready;
  page.innerHTML = `<div class="wrap"><p class="msg">Loading…</p></div>`; window.scrollTo(0, 0);
  try {
    let html, title;
    if (head === "site" && parts[1]) { html = await sitePage(await db(), decodeURIComponent(parts[1]), sources); title = "Site"; }
    else if (head === "sources") { html = sourcesPage(sources); title = "Licences and sources"; }
    else if (head === "data") { html = await dataPage(index, sources); title = "Data"; }
    else if (head === "about") { html = aboutPage(sources); title = "About"; }
    else if (head === "outside") { html = await outsidePage(await db()); title = "Outside catalogued countries"; }
    else { html = `<h1>Not found</h1><p><a href="#/">Back to the atlas</a></p>`; title = "Not found"; }
    page.innerHTML = `<div class="wrap">${html}</div>`; document.title = `${title} · Abandoned Mines Atlas`;
  } catch (err) { console.error(err); page.innerHTML = `<div class="wrap"><h1>Error</h1><p class="msg">${esc(err)}</p></div>`; }
  page.dataset.ready = "1";
}

// Back, forward, a pasted link or a reload: make the screen match the URL.
function applyUrl(s) {
  const filtersChanged = filterKey(s) !== filterKey(S) || s.sort !== S.sort;
  const selChanged = s.sel !== S.sel;
  const prevView = S.view;
  S = s;
  if (s.view && (!prevView || Math.abs(prevView.zoom - s.view.zoom) > 0.01 || Math.abs(prevView.center[0] - s.view.center[0]) > 1e-4 || Math.abs(prevView.center[1] - s.view.center[1]) > 1e-4)) M.setView(s.view);
  M.setRadius(S.radius);
  renderRadius($("radius-panel"), S, act, moveRadius);
  $("sort").value = S.sort;
  $("sort").querySelector('[value="distance"]').disabled = !S.radius;
  if (selChanged) {
    const i = s.sel ? findId(s.sel) : -1;
    if (i >= 0) select(i, { push: false, pan: !s.view }); else { drawer.close(); delete document.body.dataset.drawer; peek(false); M.setSelection(null); }
  }
  if (filtersChanged || !R) refresh();
}

// ---- start-up
async function startDb() {
  try {
    const c = await openDb(index);
    const [{ k }] = await query(c, "SELECT count(*)::INTEGER AS k FROM sites");
    conn = c;
    loader.done("engine", `DuckDB-WASM · ${n(k)} rows`);
    $("dbstate").textContent = `Query engine ready · ${n(k)} rows`;
    document.body.dataset.dbReady = "1";
    document.body.dataset.dbReadyMs = Math.round(performance.now());
    return c;
  } catch (err) {
    loader.done("engine", "could not start", true);
    $("dbstate").textContent = "Query engine could not start; source rows are unavailable.";
    throw err;
  }
}

async function init() {
  const t0 = performance.now();
  loader = new Loader($("loader"));
  loader.step("index", "index"); loader.step("points", "points"); loader.step("facets", "facets"); loader.step("engine", "query engine");
  wireStatic();
  if (!document.querySelector("dialog[open]")) induction($("induction"));
  try {
    let ex;
    [index, sources, ex] = await Promise.all([getJson("index.json"), getJson("sources.json"), getJson("explore/index.json").catch(() => null)]);
    index.outside = index.sites.filter((e) => !e.country).reduce((a, e) => a + e.rows, 0);
    setStatusVocab(ex && ex.status);
    const catalogued = index.points?.all?.n ?? 0;
    loader.done("index", `${index.sites.length} files · ${n(catalogued)} sites`);
    const { parts, params } = parseHash();
    const atlasFirst = !parts[0];
    const initial = atlasFirst ? parse(params) : defaults();
    S = { ...initial, sel: null };
    if (!atlasFirst) document.body.dataset.route = "page";
    ready.map = M.createMap("map", { extent: index.extent, entryZoom: ENTRY_ZOOM });
    ready.engine = ex ? startEngine(`${DATA}gold/${ex.all.path}`) : Promise.reject(new Error("no explore/index.json: run python -m ama.explore"));
    ready.engine.catch(() => {});
    if (!atlasFirst) route();
    // The map is optional and nothing waits for it: facets, results, search and the drawer start
    // from the facet engine alone. If the map cannot start (no WebGL, library or style refused), a
    // note stands where it would be; if it starts after the facets, it is brought up to date then.
    ready.mapStep = ready.map.then(async () => {
      wireMap();
      if (X) return syncMap();
      if (S.view) M.setView(S.view);
      // First paint: the compact points file, so the map is drawn before anything heavy.
      if (index.points && isDefaultFilter(S)) {
        try {
          const p = await getJson(index.points.legacy.path);
          if (!X) {
            M.setPoints({ type: "FeatureCollection", features: p.id.map((id, i) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon[i], p.lat[i]] }, properties: { ama_id: "AMA-" + id, i: -1, s: p.status[p.s[i]] } })) });
            $("count").textContent = `${n(p.n)} sites`; $("count").dataset.count = p.n;
          }
          document.body.dataset.firstPointsMs = Math.round(performance.now() - t0);
          loader.done("points", `${n(p.n)} ${groupLabel().toLowerCase()} sites drawn`);
        } catch (err) { console.warn("points:", err && err.message); loader.done("points", "could not load; drawn with the facets", true); }
      } else loader.done("points", "skipped: the URL asks for a filtered view");
    }, (err) => { mapOff(err); loader.done("points", "skipped: no map"); });
    const L = await ready.engine;
    X = { ...L.cols, name: L.name, ids: L.ids }; meta = L.meta;
    features = X.ids.map((id, i) => ({ type: "Feature", geometry: { type: "Point", coordinates: [X.lon[i], X.lat[i]] }, properties: { ama_id: "AMA-" + id, i, s: meta.status.values[X.status[i]] } }));
    // site labels at site zoom: their file is fetched only when the reader first zooms that far (map.js)
    if (ex && ex.labels) M.setSiteLabels(() => loadLabels(`${DATA}gold/${ex.labels.path}`).then((L) => (row, imageId) => labelProps(L, row, X.name[row], X.kind[row], imageId)));
    const all = await runQuery({ legacy: false }, null, "name", { latest: false });
    // how many sites have each optional field: "known for N of M", counted from the data only
    // (owner: nothing source- or region-specific in facets; where a value comes from is shown
    // only in the drawer's provenance and on the Sources page)
    const pNone = meta.production.values.indexOf(null), wtNone = meta.working_type.values.indexOf(null);
    totals = { total: all.total, commodity: all.counts.commodity, yearKnown: all.counts.hist.reduce((a, b) => a + b, 0),
      prodKnown: all.total - (pNone >= 0 ? all.counts.production[pNone] : 0), wtKnown: all.total - (wtNone >= 0 ? all.counts.wtype[wtNone] : 0),
      depthKnown: all.total - all.counts.depth[meta.depth.values.indexOf(null)] };
    allCounts = all.counts;
    updateRail = buildRail($("facets"), meta, totals, act);
    cards = stateCards(meta, X, pickState);
    if (M.hasMap()) M.setEntryCards(cards);
    loader.done("facets", `${n(meta.n)} sites · ${n(meta.commodity.values.length)} commodity values · ${L.ms.total} ms`);
    $("loader").classList.add("done");
    setTimeout(() => { $("loader").hidden = true; }, reducedMotion() ? 0 : 500);
    document.body.dataset.engineReady = "1";
    document.body.dataset.facetsReadyMs = Math.round(performance.now() - t0);
    if (atlasFirst) {
      applyUrl(initial);
      // a link with filters but no map view opens on what it asks for
      if (!initial.view && !initial.sel) {
        if (initial.radius) M.fit(M.radiusBounds(initial.radius), { padding: padding() });
        else if (!isDefaultFilter(initial)) { await new Promise((r) => { const t = setInterval(() => { if (R) { clearInterval(t); r(); } }, 20); }); fitTo(matchedRows()); }
      }
    }
    // the query engine waits until the explorer is usable, unless a page already asked for it
    db().catch((err) => console.warn("query engine:", err && err.message));
    routed = location.href;
    const onNav = () => { if (location.href === routed) return; routed = location.href; route(); };
    window.addEventListener("hashchange", onNav);
    window.addEventListener("popstate", onNav);
    if (atlasFirst) { await new Promise((r) => { const t = setInterval(() => { if (R) { clearInterval(t); r(); } }, 20); }); document.body.dataset.ready = "1"; }
    else { const wait = () => ($("page").dataset.ready ? (document.body.dataset.ready = "1") : setTimeout(wait, 50)); wait(); }
  } catch (err) {
    console.error(err);
    $("count").textContent = "Could not load data";
    $("loader").hidden = false;
    loader.done("facets", String(err.message || err), true);
  }
}

// The map started after the facets: give it what is already on screen (points, cards, radius,
// selection) and the view the URL asks for, or fit it to the matches.
function syncMap() {
  M.setEntryCards(cards);
  M.setRadius(S.radius);
  const i = S.sel ? findId(S.sel) : -1;
  if (i >= 0) M.setSelection({ lon: X.lon[i], lat: X.lat[i] });
  loader.done("points", "drawn with the facets");
  if (S.view) M.setView(S.view);
  else if (S.radius) M.fit(M.radiusBounds(S.radius), { padding: padding() });
  else if (i >= 0) M.setView({ center: [X.lon[i], X.lat[i]], zoom: 11 });
  else if (!isDefaultFilter(S)) { const t = setInterval(() => { if (R) { clearInterval(t); fitTo(matchedRows()); } }, 20); }
  lastMaskKey = "";
  refresh();   // results now follow the map's view; the points are redrawn after the counts
}

// No map: say so where it would be, take away the tools that need it, and list every match
// (M.getView reports the whole world, so "in view" is every matching site).
function mapOff(err) {
  console.warn("map:", err && err.message ? err.message : err);
  document.body.dataset.mapState = "off";
  const el = $("map");
  el.replaceChildren(); el.className = "";   // whatever a library left behind before it failed
  const why = err && err.code === "no-webgl" ? "This browser has WebGL switched off or unavailable, so the map cannot be drawn." : "The map could not start in this browser.";
  el.insertAdjacentHTML("afterend", `<div class="map-note" role="note"><b>No map</b><p>${esc(why)} Filters, results, search and the site details still work; every matching site is listed.</p></div>`);
}

function wireMap() {
  M.onSiteClick((id, i) => { if (!X) return; const k = i >= 0 ? i : findId(id); if (k >= 0) select(k); if (phone.matches) document.body.dataset.sheet = ""; });
  M.onSiteHover(hoverSite);
  M.onClusterHover(hoverCluster);
  M.onRadiusEdit((r) => act((s) => { s.radius = { lat: r.lat, lon: r.lon, km: Math.min(1000, Math.max(0.05, r.km)) }; }));
  viewChanged = debounce((v) => { if (resizing) return; S = { ...S, view: { center: v.center, zoom: v.zoom } }; writeUrl(false); refresh(); }, 120);
  M.onView((v) => viewChanged(v));
  new ResizeObserver(() => M.resize()).observe($("map"));
  $("sat").hidden = !M.hasSatellite();
  // contours: on by default (they appear from zoom 11), remembered per device
  const contours = store.get("ama.contours") !== "0";
  M.setContours(contours);
  $("contours").setAttribute("aria-pressed", String(contours));
  $("contours").hidden = !M.hasContours();
}

function wireStatic() {
  wireJump($("q"), $("jump-list"), {
    get X() { return X; }, get meta() { return meta; }, statusOf, inFilter,
    stateCount: (i) => (R ? R.counts.admin1[i] : 0),
    goTo: (ll) => { M.setView({ center: [ll.lon, ll.lat], zoom: 12 }, true); M.setHover({ lon: ll.lon, lat: ll.lat }); },
    radiusAt: (ll, k) => act((s) => { s.radius = { lat: ll.lat, lon: ll.lon, km: k }; s.sort = "distance"; }, { fitRadius: true }),
    state: (code) => pickState(code),
    site: (i, q) => { jump = q ? { i, q } : null; select(i, { fly: true }); if (phone.matches) document.body.dataset.sheet = ""; },
    nameFilter: (q) => act((s) => { s.q = q; }),
    // a filter typed in words (smart.js)
    get F() { return updateRail && updateRail.model; }, get allCounts() { return allCounts; },
    lex: () => (updateRail ? (lex ||= lexicon(updateRail.model)) : null),
    isDefault: () => isDefaultFilter(S), groupWord: () => groupLabel(),
    preview: (mut) => { const s = structuredClone(S); mut(s); return runQuery(engineFilter(s), null, "name", { latest: false }).then((r) => r.total); },
    applyFilter: (mut, { radius = false } = {}) => { if (phone.matches) document.body.dataset.sheet = ""; return radius ? act(mut, { fitRadius: true }) : act(mut).then(() => fitTo(matchedRows())); },
    mapCentre: () => { const [lon, lat] = M.getView().center; return { lat, lon }; },
    locate, recent: () => (X ? recentIds().map(findId).filter((i) => i >= 0) : []),
  });
  // marks follow the search box as it is typed in (rows on screen only; nothing is recounted)
  let typedFrame = 0;
  const remark = () => { if (!typedFrame && vlist && X) typedFrame = requestAnimationFrame(() => { typedFrame = 0; vlist.paint(true); }); };
  $("q").addEventListener("input", remark);
  $("q").addEventListener("blur", () => setTimeout(remark, 150));
  vlist = new VirtualList($("results"), {
    render: rowHtml,
    onPick: (i) => select(i, { pan: true }),
    onHover: (i) => { if (!X) return; M.setHover(i == null ? (active >= 0 ? { lon: X.lon[active], lat: X.lat[active] } : null) : { lon: X.lon[i], lat: X.lat[i] }); },
  });
  drawer = new Drawer($("drawer"), {
    get X() { return X; }, get meta() { return meta; }, get sources() { return sources; },
    commodities, mask: () => R && R.mask, match: (i) => matchOf(i, S, X, meta, R && R.dist, look()),
    position: (i) => [vlist.indexOf(i), vlist.items.length],
    detail: async (id) => siteDetail(await db(), id),
    onDetail: (i, row) => { if (row && row.coord_accuracy_m) M.setSelection({ lon: X.lon[i], lat: X.lat[i], accuracyM: row.coord_accuracy_m }); },
    onClose: () => closeDrawer(), onStep: step, onSelect: (i, o) => select(i, o),
  });
  $("sort").innerHTML = Object.entries(SORTS).map(([k, l]) => `<option value="${k}">${l}</option>`).join("");
  $("sort").addEventListener("change", () => act((s) => { s.sort = $("sort").value; }));
  $("thead").addEventListener("click", (e) => { const b = e.target.closest("[data-sort]"); if (b) act((s) => { s.sort = b.dataset.sort; }); });
  const density = (d) => {
    document.body.dataset.density = d;
    document.querySelectorAll("[data-density]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.density === d)));
    store.set("ama.density", d);
    vlist.rowH = 0; if (R) vlist.set(R.results);
  };
  document.querySelectorAll("[data-density]").forEach((b) => b.addEventListener("click", () => density(b.dataset.density)));
  // Table is the desktop default (the lead's call for dense data); the phone keeps the list
  density(phone.matches ? "list" : store.get("ama.density") === "list" ? "list" : "table");
  $("share").addEventListener("click", async () => {
    const b = $("share");
    try { await navigator.clipboard.writeText(location.href); b.textContent = "Link copied"; }
    catch { window.prompt("Copy this link", location.href); }
    setTimeout(() => { b.textContent = "Share"; }, 1600);
  });
  // Panels: drag an edge to resize, collapse to a band. While an edge is dragged the facets are
  // not recounted and the list is not repainted; one refresh follows the drop (the map's view
  // box changed). The map itself follows its container (ResizeObserver in wireMap).
  initPanels({
    start: () => { resizing = true; closeHover(); },
    end: () => { resizing = false; if (X) viewChanged(M.getView()); },
  });
  // the results table drops or adds columns by the panel's width (thresholds in rem)
  new ResizeObserver(([e]) => {
    const r = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16, w = e.contentRect.width;
    const b = w < 24 * r ? "s" : w >= 40 * r ? "l" : "m";
    if (document.body.dataset.sw !== b) document.body.dataset.sw = b;
  }).observe($("side"));
  document.querySelectorAll("[data-sheet-btn]").forEach((b) => b.addEventListener("click", () => { const k = b.dataset.sheetBtn; document.body.dataset.sheet = document.body.dataset.sheet === k ? "" : k; }));
  document.querySelectorAll("[data-sheet-close]").forEach((b) => b.addEventListener("click", () => { document.body.dataset.sheet = ""; }));
  $("radius-btn").addEventListener("click", () => { if (S.radius) $("radius-panel").querySelector("input")?.focus(); else moveRadius(); });
  $("fit-btn").addEventListener("click", () => { if (R) fitTo(matchedRows()); });
  $("sat").addEventListener("click", () => { const sat = M.getBasemap() !== "satellite"; M.setBasemap(sat ? "satellite" : "map"); $("sat").setAttribute("aria-pressed", String(sat)); $("sat").textContent = sat ? "Map" : "Satellite"; $("contours").hidden = !M.hasContours(); });
  $("contours").addEventListener("click", () => { const on = $("contours").getAttribute("aria-pressed") !== "true"; M.setContours(on); $("contours").setAttribute("aria-pressed", String(on)); store.set("ama.contours", on ? "1" : "0"); });
  document.addEventListener("click", (e) => { if (e.target.closest("[data-induction]")) { e.preventDefault(); induction($("induction"), { force: true }); } });
  $("legend").addEventListener("click", (e) => {
    const b = e.target.closest("[data-st]");
    if (!b || !meta) return;
    const v = b.dataset.st;
    if (!v) return act((s) => { s.legacy = !s.legacy; s.status = s.legacy ? s.status.filter((x) => meta.status.legacy[meta.status.values.indexOf(x)]) : []; });
    act((s) => { s.status = s.status.includes(v) ? s.status.filter((x) => x !== v) : [...s.status, v]; });
  });
  $("theme").addEventListener("click", () => setTheme(isDark() ? "light" : "dark"));
  paintTheme();
  $("help-btn").addEventListener("click", help);
  document.addEventListener("keydown", onKey);
}

// ---- light and dark: light until the reader picks dark (owner, R2.1), then their choice on this device
const isDark = () => document.documentElement.dataset.theme === "dark";
function paintTheme() { const b = $("theme"), d = isDark(); b.setAttribute("aria-pressed", String(d)); b.title = b.ariaLabel = d ? "Switch to the light theme" : "Switch to the dark theme"; }
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  store.set("ama.theme", t);
  paintTheme();
  M.applyTheme();
}

// ---- keyboard shortcuts, listed on "?"
const KEYS = [["/", "Search, or type a filter in words"], ["↑ ↓", "Step through the results; the map follows"], ["Enter", "Open the highlighted site"], ["Esc", "Close the site, a menu or a panel"], ["F", "Show or hide the filters"], ["0", "Fit the map to every matching site"], ["R", "Radius: sites within a distance of a point"], ["D", "Light or dark"], ["?", "This list"]];
function help() {
  const d = $("help");
  d.innerHTML = `<div class="help-b"><div class="label">Keyboard</div><h2 id="help-h">Shortcuts</h2>
    <dl class="keys">${KEYS.map(([k, l]) => `<dt>${k.split(" ").map((x) => `<kbd>${esc(x)}</kbd>`).join("")}</dt><dd>${esc(l)}</dd>`).join("")}</dl>
    <p class="hint">The search box reads filters in words: a commodity, a status, a region, a working type, years, “not”, “near me”. Every view is in the address bar, so Share copies exactly what is on screen.</p>
    <button type="button" class="btn primary" id="help-ok" autofocus>Close</button></div>`;
  d.setAttribute("aria-labelledby", "help-h");
  d.querySelector("#help-ok").onclick = () => d.close();
  d.onclick = (e) => { if (e.target === d) d.close(); };
  if (!d.open) d.showModal();
}

function onKey(e) {
  const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) || e.target.isContentEditable;
  if (document.querySelector("dialog[open]")) return;
  if (document.body.dataset.route !== "atlas") return;
  if (e.key === "/" && !typing) { e.preventDefault(); $("q").focus(); return; }
  if (e.key === "Escape") {
    if (!$("pick-hint").hidden) { M.cancelPick(); return; }
    if (document.querySelector(".crumb .menu:not([hidden])")) { closeMenus(); return; }
    if (drawer.i >= 0) { e.preventDefault(); closeDrawer(); return; }
    if (document.body.dataset.sheet) { document.body.dataset.sheet = ""; return; }
    if (S.radius && !typing) { act((s) => { s.radius = null; if (s.sort === "distance") s.sort = "name"; }); return; }   // Esc clears the radius, as its chip's ×
    return;
  }
  if (typing || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === "?") { e.preventDefault(); return help(); }
  if (e.key === "f" || e.key === "F") return $("rail-toggle").click();
  if (e.key === "0") return $("fit-btn").click();
  if (e.key === "r" || e.key === "R") return $("radius-btn").click();
  if (e.key === "d" || e.key === "D") return $("theme").click();
  if (e.target.closest && e.target.closest("#rail, .menu, .tabs, .seg")) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); step(e.key === "ArrowDown" ? 1 : -1); }
  else if (e.key === "Enter" && active >= 0 && drawer.i < 0 && e.target === document.body) { e.preventDefault(); select(active, { pan: true }); }
}

// Fonts: Inter and JetBrains Mono, loaded without blocking the first paint.
for (const href of ["https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.0/latin-400.css", "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.0/latin-500.css", "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.0/latin-600.css", "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.0/latin-700.css", "https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.0/latin-400.css", "https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.0/latin-500.css"]) {
  const l = document.createElement("link"); l.rel = "stylesheet"; l.href = href; document.head.append(l);
}
window.ama = { get X() { return X; }, get meta() { return meta; }, state: () => S, result: () => R, findId };
init();
