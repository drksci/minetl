// Browser smoke test for the explorer and the landing page. Usage: node tests/ui_smoke.mjs
// Serves site/ at / (the development tree) and the built app, apps/web/dist/client, as Cloudflare
// serves it (the explorer at /dossier-ama-explore, the landing page at /dossier-ama), and checks both.
// The built app comes from `python -m ama.pages` then `npm run build` in apps/web; this test runs
// them first (set AMA_SMOKE_PREBUILT=1 to use an existing build).
// Playwright is preinstalled in the cloud environment; nothing is installed here.
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require("playwright")); } catch { ({ chromium } = await import("playwright")); }

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".parquet": "application/octet-stream" };
let failures = 0;
// The Mapbox token, when supplied, must never reach the log, even inside an error message.
const TOKEN = process.env.MAPBOX_PUBLIC_TOKEN || "";
const redact = (t) => (TOKEN ? String(t).split(TOKEN).join("***") : String(t));
const check = (ok, msg) => { console.log(`${ok ? "ok  " : "FAIL"} ${redact(msg)}`); if (!ok) failures++; };
const MAPBOX_HOST = /(^|\.)mapbox\.com$/i;
// Without network access to the CDNs (a sandbox), AMA_CDN_DIR answers them from local npm copies and turns on
// software WebGL, as scripts/explorer_harness.mjs does; CHROMIUM_PATH picks the browser binary.
const CDN = process.env.AMA_CDN_DIR;
async function launch() {
  const h = CDN ? await import(path.join(root, "scripts/explorer_harness.mjs")) : null;
  const b = await chromium.launch({ ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}), ...(h ? { args: h.WEBGL } : {}) });
  if (h) {
    const newContext = b.newContext.bind(b);
    b.newContext = async (o) => { const c = await newContext(o); await h.routeCdn(c, { dir: CDN }); return c; };
    b.newPage = async (o) => (await b.newContext(o)).newPage();
  }
  return b;
}

// `aliases` maps a URL prefix to another directory (the development tree has no dossier-ama-assets/
// folder: its data is served from data/ at the path the built layout uses). A path with no extension
// is served from its .html file, as Workers static assets do (html_handling).
function serve(dir, overrides = {}, aliases = {}) {   // static server with Range support (DuckDB-WASM reads Parquet by range)
  const srv = http.createServer((req, res) => {
    const pathname = decodeURIComponent(new URL(req.url, "http://x").pathname);
    const body = overrides[pathname];   // generated files, e.g. config.json
    if (body !== undefined) { res.writeHead(200, { "content-type": "application/json", "cache-control": "no-cache" }); return res.end(body); }
    const [prefix, to] = Object.entries(aliases).find(([k]) => pathname.startsWith(k)) || ["", dir];
    let file = path.join(to, pathname.slice(prefix.length));
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    else if (!path.extname(file) && fs.existsSync(file + ".html")) file += ".html";
    if (!file.startsWith(to) || !fs.existsSync(file)) { res.writeHead(404); return res.end(); }
    const size = fs.statSync(file).size, type = TYPES[path.extname(file)] || "application/octet-stream";
    const m = /bytes=(\d*)-(\d*)/.exec(req.headers.range || "");
    if (m) {
      const a = m[1] ? +m[1] : size - +m[2], b = m[1] && m[2] ? Math.min(+m[2], size - 1) : size - 1;
      res.writeHead(206, { "content-type": type, "content-range": `bytes ${a}-${b}/${size}`, "accept-ranges": "bytes", "content-length": b - a + 1 });
      return fs.createReadStream(file, { start: a, end: b }).pipe(res);
    }
    res.writeHead(200, { "content-type": type, "content-length": size, "accept-ranges": "bytes" });
    req.method === "HEAD" ? res.end() : fs.createReadStream(file).pipe(res);
  });
  return new Promise((r) => srv.listen(0, "127.0.0.1", () => r(srv)));
}

