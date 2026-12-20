// Area (docs/SPEC-UX.md section 3): breadcrumbs whose crumbs are menus of siblings with live
// counts, the one jump box (site names and ids, state names, coordinates), the radius panel and
// the state cards of the zoomed-out entry view.
import { esc, n, h } from "./ui.js";
import { fmtLL } from "./facets.js";
import { hl } from "./match.js";
import { parseQuery, applyParsed, sentence, examples } from "./smart.js";

// ---- coordinates in common forms: "-16.1, 144.8", "16.1S 144.8E", "16°06'S 144°48'E", "144.8 -16.1"
const C = String.raw`([NSEW])?\s*([-+−]?\d+(?:\.\d+)?)(?:\s*°\s*(?:(\d+(?:\.\d+)?)\s*['′]\s*)?(?:(\d+(?:\.\d+)?)\s*["″]\s*)?)?\s*([NSEW])?`;
const RE = new RegExp(String.raw`^\s*${C}\s*[,;\s]\s*${C}\s*$`, "i");
export function parseCoords(s) {
  const m = RE.exec(s || "");
  if (!m) return null;
  const one = (pre, d, mi, se, post) => {
    const hemi = (pre || post || "").toUpperCase();
    let v = Math.abs(parseFloat(d.replace("−", "-"))) + (mi ? +mi / 60 : 0) + (se ? +se / 3600 : 0);
    if (/^[-−]/.test(d) || hemi === "S" || hemi === "W") v = -v;
    return { v, axis: hemi === "N" || hemi === "S" ? "lat" : hemi === "E" || hemi === "W" ? "lon" : null };
  };
  const a = one(m[1], m[2], m[3], m[4], m[5]), b = one(m[6], m[7], m[8], m[9], m[10]);
  let lat = a, lon = b;
  if (a.axis === "lon" || b.axis === "lat" || (!a.axis && !b.axis && Math.abs(a.v) > 90 && Math.abs(b.v) <= 90)) [lat, lon] = [b, a];
  if (Math.abs(lat.v) > 90 || Math.abs(lon.v) > 180) return null;
  return { lat: lat.v, lon: lon.v };
}

// ---- breadcrumbs
export function renderCrumbs(root, s, ctx) {
  const { meta, counts, outside } = ctx;
  const countries = meta.country.values.map((c, i) => ({ code: c, name: meta.country.names[i] || c }));
  const a1 = meta.admin1.values.map((code, i) => ({ code: code ?? "_none", name: meta.admin1.names[i] || "No region recorded", n: counts ? counts.admin1[i] : null }));
  const country = countries.length === 1 ? countries[0].name : "All countries";
  const chosen = s.admin1.map((c) => a1.find((a) => a.code === c)).filter(Boolean);
  const stateLabel = chosen.length === 0 ? "All regions" : chosen.length === 1 ? chosen[0].name : `${chosen.length} regions`;
  const total = a1.reduce((x, a) => x + (a.n || 0), 0);
  root.innerHTML = `
    <div class="crumb"><button type="button" class="crumb-b" aria-haspopup="true" aria-expanded="false">${esc(country)}<i aria-hidden="true">▾</i></button>
      <div class="menu" hidden>
        ${countries.map((c) => `<button type="button" class="menu-i" data-go="country"><span>${esc(c.name)}</span><span class="mute">${counts ? n(total) : ""}</span></button>`).join("")}
        ${outside ? `<a class="menu-i" href="#/outside"><span>Outside catalogued countries</span><span class="mute">${n(outside)}</span></a><p class="menu-note">Listed by a national source but outside every country in the catalogue; kept out of the map.</p>` : ""}
      </div></div>
    <span class="crumb-sep" aria-hidden="true">›</span>
    <div class="crumb"><button type="button" class="crumb-b${chosen.length ? " on" : ""}" aria-haspopup="true" aria-expanded="false">${esc(stateLabel)}<i aria-hidden="true">▾</i></button>
      <div class="menu" hidden>
        <button type="button" class="menu-i${chosen.length ? "" : " cur"}" data-a1=""><span>All regions</span><span class="mute">${counts ? n(total) : ""}</span></button>
        ${a1.sort((x, y) => (x.code === "_none") - (y.code === "_none") || x.name.localeCompare(y.name)).map((a) => `<button type="button" class="menu-i${s.admin1.includes(a.code) ? " cur" : ""}${a.n === 0 ? " zero" : ""}" data-a1="${esc(a.code)}"><span>${esc(a.name)}</span><span class="mute">${a.n == null ? "" : n(a.n)}</span></button>`).join("")}
      </div></div>`;
  root.querySelectorAll(".crumb").forEach((c) => {
    const b = c.querySelector(".crumb-b"), m = c.querySelector(".menu");
    b.addEventListener("click", (e) => { e.stopPropagation(); const open = m.hidden; closeMenus(); m.hidden = !open; b.setAttribute("aria-expanded", String(open)); if (open) m.querySelector(".menu-i")?.focus(); });
    m.addEventListener("keydown", (e) => {
      const items = [...m.querySelectorAll(".menu-i")], k = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); items[(k + 1) % items.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); items[(k - 1 + items.length) % items.length].focus(); }
      if (e.key === "Escape") { e.stopPropagation(); closeMenus(); b.focus(); }
    });
  });
  root.onclick = (e) => {
    const t = e.target.closest(".menu-i");
    if (!t) return;
    closeMenus();
    if (t.dataset.go === "country") return ctx.onCountry();
    if (t.dataset.a1 !== undefined) ctx.onState(t.dataset.a1 || null);
  };
}
export function closeMenus() { document.querySelectorAll(".crumb .menu").forEach((m) => { m.hidden = true; m.previousElementSibling.setAttribute("aria-expanded", "false"); }); }
document.addEventListener("click", (e) => { if (!e.target.closest(".crumb")) closeMenus(); });

