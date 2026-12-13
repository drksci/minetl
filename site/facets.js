// The facet rail and the chip row (docs/SPEC-UX.md section 4). The rail is built once from the
// facet file's dictionaries and the ontology, then every engine result updates counts and
// states in place, so focus and scroll never jump. Values keep a fixed order (by total count
// over all sites) so a row does not move while the user is aiming at it.
import { esc, n, h } from "./ui.js";

const CATEGORY = { precious: "Precious", base: "Base metals", battery: "Battery minerals", rare_earth: "Rare earths", industrial: "Industrial", energy: "Energy", other: "Other", unmapped: "Source codes not in the vocabulary" };
const WTYPE = { UNDERGROUND: "Underground", OPEN_CUT: "Open cut", QUARRY: "Quarry", DIGGINGS: "Diggings", ALLUVIAL: "Alluvial", OTHER: "Other", none: "Not recorded" };
const PROD = { yes: "Production recorded", no: "No production", none: "Not recorded" };
const SHOW = 6;   // values shown per commodity group before "more"

export const commodityLabel = (v) => (!v.name ? v.code : v.name.toUpperCase() === v.code ? v.name : `${v.name} · ${v.code.length <= 2 ? v.code[0] + v.code.slice(1).toLowerCase() : v.code}`);
export const prodKey = (v) => (v === true ? "yes" : v === false ? "no" : "none");