// static greps over site/ (the data symlink is skipped)
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.name === "data" ? [] : e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]));
const bad = [];
for (const f of walk(path.join(root, "site"))) {
  const t = fs.readFileSync(f, "utf8");
  if (/localhost|127\.0\.0\.1/.test(t)) bad.push(`${f}: localhost`);
  if (/(?:src|href)\s*=\s*["']\/(?!\/)/.test(t) || /url\(\s*["']?\/(?!\/)/.test(t) || /(?:from|import)\s*\(?\s*["']\/(?!\/)/.test(t) || /fetch\(\s*["'`]\//.test(t)) bad.push(`${f}: absolute /... URL`);
  if (f.endsWith("app.css") && /#[0-9a-fA-F]{3,8}\b|\b\d*\.?\d+(px|rem)\b/.test(t.replace(/@media[^{]*/g, ""))) bad.push(`${f}: colour or size literal`);
}
check(bad.length === 0, `site/ has no absolute asset URL, localhost, or literal in app.css ${bad.join("; ")}`);

// Regions arrive only through data (DECISIONS D67): no region name or code is written in site/.
// The credit "c/o QLD Abandoned Mines" is the name of a channel, not a region, and is set aside.
{
  const reg = JSON.parse(fs.readFileSync(path.join(root, "data/gold/regions.json"), "utf8"));
  const words = reg.regions.flatMap((r) => [r.code, r.name, r.code.split("-").pop()]);
  const hits = [];
  for (const f of walk(path.join(root, "site")).filter((x) => /\.(js|html)$/.test(x))) {
    const t = fs.readFileSync(f, "utf8").replace(/c\/o QLD Abandoned Mines/g, "");
    for (const w of words) if (new RegExp(`(^|[^A-Za-z0-9])${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^A-Za-z0-9]|$)`).test(t)) hits.push(`${path.basename(f)}: ${w}`);
  }
  check(hits.length === 0, `no region name or code is hard-coded in site/ ${hits.join("; ")}`);
}

// Regression: the map must open over the catalogued countries (index.json extent), not the
// world, and points must be drawn from the compact points file before the query engine.
async function checkOpening(page) {
  const view = await page.evaluate(async () => {
    const idx = await (await fetch(new URL("dossier-ama-assets/data/gold/index.json", location.href))).json();
    const c = window.amaMap.getCenter(), b = window.amaMap.getBounds();
    return { extent: idx.extent, lon: c.lng, lat: c.lat, w: b.getWest(), e: b.getEast(), ms: Number(document.body.dataset.firstPointsMs) };
  });
  const [x0, y0, x1, y1] = view.extent;
  check(view.lon > x0 && view.lon < x1 && view.lat > y0 && view.lat < y1 && view.e - view.w < 3 * (x1 - x0),
    `map opens over the catalogued extent (centre ${view.lon.toFixed(1)}, ${view.lat.toFixed(1)}; ${Math.round(view.e - view.w)} degrees wide)`);
  check(view.ms > 0 && view.ms < 15000, `first points drawn in ${view.ms} ms, before the query engine`);
}

// Panels (R2.1): the filter and results panels resize by dragging their inner edge, collapse to a
// band with their name and count, are remembered per device (not in the URL), and work from the
// keyboard; the map takes the freed space. Dragging must not recount facets or repaint the
// results list while the pointer moves. A fresh context, so the checks above are unaffected.
async function checkPanels(browser, baseUrl, errors) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("ama.induction.v1", "1"); } catch { /* storage blocked */ } });
  const pg = await ctx.newPage();
  pg.on("pageerror", (e) => errors.push(`panels: ${e}`));
  const ready = async () => {
    await pg.waitForSelector("body[data-ready='1']", { timeout: 120000 });
    await pg.waitForFunction(() => window.ama.result() && Number(document.querySelector("#count").dataset.count) > 0, null, { timeout: 120000 });
  };
  // widths of the panels and the map, and the map's canvas (the map library resized to fit)
  const geo = () => pg.evaluate(() => {
    const w = (s) => Math.round(document.querySelector(s).getBoundingClientRect().width);
    return { rail: w("#rail"), map: w("#map"), side: w("#side"), canvas: Math.round(window.amaMap.getCanvas().getBoundingClientRect().width) };
  });
  const mapFollows = () => pg.waitForFunction(() => Math.abs(window.amaMap.getCanvas().getBoundingClientRect().width - document.querySelector("#map").getBoundingClientRect().width) < 2, null, { timeout: 5000 }).then(() => true, () => false);
  const near = (a, b, tol = 2) => Math.abs(a - b) <= tol;
  const attr = (sel, a) => pg.$eval(sel, (e, x) => e.getAttribute(x), a);
  const quiet = () => pg.waitForTimeout(500);
  // Count, from here on, result changes (each is a facet round trip) and row repaints.
  const probe = () => pg.evaluate(() => {
    const w = (window.__probe = { results: 0, rows: 0, last: window.ama.result(), on: true });
    const tick = () => { const r = window.ama.result(); if (r !== w.last) { w.results++; w.last = r; } if (w.on) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
    new MutationObserver((m) => { w.rows += m.length; }).observe(document.querySelector("#results .vl-rows"), { childList: true });
  });
  const probed = () => pg.evaluate(() => ({ results: window.__probe.results, rows: window.__probe.rows }));
  // Press on an edge, move in steps (pausing longer than the view debounce), and return the release.
  async function drag(sel, dx, pause = 150) {
    const b = await pg.locator(sel).boundingBox();
    const x = b.x + b.width / 2, y = b.y + b.height / 2;
    await pg.mouse.move(x, y); await pg.mouse.down();
    for (let i = 1; i <= 8; i++) { await pg.mouse.move(x + (dx * i) / 8, y); await pg.waitForTimeout(pause); }
    return async () => { await pg.mouse.up(); await mapFollows(); await quiet(); };
  }

  await pg.goto(baseUrl); await ready(); await quiet();
  const g0 = await geo();
  check(g0.rail > 200 && g0.side > 200 && g0.map > 200 && near(g0.canvas, g0.map), `panels open by default (filters ${g0.rail} px, map ${g0.map} px, results ${g0.side} px)`);
  const sep = await pg.$$eval('[role="separator"]', (s) => s.map((e) => [e.id, e.tabIndex, e.getAttribute("aria-orientation"), e.getAttribute("aria-valuenow"), e.getAttribute("aria-valuemin"), e.getAttribute("aria-valuemax")]));
  check(sep.length === 2 && sep.every(([, t, o, now, min, max]) => t === 0 && o === "vertical" && +min <= +now && +now <= +max && +min > 0) && sep.some((x) => +x[3] === g0.rail) && sep.some((x) => +x[3] === g0.side),
    `each panel edge is a focusable separator with aria-valuenow/min/max (${sep.map((x) => `${x[0]} ${x[3]} in ${x[4]}..${x[5]}`).join("; ")})`);

  // Drag the results edge 120 px left: wider results, narrower map, nothing recounted mid-drag.
  await probe();
  let release = await drag("#gutter-side", -120);
  const mid = await probed();
  const gMid = await geo();
  check(mid.results === 0 && mid.rows === 0 && near(gMid.side, g0.side + 120),
    `dragging an edge resizes live without a facet recount or a results repaint (${mid.results} recounts, ${mid.rows} row repaints over 8 moves)`);
  await release();
  const after = await probed();
  const g1 = await geo();
  check(near(g1.side, g0.side + 120) && near(g1.map, g0.map - 120) && near(g1.canvas, g1.map) && +(await attr("#gutter-side", "aria-valuenow")) === g1.side,
    `drag widens the results panel (${g0.side} -> ${g1.side} px) and the map gives the space (${g0.map} -> ${g1.map} px, canvas ${g1.canvas} px)`);
  check(after.results >= 1, `one refresh follows the drop (${after.results} after release), so the list matches the new map view`);
  // the table's columns follow the panel's width: a wide panel shows status beside region
  check(await pg.evaluate(() => document.body.dataset.sw === "l" && !!document.querySelector(".thead .th-s").offsetParent && !!document.querySelector(".thead .th-r").offsetParent),
    "a wide results panel shows status beside region in the table");

  release = await drag("#gutter-rail", 60, 0); await release();
  const g2 = await geo();
  check(near(g2.rail, g0.rail + 60) && near(g2.map, g1.map - 60) && near(g2.canvas, g2.map), `drag widens the filter panel (${g0.rail} -> ${g2.rail} px; map ${g1.map} -> ${g2.map} px)`);

  // Collapse both to bands: the map takes the space; each band names its panel and count.
  await pg.click("#rail-toggle"); await pg.click("#side-toggle"); await mapFollows(); await quiet();
  const g3 = await geo();
  await pg.waitForFunction(() => document.querySelector("#band-side-n").textContent.replace(/[^0-9]/g, "") === String(window.ama.result().inView), null, { timeout: 5000 }).catch(() => {});
  const bands = await pg.evaluate(() => ({ rail: document.querySelector("#band-rail").innerText.replace(/\s+/g, " ").trim(), side: document.querySelector("#band-side").innerText.replace(/\s+/g, " ").trim(), inView: window.ama.result().inView, exp: [document.querySelector("#rail-toggle").getAttribute("aria-expanded"), document.querySelector("#side-toggle").getAttribute("aria-expanded")] }));
  check(g3.rail < 60 && g3.side < 60 && near(g3.map, 1280 - g3.rail - g3.side) && near(g3.canvas, g3.map) && bands.exp.join() === "false,false",
    `collapse buttons fold both panels to bands (${g3.rail} and ${g3.side} px) and the map fills the rest (${g3.map} px); aria-expanded is false`);
  check(/^Filters/.test(bands.rail) && /^Results [0-9,]+$/.test(bands.side) && Number(bands.side.replace(/[^0-9]/g, "")) === bands.inView,
    `collapsed bands read "${bands.rail}" and "${bands.side}" (sites in view: ${bands.inView})`);

  // Remembered on this device, not in the URL.
  await pg.reload(); await ready(); await mapFollows(); await quiet();
  const g4 = await geo();
  check(near(g4.rail, g3.rail) && near(g4.side, g3.side) && !/rail|side|panel/i.test(new URL(pg.url()).hash), "collapsed state survives a reload (localStorage, not the URL)");
  await pg.click("#band-rail"); await pg.click("#band-side"); await mapFollows(); await quiet();
  const g5 = await geo();
  check(near(g5.rail, g2.rail) && near(g5.side, g1.side) && near(g5.canvas, g5.map), `clicking a band expands it to its remembered width (filters ${g5.rail} px, results ${g5.side} px)`);

  // Double-click an edge: back to the default width, and forgotten.
  await pg.dblclick("#gutter-rail"); await pg.dblclick("#gutter-side"); await mapFollows(); await quiet();
  const g6 = await geo();
  const kept = await pg.evaluate(() => [localStorage.getItem("ama.railW"), localStorage.getItem("ama.sideW")]);
  check(near(g6.rail, g0.rail, 1) && near(g6.side, g0.side, 1) && near(g6.map, g0.map, 1) && kept.every((v) => v === null), `double-click on an edge resets the default width (filters ${g6.rail}, results ${g6.side} px) and forgets the stored one`);

  // Keyboard: arrows resize by 1 rem (16 px), Home goes to the minimum, Enter collapses.
  await pg.focus("#gutter-rail");
  await pg.keyboard.press("ArrowRight"); await pg.keyboard.press("ArrowRight"); await mapFollows();
  const k1 = await geo(), now1 = +(await attr("#gutter-rail", "aria-valuenow"));
  await pg.keyboard.press("Home"); await mapFollows();
  const k2 = await geo(), min2 = +(await attr("#gutter-rail", "aria-valuemin")), now2 = +(await attr("#gutter-rail", "aria-valuenow"));
  check(near(k1.rail, g6.rail + 32) && now1 === k1.rail && k2.rail === min2 && now2 === min2, `keyboard resize: two ArrowRight presses (${g6.rail} -> ${k1.rail} px), Home to the minimum (${k2.rail} px), aria-valuenow follows`);
  await pg.keyboard.press("Enter"); await quiet();
  check(await pg.evaluate(() => document.body.dataset.rail === "closed" && document.activeElement.id === "band-rail"), "Enter on the separator collapses the panel and focus moves to its band");
  await pg.keyboard.press("Enter"); await mapFollows(); await quiet();
  check(await pg.evaluate(() => document.body.dataset.rail === "open"), "Enter on the band expands the panel again");

  await pg.dblclick("#gutter-rail"); await mapFollows(); await quiet();
  check(near((await geo()).rail, g0.rail, 1), "double-click restores the default after a keyboard resize");

  // The drawer works at the narrowest results panel, and opens a collapsed panel while it is open.
  release = await drag("#gutter-side", 600, 0); await release();
  const gMin = await geo(), sideMin = +(await attr("#gutter-side", "aria-valuemin"));
  check(gMin.side === sideMin && await pg.evaluate(() => document.body.dataset.sw === "s" && !document.querySelector(".thead .th-c").offsetParent),
    `the results panel stops at its minimum (${gMin.side} px) and a narrow table drops the commodities column`);
  await pg.click("#results .row");
  await pg.waitForSelector("#drawer:not([hidden]) h2");
  const dr = await pg.evaluate(() => ({ w: Math.round(document.querySelector("#drawer").getBoundingClientRect().width), tabs: document.querySelectorAll("#drawer [role=tab]").length, sideScroll: document.querySelector("#drawer").scrollWidth - document.querySelector("#drawer").clientWidth }));
  check(near(dr.w, gMin.side) && dr.tabs === 3 && dr.sideScroll <= 0, `the site drawer fills the narrowest results panel (${dr.w} px, ${dr.tabs} tabs, no sideways scroll)`);
  await pg.keyboard.press("Escape"); await pg.waitForSelector("#drawer", { state: "hidden" });
  await pg.click("#side-toggle"); await mapFollows(); await quiet();
  const sel = await pg.evaluate(() => "AMA-" + window.ama.X.ids[window.ama.result().results[0]]);
  await pg.evaluate((i) => { location.hash = `${location.hash || "#/"}${location.hash.includes("?") ? "&" : "?"}sel=${i}`; }, sel);
  await pg.waitForSelector("#drawer:not([hidden]) h2");
  const peekOpen = await pg.evaluate(() => document.body.dataset.side === "open" && document.querySelector("#drawer").getBoundingClientRect().width > 200);
  await pg.keyboard.press("Escape"); await pg.waitForSelector("#drawer", { state: "hidden" }); await quiet();
  const peekBack = await pg.evaluate(() => document.body.dataset.side === "closed" && localStorage.getItem("ama.side") === "closed");
  check(peekOpen && peekBack, "a site opened while the results are collapsed shows its drawer; closing it folds the panel again");
  await ctx.close();

  // Phone: stored desktop widths and collapsed panels change nothing; sheets as before.
  const phoneLayout = async (stored) => {
    const c = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
    await c.addInitScript((st) => { try { localStorage.setItem("ama.induction.v1", "1"); for (const [k, v] of Object.entries(st)) localStorage.setItem(k, v); } catch { /* storage blocked */ } }, stored);
    const ph = await c.newPage();
    ph.on("pageerror", (e) => errors.push(`phone panels: ${e}`));
    await ph.goto(baseUrl); await ph.waitForSelector("body[data-ready='1']", { timeout: 120000 });
    const rect = (s) => ph.evaluate((x) => { const e = document.querySelector(x); if (!e || !e.offsetParent) return "hidden"; const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round).join(","); }, s);
    const out = { map: await rect("#map"), gutters: [await rect("#gutter-rail"), await rect("#gutter-side")], bands: [await rect("#band-rail"), await rect("#band-side")] };
    const still = () => ph.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished.catch(() => {}))));
    await ph.click('[data-sheet-btn="facets"]'); await ph.waitForSelector("#rail", { state: "visible" }); await still();
    out.rail = await rect("#rail"); out.wide1 = await ph.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    await ph.click('[data-sheet-btn="results"]'); await ph.waitForSelector("#results .row"); await still();
    out.side = await rect("#side"); out.wide2 = await ph.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    await c.close();
    return out;
  };
  const plain = await phoneLayout({});
  const stored = await phoneLayout({ "ama.rail": "closed", "ama.side": "closed", "ama.railW": "420", "ama.sideW": "700" });
  check(JSON.stringify(plain) === JSON.stringify(stored) && [...plain.gutters, ...plain.bands].every((x) => x === "hidden") && plain.wide1 <= 0 && plain.wide2 <= 0,
    `phone 390x844: sheets unchanged by stored desktop panel state, no edge handles or bands (filters sheet ${plain.rail}, results sheet ${plain.side})`);
}

