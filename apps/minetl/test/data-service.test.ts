import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { beforeEach, describe, expect, it } from 'vitest'
import { resetBackoff } from '../src/data/hub'
import { compareEditions, forgetPointers, pointer, refreshAll } from '../src/data/pointer'
import { handle } from '../src/data/router'
import { forgetHead } from '../src/data/routes/blob'
import { forgetStatusHead } from '../src/data/routes/jobs'
import { ROUTES } from '../src/data/table'
import { fakeHub, makeDeps, publish, SHA, SHA2, SRC_SHA, SRC_SHA2, type HubState } from './helpers'

const BASE = 'https://drksci.com/dossier/minetl/data/v1'
const get = (path: string, headers: Record<string, string> = {}) => new Request(`${BASE}${path}`, { headers })
const hook = (secret: string | undefined, body: unknown, id?: string) => new Request(`${BASE}/hooks/hub`, {
  method: 'POST', body: JSON.stringify(body),
  headers: { ...(secret === undefined ? {} : { 'x-webhook-secret': secret }), ...(id ? { 'webhook-id': id } : {}) },
})
const pushed = (repo: string) => ({ event: { action: 'update', scope: 'repo.content' }, repo: { type: 'dataset', name: repo, headSha: '0'.repeat(40) } })

let state: HubState
beforeEach(() => {
  forgetPointers(); resetBackoff(); forgetHead(); forgetStatusHead()
  state = { heads: {}, files: {} }
})

describe('pointer', () => {
  it('orders edition ids by date, number and atlas revision', () => {
    expect(compareEditions('2026-12-21.1', '2026-12-21.2')).toBeLessThan(0)
    expect(compareEditions('2026-12-21.10', '2026-12-21.2')).toBeGreaterThan(0)
    expect(compareEditions('2026-12-21.2+a1', '2026-12-21.2')).toBeGreaterThan(0)
    expect(compareEditions('2026-12-22.1', '2026-12-21.9')).toBeGreaterThan(0)
  })
  it('reads editions/current.json at the head: own repo at the head, followers at their commits', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, kv } = makeDeps(fakeHub(state).fetcher)
    expect((await pointer(deps, 'registry'))?.sha).toBe(SHA)
    expect((await pointer(deps, 'sources'))?.sha).toBe(SRC_SHA)
    expect(await pointer(deps, 'prospect')).toBeNull() // no edition published
    expect(JSON.parse(kv.map.get('current/registry') as string).edition).toBe('2026-12-21.1')
  })
  it('never moves to a held or an older edition, and leaves a pinned pointer alone', async () => {
    publish(state, '2026-12-21.2', SHA, SRC_SHA)
    const { deps, kv, clock } = makeDeps(fakeHub(state).fetcher)
    await refreshAll(deps)
    publish(state, '2026-12-22.1', SHA2, SRC_SHA2, { held: true })
    expect((await refreshAll(deps)).moved).toHaveLength(0)
    publish(state, '2026-12-21.1', SHA2, SRC_SHA2)
    expect((await refreshAll(deps)).moved).toHaveLength(0)
    kv.map.set('current/registry', JSON.stringify({ ...JSON.parse(kv.map.get('current/registry') as string), pinned: true }))
    publish(state, '2026-12-23.1', SHA2, SRC_SHA2)
    const moved = (await refreshAll(deps)).moved.map((p) => p.dataset)
    expect(moved).toEqual(['sources'])
    clock.t += 61_000
    expect((await pointer(deps, 'registry'))?.sha).toBe(SHA)
  })
  it('writes KV only when the pointer moves', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, kv } = makeDeps(fakeHub(state).fetcher)
    await refreshAll(deps); const w = kv.writes
    await refreshAll(deps); await refreshAll(deps)
    expect(kv.writes).toBe(w)
  })
})

