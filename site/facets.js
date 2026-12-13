// Filtering (docs/SPEC-UX.md section 4, reworked on the owner's feedback; see docs/ux/DESIGN-NOTES.md).
//
// Three parts, one state:
//   - the query bar holds the filters as a sentence, one chip per facet ("Commodity · Gold, Copper
//     · not Iron"); a chip opens that facet's editor, × clears it; "+ Filter" opens a command
//     menu that searches every facet's values at once;
//   - the editor: every value of one facet with its live count, a search box where the list is
//     long, and for commodities an explicit Include / Exclude switch;
//   - the rail is a breakdown of the current results, small multiples of thin bars with live
//     counts; a bar click filters by that value. It fits without scrolling.
// Counts are disjunctive: each value's count is taken against all the other facets.
import { esc, n, h, groupLabel, groupDesc } from "./ui.js";

const CATEGORY = { precious: "Precious", base: "Base metals", battery: "Battery minerals", rare_earth: "Rare earths", industrial: "Industrial", energy: "Energy", other: "Other", unmapped: "Source codes not in the vocabulary" };
const WTYPE = { UNDERGROUND: "Underground", OPEN_CUT: "Open cut", QUARRY: "Quarry", DIGGINGS: "Diggings", ALLUVIAL: "Alluvial", OTHER: "Other", none: "Unknown" };
const PROD = { yes: "Yes", no: "No", none: "Unknown" };
// coverage said the same way for every optional field: from the data, never by source or region
const known = (k, total) => `known for ${n(k)} of ${n(total)}`;

export const commodityLabel = (v) => (!v.name ? v.code : v.name.toUpperCase() === v.code ? v.name : `${v.name} · ${v.code.length <= 2 ? v.code[0] + v.code.slice(1).toLowerCase() : v.code}`);
export const prodKey = (v) => (v === true ? "yes" : v === false ? "no" : "none");
export const fmtLL = (lat, lon, d = 2) => `${lat.toFixed(d).replace("-", "−")}, ${lon.toFixed(d).replace("-", "−")}`;
const KIND_TITLE = { shaft: "Shaft or underground workings", adit: "Adit or tunnel", alluvial: "Alluvial workings, deep leads, sluicing", diggings: "Diggings or a rush", opencut: "Open cut or pit", quarry: "Quarry", battery: "Battery, mill, smelter or treatment works" };
const abbr = (code) => (code ? code.split("-").pop() : "None");

// ---- the facet model: every list facet described once, used by rail, chips, editor and menu
function model(meta, totals) {
  const comm = meta.commodity.values.map((v, i) => ({ v: v.code, i, label: commodityLabel(v), short: v.name || v.code, group: CATEGORY[v.category] || v.category, total: totals.commodity[i], search: (commodityLabel(v) + " " + v.raw.join(" ")).toLowerCase(), raw: v.category === "unmapped" }));
  const a1 = meta.admin1.values.map((code, i) => ({ v: code ?? "_none", i, label: meta.admin1.names[i] || "No region recorded", short: abbr(code) })).sort((a, b) => (a.v === "_none") - (b.v === "_none") || a.label.localeCompare(b.label));
  return [
    { key: "commodity", title: "Commodity", count: "commodity", values: [...comm].sort((a, b) => b.total - a.total), groups: true, exclude: true, top: 5, search: true },
    { key: "kind", title: "Type", stateKey: "kind", count: "kind", values: meta.kinds.map((k, i) => ({ v: k.key, i, label: k.label, short: k.label, title: KIND_TITLE[k.key] })), note: "name or record",
      noteTitle: `A word in the site name, or the recorded working type (${known(totals.wtKnown, totals.total)} sites)` },
    { key: "status", title: "Status", stateKey: "status", count: "status", values: meta.status.values.map((s, i) => ({ v: s, i, label: meta.status.labels[i], short: meta.status.labels[i], title: (meta.status.descriptions || [])[i], status: s, legacy: meta.status.legacy[i] })) },
    { key: "admin1", title: "Region", stateKey: "admin1", count: "admin1", values: a1, inCrumbs: true },
    { key: "production", title: "Production", stateKey: "prod", count: "production", values: ["yes", "no", "none"].map((k) => ({ v: k, i: meta.production.values.map(prodKey).indexOf(k), label: PROD[k], short: PROD[k] })),
      note: known(totals.prodKnown, totals.total), noteTitle: `Production is ${known(totals.prodKnown, totals.total)} sites; the rest are Unknown` },
    { key: "depth", title: "Depth", stateKey: "depth", count: "depth", values: meta.depth.values.map((v, i) => ({ v: v ?? "none", i, label: meta.depth.labels[i], short: meta.depth.labels[i] })),
      note: known(totals.depthKnown, totals.total), noteTitle: `Depth is ${known(totals.depthKnown, totals.total)} sites; the rest are Unknown` },
  ];
}
const sel = (f, s) => (f.key === "commodity" ? s.cInc : s[f.stateKey]);