// Site labels at site zoom (ROADMAP R2.4): the label file is fetched only when the reader first zooms to sites;
// then the sites in view are labelled (name and fine-stroke symbols where the basemap has glyphs, symbols alone
// where it has none, as MapLibre's fallback here), and where labels collide the most significant site stays.
async function checkSiteLabels(browser, baseUrl, errors) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("ama.induction.v1", "1"); } catch { /* storage blocked */ } });
  const pg = await ctx.newPage();
  pg.on("pageerror", (e) => errors.push(`labels: ${e}`));
  const asked = [];
  pg.on("request", (r) => { if (/explore\/labels\.json/.test(r.url())) asked.push(r.url()); });
  const u = new URL(baseUrl); u.hash = "#/?v=146.2570,-20.0790,9.00";   // Charters Towers, below site zoom
  await pg.goto(u.href);
  await pg.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  if (!(await pg.evaluate(() => !!window.amaMap))) { await ctx.close(); return; }   // no map, no labels (the DOM check covers that path)
  await pg.waitForTimeout(500);
  check(asked.length === 0, "site labels: the label file is not fetched below site zoom");
  const plan = await pg.evaluate(async () => {
    const M = await import(new URL("map.js", document.querySelector('script[type="module"]').src).href);
    const t = M.planSiteLabels({ glyphs: true, font: ["DIN Pro Medium"], ink: "#0c0c0b", paper: "#ffffff" }), s = M.planSiteLabels({ glyphs: false });
    return { zoom: M.LABEL_ZOOM, min: t.minzoom, field: JSON.stringify(t.layout["text-field"]), sort: JSON.stringify(t.layout["symbol-sort-key"]), font: JSON.stringify(t.layout["text-font"]),
      halo: t.paint["text-halo-color"], anchors: JSON.stringify(t.layout["text-variable-anchor"]), icon: JSON.stringify(s.layout["icon-image"]), iconText: "text-field" in s.layout, room: M.roomLayer().layout["icon-allow-overlap"] };
  });
  check(plan.min === plan.zoom && plan.zoom >= 13 && plan.field.includes('"format"') && plan.field.includes('"image"') && plan.sort === '["get","k"]' && plan.font === '["DIN Pro Medium"]' && plan.halo === "#ffffff",
    `site labels plan: from zoom ${plan.zoom} (after clusters end), name and symbols with text in the style's font with paper halos, most significant placed first`);
  check(plan.anchors === '["left","right"]' && plan.icon === '["get","i0"]' && !plan.iconText && plan.room === true,
    "site labels plan: left or right of the point; without glyphs the first symbol alone; every ring keeps labels off it");
  await pg.evaluate(() => window.amaMap.jumpTo({ center: [146.257, -20.079], zoom: 14.4 }));
  await pg.waitForFunction(() => Number(document.body.dataset.labelSites || 0) > 0, null, { timeout: 30000 }).catch(() => {});
  await pg.evaluate(() => new Promise((r) => { window.amaMap.once("idle", r); window.amaMap.triggerRepaint(); setTimeout(r, 10000); }));
  const v = await pg.evaluate(() => {
    const m = window.amaMap, mode = document.body.dataset.siteLabels, n = Number(document.body.dataset.labelSites || 0);
    const drawn = m.queryRenderedFeatures({ layers: ["site-labels"] }).map((f) => f.properties);
    const all = m.querySourceFeatures("labels").map((f) => f.properties);
    const box = m.getContainer().getBoundingClientRect();
    // the most significant labelled site well inside the view
    const inner = m.querySourceFeatures("labels").filter((f) => { const p = m.project(f.geometry.coordinates); return f.properties.w > 0 && p.x > box.width * 0.2 && p.x < box.width * 0.8 && p.y > box.height * 0.2 && p.y < box.height * 0.8; })
      .sort((a, b) => a.properties.k - b.properties.k);
    return { mode, n, drawn: drawn.length, ids: drawn.map((p) => p.ama_id), top: inner[0] && inner[0].properties.ama_id, labelled: all.filter((p) => p.w > 0).length };
  });
  check(v.n > 0 && v.drawn > 0 && v.labelled > 0 && asked.length === 1, `site labels at zoom 14.4 over Charters Towers: ${v.drawn} drawn of ${v.n} sites in and around the view (${v.mode}); the label file fetched once`);
  check(v.top && v.ids.includes(v.top), `site labels: the most significant site in view keeps its label (${v.top})`);
  await pg.evaluate(() => window.amaMap.jumpTo({ zoom: 10 }));
  await pg.evaluate(() => new Promise((r) => { window.amaMap.once("idle", r); setTimeout(r, 5000); }));
  check(await pg.evaluate(() => window.amaMap.queryRenderedFeatures({ layers: ["site-labels"] }).length === 0), "site labels: none below site zoom");
  await ctx.close();
}

// Light by default (owner, R2.1): the first render is light even when the OS prefers dark.
async function checkLight(browser, baseUrl, errors) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: "dark" });
  const pg = await ctx.newPage();
  pg.on("pageerror", (e) => errors.push(`light: ${e}`));
  await pg.goto(baseUrl);
  await pg.waitForSelector("dialog#induction[open]", { timeout: 30000 });
  const dlg = await pg.evaluate(() => getComputedStyle(document.querySelector("dialog#induction")).backgroundColor);
  await pg.click("#ind-ok");
  await pg.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  const v = await pg.evaluate(() => {
    const bg = (s) => getComputedStyle(document.querySelector(s)).backgroundColor;
    const m = window.amaMap, osm = m.getLayer("osm") ? m.getPaintProperty("osm", "raster-brightness-max") : null;
    return { dark: matchMedia("(prefers-color-scheme: dark)").matches, theme: document.documentElement.dataset.theme, body: bg("body"), rail: bg("#rail"), side: bg("#side"), osm, lib: document.body.dataset.map };
  });
  const white = "rgb(255, 255, 255)";
  check(v.dark && v.theme === "light" && v.body === white && v.rail === white && v.side === white && dlg === white && (v.lib !== "maplibre" || v.osm === 1),
    `light by default with prefers-color-scheme: dark emulated (page, panels and induction white; ${v.lib} basemap light)`);
  // The basemap plan (pure, no tiles needed): what the Mapbox styles become, checked on a
  // style shaped like light-v11.
  const plan = await pg.evaluate(async () => {
    const M = await import(new URL("map.js", document.querySelector('script[type="module"]').src).href);
    const L = (id, type, sl, extra = {}) => ({ id, type, source: "composite", "source-layer": sl, ...extra });
    const style = { sources: { composite: { type: "vector", url: "mapbox://mapbox.mapbox-streets-v8,mapbox.mapbox-terrain-v2" } }, layers: [
      { id: "land", type: "background" }, L("landuse", "fill", "landuse"), L("water", "fill", "water"), L("waterway", "line", "waterway"),
      L("tunnel-simple", "line", "road"), L("road-simple", "line", "road"), L("bridge-case-simple", "line", "road"), L("bridge-simple", "line", "road"),
      L("admin-1-boundary-bg", "line", "admin"), L("admin-0-boundary-bg", "line", "admin"), L("admin-1-boundary", "line", "admin"), L("admin-0-boundary", "line", "admin"),
      L("road-label-simple", "symbol", "road"), L("poi-label", "symbol", "poi_label"), L("settlement-subdivision-label", "symbol", "place_label"),
      L("settlement-minor-label", "symbol", "place_label", { layout: { "text-font": ["DIN Pro Regular"] } }), L("settlement-major-label", "symbol", "place_label"),
      L("state-label", "symbol", "place_label"), L("country-label", "symbol", "place_label")] };
    const r = M.planBasemap(style, { ink: "#0c0c0b", paper: "#ffffff", entryZoom: 4.6, contours: true });
    const get = (kind, id, k) => (r.edits.find((e) => e[0] === kind && e[1] === id && (k == null || e[2] === k)) || [])[3];
    const at = (expr, z) => { const s = expr.slice(3); for (let i = 0; i < s.length - 2; i += 2) if (z <= s[i + 2]) return s[i + 1] + ((s[i + 3] - s[i + 1]) * (z - s[i])) / (s[i + 2] - s[i]); return s[s.length - 1]; };
    const order = style.layers.map((l) => l.id), pos = (a) => order.indexOf(r.add.find((x) => x.layer.id === a).before);
    const added = Object.fromEntries(r.add.map((a) => [a.layer.id, a.layer]));
    return {
      countryInk: get("paint", "admin-0-boundary", "line-color") === "#0c0c0b", ownSource: Object.keys(r.sources).length === 0 && r.add.find((x) => x.layer.id === "plot-contour").layer.source === "composite", country6: at(get("paint", "admin-0-boundary", "line-width"), 6), state6: at(get("paint", "admin-1-boundary", "line-width"), 6), stateDash: !!get("paint", "admin-1-boundary", "line-dasharray"),
      roadsByClass: JSON.stringify(get("paint", "road-simple", "line-color")).includes("motorway"), roadNames: get("zoom", "road-label-simple"), poi: get("layout", "poi-label", "visibility"),
      halos: ["settlement-major-label", "settlement-minor-label", "settlement-subdivision-label", "state-label"].every((id) => get("paint", id, "text-halo-color") === "#ffffff" && get("paint", id, "text-halo-width") >= 1),
      capital: JSON.stringify(get("paint", "settlement-major-label", "text-color")).includes("capital"), stateZoom: get("zoom", "state-label"),
      fills: get("layout", "landuse", "visibility"), contour: added["plot-contour"] && added["plot-contour"].minzoom, contourBelowRoads: pos("plot-contour") <= order.indexOf("tunnel-simple"),
      labelsBelowPlaces: pos("plot-contour-label") === order.indexOf("settlement-subdivision-label") && pos("plot-contour-label") > order.indexOf("road-label-simple"),
      contourInk: JSON.stringify(added["plot-contour"].paint["line-color"]), fineFrom: added["plot-contour-fine"] && added["plot-contour-fine"].minzoom, coast: !!added["plot-water"], contourFont: JSON.stringify(added["plot-contour-label"].layout["text-font"]),
    };
  });
  check(plan.countryInk && plan.country6 > plan.state6 && plan.stateDash && plan.coast && plan.fills === "none",
    `basemap plan: country border in ink heavier than the dashed state border at zoom 6 (${plan.country6.toFixed(2)} > ${plan.state6.toFixed(2)}), coastline line, no fills`);
  check(plan.roadsByClass && plan.roadNames && plan.roadNames[0] === 12 && plan.poi === "none",
    "basemap plan: roads graded by class, road names from zoom 12, no points of interest");
  check(plan.halos && plan.capital && plan.stateZoom && plan.stateZoom[0] === 4.6,
    "basemap plan: place names with paper halos, capitals marked, region names only above the entry zoom (where the region cards are not)");
  const inkOf = (rgb) => 1 - Number(/rgb\((\d+)/.exec(rgb)[1]) / 255;
  const [idxInk, lineInk] = JSON.parse(plan.contourInk).slice(2).map(inkOf);
  check(plan.fineFrom === 12 && idxInk >= 0.5 && lineInk >= 0.3, `basemap plan: contours legible under town streets (all lines from zoom 12; ink ${Math.round(lineInk * 100)} %, index lines ${Math.round(idxInk * 100)} %)`);
  check(plan.contour === 11 && plan.ownSource && plan.contourBelowRoads && plan.labelsBelowPlaces && plan.contourFont === '["DIN Pro Regular"]',
    "basemap plan: contours from zoom 11 from the style's own terrain source, under the roads, their labels above road names and under place names, in the style's own label font");
  await ctx.close();
}

