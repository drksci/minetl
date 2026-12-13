// The Worker's entry. Pages are static (docs/SPEC-APP.md section 3a, D80): the landing page and the index first pages
// are Worker static assets and never reach this file. Site pages and later list pages are HTML files in the R2 bucket,
// written by `python -m ama.pages --upload`; for those URLs this is a passthrough: resolve the key from the path,
// `get` the object, return it. No page is rendered here. The edge cache (wrangler.jsonc `cache`) holds the response.
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'
import { env } from 'cloudflare:workers'
import summary from '../public/dossier-ama-assets/data/pages/summary.json'

const PREFIX = `/${summary.base}-`
const PAGE = /^(.+)-page-\d+$/
const ID = /([a-z2-7]{10})$/i
// a stored document begins `<!doctype html><!--u:<canonical slug>-->` (src/ama/pagehtml.py)
const MARK = /^<!doctype html><!--u:([^ >]+)-->/
const CACHE = 'public, max-age=3600, stale-while-revalidate=86400'

function miss(): Response {
  return new Response('Not found', { status: 404, headers: { 'Cache-Control': 'no-store', 'Content-Type': 'text/plain; charset=utf-8' } })
}

async function fromBucket(request: Request, slug: string): Promise<Response> {
  if (!env.PAGES) return miss() // the bucket is not bound: nothing is rendered in its place
  const later = PAGE.test(slug)
  const id = ID.exec(slug)?.[1].toLowerCase()
  if (!later && !id) return miss()
  const object = await env.PAGES.get(later ? `l/${slug}` : `s/${id}`)
  if (!object) return miss()
  const text = await object.text()
  const canonical = MARK.exec(text.slice(0, 600))?.[1]
  // only the id routes: any other description answers 301 to the canonical one
  if (canonical && canonical !== slug) {
    return new Response(null, { status: 301, headers: { Location: `${PREFIX}${canonical}`, 'Cache-Control': CACHE } })
  }
  const headers: Record<string, string> = { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': CACHE }
  if (new URL(request.url).hostname !== summary.host) headers['X-Robots-Tag'] = 'noindex'
  return new Response(request.method === 'HEAD' ? null : text, { headers })
}

export default createServerEntry({
  fetch(request, opts) {
    const url = new URL(request.url)
    if ((request.method === 'GET' || request.method === 'HEAD') && url.pathname.startsWith(PREFIX) && !url.pathname.slice(1).includes('/')) {
      return fromBucket(request, decodeURIComponent(url.pathname.slice(PREFIX.length)))
    }
    return handler.fetch(request, opts)
  },
})
