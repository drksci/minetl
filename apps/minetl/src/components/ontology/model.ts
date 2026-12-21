// The ontology read as an entity-relationship model, for the diagram and its tree.
//
// The model (catalog/model, src/data/ontology.json) names relations between entities but not foreign-key columns,
// so keys are derived, and every derived one is marked `implied`:
// - Primary key: the entity's `<id_kind>_uid` attribute of role `key` (site_uid, feature_uid). An entity without
//   one gets an implied key named for its id kind (`activity_id`), since the model gives every entity an id kind.
// - Other attributes of role `key` (source_id, native_id, ...) are natural keys, shown as KEY.
// - Foreign key: each relation from -> to between two entities. If an attribute names the relation
//   (`working.site_link` for site_working), that attribute is the foreign key; otherwise the child (`to`) gets an
//   implied one named after the parent's primary key (`activity.site_uid`).
// - A relation of an entity to itself (site_site: same_as, part_of, ...) is a self-reference row, drawn without an edge.
// - Cardinality is not in the model either: a relation that carries a role vocabulary or a period links many to many
//   (a party holds many tenements over time, a tenement has many holders); any other is one parent to many children.
import type { Attribute, Entity, Ontology, Relation, VocabularySummary } from '@/lib/types'

export interface Field {
  /** Unique within the entity: an attribute id, or an implied key's name. */
  id: string
  type: string
  attribute: Attribute | null
  pk?: boolean
  key?: boolean
  /** The entity this field references, and through which relation. */
  fk?: { entity: string; relation: Relation; self?: boolean }
  implied?: boolean
  vocabulary?: VocabularySummary
}

export interface EntityModel {
  entity: Entity
  pk: Field
  /** Keys and references, always shown: the rows edges attach to. */
  pinned: Field[]
  /** Every other field, required first. */
  fields: Field[]
}

export interface Link {
  relation: Relation
  /** Left (parent) and right (child) ends: entity and field. */
  from: { entity: string; field: string }
  to: { entity: string; field: string }
  cardinality: '1 : n' | 'n : n'
}

export interface ErModel {
  entities: Map<string, EntityModel>
  links: Link[]
}

const typeOf = (a: Attribute) => `${a.vocabulary ? 'term' : a.type ?? 'value'}${a.cardinality === 'many' ? '[]' : ''}`

function field(a: Attribute, o: Ontology): Field {
  const vocabulary = a.vocabulary ? o.vocabularies.find((v) => v.id === a.vocabulary) : undefined
  return { id: a.id, type: typeOf(a), attribute: a, ...(vocabulary ? { vocabulary } : {}) }
}

function primaryKey(e: Entity): Field {
  const kind = e.id_kind ?? e.id
  const a = e.attributes.find((x) => x.role === 'key' && x.id === `${kind}_uid`) ?? e.attributes.find((x) => x.role === 'key' && x.id.endsWith('_uid'))
  return a ? { id: a.id, type: 'key', attribute: a, pk: true } : { id: `${kind}_id`, type: 'key', attribute: null, pk: true, implied: true }
}

export function erModel(o: Ontology): ErModel {
  const entities = new Map<string, EntityModel>()
  for (const e of o.entities) {
    const pk = primaryKey(e)
    const keys = e.attributes.filter((a) => a.role === 'key' && a.id !== pk.id).map((a): Field => ({ ...field(a, o), key: true }))
    entities.set(e.id, { entity: e, pk, pinned: [pk, ...keys], fields: [] })
  }
  const links: Link[] = []
  for (const r of o.relations) {
    const parent = entities.get(r.from)
    const child = entities.get(r.to)
    if (!parent || !child) continue
    if (r.from === r.to) {
      parent.pinned.push({ id: r.id, type: `→ ${parent.entity.label}`, attribute: null, fk: { entity: r.to, relation: r, self: true } })
      continue
    }
    const cardinality = r.roles_vocabulary || r.period ? 'n : n' : '1 : n'
    const onChild = child.entity.attributes.find((a) => a.relation === r.id)
    const onParent = parent.entity.attributes.find((a) => a.relation === r.id)
    if (onParent && !onChild) {
      parent.pinned.push({ ...field(onParent, o), type: `→ ${child.entity.label}`, fk: { entity: r.to, relation: r } })
      links.push({ relation: r, from: { entity: r.from, field: onParent.id }, to: { entity: r.to, field: child.pk.id }, cardinality })
      continue
    }
    const fk: Field = onChild
      ? { ...field(onChild, o), type: `→ ${parent.entity.label}`, fk: { entity: r.from, relation: r } }
      : { id: parent.pk.id, type: `→ ${parent.entity.label}`, attribute: null, fk: { entity: r.from, relation: r }, implied: true }
    if (!child.pinned.some((f) => f.id === fk.id)) child.pinned.push(fk)
    links.push({ relation: r, from: { entity: r.from, field: parent.pk.id }, to: { entity: r.to, field: fk.id }, cardinality })
  }
  for (const m of entities.values()) {
    const taken = new Set(m.pinned.map((f) => f.id))
    m.fields = m.entity.attributes
      .filter((a) => !taken.has(a.id))
      .map((a) => field(a, o))
      .sort((a, b) => Number(b.attribute?.required) - Number(a.attribute?.required))
  }
  return { entities, links }
}

/** Fields shown in a collapsed node: the most telling few, required first. */
export const COLLAPSED_FIELDS = 5

export function visibleFields(m: EntityModel, expanded: boolean): Field[] {
  return expanded ? m.fields : m.fields.slice(0, COLLAPSED_FIELDS)
}

export const ROW_H = 30
export const NODE_W = 300
const HEADER_H = 44
const MORE_H = 34
const ENUM_H = 64
const MAX_BODY = 420

/** The node's size, estimated for the layout (React Flow measures the real one when it renders). */
export function nodeSize(m: EntityModel, expanded: boolean, openEnums: number): { width: number; height: number } {
  const rows = visibleFields(m, expanded).length
  const body = Math.min(rows * ROW_H + openEnums * ENUM_H, expanded ? MAX_BODY : Infinity)
  return { width: NODE_W, height: HEADER_H + m.pinned.length * ROW_H + body + (m.fields.length > COLLAPSED_FIELDS ? MORE_H : 0) + 8 }
}