// Why a site matched (R2.2): matched values are marked in the rows and the drawer, and the drawer
// says "Matched on" in the chips' words; nothing is marked when no filter is active. The radius
// is drawn by dragging on the map, then moved and resized by its handles.
async function checkMatchAndRadius(browser, baseUrl, errors) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("ama.induction.v1", "1"); } catch { /* storage blocked */ } });
  const pg = await ctx.newPage();
  pg.on("pageerror", (e) => errors.push(`match/radius: ${e}`));
  await pg.goto(baseUrl);
  await pg.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  await pg.waitForSelector("#results .row");
  await pg.click("#results .row"); await pg.waitForSelector("#drawer:not([hidden]) h2");
  const none = await pg.evaluate(() => document.querySelectorAll("#results .hit, #drawer .hit, .dr-match").length);
  check(none === 0, `no filter active (the default status group only): nothing is marked (${none} marks)`);
  await pg.keyboard.press("Escape");

  // The search box (the parent's release check): typing marks the text in the names on screen,
  // in Table and in List, without filtering; Enter opens the top site and its drawer marks the
  // searched text and says "Matched on Search". Real explore file, real names.
  const typedRows = async () => pg.$$eval("#results .row", (rs) => rs.map((r) => ({ name: (r.querySelector(".t-n, .row-n")?.textContent || "").toLowerCase(), marks: [...r.querySelectorAll("mark.hit")].map((m) => m.textContent.toLowerCase()) })));
  const v0 = await pg.evaluate(() => { const c = window.amaMap.getCenter(); return { center: [c.lng, c.lat], zoom: window.amaMap.getZoom() }; });
  const cBefore = await pg.evaluate(() => Number(document.querySelector("#count").dataset.count));
  await pg.click("#q"); await pg.keyboard.type("reef", { delay: 20 }); await pg.waitForTimeout(400);
  const tt = await typedRows();
  await pg.evaluate(() => document.querySelector('[data-density="list"]').click()); await pg.waitForTimeout(300);
  const tl = await typedRows();
  const okRows = (rs) => rs.some((r) => r.name.includes("reef")) && rs.every((r) => (r.name.includes("reef") ? r.marks.includes("reef") : r.marks.length === 0));
  const suggest = await pg.$$eval("#jump-list mark.hit", (ms) => ms.map((m) => m.textContent.toLowerCase()));
  const cAfter = await pg.evaluate(() => Number(document.querySelector("#count").dataset.count));
  check(okRows(tt) && okRows(tl) && suggest.includes("reef") && cAfter === cBefore, `typing in the search box marks the text in the names on screen (Table ${tt.filter((r) => r.marks.length).length} rows, List ${tl.filter((r) => r.marks.length).length} rows, suggestions too) without filtering (${cBefore} sites before and after)`);
  await pg.evaluate(() => document.querySelector('[data-density="table"]').click());
  await pg.focus("#q"); await pg.keyboard.press("Enter");
  await pg.waitForSelector("#drawer:not([hidden]) h2");
  const jd = await pg.evaluate(() => ({ h: document.querySelector("#dr-h mark.hit")?.textContent.toLowerCase(), line: document.querySelector(".dr-match")?.textContent.replace(/\s+/g, " ").trim() || "" }));
  check(jd.h === "reef" && /Matched on Search “reef”/.test(jd.line), `Enter opens the top site; its drawer marks the searched text and says "${jd.line}"`);
  await pg.keyboard.press("Escape");
  // Enter flew the map to that site: put the view back for the checks that follow
  await pg.evaluate((v) => window.amaMap.jumpTo(v), v0);
  await pg.waitForFunction(() => window.ama.result() && window.ama.result().inView > 1000, null, { timeout: 15000 }).catch(() => {});

  const go = async (hash) => { await pg.evaluate((h) => { location.hash = h; }, hash); await pg.waitForFunction(() => window.ama.result() && document.body.dataset.ready === "1"); await pg.waitForTimeout(400); };
  await go("#/?leg=0&c=AU&q=reef&st=CLOSED");
  const rows = () => pg.$$eval("#results .row", (rs) => rs.slice(0, 8).map((r) => ({
    name: [...r.querySelectorAll("mark.hit")].map((m) => m.textContent.toLowerCase()),
    comm: [...r.querySelectorAll(".t-c .hit, .row-c .hit")].map((m) => m.textContent),
    status: !!r.querySelector(".t-s.hit, .mark.hit") })));
  const t = await rows();
  check(t.length > 0 && t.every((r) => r.name.includes("reef") && r.comm.length === 1 && /^au$|^gold$/i.test(r.comm[0]) && r.status),
    `table rows mark the matched name part, commodity and status (${t.length} rows; first: ${JSON.stringify(t[0])})`);
  await pg.click('[data-density="list"]'); await pg.waitForTimeout(300);
  const l = await rows();
  check(l.length > 0 && l.every((r) => r.name.includes("reef") && r.comm.length === 1 && r.status), "list rows mark the same");
  await pg.click('[data-density="table"]');
  await pg.click("#results .row"); await pg.waitForSelector("#drawer:not([hidden]) h2");
  const dr = await pg.evaluate(() => ({ name: document.querySelector("#dr-h mark.hit")?.textContent, comm: [...document.querySelectorAll(".dr-comm .hit")].map((x) => x.textContent), status: !!document.querySelector(".dr-meta .mark.hit"), line: document.querySelector(".dr-match")?.textContent.replace(/\s+/g, " ").trim() }));
  check(/reef/i.test(dr.name || "") && dr.comm.join() === "Gold" && dr.status && /^Matched on/.test(dr.line) && /Commodity Gold/.test(dr.line) && /Status Closed/.test(dr.line) && /Name contains “reef”/.test(dr.line),
    `the drawer marks matches in place and says "${dr.line}"`);
  await pg.keyboard.press("Escape");

  // Radius: draw by dragging, live distance, no recount while drawing
  await go("#/?leg=0&v=147.0000,-37.5000,8.00");
  await pg.click("#radius-btn"); await pg.waitForSelector("#pick-hint:not([hidden])");
  const box = await pg.locator("#map").boundingBox(), cx = box.x + box.width / 2, cy = box.y + box.height / 2;
  const before = await pg.evaluate(() => { window.__r0 = window.ama.result(); return true; });
  await pg.mouse.move(cx, cy); await pg.mouse.down(); await pg.mouse.move(cx + 120, cy, { steps: 8 });
  const mid = await pg.evaluate(() => ({ live: (() => { const e = document.querySelector(".r-live"); return e && !e.hidden ? e.textContent : ""; })(), same: window.ama.result() === window.__r0, r: window.ama.state().radius }));
  await pg.mouse.up();
  await pg.waitForFunction(() => window.ama.state().radius && /[?&]r=/.test(location.hash));
  await pg.waitForTimeout(400);
  const want = await pg.evaluate(([a, b]) => { const m = window.amaMap, p = m.unproject(a), q = m.unproject(b), r = Math.PI / 180; const h = Math.sin(((q.lat - p.lat) * r) / 2) ** 2 + Math.cos(p.lat * r) * Math.cos(q.lat * r) * Math.sin(((q.lng - p.lng) * r) / 2) ** 2; return 2 * 6371.0088 * Math.asin(Math.sqrt(h)); }, [[box.width / 2, box.height / 2], [box.width / 2 + 120, box.height / 2]]);
  const r1 = await pg.evaluate(() => ({ r: window.ama.state().radius, sort: window.ama.state().sort, head: document.querySelector("#thead .num").textContent, first: document.querySelector("#results .row .num")?.textContent || "" }));
  check(before && /km/.test(mid.live) && mid.same && !mid.r && Math.abs(r1.r.km - want) / want < 0.02 && r1.sort === "distance" && r1.head === "Dist." && /km|m$/.test(r1.first),
    `press and drag draws a radius (live "${mid.live}", no recount while drawing; ${r1.r.km.toFixed(2)} km for ${want.toFixed(2)} km dragged), in the URL, distance column sorted`);
  // resize by the edge handle, move by the centre handle
  const drag = async (sel, dx, dy) => { const b = await pg.locator(sel).boundingBox(); await pg.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await pg.mouse.down(); await pg.mouse.move(b.x + b.width / 2 + dx, b.y + b.height / 2 + dy, { steps: 6 }); await pg.mouse.up(); await pg.waitForTimeout(500); return pg.evaluate(() => window.ama.state().radius); };
  const r2 = await drag(".r-handle.r-e", 60, 0);
  const r3 = await drag(".r-handle.r-c", -50, 30);
  check(r2.km > r1.r.km * 1.3 && Math.abs(r2.lat - r1.r.lat) < 1e-6 && Math.abs(r3.km - r2.km) < 1e-6 && (Math.abs(r3.lat - r2.lat) > 0.01 || Math.abs(r3.lon - r2.lon) > 0.01) && new RegExp(`r=${r3.lat.toFixed(5)}`).test(await pg.evaluate(() => location.hash)),
    `the edge handle resizes (${r1.r.km.toFixed(1)} -> ${r2.km.toFixed(1)} km) and the centre handle moves it; the URL follows`);
  // Esc clears it; a click with the tool sets only the centre; the km box still works
  await pg.evaluate(() => document.activeElement && document.activeElement.blur());
  await pg.keyboard.press("Escape");
  await pg.waitForFunction(() => !window.ama.state().radius && !/[?&]r=/.test(location.hash), null, { timeout: 5000 }).catch(() => {});
  const cleared = await pg.evaluate(() => !window.ama.state().radius);
  await pg.click("#radius-btn"); await pg.mouse.click(cx - 40, cy + 20);
  await pg.waitForFunction(() => window.ama.state().radius, null, { timeout: 5000 }).catch(() => {});
  const clicked = await pg.evaluate(() => window.ama.state().radius);
  await pg.fill("#rkm", "5"); await pg.press("#rkm", "Enter"); await pg.locator("#rkm").blur();
  await pg.waitForFunction(() => window.ama.state().radius && window.ama.state().radius.km === 5, null, { timeout: 5000 }).catch(() => {});
  check(cleared && clicked && clicked.km === 20 && (await pg.evaluate(() => window.ama.state().radius.km)) === 5, "Esc clears the radius; a plain click sets the centre (20 km); the km box still sets the distance");
  await ctx.close();

  // Touch: hold, then drag, draws; a quick swipe still pans the map.
  const tc = await browser.newContext({ viewport: { width: 1280, height: 900 }, hasTouch: true });
  await tc.addInitScript(() => { try { localStorage.setItem("ama.induction.v1", "1"); } catch { /* storage blocked */ } });
  const tp = await tc.newPage();
  tp.on("pageerror", (e) => errors.push(`touch radius: ${e}`));
  await tp.goto(baseUrl + "#/?leg=0&v=147.0000,-37.5000,8.00");
  await tp.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  const cdp = await tc.newCDPSession(tp);
  const touch = (type, x, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  const tb = await tp.locator("#map").boundingBox(), tx = tb.x + tb.width / 2, ty = tb.y + tb.height / 2;
  await tp.click("#radius-btn");
  const c0 = await tp.evaluate(() => window.amaMap.getCenter().lng);
  await touch("touchStart", tx, ty); for (let k = 1; k <= 6; k++) { await touch("touchMove", tx - k * 20, ty); await tp.waitForTimeout(16); } await touch("touchEnd");
  await tp.waitForTimeout(600);
  const swipe = await tp.evaluate((c) => ({ moved: Math.abs(window.amaMap.getCenter().lng - c) > 0.01, r: window.ama.state().radius }), c0);
  await touch("touchStart", tx, ty); await tp.waitForTimeout(700);
  for (let k = 1; k <= 6; k++) { await touch("touchMove", tx + k * 15, ty); await tp.waitForTimeout(30); }
  await touch("touchEnd");
  await tp.waitForFunction(() => window.ama.state().radius, null, { timeout: 5000 }).catch(() => {});
  const held = await tp.evaluate(() => window.ama.state().radius);
  check(swipe.moved && !swipe.r && held && held.km > 0.5, `touch: a swipe still pans with the tool on; hold then drag draws a radius (${held ? held.km.toFixed(1) + " km" : "none"})`);
  await tc.close();
}

