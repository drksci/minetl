// Facet engine (docs/SPEC-UX.md sections 4 and 9; DECISIONS D50). A module Web Worker that reads
// data/gold/explore/all.json once into typed arrays and answers every filter change with:
//   - live counts for every facet value, each computed against all OTHER active facets
//     (disjunctive faceting: within a facet values are OR, between facets AND, exclusions AND NOT);
//   - the matching rows as a mask, and those inside the map view in the chosen sort order;
//   - for each facet, how many rows fail only that facet (what removing it would give back).
// One pass over all rows: a row that fails no facet counts everywhere; a row that fails exactly
// one facet counts only toward that facet's values; a row that fails two or more counts nowhere.

const GROUPS = ["legacy", "status", "admin1", "commodity", "year", "production", "wtype", "q", "radius", "kind", "depth"];
// Type of working: the recorded working type (only some sources record one) or a word in the
// site's name. Said in the interface; nothing is inferred beyond these words.
export const KINDS = [
  ["shaft", "Shaft", /\bshafts?\b|\bunderground\b/, "UNDERGROUND"],
  ["adit", "Adit", /\badits?\b|\btunnels?\b/, null],
  ["alluvial", "Alluvial", /\balluvials?\b|\bdeep leads?\b|\bsluic/, "ALLUVIAL"],
  ["diggings", "Diggings", /\bdiggings?\b|\brush\b/, "DIGGINGS"],
  ["opencut", "Open cut", /\bopen ?cut\b|\bpits?\b/, "OPEN_CUT"],
  ["quarry", "Quarry", /\bquarr(y|ies)\b/, "QUARRY"],
  ["battery", "Battery", /\bbattery\b|\bmills?\b|\bsmelter\b|\bcyanide\b|\btreatment\b/, null],
];
const BIN = 5;   // discovery-year histogram bin, years
let D = null;
const orders = {};
let distCache = { key: "", dist: null };

self.onmessage = async ({ data: m }) => {
  try {
    if (m.type === "load") await load(m);
    else if (m.type === "query") self.postMessage(query(m), transferables);
  } catch (err) {
    self.postMessage({ type: "error", id: m.id, message: String((err && err.message) || err) });
  }
};
let transferables = [];

async function load({ id, url }) {
  const t0 = performance.now();
  const r = await fetch(url, { cache: "no-cache" });
  if (!r.ok) throw new Error(`explore file: HTTP ${r.status}`);
  const j = await r.json();
  const tParsed = performance.now();
  const n = j.n, cn = j.commodity.n;
  const coff = new Uint32Array(n + 1);
  for (let i = 0; i < n; i++) coff[i + 1] = coff[i] + cn[i];
  let y0 = 9999, y1 = 0;
  for (const y of j.year) if (y) { if (y < y0) y0 = y; if (y > y1) y1 = y; }
  const yBase = Math.floor(y0 / BIN) * BIN, bins = y1 ? Math.floor((y1 - yBase) / BIN) + 1 : 0;
  D = {
    n, lon: Float64Array.from(j.lon), lat: Float64Array.from(j.lat),
    status: Uint8Array.from(j.status.i), admin1: Uint8Array.from(j.admin1.i), country: Uint8Array.from(j.country.i),
    legacy: Uint8Array.from(j.legacy), year: Uint16Array.from(j.year), prod: Uint8Array.from(j.production.i), wtype: Uint8Array.from(j.working_type.i), depth: Uint8Array.from(j.depth.i),
    coff, cval: Uint16Array.from(j.commodity.v), name: j.name, id: j.id,
    lname: j.name.map((s) => s.toLowerCase()),
    // Name order puts names that start with a letter first; "1001" and "(unnamed)" go last
    skey: j.name.map((s) => { const l = s.toLowerCase().trim(); return /^[a-z]/.test(l) ? l : l ? "~" + l : "~~"; }),
    meta: { version: j.version, n, status: j.status, admin1: j.admin1, country: j.country, production: j.production, working_type: j.working_type, depth: j.depth,
      commodity: { values: j.commodity.values }, year: { min: y0, max: y1, base: yBase, bin: BIN, bins } },
  };
  D.kind = new Uint8Array(n);
  const wt = j.working_type.values;
  for (let i = 0; i < n; i++) {
    let b = 0;
    KINDS.forEach(([, , re, w], k) => { if (re.test(D.lname[i]) || (w && wt[D.wtype[i]] === w)) b |= 1 << k; });
    D.kind[i] = b;
  }
  D.meta.kinds = KINDS.map(([key, label]) => ({ key, label }));
  delete D.meta.status.i; delete D.meta.admin1.i; delete D.meta.country.i; delete D.meta.production.i; delete D.meta.working_type.i; delete D.meta.depth.i;
  const cols = ["lon", "lat", "status", "admin1", "country", "legacy", "year", "prod", "wtype", "depth", "coff", "cval", "kind"];
  const copy = Object.fromEntries(cols.map((k) => [k, D[k].slice()]));
  self.postMessage({ type: "loaded", id, cols: copy, name: D.name, ids: D.id, meta: D.meta,
    ms: { fetchParse: Math.round(tParsed - t0), total: Math.round(performance.now() - t0) } }, Object.values(copy).map((a) => a.buffer));
}

