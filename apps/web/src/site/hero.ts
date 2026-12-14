// The hero picture of a site page: a satellite view of the site from the Mapbox Static Images API, fetched by the Worker
// once and then served from the edge cache (owner, 2026-12-14; amends D79, see docs/COSTS.md). Off unless the Worker's
// `SITE_HERO` variable is "mapbox" and `MAPBOX_PUBLIC_TOKEN` is set (the explorer's URL-restricted public token, passed by
// deploy.yml; the request carries the canonical host as its Referer, which the restriction checks): with either missing
// no page links a picture and this route answers 404, so nothing is spent. Kill switch: set SITE_HERO to "off". Only ids that have a payload are drawn, at the payload's own position,
// so the route is never a general proxy for Mapbox. A failed upstream answer is never cached.
import { findPayload, type Assets, type SiteConfig } from './handler'
import { HERO_HEIGHT, HERO_WIDTH } from './render'

export interface HeroEnv { SITE_HERO?: string; MAPBOX_PUBLIC_TOKEN?: string }

export interface EdgeCache { match(request: Request): Promise<Response | undefined>; put(request: Request, response: Response): Promise<void> }

// a month at the edge, a week in browsers: one upstream request per site per edge location per month at most
export const HERO_CACHE = 'public, max-age=604800, s-maxage=2592000'
const ZOOM = 15
const STYLE = 'mapbox/satellite-v9'
const PIN = 'ff2e7e' // --ds-pen-pink

export function heroEnabled(env: HeroEnv): boolean {
  return env.SITE_HERO === 'mapbox' && typeof env.MAPBOX_PUBLIC_TOKEN === 'string' && env.MAPBOX_PUBLIC_TOKEN.startsWith('pk.')
}

/** The upstream image URL for a position (logo and attribution kept in the image). */
export function mapboxUrl(lat: number, lon: number, token: string): string {
  const lo = lon.toFixed(5)
  const la = lat.toFixed(5)
  return `https://api.mapbox.com/styles/v1/${STYLE}/static/pin-l+${PIN}(${lo},${la})/${lo},${la},${ZOOM},0/${HERO_WIDTH}x${HERO_HEIGHT}?access_token=${encodeURIComponent(token)}`
}

const miss = (status = 404) => new Response(null, { status, headers: { 'Cache-Control': 'no-store' } })

export async function handleHero(request: Request, assets: Assets, cfg: SiteConfig, env: HeroEnv, cache: EdgeCache | null,
  fetcher: (url: string, init: RequestInit) => Promise<Response> = (u, i) => fetch(u, i)): Promise<Response | null> {
  if (request.method !== 'GET' && request.method !== 'HEAD') return null
  const url = new URL(request.url)
  const m = new RegExp(`^/${cfg.base}-hero/([a-z2-7]{10})$`).exec(url.pathname)
  if (!m) return null
  if (!heroEnabled(env)) return miss()
  const key = new Request(`${url.origin}${url.pathname}`)
  const cached = cache ? await cache.match(key) : undefined
  if (cached) return request.method === 'HEAD' ? new Response(null, { status: cached.status, headers: cached.headers }) : cached
  const p = await findPayload(assets, url.origin, cfg, m[1])
  const place = p && typeof p.place === 'object' && p.place !== null ? (p.place as Record<string, unknown>) : null
  const lat = typeof place?.lat === 'number' ? place.lat : NaN
  const lon = typeof place?.lon === 'number' ? place.lon : NaN
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 85 || Math.abs(lon) > 180) return miss()
  const up = await fetcher(mapboxUrl(lat, lon, env.MAPBOX_PUBLIC_TOKEN!), { headers: { Referer: `https://${cfg.host}/` } })
  if (!up.ok) {
    await up.body?.cancel()
    return miss(502)
  }
  const bytes = await up.arrayBuffer()
  const headers = { 'Content-Type': up.headers.get('Content-Type') ?? 'image/png', 'Cache-Control': HERO_CACHE, 'X-Robots-Tag': 'noindex' }
  if (cache) await cache.put(key, new Response(bytes, { status: 200, headers }))
  return new Response(request.method === 'HEAD' ? null : bytes, { status: 200, headers })
}
