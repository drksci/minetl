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
    expect(body).toContain('<svg class="lineage"')
    expect(body).toContain('build abc1234')
    expect((body.match(/<article class="card/g) ?? []).length).toBe(19)
    expect(body.indexOf('s-in_progress')).toBeLessThan(body.indexOf('s-planned'))
    expect(body).not.toContain('<script')
  })
  it('source page, unknown source, other kinds, urn redirect', async () => {
    expect((await get('/dossier/minetl/sources/au/qld/minocc', deps)).status).toBe(200)
    expect((await get('/dossier/minetl/sources/au/qld/nope', deps)).status).toBe(404)
    expect((await get('/dossier/minetl/datasets/minetl-sources', deps)).status).toBe(404)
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
