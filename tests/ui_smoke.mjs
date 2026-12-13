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
let lastMsg = "start";
const check = (ok, msg) => { lastMsg = msg; console.log(`${ok ? "ok  " : "FAIL"} ${msg}`); if (!ok) failures++; };

function serve(dir) {   // static server with Range support (DuckDB-WASM reads Parquet by range)
  const srv = http.createServer((req, res) => {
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

async function run(label, baseUrl) {
  console.log(`\n== ${label}: ${baseUrl}`);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [], failed = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(`${m.text()} ${m.location().url}`); });
  page.on("pageerror", (e) => errors.push(String(e)));
  // The test reloads or changes route itself. A request still in flight at that moment is aborted by
  // the browser (net::ERR_ABORTED), and Playwright may report it after reload() has returned.
  // That is the test's own doing, not an app failure, so a failure is ignored only if it is
  // net::ERR_ABORTED AND the request was in flight when the test itself reloaded or changed route. Anything else counts.
  const inflight = new Set(), abortedByReload = new Set();
  page.on("request", (r) => inflight.add(r));
  page.on("requestfinished", (r) => inflight.delete(r));
  page.on("requestfailed", (r) => {
    inflight.delete(r);
    const err = r.failure()?.errorText;
    // Only requests to the app count, as in the response check below. Third-party requests
    // (OpenStreetMap tiles, which MapLibre cancels itself when the view moves) are not app
    // failures; a CDN library that failed to load would already break the load and count checks.
    // Every same-origin failure stays fatal.
    if (!r.url().startsWith(baseUrl)) return;
    if (err === "net::ERR_ABORTED" && abortedByReload.has(r)) return;
    failed.push(`${r.url().split("/").pop()} ${err} inflightAtMark=${abortedByReload.has(r)} after="${lastMsg.slice(0,40)}"`);
  });
  page.on("response", (r) => { if (r.status() >= 400 && r.url().startsWith(baseUrl)) failed.push(`${r.status()} ${r.url()}`); });
  const ready = () => page.waitForSelector("body[data-ready='1']", { timeout: 120000 });
  // Let the app finish loading its data (site count shown where there is one, and no request
  // in flight) before the test navigates away, so it does not abort its own requests.
  const settle = async () => {
    await ready();
    if (await page.isVisible("#count")) await page.waitForFunction(() => Number(document.querySelector("#count").dataset.count) > 0, null, { timeout: 120000 });
    await page.waitForLoadState("networkidle", { timeout: 120000 });
  };
  // Mark what is in flight before the test itself navigates (route change or reload).
  const markInflight = async () => { await settle(); for (const r of inflight) abortedByReload.add(r); };
  const reload = async () => { await markInflight(); await page.reload(); };
  const count = () => page.$eval("#count", (e) => Number(e.dataset.count));

  await page.goto(baseUrl); await ready();
  await page.waitForFunction(() => Number(document.querySelector("#count").dataset.count) > 0, null, { timeout: 60000 });
  const n0 = await count();
  check(n0 > 0, `atlas loads with ${n0} sites`);
  check(await page.isVisible(".notice.top"), "safety notice visible on atlas");
  // Regression: the map must open over the catalogued countries (index.json extent), not the
  // world, and points must be drawn from the compact points file before the query engine.
  const view = await page.evaluate(async () => {
    const idx = await (await fetch("data/gold/index.json")).json();
    const c = window.amaMap.getCenter(), b = window.amaMap.getBounds();
    return { extent: idx.extent, lon: c.lng, lat: c.lat, w: b.getWest(), e: b.getEast(), ms: Number(document.body.dataset.firstPointsMs) };
  });
  const [x0, y0, x1, y1] = view.extent;
  check(view.lon > x0 && view.lon < x1 && view.lat > y0 && view.lat < y1 && view.e - view.w < 3 * (x1 - x0),
    `map opens over the catalogued extent (centre ${view.lon.toFixed(1)}, ${view.lat.toFixed(1)}; ${Math.round(view.e - view.w)} degrees wide)`);
  check(view.ms > 0 && view.ms < 15000, `first points drawn in ${view.ms} ms, before the query engine`);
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
  check(failed.length === 0, `no failed requests to the app ${failed.slice(0, 12).join(" | ")}`);
  await browser.close();
}

const dev = await serve(path.join(root, "site"));
await run("site/", `http://127.0.0.1:${dev.address().port}/`);
dev.close();

execFileSync("bash", [path.join(root, "scripts/build_site.sh")], { cwd: root, stdio: "inherit" });
const built = await serve(path.join(root, "dist"));
await run("built dist (served at /dossier-ama/)", `http://127.0.0.1:${built.address().port}/dossier-ama/`);
built.close();

console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