// totals: { commodity: Int32Array, ... } over all sites (no filters), for the fixed order and coverage notes
export function buildRail(root, meta, totals, act) {
  const comm = meta.commodity.values.map((v, i) => ({ ...v, i, label: commodityLabel(v), total: totals.commodity[i] }));
  const groups = [...new Set(comm.map((v) => v.category))].map((cat) => ({ cat, values: comm.filter((v) => v.category === cat).sort((a, b) => b.total - a.total || a.label.localeCompare(b.label)) }));
  const a1 = meta.admin1.values.map((code, i) => ({ code: code ?? "_none", label: meta.admin1.names[i] || "No state recorded", i })).sort((a, b) => (a.code === "_none") - (b.code === "_none") || a.label.localeCompare(b.label));
  const yearsKnown = totals.yearKnown, wtKnown = totals.wtKnown, N = meta.n;
  const pct = (k) => `${Math.max(1, Math.round((100 * k) / N))}%`;

  root.innerHTML = `
    <div class="legacy-row">
      <button class="switch" id="legacy-switch" role="switch" aria-checked="true"><span class="switch-track"><span class="switch-knob"></span></span>
        <span class="switch-l"><b>Legacy only</b><span class="mute">Closed, abandoned and rehabilitated</span></span></button>
      <p class="legacy-n" id="legacy-n"></p>
    </div>
    ${section("commodity", "Commodity", `
      <div class="fsearch"><input id="comm-q" type="search" placeholder="Find a commodity or code" aria-label="Find a commodity" autocomplete="off"></div>
      <p class="hint">Click once to include, twice to exclude, again to clear.</p>
      ${groups.map((g) => `<div class="cgroup" data-cat="${esc(g.cat)}"><div class="cgroup-h"><span>${esc(CATEGORY[g.cat] || g.cat)}</span><span class="mute">${g.values.length}</span></div>
        ${g.values.map((v, k) => `<button type="button" class="fv tri${g.cat === "unmapped" ? " raw" : ""}" data-f="commodity" data-v="${esc(v.code)}" data-i="${v.i}" data-rank="${k}" data-search="${esc((v.label + " " + v.raw.join(" ")).toLowerCase())}" title="${esc(v.raw.length > 1 ? `Source codes ${v.raw.join(", ")}` : `Source code ${v.raw[0]}`)}"><span class="box" aria-hidden="true"></span><span class="fv-l">${esc(v.label)}</span><span class="fv-n"></span></button>`).join("")}
        ${g.values.length > SHOW ? `<button type="button" class="more" data-more="${esc(g.cat)}">Show ${g.values.length - SHOW} more</button>` : ""}</div>`).join("")}
      <p class="hint" id="comm-none" hidden>No commodity matches.</p>`)}
    ${section("status", "Status", `${meta.status.values.map((s, i) => `<button type="button" class="fv" role="checkbox" aria-checked="false" data-f="status" data-v="${s}" data-i="${i}"><span class="box" aria-hidden="true"></span><span class="mark ${s}">${esc(meta.status.labels[i])}</span><span class="fv-n"></span></button>`).join("")}
      <p class="hint" id="status-hint" hidden>Legacy only is on, so other statuses count zero. Choosing one turns it off.</p>`)}
    ${section("admin1", "State", a1.map((a) => `<button type="button" class="fv" role="checkbox" aria-checked="false" data-f="admin1" data-v="${esc(a.code)}" data-i="${a.i}"><span class="box" aria-hidden="true"></span><span class="fv-l">${esc(a.label)}</span><span class="fv-n"></span></button>`).join(""))}
    ${section("year", "Discovery year", `
      <div class="hist" id="hist" aria-hidden="true">${Array.from({ length: meta.year.bins }, (_, k) => `<i data-b="${k}"></i>`).join("")}</div>
      <div class="range"><input type="range" id="y0" min="${meta.year.min}" max="${meta.year.max}" value="${meta.year.min}" aria-label="Earliest discovery year"><input type="range" id="y1" min="${meta.year.min}" max="${meta.year.max}" value="${meta.year.max}" aria-label="Latest discovery year"></div>
      <div class="range-in"><label>From <input type="number" id="y0n" min="${meta.year.min}" max="${meta.year.max}" placeholder="${meta.year.min}"></label><label>To <input type="number" id="y1n" min="${meta.year.min}" max="${meta.year.max}" placeholder="${meta.year.max}"></label></div>
      <p class="hint" id="year-note"></p>
      <p class="hint">Recorded only in ${esc(totals.yearStates.join(", ") || "no source")}: ${n(yearsKnown)} of ${n(N)} sites (${pct(yearsKnown)}).</p>`)}
    ${section("production", "Production", ["yes", "no", "none"].map((k) => `<button type="button" class="fv" role="checkbox" aria-checked="false" data-f="production" data-v="${k}" data-i="${meta.production.values.map(prodKey).indexOf(k)}"><span class="box" aria-hidden="true"></span><span class="fv-l">${PROD[k]}</span><span class="fv-n"></span></button>`).join("") + `<p class="hint">Recorded only in ${esc(totals.prodStates.join(", ") || "no source")}: ${n(totals.prodKnown)} of ${n(N)} sites (${pct(totals.prodKnown)}).</p>`)}
    ${section("wtype", "Working type", `${meta.working_type.values.map((v, i) => `<button type="button" class="fv" role="checkbox" aria-checked="false" data-f="wtype" data-v="${v || "none"}" data-i="${i}"><span class="box" aria-hidden="true"></span><span class="fv-l">${WTYPE[v || "none"]}</span><span class="fv-n"></span></button>`).join("")}
      <p class="hint">Recorded only in ${esc(totals.wtStates.join(" and ") || "no source")}: ${n(wtKnown)} of ${n(N)} sites (${pct(wtKnown)}).</p>`, true)}
    ${section("kind", "Kind", `<p class="hint">Not available yet: gold has no site kind (mine, prospect, occurrence, battery). It needs <code>site_kind</code> in gold (SPEC-UX task UX5); working type above is the nearest recorded field.</p>`, true, true)}
    ${section("interest", "Interest tier", `<p class="hint">Not available yet: interest tiers are not calibrated (SPEC-INTEREST), so no site has one.</p>`, true, true)}`;

  // fold groups beyond SHOW
  const fold = (cat, open) => { root.querySelectorAll(`.cgroup[data-cat="${CSS.escape(cat)}"] .fv`).forEach((b) => { b.hidden = !open && +b.dataset.rank >= SHOW && !b.classList.contains("on") && !b.classList.contains("off"); }); };
  for (const g of groups) fold(g.cat, false);
  const opened = new Set();

  root.addEventListener("click", (e) => {
    const t = e.target.closest("button");
    if (!t || !root.contains(t)) return;
    if (t.id === "legacy-switch") return act((s) => { s.legacy = !s.legacy; });
    if (t.classList.contains("facet-h")) { const sec = t.closest(".facet"); const open = t.getAttribute("aria-expanded") !== "true"; t.setAttribute("aria-expanded", String(open)); sec.querySelector(".facet-b").hidden = !open; return; }
    if (t.dataset.clear) return act((s) => clearFacet(s, t.dataset.clear));
    if (t.dataset.more) { const cat = t.dataset.more; const open = !opened.has(cat); open ? opened.add(cat) : opened.delete(cat); fold(cat, open); t.textContent = open ? "Show fewer" : `Show ${t.closest(".cgroup").querySelectorAll(".fv").length - SHOW} more`; return; }
    const f = t.dataset.f, v = t.dataset.v;
    if (!f) return;
    if (f === "commodity") return act((s) => {
      const inc = s.cInc.includes(v), exc = s.cExc.includes(v);
      s.cInc = s.cInc.filter((x) => x !== v); s.cExc = s.cExc.filter((x) => x !== v);
      if (!inc && !exc) s.cInc.push(v); else if (inc) s.cExc.push(v);
    });
    const key = { status: "status", admin1: "admin1", production: "prod", wtype: "wtype" }[f];
    act((s) => {
      s[key] = s[key].includes(v) ? s[key].filter((x) => x !== v) : [...s[key], v];
      if (f === "status" && s.legacy && s.status.length && !meta.status.legacy[meta.status.values.indexOf(v)] && s.status.includes(v)) s.legacy = false;
    });
  });

  // commodity search
  const cq = root.querySelector("#comm-q");
  cq.addEventListener("input", () => {
    const q = cq.value.trim().toLowerCase();
    let shown = 0;
    root.querySelectorAll(".cgroup").forEach((g) => {
      let any = 0;
      g.querySelectorAll(".fv").forEach((b) => { const hit = q ? b.dataset.search.includes(q) : !(+b.dataset.rank >= SHOW && !opened.has(g.dataset.cat) && !b.classList.contains("on") && !b.classList.contains("off")); b.hidden = !hit; any += hit; });
      g.hidden = q && !any; const more = g.querySelector(".more"); if (more) more.hidden = !!q; shown += any;
    });
    root.querySelector("#comm-none").hidden = shown > 0;
  });

  // year range: sliders and boxes, applied when the user lets go or stops typing
  const y0 = root.querySelector("#y0"), y1 = root.querySelector("#y1"), y0n = root.querySelector("#y0n"), y1n = root.querySelector("#y1n");
  const yr = meta.year;
  const commitYear = (a, b) => act((s) => {
    a = a == null || Number.isNaN(a) ? null : Math.max(yr.min, Math.min(yr.max, a));
    b = b == null || Number.isNaN(b) ? null : Math.max(yr.min, Math.min(yr.max, b));
    if (a != null && b != null && a > b) [a, b] = [b, a];
    s.year = (a == null || a <= yr.min) && (b == null || b >= yr.max) ? null : [a ?? yr.min, b ?? yr.max];
  });
  const slide = () => { if (+y0.value > +y1.value) [y0.value, y1.value] = [y1.value, y0.value]; y0n.value = +y0.value === yr.min ? "" : y0.value; y1n.value = +y1.value === yr.max ? "" : y1.value; paintHist(+y0.value, +y1.value); };
  for (const r of [y0, y1]) { r.addEventListener("input", slide); r.addEventListener("change", () => commitYear(+y0.value, +y1.value)); }
  let yt;
  for (const b of [y0n, y1n]) b.addEventListener("input", () => { clearTimeout(yt); yt = setTimeout(() => commitYear(y0n.value === "" ? null : +y0n.value, y1n.value === "" ? null : +y1n.value), 500); });
  const bars = [...root.querySelectorAll("#hist i")];
  function paintHist(a, b) { bars.forEach((el, k) => { const lo = yr.base + k * yr.bin, hi = lo + yr.bin - 1; el.classList.toggle("in", hi >= a && lo <= b); }); }

  const btns = [...root.querySelectorAll(".fv")];
  const sectionN = Object.fromEntries([...root.querySelectorAll(".facet")].map((s) => [s.dataset.facet, s.querySelector(".facet-n")]));
  const clears = Object.fromEntries([...root.querySelectorAll(".facet")].map((s) => [s.dataset.facet, s.querySelector("[data-clear]")]));

  // ---- update from state and the latest counts
  return function update(s, c) {
    const sw = root.querySelector("#legacy-switch");
    sw.setAttribute("aria-checked", String(s.legacy));
    root.querySelector("#legacy-n").innerHTML = `<b>${n(c.legacyIn)}</b> of ${n(c.legacyPass)} sites`;
    root.querySelector("#legacy-n").title = "Legacy sites, of all sites matching the other filters";
    const sel = { status: s.status, admin1: s.admin1, production: s.prod, wtype: s.wtype };
    for (const b of btns) {
      const f = b.dataset.f, i = +b.dataset.i, v = b.dataset.v;
      const k = f === "commodity" ? c.commodity[i] : f === "status" ? c.status[i] : f === "admin1" ? c.admin1[i] : f === "production" ? c.production[i] : c.wtype[i];
      const on = f === "commodity" ? s.cInc.includes(v) : sel[f].includes(v), off = f === "commodity" && s.cExc.includes(v);
      const key = `${k}|${on}|${off}`;
      if (b._k === key) continue;   // only what changed is written, so an update stays cheap
      b._k = key;
      if (f === "commodity") b.setAttribute("aria-label", `${b._label ||= b.querySelector(".fv-l").textContent}, ${n(k)} sites: ${on ? "included; click to exclude" : off ? "excluded; click to clear" : "click to include"}`);
      else b.setAttribute("aria-checked", String(on));
      b.classList.toggle("on", on); b.classList.toggle("off", off);
      b.classList.toggle("zero", k === 0 && !on && !off);
      (b._n ||= b.querySelector(".fv-n")).textContent = n(k);
      if ((on || off) && b.hidden && !root.querySelector("#comm-q").value) b.hidden = false;
    }
    const active = { commodity: s.cInc.length + s.cExc.length, status: s.status.length, admin1: s.admin1.length, year: s.year ? 1 : 0, production: s.prod.length, wtype: s.wtype.length };
    for (const [k, el] of Object.entries(sectionN)) { if (!el) continue; el.textContent = active[k] ? String(active[k]) : ""; if (clears[k]) clears[k].hidden = !active[k]; }
    root.querySelector("#status-hint").hidden = !s.legacy;
    // histogram: counts against the other filters; the bars within the chosen range are inked
    const max = Math.max(1, ...c.hist);
    bars.forEach((el, k) => { if (el._v === c.hist[k] && el._m === max) return; el._v = c.hist[k]; el._m = max; el.style.setProperty("--h", `${(100 * c.hist[k]) / max}%`); el.title = `${yr.base + k * yr.bin}–${yr.base + k * yr.bin + yr.bin - 1}: ${n(c.hist[k])}`; });
    const a = s.year ? s.year[0] ?? yr.min : yr.min, b = s.year ? s.year[1] ?? yr.max : yr.max;
    if (document.activeElement !== y0 && document.activeElement !== y1) { y0.value = a; y1.value = b; }
    if (document.activeElement !== y0n && document.activeElement !== y1n) { y0n.value = s.year && a > yr.min ? a : ""; y1n.value = s.year && b < yr.max ? b : ""; }
    paintHist(a, b);
    const known = c.hist.reduce((x, y) => x + y, 0);
    root.querySelector("#year-note").textContent = s.year
      ? `A range keeps only sites with a recorded year: ${n(known)} of ${n(known + c.yearNone)} under the other filters.`
      : `${n(known)} of ${n(known + c.yearNone)} sites under the current filters have a year.`;
  };
}

