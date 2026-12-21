// Identifiers and page slugs. URNs follow docs/minetl/IDENTIFIERS.md (D158) and stay the canonical names of things;
// pages live at one flat slug each (owner, 2026-12-22), derived here and nowhere else.
//   URN   urn:minetl:<kind>:<id>[@<edition>]   e.g. urn:minetl:source:au/qld/minocc
//   page  /dossier/minetl/<slug>                e.g. /dossier/minetl/australia-qld-minocc
// <id> is lower-case segments of [a-z0-9-] joined by "/". Hyphens, never underscores. Editions are <date>.<n>.
export const BASE = '/dossier/minetl'

export const KINDS = ['dataset', 'source', 'table', 'edition', 'facet', 'vocabulary', 'term', 'run', 'job', 'site', 'original', 'report'] as const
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

// ---- Page slugs

/** Lower case, ASCII, words joined by single hyphens. */
export function slugify(s: string): string {
  return s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
}

/** Names the slug may use instead of codes: a country's English name for its ISO code. */
export interface SlugNames {
  countryName?: (code: string) => string | undefined
}

/**
 * The page slug of a URN, before collisions are resolved (slugIndex appends the kind on a collision):
 *   source      urn:minetl:source:au/qld/minocc-db                  -> australia-qld-minocc-db
 *   vocabulary  urn:minetl:vocabulary:site-status                   -> ontology-site-status
 *   table       urn:minetl:table:sources/au/qld/minocc/harmonised   -> table-australia-qld-minocc-harmonised
 *               urn:minetl:table:registry/sites                     -> table-registry-sites
 *   dataset     urn:minetl:dataset:registry | sources               -> dataset-minetl | dataset-minetl-sources
 *   other kinds                                                     -> <kind>-<id with "/" as "-">
 * An edition pin is not part of the slug.
 */
export function slugOf(urn: string, names: SlugNames = {}): string {
  const ref = parseUrn(urn)
  const parts = ref.path.split('/')
  const country = (code: string) => slugify(names.countryName?.(code.toUpperCase()) ?? code)
  switch (ref.kind) {
    case 'source':
      return slugify([country(parts[0] ?? ''), ...parts.slice(1)].join('-'))
    case 'vocabulary':
      return `ontology-${slugify(ref.path)}`
    case 'table': {
      const [dataset, ...rest] = parts
      if (dataset === 'sources' && rest.length >= 4) {
        const source = slugOf(makeUrn({ kind: 'source', path: rest.slice(0, 3).join('/') }), names)
        return `table-${source}-${slugify(rest.slice(3).join('-'))}`
      }
      return `table-${slugify(ref.path)}`
    }
    case 'dataset':
      return `dataset-${ref.path === 'registry' ? 'minetl' : `minetl-${slugify(ref.path)}`}`
    default:
      return `${ref.kind}-${slugify(ref.path)}`
  }
}

export type PageKind = 'source' | 'table' | 'vocabulary' | 'dataset'
export interface PageRef {
  kind: PageKind
  urn: string
  /** The key the page's data is stored under: source machine id, table URN id, vocabulary URN id, dataset repo. */
  key: string
}

/** Slugs taken by fixed routes. */
const RESERVED = new Set(['ontology', 'urn', 'hooks'])

/**
 * Every page's slug, unique across kinds: a slug already taken (or reserved) gets "-<kind>" appended.
 * Refs are taken in a fixed order (sources, datasets, vocabularies, tables), so a slug once minted stays.
 */
export function slugIndex(refs: PageRef[], names: SlugNames = {}): Map<string, PageRef> {
  const bySlug = new Map<string, PageRef>()
  for (const ref of refs) {
    let slug = slugOf(ref.urn, names)
    if (bySlug.has(slug) || RESERVED.has(slug)) slug = `${slug}-${ref.kind}`
    if (bySlug.has(slug)) throw new IdError(`slug collision the kind does not resolve: ${slug}`)
    bySlug.set(slug, ref)
  }
  return bySlug
}
