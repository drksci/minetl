import { beforeEach, describe, expect, it } from 'vitest'
import { bucketOf, indexPath, shardPath } from '../../src/site/bucket'
import { clearShards, type Assets } from '../../src/site/handler'
import { handleHero, heroEnabled, mapboxUrl, type EdgeCache } from '../../src/site/hero'
import { heroPath, renderSite } from '../../src/site/render'
import { fixtures, OPTS } from './fixtures'

const CFG = { base: OPTS.base, assets: OPTS.assets, host: OPTS.host, hero: true }
const ON = { SITE_HERO: 'mapbox', MAPBOX_PUBLIC_TOKEN: 'pk.test' }
const N = 7
const MM = fixtures().find(([n]) => n === 'AMA-H4RX4557EW')![1]

function assets(): Assets {
  const files = new Map<string, unknown>([[indexPath(CFG.assets), { v: 1, n: N, edition: 'e', sites: 1 }]])
  for (const [, p] of fixtures()) {
    const path = shardPath(CFG.assets, bucketOf(p.id as string, N)!)
    files.set(path, { ...(files.get(path) as object), [p.id as string]: p })
  }
  return { fetch: async (i) => { const f = files.get(new URL(i instanceof Request ? i.url : i).pathname); return f ? Response.json(f) : new Response(null, { status: 404 }) } }
}

function memoryCache(): EdgeCache & { size: () => number } {
  const m = new Map<string, Response>()
  return { size: () => m.size, match: async (r) => m.get(r.url)?.clone(), put: async (r, res) => void m.set(r.url, res) }
}

const at = (path: string, method = 'GET') => new Request(`https://drksci.com${path}`, { method })
const PATH = heroPath('dossier-ama', 'h4rx4557ew')

describe('hero picture', () => {
  let calls: { url: string; init: RequestInit }[]
  const upstream = (status = 200) => async (url: string, init: RequestInit) => {
    calls.push({ url, init })
    return new Response(status === 200 ? new Uint8Array([1, 2, 3]) : 'no', { status, headers: { 'Content-Type': 'image/png' } })
  }
  beforeEach(() => { calls = []; clearShards() })

  it('is on only with SITE_HERO=mapbox and a pk. token', () => {
    expect(heroEnabled(ON)).toBe(true)
    expect(heroEnabled({ SITE_HERO: 'off', MAPBOX_PUBLIC_TOKEN: 'pk.x' })).toBe(false)
    expect(heroEnabled({ SITE_HERO: 'mapbox' })).toBe(false)
    expect(heroEnabled({ SITE_HERO: 'mapbox', MAPBOX_PUBLIC_TOKEN: 'sk.secret' })).toBe(false)
  })

  it('off: 404 no-store and no upstream call', async () => {
    const res = (await handleHero(at(PATH), assets(), CFG, {}, memoryCache(), upstream()))!
    expect(res.status).toBe(404)
    expect(res.headers.get('Cache-Control')).toBe('no-store')
    expect(calls).toHaveLength(0)
  })

  it('on: fetched once at the payload position with the canonical Referer, then served from the cache', async () => {
    const cache = memoryCache()
    const a = assets()
    const first = (await handleHero(at(PATH), a, CFG, ON, cache, upstream()))!
    expect(first.status).toBe(200)
    expect(first.headers.get('Cache-Control')).toBe('public, max-age=604800, s-maxage=2592000')
    expect(new Uint8Array(await first.arrayBuffer())).toEqual(new Uint8Array([1, 2, 3]))
    expect(calls).toHaveLength(1)
    expect(calls[0].url).toBe(mapboxUrl(-23.637039, 150.369186, 'pk.test'))
    expect(calls[0].url).toContain('/static/pin-l+ff2e7e(150.36919,-23.63704)/150.36919,-23.63704,15,0/1280x520?')
    expect((calls[0].init.headers as Record<string, string>).Referer).toBe('https://drksci.com/')
    const second = (await handleHero(at(PATH), a, CFG, ON, cache, upstream()))!
    expect(second.status).toBe(200)
    expect(calls).toHaveLength(1)
    const head = (await handleHero(at(PATH, 'HEAD'), a, CFG, ON, cache, upstream()))!
    expect(head.body).toBeNull()
  })

  it('an unknown id is 404 without an upstream call; an upstream failure is 502 and not cached', async () => {
    const cache = memoryCache()
    expect((await handleHero(at(heroPath('dossier-ama', '2t645rto4x')), assets(), CFG, ON, cache, upstream()))!.status).toBe(404)
    expect(calls).toHaveLength(0)
    const res = (await handleHero(at(PATH), assets(), CFG, ON, cache, upstream(403)))!
    expect(res.status).toBe(502)
    expect(res.headers.get('Cache-Control')).toBe('no-store')
    expect(cache.size()).toBe(0)
  })

  it('other paths are not its business', async () => {
    for (const p of ['/dossier-ama-hero/h4rx4557ew.png', '/dossier-ama-hero/x', '/dossier-ama-queensland-mount-morgan-gold-h4rx4557ew']) {
      expect(await handleHero(at(p), assets(), CFG, ON, memoryCache(), upstream())).toBeNull()
    }
  })

  it('the page links the picture only when the hero is on, at the path the route serves', () => {
    expect(renderSite(MM, OPTS)).not.toContain('class="hero-img"')
    const html = renderSite(MM, { ...OPTS, hero: true })
    expect(html).toContain(`<figure class="hero-img"><img src="${PATH}" width="1280" height="520"`)
    expect(html).toContain('© Mapbox')
  })
})
