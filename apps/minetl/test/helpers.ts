import type { Deps } from '../src/lib/data'
import type { Fetch } from '../src/lib/hf'
import { MemoryStore } from '../src/lib/store'

export const SHA = 'a'.repeat(40)
export const SHA2 = 'b'.repeat(40)

export const MANIFEST = {
  product: 'minetl', generated_at: '2026-12-21T00:00:00Z',
  sources: [{ id: 'au_qld_minocc', urn: 'urn:minetl:source:au/qld/minocc', name: 'Live <b>Source</b>', country: 'AU', country_name: 'Australia', admin1: 'AU-QLD', admin1_name: 'Queensland', publisher: 'P', kind: 'arcgis', licence: 'CC-BY-4.0', status: 'live', edition: '2026-12-20.1', rows: 1234, updated: '2026-12-20' }],
  datasets: [{ repo: 'drksci/minetl', urn: 'urn:minetl:dataset:registry', kind: 'materialised', status: 'live', edition: '2026-12-20.1', updated: '2026-12-20' }],
}

const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { 'content-type': 'application/json' } })

/** A fake Hugging Face: `state.sha` null => repo missing; `state.down` => 503. */
export function fakeHf(state: { sha: string | null; down?: boolean; manifest?: unknown; cards?: Record<string, unknown> }) {
  const calls: string[] = []
  const fetcher: Fetch = async (url) => {
    calls.push(url)
    if (state.down) return new Response('x', { status: 503 })
    if (state.sha === null) return new Response('nope', { status: 404 })
    if (url.endsWith('/api/datasets/drksci/minetl')) return json({ sha: state.sha })
    if (url.includes(`/resolve/${state.sha}/manifest/status.json`)) return json(state.manifest ?? MANIFEST)
    const card = Object.entries(state.cards ?? {}).find(([p]) => url.endsWith(`/resolve/${state.sha}/${p}`))
    if (card) return json(card[1])
    return new Response('nope', { status: 404 })
  }
  return { fetcher, calls }
}

export function makeDeps(fetcher: Fetch, clock = { t: 1_000_000_000 }) {
  const deferred: Promise<unknown>[] = []
  const deps: Deps = { store: new MemoryStore(), fetch: fetcher, now: () => clock.t, defer: (p) => { deferred.push(p) } }
  return { deps, clock, flush: () => Promise.all(deferred.splice(0)) }
}
