// Site cards for on-request pages (SPEC-PERMALINKS section 2): the Worker reads one small shard of
// cards from its own static assets, keyed by the id's first two characters. No database, no DuckDB.
import { createServerFn } from '@tanstack/react-start'
import { notFound, redirect } from '@tanstack/react-router'
import { env } from 'cloudflare:workers'

export type Card = { id: string; slug: string; name: string; status: string; region: string | null; year: number | null; commodities: string[]; lon: number; lat: number }

// D71: only the trailing ten characters route; anything else in the path is description.
const ID = /([a-z2-7]{10})$/

export const getSite = createServerFn({ method: 'GET' })
  .validator((slug: string) => {
    if (typeof slug !== 'string' || slug.length > 200) throw notFound()
    return slug
  })
  .handler(async ({ data: slug }) => {
    const m = ID.exec(slug.toLowerCase())
    if (!m) throw notFound()
    const id = m[1]
    const assets = (env as unknown as { ASSETS: { fetch: (u: string) => Promise<Response> } }).ASSETS
    const r = await assets.fetch(`https://assets.local/dossier-ama-assets/data/cards/${id.slice(0, 2)}.json`)
    if (!r.ok) throw notFound()
    const shard = (await r.json()) as Record<string, Card>
    const card = shard[id]
    if (!card) throw notFound()
    if (card.slug !== slug) throw redirect({ href: `/dossier-ama-${card.slug}`, statusCode: 301 })
    return card
  })
