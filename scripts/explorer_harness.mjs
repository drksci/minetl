// Local harness for the explorer as production serves it (drksci.com/dossier-ama-explore).
//
//   node scripts/explorer_harness.mjs [--build] [--prepare-cdn] [--only webgl|nowebgl] [--mapbox]
//                                     [--shots <dir>] [--tag <name>] [--keep-open]
//
// What it does, in order:
//   1. (--build) builds the app exactly as .github/workflows/deploy.yml does: `uv run python -m ama.pages`
//      (writes apps/web/public/: the explorer copied from site/, gold, site payload shards), then
//      `npm ci` (if needed) and `npm run build` in apps/web. Without --build the existing apps/web/dist is used.
//      Note: ama.pages rewrites data/pages/manifest.json when the generator's output differs from the committed
//      one; `git checkout data/pages/manifest.json` afterwards if the change is not part of your work.
//   2. serves the built Worker with `wrangler dev` (workerd, local mode: the same Worker, assets, _headers and
//      _redirects as production), so /dossier-ama, /dossier-ama-explore, /dossier-ama-assets/... and the
//      site pages rendered by the Worker are at the production paths.
//   3. opens headless Chromium twice: WITH WebGL (SwiftShader) and WITHOUT WebGL (--disable-webgl), at desktop
//      and phone width. CDN imports (cdn.jsdelivr.net: DuckDB-WASM, MapLibre, fonts; api.mapbox.com: Mapbox GL
//      JS) are answered from local npm copies in $AMA_CDN_DIR (default /tmp/explorer-cdn; --prepare-cdn
//      installs them there and bundles DuckDB's +esm entry with esbuild). Map tiles are answered with a blank
//      tile (OpenStreetMap) or 401 (Mapbox styles and tiles: no token works on a local origin), so with
//      --mapbox the run also exercises "Mapbox refused, fall back to MapLibre".
//   4. runs the checks below and prints ok/FAIL lines, console errors and failed requests per scenario;
//      exits non-zero on any FAIL. With --shots <dir> it writes screenshots (<tag>-<scenario>-<view>.png).
//
// The browser is Playwright's own Chromium (PLAYWRIGHT_BROWSERS_PATH), or the executable in $CHROMIUM_PATH.
// --only none starts the server alone (with --keep-open, for scripts/explorer_domcheck.mjs).
//
// Exports routeCdn() and WEBGL / NO_WEBGL launch arguments for other scripts (tests/ui_smoke.mjs uses them
// when AMA_CDN_DIR is set).
import { createRequire } from "node:module";
import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const CDN_DIR = process.env.AMA_CDN_DIR || "/tmp/explorer-cdn";
export const WEBGL = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
export const NO_WEBGL = ["--disable-webgl", "--disable-webgl2", "--disable-3d-apis"];
// the CDN packages the explorer imports, at the versions it names (site/db.js, site/map.js, site/app.js)
const PACKAGES = ["@duckdb/duckdb-wasm@1.29.0", "maplibre-gl@4.7.1", "mapbox-gl@3.36.0", "@fontsource/inter@5.1.0", "@fontsource/jetbrains-mono@5.1.0", "esbuild"];
const BLANK_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/58BAwAI/AL+hc2rNAAAAABJRU5ErkJggg==", "base64");
const TYPES = { ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".woff2": "font/woff2", ".woff": "font/woff" };

export function loadPlaywright() {
  for (const p of [process.env.PLAYWRIGHT_DIR, "/tmp/pw/node_modules/playwright", "playwright"].filter(Boolean)) {
    try { return require(p); } catch { /* next */ }
  }
  throw new Error("playwright not found: set PLAYWRIGHT_DIR or install playwright");
}

export function prepareCdn(dir = CDN_DIR) {
  fs.mkdirSync(dir, { recursive: true });
  if (!fs.existsSync(path.join(dir, "package.json"))) fs.writeFileSync(path.join(dir, "package.json"), "{\"private\":true}\n");
  execFileSync("npm", ["i", "--no-audit", "--no-fund", ...PACKAGES], { cwd: dir, stdio: "inherit" });
  // jsDelivr's "+esm" is a bundled ES module; esbuild makes the same from the package's browser build
  execFileSync("npx", ["esbuild", "node_modules/@duckdb/duckdb-wasm/dist/duckdb-browser.mjs", "--bundle", "--format=esm", "--outfile=duckdb-esm.mjs", "--log-level=warning"], { cwd: dir, stdio: "inherit" });
}

