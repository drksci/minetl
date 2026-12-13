// Browser smoke test for the static site. Usage: node tests/ui_smoke.mjs
// Serves site/ at / and the output of scripts/build_site.sh at /dossier-ama/, and checks both.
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

function serve(dir, overrides = {}) {   // static server with Range support (DuckDB-WASM reads Parquet by range)
  const srv = http.createServer((req, res) => {
    const body = overrides[new URL(req.url, "http://x").pathname];   // generated files, e.g. config.json
    if (body !== undefined) { res.writeHead(200, { "content-type": "application/json", "cache-control": "no-cache" }); return res.end(body); }
    let file = path.join(dir, decodeURIComponent(new URL(req.url, "http://x").pathname));
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
    if (!file.startsWith(dir) || !fs.existsSync(file)) { res.writeHead(404); return res.end(); }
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
    const idx = await (await fetch("data/gold/index.json")).json();
    const c = window.amaMap.getCenter(), b = window.amaMap.getBounds();
    return { extent: idx.extent, lon: c.lng, lat: c.lat, w: b.getWest(), e: b.getEast(), ms: Number(document.body.dataset.firstPointsMs) };
  });
  const [x0, y0, x1, y1] = view.extent;
  check(view.lon > x0 && view.lon < x1 && view.lat > y0 && view.lat < y1 && view.e - view.w < 3 * (x1 - x0),
    `map opens over the catalogued extent (centre ${view.lon.toFixed(1)}, ${view.lat.toFixed(1)}; ${Math.round(view.e - view.w)} degrees wide)`);
  check(view.ms > 0 && view.ms < 15000, `first points drawn in ${view.ms} ms, before the query engine`);
}

async function run(label, baseUrl, opts = {}) {
  console.log(`\n== ${label}: ${baseUrl}`);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [], failed = [];
  // config.json is optional (site/ has none and means MapLibre), so its 404 is expected, in the
  // network log and as the browser's console line. Nothing else is exempt.
  const isOptionalConfig = (u) => new URL(u, baseUrl).pathname.endsWith("/config.json");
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
    if (!r.url().startsWith(baseUrl)) return;
    if (isOptionalConfig(r.url())) return;   // optional file; the app reads it once and moves on
    if (err === "net::ERR_ABORTED" && navigating) return;
    failed.push(`${r.url()} ${err}`);
  });
  page.on("response", (r) => {
    if (MAPBOX_HOST.test(new URL(r.url()).hostname) && (r.status() === 401 || r.status() === 403)) mapboxDenied.push(r.status());
    if (r.status() >= 400 && r.url().startsWith(baseUrl) && !(r.status() === 404 && isOptionalConfig(r.url()))) failed.push(`${r.status()} ${r.url()}`);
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

  // Legacy only is a default chip; removing it shows every status (was the "view" select).
  await page.click('#chips .chip-x[aria-label="Remove Legacy only"]');
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) > n, n0);
  const n1 = await count();
  check(n1 > n0 && /leg=0/.test(page.url()), `removing "Legacy only" changes count (${n0} -> ${n1}) and URL`);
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
  check(brute.deepNone > 0 && brute.deep === brute.shownDeep && brute.deepNone === brute.shownDeepNone, `Depth facet counts equal a brute-force count over the facet file (30 m and more ${brute.shownDeep}/${brute.deep}, Unknown ${brute.shownDeepNone}/${brute.deepNone})`);

  // Facet update budget: toggle a value several times and read the measured round trip. Measured
  // once the background query engine has finished loading, so the figure is the explorer's own
  // (on a two-core CI runner the engine's start-up competes for CPU).
  await page.waitForFunction(() => document.body.dataset.dbReady === "1", null, { timeout: 120000 });
  const times = [];
  const vals = await page.$$eval('#facets .fv[data-f="commodity"]', (b) => b.map((x) => x.dataset.v).filter((v) => v !== "AU" && v !== "CU").slice(0, 3));
  for (const v of [vals[0], vals[1], vals[0], vals[1], vals[2], vals[2]]) {
    const before = await page.evaluate(() => window.ama.result());
    await page.click(`#facets .fv[data-f="commodity"][data-v="${v}"]`, { force: true }).catch(async () => { await page.evaluate((x) => document.querySelector(`#facets .fv[data-f="commodity"][data-v="${x}"]`).click(), v); });
    await page.waitForFunction((b) => window.ama.result() !== b, before).catch(() => {});
    times.push(Number(await page.evaluate(() => document.body.dataset.facetMs)));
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
  await page.keyboard.press("Escape");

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

const dev = await serve(path.join(root, "site"));
await run("site/", `http://127.0.0.1:${dev.address().port}/`);
dev.close();

execFileSync("bash", [path.join(root, "scripts/build_site.sh")], { cwd: root, stdio: "inherit" });
const built = await serve(path.join(root, "dist"));
await run("built dist (served at /dossier-ama/)", `http://127.0.0.1:${built.address().port}/dossier-ama/`);
built.close();

// Extra pass in Mapbox mode, only where a public token is supplied (never needed for forks or local runs).
if (TOKEN) {
  const mb = await serve(path.join(root, "site"), { "/config.json": JSON.stringify({ map: "mapbox", mapboxToken: TOKEN }) });
  await run("site/ in Mapbox mode (MAPBOX_PUBLIC_TOKEN set)", `http://127.0.0.1:${mb.address().port}/`, { mapboxPass: true });
  mb.close();
} else console.log("\nMapbox pass skipped: MAPBOX_PUBLIC_TOKEN is not set");

console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
