import { lazy, Suspense, useState } from 'react'
import { ClientOnly, createFileRoute } from '@tanstack/react-router'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { OntologyReference } from '@/components/ontology-reference'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell, Section } from '@/components/section'
import { getOntology } from '@/lib/content.functions'
import { FAMILIES } from '@/lib/families'

// The graph and its libraries (React Flow, ELK) load only in the browser, only on this page.
const OntologyGraph = lazy(() => import('@/components/ontology-graph'))

export const Route = createFileRoute('/dossier/minetl/ontology/')({
  loader: () => getOntology(),
  head: () => ({ meta: [{ title: 'Ontology · minetl' }, { name: 'description', content: 'The entities, attributes, relations and vocabularies every minetl source is mapped onto.' }] }),
  component: OntologyPage,
})

function OntologyPage() {
  const o = Route.useLoaderData()
  const [families, setFamilies] = useState<string[]>(FAMILIES.map((f) => f.id))
  const attributes = o.entities.reduce((n, e) => n + e.attributes.length, 0)
  return (
    <PageShell>
      <PageHeader crumbs={[{ label: 'minetl', to: '/dossier/minetl' }, { label: 'Ontology' }]} title="Ontology">
        <p className="max-w-3xl text-lg text-muted-foreground">
          The universe of discourse every source is mapped onto: what a mine site is, what can be said about it, and the controlled words for saying it. Each value records how it was known: {Object.entries(o.provenance).map(([k, v], i, all) => <span key={k}>{i ? (i === all.length - 1 ? ' or ' : ', ') : ''}<span className="font-mono text-foreground">{k}</span> ({v})</span>)}.
        </p>
        <Facts items={[['Entities', o.entities.length], ['Attributes', attributes], ['Relations', o.relations.length], ['Vocabularies', o.vocabularies.length], ['Checks and rules', o.checks.length + o.rules.length]]} />
      </PageHeader>

      <section className="flex flex-col gap-4" aria-label="Graph">
        <ToggleGroup
          type="multiple"
          variant="outline"
          size="sm"
          value={families}
          onValueChange={(v) => setFamilies(v.length ? v : families)}
          aria-label="Show entity families"
          className="flex-wrap justify-start"
        >
          {FAMILIES.map((f) => (
            <ToggleGroupItem key={f.id} value={f.id} aria-label={f.label} className="gap-2">
              <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ background: f.color }} />
              {f.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <div className="h-[34rem] overflow-hidden rounded-lg border bg-muted/30 md:h-[40rem]">
          <ClientOnly fallback={<GraphPlaceholder />}>
            <Suspense fallback={<GraphPlaceholder />}>
              <OntologyGraph ontology={o} families={families} />
            </Suspense>
          </ClientOnly>
        </div>
      </section>

      <Section id="reference" title="Reference" lead="Every attribute of every entity: its type, how many values it may have, its vocabulary or unit, the checks and rules that apply, and the provenance it may carry.">
        <OntologyReference ontology={o} families={families} />
      </Section>

      <Section id="relations" title="Relations" lead="How entities connect. A relation may carry a role and a period.">
        <div className="rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>From</TableHead>
                <TableHead>To</TableHead>
                <TableHead>Roles</TableHead>
                <TableHead className="max-sm:hidden">Period</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {o.relations.map((r) => (
                <TableRow key={r.id}>
                  <TableCell><a href={`#${r.from}`} className="underline underline-offset-4">{r.from}</a></TableCell>
                  <TableCell><a href={`#${r.to}`} className="underline underline-offset-4">{r.to}</a></TableCell>
                  <TableCell className="whitespace-normal">
                    {r.roles.length ? <span className="flex flex-wrap gap-1">{r.roles.map((x) => <Badge key={x} variant="outline" className="font-mono font-normal">{x}</Badge>)}</span> : r.roles_vocabulary ? <span className="text-sm">from <span className="font-mono">{r.roles_vocabulary}</span></span> : <span className="text-muted-foreground">none</span>}
                  </TableCell>
                  <TableCell className="max-sm:hidden">{r.period ? 'yes' : ''}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </Section>

      <Section id="checks" title="Checks and rules" lead="Checks validate values and demote the ones that fail; rules derive or extract values and mark them derived.">
        <dl className="flex flex-col divide-y rounded-md border">
          {[...o.checks.map((c) => ({ id: c.id, kind: 'check', head: c.applies_to, text: c.rule })), ...o.rules.map((r) => ({ id: r.id, kind: r.kind, head: `→ ${Array.isArray(r.output) ? r.output.join(', ') : r.output}`, text: r.rule }))].map((x) => (
            <div key={`${x.kind}-${x.id}`} id={`${x.kind === 'check' ? 'check' : 'rule'}-${x.id}`} className="scroll-mt-20 grid gap-2 p-4 target:bg-muted md:grid-cols-[18rem_1fr]">
              <dt className="flex flex-col gap-1">
                <span className="font-mono text-sm break-all">{x.id}</span>
                <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"><Badge variant="secondary" className="font-normal">{x.kind}</Badge>{x.head}</span>
              </dt>
              <dd className="text-sm break-words text-muted-foreground">{x.text}</dd>
            </div>
          ))}
        </dl>
      </Section>
    </PageShell>
  )
}

function GraphPlaceholder() {
  return (
    <div className="flex size-full flex-col items-center justify-center gap-3 p-6 text-sm text-muted-foreground">
      <Skeleton className="h-16 w-64" />
      <span>The graph needs JavaScript; the reference below has everything it shows.</span>
    </div>
  )
}
