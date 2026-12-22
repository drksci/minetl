// Response headers for every page: a short life in the Worker's cache for good pages (server.ts tells the browser to
// revalidate), none for misses, and the usual hardening.
import { createMiddleware, createStart } from '@tanstack/react-start'

const headers = createMiddleware({ type: 'request' }).server(async ({ next }) => {
  const result = await next()
  const h = result.response.headers
  if (result.response.status >= 400) h.set('cache-control', 'no-store')
  else if (!h.has('cache-control') && (h.get('content-type') ?? '').includes('text/html')) h.set('cache-control', 'public, s-maxage=300')
  h.set('x-content-type-options', 'nosniff')
  h.set('referrer-policy', 'strict-origin-when-cross-origin')
  return result
})

export const startInstance = createStart(() => ({ requestMiddleware: [headers] }))