// Answer CDN requests from local packages. `mapbox` = "refuse" answers Mapbox styles and tiles with 401.
export async function routeCdn(ctx, { dir = CDN_DIR } = {}) {
  if (!fs.existsSync(path.join(dir, "node_modules"))) throw new Error(`${dir}/node_modules missing: run with --prepare-cdn`);
  const file = (route, f) => {
    if (!fs.existsSync(f)) return route.fulfill({ status: 404, body: "not in local CDN copy" });
    return route.fulfill({ status: 200, body: fs.readFileSync(f), headers: { "content-type": TYPES[path.extname(f)] || "application/octet-stream", "access-control-allow-origin": "*" } });
  };
  await ctx.route(/^https:\/\/cdn\.jsdelivr\.net\/npm\//, (route) => {
    const u = new URL(route.request().url());
    const m = /^\/npm\/((?:@[^/]+\/)?[^/@]+)@[^/]+\/?(.*)$/.exec(u.pathname);
    if (!m) return route.fulfill({ status: 404 });
    const [, pkg, rest] = m;
    if (pkg === "@duckdb/duckdb-wasm" && rest === "+esm") return file(route, path.join(dir, "duckdb-esm.mjs"));
    return file(route, path.join(dir, "node_modules", pkg, rest));
  });
  // Playwright runs the route registered last first, so the catch-all for Mapbox hosts goes before the one
  // that serves Mapbox GL JS itself (in the other order every api.mapbox.com request, the library included, got 401)
  await ctx.route(/^https:\/\/[a-z0-9.-]*\.?(tiles\.)?mapbox\.com\//, (route) => route.fulfill({ status: 401, body: "" }));
  await ctx.route(/^https:\/\/api\.mapbox\.com\//, (route) => {
    const u = new URL(route.request().url());
    const m = /^\/mapbox-gl-js\/v[^/]+\/(mapbox-gl\.(?:js|css))$/.exec(u.pathname);
    if (m) return file(route, path.join(dir, "node_modules/mapbox-gl/dist", m[1]));
    return route.fulfill({ status: 401, contentType: "application/json", body: "{\"message\":\"Not Authorized - Invalid Token\"}" });
  });
  await ctx.route(/^https:\/\/tile\.openstreetmap\.org\//, (route) => route.fulfill({ status: 200, contentType: "image/png", body: BLANK_PNG }));
}

// `wrangler dev` on the built Worker; resolves with { url, stop }.
export function serve({ port = 8790 } = {}) {
  const web = path.join(ROOT, "apps/web");
  if (!fs.existsSync(path.join(web, "dist/client/dossier-ama-explore.html"))) throw new Error("apps/web/dist is missing: run with --build");
  const p = spawn("npx", ["wrangler", "dev", "--port", String(port), "--ip", "127.0.0.1", "--log-level", "warn", "--show-interactive-dev-session=false"], { cwd: web, env: { ...process.env, WRANGLER_SEND_METRICS: "false" }, stdio: ["ignore", "pipe", "pipe"] });
  let log = "";
  const url = `http://127.0.0.1:${port}`;
  return new Promise((resolve, reject) => {
    const onData = (d) => { log += d; };
    p.stdout.on("data", onData); p.stderr.on("data", onData);
    p.on("exit", (c) => reject(new Error(`wrangler dev exited ${c}\n${log.slice(-2000)}`)));
    const t0 = Date.now();
    const poll = async () => {
      try { const r = await fetch(`${url}/dossier-ama-explore`); if (r.ok) return resolve({ url, stop: () => p.kill("SIGTERM") }); } catch { /* not yet */ }
      if (Date.now() - t0 > 90000) { p.kill(); return reject(new Error(`wrangler dev did not start\n${log.slice(-2000)}`)); }
      setTimeout(poll, 500);
    };
    poll();
  });
}

// ---------------------------------------------------------------- the checks
let failures = 0;
const results = [];
const check = (ok, msg) => { results.push([ok, msg]); console.log(`${ok ? "ok  " : "FAIL"} ${msg}`); if (!ok) failures++; };

