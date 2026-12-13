// Resizable, collapsible side panels on desktop (release R2.1). The explorer grid is
// `rail | map | results`; its two outer columns follow --rail-w and --side-w, set inline on
// <body> only when someone has resized a panel, so the defaults stay in app.css. A collapsed
// panel becomes a quiet band (its name and key count); its column is then --band wide.
//
// Dragging writes the variable once per animation frame and nothing else: no facet recount and
// no repaint of the results list while the pointer moves (the app is told when a drag starts
// and ends, and refreshes once at the end). The map follows its container through the app's
// ResizeObserver, which runs at most once per frame.
//
// Widths and collapsed state are remembered per device in localStorage (ui.js `store`, which
// never throws); the URL is not touched. On a phone (sheets) none of this applies: the CSS
// hides the handles and bands and ignores the collapsed state there.
import { $, store } from "./ui.js";

const PANELS = {
  rail: { id: "rail", cssVar: "--rail-w", widthKey: "ama.railW", openKey: "ama.rail", edge: "right", min: 14, max: 30, toggle: "rail-toggle", name: "filters" },
  side: { id: "side", cssVar: "--side-w", widthKey: "ama.sideW", openKey: "ama.side", edge: "left", min: 18, max: 60, toggle: "side-toggle", name: "results" },
};
const MAP_MIN = 16;      // rem the map keeps when a panel grows
const KEY_STEP = 1;      // rem per arrow key; Shift moves four times as far
const phone = matchMedia("(max-width: 760px)");

const rem = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
const body = document.body;
const isClosed = (k) => body.dataset[k] === "closed";
const width = (k) => $(PANELS[k].id).getBoundingClientRect().width;

// The largest width a panel may take now: its own maximum, less what the map and the other
// panel need at this window width.
function limits(k) {
  const p = PANELS[k], r = rem(), other = k === "rail" ? "side" : "rail";
  const otherW = isClosed(other) ? 0 : (last[other] || width(other));
  const room = window.innerWidth - otherW - MAP_MIN * r;
  const min = Math.round(p.min * r);
  return { min, max: Math.max(min, Math.round(Math.min(p.max * r, room))) };
}
const clamp = (k, w) => { const { min, max } = limits(k); return Math.round(Math.min(max, Math.max(min, w))); };

let hooks = { start() {}, end() {}, toggled() {} };
const last = { rail: 0, side: 0 };   // last open width in px (measured or set), for ARIA and limits
let peeking = false;                 // results opened by a selection while collapsed

function setWidth(k, w) {
  body.style.setProperty(PANELS[k].cssVar, `${w}px`);
  last[k] = w;
  aria(k);
}
function aria(k) {
  const g = $(`gutter-${k}`), { min, max } = limits(k);
  g.setAttribute("aria-valuemin", String(min));
  g.setAttribute("aria-valuemax", String(max));
  g.setAttribute("aria-valuenow", String(Math.round(last[k] || width(k))));
}

function setOpen(k, open, { remember = true, focus = false } = {}) {
  const p = PANELS[k];
  if (open === !isClosed(k)) return;
  body.dataset[k] = open ? "open" : "closed";
  $(p.toggle).setAttribute("aria-expanded", String(open));
  $(p.toggle).title = `${open ? "Hide" : "Show"} ${p.name}`;
  if (remember) store.set(p.openKey, open ? "open" : "closed");
  if (open) { last[k] = width(k); aria(k); }
  if (focus) $(open ? `gutter-${k}` : `band-${k}`).focus();
  hooks.toggled(k, open);
}
export const toggle = (k) => { if (k === "side") peeking = false; setOpen(k, isClosed(k)); };

// A site opened from the map while the results are collapsed: show the drawer by opening the
// panel for as long as the drawer is open, without changing what is remembered.
export function peek(on) {
  if (on && isClosed("side")) { peeking = true; setOpen("side", true, { remember: false }); }
  else if (!on && peeking) { peeking = false; setOpen("side", false, { remember: false }); }
}

function reset(k) {
  body.style.removeProperty(PANELS[k].cssVar);
  store.del(PANELS[k].widthKey);
  last[k] = width(k);
  aria(k);
  hooks.end(k);
}

function wireGutter(k) {
  const p = PANELS[k], g = $(`gutter-${k}`), sign = p.edge === "right" ? 1 : -1;
  let x0 = 0, w0 = 0, want = 0, frame = 0, id = null;
  const apply = () => { frame = 0; setWidth(k, want); };
  g.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || phone.matches || isClosed(k)) return;
    e.preventDefault();
    id = e.pointerId; g.setPointerCapture(id);
    x0 = e.clientX; w0 = want = width(k);
    body.dataset.resizing = k; g.classList.add("on");
    hooks.start(k);
  });
  g.addEventListener("pointermove", (e) => {
    if (e.pointerId !== id) return;
    want = clamp(k, w0 + sign * (e.clientX - x0));
    if (!frame) frame = requestAnimationFrame(apply);
  });
  const end = (e) => {
    if (e.pointerId !== id) return;
    id = null;
    if (frame) { cancelAnimationFrame(frame); apply(); }
    delete body.dataset.resizing; g.classList.remove("on");
    if (want !== w0) store.set(p.widthKey, String(want));
    hooks.end(k);
  };
  g.addEventListener("pointerup", end);
  g.addEventListener("pointercancel", end);
  g.addEventListener("dblclick", () => reset(k));
  g.addEventListener("keydown", (e) => {
    const step = KEY_STEP * rem() * (e.shiftKey ? 4 : 1), { min, max } = limits(k);
    let w = null;
    if (e.key === "ArrowRight") w = (last[k] || width(k)) + sign * step;
    else if (e.key === "ArrowLeft") w = (last[k] || width(k)) - sign * step;
    else if (e.key === "Home") w = min;
    else if (e.key === "End") w = max;
    else if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); setOpen(k, false, { focus: true }); return; }
    else return;
    e.preventDefault(); e.stopPropagation();
    setWidth(k, clamp(k, w));
    store.set(p.widthKey, String(last[k]));
    hooks.end(k);
  });
}

// A remembered width, clamped to this window (not written back, so a wider window gets it again).
function restoreWidth(k) {
  const v = Number(store.get(PANELS[k].widthKey));
  if (v > 0 && Number.isFinite(v)) setWidth(k, clamp(k, v));
}

export function initPanels({ start, end, toggled } = {}) {
  hooks = { start: start || hooks.start, end: end || hooks.end, toggled: toggled || hooks.toggled };
  for (const k of Object.keys(PANELS)) {
    const p = PANELS[k];
    wireGutter(k);
    $(`band-${k}`).addEventListener("click", () => { if (k === "side") peeking = false; setOpen(k, true); $(p.toggle).focus(); });
    $(p.toggle).addEventListener("click", () => {
      if (k === "rail" && phone.matches) { body.dataset.sheet = body.dataset.sheet === "facets" ? "" : "facets"; return; }
      toggle(k);
    });
    body.dataset[k] = "open";
    if (store.get(p.openKey) === "closed") setOpen(k, false, { remember: false });
  }
  restoreWidth("rail"); restoreWidth("side");
  for (const k of Object.keys(PANELS)) { if (!isClosed(k)) last[k] = last[k] || width(k); aria(k); }
  let t;
  window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => { restoreWidth("rail"); restoreWidth("side"); aria("rail"); aria("side"); }, 150); });
}

// Band counts: active filters on the rail, sites in view on the results.
export function setCounts(filters, results) {
  $("band-rail-n").textContent = filters ? String(filters) : "";
  $("band-side-n").textContent = results;
}
