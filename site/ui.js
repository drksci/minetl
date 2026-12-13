export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
export const n = (x) => Number(x).toLocaleString("en-AU");
// Status colour comes from pens only (CSS .mark.<STATUS>); every other status is muted. Always has a text label.
export const mark = (status, label) => `<span class="mark ${esc(status)}">${esc(label || status || "UNKNOWN")}</span>`;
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
