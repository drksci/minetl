// Server functions over the JSON precomputed at build (src/data/). The JSON stays in the Worker bundle;
// the browser receives only what a page asks for, through TanStack Start's own server-function transport.
import { createServerFn } from '@tanstack/react-start'
import catalogJson from '@/data/catalog.json'
import ontologyJson from '@/data/ontology.json'
import { PAGES } from './pages.server'
import type { Catalog, Ontology, Page, SourceDoc, TableDoc, Vocabulary } from './types'

const catalog = catalogJson as unknown as Catalog
const ontology = ontologyJson as unknown as Ontology

const vocabularies = import.meta.glob<Vocabulary>('../data/vocabularies/*.json', { import: 'default' })
const tables = import.meta.glob<TableDoc>('../data/tables/*.json', { import: 'default' })
const sources = import.meta.glob<SourceDoc>('../data/sources/*.json', { import: 'default' })

async function pick<T>(files: Record<string, () => Promise<T>>, dir: string, key: string): Promise<T | null> {
  const f = files[`../data/${dir}/${key}.json`]
  return f ? await f() : null
}

export const getCatalog = createServerFn({ method: 'GET' }).handler(async () => catalog)

export const getOntology = createServerFn({ method: 'GET' }).handler(async () => ontology)

/** The page at /dossier/minetl/<slug>, or null when no page has that slug. */
export const getPage = createServerFn({ method: 'GET' })
  .validator((slug: string) => slug)
  .handler(async ({ data }): Promise<Page | null> => {
    const ref = PAGES.get(data)
    if (!ref) return null
    switch (ref.kind) {
      case 'source': {
        const doc = await pick(sources, 'sources', ref.key)
        return doc && { kind: 'source', doc }
      }
      case 'table': {
        const doc = await pick(tables, 'tables', ref.key.replaceAll('/', '~'))
        return doc && { kind: 'table', doc }
      }
      case 'vocabulary': {
        const doc = await pick(vocabularies, 'vocabularies', ref.key)
        return doc && { kind: 'vocabulary', doc }
      }
      case 'term': {
        const v = await pick(vocabularies, 'vocabularies', ref.key)
        const term = v?.terms.find((t) => t.code === ref.code)
        return v && term ? { kind: 'term', doc: { term, vocabulary: { urn_id: v.urn_id, label: v.label, description: v.description, used_by: v.used_by, terms: v.terms.length } } } : null
      }
      case 'dataset': {
        const d = catalog.datasets.find((x) => x.repo === ref.key)
        return d ? { kind: 'dataset', doc: { ...d, tables: catalog.tables.filter((t) => `urn:minetl:dataset:${t.dataset}` === d.urn) } } : null
      }
    }
  })

/** The sources being built, as the index shows them: a card with a map each. */
export const getFeatured = createServerFn({ method: 'GET' }).handler(async () => {
  const active = catalog.sources.filter((s) => s.status === 'live' || s.status === 'in_progress')
  const docs = await Promise.all(active.map((s) => pick(sources, 'sources', s.id)))
  return active.map((s, i) => {
    const d = docs[i]
    return { id: s.id, urn: s.urn, name: s.name, publisher: s.publisher, where: [s.admin1_name, s.country_name].filter(Boolean).join(', '), status: s.status,
      sites: d?.harmonised?.sites ?? d?.rows.raw ?? null, mapped: d?.mapping.rows.length ?? 0, map: d?.map ?? null }
  })
})

/** What the index needs of the ontology, without the attribute detail. */
export const getOntologySummary = createServerFn({ method: 'GET' }).handler(async () => ({
  entities: ontology.entities.map((e) => ({ id: e.id, label: e.label, attributes: e.attributes.length })),
  relations: ontology.relations.length,
  vocabularies: ontology.vocabularies.map((v) => ({ id: v.id, urn_id: v.urn_id, label: v.label, terms: v.terms })),
  provenance: ontology.provenance,
}))
