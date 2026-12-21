// The Worker's entry: the TanStack Start handler behind the Workers Cache API. Built files under /dossier/minetl/_app
// are static assets and never reach it. A page is rendered once per build and URL and served from the edge cache
// for as long as its Cache-Control allows (src/start.ts); the build commit is in the key, so a deploy starts fresh.
import { waitUntil } from 'cloudflare:workers'
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'

const cacheKey = (request: Request) => {
  const url = new URL(request.url)
  url.searchParams.set('__build', __BUILD_COMMIT__)
  return new Request(url.toString(), { method: 'GET' })
}

export default createServerEntry({
  fetch: async (request, opts) => {
    if (request.method !== 'GET') return handler.fetch(request, opts)
    const key = cacheKey(request)
    const hit = await caches.default.match(key)
    if (hit) return hit
    const response = await handler.fetch(request, opts)
    if (response.status === 200 && /s-maxage=\d+/.test(response.headers.get('cache-control') ?? '')) waitUntil(caches.default.put(key, response.clone()))
    return response
  },
})
