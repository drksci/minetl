// Server functions over the JSON precomputed at build (src/data/). The JSON stays in the Worker bundle;
// the browser receives only what a page asks for, through TanStack Start's own server-function transport.
import { createServerFn } from '@tanstack/react-start'
import catalogJson from '@/data/catalog.json'
import ontologyJson from '@/data/ontology.json'
import type { Catalog, Ontology, SourceDoc, TableDoc, Vocabulary } from './types'

const vocabularies = import.meta.glob<Vocabulary>('../data/vocabularies/*.json', { import: 'default' })
const tables = import.meta.glob<TableDoc>('../data/tables/*.json', { import: 'default' })
const sources = import.meta.glob<SourceDoc>('../data/sources/*.json', { import: 'default' })

const SAFE = /^[a-z0-9~_-]+$/
async function pick<T>(files: Record<string, () => Promise<T>>, dir: string, key: string): Promise<T | null> {
  if (!SAFE.test(key)) return null
  const f = files[`../data/${dir}/${key}.json`]
  return f ? await f() : null
}

export const getCatalog = createServerFn({ method: 'GET' }).handler(async () => catalogJson as unknown as Catalog)

export const getOntology = createServerFn({ method: 'GET' }).handler(async () => ontologyJson as unknown as Ontology)

export const getVocabulary = createServerFn({ method: 'GET' })
  .validator((id: string) => id)
  .handler(({ data }) => pick(vocabularies, 'vocabularies', data))

/** A table by its URN id (`sources/au/qld/minocc/harmonised`). */
export const getTable = createServerFn({ method: 'GET' })
  .validator((id: string) => id)
  .handler(({ data }) => pick(tables, 'tables', data.replaceAll('/', '~')))

/** A source by its machine id (`au_qld_minocc`). */
export const getSource = createServerFn({ method: 'GET' })
  .validator((id: string) => id)
  .handler(({ data }) => pick(sources, 'sources', data))

/** What the index needs of the ontology, without the attribute detail. */
export const getOntologySummary = createServerFn({ method: 'GET' }).handler(async () => {
  const o = ontologyJson as unknown as Ontology
  return {
    entities: o.entities.map((e) => ({ id: e.id, label: e.label, attributes: e.attributes.length })),
    relations: o.relations.length,
    vocabularies: o.vocabularies.map((v) => ({ id: v.id, urn_id: v.urn_id, label: v.label, terms: v.terms })),
    provenance: o.provenance,
  }
})
