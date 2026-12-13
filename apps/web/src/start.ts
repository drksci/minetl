// A miss is never cached: a 404 (an unknown slug, or an asset a deploy has not yet published) carries
// no-store, so the edge cannot hold on to it (the R4 incident, docs/handoffs/2026-12-13-lead-3.md).
import { createMiddleware, createStart } from '@tanstack/react-start'

const noStoreMisses = createMiddleware({ type: 'request' }).server(async ({ next }) => {
  const result = await next()
  if (result.response.status >= 400) result.response.headers.set('Cache-Control', 'no-store')
  return result
})

export const startInstance = createStart(() => ({ requestMiddleware: [noStoreMisses] }))
