// Virtualised results list: only the rows in sight (plus a margin) exist in the DOM, so a list of
// every matching site in view (up to all ~116k) scrolls without cost. Row height comes from CSS.
export class VirtualList {
  constructor(root, { render, onPick, onHover }) {
    this.root = root; this.render = render; this.onPick = onPick; this.onHover = onHover;
    this.items = new Int32Array(0); this.selected = -1; this.active = -1;
    root.innerHTML = `<div class="vl-space"></div><div class="vl-rows"></div>`;
    this.space = root.firstElementChild; this.rows = root.lastElementChild;
    this.rowH = 0;
    root.addEventListener("scroll", () => this.paint(), { passive: true });
    new ResizeObserver(() => { this.rowH = 0; this.paint(); }).observe(root);
    root.addEventListener("click", (e) => { const r = e.target.closest("[data-i]"); if (r) this.onPick(+r.dataset.i); });
    root.addEventListener("mouseover", (e) => { const r = e.target.closest("[data-i]"); this.onHover(r ? +r.dataset.i : null); });
    root.addEventListener("mouseleave", () => this.onHover(null));
  }
  measure() {
    if (this.rowH) return this.rowH;
    const probe = document.createElement("div"); probe.className = document.body.dataset.density === "table" ? "row t" : "row"; probe.style.visibility = "hidden"; this.rows.append(probe);
    this.rowH = probe.getBoundingClientRect().height || 1; probe.remove();
    return this.rowH;
  }
  set(items) { this.items = items; this.space.style.height = `${items.length * this.measure()}px`; this.paint(true); }
  indexOf(i) { for (let k = 0; k < this.items.length; k++) if (this.items[k] === i) return k; return -1; }
  paint(force = false) {
    const h = this.measure(), top = this.root.scrollTop, H = this.root.clientHeight;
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
    if (top < this.root.scrollTop) this.root.scrollTop = top;
    else if (top + h > this.root.scrollTop + this.root.clientHeight) this.root.scrollTop = top + h - this.root.clientHeight;
  }
}
