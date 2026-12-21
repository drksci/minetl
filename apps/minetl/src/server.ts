// The Worker's entry. /dossier/minetl/data/v1/... is the data service (src/data, DELIVERY.md); everything else is the
// TanStack Start handler behind the Cache API. Built files under /dossier/minetl/_app are static assets and never
// reach it. A page is cached per build, URL and data commit (D157): when the pointer moves, the key changes, so a new
// edition shows at once without a deploy and without a purge.
import { waitUntil } from 'cloudflare:workers'
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'
import { handleData, isDataRequest, scheduled } from './data/service'
import { currentSha } from './lib/data.server'

export { DataService } from './data/service'

async function cacheKey(request: Request): Promise<Request> {
  const url = new URL(request.url)
  url.searchParams.set('__build', __BUILD_COMMIT__)
  url.searchParams.set('__data', (await currentSha()) ?? 'none')
  return new Request(url.toString(), { method: 'GET' })
}

const pages = createServerEntry({
  fetch: async (request, opts) => {
    if (request.method !== 'GET') return handler.fetch(request, opts)
    const key = await cacheKey(request)
    const hit = await caches.default.match(key)
    if (hit) return hit
    const response = await handler.fetch(request, opts)
    if (response.status === 200 && /s-maxage=\d+/.test(response.headers.get('cache-control') ?? '')) waitUntil(caches.default.put(key, response.clone()))
    return response
  },
})

export default {
  fetch: (request: Request, ...rest: unknown[]) => {
    if (isDataRequest(new URL(request.url))) return handleData(request)
    return (pages.fetch as (r: Request, ...a: unknown[]) => Promise<Response>)(request, ...rest)
  },
  scheduled: () => scheduled(),
}
