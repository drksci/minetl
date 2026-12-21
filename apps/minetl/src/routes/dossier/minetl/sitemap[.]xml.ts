// The sitemap: the index, the ontology and every slug page.
import { createFileRoute } from '@tanstack/react-router'
import { BASE } from '@/lib/ids'
import { PAGES } from '@/lib/pages.server'

const ORIGIN = 'https://drksci.com'

export const Route = createFileRoute('/dossier/minetl/sitemap.xml')({
  server: {
    handlers: {
      GET: () => {
        const urls = [BASE, `${BASE}/ontology`, ...[...PAGES.keys()].map((slug) => `${BASE}/${slug}`)]
        const body = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `<url><loc>${ORIGIN}${u}</loc></url>`).join('\n')}\n</urlset>\n`
        return new Response(body, { headers: { 'content-type': 'application/xml; charset=utf-8', 'cache-control': 'public, max-age=3600, s-maxage=3600' } })
      },
    },
  },
})
