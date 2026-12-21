// The slug index: every page's flat slug, unique across kinds (a collision appends the kind), from the catalogue.
import { slugOf } from './ids'
import type { Catalog, VocabularySummary } from './types'

export type PageKind = 'source' | 'table' | 'vocabulary' | 'dataset'
export interface PageRef {
  kind: PageKind
  urn: string
  /** The key the page's data is stored under: source machine id, table URN id, vocabulary URN id, dataset repo. */
  key: string
}

export interface SlugIndex {
  bySlug: Map<string, PageRef>
  byUrn: Map<string, string>
}

/** Slugs reserved by fixed routes. */
const RESERVED = new Set(['ontology', 'hooks', 'urn', 'sources', 'tables', 'vocabularies', 'terms', 'datasets', 'sitemap-xml', 'api'])

export function buildSlugIndex(catalog: Pick<Catalog, 'sources' | 'tables' | 'datasets'>, vocabularies: Pick<VocabularySummary, 'urn_id'>[]): SlugIndex {
  const countries = new Map(catalog.sources.map((s) => [s.country.toUpperCase(), s.country_name]))
  const names = { countryName: (code: string) => countries.get(code) }
  const refs: PageRef[] = [
    ...catalog.sources.map((s): PageRef => ({ kind: 'source', urn: s.urn, key: s.id })),
    ...catalog.datasets.map((d): PageRef => ({ kind: 'dataset', urn: d.urn, key: d.repo })),
    ...vocabularies.map((v): PageRef => ({ kind: 'vocabulary', urn: `urn:minetl:vocabulary:${v.urn_id}`, key: v.urn_id })),
    ...catalog.tables.map((t): PageRef => ({ kind: 'table', urn: t.urn, key: t.id })),
  ]
  const bySlug = new Map<string, PageRef>()
  const byUrn = new Map<string, string>()
  for (const ref of refs) {
    let slug = slugOf(ref.urn, names)
    if (bySlug.has(slug) || RESERVED.has(slug)) slug = `${slug}-${ref.kind}`
    if (bySlug.has(slug)) throw new Error(`slug collision that the kind does not resolve: ${slug}`)
    bySlug.set(slug, ref)
    byUrn.set(ref.urn, slug)
  }
  return { bySlug, byUrn }
}
