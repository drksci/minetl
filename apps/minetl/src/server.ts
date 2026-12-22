// The Worker's entry. /dossier/minetl/data/v1/... is the data service (src/data, DELIVERY.md); everything else is the
// TanStack Start handler behind the Cache API. Built files under /dossier/minetl/_app are static assets and never
// reach it. A page is cached per build, URL and data commit (D157): when the pointer moves, the key changes, so a new
// edition shows at once without a deploy and without a purge. The browser keeps a page but asks every time, and an open
// tab asks `_version` which release is current (lib/release.ts).
import { waitUntil } from 'cloudflare:workers'
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'
import { handleData, isDataRequest, scheduled } from './data/service'
import { currentSha } from './lib/data.server'
import { forBrowser } from './lib/release'

export { DataService } from './data/service'

const VERSION_PATH = '/dossier/minetl/_version'

function cacheKey(request: Request, sha: string | null): Request {
  const url = new URL(request.url)
  url.searchParams.set('__build', __BUILD_COMMIT__)
  url.searchParams.set('__data', sha ?? 'none')
  return new Request(url.toString(), { method: 'GET' })
}

const isPage = (r: Response) => r.status === 200 && (r.headers.get('content-type') ?? '').includes('text/html')

const pages = createServerEntry({
  fetch: async (request, opts) => {
    if (request.method !== 'GET') return handler.fetch(request, opts)
    const sha = await currentSha()
    const key = cacheKey(request, sha)
    const hit = await caches.default.match(key)
    if (hit) return isPage(hit) ? forBrowser(request, hit, hit.headers.get('etag')) : hit
    const fresh = await handler.fetch(request, opts)
    const keep = fresh.status === 200 && /s-maxage=\d+/.test(fresh.headers.get('cache-control') ?? '')
    if (!isPage(fresh)) {
      if (keep) waitUntil(caches.default.put(key, fresh.clone()))
      return fresh
    }
    // The ETag is the hash of the document itself: a page rendered while the data was not answering (a notice, a stale
    // mark) is another document from the one rendered after, though build and commit are the same.
    const body = await fresh.arrayBuffer()
    const digest = await crypto.subtle.digest('SHA-1', body)
    const etag = `"${[...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')}"`
    const headers = new Headers(fresh.headers)
    headers.set('etag', etag)
    const page = new Response(body, { status: 200, headers })
    if (keep) waitUntil(caches.default.put(key, page.clone()))
    return forBrowser(request, page, etag)
  },
})

export default {
  fetch: async (request: Request, ...rest: unknown[]) => {
    const url = new URL(request.url)
    if (isDataRequest(url)) return handleData(request)
    if (url.pathname === VERSION_PATH) return Response.json({ build: __BUILD_COMMIT__, data: await currentSha() }, { headers: { 'cache-control': 'no-store' } })
    return (pages.fetch as (r: Request, ...a: unknown[]) => Promise<Response>)(request, ...rest)
  },
  scheduled: () => scheduled(),
}
