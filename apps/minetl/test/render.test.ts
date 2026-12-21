import { describe, expect, it } from 'vitest'
import { route } from '../src/router'
import { fakeHf, makeDeps, SHA } from './helpers'

const get = (path: string, deps: ReturnType<typeof makeDeps>['deps'], init?: RequestInit) =>
  route(new Request(`https://drksci.com${path}`, init), { BUILD_COMMIT: 'abc1234' }, deps)

describe('fallback rendering (repo does not exist)', () => {
  const { deps } = makeDeps(fakeHf({ sha: null }).fetcher)
  it('landing renders the preview note, 19 sources, in-progress first, headers', async () => {
    const res = await get('/dossier/minetl', deps)
    expect(res.status).toBe(200)
    expect(res.headers.get('content-type')).toContain('text/html')
    expect(res.headers.get('content-security-policy')).toContain("default-src 'none'")
    expect(res.headers.get('cache-control')).toContain('stale-while-revalidate')
    const body = await res.text()
    expect(body).toContain('Preview data')
    expect(body).toContain('0/19')
    expect(body).toContain('<svg class="lineage lineage-h"')
    expect(body).toContain('build abc1234')
    expect((body.match(/<article class="card/g) ?? []).length).toBe(19)
    expect(body.indexOf('s-in_progress')).toBeLessThan(body.indexOf('s-planned'))
    expect(body).not.toContain('<script')
  })
  it('source page, unknown source, other kinds, urn redirect', async () => {
    expect((await get('/dossier/minetl/sources/au/qld/minocc', deps)).status).toBe(200)
    expect((await get('/dossier/minetl/sources/au/qld/nope', deps)).status).toBe(404)
    expect((await get('/dossier/minetl/datasets/sources', deps)).status).toBe(404)
    const r = await get('/dossier/minetl/urn/urn:minetl:source:au/qld/minocc', deps)
    expect(r.status).toBe(301)
    expect(r.headers.get('location')).toBe('/dossier/minetl/sources/au/qld/minocc')
    expect((await get('/dossier/minetl/urn/garbage', deps)).status).toBe(404)
    expect((await get('/dossier/minetl/', deps)).status).toBe(301)
  })
  it('HEAD has no body; POST elsewhere is 405', async () => {
    const h = await get('/dossier/minetl', deps, { method: 'HEAD' })
    expect(h.status).toBe(200); expect(await h.text()).toBe('')
    expect((await get('/dossier/minetl', deps, { method: 'POST' })).status).toBe(405)
  })
})

describe('live rendering from Hugging Face', () => {
  it('uses the manifest, escapes its strings, shows the data sha', async () => {
    const { deps } = makeDeps(fakeHf({ sha: SHA }).fetcher)
    const body = await (await get('/dossier/minetl', deps)).text()
    expect(body).not.toContain('Preview data')
    expect(body).toContain('1/1')
    expect(body).toContain('Live &lt;b&gt;Source&lt;/b&gt;')
    expect(body).toContain(SHA.slice(0, 12))
  })
})

describe('cards and edition pins', () => {
  const card = { urn: 'urn:minetl:source:au/qld/minocc', summary: 'Precomputed summary.', facts: [{ label: 'Sites', value: '9,999' }] }
  const hf = () => fakeHf({ sha: SHA, cards: { 'cards/urn:minetl:source:au/qld/minocc.json': card } })
  it('a live source page shows its precomputed card; a broken card is ignored', async () => {
    const body = await (await get('/dossier/minetl/sources/au/qld/minocc', makeDeps(hf().fetcher).deps)).text()
    expect(body).toContain('Precomputed summary.'); expect(body).toContain('9,999')
    const bad = fakeHf({ sha: SHA, cards: { 'cards/urn:minetl:source:au/qld/minocc.json': { urn: 'other' } } })
    expect((await get('/dossier/minetl/sources/au/qld/minocc', makeDeps(bad.fetcher).deps)).status).toBe(200)
  })
  it('a versioned permalink works only for the edition the source is at', async () => {
    const { deps } = makeDeps(hf().fetcher)
    expect((await get('/dossier/minetl/sources/au/qld/minocc@2026-12-20.1', deps)).status).toBe(200)
    expect((await get('/dossier/minetl/sources/au/qld/minocc@2026-01-01.1', deps)).status).toBe(404)
  })
})