function watch(page, base) {
  const log = { errors: [], failed: [], warnings: [] };
  const own = (u) => u.startsWith(base);
  page.on("console", (m) => {
    const t = `${m.text()} [${(m.location().url || "").replace(base, "")}:${m.location().lineNumber}]`;
    if (m.type() === "error") log.errors.push(t); else if (m.type() === "warning") log.warnings.push(t);
  });
  page.on("pageerror", (e) => log.errors.push(`pageerror: ${e && e.message}`));
  page.on("requestfailed", (r) => { const e = r.failure()?.errorText; if (own(r.url()) && e !== "net::ERR_ABORTED") log.failed.push(`${e} ${r.url().replace(base, "")}`); });
  page.on("response", (r) => { if (own(r.url()) && r.status() >= 400 && !/config\.json$/.test(r.url())) log.failed.push(`${r.status()} ${r.url().replace(base, "")}`); });
  return log;
}

const ready = (page, ms = 120000) => page.waitForSelector("body[data-ready='1']", { timeout: ms });
async function dismissInduction(page) {
  await page.waitForSelector("dialog#induction[open]", { timeout: 5000 }).catch(() => {});
  if (await page.isVisible("#ind-ok").catch(() => false)) await page.click("#ind-ok");
}
const state = (page) => page.evaluate(() => ({
  ready: document.body.dataset.ready, map: document.body.dataset.map || null, mapState: document.body.dataset.mapState || null,
  count: document.querySelector("#count")?.textContent, countN: Number(document.querySelector("#count")?.dataset.count || 0),
  facetGroups: document.querySelectorAll("#facets details, #facets .facet, #facets section").length,
  facetText: (document.querySelector("#facets")?.textContent || "").slice(0, 80),
  rows: document.querySelectorAll("#results .row").length, tableRows: document.querySelectorAll("#results .row.t").length,
  drawer: !document.querySelector("#drawer")?.hidden, drawerTitle: document.querySelector("#drawer h2, #drawer .d-title, #drawer h1")?.textContent || "",
  hash: location.hash, facetsReadyMs: Number(document.body.dataset.facetsReadyMs || 0), mapNote: document.querySelector(".map-note")?.textContent || "",
}));