// ---- jump box
export function wireJump(input, list, ctx) {
  let items = [], k = -1, token = 0;
  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); k = -1; input.removeAttribute("aria-activedescendant"); token++; };
  const show = () => {
    const q = input.value.trim(), mine = ++token;
    items = q ? suggest(q, ctx) : starters(ctx);
    if (!items.length) return close();
    let html = "", group = "";
    items.forEach((it, j) => {
      if (it.group !== group) { group = it.group; html += `<div class="jl-g" role="presentation">${esc(group)}</div>`; }
      html += `<div class="jl-i${it.cls ? " " + it.cls : ""}" role="option" id="jl-${j}" data-j="${j}" aria-selected="false"><span class="jl-l">${it.html}</span>${it.aside ? `<span class="jl-a">${it.aside}</span>` : ""}</div>`;
    });
    html += `<div class="jl-foot" aria-hidden="true"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> choose</span><span><kbd>Esc</kbd> close</span><span class="jl-foot-end"><kbd>?</kbd> shortcuts</span></div>`;
    list.innerHTML = html; list.hidden = false; input.setAttribute("aria-expanded", "true"); k = -1;
    // live counts for the filters read from the words arrive from the facet engine
    items.forEach((it, j) => it.count && it.count.then((c) => {
      if (mine !== token || c == null) return;
      const el = list.querySelector(`#jl-${j}`);
      if (!el) return;
      el.querySelector(".jl-a").textContent = `${n(c)} ${c === 1 ? "site" : "sites"}`;
      el.classList.toggle("zero", c === 0);
    }, () => {}));
  };
  const move = (d) => {
    if (list.hidden) return show();
    k = (k + d + items.length) % items.length;
    list.querySelectorAll(".jl-i").forEach((el) => el.setAttribute("aria-selected", String(+el.dataset.j === k)));
    const el = list.querySelector(`#jl-${k}`); el?.scrollIntoView({ block: "nearest" });
    input.setAttribute("aria-activedescendant", `jl-${k}`);
  };
  const choose = (j) => {
    const it = items[j];
    if (!it) return;
    if (it.fill != null) { input.value = it.fill; input.focus(); return show(); }   // an example: shown, not run
    close(); input.value = ""; input.blur(); it.run();
  };
  let t;
  input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(show, 60); });
  input.addEventListener("focus", show);
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter") { e.preventDefault(); if (list.hidden) show(); choose(k >= 0 ? k : input.value.trim() ? 0 : -1); }
    else if (e.key === "Escape") { e.stopPropagation(); if (!list.hidden && input.value) close(); else { close(); input.value = ""; input.blur(); } }
  });
  list.addEventListener("mousedown", (e) => { const el = e.target.closest(".jl-i"); e.preventDefault(); if (el) choose(+el.dataset.j); });
  input.addEventListener("blur", () => setTimeout(close, 120));
}