describe('file routes', () => {
  it('serves a file at the current edition, fetched from the Hub once', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const hub = fakeHub(state); const { deps, flush } = makeDeps(hub.fetcher)
    const a = await handle(get('/registry/current/README.md'), deps); await flush()
    expect(a.status).toBe(200); expect(await a.text()).toBe('# 2026-12-21.1')
    expect(a.headers.get('cache-control')).toContain('max-age=60')
    expect(a.headers.get('x-minetl-edition')).toBe('2026-12-21.1')
    const n = hub.calls.filter((u) => u.endsWith('/README.md')).length
    const b = await handle(get('/registry/current/README.md'), deps)
    expect(await b.text()).toBe('# 2026-12-21.1')
    expect(hub.calls.filter((u) => u.endsWith('/README.md')).length).toBe(n)
  })
  it('follows the pointer: a new edition shows once the pointer moves, with no purge', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, flush } = makeDeps(fakeHub(state).fetcher, { secret: 's3' })
    expect(await (await handle(get('/registry/current/README.md'), deps)).text()).toBe('# 2026-12-21.1'); await flush()
    publish(state, '2026-12-22.1', SHA2, SRC_SHA2)
    expect((await handle(hook('s3', pushed('drksci/minetl')), deps)).status).toBe(200)
    expect(await (await handle(get('/registry/current/README.md'), deps)).text()).toBe('# 2026-12-22.1')
    expect(await (await handle(get('/sources/current/README.md'), deps)).text()).toBe('sources 2026-12-22.1')
  })
  it('serves immutable files by sha and by edition', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps } = makeDeps(fakeHub(state).fetcher)
    const a = await handle(get(`/registry/sha/${SHA}/README.md`), deps)
    expect(a.headers.get('cache-control')).toContain('immutable')
    expect(await (await handle(get('/sources/@2026-12-21.1/README.md'), deps)).text()).toBe('sources 2026-12-21.1')
  })
  it('answers 304 to a matching If-None-Match', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps } = makeDeps(fakeHub(state).fetcher)
    expect((await handle(get(`/registry/sha/${SHA}/README.md`, { 'if-none-match': '"e1"' }), deps)).status).toBe(304)
  })
  it('404 no-store for an unknown dataset, a missing file or a bad path, and never caches it', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, cache, flush } = makeDeps(fakeHub(state).fetcher)
    for (const p of ['/nope/current/README.md', '/registry/current/missing.json', '/registry/current/.git/config', `/registry/sha/xyz/README.md`, '/elsewhere']) {
      const r = await handle(get(p), deps)
      expect(r.status, p).toBe(404); expect(r.headers.get('cache-control')).toBe('no-store')
    }
    await flush(); expect(cache.map.size).toBe(0)
  })
  it('503 with Retry-After when the Hub is down or limiting, and cached files keep serving', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, flush } = makeDeps(fakeHub(state).fetcher)
    await handle(get('/registry/current/README.md'), deps); await flush()
    state.limited = true
    expect((await handle(get('/registry/current/README.md'), deps)).status).toBe(200)
    const r = await handle(get('/registry/current/manifest/status.json'), deps)
    expect(r.status).toBe(503); expect(r.headers.get('retry-after')).toBe('30'); expect(r.headers.get('cache-control')).toBe('no-store')
  })
})

describe('webhook', () => {
  it('503 without a configured secret; 401 for a missing or wrong one, without reading the Hub', async () => {
    const hub = fakeHub(state)
    expect((await handle(hook('x', pushed('drksci/minetl')), makeDeps(hub.fetcher).deps)).status).toBe(503)
    const { deps } = makeDeps(hub.fetcher, { secret: 's3' })
    expect((await handle(hook(undefined, pushed('drksci/minetl')), deps)).status).toBe(401)
    expect((await handle(hook('nope', pushed('drksci/minetl')), deps)).status).toBe(401)
    expect(hub.calls).toHaveLength(0)
  })
  it('ignores a repeated delivery and a repository not on the allow-list', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const hub = fakeHub(state); const { deps } = makeDeps(hub.fetcher, { secret: 's3' })
    expect(await (await handle(hook('s3', pushed('drksci/minetl'), 'id-1'), deps)).json()).toHaveProperty('moved')
    const n = hub.calls.length
    expect(await (await handle(hook('s3', pushed('drksci/minetl'), 'id-1'), deps)).json()).toEqual({ ignored: 'repeated delivery' })
    expect((await handle(hook('s3', pushed('someone/else')), deps)).status).toBe(202)
    expect(hub.calls.length).toBe(n)
  })
})

describe('webhook, when the Hub still names the commit before', () => {
  it('reads the commit the delivery names, and takes the newer edition of the two', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps } = makeDeps(fakeHub(state).fetcher, { secret: 's3' })
    await pointer(deps, 'registry')
    publish(state, '2026-12-21.2', SHA2, SRC_SHA2)
    state.heads['drksci/minetl'] = SHA // the head has not caught up with the push
    const body = { ...pushed('drksci/minetl'), repo: { type: 'dataset', name: 'drksci/minetl', headSha: SHA2 } }
    expect(await (await handle(hook('s3', body, 'id-2'), deps)).json()).toMatchObject({ moved: [{ dataset: 'registry', edition: '2026-12-21.2', sha: SHA2 }, { dataset: 'sources' }] })
  })
  it('a commit that is not in the repository, or holds an older or a held edition, moves nothing', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    publish(state, '2026-12-21.2', SHA2, SRC_SHA2)
    const { deps } = makeDeps(fakeHub(state).fetcher, { secret: 's3' })
    await pointer(deps, 'registry')
    const named = (sha: string) => ({ ...pushed('drksci/minetl'), repo: { type: 'dataset', name: 'drksci/minetl', headSha: sha } })
    expect(await (await handle(hook('s3', named('9'.repeat(40)), 'id-3'), deps)).json()).toEqual({ moved: [] })
    expect(await (await handle(hook('s3', named(SHA), 'id-4'), deps)).json()).toEqual({ moved: [] })
    expect((await pointer(deps, 'registry'))?.edition).toBe('2026-12-21.2')
  })
})

