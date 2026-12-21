import { createFileRoute, Link } from '@tanstack/react-router'
import { page, vocabularyPage } from '@/lib/links'
import { ArrowRightIcon } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Lineage, type Stage } from '@/components/lineage'
import { PageShell, Section } from '@/components/section'
import { CountrySummary, SourcesTable } from '@/components/sources-table'
import { StatusLabel } from '@/components/status'
import { getCatalog, getOntologySummary } from '@/lib/content.functions'
import { FAMILIES, familyOf } from '@/lib/families'

export const Route = createFileRoute('/dossier/minetl/')({
  loader: async () => {
    const [catalog, ontology] = await Promise.all([getCatalog(), getOntologySummary()])
    return { catalog, ontology }
  },
  component: Index,
})

const fmt = (n: number) => n.toLocaleString('en')

function Index() {
  const { catalog, ontology } = Route.useLoaderData()
  const c = catalog.counts
  const active = catalog.sources.filter((s) => s.status === 'in_progress' || s.status === 'live')
  const countries = new Set(catalog.sources.map((s) => s.country)).size
  const byStatus = (statuses: string[]) => catalog.sources.filter((s) => statuses.includes(s.status)).length
  const sourceLedger = [[byStatus(['live']), 'live'], [byStatus(['in_progress']), 'in progress'], [byStatus(['failed']), 'failed'], [byStatus(['planned']), 'planned']]
    .filter(([n]) => n).map(([n, l]) => `${n} ${l}`).join(' · ') + ' sources'
  const stages: Stage[] = [
    { phase: 'Extract', name: 'Publishers', what: 'Government agencies serving mine-site data over ArcGIS, WFS and file downloads.', where: 'catalog/sources', status: 'live', ledger: `${fmt(c.publishers ?? 0)} publishers · ${fmt(c.sources ?? 0)} sources` },
    { phase: 'Extract', name: 'Raw', what: 'Each source exactly as served, every column kept, addressed by hash.', where: 'drksci/minetl-sources · source/', status: active.length ? 'in_progress' : 'planned', ledger: sourceLedger },
    { phase: 'Transform', name: 'Harmonised', what: 'The same records through the ontology, each value with provenance and confidence.', where: 'drksci/minetl-sources · harmonised/', status: active.length ? 'in_progress' : 'planned', ledger: `${c.attributes} attributes · ${c.vocabularies} vocabularies` },
    { phase: 'Load', name: 'Registry', what: 'One record per site across sources, with stable ids and aliases.', where: 'drksci/minetl · registry/', status: 'planned', ledger: 'after slice 1 passes its gate' },
    { phase: 'Load', name: 'Enrichment', what: 'Documents, plans and imagery linked to sites, every inferred value marked.', where: 'drksci/minetl-documents, -imagery', status: 'planned' },
  ]
  const shownTables = catalog.tables.filter((t) => t.dataset === 'registry' || active.some((s) => s.id === t.source))
  const sourceTables = catalog.tables.filter((t) => t.dataset === 'sources').length

  return (
    <PageShell>
      <section className="flex flex-col gap-10 pt-4 md:pt-10">
        <div className="flex max-w-3xl flex-col gap-5">
          <h1 className="text-4xl font-semibold tracking-tight text-balance md:text-5xl">
            Open government mine-site data, kept as published and expressed through one ontology.
          </h1>
          <p className="max-w-2xl text-lg text-muted-foreground text-pretty">
            minetl fetches what mining agencies publish, keeps every original, and maps each record onto one model of sites, workings, tenements, parties and documents. The tables are published on Hugging Face.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button asChild>
              <Link to="/dossier/minetl" hash="sources">Browse sources</Link>
            </Button>
            <Button asChild variant="outline">
              <Link to="/dossier/minetl/ontology">Explore the ontology <ArrowRightIcon data-icon="inline-end" /></Link>
            </Button>
          </div>
        </div>
        <dl className="grid grid-cols-1 gap-6 border-t pt-6 sm:grid-cols-3">
          <Figure value={fmt(c.sources ?? 0)} label="sources catalogued" note={`from ${fmt(c.publishers ?? 0)} publishers in ${countries} ${countries === 1 ? 'country' : 'countries'}`} />
          <Figure value={fmt(active.length)} label="in progress" note={active.map((s) => s.name.replace(/\s*\(.*\)$/, '')).filter((v, i, a) => a.indexOf(v) === i).join(' · ') || 'none yet'} />
          <Figure value={fmt(c.attributes ?? 0)} label="attributes in the ontology" note={`${c.entities} entities, ${c.vocabularies} vocabularies, ${fmt(c.terms ?? 0)} terms`} />
        </dl>
      </section>

      <Section id="sources" title="Sources" lead="Every source in the catalogue, by country and region. Work under way comes first; the rest is planned." aside={<div className="w-full md:w-80"><CountrySummary sources={catalog.sources} /></div>}>
        <SourcesTable sources={catalog.sources} />
      </Section>

      <Section id="lineage" title="From publisher to registry" lead="Extract, transform, load: five stores, each rebuilt from the one before it.">
        <Lineage stages={stages} />
      </Section>

      <Section
        id="ontology"
        title="Ontology"
        lead={`One model for every source: ${c.entities} entities with ${c.attributes} attributes, ${c.relations} relations and ${c.vocabularies} controlled vocabularies. Every value says whether the publisher stated it, a rule read it from their text, or it was estimated.`}
        aside={
          <Button asChild variant="outline">
            <Link to="/dossier/minetl/ontology">Open the ontology <ArrowRightIcon data-icon="inline-end" /></Link>
          </Button>
        }
      >
        <div className="grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-4">
          {FAMILIES.map((f) => (
            <div key={f.id} className="flex flex-col gap-2 border-t-2 pt-3" style={{ borderColor: f.color }}>
              <h3 className="text-sm font-semibold">{f.label}</h3>
              <ul className="flex flex-col gap-1 text-sm">
                {ontology.entities.filter((e) => familyOf(e.id).id === f.id).map((e) => (
                  <li key={e.id} className="flex justify-between gap-2">
                    <Link to="/dossier/minetl/ontology" hash={e.id} className="underline-offset-4 hover:underline">{e.label}</Link>
                    <span className="tabular-nums text-muted-foreground">{e.attributes} attributes</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="flex flex-col gap-3">
          <h3 className="text-sm font-semibold">Vocabularies</h3>
          <ul className="columns-2 gap-x-8 text-sm sm:columns-3 lg:columns-4">
            {ontology.vocabularies.map((v) => (
              <li key={v.id} className="flex justify-between gap-2 py-0.5 break-inside-avoid">
                <Link to="/dossier/minetl/$slug" params={{ slug: vocabularyPage(v.urn_id) }} className="truncate underline-offset-4 hover:underline">{v.label}</Link>
                <span className="tabular-nums text-muted-foreground">{v.terms}</span>
              </li>
            ))}
          </ul>
        </div>
      </Section>

      <Section id="datasets" title="Datasets and tables" lead="Raw tables hold what was served; materialised tables are rebuilt from raw through the ontology. Nothing is published until slice 1 passes its gate.">
        <div className="rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Dataset</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead className="max-md:hidden">Holds</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {catalog.datasets.map((d) => (
                <TableRow key={d.repo}>
                  <TableCell className="whitespace-normal">
                    <Link to="/dossier/minetl/$slug" params={{ slug: page(d.urn) }} className="font-mono text-sm underline-offset-4 hover:underline">{d.repo}</Link>
                  </TableCell>
                  <TableCell><Badge variant={d.kind === 'raw' ? 'outline' : 'secondary'}>{d.kind}</Badge></TableCell>
                  <TableCell className="max-w-md whitespace-normal text-muted-foreground max-md:hidden">{d.holds}</TableCell>
                  <TableCell><StatusLabel status={d.status} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <div className="rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Table</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead className="text-right max-sm:hidden">Columns</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shownTables.map((t) => (
                <TableRow key={t.id}>
                  <TableCell className="whitespace-normal">
                    <Link to="/dossier/minetl/$slug" params={{ slug: page(t.urn) }} className="font-mono text-sm break-all underline-offset-4 hover:underline">{t.id}</Link>
                  </TableCell>
                  <TableCell><Badge variant={t.kind === 'raw' ? 'outline' : 'secondary'}>{t.kind}</Badge></TableCell>
                  <TableCell className="text-right tabular-nums max-sm:hidden">{t.columns}</TableCell>
                  <TableCell><StatusLabel status={t.status} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <p className="text-sm text-muted-foreground">
          Each source has a raw table, <code className="font-mono">sources/…/source</code>, and one or more materialised ones, <code className="font-mono">sources/…/harmonised</code>: {sourceTables} in all, listed on each source's page.
        </p>
      </Section>
    </PageShell>
  )
}

function Figure({ value, label, note }: { value: string; label: string; note: string }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="sr-only">{label}</dt>
      <dd className="flex items-baseline gap-2">
        <span className="text-3xl font-semibold tabular-nums tracking-tight">{value}</span>
        <span className="text-sm">{label}</span>
      </dd>
      <dd className="text-sm text-muted-foreground">{note}</dd>
    </div>
  )
}
