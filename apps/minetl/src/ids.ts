// Identifiers and permalinks. PROVISIONAL: the whole scheme lives in this module so it can change in one place.
//   URN        urn:minetl:<kind>:<hierarchical-id>      e.g. urn:minetl:source:au/qld/minocc
//   permalink  /dossier/minetl/<kinds>/<hierarchical-id>  e.g. /dossier/minetl/sources/au/qld/minocc
export const BASE = '/dossier/minetl'

export const KINDS = ['source', 'dataset'] as const
export type Kind = (typeof KINDS)[number]

/** Path segment for each kind in permalinks. */
const PLURAL: Record<Kind, string> = { source: 'sources', dataset: 'datasets' }

const SEGMENT = /^[a-z0-9][a-z0-9_.-]*$/
const SOURCE_ID = /^([a-z]{2})_([a-z0-9]+)_(.+)$/

export class IdError extends Error {}

const isKind = (s: string): s is Kind => (KINDS as readonly string[]).includes(s)

function assertPath(path: string): string {
  if (!path.split('/').every((seg) => SEGMENT.test(seg))) throw new IdError(`bad identifier path: ${JSON.stringify(path)}`)
  return path
}

/** au_qld_minocc -> au/qld/minocc: split on the first two underscores; the rest keeps its own (au_qld_minocc_db -> au/qld/minocc_db). */
export function sourcePath(sourceId: string): string {
  const m = SOURCE_ID.exec(sourceId)
  if (!m) throw new IdError(`source id is not <country>_<region>_<dataset>: ${JSON.stringify(sourceId)}`)
  return assertPath(m.slice(1).join('/'))
}

export const makeUrn = (kind: Kind, path: string): string => `urn:minetl:${kind}:${assertPath(path)}`
export const sourceUrn = (sourceId: string): string => makeUrn('source', sourcePath(sourceId))

export interface Ref { kind: Kind; path: string }

export function parseUrn(urn: string): Ref {
  const m = /^urn:minetl:([a-z]+):(.+)$/.exec(urn)
  if (!m || !m[1] || !m[2] || !isKind(m[1])) throw new IdError(`not a minetl URN: ${JSON.stringify(urn)}`)
  return { kind: m[1], path: assertPath(m[2]) }
}

export const permalink = (ref: Ref): string => `${BASE}/${PLURAL[ref.kind]}/${ref.path}`
export const permalinkOfUrn = (urn: string): string => permalink(parseUrn(urn))

/** The inverse of permalink(), for a path below BASE (`/sources/au/qld/minocc`); null when it is not an entity path. */
export function refFromPath(rest: string): Ref | null {
  const [, plural, ...tail] = rest.split('/')
  const kind = KINDS.find((k) => PLURAL[k] === plural)
  if (!kind || tail.length === 0) return null
  try {
    return { kind, path: assertPath(tail.join('/')) }
  } catch {
    return null
  }
}
