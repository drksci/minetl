// The ontology as a reference: every entity with every attribute, server-rendered, so it reads without scripts.
// The graph above it (ontology-graph.tsx) is the same data drawn; this is the fallback and the place links land.
import { Link } from '@tanstack/react-router'
import { Badge } from '@/components/ui/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { EnumChips, ProvenanceChips } from '@/components/chips'
import { familyOf } from '@/lib/families'
import { attributeAnchor, vocabularyUrnId } from '@/lib/links'
import type { Attribute, Entity, Ontology } from '@/lib/types'

export function AttributeValues({ a, ontology, max = 5 }: { a: Attribute; ontology: Ontology; max?: number }) {
  const vocab = a.vocabulary ? ontology.vocabularies.find((v) => v.id === a.vocabulary) : undefined
  return (
    <div className="flex flex-col gap-1.5">
      {vocab ? (
        <>
          <Link to="/dossier/minetl/vocabularies/$vocabulary" params={{ vocabulary: vocabularyUrnId(vocab.id) }} className="text-xs underline underline-offset-4">
            {vocab.label} · {vocab.terms} terms
          </Link>
          <EnumChips vocabulary={vocab.id} values={vocab.codes} total={vocab.terms} max={max} />
        </>
      ) : null}
      {a.vocabulary_note ? <span className="text-xs text-muted-foreground">codes as the source gives them ({a.vocabulary_note})</span> : null}
      {a.unit ? <span className="text-xs">unit <span className="font-mono">{a.unit}</span></span> : null}
      {a.facet_edges ? <span className="text-xs text-muted-foreground">bands at {a.facet_edges.join(', ')}{a.unit ? ` ${a.unit}` : ''}</span> : null}
      {a.per_term ? <span className="text-xs text-muted-foreground">one value per {a.per_term} term</span> : null}
    </div>
  )
}

export function AttributeChecks({ a }: { a: Attribute }) {
  if (!a.checks.length && !a.rules.length) return null
  return (
    <div className="flex flex-col gap-1 font-mono text-xs">
      {a.checks.map((c) => <a key={c} href={`#check-${c}`} className="underline underline-offset-4">check {c}</a>)}
      {a.rules.map((r) => <a key={r} href={`#rule-${r}`} className="underline underline-offset-4">rule {r}</a>)}
    </div>
  )
}

function EntityTable({ entity, ontology }: { entity: Entity; ontology: Ontology }) {
  const family = familyOf(entity.id)
  const relations = ontology.relations.filter((r) => r.from === entity.id || r.to === entity.id)
  return (
    <section id={entity.id} className="scroll-mt-20 flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ background: family.color }} />
        <h3 className="text-xl font-semibold tracking-tight">{entity.label}</h3>
        <span className="text-sm text-muted-foreground">{family.label} · {entity.attributes.length} attributes · identity by {entity.identity}</span>
      </div>
      {entity.standard.length ? <p className="text-sm text-muted-foreground">Aligned with {entity.standard.join(', ')}.</p> : null}
      {relations.length ? (
        <p className="text-sm">
          <span className="text-muted-foreground">Relations: </span>
          {relations.map((r, i) => (
            <span key={r.id}>
              {i ? ', ' : ''}
              <a href={`#${r.from === entity.id ? r.to : r.from}`} className="underline underline-offset-4">{r.from === entity.id ? `→ ${r.to}` : `← ${r.from}`}</a>
              {r.roles.length ? <span className="text-muted-foreground"> ({r.roles.join(', ')})</span> : null}
            </span>
          ))}
        </p>
      ) : null}
      <div className="rounded-md border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Attribute</TableHead>
              <TableHead>Type</TableHead>
              <TableHead className="max-md:hidden">Values, units</TableHead>
              <TableHead className="max-lg:hidden">Validation</TableHead>
              <TableHead className="max-lg:hidden">Provenance</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {entity.attributes.map((a) => (
              <TableRow key={a.id} id={attributeAnchor(entity.id, a.id)} className="scroll-mt-20 target:bg-muted">
                <TableCell className="align-top whitespace-normal">
                  <div className="flex flex-col gap-1">
                    <span className="font-mono text-sm">{a.id}</span>
                    {a.note ? <span className="max-w-80 text-xs text-muted-foreground">{a.note}</span> : null}
                  </div>
                </TableCell>
                <TableCell className="align-top">
                  <div className="flex flex-wrap gap-1">
                    <Badge variant="outline" className="font-mono font-normal">{a.type ?? 'n/a'}</Badge>
                    {a.required ? <Badge>required</Badge> : null}
                    {a.cardinality ? <Badge variant="secondary" className="font-normal">{a.cardinality === 'many' ? '0..n' : '0..1'}</Badge> : null}
                  </div>
                </TableCell>
                <TableCell className="align-top whitespace-normal max-md:hidden"><AttributeValues a={a} ontology={ontology} /></TableCell>
                <TableCell className="align-top max-lg:hidden"><AttributeChecks a={a} /></TableCell>
                <TableCell className="align-top max-lg:hidden"><ProvenanceChips codes={a.provenance} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  )
}

export function OntologyReference({ ontology, families }: { ontology: Ontology; families: string[] }) {
  return (
    <div className="flex flex-col gap-14">
      {ontology.entities.filter((e) => families.includes(familyOf(e.id).id)).map((e) => <EntityTable key={e.id} entity={e} ontology={ontology} />)}
    </div>
  )
}