// Toggle a value: include (or, for commodities in exclude mode, exclude). Choosing a status that
// is not in the group (closed, abandoned, rehabilitated) turns the group toggle off, since together they would match nothing.
function toggle(f, v, s, meta, mode = "include") {
  if (f.key === "commodity") {
    const inc = s.cInc.includes(v), exc = s.cExc.includes(v);
    s.cInc = s.cInc.filter((x) => x !== v); s.cExc = s.cExc.filter((x) => x !== v);
    if (mode === "exclude") { if (!exc) s.cExc.push(v); } else if (!inc) s.cInc.push(v);
    return;
  }
  const k = f.stateKey;
  s[k] = s[k].includes(v) ? s[k].filter((x) => x !== v) : [...s[k], v];
  if (f.key === "status" && s.legacy && s.status.includes(v) && !meta.status.legacy[meta.status.values.indexOf(v)]) s.legacy = false;
}

export function clearFacet(s, key) {
  if (key === "commodity") { s.cInc = []; s.cExc = []; }
  else if (key === "year") s.year = null;
  else if (key === "production") s.prod = [];
  else s[key] = [];
}

// ======================================================================= the breakdown rail
export function buildRail(root, meta, totals, act) {
  const F = model(meta, totals);
  const byKey = Object.fromEntries(F.map((f) => [f.key, f]));
  const row = (f, x, extra = "") => `<button type="button" class="fv bar${extra}" data-f="${f.key}" data-v="${esc(x.v)}" data-i="${x.i}" role="checkbox" aria-checked="false" title="${esc(x.title || x.label)}">
      <span class="bar-l">${x.status ? `<span class="mark ${esc(x.status)}" aria-hidden="true"></span>` : ""}<span class="fv-l">${esc(x.label)}</span></span><span class="fv-n"></span><span class="bar-t" aria-hidden="true"><i></i></span></button>`;
  const block = (f, body, aside = "") => `<section class="fs" data-facet="${f.key}"><header class="fs-h"><h3 class="fs-t">${f.title}</h3>${f.note ? `<span class="fs-note" title="${esc(f.noteTitle || "")}">${esc(f.note)}</span>` : ""}${aside}<button type="button" class="fs-x" data-clear="${f.key}" hidden aria-label="Clear ${f.title}">Clear</button></header>${body}</section>`;
  const st = byKey.status;
  root.innerHTML = `
    ${block(byKey.commodity, `<div class="bars">${byKey.commodity.values.slice(0, byKey.commodity.top).map((x) => row(byKey.commodity, x)).join("")}</div>
      <button type="button" class="bar-more" data-edit="commodity">All ${n(byKey.commodity.values.length)} commodities, include or exclude…</button>`)}
    ${block(byKey.kind, `<div class="bars cols">${byKey.kind.values.map((x) => row(byKey.kind, x)).join("")}</div>`)}
    ${block(st, `<div class="bars">${st.values.filter((x) => x.legacy).map((x) => row(st, x)).join("")}
      <div class="bars-more" id="status-more" hidden>${st.values.filter((x) => !x.legacy).map((x) => row(st, x)).join("")}</div></div>
      <button type="button" class="bar-more" id="status-more-btn" aria-expanded="false" aria-controls="status-more">Other statuses</button>`,
      `<button class="switch sm" id="legacy-switch" role="switch" aria-checked="true" title="${esc(groupDesc())}"><span class="switch-l">${esc(groupLabel())}</span><span class="switch-track"><span class="switch-knob"></span></span></button>`)}
    ${block(byKey.admin1, `<div class="bars cols">${byKey.admin1.values.map((x) => row(byKey.admin1, { ...x, label: x.short })).join("")}</div>`)}
    <section class="fs" data-facet="year"><header class="fs-h"><h3 class="fs-t">Discovered</h3><span class="fs-note" title="Discovery year is ${known(totals.yearKnown, totals.total)} sites"><span id="year-note"></span></span><button type="button" class="fs-x" data-clear="year" hidden>Clear</button></header>
      <div class="hist" id="hist" aria-hidden="true">${Array.from({ length: meta.year.bins }, (_, k) => `<i data-b="${k}"></i>`).join("")}</div>
      <div class="range"><input type="range" id="y0" min="${meta.year.min}" max="${meta.year.max}" value="${meta.year.min}" aria-label="Earliest discovery year"><input type="range" id="y1" min="${meta.year.min}" max="${meta.year.max}" value="${meta.year.max}" aria-label="Latest discovery year"></div>
      <div class="range-in" hidden><input type="number" id="y0n" min="${meta.year.min}" max="${meta.year.max}" aria-label="From year"><input type="number" id="y1n" min="${meta.year.min}" max="${meta.year.max}" aria-label="To year"></div></section>
    ${block(byKey.production, `<div class="bars cols">${byKey.production.values.map((x) => row(byKey.production, x)).join("")}</div>`)}
    ${block(byKey.depth, `<div class="bars cols">${byKey.depth.values.map((x) => row(byKey.depth, x)).join("")}</div>`)}`;

  const editor = makeEditor(F, meta, act);
  root.addEventListener("click", (e) => {
    const t = e.target.closest("button");
    if (!t || !root.contains(t)) return;
    if (t.id === "legacy-switch") return act((s) => { s.legacy = !s.legacy; });
    if (t.id === "status-more-btn") { const m = root.querySelector("#status-more"); m.hidden = !m.hidden; t.setAttribute("aria-expanded", String(!m.hidden)); t.textContent = m.hidden ? "Other statuses" : "Fewer statuses"; return; }
    if (t.dataset.edit) return editor.open(t.dataset.edit, t);
    if (t.dataset.clear) return act((s) => clearFacet(s, t.dataset.clear));
    const f = byKey[t.dataset.f];
    if (f) act((s) => toggle(f, t.dataset.v, s, meta, f.key === "commodity" && s.cExc.includes(t.dataset.v) ? "exclude" : "include"));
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
  const rows = [...root.querySelectorAll(".fv.bar")];
  const clears = Object.fromEntries([...root.querySelectorAll(".fs")].map((x) => [x.dataset.facet, x.querySelector("[data-clear]")]));

  const update = (s, c) => {
    root.querySelector("#legacy-switch").setAttribute("aria-checked", String(s.legacy));
    root.querySelector("#legacy-switch").title = `${groupLabel()} (${groupDesc().split(";")[0].toLowerCase()}): ${n(c.legacyIn)} of ${n(c.legacyPass)} sites matching the other filters`;
    // bar lengths are relative to the largest value in each facet
    const max = {};
    for (const f of F) { const arr = c[f.count]; let m = 1; for (const x of f.values) if (x.i >= 0 && arr[x.i] > m) m = arr[x.i]; max[f.key] = m; }
    for (const b of rows) {
      const f = byKey[b.dataset.f], i = +b.dataset.i, v = b.dataset.v, k = c[f.count][i] ?? 0;
      const on = sel(f, s).includes(v), off = f.key === "commodity" && s.cExc.includes(v);
      const key = `${k}|${on}|${off}|${max[f.key]}`;
      if (b._k === key) continue;   // only what changed is written, so an update stays cheap
      b._k = key;
      b.setAttribute("aria-checked", String(on));
      b.classList.toggle("on", on); b.classList.toggle("off", off); b.classList.toggle("zero", k === 0 && !on && !off);
      (b._n ||= b.querySelector(".fv-n")).textContent = n(k);
      (b._bar ||= b.querySelector(".bar-t i")).style.setProperty("--w", `${(100 * k) / max[f.key]}%`);
      b.setAttribute("aria-label", `${b.title}: ${n(k)} sites${on ? ", included" : off ? ", excluded" : ""}`);
    }
    // a commodity chosen in the editor that is not among the top rows joins them
    const cbars = root.querySelector('[data-facet="commodity"] .bars');
    for (const v of [...s.cInc, ...s.cExc]) if (!cbars.querySelector(`[data-v="${CSS.escape(v)}"]`)) {
      const x = byKey.commodity.values.find((y) => y.v === v);
      if (x) { cbars.append(h(row(byKey.commodity, x, " extra"))); rows.push(cbars.lastElementChild); return update(s, c); }
    }
    const active = { commodity: s.cInc.length + s.cExc.length, kind: s.kind.length, status: s.status.length, admin1: s.admin1.length, year: s.year ? 1 : 0, production: s.prod.length, depth: s.depth.length };
    for (const [k, el] of Object.entries(clears)) if (el) el.hidden = !active[k];
    if (s.status.some((v) => !meta.status.legacy[meta.status.values.indexOf(v)])) { root.querySelector("#status-more").hidden = false; }
    const hmax = Math.max(1, ...c.hist);
    bars.forEach((el, k) => { if (el._v === c.hist[k] && el._m === hmax) return; el._v = c.hist[k]; el._m = hmax; el.style.setProperty("--h", `${(100 * c.hist[k]) / hmax}%`); el.title = `${yr.base + k * yr.bin}–${yr.base + k * yr.bin + yr.bin - 1}: ${n(c.hist[k])}`; });
    const a = s.year ? s.year[0] ?? yr.min : yr.min, b = s.year ? s.year[1] ?? yr.max : yr.max;
    if (document.activeElement !== y0 && document.activeElement !== y1) { y0.value = a; y1.value = b; }
    if (document.activeElement !== y0n && document.activeElement !== y1n) { y0n.value = s.year && a > yr.min ? a : ""; y1n.value = s.year && b < yr.max ? b : ""; }
    paintHist(a, b);
    root.querySelector("#year-note").textContent = `${s.year ? `${a}–${b}` : `${yr.min}–${yr.max}`} · ${n(c.hist.reduce((x, y) => x + y, 0))} known`;
    editor.update(s, c);
  };
  update.editor = editor;
  update.model = F;
  return update;
}

// ======================================================================= the facet editor
// A popover with every value of one facet: search where the list is long, live counts, and for
// commodities an explicit Include / Exclude switch. Opens beside its anchor.
function makeEditor(F, meta, act) {
  const el = h(`<div class="pop editor" role="dialog" aria-modal="false" hidden></div>`);
  document.body.append(el);
  let f = null, mode = "include", S = null, C = null, anchor = null;
  const byKey = Object.fromEntries(F.map((x) => [x.key, x]));
  function render() {
    if (!f) return;
    const q = (el.querySelector(".ed-q")?.value || "").trim().toLowerCase();
    const groups = f.groups ? [...new Set(f.values.map((x) => x.group))] : [null];
    el.querySelector(".ed-list").innerHTML = groups.map((g) => {
      const vals = f.values.filter((x) => (g == null || x.group === g) && (!q || (x.search || x.label.toLowerCase()).includes(q)));
      if (!vals.length) return "";
      return `${g ? `<div class="ed-g">${esc(g)}</div>` : ""}${vals.map((x) => {
        const k = C ? C[f.count][x.i] ?? 0 : 0, on = sel(f, S).includes(x.v), off = f.key === "commodity" && S.cExc.includes(x.v);
        return `<button type="button" class="ed-i${on ? " on" : ""}${off ? " off" : ""}${k === 0 && !on && !off ? " zero" : ""}${x.raw ? " raw" : ""}" data-v="${esc(x.v)}" role="menuitemcheckbox" aria-checked="${on || off}">
          <span class="ed-box" aria-hidden="true"></span>${x.status ? `<span class="mark ${esc(x.status)}" aria-hidden="true"></span>` : ""}<span class="ed-l">${off ? "not " : ""}${esc(x.label)}</span><span class="fv-n">${n(k)}</span></button>`;
      }).join("")}`;
    }).join("") || `<p class="hint">Nothing matches “${esc(q)}”.</p>`;
    el.querySelectorAll(".ed-mode button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
  }
  function place() {
    if (!anchor) return;
    if (matchMedia("(max-width: 760px)").matches) { el.style.left = "8px"; el.style.right = "8px"; el.style.top = `${Math.max(8, anchor.getBoundingClientRect().bottom + 6)}px`; return; }
    el.style.right = "";
    const r = anchor.getBoundingClientRect(), rail = anchor.closest(".rail");
    const w = el.offsetWidth, hgt = el.offsetHeight;
    let left = rail ? rail.getBoundingClientRect().right + 8 : r.left, top = rail ? r.top - 12 : r.bottom + 6;
    left = Math.min(left, window.innerWidth - w - 8);
    top = Math.max(8, Math.min(top, window.innerHeight - hgt - 8));
    el.style.left = `${left}px`; el.style.top = `${top}px`;
  }
  function open(key, from) {
    f = byKey[key]; anchor = from; mode = "include";
    el.innerHTML = `<div class="ed-h"><span class="ed-t">${f.title}</span>${f.exclude ? `<span class="ed-mode seg" role="group" aria-label="Mode"><button type="button" data-mode="include">Include</button><button type="button" data-mode="exclude">Exclude</button></span>` : ""}<button type="button" class="icon-btn ed-x" aria-label="Close">×</button></div>
      ${f.search ? `<input class="ed-q" type="search" placeholder="Search ${f.title.toLowerCase()} or code" aria-label="Search ${f.title}" autocomplete="off">` : ""}
      <div class="ed-list" role="menu"></div>
      <div class="ed-f"><button type="button" class="ed-clear">Clear ${f.title.toLowerCase()}</button><button type="button" class="ed-done">Done</button></div>`;
    el.hidden = false;
    render(); place();
    (el.querySelector(".ed-q") || el.querySelector(".ed-i"))?.focus();
  }
  function close() { if (el.hidden) return; el.hidden = true; const a = anchor; f = null; anchor = null; if (a && a.isConnected) a.focus(); }
  el.addEventListener("click", (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.classList.contains("ed-x") || t.classList.contains("ed-done")) return close();
    if (t.dataset.mode) { mode = t.dataset.mode; return render(); }
    if (t.classList.contains("ed-clear")) return act((s) => clearFacet(s, f.key === "production" ? "production" : f.key === "commodity" ? "commodity" : f.stateKey));
    if (t.classList.contains("ed-i")) { const v = t.dataset.v, key = f.key; act((s) => toggle(byKey[key], v, s, meta, mode)); }
  });
  el.addEventListener("input", (e) => { if (e.target.classList.contains("ed-q")) render(); });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.stopPropagation(); close(); }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const items = [...el.querySelectorAll(".ed-i")], k = items.indexOf(document.activeElement);
      e.preventDefault(); items[(k + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
    }
  });
  document.addEventListener("pointerdown", (e) => { if (!el.hidden && !el.contains(e.target) && !(anchor && anchor.contains(e.target))) close(); });
  window.addEventListener("resize", place);
  return { open, close, update(s, c) { S = s; C = c; if (!el.hidden) { const fo = document.activeElement?.dataset?.v; render(); if (fo) el.querySelector(`.ed-i[data-v="${CSS.escape(fo)}"]`)?.focus(); } }, get isOpen() { return !el.hidden; } };
}

