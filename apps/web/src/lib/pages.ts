// The shapes of the JSON that `python -m ama.pages` writes (src/ama/sitepages.py), and the few
// string joins that turn a slug into a path. The app renders these; it computes no data.
import summary from '../../public/dossier-ama-assets/data/pages/summary.json'
import slugs from '../../public/dossier-ama-assets/data/pages/slugs.json'

export const BASE = summary.base
export const HOST = summary.host
export const ASSETS = `${BASE}-assets`
export const indexSlugs: ReadonlySet<string> = new Set(slugs.all)

export const path = (slug?: string | null) => (slug ? `/${BASE}-${slug}` : `/${BASE}`)
export const canonical = (slug?: string | null) => `https://${HOST}${path(slug)}`

export type Crumb = { name: string; path: string | null }

export type IndexPage = {
  kind: 'region' | 'commodity' | 'region-commodity'
  slug: string; total: number; shown: number
  h1: string; title: string; description: string; crumbs: Crumb[]; explore: string
  rows: [string, string, string, string][]
  status?: { label: string; n: number }[]; disused?: { label: string; n: number }; depth?: { label: string; n: number }[]
  children?: { label: string; n: number; slug: string }[]; children_title?: string
}

export type Loaded = { page: IndexPage; noindex: boolean }

const abs = (p: string) => `https://${HOST}${p}`

export function breadcrumbLd(crumbs: Crumb[], here: string) {
  return {
    '@type': 'BreadcrumbList',
    itemListElement: crumbs.map((c, i) => ({ '@type': 'ListItem', position: i + 1, name: c.name, item: c.path ? abs(c.path) : here })),
  }
}

export function indexLd(p: IndexPage, here: string) {
  return {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'ItemList', name: p.h1, numberOfItems: p.total, url: here,
        itemListElement: p.rows.map((r, i) => ({ '@type': 'ListItem', position: i + 1, url: abs(r[0]), name: r[1] || 'Unnamed site' })),
      },
      breadcrumbLd(p.crumbs, here),
    ],
  }
}
