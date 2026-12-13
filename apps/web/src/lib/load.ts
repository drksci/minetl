// Build-time loading: a slug becomes the index page the generator wrote, read through the assets binding.
// Only the first pages exist (docs/SPEC-APP.md section 3a, D80): they are prerendered, so this runs while the
// app is built; a request for any other slug is a 404 that is never cached. No page is rendered per request.
import { createServerFn } from '@tanstack/react-start'
import { getRequestUrl } from '@tanstack/react-start/server'
import { notFound } from '@tanstack/react-router'
import { env } from 'cloudflare:workers'
import { ASSETS, HOST, indexSlugs, type IndexPage, type Loaded } from './pages'

const BUILD_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

export const loadPage = createServerFn({ method: 'GET' })
  .validator((d: { slug: string }) => d)
  .handler(async ({ data }): Promise<Loaded> => {
    if (!indexSlugs.has(data.slug)) throw notFound()
    const url = getRequestUrl()
    const r = await env.ASSETS.fetch(new URL(`/${ASSETS}/pages/${data.slug}.json`, url))
    if (!r.ok) throw notFound()
    // preview and workers.dev hosts are not canonical (SPEC-PERMALINKS section 4); a build is not a host
    return { page: (await r.json()) as IndexPage, noindex: url.hostname !== HOST && !BUILD_HOSTS.has(url.hostname) }
  })
