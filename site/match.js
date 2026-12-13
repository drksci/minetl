// Why a site matched the query (owner, R2.2): which of its values each active filter matched, so
// the results and the drawer can mark them in place, and the drawer can say "Matched on" in the
// words of the query chips. Computed only for the rows on screen and the open site, never in the
// facet pass, so it does not touch the facet budget. Nothing is marked when no filter is active
// (the status group, the default view, is not counted as a filter here).
import { esc, km } from "./ui.js";
import { KINDS } from "./kinds.js";

const WTYPE = { UNDERGROUND: "Underground", OPEN_CUT: "Open cut", QUARRY: "Quarry", DIGGINGS: "Diggings", ALLUVIAL: "Alluvial", OTHER: "Other", none: "Unknown" };
const PROD = { yes: "Yes", no: "No", none: "Unknown" };

export const anyFilter = (s) => !!(s.status.length || s.admin1.length || s.cInc.length || s.year || s.prod.length || s.wtype.length || s.kind.length || s.q || s.radius);

// { name: [[from, to]], comm: Set(code), status, region, year, prod, wtype, dist, words: [..] } or null.
// `look` is the search box, which jumps rather than filters: `typed` (what is in the box now)
// marks that text in the names on screen; `jump` ({ i, q }) is the site last opened from the box,
// whose drawer marks the searched text and says so.
export function matchOf(i, s, X, meta, dist, look = {}) {
  const typed = (look.typed || "").toLowerCase(), jumped = look.jump && look.jump.i === i ? look.jump.q.toLowerCase() : "";
  if (!anyFilter(s) && !typed && !jumped) return null;
  const m = { name: [], comm: new Set(), status: false, region: false, year: false, prod: false, wtype: false, dist: false, words: [] };
  const name = X.name[i] || "", lname = name.toLowerCase();
  for (const t of [typed, jumped]) { const at = t ? lname.indexOf(t) : -1; if (at >= 0) m.name.push([at, at + t.length]); }
  if (jumped && lname.includes(jumped)) m.words.push(["Search", `“${look.jump.q}”`]);
  if (!anyFilter(s)) return m;
  if (s.cInc.length) {
    for (let k = X.coff[i]; k < X.coff[i + 1]; k++) { const c = meta.commodity.values[X.cval[k]]; if (s.cInc.includes(c.code)) m.comm.add(c.code); }
    if (m.comm.size) m.words.push(["Commodity", [...m.comm].map((c) => meta.commodity.values.find((v) => v.code === c)?.name || c).join(", ")]);
  }
  if (s.kind.length) {
    const hit = [];
    KINDS.forEach(([key, label, re, w], k) => {
      if (!s.kind.includes(key) || !(X.kind[i] & (1 << k))) return;
      const r = re.exec(lname);
      if (r) { m.name.push([r.index, r.index + r[0].length]); hit.push(label); }
      else if (w && meta.working_type.values[X.wtype[i]] === w) { m.wtype = true; hit.push(`${label} (working type)`); }
    });
    if (hit.length) m.words.push(["Type", hit.join(", ")]);
  }
  if (s.status.length) { m.status = true; m.words.push(["Status", meta.status.labels[X.status[i]]]); }
  if (s.admin1.length) { m.region = true; m.words.push(["Region", meta.admin1.names[X.admin1[i]] || "None"]); }
  if (s.year) { m.year = true; m.words.push(["Discovered", String(X.year[i])]); }
  if (s.prod.length) { m.prod = true; const v = meta.production.values[X.prod[i]]; m.words.push(["Production", PROD[v === true ? "yes" : v === false ? "no" : "none"]]); }
  if (s.wtype.length) { m.wtype = true; m.words.push(["Working", WTYPE[meta.working_type.values[X.wtype[i]] ?? "none"] || meta.working_type.values[X.wtype[i]]]); }
  if (s.q) {
    const q = s.q.trim().toLowerCase(), at = q ? lname.indexOf(q) : -1;
    if (at >= 0) m.name.push([at, at + q.length]);
    m.words.push(["Name contains", `“${s.q.trim()}”`]);
  }
  if (s.radius) { m.dist = true; m.words.push(["Within", `${+s.radius.km.toFixed(2)} km${dist && dist[i] != null ? ` (${km(dist[i])} away)` : ""}`]); }
  return m;
}

// The name, escaped, with the matched parts marked.
export function hl(name, ranges) {
  if (!ranges || !ranges.length) return esc(name);
  const r = [...ranges].sort((a, b) => a[0] - b[0]), out = [];
  let at = 0;
  for (const [a0, b] of r) { const a = Math.max(a0, at); if (b <= a) continue; out.push(esc(name.slice(at, a)), `<mark class="hit">${esc(name.slice(a, b))}</mark>`); at = b; }
  out.push(esc(name.slice(at)));
  return out.join("");
}
export const hit = (on) => (on ? " hit" : "");
// "Matched on Commodity · Gold; Status · Closed", as the chips read
export const matchedLine = (m) => (m && m.words.length ? `<p class="dr-match"><span class="mute">Matched on</span> ${m.words.map(([k, v]) => `<span class="dm-i"><span class="dm-k">${esc(k)}</span> ${esc(v)}</span>`).join("")}</p>` : "");
