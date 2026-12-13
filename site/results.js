// Virtualised results list: only the rows in sight (plus a margin) exist in the DOM, so a list of
// every matching site in view (up to all ~116k) scrolls without cost. Row height comes from CSS.
export class VirtualList {
  constructor(root, { render, onPick, onHover }) {
    this.root = root; this.render = render; this.onPick = onPick; this.onHover = onHover;
    this.items = new Int32Array(0); this.selected = -1; this.active = -1;
    root.innerHTML = `<div class="vl-space"></div><div class="vl-rows"></div>`;
    this.space = root.firstElementChild; this.rows = root.lastElementChild;
    // scroll position and height are cached from their events, so a paint never reads layout
    // right after a write (which would force a synchronous layout of the whole page)
    this.rowH = 0; this.top = 0; this.H = 0;
    root.addEventListener("scroll", () => { this.top = root.scrollTop; this.paint(); }, { passive: true });
    // Only a change of height changes which rows are in sight; a panel resize that changes only
    // the width (dragging its edge) leaves the rows alone, and CSS reflows them.
    new ResizeObserver(([e]) => { const H = e.contentRect.height; if (H === this.H) return; this.H = H; this.rowH = 0; this.layout(); }).observe(root);
    root.addEventListener("click", (e) => { const r = e.target.closest("[data-i]"); if (r) this.onPick(+r.dataset.i); });
    root.addEventListener("mouseover", (e) => { const r = e.target.closest("[data-i]"); this.onHover(r ? +r.dataset.i : null); });
    root.addEventListener("mouseleave", () => this.onHover(null));
  }
  measure() {
    if (this.rowH) return this.rowH;
    const probe = document.createElement("div"); probe.className = document.body.dataset.density === "table" ? "row t" : "row"; probe.style.visibility = "hidden"; this.rows.append(probe);
    const h = probe.getBoundingClientRect().height; probe.remove();
    this.rowH = h;   // zero while the list is hidden (a collapsed panel): measured again when shown
    return h || 1;
  }
  // New items (and the selected and active rows) in one paint.
  set(items, selected = this.selected, active = this.active) {
    this.items = items; this.selected = selected; this.active = active;
    this.layout();
  }
  layout() {
    const h = this.measure();
    this.space.style.height = `${this.items.length * h}px`;
    this.top = Math.min(this.top, Math.max(0, this.items.length * h - this.H));
    this.paint(true);
  }
  indexOf(i) { for (let k = 0; k < this.items.length; k++) if (this.items[k] === i) return k; return -1; }
  paint(force = false) {
    const h = this.measure(), top = this.top, H = this.H || this.root.clientHeight;
    const a = Math.max(0, Math.floor(top / h) - 8), b = Math.min(this.items.length, Math.ceil((top + H) / h) + 8);
    if (!force && a === this.a && b === this.b) return;
    this.a = a; this.b = b;
    this.rows.style.transform = `translateY(${a * h}px)`;
    let html = "";
    for (let k = a; k < b; k++) { const i = this.items[k]; html += this.render(i, i === this.selected, i === this.active, k); }
    this.rows.innerHTML = html;
  }
  mark(selected, active = this.active) { this.selected = selected; this.active = active; this.paint(true); }
  // Scroll so that row k is in sight.
  reveal(k) {
    const h = this.measure(), top = k * h;
    const H = this.H || this.root.clientHeight;
    if (top < this.top) this.root.scrollTop = this.top = top;
    else if (top + h > this.top + H) this.root.scrollTop = this.top = top + h - H;
    this.paint();
  }
}
