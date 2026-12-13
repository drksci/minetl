// Personality from the owner's Stope page (DECISIONS D51; docs/SPEC-UX.md sections 7 and 8),
// confined to the loader and the induction: the "Digging up…" console with real steps and real
// numbers, the "Site induction" acknowledgment, and a small miner in the mono face.
import { esc, store } from "./ui.js";

export const CREDIT = `<a class="credit" href="https://www.youtube.com/@qldabandonedmines" rel="noopener" target="_blank">Built by Buck and John c/o QLD Abandoned Mines</a>`;
export const MINER = [
  '    .-"""-.    ',
  "   /  <b>(#)</b>  \\   ",
  "  |_________|  ",
  "   | o   o |   ",
  "   |   -   |   ",
  "    \\_____/    ",
  "   /|=====|\\   ",
].join("\n");

// ---- loader: steps tick over as they complete, with what was loaded and how long it took
export class Loader {
  constructor(root) {
    this.root = root; this.t0 = performance.now(); this.steps = new Map();
    root.innerHTML = `<div class="console" role="status" aria-live="polite" aria-label="Loading">
      <pre class="miner" aria-hidden="true">${MINER}</pre>
      <div class="console-h">Digging up<span class="dots" aria-hidden="true"></span></div>
      <ol class="console-steps"></ol>
      <p class="console-foot">The map is usable while this runs. ${CREDIT}</p></div>`;
    this.list = root.querySelector(".console-steps");
  }
  step(key, label) {
    const li = document.createElement("li"); li.className = "cs wait";
    li.innerHTML = `<span class="cs-b" aria-hidden="true"></span><span class="cs-k">${esc(label)}</span><span class="cs-v">…</span><span class="cs-t"></span>`;
    this.list.append(li); this.steps.set(key, li);
  }
  done(key, value, failed = false) {
    const li = this.steps.get(key);
    if (!li) return;
    li.className = `cs ${failed ? "failed" : "done"}`;
    li.querySelector(".cs-v").textContent = value;
    li.querySelector(".cs-t").textContent = `${((performance.now() - this.t0) / 1000).toFixed(2)} s`;
  }
  get finished() { return [...this.steps.values()].every((li) => !li.classList.contains("wait")); }
}

// ---- induction: once per device, reopenable from the safety line and About
const KEY = "ama.induction.v1";
export function induction(dialog, { force = false } = {}) {
  if (!force && store.get(KEY) === "1") return false;
  dialog.innerHTML = `<div class="ind">
    <pre class="miner" aria-hidden="true">${MINER}</pre>
    <div class="ind-body">
      <div class="label">Before you look around</div>
      <h2 id="ind-h">Site induction</h2>
      <ol class="ind-list">
        <li><b>Old workings are dangerous.</b> Shafts, adits and subsidence are often unmarked, unstable or full of bad air. Never enter workings.</li>
        <li><b>Positions can be wrong.</b> Records come from many publishers across more than a century; some are hundreds of metres out, and some workings are missing.</li>
        <li><b>Not for navigation.</b> Do not use this atlas to find your way or to make safety decisions.</li>
        <li><b>Respect land access and cultural heritage.</b> Most sites are on private, leased, Crown or Aboriginal land. Ask the land manager and Traditional Owners first, and leave everything as you found it.</li>
        <li><b>Data licences.</b> The records are open government data; each publisher requires attribution. See <a href="#/sources">Sources</a>.</li>
      </ol>
      <button type="button" class="btn primary" id="ind-ok" autofocus>I understand. Open the atlas</button>
      <p class="ind-foot">Induction adapted from Stope. ${CREDIT}</p>
    </div></div>`;
  dialog.setAttribute("aria-labelledby", "ind-h");
  dialog.addEventListener("close", () => { store.set(KEY, "1"); document.body.dataset.inductionState = "done"; }, { once: true });
  dialog.addEventListener("cancel", (e) => { e.preventDefault(); dialog.close("ok"); }, { once: true });
  dialog.querySelector('a[href="#/sources"]').addEventListener("click", () => dialog.close("ok"));
  dialog.querySelector("#ind-ok").addEventListener("click", () => dialog.close("ok"));
  document.body.dataset.inductionState = "open";
  dialog.showModal();
  return true;
}
