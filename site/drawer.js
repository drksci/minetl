// The site drawer (docs/SPEC-UX.md section 6): opens over the results so the map stays. What the
// facet file holds is shown at once; the full record and its source rows follow from the query
// engine (DuckDB-WASM), which may still be loading.
import { esc, n, mark, link, km } from "./ui.js";
import { fmtLL } from "./facets.js";
import { hl, hit, matchedLine } from "./match.js";

const RULE = { self: "The record this site is built on", pin: "Merged by hand (a pinned pair)", xref: "A cross-reference in the source names this record", name_exact: "Same name, close by", name_geo: "Similar name, close by" };
const BEARINGS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];

export function distBearing(lat1, lon1, lat2, lon2) {
  const r = Math.PI / 180, φ1 = lat1 * r, φ2 = lat2 * r, dλ = (lon2 - lon1) * r;
  const h = Math.sin((φ2 - φ1) / 2) ** 2 + Math.cos(φ1) * Math.cos(φ2) * Math.sin(dλ / 2) ** 2;
  const d = 2 * 6371.0088 * Math.asin(Math.min(1, Math.sqrt(h)));
  const y = Math.sin(dλ) * Math.cos(φ2), x = Math.cos(φ1) * Math.sin(φ2) - Math.sin(φ1) * Math.cos(φ2) * Math.cos(dλ);
  const b = ((Math.atan2(y, x) / r) + 360) % 360;
  return { d, b, compass: BEARINGS[Math.round(b / 22.5) % 16] };
}

