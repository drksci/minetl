import { parseDatasets, type DataDeps, type Fetch, type FileCache, type Kv } from '../src/data/deps'

export const SHA = 'a'.repeat(40)
export const SHA2 = 'b'.repeat(40)
export const SRC_SHA = 'c'.repeat(40)
export const SRC_SHA2 = 'd'.repeat(40)

export const MANIFEST = {
  product: 'minetl', generated_at: '2026-12-21T00:00:00Z',
  sources: [{ id: 'au_qld_minocc', urn: 'urn:minetl:source:au/qld/minocc', name: 'Live <b>Source</b>', country: 'AU', country_name: 'Australia', admin1: 'AU-QLD', admin1_name: 'Queensland', publisher: 'P', kind: 'arcgis', licence: 'CC-BY-4.0', status: 'live', edition: '2026-12-20.1', rows: 1234, updated: '2026-12-20' }],
  datasets: [{ repo: 'drksci/minetl', urn: 'urn:minetl:dataset:registry', kind: 'materialised', status: 'live', edition: '2026-12-20.1', updated: '2026-12-20' }],
}

export const DATASETS = JSON.stringify({
  registry: { repo: 'drksci/minetl' },
  sources: { repo: 'drksci/minetl-sources', editions: 'registry' },
  prospect: { repo: 'drksci/prospect' },
  documents: { repo: 'drksci/minetl-documents' },
})

const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { 'content-type': 'application/json' } })

/** A fake Hub: per repository a head commit and files per commit. `down` answers 503; `limited` answers 429. */
export interface HubState {
  heads: Record<string, string> // "<repo>" -> head of main, "<repo>#<branch>" -> head of another branch
  files: Record<string, Record<string, unknown>> // "<repo>@<sha>" -> path -> JSON body or string
  down?: boolean
  limited?: boolean
}

export function fakeHub(state: HubState) {
  const calls: string[] = []
  const fetcher: Fetch = async (url) => {
    calls.push(url)
    if (state.down) return new Response('x', { status: 503 })
    if (state.limited) return new Response('x', { status: 429, headers: { 'retry-after': '30' } })
    let m = /^https:\/\/huggingface\.co\/api\/datasets\/(.+)\/revision\/([^/]+)$/.exec(url)
    if (m) { const h = state.heads[m[2] === 'main' ? m[1] as string : `${m[1]}#${m[2]}`]; return h ? json({ sha: h }) : new Response('no', { status: 404 }) }
    m = /^https:\/\/huggingface\.co\/datasets\/(.+?\/[^/]+)\/resolve\/([0-9a-f]{40})\/(.+)$/.exec(url)
    if (m) {
      const body = state.files[`${m[1]}@${m[2]}`]?.[decodeURIComponent(m[3] as string).split('/').map(decodeURIComponent).join('/')]
      if (body === undefined) return new Response('no', { status: 404 })
      return typeof body === 'string' ? new Response(body, { headers: { etag: '"e1"' } }) : json(body)
    }
    return new Response('no', { status: 404 })
  }
  return { fetcher, calls }
}

export class MemoryKv implements Kv {
  readonly map = new Map<string, string>()
  writes = 0
  async get(key: string) { return this.map.get(key) ?? null }
  async put(key: string, value: string) { this.writes++; this.map.set(key, value) }
}

export class MemoryCache implements FileCache {
  readonly map = new Map<string, { body: ArrayBuffer; headers: Headers }>()
  async match(key: string) {
    const e = this.map.get(key)
    return e ? new Response(e.body.slice(0), { headers: e.headers }) : undefined
  }
  async put(key: string, res: Response) { this.map.set(key, { body: await res.arrayBuffer(), headers: new Headers(res.headers) }) }
}

export function makeDeps(fetcher: Fetch, opts: { secret?: string; clock?: { t: number } } = {}) {
  const clock = opts.clock ?? { t: 1_000_000_000_000 }
  const deferred: Promise<unknown>[] = []
  const kv = new MemoryKv()
  const cache = new MemoryCache()
  const deps: DataDeps = {
    datasets: parseDatasets(DATASETS), kv, cache, fetch: fetcher, now: () => clock.t,
    defer: (p) => { deferred.push(p) }, webhookSecret: opts.secret,
  }
  return { deps, kv, cache, clock, flush: () => Promise.all(deferred.splice(0)) }
}

/** An edition published to the fake Hub: registry at `sha`, sources at `srcSha`, with a status manifest and cards. */
export function publish(state: HubState, edition: string, sha: string, srcSha: string, extra: { tables?: string[]; held?: boolean } = {}) {
  const tables = extra.tables ?? ['urn:minetl:table:registry/sites']
  state.heads['drksci/minetl'] = sha
  state.heads['drksci/minetl-sources'] = srcSha
  state.files[`drksci/minetl@${sha}`] = {
    'editions/current.json': { edition, commits: { 'drksci/minetl': sha, 'drksci/minetl-sources': srcSha }, manifest_sha256: 'f'.repeat(64), held: extra.held ?? false },
    [`editions/${edition}.json`]: { edition, commits: { 'drksci/minetl': sha, 'drksci/minetl-sources': srcSha } },
    'manifest/status.json': MANIFEST,
    [`cards/urn:minetl:edition:${edition}.json`]: { urn: `urn:minetl:edition:${edition}`, kind: 'edition', title: `Edition ${edition}`, data_version: '1.0.0', tables: tables.map((urn) => ({ urn, rows: 10, columns: 3 })) },
    ...Object.fromEntries(tables.map((urn) => [`cards/${urn}.json`, { urn, kind: 'table', title: urn.split(':')[3], columns: [{ name: 'site_id', type: 'string' }], facts: [{ label: 'Rows', value: '10' }] }])),
    'README.md': `# ${edition}`,
  }
  state.files[`drksci/minetl-sources@${srcSha}`] = { 'README.md': `sources ${edition}` }
}
