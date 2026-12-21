import type { ReactNode } from 'react'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRightIcon } from 'lucide-react'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ElementCard, Figures } from '@/components/element-card'
import { Explain } from '@/components/glossary'
import { Lineage, type Stage } from '@/components/lineage'
import { SiteMap, WorldMap } from '@/components/maps'
import { PageShell, Section } from '@/components/section'
import { CountrySummary, SourcesTable } from '@/components/sources-table'
import { StatusLabel } from '@/components/status'
import { getCatalog, getEdition, getFeatured, getOntologySummary } from '@/lib/content.functions'
import { FAMILIES, familyOf } from '@/lib/families'
import { KIND } from '@/lib/kinds'
import { page } from '@/lib/links'
import { EditionTables } from '@/components/edition-tables'

export const Route = createFileRoute('/dossier/minetl/')({
  loader: async () => {
    const [catalog, ontology, featured, edition] = await Promise.all([getCatalog(), getOntologySummary(), getFeatured(), getEdition()])
    return { catalog, ontology, featured, edition }
  },
  head: () => ({
    links: [{ rel: 'canonical', href: 'https://drksci.com/dossier/minetl' }],
    scripts: [{
      type: 'application/ld+json',
      children: JSON.stringify({
        '@context': 'https://schema.org', '@type': 'DataCatalog', name: 'minetl', url: 'https://drksci.com/dossier/minetl',
        description: 'Open government mine-site data from around the world, harmonised into one model and free on Hugging Face.',
        creator: { '@type': 'Organization', name: 'drksci', url: 'https://drksci.com' },
        dataset: [
          { '@type': 'Dataset', name: 'drksci/minetl', url: 'https://drksci.com/dossier/minetl/dataset-minetl' },
          { '@type': 'Dataset', name: 'drksci/minetl-sources', url: 'https://drksci.com/dossier/minetl/dataset-minetl-sources' },
        ],
      }),
    }],
  }),
  component: Index,
})

const fmt = (n: number) => n.toLocaleString('en')

