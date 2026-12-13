// Explorer state and its URL form. Everything that defines what is on screen is in the hash, so
// reload, back and forward and a shared link all give the same view:
//   #/?leg=0&st=ABANDONED,CLOSED&a1=<region code>&c=AU,CU&cx=FE&y=1850-1900&pr=yes&wt=UNDERGROUND
//      &k=alluvial,shaft&q=palmer&r=-16.10000,144.80000,20&sort=year&sel=AMA-XXXXXXXXXX&v=144.812,-16.104,9.20
// The status group (the legacy statuses; shown as one word from the vocabulary) is the default and is written only when off (leg=0).
export const SORTS = { name: "Name A–Z", year: "Oldest first", yeardesc: "Newest first", status: "Status", state: "Region", commodities: "Most commodities", distance: "Nearest first" };

export const defaults = () => ({ legacy: true, status: [], admin1: [], cInc: [], cExc: [], year: null, prod: [], wtype: [], depth: [], kind: [], q: "", radius: null, sort: "name", sel: null, view: null });

const list = (v) => (v ? v.split(",").map(decodeURIComponent).filter(Boolean) : []);
const num = (v) => (v === "" || v == null || Number.isNaN(Number(v)) ? null : Number(v));

export function parse(params) {
  const s = defaults();
  if (params.get("leg") === "0") s.legacy = false;
  s.status = list(params.get("st")); s.admin1 = list(params.get("a1"));
  s.cInc = list(params.get("c")); s.cExc = list(params.get("cx"));
  const y = (params.get("y") || "").split("-");
  if (y.length === 2 && (num(y[0]) || num(y[1]))) s.year = [num(y[0]), num(y[1])];
  s.prod = list(params.get("pr")); s.wtype = list(params.get("wt")); s.kind = list(params.get("k"));
  s.depth = list(params.get("dp"));
  s.q = params.get("q") || "";
  const r = (params.get("r") || "").split(",").map(num);
  if (r.length === 3 && r.every((x) => x != null) && r[2] > 0) s.radius = { lat: r[0], lon: r[1], km: r[2] };
  s.sort = SORTS[params.get("sort")] ? params.get("sort") : s.radius ? "distance" : "name";
  s.sel = params.get("sel") || null;
  const v = (params.get("v") || "").split(",").map(num);
  if (v.length === 3 && v.every((x) => x != null)) s.view = { center: [v[0], v[1]], zoom: v[2] };
  return s;
}

const enc = (a) => a.map(encodeURIComponent).join(",");
export function serialize(s, { view = true } = {}) {
  const p = [];
  if (!s.legacy) p.push("leg=0");
  if (s.status.length) p.push(`st=${enc(s.status)}`);
  if (s.admin1.length) p.push(`a1=${enc(s.admin1)}`);
  if (s.cInc.length) p.push(`c=${enc(s.cInc)}`);
  if (s.cExc.length) p.push(`cx=${enc(s.cExc)}`);
  if (s.year) p.push(`y=${s.year[0] ?? ""}-${s.year[1] ?? ""}`);
  if (s.prod.length) p.push(`pr=${enc(s.prod)}`);
  if (s.wtype.length) p.push(`wt=${enc(s.wtype)}`);
  if (s.depth.length) p.push(`dp=${enc(s.depth)}`);
  if (s.kind.length) p.push(`k=${enc(s.kind)}`);
  if (s.q) p.push(`q=${encodeURIComponent(s.q)}`);
  if (s.radius) p.push(`r=${s.radius.lat.toFixed(5)},${s.radius.lon.toFixed(5)},${+s.radius.km.toFixed(2)}`);
  if (s.sort !== (s.radius ? "distance" : "name")) p.push(`sort=${s.sort}`);
  if (s.sel) p.push(`sel=${encodeURIComponent(s.sel)}`);
  if (view && s.view) p.push(`v=${s.view.center[0].toFixed(4)},${s.view.center[1].toFixed(4)},${s.view.zoom.toFixed(2)}`);
  return `#/${p.length ? "?" + p.join("&") : ""}`;
}

// The filter part only (what the facet engine sees).
export const filterKey = (s) => JSON.stringify([s.legacy, s.status, s.admin1, s.cInc, s.cExc, s.year, s.prod, s.wtype, s.kind, s.q, s.radius, s.depth]);
export const isDefaultFilter = (s) => filterKey(s) === filterKey(defaults());
