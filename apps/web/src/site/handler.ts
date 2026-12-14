// Site pages at request time (D87). A GET or HEAD for `/<base>-<description>-<id>` reads the id's shard from the static
// assets, renders the page and returns it for the edge to cache. Unknown id or missing shard: 404, `no-store`, so a miss is
// never cached (the R4 incident). A description that is not the canonical one: 301 to the canonical URL, query kept.
// Everything else returns null and is the app's to answer.
import { bucketOf, shardPath } from './bucket'
import { canonicalPath, renderSite, type RenderOptions } from './render'

export interface Assets { fetch(input: Request | string | URL, init?: RequestInit): Promise<Response> }

export interface SiteConfig { base: string; assets: string; host: string }

// Browsers revalidate after five minutes (a 304 from the ETag costs no render); the edge keeps a page a day, so a new
// edition reaches every page within a day of its deploy without a purge. docs/SPEC-APP.md section 3a.
export const PAGE_CACHE = 'public, max-age=300, s-maxage=86400'
export const REDIRECT_CACHE = 'public, max-age=86400'
export const MISS_CACHE = 'no-store'

const TAIL = /(?:^|-)([a-z2-7]{10})$/i

/** The site id a path names, or null when the path is not a site URL. */
export function siteIdOf(pathname: string, base: string): { slug: string; id: string } | null {
  const prefix = `/${base}-`
  if (!pathname.startsWith(prefix)) return null
  let slug: string
  try {
    slug = decodeURIComponent(pathname.slice(prefix.length))
  } catch {
    return null
  }
  // reserved: the VIP routes (docs/SPEC-APP.md section 2) are never site pages
  if (slug.includes('/') || /^vip(-|$)/i.test(slug)) return null
  const m = TAIL.exec(slug)
  return m ? { slug, id: m[1].toLowerCase() } : null
}

// Parsed shards kept for the life of the isolate: neighbouring pages and crawls reuse them instead of parsing again.
// Small and bounded: a shard is about 135 sites. A new deploy is a new isolate, so an edition never mixes with another.
const SHARDS = new Map<string, Record<string, unknown> | null>()
const SHARDS_KEPT = 8

async function shard(assets: Assets, origin: string, path: string): Promise<Record<string, unknown> | null> {
  if (SHARDS.has(path)) {
    const hit = SHARDS.get(path)!
    SHARDS.delete(path)
    SHARDS.set(path, hit)
    return hit
  }
  let data: Record<string, unknown> | null = null
  const res = await assets.fetch(new Request(origin + path))
  if (res.ok) {
    try {
      const parsed: unknown = await res.json()
      data = parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed) ? (parsed as Record<string, unknown>) : null
    } catch {
      data = null
    }
  } else {
    await res.body?.cancel()
  }
  if (res.ok || res.status === 404) {
    SHARDS.set(path, data)
    if (SHARDS.size > SHARDS_KEPT) SHARDS.delete(SHARDS.keys().next().value!)
  }
  return data
}

/** For tests: forget the parsed shards. */
export function clearShards(): void {
  SHARDS.clear()
}

function etagPart(value: unknown): string {
  return String(typeof value === 'string' || typeof value === 'number' ? value : '').replace(/[^A-Za-z0-9._-]/g, '_')
}

function notFound(head: boolean): Response {
  const body = head ? null : 'Not found\n'
  return new Response(body, { status: 404, headers: { 'Cache-Control': MISS_CACHE, 'Content-Type': 'text/plain; charset=utf-8' } })
}

export async function handleSite(request: Request, assets: Assets, cfg: SiteConfig): Promise<Response | null> {
  if (request.method !== 'GET' && request.method !== 'HEAD') return null
  const url = new URL(request.url)
  const hit = siteIdOf(url.pathname, cfg.base)
  if (!hit) return null
  const head = request.method === 'HEAD'
  const bucket = bucketOf(hit.id)
  if (!bucket) return notFound(head)
  const data = await shard(assets, url.origin, shardPath(cfg.assets, bucket))
  const payload = data && Object.hasOwn(data, hit.id) ? data[hit.id] : undefined
  if (payload === undefined || payload === null || typeof payload !== 'object') return notFound(head)

  const p = payload as Record<string, unknown>
  const slug = typeof p.slug === 'string' ? p.slug : ''
  const canonical = canonicalPath(cfg.base, slug, hit.id)
  if (hit.slug !== canonical.slice(cfg.base.length + 2)) {
    return new Response(null, { status: 301, headers: { Location: `${canonical}${url.search}`, 'Cache-Control': REDIRECT_CACHE } })
  }

  const noindex = url.hostname !== cfg.host
  const etag = `"${etagPart(p.edition)}-${hit.id}${noindex ? '-n' : ''}"`
  const headers: Record<string, string> = {
    'Content-Type': 'text/html; charset=utf-8',
    'Cache-Control': PAGE_CACHE,
    ETag: etag,
  }
  if (noindex) headers['X-Robots-Tag'] = 'noindex'
  const match = request.headers.get('If-None-Match')
  if (match && match.split(',').some((t) => t.trim().replace(/^W\//, '') === etag)) {
    return new Response(null, { status: 304, headers })
  }
  const opts: RenderOptions = { ...cfg, noindex }
  const html = renderSite(payload, opts)
  const bytes = new TextEncoder().encode(html)
  headers['Content-Length'] = String(bytes.byteLength)
  return new Response(head ? null : bytes, { status: 200, headers })
}