// Status words (owner, 2026-12-13): every status shown is one word from the vocabulary's labels
// (catalog/ontology/site_status.yaml via explore/index.json), never a code; "Legacy" appears nowhere.
async function checkStatusWords(browser, baseUrl, errors) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("ama.induction.v1", "1"); } catch { /* storage blocked */ } });
  const pg = await ctx.newPage();
  pg.on("pageerror", (e) => errors.push(`status words: ${e}`));
  await pg.goto(baseUrl);
  await pg.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  const vocab = await pg.evaluate(async () => (await (await fetch("dossier-ama-assets/data/gold/explore/index.json")).json()).status);
  const words = new Set(vocab.labels);
  const retired = /Legacy|Abandoned & closed|Abandoned and closed/i;   // words the owner retired
  const legacyText = await pg.evaluate((re) => { const r = new RegExp(re, "i"); return r.test(document.body.innerText) || r.test([...document.querySelectorAll("[title], [aria-label]")].map((e) => (e.getAttribute("title") || "") + (e.getAttribute("aria-label") || "")).join(" ")); }, retired.source);
  // Owner rule: nothing source-specific in facets. No facet title, note or value holds a source id,
  // and no note names a region (or a region code) as the reason for coverage; the Region facet's
  // own values are regions, so they are the one exception.
  const facetText = await pg.evaluate(() => {
    const out = [];
    for (const sec of document.querySelectorAll("#facets .fs")) {
      const region = sec.dataset.facet === "admin1";
      for (const e of sec.querySelectorAll(".fs-t, .fs-note")) out.push({ t: e.textContent + " " + (e.getAttribute("title") || ""), note: e.classList.contains("fs-note") });
      if (!region) for (const e of sec.querySelectorAll(".fv")) out.push({ t: e.textContent + " " + (e.getAttribute("title") || ""), note: false });
    }
    for (const e of document.querySelectorAll("#facets > p, #facets .fp-na")) out.push({ t: e.textContent + " " + (e.getAttribute("title") || ""), note: true });
    return out;
  });
  const srcIds = await pg.evaluate(async () => Object.keys(await (await fetch("dossier-ama-assets/data/gold/sources.json")).json()));
  const regionWords = await pg.evaluate(async () => (await (await fetch("dossier-ama-assets/data/gold/regions.json")).json()).regions.flatMap((r) => [r.code, r.name, r.code.split("-").pop()]).filter(Boolean));
  const esc = (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const leaks = facetText.flatMap(({ t, note }) => [...srcIds.filter((id) => t.includes(id)), ...(note ? regionWords.filter((w) => new RegExp(`(^|[^A-Za-z0-9])${esc(w)}([^A-Za-z0-9]|$)`).test(t)) : [])]);
  check(facetText.length > 20 && srcIds.length > 5 && leaks.length === 0, `no facet title, note or value names a source, and no facet note names a region (${facetText.length} texts checked) ${[...new Set(leaks)].join(", ")}`);
  const groupShown = await pg.evaluate(() => [document.querySelector("#legacy-switch .switch-l")?.textContent.trim(), [...document.querySelectorAll("#chips .chip-l")].map((e) => e.textContent.trim())]);
  // every status: show them all, with a mothballed site in the table and the drawer
  await pg.evaluate(() => { location.hash = "#/?leg=0&st=CARE_MAINTENANCE,CLOSED"; });
  await pg.waitForFunction(() => window.ama.state().status.length === 2 && window.ama.result());
  await pg.waitForTimeout(400);
  await pg.evaluate(() => { const m = document.querySelector("#status-more"); if (m) m.hidden = false; });
  await pg.click("#results .row"); await pg.waitForSelector("#drawer:not([hidden]) h2");
  const seen = await pg.evaluate(() => ({
    facet: [...document.querySelectorAll('#facets .fv[data-f="status"] .fv-l')].map((e) => e.textContent.trim()),
    legend: [...document.querySelectorAll(".legend .mark")].map((e) => e.textContent.trim()).filter((t) => t !== "Other"),
    row: [...document.querySelectorAll("#results .row .t-s, #results .row .mark")].map((e) => e.textContent.trim()),
    drawer: [...document.querySelectorAll("#drawer .dr-meta .mark")].map((e) => e.textContent.trim()),
    codes: /\b[A-Z]{3,}_[A-Z_]+\b|\bCARE_MAINTENANCE\b/.test(document.body.innerText),
  }));
  const all = [...seen.facet, ...seen.legend, ...seen.row, ...seen.drawer];
  const bad = all.filter((w) => !words.has(w));
  check(/^[A-Z][a-z]+$/.test(vocab.group.label) && groupShown[0] === vocab.group.label && groupShown[1].includes(vocab.group.label),
    `the status group is one word from the vocabulary ("${vocab.group.label}") on its toggle and chip`);
  check(vocab.labels.length === 9 && vocab.labels.every((w) => /^[A-Z][a-z]+$/.test(w)) && seen.facet.length === 9 && seen.row.length > 0 && seen.drawer.length === 1 && bad.length === 0 && !seen.codes && !legacyText,
    `every status shown (facet, legend, table, drawer) is one word from the vocabulary (${vocab.labels.join(", ")}); no code, and neither "Legacy" nor "Abandoned & closed" on the page ${bad.join(", ")}`);
  await ctx.close();
}

