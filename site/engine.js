// Client for the facet engine worker (engine.worker.js). Only the latest query is answered on
// screen: a reply to an older query is dropped.
let worker, seq = 0, latest = 0;
const pending = new Map();

export function startEngine(url) {
  worker = new Worker(new URL("engine.worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data: m }) => {
    const p = pending.get(m.id);
    if (!p) return;
    pending.delete(m.id);
    m.type === "error" ? p.reject(new Error(m.message)) : p.resolve(m);
  };
  worker.onerror = (e) => { for (const p of pending.values()) p.reject(new Error(e.message || "facet engine failed")); pending.clear(); };
  return call({ type: "load", url });
}

function call(msg) {
  const id = ++seq;
  return new Promise((resolve, reject) => { pending.set(id, { resolve, reject }); worker.postMessage({ ...msg, id }); });
}

// Resolves with the result, or with null if a newer query was sent before this one came back.
// With { latest: false } the reply always comes back (used for one-off totals).
export async function runQuery(f, bbox, sort, { latest: only = true } = {}) {
  const id = seq + 1;
  if (only) latest = id;
  const r = await call({ type: "query", f, bbox, sort });
  return !only || r.id === latest ? r : null;
}