// ======================================================================= query bar chips
// One chip per facet, reading as the query: "Commodity · Gold, Copper · not Iron". A chip opens
// its facet's editor; × clears it. "+ Filter" opens a menu that searches every facet at once.
export function chipList(s, meta, F) {
  const chips = [];
  const label = (key, v) => { const f = F.find((x) => x.key === key); const x = f && f.values.find((y) => y.v === v); return x ? x.short || x.label : v; };
  const list = (arr, max = 3) => (arr.length > max ? `${arr.slice(0, max).join(", ")} +${arr.length - max}` : arr.join(", "));
  if (s.legacy) chips.push({ key: "legacy", label: groupLabel(), title: groupDesc(), drop: (x) => { x.legacy = false; } });
  if (s.cInc.length || s.cExc.length) chips.push({ key: "commodity", edit: "commodity", pre: "Commodity", label: [s.cInc.length ? list(s.cInc.map((v) => label("commodity", v))) : "", s.cExc.length ? `not ${list(s.cExc.map((v) => label("commodity", v)), 2)}` : ""].filter(Boolean).join(" · "), neg: !s.cInc.length, drop: (x) => { x.cInc = []; x.cExc = []; } });
  if (s.kind.length) chips.push({ key: "kind", edit: "kind", pre: "Type", label: list(s.kind.map((v) => label("kind", v)), 2), drop: (x) => { x.kind = []; } });
  if (s.status.length) chips.push({ key: "status", edit: "status", pre: "Status", label: list(s.status.map((v) => label("status", v)), 2), drop: (x) => { x.status = []; } });
  if (s.year) chips.push({ key: "year", pre: "Discovered", label: `${s.year[0] ?? meta.year.min}–${s.year[1] ?? meta.year.max}`, drop: (x) => { x.year = null; } });
  if (s.prod.length) chips.push({ key: "production", edit: "production", pre: "Production", label: list(s.prod.map((v) => PROD[v] || v)), drop: (x) => { x.prod = []; } });
  if (s.wtype.length) chips.push({ key: "wtype", pre: "Working", label: list(s.wtype.map((v) => WTYPE[v] || v)), drop: (x) => { x.wtype = []; } });
  if (s.depth.length) chips.push({ key: "depth", edit: "depth", pre: "Depth", label: list(s.depth.map((v) => label("depth", v))), drop: (x) => { x.depth = []; } });
  if (s.q) chips.push({ key: "q", pre: "Name contains", label: `“${s.q}”`, drop: (x) => { x.q = ""; } });
  if (s.radius) chips.push({ key: "radius", pre: "Within", label: `${+s.radius.km.toFixed(2)} km of ${fmtLL(s.radius.lat, s.radius.lon)}`, drop: (x) => { x.radius = null; if (x.sort === "distance") x.sort = "name"; } });
  return chips;
}

