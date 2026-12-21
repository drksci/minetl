// Slug -> thing, for routing. Built once per isolate from the bundled catalogue with the one slug function
// (src/lib/ids.ts); nothing stores a slug.
import catalogJson from '@/data/catalog.json'
import { BASE, IdError, parseUrn, slug, slugIndex } from './ids'
import { termAnchor } from './links'
import type { Catalog, Vocabulary } from './types'

export interface Thing {
  kind: 'source' | 'table' | 'vocabulary' | 'term' | 'dataset'
  urn: string
  /** Where its data is: source machine id, table URN id, vocabulary URN id, dataset repo. */
  key: string
  /** A term's code, as the vocabulary gives it. */
  code?: string
}

const catalog = catalogJson as unknown as Catalog
const vocabularies = Object.values(import.meta.glob<Vocabulary>('../data/vocabularies/*.json', { import: 'default', eager: true }))

const things: Thing[] = [
  ...catalog.sources.map((s): Thing => ({ kind: 'source', urn: s.urn, key: s.id })),
  ...catalog.datasets.map((d): Thing => ({ kind: 'dataset', urn: d.urn, key: d.repo })),
  ...vocabularies.flatMap((v): Thing[] => [
    { kind: 'vocabulary', urn: `urn:minetl:vocabulary:${v.urn_id}`, key: v.urn_id },
    ...v.terms.map((t): Thing => ({ kind: 'term', urn: `urn:minetl:term:${v.urn_id}/${termAnchor(t.code)}`, key: v.urn_id, code: t.code })),
  ]),
  ...catalog.tables.map((t): Thing => ({ kind: 'table', urn: t.urn, key: t.id })),
]

export const PAGES = slugIndex(things)

/** The page a URN resolves to (`/urn/<urn>`), or null when no page shows it. An edition pin is dropped: pages show the current edition. */
export function resolveUrn(raw: string): string | null {
  try {
    const { kind, path } = parseUrn(decodeURIComponent(raw))
    const s = slug(`urn:minetl:${kind}:${path}`)
    return s && PAGES.has(s) ? `${BASE}/${s}` : null
  } catch (e) {
    if (e instanceof IdError || e instanceof URIError) return null
    throw e
  }
}
