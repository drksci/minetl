// The status manifest published at manifest/status.json in the Hugging Face dataset drksci/minetl. PROVISIONAL schema.
import snapshotJson from './generated/snapshot.json'
import { IdError, isEdition, parseUrn, sourceUrn, type Kind } from './ids'

export const STATUSES = ['planned', 'in_progress', 'live', 'failed'] as const
export type Status = (typeof STATUSES)[number]

export interface SourceEntry {
  id: string
  urn: string
  name: string
  /** ISO 3166-1 alpha-2 code and English name of the country whose government publishes the source. */
  country: string
  country_name: string
  /** ISO 3166-2 code and name of the first-level subdivision; null for a national source. */
  admin1: string | null
  admin1_name: string | null
  publisher: string
  kind: string
  licence: string
  status: Status
  edition: string | null
  rows: number | null
  updated: string | null
}

export interface DatasetEntry {
  repo: string
  urn: string
  kind: 'raw' | 'materialised'
  status: Status
  edition: string | null
  updated: string | null
}

export interface Manifest {
  product: 'minetl'
  generated_at: string | null
  sources: SourceEntry[]
  datasets: DatasetEntry[]
}

export class ManifestError extends Error {
  constructor(readonly problems: string[]) {
    super(`invalid manifest: ${problems.slice(0, 5).join('; ')}`)
  }
}

type Obj = Record<string, unknown>
const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)

/** Collects every problem instead of stopping at the first, so one error message names them all. */
class Check {
  constructor(private readonly where: string, private readonly o: Obj, private readonly bad: string[]) {}
  private fail(key: string, want: string) { this.bad.push(`${this.where}.${key}: expected ${want}`) }
  str(key: string): string { const v = this.o[key]; if (typeof v !== 'string' || v === '') this.fail(key, 'non-empty string'); return String(v) }
  strOrNull(key: string): string | null { const v = this.o[key]; if (v === null || v === undefined) return null; if (typeof v !== 'string') this.fail(key, 'string or null'); return String(v) }
  intOrNull(key: string): number | null { const v = this.o[key]; if (v === null || v === undefined) return null; if (!Number.isInteger(v) || (v as number) < 0) this.fail(key, 'integer >= 0 or null'); return v as number }
  /** A URN of the given kind. */
  urn(key: string, kind: Kind): string {
    const v = this.str(key)
    try { if (parseUrn(v).kind !== kind) this.fail(key, `a ${kind} URN`) } catch (e) { if (!(e instanceof IdError)) throw e; this.fail(key, `a ${kind} URN`) }
    return v
  }
  /** An edition id (<date>.<n>) or null. */
  editionOrNull(key: string): string | null {
    const v = this.strOrNull(key)
    if (v !== null && !isEdition(v)) this.fail(key, 'an edition id <date>.<n> or null')
    return v
  }
  /** An ISO 3166-1 alpha-2 country code. */
  country(key: string): string {
    const v = this.str(key)
    if (!/^[A-Z]{2}$/.test(v)) this.fail(key, 'an ISO 3166-1 alpha-2 code')
    return v
  }
  /** An ISO 3166-2 subdivision code of the given country, or null. */
  admin1OrNull(key: string, country: string): string | null {
    const v = this.strOrNull(key)
    if (v !== null && !new RegExp(`^${country}-[A-Z0-9]{1,3}$`).test(v)) this.fail(key, `an ISO 3166-2 code of ${country} or null`)
    return v
  }
  /** A name that is present exactly when its code is. */
  nameFor(key: string, code: string | null): string | null {
    const v = this.strOrNull(key)
    if ((code === null) !== (v === null) || v === '') this.fail(key, code === null ? 'null (no code)' : 'the name of its code')
    return v
  }
  oneOf<T extends string>(key: string, allowed: readonly T[]): T { const v = this.o[key]; if (!allowed.includes(v as T)) this.fail(key, allowed.join('|')); return v as T }
}

function list(value: unknown, where: string, problems: string[]): Obj[] {
  if (!Array.isArray(value)) { problems.push(`${where}: expected array`); return [] }
  return value.map((v, i) => { if (isObj(v)) return v; problems.push(`${where}[${i}]: expected object`); return {} })
}

export function parseManifest(input: unknown): Manifest {
  const problems: string[] = []
  if (!isObj(input)) throw new ManifestError(['root: expected object'])
  if (input.product !== 'minetl') problems.push('product: expected "minetl"')
  const root = new Check('manifest', input, problems)
  const generated_at = root.strOrNull('generated_at')
  const sources = list(input.sources, 'sources', problems).map((o, i): SourceEntry => {
    const c = new Check(`sources[${i}]`, o, problems)
    const id = c.str('id'), urn = c.urn('urn', 'source')
    let expected: string | null = null
    try { expected = sourceUrn(id) } catch (e) { if (!(e instanceof IdError)) throw e }
    if (expected !== urn) problems.push(`sources[${i}].urn: expected the URN of id ${JSON.stringify(id)}`)
    const country = c.country('country'), admin1 = c.admin1OrNull('admin1', country)
    return {
      id, urn, name: c.str('name'), country, country_name: c.str('country_name'), admin1, admin1_name: c.nameFor('admin1_name', admin1),
      publisher: c.str('publisher'), kind: c.str('kind'), licence: c.str('licence'), status: c.oneOf('status', STATUSES),
      edition: c.editionOrNull('edition'), rows: c.intOrNull('rows'), updated: c.strOrNull('updated'),
    }
  })
  const datasets = list(input.datasets, 'datasets', problems).map((o, i): DatasetEntry => {
    const c = new Check(`datasets[${i}]`, o, problems)
    return {
      repo: c.str('repo'), urn: c.urn('urn', 'dataset'), kind: c.oneOf('kind', ['raw', 'materialised'] as const), status: c.oneOf('status', STATUSES),
      edition: c.editionOrNull('edition'), updated: c.strOrNull('updated'),
    }
  })
  if (problems.length) throw new ManifestError(problems)
  return { product: 'minetl', generated_at, sources, datasets }
}

/** The bundled preview data, generated from catalog/sources by scripts/build_snapshot.py. */
export const SNAPSHOT: Manifest = parseManifest(snapshotJson)