async function scenario(browser, base, { name, webgl, mapbox, shots, tag }) {
  console.log(`\n== ${name}`);
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  await routeCdn(ctx);
  if (mapbox) await ctx.route(/\/dossier-ama-assets\/explore\/config\.json$/, (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ map: "mapbox", mapboxToken: "pk.harness-not-a-real-token" }) }));
  const page = await ctx.newPage();
  const log = watch(page, base);
  const shot = async (view) => { if (shots) { fs.mkdirSync(shots, { recursive: true }); await page.screenshot({ path: path.join(shots, `${tag}-${name}-${view}.png`) }); } };
  const hasGL = await page.evaluate(() => { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); });
  check(hasGL === webgl, `${name}: browser ${hasGL ? "has" : "has no"} WebGL, as intended`);

  // 1. load: facets, results, count
  const t0 = Date.now();
  let res = await page.goto(`${base}/dossier-ama-explore`);
  check(res.ok(), `${name}: /dossier-ama-explore ${res.status()}`);
  await dismissInduction(page);
  const loaded = await ready(page).then(() => true, () => false);
  let s = await state(page);
  check(loaded && s.countN > 0, `${name}: explorer ready, count "${s.count}" (${Date.now() - t0} ms; facets ready at ${s.facetsReadyMs} ms)`);
  check(!/Could not load/.test(s.count || ""), `${name}: no "Could not load data"`);
  check(s.facetGroups > 0 && !/Loading facets/.test(s.facetText), `${name}: facet rail built (${s.facetGroups} groups)`);
  check(s.rows > 0, `${name}: results list has rows (${s.rows} on screen)`);
  check(webgl ? !!s.map : !s.map, `${name}: map ${s.map ? `running (${s.map})` : "not running"}${s.mapNote ? `; note "${s.mapNote}"` : ""}`);
  if (!webgl) check(!!s.mapNote, `${name}: a note stands where the map would be`);
  await page.waitForTimeout(800);
  await shot("load");

  // 2. registry facets (lead-5 follow-up 4): every group in the facet file should have a rail section
  const fac = await page.evaluate(() => {
    const meta = window.ama.meta;
    return { keys: meta ? Object.keys(meta).filter((k) => meta[k] && typeof meta[k] === "object" && Array.isArray(meta[k].values)) : [], rail: [...document.querySelectorAll("#facets [data-facet], #facets [data-g]")].map((e) => e.dataset.facet || e.dataset.g) };
  });
  console.log(`   facet file groups: ${fac.keys.join(", ")}`);
  console.log(`   rail groups: ${[...new Set(fac.rail)].join(", ")}`);

  // 3. table view
  const tbl = await page.$("[data-density='table']");
  if (tbl) { await tbl.click(); await page.waitForTimeout(300); s = await state(page); check(s.tableRows > 0, `${name}: table view shows ${s.tableRows} rows`); await shot("table"); await page.click("[data-density='list']"); }
  else check(false, `${name}: table toggle missing`);

  // 4. select a site from the list: drawer opens, URL carries sel
  await page.click("#results .row");
  await page.waitForTimeout(600);
  s = await state(page);
  check(s.drawer && /sel=AMA-/.test(s.hash), `${name}: clicking a row opens the drawer (${s.hash.slice(0, 60)})`);
  await page.waitForFunction(() => document.body.dataset.dbReady === "1" || /could not start/.test(document.querySelector("#dbstate")?.textContent || ""), null, { timeout: 60000 }).catch(() => {});
  await page.waitForTimeout(800);
  await shot("drawer");
  await page.keyboard.press("Escape");

  // 5. search: type a name, Enter opens the first suggestion
  await page.fill("#q", "Mount Morgan");
  await page.waitForTimeout(400);
  const sugg = await page.$$eval("#jump-list .jl-i", (e) => e.map((x) => x.textContent.trim()).slice(0, 3));
  check(sugg.length > 0, `${name}: search suggests ${JSON.stringify(sugg)}`);
  await page.press("#q", "Enter");
  await page.waitForTimeout(800);
  s = await state(page);
  check(s.drawer && /Morgan/i.test(await page.textContent("#drawer")), `${name}: Enter in search opens the site drawer`);

  // 6. URL state from static pages: ?sel= and ?a1=&leg=0 (the query shim moves them to the hash)
  for (const [q, test] of [["?sel=AMA-FTJOFWZTZC", (st) => st.drawer && /sel=AMA-FTJOFWZTZC/.test(st.hash)], ["?a1=AU-QLD&leg=0", (st) => /a1=AU-QLD/.test(st.hash) && /leg=0/.test(st.hash) && st.countN > 0]]) {
    res = await page.goto(`${base}/dossier-ama-explore${q}`);
    await ready(page).catch(() => {});
    await page.waitForTimeout(800);
    s = await state(page);
    check(res.ok() && test(s), `${name}: ${q} opens as asked (hash ${s.hash.slice(0, 70)}; count ${s.count}; drawer ${s.drawer})`);
    await shot(q.includes("sel") ? "sel" : "region");
  }
  // reload keeps state
  await page.reload(); await ready(page).catch(() => {}); s = await state(page);
  check(/a1=AU-QLD/.test(s.hash) && s.countN > 0, `${name}: reload keeps the URL state`);

  // 7. pages
  for (const p of ["sources", "data", "about"]) {
    await page.goto(`${base}/dossier-ama-explore#/${p}`);
    await page.waitForSelector("#page[data-ready='1']", { timeout: 60000 }).catch(() => {});
    const t = await page.textContent("#page").catch(() => "");
    check(t.length > 200 && !/^\s*Error/.test(t) && !/Not found/.test(t.slice(0, 50)), `${name}: #/${p} renders (${t.length} chars)`);
  }
  await shot("about");
  // a site page through the explorer's own route (DuckDB)
  await page.goto(`${base}/dossier-ama-explore#/site/AMA-FTJOFWZTZC`);
  await page.waitForSelector("#page[data-ready='1']", { timeout: 90000 }).catch(() => {});
  const sp = await page.textContent("#page").catch(() => "");
  check(sp.length > 200 && !/^\s*Error/.test(sp), `${name}: #/site/AMA-FTJOFWZTZC renders (${sp.length} chars)`);

  // 8. phone width
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${base}/dossier-ama-explore`); await ready(page).catch(() => {}); await page.waitForTimeout(800);
  s = await state(page);
  check(s.countN > 0, `${name}: phone width loads (${s.count})`);
  await shot("phone");
  await page.click("[data-sheet-btn='results']").catch(() => {}); await page.waitForTimeout(500);
  await shot("phone-results");

  console.log(`   console errors (${log.errors.length}):${log.errors.slice(0, 12).map((e) => `\n     ${e.slice(0, 300)}`).join("")}`);
  console.log(`   failed requests (${log.failed.length}):${log.failed.slice(0, 12).map((e) => `\n     ${e}`).join("")}`);
  await ctx.close();
  return log;
}

// Links into the explorer from the static pages (landing page, a region index, a site page).
async function staticLinks(browser, base) {
  console.log("\n== links from static pages");
  const ctx = await browser.newContext();
  await routeCdn(ctx);
  const page = await ctx.newPage();
  const seen = new Set();
  for (const p of ["/dossier-ama", "/dossier-ama-queensland", "/dossier-ama-victoria"]) {
    const r = await page.goto(base + p);
    if (!r.ok()) { check(false, `${p}: ${r.status()}`); continue; }
    const hrefs = await page.$$eval("a[href*='dossier-ama-explore']", (a) => a.map((x) => x.getAttribute("href")));
    hrefs.forEach((h) => seen.add(h));
    const site = await page.$$eval("a[href^='/dossier-ama-']", (a) => a.map((x) => x.getAttribute("href")).find((h) => /-ama-[a-z0-9]{10}$/i.test(h) || /AMA-/i.test(h)));
    if (site) {
      const r2 = await page.goto(base + site);
      check(r2.ok(), `site page ${site}: ${r2.status()}`);
      (await page.$$eval("a[href*='dossier-ama-explore']", (a) => a.map((x) => x.getAttribute("href")))).forEach((h) => seen.add(h));
    }
  }
  console.log(`   ${seen.size} distinct explorer links: ${[...seen].slice(0, 8).join("  ")}`);
  check(seen.size > 0, "static pages link into the explorer");
  for (const h of [...seen].slice(0, 6)) {
    const r = await page.goto(new URL(h, base + "/").href);
    await dismissInduction(page);
    const ok = await ready(page, 90000).then(() => true, () => false);
    const s = await state(page);
    check(r.ok() && ok && s.countN > 0, `link ${h} opens (hash ${s.hash.slice(0, 60)}, ${s.count})`);
  }
  await ctx.close();
}

async function main() {
  const argv = process.argv.slice(2);
  const opt = (k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : null; };
  if (argv.includes("--prepare-cdn")) prepareCdn();
  if (argv.includes("--build")) {
    execFileSync("uv", ["run", "python", "-m", "ama.pages"], { cwd: ROOT, stdio: "inherit" });
    const web = path.join(ROOT, "apps/web");
    if (!fs.existsSync(path.join(web, "node_modules"))) execFileSync("npm", ["ci"], { cwd: web, stdio: "inherit" });
    execFileSync("npm", ["run", "build"], { cwd: web, stdio: "inherit" });
  }
  const only = opt("--only"), shots = opt("--shots"), tag = opt("--tag") || "run";
  const srv = await serve({ port: Number(opt("--port") || 8790) });
  console.log(`serving ${srv.url} (wrangler dev)`);
  const gold = path.join(ROOT, "apps/web/dist/client/dossier-ama-assets/data/gold/explore/all.json");
  if (fs.existsSync(gold)) console.log(`all.json: ${(fs.statSync(gold).size / 1e6).toFixed(2)} MB`);
  const { chromium } = loadPlaywright();
  try {
    for (const [name, webgl] of [["webgl", true], ["nowebgl", false]]) {
      if (only && only !== name) continue;
      const browser = await chromium.launch({ args: webgl ? WEBGL : NO_WEBGL, executablePath: process.env.CHROMIUM_PATH || undefined });
      try { await scenario(browser, srv.url, { name: argv.includes("--mapbox") ? `${name}-mapbox` : name, webgl, mapbox: argv.includes("--mapbox"), shots, tag }); }
      finally { await browser.close(); }
    }
    if (!only) { const browser = await chromium.launch({ args: WEBGL, executablePath: process.env.CHROMIUM_PATH || undefined }); try { await staticLinks(browser, srv.url); } finally { await browser.close(); } }
  } finally { if (!argv.includes("--keep-open")) srv.stop(); }
  console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
  process.exit(failures ? 1 : 0);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main().catch((e) => { console.error(e); process.exit(2); });
