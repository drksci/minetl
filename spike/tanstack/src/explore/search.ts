// The explorer's state is its URL (SPEC-UX section 2). The spike keeps today's keys and comma lists
// (st=ABANDONED,CLOSED&a1=AU-QLD) so links shared from the current explorer keep working.
export type ExploreSearch = { a1?: string[]; st?: string[]; sel?: string; q?: string }

const list = (v: unknown) =>
  Array.isArray(v) ? v.map(String) : typeof v === 'string' && v ? v.split(',').filter(Boolean) : undefined

export function validateExploreSearch(raw: Record<string, unknown>): ExploreSearch {
  const s: ExploreSearch = {}
  const a1 = list(raw.a1); if (a1?.length) s.a1 = a1
  const st = list(raw.st); if (st?.length) s.st = st
  if (typeof raw.sel === 'string' && /^AMA-[A-Z2-7]{10}$/.test(raw.sel)) s.sel = raw.sel
  if (typeof raw.q === 'string' && raw.q.length <= 200) s.q = raw.q
  return s
}

// Router-wide: plain key=value pairs, arrays as comma lists, no JSON in the URL.
export function parseSearch(str: string): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [k, v] of new URLSearchParams(str)) out[k] = v
  return out
}
export function stringifySearch(search: Record<string, unknown>): string {
  const p: string[] = []
  for (const [k, v] of Object.entries(search)) {
    if (v == null || v === '' || (Array.isArray(v) && !v.length)) continue
    const val = Array.isArray(v) ? v.map((x) => encodeURIComponent(String(x))).join(',') : encodeURIComponent(String(v))
    p.push(`${encodeURIComponent(k)}=${val}`)
  }
  return p.length ? `?${p.join('&')}` : ''
}