const siteItem = (i, group, ctx) => {
  const { X, meta } = ctx, st = ctx.statusOf(i);
  return { group, html: `${esc(X.name[i] || "(unnamed)")} <span class="mark ${st.code}">${esc(st.label)}</span>`,
    aside: `${esc((meta.admin1.values[X.admin1[i]] || "").split("-")[1] || "")}${ctx.inFilter(i) ? "" : " · outside filters"}`, run: () => ctx.site(i) };
};

// The empty box, on focus: example filters in words (written from the data), near me, and the
// sites opened lately on this device.
function starters(ctx) {
  const F = ctx.F, out = [];
  if (!F || !ctx.X) return out;
  for (const ex of examples(F, ctx.allCounts, ctx.meta.year)) out.push({ group: "Try a filter in words", html: `<span class="jl-ex">${esc(ex)}</span>`, aside: "example", fill: ex });
  out.push({ group: "Go", html: "Sites within 20 km of me", aside: "uses your location", run: async () => { const ll = await ctx.locate(); if (ll) ctx.radiusAt(ll, 20); } });
  for (const i of ctx.recent()) out.push(siteItem(i, "Opened lately", ctx));
  return out;
}

function suggest(q, ctx) {
  const { X, meta, statusOf, inFilter } = ctx, out = [];
  const ll = parseCoords(q);
  if (ll) {
    out.push({ group: "Coordinates", html: `Go to <span class="mono">${fmtLL(ll.lat, ll.lon, 5)}</span>`, run: () => ctx.goTo(ll) });
    out.push({ group: "Coordinates", html: `Sites within 20 km of <span class="mono">${fmtLL(ll.lat, ll.lon, 3)}</span>`, aside: "radius", run: () => ctx.radiusAt(ll, 20) });
  }
  const lq = q.toLowerCase();
  // the words read as filters: one line that says the query back, with its live count
  const lex = ctx.lex(), P = lex && !ll ? parseQuery(q, lex, meta.year) : null, smart = [];
  if (P && P.n && !(P.n === 1 && P.admin1.length === 1 && !P.rest.length)) {
    const centre = () => (P.nearMe ? ctx.locate() : P.km ? ctx.mapCentre() : null);
    const run = (fresh) => async () => { const c = await centre(); if (P.nearMe && !c) return; ctx.applyFilter((s) => applyParsed(s, P, { fresh, centre: c }), { radius: !!c }); };
    const count = (fresh) => (P.nearMe ? null : ctx.preview((s) => applyParsed(s, P, { fresh, centre: P.km ? ctx.mapCentre() : null })));
    smart.push({ group: "Show", cls: "smart", html: `<b>${esc(sentence(P, ctx.groupWord()))}</b>`, aside: P.nearMe ? "uses your location" : "…", count: count(true), run: run(true) });
    if (!ctx.isDefault()) smart.push({ group: "Show", cls: "smart add", html: "The same, within the current filters", aside: P.nearMe ? "" : "…", count: count(false), run: run(false) });
  }
  if (smart.length && !P.rest.length) out.push(...smart);
  meta.admin1.values.forEach((code, i) => {
    const name = meta.admin1.names[i];
    if (code && name && (name.toLowerCase().includes(lq) || code.toLowerCase() === lq || code.split("-")[1]?.toLowerCase() === lq))
      out.push({ group: "Regions", html: esc(name), aside: `${n(ctx.stateCount(i))} sites`, run: () => ctx.state(code) });
  });
  if (!ll && lq.length >= 2) {
    const N = X.name.length, idq = lq.replace(/^ama-/, "").toUpperCase(), hits = [];
    if (!ctx.lnames) ctx.lnames = X.name.map((s) => s.toLowerCase());
    const L = ctx.lnames;
    for (let i = 0; i < N && hits.length < 400; i++) {
      const nm = L[i];
      let r = -1;
      if (X.ids[i] === idq) r = 0;
      else if (nm.startsWith(lq)) r = 1;
      else { const p = nm.indexOf(lq); if (p > 0) r = nm[p - 1] === " " || nm[p - 1] === "(" ? 2 : 3; }
      if (r >= 0) hits.push([r, i]);
    }
    hits.sort((a, b) => a[0] - b[0] || (inFilter(b[1]) - inFilter(a[1])) || L[a[1]].length - L[b[1]].length || a[1] - b[1]);
    for (const [, i] of hits.slice(0, 7)) {
      const st = statusOf(i);
      const at = L[i].indexOf(lq);   // the searched text, marked in the suggestion
      out.push({ group: "Sites", html: `${X.name[i] ? hl(X.name[i], at >= 0 ? [[at, at + lq.length]] : []) : "(unnamed)"} <span class="mark ${st.code}">${esc(st.label)}</span>`,
        aside: `${esc((meta.admin1.values[X.admin1[i]] || "").split("-")[1] || "")}${inFilter(i) ? "" : " · outside filters"}`, run: () => ctx.site(i, q) });
    }
    if (smart.length && P.rest.length) out.push(...smart);
    if (!smart.length || P.rest.length) out.push({ group: "Filter", html: `Name contains “${esc(q)}”`, aside: "filter", run: () => ctx.nameFilter(q) });
  }
  return out;
}