function section(key, title, body, closed = false, disabled = false) {
  return `<section class="facet${disabled ? " disabled" : ""}" data-facet="${key}">
    <h3><button type="button" class="facet-h" aria-expanded="${!closed}">${title}<span class="facet-n"></span>${disabled ? '<span class="tag">not yet</span>' : ""}</button>
    ${disabled ? "" : `<button type="button" class="facet-clear" data-clear="${key}" hidden>Clear</button>`}</h3>
    <div class="facet-b"${closed ? " hidden" : ""}>${body}</div></section>`;
}

export function clearFacet(s, key) {
  if (key === "commodity") { s.cInc = []; s.cExc = []; }
  else if (key === "year") s.year = null;
  else if (key === "production") s.prod = [];
  else s[key] = [];
}

// ---- the chip row: the query in words; every chip removes itself
export function chipList(s, meta) {
  const chips = [];
  const cv = (code) => meta.commodity.values.find((v) => v.code === code) || { code, name: null };
  if (s.legacy) chips.push({ key: "legacy", label: "Legacy only", title: "Closed, abandoned and rehabilitated sites", drop: (x) => { x.legacy = false; } });
  for (const v of s.status) chips.push({ key: "status", label: meta.status.labels[meta.status.values.indexOf(v)] || v, pre: "Status", drop: (x) => { x.status = x.status.filter((y) => y !== v); } });
  s.cInc.forEach((v, k) => chips.push({ key: "commodity", label: commodityLabel(cv(v)), pre: k ? "or" : "Commodity", drop: (x) => { x.cInc = x.cInc.filter((y) => y !== v); } }));
  for (const v of s.cExc) chips.push({ key: "commodity", label: commodityLabel(cv(v)), pre: "not", neg: true, drop: (x) => { x.cExc = x.cExc.filter((y) => y !== v); } });
  if (s.year) chips.push({ key: "year", label: `${s.year[0] ?? meta.year.min}–${s.year[1] ?? meta.year.max}`, pre: "Discovered", drop: (x) => { x.year = null; } });
  for (const v of s.prod) chips.push({ key: "production", label: PROD[v] || v, drop: (x) => { x.prod = x.prod.filter((y) => y !== v); } });
  for (const v of s.wtype) chips.push({ key: "wtype", label: WTYPE[v] || v, pre: "Working", drop: (x) => { x.wtype = x.wtype.filter((y) => y !== v); } });
  if (s.q) chips.push({ key: "q", label: `“${s.q}”`, pre: "Name contains", drop: (x) => { x.q = ""; } });
  if (s.radius) chips.push({ key: "radius", label: `${+s.radius.km.toFixed(2)} km of ${fmtLL(s.radius.lat, s.radius.lon)}`, pre: "Within", drop: (x) => { x.radius = null; if (x.sort === "distance") x.sort = "name"; } });
  return chips;
}
export const fmtLL = (lat, lon, d = 2) => `${lat.toFixed(d).replace("-", "−")}, ${lon.toFixed(d).replace("-", "−")}`;

