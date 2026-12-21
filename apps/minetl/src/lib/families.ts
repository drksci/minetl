// The ontology's entities in four families, one colour each: drksci's pens blue, amber, teal and pink.
// Validated as a categorical palette with the dataviz skill's validator (light, white and sunken surfaces,
// all pairs): CVD ΔE >= 9.4, normal-vision ΔE >= 21.3, contrast >= 3:1. Names are always shown beside the colour.
export interface Family {
  id: string
  label: string
  entities: string[]
  color: string
}

export const FAMILIES: Family[] = [
  { id: 'sites', label: 'Sites and features', entities: ['site', 'working'], color: 'var(--chart-1)' },
  { id: 'events', label: 'Activities and measures', entities: ['activity', 'measure'], color: 'var(--chart-2)' },
  { id: 'rights', label: 'Parties and tenements', entities: ['party', 'tenure'], color: 'var(--chart-3)' },
  { id: 'evidence', label: 'Documents and places', entities: ['document', 'place'], color: 'var(--chart-4)' },
]

const OTHER: Family = { id: 'other', label: 'Other', entities: [], color: 'var(--muted-foreground)' }

export const familyOf = (entity: string): Family => FAMILIES.find((f) => f.entities.includes(entity)) ?? OTHER
