export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
export const n = (x) => Number(x).toLocaleString();
// Status colour comes from pens only (CSS .mark.<STATUS>); every other status is muted. Always has a text label.
export const mark = (status) => `<span class="mark ${esc(status)}">${esc(status || "UNKNOWN")}</span>`;
export const link = (href, text) => (href ? `<a href="${esc(href)}" rel="noopener">${esc(text ?? href)}</a>` : esc(text ?? ""));
export const tok = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