// Sort orders over all rows, computed once each and reused.
function order(kind) {
  if (orders[kind]) return orders[kind];
  const n = D.n, idx = new Uint32Array(n);
  for (let i = 0; i < n; i++) idx[i] = i;
  const byName = (a, b) => { const x = D.skey[a], y = D.skey[b]; return x === y ? a - b : x < y ? -1 : 1; };
  const cmp = {
    name: byName,
    year: (a, b) => { const x = D.year[a] || 1e5, y = D.year[b] || 1e5; return x - y || byName(a, b); },
    yeardesc: (a, b) => { const x = D.year[a] || -1, y = D.year[b] || -1; return y - x || byName(a, b); },
    status: (a, b) => D.status[a] - D.status[b] || byName(a, b),
    state: (a, b) => D.admin1[a] - D.admin1[b] || byName(a, b),
    commodities: (a, b) => (D.coff[b + 1] - D.coff[b]) - (D.coff[a + 1] - D.coff[a]) || byName(a, b),
  }[kind] || byName;
  idx.sort(cmp);
  return (orders[kind] = idx);
}

function distances(r) {
  const key = `${r.lon},${r.lat}`;
  if (distCache.key === key) return distCache.dist;
  const n = D.n, out = new Float32Array(n), R = 6371.0088, rad = Math.PI / 180;
  const φ1 = r.lat * rad, λ1 = r.lon * rad, c1 = Math.cos(φ1);
  for (let i = 0; i < n; i++) {
    const φ2 = D.lat[i] * rad, dφ = φ2 - φ1, dλ = D.lon[i] * rad - λ1;
    const h = Math.sin(dφ / 2) ** 2 + c1 * Math.cos(φ2) * Math.sin(dλ / 2) ** 2;
    out[i] = 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
  }
  distCache = { key, dist: out };
  return out;
}

const flags = (values, chosen) => {
  if (!chosen || !chosen.length) return null;
  const f = new Uint8Array(values.length);
  for (const c of chosen) { const k = values.indexOf(c); if (k >= 0) f[k] = 1; }
  return f;
};

