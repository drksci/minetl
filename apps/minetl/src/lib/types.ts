// Shapes of the JSON that scripts/build_snapshot.py writes to src/data/. Precomputed at build; the Worker only reads them.
import type { Card } from './card'
import type { Status } from './manifest'

/** Any JSON value: what the build writes and a server function may return. */
export type Json = string | number | boolean | null | Json[] | { [key: string]: Json }

export type Role = 'primary' | 'enrichment'

export interface SourceRow {
  id: string
  path: string
  urn: string
  name: string
  publisher: string
  country: string
  country_name: string
  admin1: string | null
  admin1_name: string | null
  role: Role
  protocol: string | null
  url: string | null
  cadence: string | null
  crs: string | null
  native_id: string | null
  licence: string
  licence_url: string | null
  attribution: string | null
  redistribute: boolean | null
  licence_evidence: string | null
  licence_statement: string | null
  status: Status
  priority: number | null
  mapped_fields?: number
  has_sample?: boolean
}

export interface TableRow {
  id: string
  urn: string
  dataset: 'registry' | 'sources'
  layer: 'source' | 'harmonised' | 'registry'
  kind: 'raw' | 'materialised'
  status: Status
  source: string | null
  title: string
  columns: number
  local_rows: number | null
}

export interface DatasetRow {
  repo: string
  urn: string
  kind: 'raw' | 'materialised'
  status: Status
  title: string
  holds: string
}

export interface Catalog {
  sources: SourceRow[]
  tables: TableRow[]
  datasets: DatasetRow[]
  counts: Record<string, number>
}

export interface Attribute {
  id: string
  type: string | null
  storage: string | null
  role: string | null
  required: boolean
  cardinality: 'one' | 'many' | null
  vocabulary: string | null
  vocabulary_note: string | null
  per_term: string | null
  unit: string | null
  facet_edges: number[] | null
  checks: string[]
  rules: string[]
  provenance: string[]
  standard: string | null
  relation: string | null
  note: string | null
}

export interface Entity {
  id: string
  label: string
  id_kind: string | null
  identity: string | null
  standard: string[]
  attributes: Attribute[]
}

export interface Relation {
  id: string
  from: string
  to: string
  roles: string[]
  roles_vocabulary: string | null
  period: boolean
}

export interface VocabularySummary {
  id: string
  urn_id: string
  label: string
  description: string | null
  version: string | number | null
  terms: number
  /** The first few terms, for chips; the vocabulary's page has them all. */
  codes: EnumValue[]
}

export interface Rule {
  id: string
  kind: string
  output: string | string[]
  inputs: string[] | string
  reliability: number | null
  rule: string | null
}

export interface Check {
  id: string
  applies_to: string | null
  rule: string | null
  on_fail: Record<string, Json> | null
}

export interface Ontology {
  entities: Entity[]
  relations: Relation[]
  vocabularies: VocabularySummary[]
  checks: Check[]
  rules: Rule[]
  provenance: Record<string, string>
}

export interface Term {
  code: string
  label: string
  description: string | null
  group: string | null
  extra: Record<string, Json>
}

export interface Vocabulary extends Omit<VocabularySummary, 'terms' | 'codes'> {
  group: { label?: string; description?: string } | null
  terms: Term[]
  used_by: string[]
}

export interface EnumValue {
  code: string
  label: string
}

export interface Column {
  name: string
  type: string | null
  role: string
  attribute?: string
  entity?: string
  label?: string | null
  vocabulary?: string | null
  unit?: string | null
  unknown_value?: string | null
  companions?: boolean
  enum?: EnumValue[] | null
  checks?: string[]
  range?: [number | null, number | null] | null
  provenance?: string[]
  mapped?: boolean
  maps_to?: string[]
}

export interface TableDoc extends TableRow {
  about: string
  column_list: Column[]
}

export interface MappingRow {
  target: string
  /** The attribute's plain name. */
  label: string | null
  from: string | string[] | null
  op: string
  detail: string | null
  confidence: number | null
  pinned: boolean
  range: [number | null, number | null] | null
  map_size: number | null
}

export interface YamlFile {
  file: string
  text: string
  html?: string
}

export interface Crosswalk {
  file: string
  field: string
  object: string | null
  rows: number
  justification: Record<string, number>
  authors: Record<string, number>
  no_term: number
}

export interface SourceDoc {
  overview: SourceRow
  mapping: { files: string[]; version: (string | number | null)[]; rows: MappingRow[]; maps: Record<string, number> }
  yaml: YamlFile[]
  proposed: YamlFile[]
  crosswalks: Crosswalk[]
  rules: Rule[]
  cel: Json[]
  tables: string[]
  rows: { raw: number | null; harmonised: number | null }
  /** A sample of the source's sites, projected at build (scripts/postprocess.ts). */
  map: { width: number; height: number; land: string[]; points: number[][] } | null
  harmonised: Harmonised | null
  sample: {
    fields: { from: string; target: string; label: string }[]
    records: { native_id: string; values: { raw: Json; harmonised: Json }[] }[]
  } | null
}

/** A dataset's page: the dataset and the tables it holds. */
export interface DatasetDoc extends DatasetRow {
  tables: TableRow[]
}

/** What /dossier/minetl/<slug> shows. */
export type Page =
  | { kind: 'source'; doc: SourceDoc }
  | { kind: 'table'; doc: TableDoc }
  | { kind: 'vocabulary'; doc: Vocabulary }
  | { kind: 'term'; doc: TermDoc }
  | { kind: 'dataset'; doc: DatasetDoc }
  /** A thing the live edition publishes a card for and the bundled catalogue has no page for (src/lib/edition.ts). */
  | { kind: 'card'; doc: Card }

/** A term's page: the term, and enough of its vocabulary to place it. */
export interface TermDoc {
  term: Term
  vocabulary: Pick<Vocabulary, 'urn_id' | 'label' | 'description' | 'used_by'> & { terms: number }
}

/** One value minetl stated about a site, traced to the publisher's columns. */
export interface Step {
  from: string[]
  raw: Json[]
  attribute: string
  label: string
  value: string | null
  type: 'text' | 'number' | 'term' | 'position' | 'period' | 'ref'
  vocabulary: string | null
  match: string | null
  origin: 'source' | 'derived'
  confidence: number | null
  rule: string | null
  basis: string | null
}

/** minetl's harmonised output for a source, as the source page shows it (scripts/build_snapshot.py). */
export interface Harmonised {
  /** "job": the harmonise job's files; "service": minetl's harmonise_service run over the extracted file. */
  from: 'job' | 'service'
  sites: number
  rows: number | null
  statements: number
  records: { key: string; name: string | null; steps: Step[]; unused: string[] }[]
  coverage: { attribute: string; label: string; sites: number; derived: number }[]
  rules: { id: string; statements: number; confidence: number; examples: { from: string | null; raw: Json; basis: string | null; attribute: string; value: string | null; confidence: number | null }[] }[]
  unmapped: { field: string; values: number; rows: number; most_common: Record<string, number> }[]
}