describe('/jobs', () => {
  const STATUS_SHA = 'e'.repeat(40)
  const said = { job: 'minetl-edition', outcome: 'ok', edition: '2026-12-21.1', reason: 'published', finished: '2026-12-21T01:00:00Z', trigger: 'a' }
  const writeStatus = () => {
    state.heads['drksci/minetl#status'] = STATUS_SHA
    state.files[`drksci/minetl@${STATUS_SHA}`] = { 'status/jobs.json': said }
  }

  it('is 404 until a run has written a status, then serves it from the head of the status branch', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps } = makeDeps(fakeHub(state).fetcher)
    const none = await handle(get('/jobs'), deps)
    expect(none.status).toBe(404); expect(none.headers.get('cache-control')).toBe('no-store')
    writeStatus()
    const res = await handle(get('/jobs'), deps)
    expect(await res.json()).toEqual(said)
    expect(res.headers.get('cache-control')).toContain('max-age=60')
  })
  it('a status commit and its webhook move no pointer', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, kv } = makeDeps(fakeHub(state).fetcher, { secret: 's3' })
    await refreshAll(deps); const writes = kv.writes
    writeStatus()
    expect(await (await handle(hook('s3', pushed('drksci/minetl')), deps)).json()).toEqual({ moved: [] })
    expect(kv.writes).toBe(writes)
  })
})

describe('the route table', () => {
  it('generates /current and the OpenAPI document', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps } = makeDeps(fakeHub(state).fetcher)
    const cur = (await (await handle(get('/current'), deps)).json()) as Record<string, { sha: string; hub: string }>
    expect(Object.keys(cur).sort()).toEqual(['registry', 'sources'])
    expect(cur.registry?.hub).toBe(`https://huggingface.co/datasets/drksci/minetl/resolve/${SHA}/`)
    const doc = (await (await handle(get('/openapi.json'), deps)).json()) as { paths: Record<string, Record<string, { operationId: string }>> }
    const ops = Object.values(doc.paths).flatMap((p) => Object.values(p).map((o) => o.operationId)).sort()
    expect(ops).toEqual(ROUTES.map((r) => r.name).sort())
    expect(ops).toEqual(expect.arrayContaining(['current', 'fileAtSha', 'fileAtEdition', 'fileCurrent', 'hookHub', 'openapi']))
  })
  it('src/data imports nothing from the page code', () => {
    const dir = join(__dirname, '../src/data')
    const files = readdirSync(dir, { recursive: true }).map(String).filter((f) => f.endsWith('.ts'))
    for (const f of files) {
      const src = readFileSync(join(dir, f), 'utf8')
      expect(src, f).not.toMatch(/from '(@\/(?!data\/)|\.\.\/(\.\.\/)?(lib|components|routes))/)
    }
  })
})

describe('blobs', () => {
  const sha = '9'.repeat(64)
  it('serves a content-addressed file of the documents store, immutable, with its content type', async () => {
    state.heads['drksci/minetl-documents'] = SHA
    state.files[`drksci/minetl-documents@${SHA}`] = { [`blobs/99/${sha}.svg`]: '<svg/>' }
    const { deps } = makeDeps(fakeHub(state).fetcher)
    const res = await handle(get(`/blobs/${sha}.svg`), deps)
    expect(res.status).toBe(200)
    expect(res.headers.get('content-type')).toBe('image/svg+xml')
    expect(res.headers.get('cache-control')).toContain('immutable')
    expect(await res.text()).toBe('<svg/>')
  })
  it('is a 404, never cached, for a bad name or a blob the store lacks', async () => {
    state.heads['drksci/minetl-documents'] = SHA
    const { deps } = makeDeps(fakeHub(state).fetcher)
    for (const p of [`/blobs/${sha}.svg`, '/blobs/abc.png', `/blobs/${sha}.exe`]) {
      const res = await handle(get(p), deps)
      expect(res.status).toBe(404)
      expect(res.headers.get('cache-control')).toBe('no-store')
    }
  })
})