async function run(label, baseUrl, opts = {}) {
  console.log(`\n== ${label}: ${baseUrl}`);
  const browser = await launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [], failed = [];
  // config.json is optional (site/ has none and means MapLibre), so its 404 is expected, in the
  // network log and as the browser's console line. Nothing else is exempt.
  const isOptionalConfig = (u) => new URL(u, baseUrl).pathname.endsWith("/config.json");
  const isApp = (u) => u.startsWith(new URL(baseUrl).origin + "/");   // every request to the page's own origin
  page.on("console", async (m) => {
    if (m.type() !== "error" || (/\b404\b/.test(m.text()) && isOptionalConfig(m.location().url || "x:/"))) return;
    const l = m.location();
    // arguments (an Error object prints as just its name in text()) help to find the cause
    const args = await Promise.all(m.args().map((a) => a.evaluate((v) => (v instanceof Error ? `${v.name}: ${v.message}` : typeof v === "object" ? JSON.stringify(v, Object.getOwnPropertyNames(v || {})).slice(0, 300) : String(v))).catch(() => "?")));
    errors.push(`${m.text()} [${l.url}:${l.lineNumber}] args=${args.join(" ; ")}`);
  });
  const mapboxHits = [], mapboxDenied = [];   // requests to *.mapbox.com, and any answered 401/403
  page.on("request", (r) => { if (MAPBOX_HOST.test(new URL(r.url()).hostname)) mapboxHits.push(new URL(r.url()).hostname); });
  page.on("pageerror", (e) => errors.push(`${e} name=${e && e.name} message=${e && e.message} stack=${String(e && e.stack).split("\n").slice(0, 4).join(" / ")}`));
  // The test reloads or changes route itself. Requests still in flight at that moment are
  // aborted by the browser (net::ERR_ABORTED), and the data requests come from DuckDB's worker
  // and are reported late, so they cannot be matched one by one. That is the test's own doing,
  // not an app failure, so net::ERR_ABORTED is ignored only inside the window that starts when
  // the test begins a navigation (route change or reload) and ends when the page is ready again.
  // Every other error, and every abort outside that window, still counts.
  let navigating = false;
  page.on("requestfailed", (r) => {
    const err = r.failure()?.errorText;
    // Only requests to the app count, as in the response check below. Third-party requests
    // (OpenStreetMap tiles, which MapLibre cancels itself when the view moves) are not app
    // failures; a CDN library that failed to load would already break the load and count checks.
    // Every same-origin failure stays fatal.
    if (!isApp(r.url())) return;
    if (isOptionalConfig(r.url())) return;   // optional file; the app reads it once and moves on
    if (err === "net::ERR_ABORTED" && navigating) return;
    failed.push(`${r.url()} ${err}`);
  });
  page.on("response", (r) => {
    if (MAPBOX_HOST.test(new URL(r.url()).hostname) && (r.status() === 401 || r.status() === 403)) mapboxDenied.push(r.status());
    if (r.status() >= 400 && isApp(r.url()) && !(r.status() === 404 && isOptionalConfig(r.url()))) failed.push(`${r.status()} ${r.url()}`);
  });
  const ready = () => page.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  // Let the app finish loading its data (site count shown where there is one, and no request
  // in flight) before the test navigates away, so it does not abort its own requests.
  const settle = async () => {
    await ready();
    if (await page.isVisible("#count")) await page.waitForFunction(() => Number(document.querySelector("#count").dataset.count) > 0, null, { timeout: 120000 });
    await page.waitForLoadState("networkidle", { timeout: 120000 });
  };
  // Begin a test-driven navigation: let the app finish loading first, then open the window.
  const markInflight = async () => { await settle(); navigating = true; };
  const reload = async () => { await markInflight(); await page.reload(); await ready(); await page.waitForLoadState("networkidle", { timeout: 120000 }); navigating = false; };
  const count = () => page.$eval("#count", (e) => Number(e.dataset.count));

  await page.goto(baseUrl);
  // First run: the site induction opens once, over a map that is already loading.
  await page.waitForSelector("dialog#induction[open]", { timeout: 30000 }).catch(() => {});
  check(await page.isVisible("dialog#induction[open]") && /Site induction/.test(await page.textContent("dialog#induction")) && /Built by Buck and John c\/o QLD Abandoned Mines/.test(await page.textContent("dialog#induction")),
    "site induction shows on the first visit, with the credit");
  if (await page.isVisible("#ind-ok")) await page.click("#ind-ok");
  await ready();
  await page.waitForFunction(() => Number(document.querySelector("#count").dataset.count) > 0, null, { timeout: 60000 });
  const n0 = await count();
  check(n0 > 0, `atlas loads with ${n0} sites`);
  check(await page.isVisible(".notice.top"), "safety notice visible on atlas");
  await checkOpening(page);
  if (opts.mapboxPass) {   // extra pass: the same opening checks, with Mapbox as the library
    const lib = await page.evaluate(() => document.body.dataset.map);
    check(mapboxHits.length > 0 || lib !== "mapbox", "Mapbox mode requests Mapbox hosts");
    if (lib === "mapbox") {
      check(true, "map library in use is Mapbox GL JS");
      // A URL-restricted token is refused tiles on 127.0.0.1 (403): origin restriction, not a code
      // failure. Only those Mapbox 401/403 lines are set aside, and said so; any other error fails.
      // Mapbox GL JS also logs its own failed tile fetch (an empty-message Error raised inside
      // mapbox-gl.js); that follows from the same refusal and is set aside only when one happened.
      const ownLog = (e) => mapboxDenied.length > 0 && /\[https:\/\/api\.mapbox\.com\/mapbox-gl-js\/[^\]]*mapbox-gl\.js:\d+\] args=Error:\s*(\|[^|]*)?$/.test(e);
      const refused = errors.filter((e) => (/status of 40[13]/.test(e) && /api\.mapbox\.com/.test(e)) || ownLog(e));
      const other = errors.filter((e) => !refused.includes(e));
      if (refused.length) console.log(`note: ${refused.length} Mapbox 401/403 console error(s) set aside: token not valid for the test origin 127.0.0.1`);
      check(other.length === 0, `no console errors ${other.slice(0, 3).join(" | ")}`);
      // The pen-plot basemap on the real style: the layers exist and show at the zooms they should.
      const bm = await page.evaluate(async () => {
        const m = window.amaMap, ids = m.getStyle().layers.map((l) => l.id);
        const vis = (id) => !!m.getLayer(id) && m.getLayoutProperty(id, "visibility") !== "none";
        const zr = (id) => (m.getLayer(id) ? [m.getLayer(id).minzoom ?? 0, m.getLayer(id).maxzoom ?? 24] : null);
        const showsAt = (id, z) => { const r = zr(id); return vis(id) && r && z >= r[0] && z < r[1]; };
        const out = { order: ids.indexOf("plot-water") < ids.indexOf("dots") && ids.indexOf("plot-contour-label") < ids.indexOf("dots") && ids.slice(-1)[0] === "radius-centre" };
        for (const [id, z, want] of [["admin-0-boundary", 3, true], ["admin-1-boundary", 5, true], ["plot-water", 3, true], ["road-simple", 8, true], ["settlement-major-label", 5, true], ["settlement-minor-label", 9, true], ["state-label", 4, false], ["state-label", 6, true], ["road-label-simple", 10, false], ["road-label-simple", 13, true], ["plot-contour", 10, false], ["plot-contour", 12, true], ["plot-contour-fine", 11.5, false], ["plot-contour-fine", 12.5, true], ["plot-contour-label", 13, true], ["poi-label", 15, false]])
          out[`${id}@${z}`] = showsAt(id, z) === want;
        return out;
      });
      const wrong = Object.entries(bm).filter(([, ok]) => !ok).map(([k]) => k);
      check(wrong.length === 0, `Mapbox basemap layers: borders, coast, roads, places, region names above the entry zoom, road names from 12, contours from 11; our points on top ${wrong.join(", ")}`);
      check(await page.isVisible("#contours"), "Mapbox mode shows the Contours toggle");
    } else if (mapboxDenied.length) {   // a URL-restricted token is refused on 127.0.0.1: not a code failure, but say so loudly
      console.log(`SKIP Mapbox pass: Mapbox answered ${[...new Set(mapboxDenied)].join("/")} for this origin (token invalid or URL-restricted) and the app fell back to MapLibre`);
    } else check(false, `Mapbox pass ran on "${lib}", not Mapbox`);
    await browser.close();
    return;
  }
  await settle();
  const rail = await page.$eval("#rail", (r) => [r.scrollHeight, r.clientHeight]);
  check(rail[0] <= rail[1] + 1, `filter panel fits without scrolling at 1280x900 (${rail[0]} of ${rail[1]} px)`);
  const outside = await page.evaluate(() => !!document.querySelector('#crumbs a[href="#/outside"]') && !document.querySelector('#crumbs a[href="#/outside"]').offsetParent);
  check(outside, "sites outside catalogued countries are offered only as an explicit choice (a link in the area menu, not in the map)");

  // The status group (was "Legacy only"; one word from the vocabulary, renamed by the owner) is a
  // default chip; removing it shows every status (was the "view" select).
  const group = await page.evaluate(async () => (await (await fetch("dossier-ama-assets/data/gold/explore/index.json")).json()).status.group.label);
  await page.click(`#chips .chip-x[aria-label="Remove ${group}"]`);
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) > n, n0);
  const n1 = await count();
  check(n1 > n0 && /leg=0/.test(page.url()), `removing "${group}" changes count (${n0} -> ${n1}) and URL`);
  // the region with the most sites (a small one may hold none of what later checks look for)
  const opt = await page.$$eval('#facets .fv[data-f="admin1"]', (bs) => bs.sort((a, b) => Number(b.querySelector(".fv-n").textContent.replace(/[^0-9]/g, "")) - Number(a.querySelector(".fv-n").textContent.replace(/[^0-9]/g, "")))[0].dataset.v);
  await page.click(`#facets .fv[data-f="admin1"][data-v="${opt}"]`);
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) < n, n1);
  const n2 = await count();
  check(n2 < n1 && page.url().includes("a1="), `state ${opt} narrows count (${n1} -> ${n2}) and URL`);

  // "+ Filter" finds a value in any facet; the commodity editor excludes with its switch.
  await page.click("#add-filter");
  await page.fill(".menu-pop .mp-q", "alluvial");
  await page.keyboard.press("Enter");
  await page.waitForFunction((n) => /[?&]k=alluvial/.test(location.hash) && Number(document.querySelector("#count").dataset.count) !== n, n2, { timeout: 15000 }).catch(() => {});
  const nK = await count();
  check(nK > 0 && nK < n2, `"+ Filter" search adds Type: Alluvial (${n2} -> ${nK})`);
  await page.click('#chips .chip-b[data-edit="kind"]').catch(() => {});
  await page.evaluate(() => document.querySelector("#facets .bar-more[data-edit]").click());
  await page.waitForSelector(".pop.editor:not([hidden]) .ed-i");
  await page.click('.pop.editor [data-mode="exclude"]');
  await page.click('.pop.editor .ed-i[data-v="AU"]');
  const excluded = await page.waitForFunction(() => /[?&]cx=AU/.test(location.hash) && /not Gold/.test(document.querySelector("#chips").textContent), null, { timeout: 15000 }).then(() => true, () => false);
  check(excluded, "commodity editor excludes a value; the chip reads it as a sentence");
  await page.keyboard.press("Escape");

  // Live counts: each count shown equals a brute-force count over the facet file in the page,
  // under several facets at once (OR within a facet, AND between, exclusions AND NOT).
  await page.evaluate(() => { location.hash = "#/?a1=AU-SA,AU-NSW&c=AU,CU&cx=FE&y=1850-1950&leg=0"; });
  await page.waitForFunction(() => document.body.dataset.ready === "1" && window.ama.state().cExc.includes("FE") && window.ama.result() && window.ama.result().total >= 0);
  await page.waitForTimeout(400);
  const brute = await page.evaluate(() => {
    const { X, meta } = window.ama, s = window.ama.state();
    const codes = meta.commodity.values.map((v) => v.code);
    const has = (i, set) => { for (let k = X.coff[i]; k < X.coff[i + 1]; k++) if (set.includes(codes[X.cval[k]])) return true; return false; };
    const pass = {
      legacy: (i) => !s.legacy || X.legacy[i] === 1,
      status: (i) => !s.status.length || s.status.includes(meta.status.values[X.status[i]]),
      admin1: (i) => !s.admin1.length || s.admin1.includes(meta.admin1.values[X.admin1[i]] ?? "_none"),
      commodity: (i) => (!s.cInc.length || has(i, s.cInc)) && !has(i, s.cExc),
      year: (i) => !s.year || (X.year[i] > 0 && X.year[i] >= s.year[0] && X.year[i] <= s.year[1]),
    };
    const others = (skip) => (i) => Object.entries(pass).every(([k, f]) => k === skip || f(i));
    const N = X.lat.length;
    let total = 0, gold = 0, closed = 0, nsw = 0, deep = 0, deepNone = 0;
    const di = meta.depth.values.indexOf("ge30"), dn = meta.depth.values.indexOf(null), gi = codes.indexOf("AU"), ci = meta.status.values.indexOf("CLOSED"), ni = meta.admin1.values.indexOf("AU-NSW");
    for (let i = 0; i < N; i++) {
      if (others(null)(i)) { total++; if (X.depth[i] === di) deep++; if (X.depth[i] === dn) deepNone++; }
      if (others("commodity")(i)) for (let k = X.coff[i]; k < X.coff[i + 1]; k++) if (X.cval[k] === gi) gold++;
      if (others("status")(i) && X.status[i] === ci) closed++;
      if (others("admin1")(i) && X.admin1[i] === ni) nsw++;
    }
    const shown = (sel) => Number(document.querySelector(sel).textContent.replace(/[^0-9]/g, ""));
    return { total, gold, closed, nsw, deep, deepNone, shownDeep: shown('#facets .fv[data-f="depth"][data-v="ge30"] .fv-n'), shownDeepNone: shown('#facets .fv[data-f="depth"][data-v="none"] .fv-n'), shownTotal: Number(document.querySelector("#count").dataset.count),
      shownGold: shown('#facets .fv[data-f="commodity"][data-v="AU"] .fv-n'), shownClosed: shown('#facets .fv[data-f="status"][data-v="CLOSED"] .fv-n'), shownNsw: shown('#facets .fv[data-f="admin1"][data-v="AU-NSW"] .fv-n') };
  });
  check(brute.total === brute.shownTotal && brute.gold === brute.shownGold && brute.closed === brute.shownClosed && brute.nsw === brute.shownNsw && brute.total > 0,
    `facet counts equal a brute-force count in the page (total ${brute.shownTotal}/${brute.total}, Gold ${brute.shownGold}/${brute.gold}, Closed ${brute.shownClosed}/${brute.closed}, NSW ${brute.shownNsw}/${brute.nsw})`);
  const depthText = await page.$eval('#facets [data-facet="depth"]', (e) => e.textContent + " " + e.title + " " + [...e.querySelectorAll("[title]")].map((x) => x.title).join(" "));
  const nameless = await page.evaluate((t) => { const m = window.ama.meta; return ![...m.admin1.values, ...m.admin1.names].filter(Boolean).some((w) => new RegExp(`(^|[^A-Za-z0-9])${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^A-Za-z0-9]|$)`).test(t)) && !/\bau_[a-z_]+\b/.test(t); }, depthText);
  check(nameless, "Depth facet text names no region, state code or source id");
  check(brute.deepNone > 0 && brute.deep === brute.shownDeep && brute.deepNone === brute.shownDeepNone, `Depth facet counts equal a brute-force count over the facet file (30 m and more ${brute.shownDeep}/${brute.deep}, Unknown ${brute.shownDeepNone}/${brute.deepNone})`);

  // Facet update budget: toggle a value several times and read the measured round trip. Measured
  // once the background query engine has finished loading, so the figure is the explorer's own
  // (on a two-core CI runner the engine's start-up competes for CPU).
  await page.waitForFunction(() => document.body.dataset.dbReady === "1", null, { timeout: 120000 });
  // Method: two untimed warm-up toggles (first use of each code path, JIT and the typed-array caches), then the
  // median of nine timed toggles, each read after the map has settled. The budget is unchanged: median under 100 ms.
  // (One timed toggle can land on a busy shared runner; the median of nine does not move for one such outlier.)
  const times = [];
  const vals = await page.$$eval('#facets .fv[data-f="commodity"]', (b) => b.map((x) => x.dataset.v).filter((v) => v !== "AU" && v !== "CU").slice(0, 3));
  const toggles = [vals[0], vals[1], vals[0], vals[1], vals[2], vals[2], vals[0], vals[0], vals[1], vals[1], vals[2]];
  for (const [i, v] of toggles.entries()) {
    const before = await page.evaluate(() => window.ama.result());
    await page.click(`#facets .fv[data-f="commodity"][data-v="${v}"]`, { force: true }).catch(async () => { await page.evaluate((x) => document.querySelector(`#facets .fv[data-f="commodity"][data-v="${x}"]`).click(), v); });
    await page.waitForFunction((b) => window.ama.result() !== b, before).catch(() => {});
    const ms = Number(await page.evaluate(() => document.body.dataset.facetMs));
    if (i >= 2) times.push(ms);
    // let the map finish redrawing before the next toggle, so each update is measured on its own
    // (on a two-core runner an overlapping 136k-point redraw would be counted against the facets)
    await page.waitForFunction(() => window.amaMap.loaded() && !window.amaMap.isMoving(), null, { timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(300);
  }
  times.sort((a, b) => a - b);
  const median = times[times.length >> 1];
  check(median > 0 && median < 100, `facet update under 100 ms for ${await page.evaluate(() => window.ama.X.lat.length)} sites (median ${median} ms, all ${times.join(", ")} ms)`);

  // Reload restores the same state from the URL: filters, sort, selection and map view.
  await page.evaluate(() => { location.hash = "#/?a1=AU-SA&c=AU,CU&y=1840-1900&sort=year&v=138.6000,-34.0000,6.00"; });
  await page.waitForFunction(() => window.ama.state().sort === "year" && window.ama.result());
  await page.waitForTimeout(600);
  const rowId = await page.$eval("#results .row", (r) => r.dataset.id);
  await page.click(`#results .row[data-id="${rowId}"]`);
  await page.waitForSelector("#drawer:not([hidden]) h2");
  const snap = () => page.evaluate(() => { const s = window.ama.state(), c = window.amaMap.getCenter(); return { key: JSON.stringify([s.legacy, s.status, s.admin1, s.cInc, s.cExc, s.year, s.sort, s.sel]), count: Number(document.querySelector("#count").dataset.count), lon: c.lng, lat: c.lat, zoom: window.amaMap.getZoom(), drawer: document.querySelector("#drawer h2")?.textContent || "" }; });
  const s1 = await snap();
  await reload();
  await page.waitForSelector("#drawer:not([hidden]) h2");
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) === n, s1.count);
  const s2 = await snap();
  check(s1.key === s2.key && s1.count === s2.count && s1.drawer === s2.drawer && Math.abs(s1.lon - s2.lon) < 0.01 && Math.abs(s1.lat - s2.lat) < 0.01 && Math.abs(s1.zoom - s2.zoom) < 0.05,
    `reload restores filters, sort, selected site "${s2.drawer}" and map view from the URL`);
  check(!(await page.isVisible("dialog#induction[open]")), "site induction does not show again on this device");

  // The drawer opens over the results: the map stays, same canvas, same size (no layout shift).
  await page.keyboard.press("Escape");
  await page.waitForSelector("#drawer", { state: "hidden" });
  const mapBefore = await page.evaluate(() => { const c = window.amaMap.getCanvas(); c.dataset.probe = "1"; const r = document.querySelector("#map").getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; });
  await page.click("#results .row");
  await page.waitForSelector("#drawer:not([hidden]) h2");
  const mapAfter = await page.evaluate(() => { const r = document.querySelector("#map").getBoundingClientRect(); return { rect: [r.x, r.y, r.width, r.height], same: window.amaMap.getCanvas().dataset.probe === "1" && document.querySelector("#map canvas").dataset.probe === "1", visible: !!document.querySelector("#map").offsetParent }; });
  check(mapAfter.same && mapAfter.visible && JSON.stringify(mapAfter.rect) === JSON.stringify(mapBefore), "site drawer opens without replacing or moving the map");
  const tabs = await page.$$eval("#drawer [role=tab]", (t) => t.map((x) => x.textContent.trim().split(/\s/)[0]));
  check(tabs.join() === "Summary,Sources,Nearby", `drawer has Summary, Sources and Nearby tabs (${tabs.join(", ")})`);
  await page.click('#drawer [data-tab="sources"]');
  await page.waitForSelector("#tp-sources .src", { timeout: 120000 });
  check(/CC-BY-4\.0|CC BY/.test(await page.textContent("#tp-sources")), "drawer Sources tab lists member records with licence and attribution");
  await page.keyboard.press("Escape");
  check(await page.isHidden("#drawer"), "Esc closes the drawer");
  await page.keyboard.press("/");
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === "q"), '"/" focuses the search box');

  // the search box reads a filter typed in words; the legend filters; theme; shortcuts
  {
    const count = () => page.$eval("#count", (e) => +e.dataset.count);
    const hash0 = await page.evaluate(() => location.hash), count0 = await count();
    await page.waitForSelector("#jump-list .jl-ex");
    const ex = await page.$$eval("#jump-list .jl-ex", (e) => e.map((x) => x.textContent));
    check(ex.length >= 2, `the empty search box offers example filters written from the data (${ex.length})`);
    await page.fill("#q", ex[0]);
    await page.waitForFunction(() => /\d/.test(document.querySelector("#jump-list .jl-i.smart .jl-a")?.textContent || ""));
    const said = await page.$eval("#jump-list .jl-i.smart .jl-l", (e) => e.textContent);
    const promised = await page.$eval("#jump-list .jl-i.smart .jl-a", (e) => +e.textContent.replace(/\D/g, ""));
    await page.keyboard.press("Enter");
    await page.waitForFunction((k) => +document.getElementById("count").dataset.count === k, promised);
    const s1 = await page.evaluate(() => window.ama.state());
    check(promised > 0 && s1.status.length === 1 && s1.cInc.length === 1 && s1.admin1.length === 1,
      `"${ex[0]}" is read as a status, a commodity and a region ("${said}"), and gives the count it promised (${promised})`);
    // the legend: the chosen status is pressed, and clicking it lifts that filter
    const pressed = await page.$eval(`#legend .lg[data-st="${s1.status[0]}"]`, (e) => e.getAttribute("aria-pressed"));
    await page.click(`#legend .lg[data-st="${s1.status[0]}"]`);
    await page.waitForFunction(() => window.ama.state().status.length === 0);
    const s2 = await page.evaluate(() => window.ama.state());
    check(pressed === "true" && s2.status.length === 0 && /\d/.test(await page.textContent("#legend .lg-n")), "the legend shows live counts and each status in it is a filter toggle");
    await page.evaluate((h) => { location.hash = h || "#/"; }, hash0);
    await page.waitForFunction((k) => +document.getElementById("count").dataset.count === k, count0);
    await page.click("#fit-btn");   // the filter moved the map; the checks below read the list
    await page.waitForSelector("#results .row");
    // theme: light until the reader picks dark; the choice is kept on the device
    const paper = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const light = await paper();
    await page.click("#theme");
    const dark = await paper();
    const kept = await page.evaluate(() => [document.documentElement.dataset.theme, localStorage.getItem("ama.theme")].join());
    await page.click("#theme");
    check(light !== dark && kept === "dark,dark" && (await paper()) === light, "the theme toggle switches light and dark and remembers the choice");
    await page.evaluate(() => localStorage.removeItem("ama.theme"));
    await page.keyboard.press("?");
    check(await page.evaluate(() => document.getElementById("help").open), '"?" lists the keyboard shortcuts');
    await page.keyboard.press("Escape");
    check(await page.evaluate(() => !document.getElementById("help").open), "Esc closes the shortcuts list");
  }

  // a real ama_id, read from the data through the page's own list
  const id = await page.$eval("#results .row", (r) => r.dataset.id);
  await markInflight();
  await page.evaluate((i) => { location.hash = `#/site/${i}`; }, id);
  await reload(); await ready();
  await page.waitForSelector("#page[data-ready='1'] h1");
  const h1 = await page.$eval("#page h1", (e) => e.textContent);
  const body = await page.textContent("#page");
  check(body.includes(id) && (await page.$$("#page table tbody tr")).length > 0 && !/not found/i.test(h1), `deep link #/site/${id} opens "${h1}" with member rows`);
  check(body.includes("Required attribution") && /CC-BY-4\.0/.test(body), "site page shows licence and attribution");
  check(await page.isVisible(".notice.top"), "safety notice visible on site page");

  for (const [hash, heading, needle] of [["sources", "Licences and sources", "Geological Survey of NSW"], ["data", "Data", "site_members.parquet"], ["about", "About this atlas", "Known gaps"]]) {
    await markInflight();
    await page.evaluate((h) => { location.hash = `#/${h}`; }, hash);
    await reload(); await ready();
    await page.waitForFunction((h) => document.querySelector("#page h1")?.textContent === h, heading);
    check((await page.textContent("#page")).includes(needle), `#/${hash} renders "${heading}" with real data ("${needle}")`);
    check(await page.isVisible(".notice.top"), `safety notice visible on #/${hash}`);
  }
  await markInflight();
  await page.evaluate(() => { location.hash = "#/sources"; });
  await reload(); await ready();
  await page.waitForSelector("#page .card");
  check((await page.$$("#page .card")).length >= 7 && (await page.$$("#page .card table tbody tr")).length > 20, "sources page lists every source with status maps");

  await checkLight(browser, baseUrl, errors);
  await checkPanels(browser, baseUrl, errors);
  await checkMatchAndRadius(browser, baseUrl, errors);
  await checkStatusWords(browser, baseUrl, errors);
  await checkSiteLabels(browser, baseUrl, errors);

  // Phone: the map fills the screen, filters and results are sheets, the drawer a full sheet;
  // nothing may scroll sideways in any of those states.
  {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
    const ph = await ctx.newPage();
    ph.on("pageerror", (e) => errors.push(`phone: ${e}`));
    await ph.goto(baseUrl + "#/?a1=AU-QLD");
    await ph.waitForSelector("dialog#induction[open]");
    await ph.click("#ind-ok");
    await ph.waitForSelector("body[data-ready='1']", { timeout: 120000 });
    const wide = () => ph.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    const w = [await wide()];
    await ph.click('[data-sheet-btn="facets"]'); await ph.waitForSelector("#rail", { state: "visible" }); w.push(await wide());
    await ph.click('[data-sheet-btn="results"]'); await ph.waitForSelector("#results .row"); w.push(await wide());
    await ph.click("#results .row"); await ph.waitForSelector("#drawer:not([hidden]) h2"); w.push(await wide());
    const full = await ph.evaluate(() => { const r = document.querySelector("#drawer").getBoundingClientRect(); return r.height >= window.innerHeight * 0.9; });
    check(w.every((x) => x <= 0) && full, `phone 390x844: no horizontal scroll (map, filters sheet, results sheet, drawer: ${w.join(", ")}); drawer is full height`);
    await ctx.close();
  }

  check(errors.length === 0, `no console errors ${errors.slice(0, 3).join(" | ")}`);
  check(failed.length === 0, `no failed requests to the app ${failed.slice(0, 3).join(" | ")}`);
  check(await page.evaluate(() => document.body.dataset.map) === "maplibre", "no token: the map library is MapLibre");
  check(mapboxHits.length === 0, `no token: no request to any mapbox.com host ${[...new Set(mapboxHits)].join(", ")}`);
  await browser.close();
}

