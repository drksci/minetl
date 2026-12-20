// A filter typed in words (docs/SPEC-UX.md section 3: the search box is the one jump box).
// "abandoned gold in <region>", "copper not iron 1880-1900", "tin shafts before 1900",
// "gold within 25 km of me". Every word is looked up in the facet model built from the data
// (commodity names and codes, status labels, region names and codes, working kinds), so no
// vocabulary is written here: only the grammar words of the query itself.
// Pure functions: nothing here touches the page.

const STOP = new Set(["in", "at", "of", "the", "and", "or", "a", "an", "site", "sites", "mine", "mines", "mining", "working", "workings", "with", "for", "show", "find", "me", "that", "are", "is", "from", "only", "discovered", "found", "km", "within"]);
const NEG = new Set(["not", "no", "without", "except", "excluding", "minus"]);
const EVERY = new Set(["all", "any", "every", "everything"]);
const NEAR = /\b(?:near|around|close to|nearest to)\s+me\b|\bnearby\b/;

const singular = (w) => (w.length > 4 && w.endsWith("ies") ? w.slice(0, -3) + "y" : w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w);

// phrase (lower case) -> { facet, v, label }; the first facet to claim a phrase keeps it.
export function lexicon(F) {
  const lex = new Map();
  const add = (phrase, e) => { const p = String(phrase || "").toLowerCase().trim(); if (p && !lex.has(p) && !STOP.has(p) && !NEG.has(p) && !EVERY.has(p)) lex.set(p, e); };
  const by = Object.fromEntries(F.map((f) => [f.key, f]));
  for (const x of by.status.values) add(x.short, { facet: "status", v: x.v, label: x.short, legacy: x.legacy });
  for (const x of by.admin1.values) if (x.v !== "_none") { const e = { facet: "admin1", v: x.v, label: x.label }; add(x.label, e); add(x.short, e); }
  for (const x of by.kind.values) add(x.label, { facet: "kind", v: x.v, label: x.label });
  const comm = by.commodity.values.filter((x) => !x.raw && x.total > 0);
  for (const x of comm) add(x.short, { facet: "commodity", v: x.v, label: x.short });
  for (const x of comm) if (x.v.length >= 2) add(x.v, { facet: "commodity", v: x.v, label: x.short });
  // a commodity group ("rare earths", "base metals") stands for every commodity in it
  const groups = new Map();
  for (const x of comm) if (x.group && x.group.toLowerCase() !== "other") (groups.get(x.group) || groups.set(x.group, []).get(x.group)).push(x.v);
  for (const [g, vs] of groups) { const e = { facet: "commodity", vs, label: g }; add(g, e); add(singular(g.toLowerCase()), e); }
  return lex;
}

// Returns { status, admin1, cInc, cExc, kind (arrays of values), labels (the same, as words),
// year, all, nearMe, km (a radius: from the reader with nearMe, else from the map centre), rest (words that are not a filter), n (how many filters were read) }.
export function parseQuery(text, lex, year) {
  const P = { status: [], admin1: [], cInc: [], cExc: [], kind: [], labels: { status: [], admin1: [], cInc: [], cExc: [], kind: [] }, year: null, all: false, nearMe: false, km: null, rest: [], n: 0 };
  let s = ` ${String(text || "").toLowerCase().replace(/[,;()]+/g, " ")} `;
  const take = (re, fn) => { s = s.replace(re, (...m) => (fn(...m) === false ? m[0] : " ")); };
  const clamp = (a, b) => {
    if (!year || b < year.min || a > year.max || a > b) return false;
    P.year = [Math.max(year.min, a), Math.min(year.max, b)]; P.n++;
  };
  take(NEAR, () => { P.nearMe = true; P.n++; });
  take(/\b(?:within\s+)?(\d+(?:\.\d+)?)\s*km\b/, (m, k) => { if (!(+k > 0)) return false; P.km = Math.min(1000, +k); });
  take(/\b(1[5-9]\d\d|20\d\d)\s*(?:-|–|to)\s*(1[5-9]\d\d|20\d\d)\b/, (m, a, b) => clamp(+a, +b));
  take(/\b(1[5-9]\d|20\d)0s\b/, (m, d) => clamp(+d * 10, +d * 10 + 9));
  take(/\b(?:before|until|pre)\s+(1[5-9]\d\d|20\d\d)\b/, (m, y) => clamp(year ? year.min : 0, +y - 1));
  take(/\b(?:after|since|post)\s+(1[5-9]\d\d|20\d\d)\b/, (m, y) => clamp(+y, year ? year.max : 9999));
  if (P.km != null) P.n++;   // a distance with no "near me" is measured from the centre of the map

  const words = s.split(/\s+/).filter(Boolean);
  let neg = false;
  for (let i = 0; i < words.length;) {
    let w = words[i];
    if (w.length > 1 && w[0] === "-") { neg = true; w = words[i] = w.slice(1); }
    if (NEG.has(w)) { neg = true; i++; continue; }
    if (EVERY.has(w)) { P.all = true; P.n++; neg = false; i++; continue; }
    let hit = null, len = 0;
    for (let k = Math.min(3, words.length - i); k >= 1 && !hit; k--) {
      const phrase = words.slice(i, i + k).join(" ");
      hit = lex.get(phrase) || lex.get(singular(phrase));
      if (hit) len = k;
    }
    if (hit && neg && hit.facet !== "commodity") hit = null;   // only a commodity can be excluded
    if (!hit) { if (!STOP.has(w)) P.rest.push(neg ? `not ${w}` : w); neg = false; i++; continue; }
    const key = hit.facet === "commodity" ? (neg ? "cExc" : "cInc") : hit.facet;
    const vs = (hit.vs || [hit.v]).filter((v) => !P[key].includes(v));
    if (vs.length) { P[key].push(...vs); P.labels[key].push(hit.label); P.n++; }
    if (hit.facet === "status" && !hit.legacy) P.all = true;
    neg = false; i += len;
  }
  P.cInc = P.cInc.filter((v) => !P.cExc.includes(v));   // "gold not gold": the exclusion stands
  return P;
}

