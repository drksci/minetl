// The sitemap: the index, the ontology and every slug page, the bundled ones and those the live edition adds.
import { createFileRoute } from '@tanstack/react-router'
import { BASE } from '@/lib/ids'
import { live } from '@/lib/data.server'
import { liveUrns } from '@/lib/edition'
import { PAGES } from '@/lib/pages.server'

const ORIGIN = 'https://drksci.com'

export const Route = createFileRoute('/dossier/minetl/sitemap.xml')({
  server: {
    handlers: {
      GET: async () => {
        const slugs = new Set([...PAGES.keys(), ...liveUrns(await live()).keys()])
        const urls = [BASE, `${BASE}/ontology`, ...[...slugs].map((slug) => `${BASE}/${slug}`)]
        const body = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `<url><loc>${ORIGIN}${u}</loc></url>`).join('\n')}\n</urlset>\n`
        return new Response(body, { headers: { 'content-type': 'application/xml; charset=utf-8', 'cache-control': 'public, max-age=3600, s-maxage=3600' } })
      },
    },
  },
})
