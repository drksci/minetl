// Response headers for every page: short shared caching for good pages, none for misses, and the usual hardening.
import { createMiddleware, createStart } from '@tanstack/react-start'

const headers = createMiddleware({ type: 'request' }).server(async ({ next }) => {
  const result = await next()
  const h = result.response.headers
  if (result.response.status >= 400) h.set('cache-control', 'no-store')
  else if (!h.has('cache-control') && (h.get('content-type') ?? '').includes('text/html')) h.set('cache-control', 'public, max-age=60, s-maxage=300, stale-while-revalidate=600')
  h.set('x-content-type-options', 'nosniff')
  h.set('referrer-policy', 'strict-origin-when-cross-origin')
  return result
})

export const startInstance = createStart(() => ({ requestMiddleware: [headers] }))
