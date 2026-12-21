import { createFileRoute, Link, notFound } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { ChevronDownIcon, ExternalLinkIcon } from 'lucide-react'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { DataTable } from '@/components/data-table'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell, Section } from '@/components/section'
import { StatusLabel } from '@/components/status'
import { getSource } from '@/lib/content.functions'
import { sourceMachineId } from '@/lib/ids'
import type { Json, MappingRow, SourceDoc, YamlFile } from '@/lib/types'

export const Route = createFileRoute('/dossier/minetl/sources/$')({
  loader: async ({ params }) => {
    let id: string
    try {
      id = sourceMachineId(params._splat ?? '')
    } catch {
      throw notFound()
    }
    const s = await getSource({ data: id })
    if (!s) throw notFound()
    return s
  },
  head: ({ loaderData }) => ({
    meta: loaderData ? [{ title: `${loaderData.overview.name} · minetl source` }, { name: 'description', content: `${loaderData.overview.name}, published by ${loaderData.overview.publisher}: how minetl reads and maps it.` }] : [],
  }),
  component: SourcePage,
})

const fmt = (n: number) => n.toLocaleString('en')
const validRange = ([lo, hi]: [number | null, number | null]) => (lo !== null && hi !== null ? `valid ${lo} to ${hi}` : lo !== null ? `valid from ${lo}` : `valid up to ${hi}`)
const OPS: Record<string, string> = { copy: 'copied', map: 'mapped to terms', codes: 'split into codes', parse: 'parsed', float: 'as a number', int: 'as an integer', year: 'as a year', constant: 'constant', date: 'as a date' }

function mappingColumns(harmonised: string): ColumnDef<MappingRow>[] {
  return [
    {
      id: 'from',
      header: 'Source field',
      accessorFn: (r) => (Array.isArray(r.from) ? r.from.join(' ') : r.from ?? ''),
      cell: ({ row: { original: r } }) => (r.from === null ? <span className="text-muted-foreground">none</span> : <span className="font-mono text-sm break-all">{Array.isArray(r.from) ? r.from.join(', ') : r.from}</span>),
    },
    {
      id: 'target',
      header: 'Ontology attribute',
      accessorKey: 'target',
      cell: ({ row: { original: r } }) => (
        <Link to="/dossier/minetl/tables/$" params={{ _splat: harmonised }} hash={r.target} className="font-mono text-sm underline underline-offset-4">{r.target}</Link>
      ),
    },
    {
      id: 'op',
      header: 'Transform',
      accessorFn: (r) => `${r.op} ${r.detail ?? ''}`,
      meta: { cellClassName: 'whitespace-normal' },
      cell: ({ row: { original: r } }) => (
        <div className="flex flex-col gap-0.5">
          <span>{OPS[r.op] ?? r.op}</span>
          {r.detail ? <span className="font-mono text-xs text-muted-foreground">{r.detail}{r.map_size ? ` (${r.map_size} values)` : ''}</span> : null}
          {r.range ? <span className="font-mono text-xs text-muted-foreground">{validRange(r.range)}</span> : null}
        </div>
      ),
    },
    {
      id: 'confidence',
      header: 'Confidence',
      accessorKey: 'confidence',
      enableSorting: true,
      meta: { className: 'text-right' },
      cell: ({ row: { original: r } }) => <span className="tabular-nums">{r.confidence === null ? '' : r.confidence.toFixed(2)}{r.pinned ? ' · pinned' : ''}</span>,
    },
  ]
}