// The landing page and the old-link forwarding (docs/SPEC-APP.md section 4, acceptance 2). The
// landing page is prerendered, so it is checked with JavaScript off first: everything a visitor
// needs is in the file. Then with JavaScript on: old hashes and plain queries reach the explorer.
async function checkLanding(browser, origin) {
  const reg = JSON.parse(fs.readFileSync(path.join(root, "data/gold/regions.json"), "utf8"));
  const total = reg.countries.reduce((a, c) => a + c.sites, 0).toLocaleString("en-AU");
  const noJs = await browser.newContext({ javaScriptEnabled: false });
  const pg = await noJs.newPage();
  const resp = await pg.goto(`${origin}/dossier-ama`);
  const html = await pg.content();
  const links = await pg.$$eval("a[href]", (a) => a.map((x) => x.getAttribute("href")));
  check(resp.status() === 200 && /Abandoned Mines Atlas/.test(await pg.title()) && await pg.textContent("h1") === "Abandoned Mines Atlas",
    "landing page, JavaScript off: 200, title and heading");
  check((await pg.textContent(".stats")).includes(total), `landing page, JavaScript off: shows the live site count (${total})`);
  const slug = (n) => n.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const regionLinks = links.filter((h) => reg.regions.some((r) => h === `/dossier-ama-${slug(r.name)}`));
  check(regionLinks.length === reg.regions.length,
    `landing page, JavaScript off: a link to a region page for each of ${reg.regions.length} regions`);
  // a region page: static, complete without JavaScript, up to the landing page and into the explorer
  const q = reg.regions.find((r) => r.code === "AU-QLD");
  const rp = await noJs.newPage();
  const rr = await rp.goto(`${origin}/dossier-ama-${slug(q.name)}`);
  const rlinks = await rp.$$eval("a[href]", (a) => a.map((x) => x.getAttribute("href")));
  check(rr.status() === 200 && await rp.textContent("h1") === `Mine sites in ${q.name}` && (await rp.textContent("body")).includes(q.sites.toLocaleString("en-AU")),
    "region page, JavaScript off: 200, heading and the site count");
  check(rlinks.includes("/dossier-ama-explore?a1=AU-QLD&leg=0") && rlinks.includes("/dossier-ama") && await rp.getAttribute('link[rel="canonical"]', "href") === `https://drksci.com/dossier-ama-${slug(q.name)}`,
    "region page: 'Open in the explorer' carries its region, a link up to the atlas, canonical on drksci.com");
  check(await rp.$$eval('script[type="application/ld+json"]', (s) => s.every((x) => JSON.parse(x.textContent)["@graph"].some((g) => g["@type"] === "BreadcrumbList"))),
    "region page: JSON-LD parses and has a BreadcrumbList");
  const miss = await rp.goto(`${origin}/dossier-ama-no-such-page`);
  check(miss.status() === 404, "an unknown slug is a 404");
  check(/Old mine workings are dangerous/.test(await pg.textContent(".notice")) && links.includes("/dossier-ama-explore"),
    "landing page, JavaScript off: safety line and 'Open the explorer' link");
  check(!links.some((h) => h.includes("/dossier-ama/")) && !/\/dossier-ama\/["'#?]/.test(html),
    "landing page has no link into the old /dossier-ama/ path");
  check(await pg.getAttribute('link[rel="canonical"]', "href") === "https://drksci.com/dossier-ama", "landing page canonical has no trailing slash");
  await noJs.close();

  // JavaScript on: forwarding. (A navigation the test starts itself, so aborted loads are expected.)
  const ctx = await browser.newContext();
  await ctx.addInitScript(() => { try { localStorage.setItem("ama.induction.v1", "1"); } catch { /* storage blocked */ } });
  const p = await ctx.newPage();
  const forwarded = async (from) => {
    await p.goto(`${origin}${from}`);
    await p.waitForURL((u) => u.pathname === "/dossier-ama-explore", { timeout: 15000 });
    return new URL(p.url());
  };
  let u = await forwarded("/dossier-ama#/site/AMA-ABCDEFGHIJ");
  // the explorer's own start-up moves the query into its #/ state at once, so look at both
  check(u.search === "?sel=AMA-ABCDEFGHIJ" || u.hash === "#/?sel=AMA-ABCDEFGHIJ", `old #/site/<id> link forwards to /dossier-ama-explore?sel=<id> (${u.pathname}${u.search}${u.hash})`);
  u = await forwarded("/dossier-ama#/?a1=AU-QLD&leg=0");
  check(u.search === "?a1=AU-QLD&leg=0" || u.hash.startsWith("#/?a1=AU-QLD"), `old #/?... link forwards with its query (${u.pathname}${u.search}${u.hash})`);
  await p.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  await p.waitForFunction(() => window.ama.result() && Number(document.querySelector("#count").dataset.count) > 0, null, { timeout: 120000 });
  const st = await p.evaluate(() => window.ama.state());
  check(JSON.stringify(st.admin1) === '["AU-QLD"]' && st.legacy === false && new URL(p.url()).hash.startsWith("#/?"),
    "explorer reached from a forwarded link has its state (region AU-QLD, every status); the query moved into the hash");
  u = await forwarded("/dossier-ama#/sources");
  check(u.hash === "#/sources", `old #/sources link forwards to the explorer's own page (${u.pathname}${u.hash})`);
  await ctx.close();
}

// The built app: apps/web/dist/client, served as Cloudflare serves it. Rebuilt here every run (it
// takes seconds and a stale copy of site/ would test the wrong thing); CI builds it in an earlier
// step and sets AMA_SMOKE_PREBUILT=1.
const dist = path.join(root, "apps/web/dist/client");
if (process.env.AMA_SMOKE_PREBUILT !== "1") {
  const web = path.join(root, "apps/web");
  const sh = (cmd, args, cwd = root) => execFileSync(cmd, args, { cwd, stdio: "inherit" });
  sh("uv", ["run", "python", "-m", "ama.pages"]);
  if (!fs.existsSync(path.join(web, "node_modules"))) sh("npm", ["ci"], web);
  sh("npm", ["run", "build"], web);
}
if (!fs.existsSync(path.join(dist, "dossier-ama-explore.html"))) throw new Error("apps/web/dist/client is missing: run python -m ama.pages, then npm run build in apps/web");

const dev = await serve(path.join(root, "site"), {}, { "/dossier-ama-assets/data/": path.join(root, "data") + "/" });
await run("site/", `http://127.0.0.1:${dev.address().port}/`);
dev.close();

const built = await serve(dist);
{
  const browser = await launch();
  await checkLanding(browser, `http://127.0.0.1:${built.address().port}`);
  await browser.close();
}
await run("built app (explorer at /dossier-ama-explore)", `http://127.0.0.1:${built.address().port}/dossier-ama-explore`);
built.close();

// Extra pass in Mapbox mode, only where a public token is supplied (never needed for forks or local runs).
if (TOKEN) {
  const mb = await serve(path.join(root, "site"), { "/dossier-ama-assets/explore/config.json": JSON.stringify({ map: "mapbox", mapboxToken: TOKEN }) }, { "/dossier-ama-assets/data/": path.join(root, "data") + "/" });
  await run("site/ in Mapbox mode (MAPBOX_PUBLIC_TOKEN set)", `http://127.0.0.1:${mb.address().port}/`, { mapboxPass: true });
  mb.close();
} else console.log("\nMapbox pass skipped: MAPBOX_PUBLIC_TOKEN is not set");

console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