export class Drawer {
  constructor(root, ctx) {
    this.root = root; this.ctx = ctx; this.i = -1; this.tab = "summary"; this.scope = "matching"; this.token = 0;
    root.addEventListener("click", (e) => {
      const t = e.target.closest("[data-act]");
      if (!t) return;
      const a = t.dataset.act;
      if (a === "close") ctx.onClose();
      else if (a === "prev" || a === "next") ctx.onStep(a === "next" ? 1 : -1);
      else if (a === "tab") { this.tab = t.dataset.tab; this.paintTabs(); }
      else if (a === "scope") { this.scope = t.dataset.scope; this.paintNearby(); }
      else if (a === "go") ctx.onSelect(+t.dataset.i, { pan: true });
      else if (a === "copylink") { navigator.clipboard?.writeText(location.href).then(() => { t.textContent = "Link copied"; setTimeout(() => { t.textContent = "Copy link"; }, 1400); }, () => {}); }
      else if (a === "copy") { navigator.clipboard?.writeText(t.dataset.copy).then(() => { t.dataset.done = "1"; setTimeout(() => delete t.dataset.done, 1200); }, () => {}); }
    });
    root.addEventListener("keydown", (e) => {
      if (e.target.getAttribute("role") !== "tab" || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
      const tabs = ["summary", "sources", "nearby"], k = (tabs.indexOf(this.tab) + (e.key === "ArrowRight" ? 1 : 2)) % 3;
      this.tab = tabs[k]; this.paintTabs(); root.querySelector(`[data-tab="${this.tab}"]`).focus();
    });
  }

  open(i) {
    const { X, meta } = this.ctx;
    const first = this.i < 0;
    this.i = i; this.detail = null; this.members = null;
    const token = ++this.token;
    const id = "AMA-" + X.ids[i];
    this.root.hidden = false;
    this.root.innerHTML = `
      <header class="dr-bar">
        <button type="button" class="dr-back" data-act="close" aria-label="Close site and return to results"><span aria-hidden="true">←</span> Results</button>
        <span class="dr-pos mute" id="dr-pos"></span>
        <span class="dr-nav"><button type="button" class="icon-btn" data-act="prev" aria-label="Previous result" title="Previous (↑)">↑</button><button type="button" class="icon-btn" data-act="next" aria-label="Next result" title="Next (↓)">↓</button><button type="button" class="icon-btn" data-act="close" aria-label="Close (Esc)" title="Close (Esc)">×</button></span>
      </header>
      <div class="dr-scroll">
        <div class="dr-title">
          <div class="label"><span class="mono">${esc(id)}</span> <button type="button" class="copy" data-act="copy" data-copy="${esc(id)}" aria-label="Copy id">copy</button></div>
          <h2 id="dr-h" tabindex="-1"></h2>
          <div id="dr-what"></div>
        </div>
        <div class="tabs" role="tablist" aria-label="Site details">
          <button type="button" role="tab" data-act="tab" data-tab="summary" id="tab-summary" aria-controls="tp-summary">Summary</button>
          <button type="button" role="tab" data-act="tab" data-tab="sources" id="tab-sources" aria-controls="tp-sources">Sources <span class="tab-n" id="src-n"></span></button>
          <button type="button" role="tab" data-act="tab" data-tab="nearby" id="tab-nearby" aria-controls="tp-nearby">Nearby</button>
        </div>
        <div role="tabpanel" id="tp-summary" aria-labelledby="tab-summary"></div>
        <div role="tabpanel" id="tp-sources" aria-labelledby="tab-sources"></div>
        <div role="tabpanel" id="tp-nearby" aria-labelledby="tab-nearby"></div>
      </div>`;
    this.paintTitle(); this.paintSummary(); this.paintSources(); this.paintNearby(); this.paintTabs(); this.position();
    if (first) this.root.querySelector("#dr-h").focus({ preventScroll: true });
    this.ctx.detail(id).then(([row, members]) => {
      if (token !== this.token) return;
      this.detail = row; this.members = members;
      this.paintSummary(); this.paintSources();
      this.ctx.onDetail(i, row);
    }, (err) => { if (token === this.token) { this.error = String(err && err.message || err); this.paintSources(); } });
  }
  close() { this.i = -1; this.root.hidden = true; this.root.innerHTML = ""; this.token++; }
  position() {
    const el = this.root.querySelector("#dr-pos");
    if (el) { const [k, total] = this.ctx.position(this.i); el.textContent = k >= 0 ? `${n(k + 1)} of ${n(total)}` : "not in this view"; }
  }
  paintTabs() {
    for (const t of this.root.querySelectorAll("[role=tab]")) { const on = t.dataset.tab === this.tab; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; }
    for (const p of this.root.querySelectorAll("[role=tabpanel]")) p.hidden = p.id !== `tp-${this.tab}`;
  }

  // Name, status, region, year and commodities, with what the query matched marked in place.
  paintTitle() {
    const { X, meta } = this.ctx, i = this.i, m = this.ctx.match(i);
    const name = X.name[i] || "(unnamed)", st = meta.status.values[X.status[i]], stl = meta.status.labels[X.status[i]];
    const a1 = meta.admin1.names[X.admin1[i]], country = meta.country.names[X.country[i]], year = X.year[i];
    const comm = this.ctx.commodities(i);
    this.root.querySelector("#dr-h").innerHTML = X.name[i] ? hl(name, m && m.name) : esc(name);
    const mk = mark(st, stl);
    this.root.querySelector("#dr-what").innerHTML = `
      <div class="dr-meta">${m && m.status ? mk.replace('class="mark ', 'class="mark hit ') : mk}<span class="${hit(m && m.region)}">${esc(a1 || country || "")}</span>${year ? `<span>discovered <span class="${hit(m && m.year)}">${year}</span></span>` : ""}</div>
      <p class="dr-comm">${comm.length ? comm.map((c) => `<span class="${hit(m && m.comm.has(c.code))}" title="${esc(c.raw.join(", "))}">${esc(c.name || c.code)}</span>`).join(", ") : '<span class="mute">No commodity recorded</span>'}</p>
      ${matchedLine(m)}`;
  }
  // The query changed while the site is open: mark again.
  repaintMatch() { if (this.i >= 0) { this.paintTitle(); this.paintSummary(); } }

  paintSummary() {
    const { X, meta } = this.ctx, i = this.i, d = this.detail, m = this.ctx.match(i);
    const lat = X.lat[i], lon = X.lon[i];
    const acc = d && d.coord_accuracy_m != null ? `± ${n(d.coord_accuracy_m)} m` : d ? "accuracy not recorded" : "";
    const wt = meta.working_type.values[X.wtype[i]], pr = meta.production.values[X.prod[i]];
    const g = `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`;
    const ap = `https://maps.apple.com/?ll=${lat},${lon}&q=${encodeURIComponent(X.name[i] || "Site")}`;
    const ll = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
    this.root.querySelector("#tp-summary").innerHTML = `
      <dl class="kv">
        <dt>Position</dt><dd><span class="mono">${ll}</span> <button type="button" class="copy" data-act="copy" data-copy="${ll}" aria-label="Copy coordinates">copy</button><br><span class="mute">${acc || "accuracy: loading…"}</span></dd>
        <dt>Region</dt><dd><span class="${hit(m && m.region)}">${esc(meta.admin1.names[X.admin1[i]] || "Not recorded")}</span>${meta.country.names[X.country[i]] ? `, ${esc(meta.country.names[X.country[i]])}` : ""}</dd>
        <dt>Discovered</dt><dd>${X.year[i] ? `<span class="${hit(m && m.year)}">${X.year[i]}</span>` : '<span class="mute">Not recorded</span>'}</dd>
        <dt>Working</dt><dd>${wt ? `<span class="${hit(m && m.wtype)}">${esc(wt.replace("_", " ").toLowerCase())}</span>` : `<span class="mute${hit(m && m.wtype)}">Not recorded</span>`}</dd>
        <dt>Depth</dt><dd>${this.depth()}</dd>
        <dt>Production</dt><dd><span class="${pr == null ? "mute" : ""}${hit(m && m.prod)}">${pr === true ? "Recorded" : pr === false ? "None recorded" : "Not recorded"}</span></dd>
        ${d && d.alt ? `<dt>Also known as</dt><dd>${esc(d.alt)}</dd>` : ""}
        ${d && d.description ? `<dt>Description</dt><dd class="prose">${esc(d.description)}</dd>` : ""}
        ${d ? `<dt>Records</dt><dd>${n(d.member_count)} from ${n(d.nsources)} source${d.nsources === 1 ? "" : "s"} · ${esc(d.lic)}</dd>` : ""}
      </dl>
      <div class="dr-actions">
        <a class="btn" href="${esc(g)}" target="_blank" rel="noopener">Open in Google Maps ↗</a>
        <a class="btn" href="${esc(ap)}" target="_blank" rel="noopener">Apple Maps ↗</a>
        <a class="btn" href="#/site/AMA-${esc(X.ids[i])}">Full record</a>
        <button type="button" class="btn" data-act="copylink">Copy link</button>
      </div>
      <p class="dr-safety">Recorded positions can be wrong and old workings are dangerous. Not for navigation. Check land access and heritage before any visit.</p>`;
  }

  // Depth of the workings with how it is known: the facet band at once, the value, its source and grade once the record loads.
  depth() {
    const { X, meta } = this.ctx, d = this.detail, band = meta.depth.values[X.depth[this.i]];
    if (!d) return band ? esc(meta.depth.labels[X.depth[this.i]]) : '<span class="mute">Not recorded</span>';
    if (d.depth_m == null) return '<span class="mute">Not recorded</span>';
    const g = d.depth_c >= 0.8 ? "high" : d.depth_c >= 0.5 ? "medium" : "low";
    return `${meta.depth.bound[d.depth_n] ? meta.depth.bound[d.depth_n] + " " : ""}${n(Math.round(d.depth_m * 10) / 10)} m<br><span class="mute">${esc(meta.depth.how[d.depth_p] || d.depth_p)} · ${g} confidence</span>`;
  }

  paintSources() {
    const el = this.root.querySelector("#tp-sources");
    if (!el) return;
    const m = this.members, sources = this.ctx.sources;
    if (!m) { el.innerHTML = this.error ? `<p class="msg">Source rows could not be loaded: ${esc(this.error)}</p>` : `<p class="msg console-line">Loading source rows from the query engine…</p>`; return; }
    this.root.querySelector("#src-n").textContent = String(m.length);
    el.innerHTML = `<p class="hint">Every record merged into this site, with its licence. The attribution is a licence condition.</p>
      <ol class="srcs">${m.map((r) => {
        const s = sources[r.source_id] || {};
        return `<li class="src">
          <div class="src-h"><b>${esc(s.title || r.source_id)}</b>${r.is_anchor ? '<span class="tag" title="Its id and default values come from this record">anchor</span>' : ""}</div>
          <div class="mute">${esc(s.publisher || "")}</div>
          <dl class="kv sm">
            <dt>Record</dt><dd class="mono">${esc(r.site_uid)}</dd>
            <dt>Match</dt><dd>${esc(RULE[r.match_rule] || r.match_rule)} <span class="mono mute">${esc(r.match_rule)} · ${r.match_score == null ? "–" : Number(r.match_score).toFixed(2)}</span></dd>
            <dt>Licence</dt><dd>${link(s.licence_url, s.licence)}</dd>
            <dt>Attribution</dt><dd>${esc(s.attribution)}</dd>
          </dl>
          <div class="src-links">${s.url ? `<a href="${esc(s.url)}" rel="noopener" target="_blank">Publisher’s service ↗</a>` : ""}<a href="#/sources">How this source is read</a></div>
        </li>`;
      }).join("")}</ol>
      <p class="hint">The publishers do not give a web page per record, so links go to each publisher’s data service.</p>`;
  }

  paintNearby() {
    const el = this.root.querySelector("#tp-nearby");
    if (!el) return;
    const { X, meta } = this.ctx, i = this.i, mask = this.ctx.mask();
    const lat = X.lat[i], lon = X.lon[i], N = X.lat.length;
    // nearest 12 by a cheap planar distance, then exact distance and bearing for those
    const cosl = Math.cos((lat * Math.PI) / 180), best = [];
    let worst = Infinity;
    for (let j = 0; j < N; j++) {
      if (j === i || (this.scope === "matching" && mask && !mask[j])) continue;
      const dx = (X.lon[j] - lon) * cosl, dy = X.lat[j] - lat, d2 = dx * dx + dy * dy;
      if (best.length < 12 || d2 < worst) { best.push([d2, j]); if (best.length > 12) { best.sort((a, b) => a[0] - b[0]); best.length = 12; } worst = best.length === 12 ? Math.max(...best.map((b) => b[0])) : Infinity; }
    }
    best.sort((a, b) => a[0] - b[0]);
    el.innerHTML = `<div class="seg" role="group" aria-label="Which sites">
        <button type="button" data-act="scope" data-scope="matching" aria-pressed="${this.scope === "matching"}">Matching filters</button>
        <button type="button" data-act="scope" data-scope="all" aria-pressed="${this.scope === "all"}">All sites</button></div>
      <ol class="near">${best.map(([, j]) => {
        const { d, b, compass } = distBearing(lat, lon, X.lat[j], X.lon[j]);
        return `<li><button type="button" class="near-row" data-act="go" data-i="${j}">
          <span class="near-n">${esc(X.name[j] || "(unnamed)")}</span>
          <span class="near-d mono">${km(d)} <span class="mute">${compass} ${Math.round(b)}°</span></span>
          <span class="near-s">${mark(meta.status.values[X.status[j]], meta.status.labels[X.status[j]])}<span class="mute">${esc(this.ctx.commodities(j).slice(0, 3).map((c) => c.name || c.code).join(", "))}</span></span></button></li>`;
      }).join("") || '<li class="msg">No other site matches the filters.</li>'}</ol>`;
  }
}
export { fmtLL };
