// The Worker's entry. Pages are static (docs/SPEC-APP.md section 3a, D80): the landing page, the index first pages and the
// published site pages are Worker static assets and never reach this file. A request reaches it only when no file matches,
// and then it does one thing: a site URL whose description is not the canonical one (an old name, a wrong or missing
// description, an upper-case id) gets a 301 to the canonical URL, resolved from a generated id lookup. No page is rendered.
import handler, { createServerEntry } from '@tanstack/react-start/server-entry'
import canonical from '../public/dossier-ama-assets/data/pages/canonical.json'
import summary from '../public/dossier-ama-assets/data/pages/summary.json'

const PREFIX = `/${summary.base}-`
const ID = /([a-z2-7]{10})$/i
const lookup = canonical as Record<string, string>

export default createServerEntry({
  fetch(request, opts) {
    const url = new URL(request.url)
    if ((request.method === 'GET' || request.method === 'HEAD') && url.pathname.startsWith(PREFIX) && !url.pathname.slice(1).includes('/')) {
      const slug = decodeURIComponent(url.pathname.slice(PREFIX.length))
      const id = ID.exec(slug)?.[1].toLowerCase()
      const description = id === undefined ? undefined : lookup[id]
      if (id !== undefined && description !== undefined) {
        const to = description ? `${description}-${id}` : id
        if (to !== slug) {
          return Promise.resolve(new Response(null, { status: 301, headers: { Location: `${PREFIX}${to}${url.search}`, 'Cache-Control': 'public, max-age=86400' } }))
        }
      }
    }
    return handler.fetch(request, opts)
  },
})