// ---- radius panel
export function renderRadius(panel, s, act, onMove) {
  if (!s.radius) { panel.hidden = true; panel.innerHTML = ""; return; }
  const r = s.radius;
  panel.hidden = false;
  panel.innerHTML = `<div class="panel-h"><span class="label">Radius</span><button type="button" class="icon-btn" data-r="remove" aria-label="Remove radius">×</button></div>
    <label class="rk">Within <input type="number" id="rkm" min="0.1" max="1000" step="any" value="${+r.km.toFixed(2)}" aria-label="Radius in kilometres"> km of</label>
    <div class="mono rc">${fmtLL(r.lat, r.lon, 4)}</div>
    <div class="seg" role="group" aria-label="Radius presets">${[2, 5, 10, 20, 50, 100].map((k) => `<button type="button" data-km="${k}" aria-pressed="${r.km === k}">${k}</button>`).join("")}</div>
    <button type="button" class="btn-s" data-r="move">Move centre</button>`;
  panel.onclick = (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.km) act((x) => { x.radius = { ...x.radius, km: +t.dataset.km }; }, { fitRadius: true });
    if (t.dataset.r === "remove") act((x) => { x.radius = null; if (x.sort === "distance") x.sort = "name"; });
    if (t.dataset.r === "move") onMove();
  };
  const inp = panel.querySelector("#rkm");
  inp.onchange = () => { const v = +inp.value; if (v > 0) act((x) => { x.radius = { ...x.radius, km: Math.min(1000, v) }; }, { fitRadius: true }); };
}

// ---- entry view: one card per state at the median position of its sites
export function stateCards(meta, X, onPick) {
  const per = new Map();
  for (let i = 0; i < X.lat.length; i++) { const a = X.admin1[i]; if (meta.admin1.values[a] == null) continue; (per.get(a) || per.set(a, { x: [], y: [] }).get(a)).x.push(X.lon[i]); per.get(a).y.push(X.lat[i]); }
  const med = (v) => { v.sort((a, b) => a - b); return v[v.length >> 1]; };
  return [...per.entries()].map(([a, { x, y }]) => {
    const code = meta.admin1.values[a], name = meta.admin1.names[a] || code;
    const el = h(`<button type="button" class="state-card" data-a1="${esc(code)}" aria-label="${esc(name)}"><span class="sc-name">${esc(name)}</span><span class="sc-n"></span></button>`);
    el.addEventListener("click", (e) => { e.stopPropagation(); onPick(code); });
    return { a, code, name, lon: med(x), lat: med(y), el };
  });
}
export function updateStateCards(cards, counts, s) {
  for (const c of cards) {
    const k = counts.admin1[c.a];
    c.el.querySelector(".sc-n").textContent = n(k);
    c.el.classList.toggle("zero", k === 0);
    c.el.classList.toggle("on", s.admin1.includes(c.code));
    c.el.setAttribute("aria-label", `${c.name}: ${n(k)} sites. Show this state`);
  }
}
