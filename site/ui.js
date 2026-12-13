export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
export const n = (x) => Number(x).toLocaleString("en-AU");
// Status words (owner, 2026-12-13): one word per status, from catalog/ontology/site_status.yaml
// through data/gold/explore/index.json, set once at start-up. A code is never shown.
const VOCAB = { label: {}, desc: {}, legacy: {}, order: [], group: {} };
export function setStatusVocab(v) {
  if (!v || !v.values) return;
  VOCAB.order = [...v.values];
  VOCAB.group = v.group || {};
  v.values.forEach((code, i) => { VOCAB.label[code] = v.labels[i]; VOCAB.desc[code] = (v.descriptions || [])[i] || ""; VOCAB.legacy[code] = !!(v.legacy || [])[i]; });
}
// The one word for the legacy statuses as a group (the default view and its toggle) and its definition.
export const groupLabel = () => VOCAB.group.label || VOCAB.order.filter((c) => VOCAB.legacy[c]).map((c) => VOCAB.label[c]).join(", ");
export const groupDesc = () => VOCAB.group.description || "";
export const statusVocab = () => VOCAB.order.map((code) => ({ code, label: VOCAB.label[code], desc: VOCAB.desc[code], legacy: VOCAB.legacy[code] }));
export const statusLabel = (code) => VOCAB.label[code] || (code ? code.charAt(0) + code.slice(1).toLowerCase().replace(/_/g, " ") : "Unknown");
export const statusDesc = (code) => VOCAB.desc[code] || "";
// Status colour comes from pens only (CSS .mark.<STATUS>); every other status is muted. Always has a text label.
export const mark = (status, label) => { const d = statusDesc(status); return `<span class="mark ${esc(status)}"${d ? ` title="${esc(d)}"` : ""}>${esc(VOCAB.label[status] || label || statusLabel(status))}</span>`; };
export const link = (href, text) => (href ? `<a href="${esc(href)}" rel="noopener">${esc(text ?? href)}</a>` : esc(text ?? ""));
export const tok = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
export const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
export const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
// Storage can be missing or throw (private windows, blocked site data): never let it break the page.
export const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* not remembered on this device */ } },
  del: (k) => { try { localStorage.removeItem(k); } catch { /* nothing to forget */ } },
};
export const km = (d) => (d < 1 ? `${Math.round(d * 1000)} m` : d < 10 ? `${d.toFixed(1)} km` : `${Math.round(d)} km`);
export const plural = (k, one, many = one + "s") => `${n(k)} ${k === 1 ? one : many}`;
