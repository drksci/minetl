import { beforeEach, describe, expect, it } from 'vitest'
import { bucketOf, shardPath } from '../../src/site/bucket'
import { clearShards, handleSite, MISS_CACHE, PAGE_CACHE, siteIdOf, type Assets } from '../../src/site/handler'
import { renderSite } from '../../src/site/render'
import { fixtures, OPTS } from './fixtures'

const CFG = { base: OPTS.base, assets: OPTS.assets, host: OPTS.host }

/** The fixtures packed into shards and served as the ASSETS binding would, counting fetches. */
function assets(): Assets & { fetches: number } {
  const shards = new Map<string, Record<string, unknown>>()
  for (const [, p] of fixtures()) {
    const path = shardPath(CFG.assets, bucketOf(p.id as string)!)
    shards.set(path, { ...shards.get(path), [p.id as string]: p })
  }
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
const FULL = '/dossier-ama-queensland-burra-west-gold-shaft-2t645rto4x'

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
    expect(res.headers.get('ETag')).toBe('"2026-12-13-2t645rto4x"')
    expect(res.headers.get('X-Robots-Tag')).toBeNull()
    const body = await res.text()
    expect(body).toBe(renderSite(fixtures().find(([n]) => n === '2t645rto4x')![1], OPTS))
    expect(res.headers.get('Content-Length')).toBe(String(new TextEncoder().encode(body).byteLength))
  })

  it('200 on another host: noindex in the page and the header, its own ETag', async () => {
    const res = (await handleSite(at(FULL, undefined, 'drksci-ama-dossier.example.workers.dev'), a, CFG))!
    expect(res.status).toBe(200)
    expect(res.headers.get('X-Robots-Tag')).toBe('noindex')
    expect(res.headers.get('ETag')).toBe('"2026-12-13-2t645rto4x-n"')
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
    const res = (await handleSite(at(FULL, { headers: { 'If-None-Match': 'W/"2026-12-13-2t645rto4x"' } }), a, CFG))!
    expect(res.status).toBe(304)
    expect(res.body).toBeNull()
  })

  it.each([
    ['/dossier-ama-old-name-2t645rto4x', FULL],
    ['/dossier-ama-2t645rto4x', FULL],
    ['/dossier-ama-queensland-burra-west-gold-shaft-2T645RTO4X', FULL],
    ['/dossier-ama-old-name-2t645rto4x?sel=1&x=%20', `${FULL}?sel=1&x=%20`],
    ['/dossier-ama-anything-g4o3k42r22', '/dossier-ama-g4o3k42r22'],
  ])('301 %s -> %s', async (from, to) => {
    const res = (await handleSite(at(from), a, CFG))!
    expect(res.status).toBe(301)
    expect(res.headers.get('Location')).toBe(to)
  })

  it.each([
    '/dossier-ama-unknown-site-zzzzzzzzzz', // shard missing
    '/dossier-ama-unknown-site-2taaaaaaaa', // shard present, id absent
    '/dossier-ama-zzzzzzzzzz',
  ])('404 no-store for %s', async (path) => {
    for (const method of ['GET', 'HEAD']) {
      const res = (await handleSite(at(path, { method }), a, CFG))!
      expect(res.status).toBe(404)
      expect(res.headers.get('Cache-Control')).toBe(MISS_CACHE)
      if (method === 'HEAD') expect(res.body).toBeNull()
    }
  })

  it.each([
    ['/dossier-ama', 'GET'], ['/dossier-ama-explore', 'GET'], ['/dossier-ama-assets/data/sites/2t.json', 'GET'],
    ['/dossier-ama-vip-portfolio-gold-2t645rto4x', 'GET'], ['/dossier-ama-queensland/2t645rto4x', 'GET'], ['/elsewhere-2t645rto4x', 'GET'],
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

  it('a parsed shard is reused within the isolate', async () => {
    await handleSite(at(FULL), a, CFG)
    await handleSite(at('/dossier-ama-old-2t645rto4x'), a, CFG)
    expect(a.fetches).toBe(1)
  })
})

describe('siteIdOf', () => {
  it.each([
    ['/dossier-ama-queensland-burra-west-gold-shaft-2t645rto4x', '2t645rto4x'],
    ['/dossier-ama-2T645RTO4X', '2t645rto4x'],
    ['/dossier-ama-%32t645rto4x', '2t645rto4x'],
    ['/dossier-ama-queensland', 'queensland'], // ten letters: a site id as far as the URL can tell; index pages are static files served first
    ['/dossier-ama-gold-page-2', null],
    ['/dossier-ama-burra2t645rto4x', null],
    ['/dossier-ama-%E0%A4%A', null],
    ['/dossier-ama-vip-abcdefghij', null],
  ])('%s -> %s', (path, id) => expect(siteIdOf(path, 'dossier-ama')?.id ?? null).toBe(id))
})
