// A card: the JSON the Job writes for one thing at `cards/<urn>.json` with every edition (ARCHITECTURE.md section 12;
// minetl.cards.model). Read leniently: a field the page does not know is ignored and a missing one is empty, so a new
// kind of thing, table or enrichment in an edition renders with no change here.
export interface CardFact { label: string; value: string }
export interface CardColumn { name: string; type: string; description: string }
export interface CardTable { urn: string; config: string | null; rows: number | null; columns: number | null; files: number | null }
export interface CardLicence { source: string; publisher: string; licence: string; attribution: string; evidence: string }
export interface CardLink { label: string; url: string }
export interface CardChange { edition: string; date: string | null; data_version: string | null; held: boolean; lines: string[]; notes: string | null }

export interface Card {
  urn: string
  kind: string
  title: string
  summary: string | null
  status: string | null
  edition: string | null
  data_version: string | null
  built_at: string | null
  facts: CardFact[]
  columns: CardColumn[]
  tables: CardTable[]
  licences: CardLicence[]
  links: CardLink[]
  changelog: CardChange[]
  lineage: string | null
}

export class CardError extends Error {}

type Obj = Record<string, unknown>
const obj = (v: unknown): Obj => (typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Obj) : {})
const str = (v: unknown, d = ''): string => (typeof v === 'string' ? v : typeof v === 'number' || typeof v === 'boolean' ? String(v) : d)
const strOrNull = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const arr = (v: unknown): Obj[] => (Array.isArray(v) ? v.map(obj) : [])

export function parseCard(input: unknown, urn: string): Card {
  const o = obj(input)
  if (o.urn !== urn) throw new CardError(`card is not for ${urn}`)
  return {
    urn,
    kind: str(o.kind, urn.split(':')[2] ?? 'thing'),
    title: str(o.title, urn),
    summary: strOrNull(o.summary),
    status: strOrNull(o.status),
    edition: strOrNull(o.edition),
    data_version: strOrNull(o.data_version),
    built_at: strOrNull(o.built_at),
    facts: arr(o.facts).map((f) => ({ label: str(f.label), value: str(f.value) })).filter((f) => f.label),
    columns: arr(o.columns).map((c) => ({ name: str(c.name), type: str(c.type), description: str(c.description) })).filter((c) => c.name),
    tables: arr(o.tables).map((t) => ({ urn: str(t.urn), config: strOrNull(t.config), rows: num(t.rows), columns: num(t.columns), files: num(t.files) })).filter((t) => t.urn),
    licences: arr(o.licences).map((l) => ({ source: str(l.source), publisher: str(l.publisher), licence: str(l.licence), attribution: str(l.attribution), evidence: str(l.evidence) })),
    links: arr(o.links).map((l) => ({ label: str(l.label), url: str(l.url) })).filter((l) => /^https:\/\//.test(l.url)),
    changelog: arr(o.changelog).map((c) => ({
      edition: str(c.edition), date: strOrNull(c.date), data_version: strOrNull(c.data_version), held: c.held === true,
      lines: Array.isArray(c.lines) ? c.lines.map((x) => str(x)) : [], notes: strOrNull(c.notes),
    })),
    lineage: strOrNull(o.lineage),
  }
}