const RESET = { legacy: true, status: [], admin1: [], cInc: [], cExc: [], year: null, prod: [], wtype: [], depth: [], kind: [], q: "", radius: null, sort: "name" };
export function renderChips(root, s, meta, act, { clearable, rail }) {
  const F = rail.model, editor = rail.editor;
  const chips = chipList(s, meta, F);
  root.innerHTML = `<button type="button" class="chip add" id="add-filter" aria-haspopup="true">+ Filter</button>`
    + chips.map((c, k) => `<span class="chip${c.neg ? " neg" : ""}" data-k="${k}"${c.title ? ` title="${esc(c.title)}"` : ""}>${c.edit ? `<button type="button" class="chip-b" data-edit="${c.edit}" aria-label="Edit ${esc(c.pre)}">` : `<span class="chip-b">`}${c.pre ? `<span class="chip-pre">${esc(c.pre)}</span>` : ""}<span class="chip-l">${esc(c.label)}</span>${c.edit ? "</button>" : "</span>"}<button type="button" class="chip-x" data-k="${k}" aria-label="Remove ${esc((c.pre ? c.pre + " " : "") + c.label)}">×</button></span>`).join("")
    + (!s.legacy ? `<button type="button" class="chip ghost" id="chip-legacy">+ ${esc(groupLabel())}</button>` : "");
  const clear = document.getElementById("chip-clear");
  clear.hidden = !clearable;
  clear.onclick = () => act((st) => { Object.assign(st, RESET); });
  root.onclick = (e) => {
    const x = e.target.closest(".chip-x");
    if (x) return act((st) => chips[+x.dataset.k].drop(st));
    const ed = e.target.closest("[data-edit]");
    if (ed) return editor.open(ed.dataset.edit, ed);
    if (e.target.closest("#chip-legacy")) return act((st) => { st.legacy = true; });
    if (e.target.closest("#add-filter")) return openMenu(e.target.closest("#add-filter"), F, meta, act, editor);
  };
  return chips;
}

