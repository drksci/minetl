// SPIKE stand-in for site/engine.worker.js: same file, same idea (parse once into typed arrays in a
// worker, transfer them). The real engine is kept unchanged by the port (SPEC-APP section 4).
type Msg = { type: 'load'; url: string } | { type: 'query'; a1: string[]; st: string[] }
let D: any = null

self.onmessage = async ({ data: m }: MessageEvent<Msg>) => {
  if (m.type === 'load') {
    const t0 = performance.now()
    const r = await fetch(m.url)
    const j = await r.json()
    const tParsed = performance.now()
    const n = j.n
    const skey = j.name.map((s: string) => { const l = s.toLowerCase().trim(); return /^[a-z]/.test(l) ? l : l ? '~' + l : '~~' })
    const order = new Uint32Array(n)
    for (let i = 0; i < n; i++) order[i] = i
    order.sort((a, b) => (skey[a] === skey[b] ? a - b : skey[a] < skey[b] ? -1 : 1))
    D = { n, order, status: Uint8Array.from(j.status.i), admin1: Uint8Array.from(j.admin1.i), meta: { status: j.status, admin1: j.admin1 } }
    const cols = { status: D.status.slice(), admin1: D.admin1.slice(), year: Uint16Array.from(j.year), ncom: Uint8Array.from(j.commodity.n) }
    ;(self as any).postMessage(
      { type: 'loaded', n, ids: j.id, names: j.name, cols, meta: { status: { labels: j.status.labels, values: j.status.values }, admin1: { names: j.admin1.names, values: j.admin1.values } }, ms: { fetchParse: Math.round(tParsed - t0), total: Math.round(performance.now() - t0) } },
      Object.values(cols).map((a: any) => a.buffer),
    )
  } else if (m.type === 'query') {
    const t0 = performance.now()
    const a1 = new Set(m.a1.map((c) => D.meta.admin1.values.indexOf(c)))
    const st = new Set(m.st.map((c) => D.meta.status.values.indexOf(c)))
    const out = new Uint32Array(D.n)
    let k = 0
    for (let p = 0; p < D.n; p++) {
      const i = D.order[p]
      if (a1.size && !a1.has(D.admin1[i])) continue
      if (st.size && !st.has(D.status[i])) continue
      out[k++] = i
    }
    const rows = out.slice(0, k)
    ;(self as any).postMessage({ type: 'result', rows, ms: Math.round(performance.now() - t0) }, [rows.buffer])
  }
}
