// Site pages at request time (D87). A GET or HEAD for `/<base>-<description>-<id>` reads the id's shard from the static
// assets, renders the page and returns it for the edge to cache. Unknown id or missing shard: 404, `no-store`, so a miss is
// never cached (the R4 incident). A description that is not the canonical one: 301 to the canonical URL, query kept.
// Everything else returns null and is the app's to answer.
import { amaIdOf, bucketOf, indexPath, shardPath } from './bucket'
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

// Parsed JSON kept for the life of the isolate: the shard index, and the last few shards keyed by edition and path, so
// neighbouring pages and crawls reuse them instead of parsing again, and a shard of one edition never serves another.
type Json = Record<string, unknown>
const SHARDS = new Map<string, Json | null>()
const SHARDS_KEPT = 8
let INDEX: { n: number; edition: string } | null = null

async function readJson(assets: Assets, origin: string, path: string): Promise<{ ok: boolean; data: Json | null }> {
  const res = await assets.fetch(new Request(origin + path))
  if (!res.ok) {
    await res.body?.cancel()
    return { ok: res.status === 404, data: null }
  }
  try {
    const parsed: unknown = await res.json()
    return { ok: true, data: parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed) ? (parsed as Json) : null }
  } catch {
    return { ok: true, data: null }
  }
}

/** The shard index {v, n, edition, sites}; null while it is missing or unreadable (then every site URL is a 404). */
async function shardIndex(assets: Assets, origin: string, cfg: SiteConfig): Promise<{ n: number; edition: string } | null> {
  if (INDEX) return INDEX
  const { data } = await readJson(assets, origin, indexPath(cfg.assets))
  const n = data?.n
  if (data?.v !== 1 || typeof n !== 'number' || !Number.isInteger(n) || n < 1) return null
  INDEX = { n, edition: typeof data.edition === 'string' ? data.edition : '' }
  return INDEX
}

async function shard(assets: Assets, origin: string, path: string, edition: string): Promise<Json | null> {
  const key = `${edition}:${path}`
  if (SHARDS.has(key)) {
    const hit = SHARDS.get(key)!
    SHARDS.delete(key)
    SHARDS.set(key, hit)
    return hit
  }
  const { ok, data } = await readJson(assets, origin, path)
  if (ok) {
    SHARDS.set(key, data)
    if (SHARDS.size > SHARDS_KEPT) SHARDS.delete(SHARDS.keys().next().value!)
  }
  return data
}

/** For tests: forget the parsed shards. */
export function clearShards(): void {
  SHARDS.clear()
  INDEX = null
}

function etagPart(value: unknown): string {
  return String(typeof value === 'string' || typeof value === 'number' ? value : '').replace(/[^A-Za-z0-9._-]/g, '_')
}

function notFound(head: boolean): Response {
  const body = head ? null : 'Not found\n'
  return new Response(body, { status: 404, headers: { 'Cache-Control': MISS_CACHE, 'Content-Type': 'text/plain; charset=utf-8' } })
}

/** The payload of a URL id (`h4rx4557ew`), or null when the index, the shard or the id is missing. */
export async function findPayload(assets: Assets, origin: string, cfg: SiteConfig, urlId: string): Promise<Record<string, unknown> | null> {
  const amaId = amaIdOf(urlId)
  const index = amaId ? await shardIndex(assets, origin, cfg) : null
  const bucket = amaId && index ? bucketOf(amaId, index.n) : null
  if (amaId === null || index === null || bucket === null) return null
  const data = await shard(assets, origin, shardPath(cfg.assets, bucket), index.edition)
  const payload = data && Object.hasOwn(data, amaId) ? data[amaId] : undefined
  return payload !== null && typeof payload === 'object' && !Array.isArray(payload) ? (payload as Record<string, unknown>) : null
}

export async function handleSite(request: Request, assets: Assets, cfg: SiteConfig): Promise<Response | null> {
  if (request.method !== 'GET' && request.method !== 'HEAD') return null
  const url = new URL(request.url)
  const hit = siteIdOf(url.pathname, cfg.base)
  if (!hit) return null
  const head = request.method === 'HEAD'
  const p = await findPayload(assets, url.origin, cfg, hit.id)
  if (!p) return notFound(head)
  const payload = p
  const slug = typeof p.slug === 'string' ? p.slug : ''
  const canonical = canonicalPath(cfg.base, slug, hit.id)
  if (hit.slug !== canonical.slice(cfg.base.length + 2)) {
    return new Response(null, { status: 301, headers: { Location: `${canonical}${url.search}`, 'Cache-Control': REDIRECT_CACHE } })
  }

  // Not for search indexes: any host but the canonical one, and a thin page (payload `noindex`, SPEC-APP 3a).
  const noindex = url.hostname !== cfg.host || (p as { noindex?: unknown }).noindex === true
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
  const opts: RenderOptions = { base: cfg.base, assets: cfg.assets, host: cfg.host, noindex }
  const html = renderSite(payload, opts)
  const bytes = new TextEncoder().encode(html)
  headers['Content-Length'] = String(bytes.byteLength)
  return new Response(head ? null : bytes, { status: 200, headers })
}
