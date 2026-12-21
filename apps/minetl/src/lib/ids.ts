// Identifiers and page slugs. URNs follow docs/minetl/IDENTIFIERS.md (D158) and stay the canonical names of things;
// pages live at one flat slug each (owner, 2026-12-22), derived here and nowhere else.
//   URN   urn:minetl:<kind>:<id>[@<edition>]   e.g. urn:minetl:source:au/qld/minocc
//   page  /dossier/minetl/<slug>                e.g. /dossier/minetl/australia-qld-minocc
// <id> is lower-case segments of [a-z0-9-] joined by "/". Hyphens, never underscores. Editions are <date>.<n>.
import COUNTRIES from '../data/countries.json' with { type: 'json' }

export const BASE = '/dossier/minetl'

export const KINDS = ['dataset', 'source', 'table', 'edition', 'facet', 'vocabulary', 'term', 'run', 'job', 'site', 'original', 'report', 'check'] as const
export type Kind = (typeof KINDS)[number]

const SEGMENT = /^[a-z0-9]+(?:-[a-z0-9]+)*$/
const EDITION = /^\d{4}-\d{2}-\d{2}\.[1-9]\d*$/
const MACHINE_SOURCE = /^([a-z]{2})_([a-z0-9]+)_([a-z0-9_]+)$/

export class IdError extends Error {}

/** A parsed name: `path` is the <id>; `edition` is the optional @<edition> pin. */
export interface Ref { kind: Kind; path: string; edition?: string }

const isKind = (s: string): s is Kind => (KINDS as readonly string[]).includes(s)

export function isEdition(s: string): boolean { return EDITION.test(s) }

function assertPath(kind: Kind, path: string): string {
  // An edition's id is its date.number; every other id is hyphenated segments.
  const ok = kind === 'edition' ? isEdition(path) : path.split('/').every((seg) => SEGMENT.test(seg))
  if (!ok) throw new IdError(`bad ${kind} id: ${JSON.stringify(path)}`)
  return path
}

function assertEdition(edition: string | undefined): string | undefined {
  if (edition !== undefined && !isEdition(edition)) throw new IdError(`bad edition: ${JSON.stringify(edition)}`)
  return edition
}

/** au_qld_minocc_db -> au/qld/minocc-db: the first two "_" become "/", any later "_" becomes "-". Total on valid machine ids. */
export function sourcePath(machineId: string): string {
  const m = MACHINE_SOURCE.exec(machineId)
  if (!m) throw new IdError(`source id is not <country>_<region>_<dataset>: ${JSON.stringify(machineId)}`)
  return assertPath('source', `${m[1]}/${m[2]}/${(m[3] as string).replaceAll('_', '-')}`)
}

export function makeUrn(ref: Ref): string {
  const pin = assertEdition(ref.edition)
  return `urn:minetl:${ref.kind}:${assertPath(ref.kind, ref.path)}${pin ? `@${pin}` : ''}`
}
export const sourceUrn = (machineId: string): string => makeUrn({ kind: 'source', path: sourcePath(machineId) })

export function parseUrn(urn: string): Ref {
  const m = /^urn:minetl:([a-z]+):([^@]+)(?:@(.+))?$/.exec(urn)
  if (!m || !m[1] || !m[2] || !isKind(m[1])) throw new IdError(`not a minetl URN: ${JSON.stringify(urn)}`)
  const edition = assertEdition(m[3])
  return { kind: m[1], path: assertPath(m[1], m[2]), ...(edition ? { edition } : {}) }
}

/** Where the Job writes the precomputed JSON card of a thing, in the dataset repo (D157). Unversioned: read at the current commit. */
export function cardPath(urn: string): string {
  const { kind, path } = parseUrn(urn)
  return `cards/${makeUrn({ kind, path })}.json`
}

// ---- Page slugs (IDENTIFIERS.md section 3, D164). One function mints every slug from a URN; nothing stores one.
// src/minetl/core/ids.py `slug` is the same function; both are tested against tests/fixtures/slugs.json.

/** Lower case, [a-z0-9-]: "/", "_", "." and anything else become single hyphens. */
export function slugify(s: string): string {
  return s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
}

/** A country's English short name (catalog/countries.yaml, through src/data/countries.json): AU -> Australia. */
export function countryName(code: string): string {
  const name = (COUNTRIES as Record<string, string>)[code.toUpperCase()]
  if (!name) throw new IdError(`no English name for country ${JSON.stringify(code)} (catalog/countries.yaml)`)
  return name
}

/** The word every non-source slug leads with. A source slug never begins with one of these. */
export const SLUG_KIND_WORDS = ['dataset', 'table', 'ontology', 'edition', 'site', 'facet', 'check'] as const
/** Path segments of the product's own pages and services; no slug may equal one. */
export const RESERVED_SLUGS = ['ontology', 'urn', 'data', 'hooks'] as const

/**
 * The page slug of a URN; an edition pin is not part of it.
 *   urn:minetl:source:au/qld/minocc                   -> australia-qld-minocc
 *   urn:minetl:dataset:registry | sources             -> dataset-minetl | dataset-minetl-sources
 *   urn:minetl:table:registry/sites                   -> table-registry-sites
 *   urn:minetl:table:sources/au/qld/minocc/harmonised -> table-australia-qld-minocc-harmonised
 *   urn:minetl:vocabulary:site-status                 -> ontology-site-status
 *   urn:minetl:term:site-status/abandoned             -> ontology-site-status-abandoned
 *   urn:minetl:edition:2026-12-21.1                   -> edition-2026-12-21-1
 *   urn:minetl:site:av7mt7wmsc                        -> site-av7mt7wmsc
 * Originals have no page: null.
 */
export function slug(urn: string): string | null {
  const { kind, path } = parseUrn(urn)
  const source = (p: string) => {
    const [country = '', ...rest] = p.split('/')
    return slugify([countryName(country), ...rest].join('-'))
  }
  switch (kind) {
    case 'source':
      return source(path)
    case 'dataset':
      return path === 'registry' ? 'dataset-minetl' : `dataset-minetl-${slugify(path)}`
    case 'table': {
      const [dataset, ...rest] = path.split('/')
      return dataset === 'sources' && rest.length >= 4
        ? `table-${source(rest.slice(0, 3).join('/'))}-${slugify(rest.slice(3).join('-'))}`
        : `table-${slugify(path)}`
    }
    case 'vocabulary':
    case 'term':
      return `ontology-${slugify(path)}`
    case 'original':
      return null
    case 'run':
    case 'job':
    case 'report':
    case 'edition':
    case 'site':
    case 'facet':
    case 'check':
      return `${kind}-${slugify(path)}`
  }
}

/**
 * The slug of every URN that has a page, checked: a collision, a source slug that begins with a kind word, or a
 * reserved word throws. Used by the Worker to route a slug to its thing, and by the catalogue test.
 */
export function slugIndex<T extends { urn: string }>(things: T[]): Map<string, T> {
  const index = new Map<string, T>()
  for (const t of things) {
    const s = slug(t.urn)
    if (s === null) continue
    const kind = parseUrn(t.urn).kind
    if ((RESERVED_SLUGS as readonly string[]).includes(s)) throw new IdError(`slug is a reserved word: ${s}`)
    if (kind === 'source' && SLUG_KIND_WORDS.some((w) => s === w || s.startsWith(`${w}-`))) throw new IdError(`source slug begins with a kind word: ${s}`)
    const other = index.get(s)
    if (other) throw new IdError(`slug collision: ${s} (${other.urn} and ${t.urn})`)
    index.set(s, t)
  }
  return index
}