// Write a parsed query onto a filter state. fresh: start from the default filters; otherwise the
// values join the filters already chosen.
export function applyParsed(s, P, { fresh = true, centre = null } = {}) {
  const join = (a, b) => [...new Set([...a, ...b])];
  if (fresh) Object.assign(s, { legacy: true, status: [], admin1: [], cInc: [], cExc: [], year: null, prod: [], wtype: [], depth: [], kind: [], q: "", radius: null });
  for (const k of ["status", "admin1", "kind"]) s[k] = join(s[k], P[k]);
  s.cInc = join(s.cInc, P.cInc).filter((v) => !P.cExc.includes(v));
  s.cExc = join(s.cExc, P.cExc).filter((v) => !P.cInc.includes(v));
  if (P.year) s.year = P.year;
  if (P.all) s.legacy = false;
  if (P.rest.length) s.q = P.rest.join(" ");
  if (centre) { s.radius = { lat: centre.lat, lon: centre.lon, km: P.km || 20 }; s.sort = "distance"; }
  if (!s.radius && s.sort === "distance") s.sort = "name";
  return s;
}

// The query as a sentence: "Abandoned gold or copper shaft sites in <region>, without iron,
// discovered 1880–1900".
export function sentence(P, group = "Legacy") {
  const or = (a) => (a.length > 1 ? `${a.slice(0, -1).join(", ")} or ${a[a.length - 1]}` : a[0] || "");
  const L = P.labels, low = (a) => a.map((x) => x.toLowerCase());
  const head = [or(L.status), or(low(L.cInc)), or(low(L.kind))].filter(Boolean).join(" ");
  let out = `${head || (P.all ? "All" : group)} sites`;
  if (!L.status.length && head) out = `${P.all ? "All" : group} ${out}`;
  if (L.admin1.length) out += ` in ${or(L.admin1)}`;
  if (P.nearMe || P.km) out += ` within ${P.km || 20} km of ${P.nearMe ? "me" : "the map centre"}`;
  if (L.cExc.length) out += `, without ${or(low(L.cExc))}`;
  if (P.year) out += `, discovered ${P.year[0]}–${P.year[1]}`;
  if (P.rest.length) out += `, named “${P.rest.join(" ")}”`;
  return out[0].toUpperCase() + out.slice(1);
}

// Example queries for the empty search box, written from the data: the commonest values of the
// facets as they stand, so every example returns something.
export function examples(F, counts, year) {
  const by = Object.fromEntries(F.map((f) => [f.key, f]));
  const top = (f, ok = () => true) => f.values.filter((x) => x.i >= 0 && ok(x)).map((x) => ({ x, k: counts[f.count][x.i] || 0 })).filter((y) => y.k > 0).sort((a, b) => b.k - a.k).map((y) => y.x);
  const comm = top(by.commodity, (x) => !x.raw), st = top(by.status, (x) => x.legacy), a1 = top(by.admin1, (x) => x.v !== "_none"), kind = top(by.kind);
  const out = [];
  if (st[0] && comm[0] && a1[0]) out.push(`${st[0].short.toLowerCase()} ${comm[0].short.toLowerCase()} in ${a1[0].label}`);
  if (comm[1] && comm[0]) out.push(`${comm[1].short} not ${comm[0].short}`.toLowerCase());
  if (kind[0] && comm[2]) out.push(`${comm[2].short} ${kind[0].label}`.toLowerCase());
  if (year && comm[0]) out.push(`${comm[0].short.toLowerCase()} before ${Math.round((year.min + year.max) / 20) * 10}`);
  return out;
}
