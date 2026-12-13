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

  await page.goto(baseUrl); await ready();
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
  const outside = await page.evaluate(() => [...document.querySelectorAll("#country option")].some((o) => o.value === "_outside"));
  check(outside, "sites outside catalogued countries are offered only as an explicit choice");

  await page.selectOption("#view", "all");
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) > n, n0);
  const n1 = await count();
  check(n1 > n0 && /view=all/.test(page.url()), `view=all changes count (${n0} -> ${n1}) and hash`);
  const opt = await page.$eval("#admin1", (s) => [...s.options].find((o) => o.value)?.value);
  await page.selectOption("#admin1", opt);
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) < n, n1);
  const n2 = await count();
  check(n2 < n1 && page.url().includes("admin1="), `region ${opt} narrows count (${n1} -> ${n2}) and hash`);
  await reload(); await ready();
  await page.waitForFunction((n) => Number(document.querySelector("#count").dataset.count) === n, n2);
  check((await page.$eval("#admin1", (s) => s.value)) === opt, "filters restored from the hash on reload");

  // a real ama_id, read from the data through the page's own list
  const id = await page.$eval("#rows tr", (tr) => tr.dataset.id);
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