export function renderChips(root, s, meta, act, { clearable }) {
  const chips = chipList(s, meta);
  root.innerHTML = chips.map((c, k) => `<span class="chip${c.neg ? " neg" : ""}" data-k="${k}"${c.title ? ` title="${esc(c.title)}"` : ""}>${c.pre ? `<span class="chip-pre">${esc(c.pre)}</span>` : ""}<span class="chip-l">${esc(c.label)}</span><button type="button" class="chip-x" data-k="${k}" aria-label="Remove ${esc((c.pre ? c.pre + " " : "") + c.label)}">×</button></span>`).join("")
    + (!s.legacy ? `<button type="button" class="chip ghost" id="chip-legacy">+ Legacy only</button>` : "")
    + (clearable ? `<button type="button" class="chip-clear" id="chip-clear">Clear all</button>` : "");
  root.onclick = (e) => {
    const x = e.target.closest(".chip-x");
    if (x) return act((st) => chips[+x.dataset.k].drop(st));
    if (e.target.closest("#chip-legacy")) return act((st) => { st.legacy = true; });
    if (e.target.closest("#chip-clear")) return act((st) => { Object.assign(st, { legacy: true, status: [], admin1: [], cInc: [], cExc: [], year: null, prod: [], wtype: [], q: "", radius: null, sort: "name" }); });
  };
  return chips;
}
export { CATEGORY, WTYPE, PROD };