function show(v: Json): string {
  if (v === null || v === undefined) return '∅'
  if (Array.isArray(v)) return v.map(show).join(', ')
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function SourcePage() {
  const s = Route.useLoaderData()
  const o = s.overview
  const [rawTable, harmonisedTable, featuresTable] = s.tables as [string, string, string | undefined]
  return (
    <PageShell>
      <PageHeader
        crumbs={[{ label: 'minetl', to: '/dossier/minetl' }, { label: 'Sources', to: '/dossier/minetl', hash: 'sources' }, { label: o.admin1_name ?? o.country_name }]}
        title={o.name}
        urn={o.urn}
        aside={o.url ? (
          <Button asChild variant="outline">
            <a href={o.url} rel="noreferrer">Publisher's service <ExternalLinkIcon data-icon="inline-end" /></a>
          </Button>
        ) : null}
      >
        <p className="max-w-2xl text-lg text-muted-foreground">Published by {o.publisher}.</p>
        <Facts
          items={[
            ['Status', <StatusLabel key="s" status={o.status} />],
            ['Jurisdiction', [o.country_name, o.admin1_name].filter(Boolean).join(' › ')],
            ['Licence', o.licence_url ? <a key="l" href={o.licence_url} className="underline underline-offset-4">{o.licence}</a> : o.licence],
            ['Protocol', <span key="p" className="font-mono text-xs">{o.protocol}</span>],
            ['Cadence', o.cadence ?? 'unknown'],
            ['Record id', <span key="n" className="font-mono text-xs">{o.native_id ?? 'none'}</span>],
            ['Coordinates', <span key="c" className="font-mono text-xs">{o.crs ?? 'unknown'}</span>],
            ['Role', o.role === 'enrichment' ? 'Enrichment' : 'Primary'],
            ['Raw table', <Link key="r" to="/dossier/minetl/tables/$" params={{ _splat: rawTable }} className="font-mono text-xs underline underline-offset-4">…/source</Link>],
            ['Harmonised', <span key="h" className="flex flex-col gap-1">
              <Link to="/dossier/minetl/tables/$" params={{ _splat: harmonisedTable }} className="font-mono text-xs underline underline-offset-4">…/harmonised</Link>
              {featuresTable ? <Link to="/dossier/minetl/tables/$" params={{ _splat: featuresTable }} className="font-mono text-xs underline underline-offset-4">…/harmonised-features</Link> : null}
            </span>],
          ]}
        />
        {o.attribution || o.licence_statement ? (
          <p className="max-w-3xl text-sm text-muted-foreground">
            {o.attribution}
            {o.attribution && o.licence_statement ? '. ' : null}
            {o.licence_statement ? <>Licence {o.licence_evidence ?? 'noted'}: {o.licence_statement}</> : null}
          </p>
        ) : null}
      </PageHeader>

      <Section title="Mapping" lead={`How each of the publisher's fields becomes an ontology attribute: ${s.mapping.rows.length} fields from ${s.mapping.files.join(', ') || 'no mapping file'}.`}>
        {s.mapping.rows.length ? <DataTable noun="fields" columns={mappingColumns(harmonisedTable)} data={s.mapping.rows} search="Search fields" /> : <NoneYet title="No mapping yet" text="This source is catalogued; its mapping is written when its slice starts." />}
        {s.yaml.map((y) => <Yaml key={y.file} file={y} label="The mapping as written" />)}
      </Section>

      {s.crosswalks.length || s.proposed.length ? (
        <Section title="Generated mappings" lead="Value crosswalks and proposals drafted by a model and reviewed before use, with who made each and how.">
          {s.crosswalks.length ? (
            <div className="rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Field</TableHead>
                    <TableHead className="text-right">Values</TableHead>
                    <TableHead className="max-md:hidden">Justification</TableHead>
                    <TableHead>Drafted by</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {s.crosswalks.map((c) => (
                    <TableRow key={c.file}>
                      <TableCell className="whitespace-normal">
                        <span className="font-mono text-sm">{c.field}</span>
                        <span className="block text-xs text-muted-foreground">{c.object?.replace('amaterm:', 'vocabulary ') ?? ''}{c.no_term ? ` · ${c.no_term} with no term` : ''}</span>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{c.rows}</TableCell>
                      <TableCell className="whitespace-normal max-md:hidden">{Object.entries(c.justification).map(([k, n]) => `${k.replace('semapv:', '')} (${n})`).join(', ')}</TableCell>
                      <TableCell className="whitespace-normal font-mono text-xs">{Object.keys(c.authors).map((a) => a.replace('ama:', '')).join(', ')}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ) : null}
          {s.proposed.map((y) => <Yaml key={y.file} file={y} label="Proposed, not yet in the catalogue" />)}
        </Section>
      ) : null}

      {s.rules.length ? (
        <Section title="Rules applied" lead="Derivation and extraction rules that read this source's fields. Each is versioned; its output is marked derived.">
          <Accordion type="multiple" className="rounded-md border px-4">
            {s.rules.map((r) => (
              <AccordionItem key={r.id} value={r.id}>
                <AccordionTrigger className="gap-4">
                  <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <span className="font-mono text-sm">{r.id}</span>
                    <Badge variant="secondary" className="font-normal">{r.kind}</Badge>
                    <span className="text-sm font-normal text-muted-foreground">→ {Array.isArray(r.output) ? r.output.join(', ') : r.output}</span>
                  </span>
                </AccordionTrigger>
                <AccordionContent>
                  <p className="font-mono text-xs leading-relaxed whitespace-pre-wrap break-words">{r.rule}</p>
                  {r.reliability !== null && r.reliability !== undefined ? <p className="pt-2 text-sm text-muted-foreground">Reliability {r.reliability}</p> : null}
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </Section>
      ) : null}

      <Section title="Sample records" lead={s.sample ? `Five records, the publisher's value beside the harmonised one. Read at build from this repository's Parquet (${fmt(s.rows.raw ?? 0)} raw and ${fmt(s.rows.harmonised ?? 0)} harmonised rows); ${o.licence}${o.attribution ? `, ${o.attribution}` : ''}.` : undefined}>
        {s.sample ? <Samples sample={s.sample} /> : <NoneYet title="No data yet" text="Nothing from this source has been harmonised yet." />}
      </Section>
    </PageShell>
  )
}

function Samples({ sample }: { sample: NonNullable<SourceDoc['sample']> }) {
  return (
    <Tabs defaultValue="0" className="gap-3">
      <TabsList>
        {sample.records.map((r, i) => (
          <TabsTrigger key={r.native_id} value={String(i)}>Record {i + 1}</TabsTrigger>
        ))}
      </TabsList>
      {sample.records.map((r, i) => (
        <TabsContent key={r.native_id} value={String(i)} className="flex flex-col gap-2">
          <p className="text-sm text-muted-foreground">Record id <span className="font-mono text-foreground">{r.native_id}</span></p>
          <div className="rounded-md border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Field</TableHead>
                  <TableHead>Publisher's value</TableHead>
                  <TableHead>Harmonised</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sample.fields.map((f, j) => {
                  const v = r.values[j]
                  const raw = show(v?.raw ?? null)
                  const har = show(v?.harmonised ?? null)
                  return (
                    <TableRow key={`${f.from}-${f.target}`}>
                      <TableCell className="whitespace-normal">
                        <span className="font-mono text-xs">{f.from}</span>
                        <span className="block font-mono text-xs text-muted-foreground">→ {f.target}</span>
                      </TableCell>
                      <TableCell className="max-w-64 whitespace-normal break-words">{raw}</TableCell>
                      <TableCell className="max-w-64 whitespace-normal break-words">
                        {har === raw ? <span className="text-muted-foreground">{har}</span> : <span className="font-medium">{har}</span>}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        </TabsContent>
      ))}
    </Tabs>
  )
}

function Yaml({ file, label }: { file: YamlFile; label: string }) {
  return (
    <Collapsible className="rounded-md border">
      <CollapsibleTrigger asChild>
        <Button variant="ghost" className="w-full justify-between rounded-md px-4 font-normal">
          <span className="flex min-w-0 items-baseline gap-3">
            <span className="text-sm font-medium">{label}</span>
            <span className="truncate font-mono text-xs text-muted-foreground">{file.file}</span>
          </span>
          <ChevronDownIcon data-icon="inline-end" />
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        {file.html ? (
          <div className="max-h-[32rem] overflow-auto border-t text-xs [&_pre]:p-4" dangerouslySetInnerHTML={{ __html: file.html }} />
        ) : (
          <pre className="max-h-[32rem] overflow-auto border-t p-4 text-xs">{file.text}</pre>
        )}
      </CollapsibleContent>
    </Collapsible>
  )
}

function NoneYet({ title, text }: { title: string; text: string }) {
  return (
    <Empty className="border">
      <EmptyHeader>
        <EmptyTitle>{title}</EmptyTitle>
        <EmptyDescription>{text}</EmptyDescription>
      </EmptyHeader>
    </Empty>
  )
}