function Index() {
  const { catalog, ontology, featured, edition } = Route.useLoaderData()
  const c = catalog.counts
  const counts: Record<string, number> = {}
  for (const s of catalog.sources) counts[s.country] = (counts[s.country] ?? 0) + 1
  const countries = Object.keys(counts).filter((k) => k !== 'XX' && k !== 'EU').length
  const sites = featured.reduce((n, f) => Math.max(n, f.sites ?? 0), 0)
  const active = new Set(featured.map((f) => f.urn.split(':')[3]?.split('/')[0]?.toUpperCase() ?? ''))
  const stages: Stage[] = [
    { phase: 'Extract', name: 'Publishers', what: 'Government agencies serving mine-site data over ArcGIS, WFS and file downloads.', where: 'catalog/sources', status: 'live', ledger: `${fmt(c.publishers ?? 0)} publishers · ${fmt(c.sources ?? 0)} sources` },
    { phase: 'Extract', name: 'As published', what: 'Each source exactly as served, every column kept, addressed by hash.', where: 'drksci/minetl-sources · source/', status: featured.length ? 'in_progress' : 'planned' },
    { phase: 'Transform', name: 'Harmonised', what: 'The same records in the model, each value with its provenance and confidence.', where: 'drksci/minetl-sources · harmonised/', status: featured.length ? 'in_progress' : 'planned', ledger: sites ? `${fmt(sites)} sites` : undefined },
    { phase: 'Load', name: 'Registry', what: 'One record per site across sources, with stable ids and aliases.', where: 'drksci/minetl · registry/', status: 'planned' },
    { phase: 'Load', name: 'Enrichment', what: 'Documents, plans and imagery linked to sites, every inferred value marked.', where: 'drksci/minetl-documents, -imagery', status: 'planned' },
  ]

  return (
    <PageShell>
      <section className="flex flex-col gap-12 pt-6 md:pt-14">
        <div className="mx-auto flex max-w-3xl flex-col items-center gap-6 text-center">
          <span className="text-sm font-medium text-muted-foreground">Open data · drksci</span>
          <h1 className="text-5xl font-semibold tracking-tight text-balance md:text-7xl">Every mine site, from the governments that record them.</h1>
          <p className="max-w-2xl text-lg text-pretty text-muted-foreground md:text-xl">
            minetl gathers mine-site records from geological surveys and mining agencies worldwide, translates them into one model, and publishes them free on Hugging Face.
          </p>
          <div className="flex flex-wrap justify-center gap-3">
            <Button asChild size="lg">
              <Link to="/dossier/minetl" hash="sources">Browse the sources</Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link to="/dossier/minetl/ontology">See the model <ArrowRightIcon data-icon="inline-end" /></Link>
            </Button>
          </div>
        </div>
        <WorldMap counts={counts} active={active} className="animate-in fade-in duration-1000" />
        <Figures
          className="mx-auto w-full max-w-4xl text-center [&_dd]:text-4xl md:[&_dd]:text-5xl"
          items={[
            { value: fmt(c.sources ?? 0), label: 'sources catalogued' },
            { value: fmt(countries), label: 'countries' },
            { value: fmt(c.publishers ?? 0), label: 'publishers' },
            { value: sites ? fmt(sites) : '—', label: 'sites translated so far' },
          ]}
        />
      </section>

      <Section id="how" title="How it works" lead="Three steps, each kept and published, so anyone can check the work.">
        <div className="grid gap-4 md:grid-cols-3">
          <Step n={1} kind="source" title="Collect" text="Fetch each source exactly as the government publishes it, and keep every original." />
          <Step n={2} kind="ontology" title="Translate" text={<>Map every record into one <Explain term="ontology">model</Explain>, noting where each value came from.</>} />
          <Step n={3} kind="dataset" title="Publish" text={<>Release free, versioned <Explain term="edition">editions</Explain> on Hugging Face, one record per site.</>} />
        </div>
        <Accordion type="single" collapsible className="rounded-xl border px-4">
          <AccordionItem value="pipeline" className="border-b-0">
            <AccordionTrigger>The pipeline in detail</AccordionTrigger>
            <AccordionContent>
              <Lineage stages={stages} />
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </Section>

      {featured.length ? (
        <Section id="now" title="Being built now" lead="The first sources minetl reads end to end. Each page shows a real record, translated step by step.">
          <div className="grid gap-4 md:grid-cols-2">
            {featured.map((f) => (
              <ElementCard
                key={f.id}
                kind="source"
                eyebrow={`Source · ${f.where}`}
                title={f.name}
                what={`Published by ${f.publisher}.`}
                visual={f.map ? <SiteMap map={f.map} label={`Map of ${f.name}`} /> : null}
                figures={[
                  { value: f.sites ? fmt(f.sites) : '—', label: 'sites' },
                  { value: f.mapped || '—', label: 'fields mapped' },
                  { value: <StatusLabel status={f.status} className="text-base font-medium" />, label: 'status' },
                ]}
                slug={page(f.urn)}
                action="Open the source"
              />
            ))}
          </div>
        </Section>
      ) : null}

      {edition ? (
        <Section id="edition" title={`Edition ${edition.edition}`}
          lead={`What the current edition publishes: ${edition.tables.length} tables from ${edition.sources} sources${edition.data_version ? `, data version ${edition.data_version}` : ''}${edition.built_at ? `, built ${edition.built_at.slice(0, 10)}` : ''}. Read live from Hugging Face; a new edition shows here without a deploy.`}
          aside={<Button asChild variant="outline"><Link to="/dossier/minetl/$slug" params={{ slug: page(`urn:minetl:edition:${edition.edition}`) }}>The edition <ArrowRightIcon data-icon="inline-end" /></Link></Button>}>
          <EditionTables tables={edition.tables} />
        </Section>
      ) : null}

      <Section id="sources" title={`${fmt(c.sources ?? 0)} sources in ${countries} countries`} lead="Every source in the catalogue. Filter by country, status or licence; work under way comes first.">
        <CountrySummary sources={catalog.sources} />
        <SourcesTable sources={catalog.sources} />
      </Section>

      <Section id="model" title="One model for every mine" lead={`${c.entities} kinds of thing, ${c.attributes} fields and ${c.vocabularies} word lists, so a site in Queensland and a site in Nevada read the same.`}
        aside={<Button asChild variant="outline"><Link to="/dossier/minetl/ontology">Explore the model <ArrowRightIcon data-icon="inline-end" /></Link></Button>}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {FAMILIES.map((f) => (
            <Card key={f.id} style={{ borderTop: `3px solid ${f.color}` }}>
              <CardHeader>
                <CardTitle className="text-base">{f.label}</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="flex flex-col gap-1.5 text-sm">
                  {ontology.entities.filter((e) => familyOf(e.id).id === f.id).map((e) => (
                    <li key={e.id} className="flex justify-between gap-2">
                      <Link to="/dossier/minetl/ontology" hash={e.id} className="font-medium underline-offset-4 hover:underline">{e.label}</Link>
                      <span className="tabular-nums text-muted-foreground">{e.attributes} fields</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ))}
        </div>
      </Section>

      <Section id="datasets" title="Get the data" lead={<>Two datasets on Hugging Face, free to use. The first <Explain term="edition">edition</Explain> {edition ? `is ${edition.edition}` : 'is being prepared'}.</>}>
        <div className="grid gap-4 md:grid-cols-2">
          {catalog.datasets.map((d) => (
            <ElementCard
              key={d.repo}
              kind="dataset"
              eyebrow={d.kind === 'raw' ? 'Dataset · every source' : 'Dataset · one record per site'}
              title={d.repo}
              what={d.kind === 'raw' ? 'Each source as published, and the same records translated into the model.' : 'The registry: one record per mine site across all sources, with permanent ids.'}
              figures={[{ value: <StatusLabel status={d.status} className="text-base font-medium" />, label: 'status' }, { value: fmt(catalog.tables.filter((t) => `urn:minetl:dataset:${t.dataset}` === d.urn).length), label: 'tables' }]}
              slug={page(d.urn)}
              action="See what it holds"
            />
          ))}
        </div>
      </Section>
    </PageShell>
  )
}

function Step({ n, kind, title, text }: { n: number; kind: keyof typeof KIND; title: string; text: ReactNode }) {
  const { icon: Icon, color } = KIND[kind]
  return (
    <Card>
      <CardHeader className="gap-3">
        <div className="flex items-center gap-3">
          <span className="flex size-10 items-center justify-center rounded-xl text-white" style={{ background: color }}><Icon className="size-5" aria-hidden /></span>
          <span className="text-sm font-medium text-muted-foreground">Step {n}</span>
        </div>
        <CardTitle className="text-xl">{title}</CardTitle>
        <CardDescription className="text-base text-pretty">{text}</CardDescription>
      </CardHeader>
    </Card>
  )
}
