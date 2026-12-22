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

const pages = createServerEntry({
  fetch: async (request, opts) => {
    if (request.method !== 'GET') return handler.fetch(request, opts)
    const sha = await currentSha()
    const key = cacheKey(request, sha)
    let response = await caches.default.match(key)
    if (!response) {
      response = await handler.fetch(request, opts)
      if (response.status === 200 && /s-maxage=\d+/.test(response.headers.get('cache-control') ?? '')) waitUntil(caches.default.put(key, response.clone()))
    }
    if (response.status !== 200 || !(response.headers.get('content-type') ?? '').includes('text/html')) return response
    return forBrowser(request, response, sha && `"${__BUILD_COMMIT__}.${sha}"`)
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
