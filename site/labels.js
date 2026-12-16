// Site labels at site zoom (ROADMAP R2.4): what each label says, from explore/labels.json (written by
// `python -m ama.explore` from gold's workings, depths and sizes) and the site's name.
//
// A label is the name, and a second line of fine-stroke symbols (symbols.js), each with short text: the
// count when more than one is recorded, and for a shaft or decline the deepest recorded depth ("3 · 120 m").
// `rank` orders labels by significance (0 the most significant; the workings tier, then deepest, longest,
// largest, as the imagery selection ranks sites); where two labels would collide the map keeps the lower.
// Sites that record none of this still get their name, ranked after every site that does.
import { KINDS } from "./kinds.js";

export const MAX_SYMBOLS = 4;   // symbols on one label; the rest are left off (the drawer lists every working)
const BATTERY = KINDS.findIndex(([key]) => key === "battery");

// labels.json -> a lookup by row of all.json (its rows come in all.json's order)
export function decodeLabels(j) {
  const rank = new Int32Array(j.n ? j.i[j.n - 1] + 1 : 0).fill(-1), work = new Map();
  for (let k = 0; k < j.n; k++) {
    rank[j.i[k]] = j.r[k];
    if (j.w[k]) work.set(j.i[k], j.w[k]);
  }
  return { n: j.n, kinds: j.kinds, rank, work };
}

export async function loadLabels(url) {
  const r = await fetch(url, { cache: "no-cache" });
  if (!r.ok) throw new Error(`labels file: HTTP ${r.status}`);
  return decodeLabels(await r.json());
}

const fmtDepth = (d) => `${Number(d) >= 100 ? Math.round(Number(d)) : Number(d)} m`;
// the short text beside one symbol
export function symbolText(count, depth) {
  const bits = [];
  if (count > 1) bits.push(String(count));
  if (depth !== "" && depth != null && Number.isFinite(Number(depth))) bits.push(fmtDepth(depth));
  return bits.join(" · ");
}

// One site's workings as [{ kind, text }], most significant kind first (the file's kind order), with a
// battery when the site's name says one (kind bits from the facet engine, as the Type facet reads them).
export function workingsOf(L, row, kindBits = 0) {
  const out = [];
  const w = L && L.work.get(row);
  if (w) for (const e of w.split(",")) {
    const [k, n, d] = e.split(":");
    const kind = L.kinds[Number(k)];
    if (kind) out.push({ kind, text: symbolText(Number(n), d) });
  }
  if (BATTERY >= 0 && kindBits & (1 << BATTERY) && !out.some((x) => x.kind === "battery")) out.push({ kind: "battery", text: "" });
  return out;
}

// The properties a label feature carries: n (name), k (sort key: lower wins), and for each symbol slot
// j < MAX_SYMBOLS, i<j> (map image id) and t<j> (its text). `imageId(kind)` names the map's image.
export function labelProps(L, row, name, kindBits, imageId) {
  const ws = workingsOf(L, row, kindBits).slice(0, MAX_SYMBOLS);
  const nm = (name || "").trim();
  if (!nm && !ws.length) return null;
  const r = L && row < L.rank.length ? L.rank[row] : -1;
  const p = { n: nm, k: r >= 0 ? r : (L ? L.n : 0) + row, w: ws.length };
  ws.forEach((x, j) => { p[`i${j}`] = imageId(x.kind); p[`t${j}`] = x.text; });
  return p;
}
