// No-browser check of the explorer's map-less path: runs site/app.js in jsdom (no WebGL, so the map
// cannot start) against a running server, and checks that load, facets, results, table, selection,
// search, URL state and the Sources/Data/About pages still work. DuckDB-WASM is stubbed (it needs a
// browser), so the drawer's source rows and #/site/<id> pages are not covered here; the facet engine
// runs for real in a worker thread over the served all.json.
//
//   node scripts/explorer_harness.mjs --keep-open --only none   # or: (cd apps/web && npx wrangler dev --port 8790)
//   node scripts/explorer_domcheck.mjs [--base http://127.0.0.1:8790]
//
// jsdom comes from $AMA_CDN_DIR (default /tmp/explorer-cdn): `npm i jsdom` there.
// Use scripts/explorer_harness.mjs (real Chromium) whenever a browser is available; this is the fallback.
import { register } from "node:module";
import { Worker as NodeWorker } from "node:worker_threads";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CDN = process.env.AMA_CDN_DIR || "/tmp/explorer-cdn";
const argv = process.argv.slice(2);
const BASE = argv.includes("--base") ? argv[argv.indexOf("--base") + 1] : "http://127.0.0.1:8790";
const SITE = argv.includes("--site") ? path.resolve(argv[argv.indexOf("--site") + 1]) : path.join(ROOT, "site");
const js = (s) => "data:text/javascript," + encodeURIComponent(s);
const STUB = js(`export const getJsDelivrBundles = () => ({});
export const selectBundle = async () => { throw new Error("DuckDB-WASM is stubbed in the DOM check"); };
export class AsyncDuckDB {} export class ConsoleLogger {} export const LogLevel = { WARNING: 1 };`);
register(js(`export async function resolve(s, c, next) { return s.startsWith("https://cdn.jsdelivr.net/npm/@duckdb/") ? { url: ${JSON.stringify(STUB)}, shortCircuit: true } : next(s, c); }`));
const { JSDOM } = await import(path.join(CDN, "node_modules/jsdom/lib/api.js"));
const BOOT = `const { parentPort, workerData } = require("node:worker_threads");
globalThis.self = globalThis; globalThis.postMessage = (m, t) => parentPort.postMessage(m, t);
import(workerData.url).then(() => parentPort.on("message", (data) => globalThis.onmessage({ data })));`;