// ---- "+ Filter": one search over every facet's values; with no query, the facets themselves
let menu = null;
function openMenu(anchor, F, meta, act, editor) {
  if (!menu) { menu = h(`<div class="pop menu-pop" role="dialog" aria-label="Add a filter" hidden><input class="mp-q" type="search" placeholder="Filter by commodity, type, status, state…" aria-label="Search filters" autocomplete="off"><div class="mp-list" role="listbox"></div></div>`); document.body.append(menu); }
  let items = [], k = 0;
  const q = menu.querySelector(".mp-q"), list = menu.querySelector(".mp-list");
  const paint = () => {
    const t = q.value.trim().toLowerCase();
    items = [];
    if (!t) for (const f of F) items.push({ group: "Filter by", html: `${esc(f.title)}<span class="mp-a">${f.values.length} values</span>`, run: () => editor.open(f.key, anchor) });
    else for (const f of F) for (const x of f.values) if ((x.search || x.label.toLowerCase()).includes(t) || String(x.v).toLowerCase() === t) items.push({ group: f.title, html: `${x.status ? `<span class="mark ${esc(x.status)}" aria-hidden="true"></span>` : ""}${esc(x.label)}`, run: () => act((s) => toggle(f, x.v, s, meta)) });
    items = items.slice(0, 40);
    let g = "";
    list.innerHTML = items.map((it, j) => `${it.group !== g ? `<div class="ed-g">${esc((g = it.group))}</div>` : ""}<div class="mp-i" role="option" data-j="${j}" aria-selected="${j === k}">${it.html}</div>`).join("") || `<p class="hint">No filter matches “${esc(q.value)}”. The search box above finds sites by name.</p>`;
  };
  const close = () => { menu.hidden = true; document.removeEventListener("pointerdown", outside); };
  const outside = (e) => { if (!menu.contains(e.target) && e.target !== anchor) close(); };
  const choose = (j) => { const it = items[j]; if (!it) return; close(); it.run(); };
  q.value = ""; k = 0; paint();
  menu.hidden = false;
  const r = anchor.getBoundingClientRect();
  menu.style.left = `${Math.min(r.left, window.innerWidth - menu.offsetWidth - 8)}px`; menu.style.top = `${r.bottom + 6}px`;
  q.focus();
  q.oninput = () => { k = 0; paint(); };
  q.onkeydown = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); k = (k + (e.key === "ArrowDown" ? 1 : -1) + items.length) % Math.max(1, items.length); paint(); list.querySelector(`[data-j="${k}"]`)?.scrollIntoView({ block: "nearest" }); }
    else if (e.key === "Enter") { e.preventDefault(); choose(k); }
    else if (e.key === "Escape") { e.stopPropagation(); close(); anchor.focus(); }
  };
  list.onmousedown = (e) => { const it = e.target.closest(".mp-i"); if (it) { e.preventDefault(); choose(+it.dataset.j); } };
  setTimeout(() => document.addEventListener("pointerdown", outside), 0);
}
export { CATEGORY, WTYPE, PROD };