function query({ id, f, bbox, sort }) {
  const t0 = performance.now();
  const { n, meta } = D;
  const { status, admin1, legacy, year, prod, wtype, depth, coff, cval, lname, lon, lat } = D;
  const legacyOn = !!f.legacy;
  const stF = flags(meta.status.values, f.status);
  const a1F = flags(meta.admin1.values, (f.admin1 || []).map((a) => (a === "_none" ? null : a)));
  const codes = meta.commodity.values.map((v) => v.code);
  const inc = flags(codes, f.cInc), exc = flags(codes, f.cExc);
  const yr = f.year ? [f.year[0] || 0, f.year[1] || 9999] : null;
  const prF = flags(meta.production.values.map((v) => (v === true ? "yes" : v === false ? "no" : "none")), f.prod);
  const wtF = flags(meta.working_type.values.map((v) => v || "none"), f.wtype);
  const dpF = flags(meta.depth.values.map((v) => v || "none"), f.depth);
  const q = (f.q || "").trim().toLowerCase();
  const dist = f.radius ? distances(f.radius) : null, km = f.radius ? f.radius.km : 0;
  let kmask = 0;
  for (const k of f.kind || []) { const j = KINDS.findIndex((x) => x[0] === k); if (j >= 0) kmask |= 1 << j; }
  const kind = D.kind, cKind = new Int32Array(KINDS.length);
  const yb = meta.year.base, ybin = meta.year.bin;

  const cStatus = new Int32Array(meta.status.values.length), cAdmin = new Int32Array(meta.admin1.values.length);
  const cComm = new Int32Array(codes.length), cProd = new Int32Array(3), cW = new Int32Array(meta.working_type.values.length), cDepth = new Int32Array(meta.depth.values.length);
  const hist = new Int32Array(meta.year.bins), gain = new Int32Array(GROUPS.length);
  const mask = new Uint8Array(n);
  let total = 0, legacyIn = 0, yearNone = 0;

  for (let i = 0; i < n; i++) {
    let nf = 0, g = -1;
    if (legacyOn && !legacy[i]) { nf = 1; g = 0; }
    if (stF && !stF[status[i]]) { if (++nf > 1) continue; g = 1; }
    if (a1F && !a1F[admin1[i]]) { if (++nf > 1) continue; g = 2; }
    if (inc || exc) {
      let hasInc = !inc, hasExc = false;
      for (let k = coff[i], e = coff[i + 1]; k < e; k++) { const v = cval[k]; if (inc && inc[v]) hasInc = true; if (exc && exc[v]) hasExc = true; }
      if (!hasInc || hasExc) { if (++nf > 1) continue; g = 3; }
    }
    if (yr) { const y = year[i]; if (y === 0 || y < yr[0] || y > yr[1]) { if (++nf > 1) continue; g = 4; } }
    if (prF && !prF[prod[i]]) { if (++nf > 1) continue; g = 5; }
    if (wtF && !wtF[wtype[i]]) { if (++nf > 1) continue; g = 6; }
    if (q && lname[i].indexOf(q) < 0) { if (++nf > 1) continue; g = 7; }
    if (dist && dist[i] > km) { if (++nf > 1) continue; g = 8; }
    if (kmask && !(kind[i] & kmask)) { if (++nf > 1) continue; g = 9; }
    if (dpF && !dpF[depth[i]]) { if (++nf > 1) continue; g = 10; }
    const all = nf === 0;
    if (all) { mask[i] = 1; total++; if (legacy[i]) legacyIn++; } else gain[g]++;
    if (all || g === 1) cStatus[status[i]]++;
    if (all || g === 2) cAdmin[admin1[i]]++;
    if (all || g === 3) for (let k = coff[i], e = coff[i + 1]; k < e; k++) cComm[cval[k]]++;
    if (all || g === 4) { const y = year[i]; if (y) hist[((y - yb) / ybin) | 0]++; else yearNone++; }
    if (all || g === 5) cProd[prod[i]]++;
    if (all || g === 6) cW[wtype[i]]++;
    if (all || g === 10) cDepth[depth[i]]++;
    if ((all || g === 9) && kind[i]) for (let k = 0; k < cKind.length; k++) if (kind[i] & (1 << k)) cKind[k]++;
  }
  const tCount = performance.now();

  // Rows inside the map view, in sort order.
  const [w, s, e, nn] = bbox || [-180, -90, 180, 90];
  const inB = (i) => lon[i] >= w && lon[i] <= e && lat[i] >= s && lat[i] <= nn;
  let results;
  if (sort === "distance" && dist) {
    const tmp = [];
    for (let i = 0; i < n; i++) if (mask[i] && inB(i)) tmp.push(i);
    tmp.sort((a, b) => dist[a] - dist[b] || a - b);
    results = Int32Array.from(tmp);
  } else {
    const ord = order(sort), buf = new Int32Array(total);
    let k = 0;
    for (let j = 0; j < n; j++) { const i = ord[j]; if (mask[i] && inB(i)) buf[k++] = i; }
    results = buf.slice(0, k);
  }
  const distOut = dist ? dist.slice() : null;
  transferables = [mask.buffer, results.buffer, ...(distOut ? [distOut.buffer] : [])];
  return {
    type: "result", id, total, inView: results.length, results, mask, dist: distOut,
    counts: { kind: cKind, status: cStatus, admin1: cAdmin, commodity: cComm, production: cProd, wtype: cW, depth: cDepth, hist, yearNone,
      legacyPass: legacyOn ? total + gain[0] : total, legacyIn },
    gain: Object.fromEntries(GROUPS.map((k, j) => [k, gain[j]])),
    ms: { count: +(tCount - t0).toFixed(1), total: +(performance.now() - t0).toFixed(1) },
  };
}