let failures = 0;
const check = (ok, msg) => { console.log(`${ok ? "ok  " : "FAIL"} ${msg}`); if (!ok) failures++; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// One page load per process (the app's modules keep state), so each URL runs in a child process.
async function one(url, steps) {
  const html = fs.readFileSync(path.join(SITE, "index.html"), "utf8").replace(/<script type="module"[^>]*><\/script>/, "");
  const dom = new JSDOM(html, { url, pretendToBeVisual: true, runScripts: "outside-only" });
  const w = dom.window, log = [];
  w.eval(`if(location.search&&!location.hash){history.replaceState(null,"",location.pathname+"#/"+location.search)}`);   // the query shim of ama.pages
  console.error = (...a) => log.push("error: " + a.join(" "));
  console.warn = (...a) => log.push("warn: " + a.join(" "));
  w.matchMedia = (q) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {} });
  w.ResizeObserver = class { constructor(cb) { this.cb = cb; } observe(el) { setTimeout(() => this.cb([{ target: el, contentRect: { width: 600, height: 600 } }]), 0); } unobserve() {} disconnect() {} };
  w.HTMLDialogElement.prototype.showModal ||= function () { this.setAttribute("open", ""); };
  w.HTMLDialogElement.prototype.close ||= function () { this.removeAttribute("open"); };
  w.scrollTo = () => {};
  w.Worker = class { constructor(u) { this.w = new NodeWorker(BOOT, { eval: true, workerData: { url: String(u) } }); this.w.on("message", (data) => this.onmessage?.({ data })); this.w.on("error", (e) => this.onerror?.(e)); this.w.unref(); } postMessage(m) { this.w.postMessage(m); } terminate() { this.w.terminate(); } };
  for (const k of ["window", "document", "location", "history", "navigator", "localStorage", "matchMedia", "ResizeObserver", "requestAnimationFrame", "cancelAnimationFrame", "getComputedStyle", "HTMLElement", "Element", "Node", "Event", "KeyboardEvent", "Worker"])
    Object.defineProperty(globalThis, k, { value: w[k], configurable: true, writable: true });
  globalThis.addEventListener = w.addEventListener.bind(w);
  w.localStorage.setItem("ama.induction.v1", "1");   // the first-visit induction dialog stays shut
  const $ = (s) => w.document.querySelector(s);
  const until = async (f, ms = 60000) => { const e = Date.now() + ms; while (Date.now() < e) { if (f()) return true; await sleep(50); } return false; };
  const fetched = [], realFetch = globalThis.fetch;
  globalThis.fetch = (u, o) => { fetched.push(String(u)); return realFetch(u, o); };
  const t0 = Date.now();
  await import(path.join(SITE, "app.js"));
  const ok = await until(() => w.document.body.dataset.ready === "1");
  $("dialog[open]")?.removeAttribute("open");
  const s = () => ({ mapState: w.document.body.dataset.mapState, count: $("#count").textContent, countN: Number($("#count").dataset.count || 0), inview: $("#inview").textContent,
    facets: w.document.querySelectorAll("#facets .fv").length, rows: w.document.querySelectorAll("#results .row").length, drawer: !$("#drawer").hidden, hash: w.location.hash, note: !!$(".map-note") });
  const u = url.replace(BASE, "");
  let st = s();
  check(ok && !/Could not load/.test(st.count), `${u}: ready in ${Date.now() - t0} ms, "${st.count}", ${st.inview}`);
  check(st.mapState === "off" && st.note, `${u}: map off, note shown`);
  check(st.facets > 0, `${u}: facet rail built (${st.facets} values)`);
  check(!fetched.some((x) => /explore\/labels\.json/.test(x)), `${u}: no map, so the site labels file is not fetched`);
  if (/^#\/\?|^$/.test(st.hash) || /#\/$/.test(st.hash)) check(st.rows > 0, `${u}: results listed (${st.rows} rows painted)`);
  if (steps === "sel") check(st.drawer && /sel=AMA-FTJOFWZTZC/.test(st.hash), `${u}: drawer open on the site`);
  if (steps === "region") check(/a1=AU-QLD/.test(st.hash) && st.countN > 0 && st.countN < 136376, `${u}: region filter applied (${st.count})`);
  if (steps === "page") { await until(() => $("#page").dataset.ready === "1", 10000); check($("#page").textContent.length > 500 && $("#atlas").hidden, `${u}: page renders ("${$("#page h1")?.textContent}")`); }
  if (steps === "all") {
    $("[data-density='table']").click(); await sleep(100);
    check(w.document.querySelectorAll("#results .row.t").length > 0, `${u}: table view rows`);
    $("#results .row").click(); await sleep(300); st = s();
    check(st.drawer && /sel=AMA-/.test(st.hash), `${u}: clicking a row opens the drawer`);
    w.document.body.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Escape", bubbles: true })); await sleep(200);
    check(!s().drawer, `${u}: Escape closes the drawer`);
    const q = $("#q"); q.value = "Mount Morgan"; q.dispatchEvent(new w.Event("input", { bubbles: true })); await sleep(400);
    const sugg = [...w.document.querySelectorAll("#jump-list .jl-i")].map((e) => e.textContent.trim());
    q.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await sleep(400); st = s();
    check(sugg.length > 0 && st.drawer && /MORGAN/i.test($("#drawer").textContent), `${u}: search suggests ${sugg.length} and Enter opens "${sugg[0]}"`);
    const box = $("#facets .fv input, #facets input[type=checkbox]");
    if (box) { const before = s().countN; box.click(); await sleep(500); check(s().countN !== before, `${u}: a facet value changes the count (${before} -> ${s().countN})`); }
  }
  console.log(`   console: ${log.length ? log.join(" | ") : "none"}`);
  process.exit(failures ? 1 : 0);
}

if (process.env.AMA_DOMCHECK_URL) await one(process.env.AMA_DOMCHECK_URL, process.env.AMA_DOMCHECK_STEPS);
else {
  const { spawnSync } = await import("node:child_process");
  let bad = 0;
  for (const [p, steps] of [["/dossier-ama-explore", "all"], ["/dossier-ama-explore?sel=AMA-FTJOFWZTZC", "sel"], ["/dossier-ama-explore?a1=AU-QLD&leg=0", "region"], ["/dossier-ama-explore#/sources", "page"], ["/dossier-ama-explore#/data", "page"], ["/dossier-ama-explore#/about", "page"]]) {
    const r = spawnSync(process.execPath, [fileURLToPath(import.meta.url), ...argv], { env: { ...process.env, AMA_DOMCHECK_URL: BASE + p, AMA_DOMCHECK_STEPS: steps }, stdio: "inherit", timeout: 120000 });
    if (r.status !== 0) bad++;
  }
  console.log(bad ? `\n${bad} URL(s) failed` : "\nall checks passed");
  process.exit(bad ? 1 : 0);
}
