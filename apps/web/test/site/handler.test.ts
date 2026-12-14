import { beforeEach, describe, expect, it } from 'vitest'
import { bucketOf, indexPath, shardPath } from '../../src/site/bucket'
import { clearShards, handleSite, MISS_CACHE, PAGE_CACHE, siteIdOf, type Assets } from '../../src/site/handler'
import { renderSite } from '../../src/site/render'
import { fixtures, OPTS } from './fixtures'

const CFG = { base: OPTS.base, assets: OPTS.assets, host: OPTS.host }

/** The fixtures packed into shards and served as the ASSETS binding would, counting fetches. */
const N = 7

function assets(index: unknown = { v: 1, n: N, edition: 'e', sites: 9 }): Assets & { fetches: number } {
  const shards = new Map<string, unknown>()
  for (const [, p] of fixtures()) {
    const path = shardPath(CFG.assets, bucketOf(p.id as string, N)!)
    shards.set(path, { ...(shards.get(path) as object), [p.id as string]: p })
  }
  if (index !== null) shards.set(indexPath(CFG.assets), index) // null: no index file
  const a = {
    fetches: 0,
    async fetch(input: Request | string | URL) {
      a.fetches++
      const path = new URL(input instanceof Request ? input.url : input).pathname
      const s = shards.get(path)
      return s ? new Response(JSON.stringify(s), { headers: { 'Content-Type': 'application/json' } }) : new Response('nope', { status: 404 })
    },
  }
  return a
}

const at = (path: string, init?: RequestInit, host = 'drksci.com') => new Request(`https://${host}${path}`, init)
const FULL = '/dossier-ama-queensland-mount-morgan-gold-h4rx4557ew'
const EDITION = '6c625bf2ffc4'

describe('handleSite', () => {
  let a: ReturnType<typeof assets>
  beforeEach(() => {
    clearShards()
    a = assets()
  })

  it('200: the rendered page, cached per edition, with an ETag', async () => {
    const res = (await handleSite(at(FULL), a, CFG))!
    expect(res.status).toBe(200)
    expect(res.headers.get('Content-Type')).toBe('text/html; charset=utf-8')
    expect(res.headers.get('Cache-Control')).toBe(PAGE_CACHE)
    expect(res.headers.get('ETag')).toBe(`"${EDITION}-h4rx4557ew"`)
    expect(res.headers.get('X-Robots-Tag')).toBeNull()
    const body = await res.text()
    expect(body).toBe(renderSite(fixtures().find(([n]) => n === 'AMA-H4RX4557EW')![1], OPTS))
    expect(res.headers.get('Content-Length')).toBe(String(new TextEncoder().encode(body).byteLength))
  })

  it('200 on another host: noindex in the page and the header, its own ETag', async () => {
    const res = (await handleSite(at(FULL, undefined, 'drksci-ama-dossier.example.workers.dev'), a, CFG))!
    expect(res.status).toBe(200)
    expect(res.headers.get('X-Robots-Tag')).toBe('noindex')
    expect(res.headers.get('ETag')).toBe(`"${EDITION}-h4rx4557ew-n"`)
    expect(await res.text()).toContain('<meta name="robots" content="noindex">')
  })

  it('HEAD: the same headers, no body', async () => {
    const get = (await handleSite(at(FULL), a, CFG))!
    const head = (await handleSite(at(FULL, { method: 'HEAD' }), a, CFG))!
    expect(head.status).toBe(200)
    expect(head.body).toBeNull()
    expect([...head.headers]).toEqual([...get.headers])
  })

  it('304 when the ETag matches', async () => {
    const res = (await handleSite(at(FULL, { headers: { 'If-None-Match': `W/"${EDITION}-h4rx4557ew"` } }), a, CFG))!
    expect(res.status).toBe(304)
    expect(res.body).toBeNull()
  })

  it.each([
    ['/dossier-ama-old-name-h4rx4557ew', FULL],
    ['/dossier-ama-h4rx4557ew', FULL],
    ['/dossier-ama-queensland-mount-morgan-gold-H4RX4557EW', FULL],
    ['/dossier-ama-old-name-h4rx4557ew?sel=1&x=%20', `${FULL}?sel=1&x=%20`],
    ['/dossier-ama-anything-g4o3k42r22', '/dossier-ama-g4o3k42r22'],
  ])('301 %s -> %s', async (from, to) => {
    const res = (await handleSite(at(from), a, CFG))!
    expect(res.status).toBe(301)
    expect(res.headers.get('Location')).toBe(to)
  })

  it.each([
    '/dossier-ama-unknown-site-h4raaaaaaa', // shard present, id absent
    '/dossier-ama-2t645rto4x', // bucket 4 of 7: no fixture falls in it, so the shard is missing
  ])('404 no-store for %s', async (path) => {
    for (const method of ['GET', 'HEAD']) {
      const res = (await handleSite(at(path, { method }), a, CFG))!
      expect(res.status).toBe(404)
      expect(res.headers.get('Cache-Control')).toBe(MISS_CACHE)
      if (method === 'HEAD') expect(res.body).toBeNull()
    }
  })

  it.each([
    ['/dossier-ama', 'GET'], ['/dossier-ama-explore', 'GET'], ['/dossier-ama-assets/data/sites/3.json', 'GET'],
    ['/dossier-ama-vip-portfolio-gold-h4rx4557ew', 'GET'], ['/dossier-ama-queensland/h4rx4557ew', 'GET'], ['/elsewhere-h4rx4557ew', 'GET'],
    [FULL, 'POST'],
  ])('not a site request: %s %s goes to the app', async (path, method) => {
    expect(await handleSite(at(path, { method }), a, CFG)).toBeNull()
    expect(a.fetches).toBe(0)
  })

  it('a version 2 payload is served as the fallback page, not an error', async () => {
    const res = (await handleSite(at('/dossier-ama-victoria-future-mine-vtwoaaaaa3'), a, CFG))!
    expect(res.status).toBe(200)
    expect(await res.text()).toContain('cannot be shown in full')
  })

  it('the index and a parsed shard are reused within the isolate', async () => {
    await handleSite(at(FULL), a, CFG)
    await handleSite(at('/dossier-ama-old-h4rx4557ew'), a, CFG)
    expect(a.fetches).toBe(2)
  })

  it.each([null, { v: 2, n: 7 }, { v: 1, n: 0 }, { v: 1, n: 'x' }, [1]])('a missing or unreadable index %j: 404, and it is asked again next time', async (index) => {
    const b = assets(index)
    const res = (await handleSite(at(FULL), b, CFG))!
    expect(res.status).toBe(404)
    expect(res.headers.get('Cache-Control')).toBe(MISS_CACHE)
    await handleSite(at(FULL), b, CFG)
    expect(b.fetches).toBe(2)
  })
})

describe('siteIdOf', () => {
  it.each([
    ['/dossier-ama-queensland-mount-morgan-gold-h4rx4557ew', 'h4rx4557ew'],
    ['/dossier-ama-H4RX4557EW', 'h4rx4557ew'],
    ['/dossier-ama-%68%34rx4557ew', 'h4rx4557ew'],
    ['/dossier-ama-queensland', 'queensland'], // ten letters: a site id as far as the URL can tell; index pages are static files served first
    ['/dossier-ama-gold-page-2', null],
    ['/dossier-ama-morganh4rx4557ew', null],
    ['/dossier-ama-%E0%A4%A', null],
    ['/dossier-ama-vip-abcdefghij', null],
  ])('%s -> %s', (path, id) => expect(siteIdOf(path, 'dossier-ama')?.id ?? null).toBe(id))
})
