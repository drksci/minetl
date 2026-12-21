import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { ArrowRightIcon, ChevronDownIcon, ExternalLinkIcon } from 'lucide-react'
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Crumbs } from '@/components/crumbs'
import { DataTable } from '@/components/data-table'
import { ElementCard, Figures, KindTag } from '@/components/element-card'
import { Explain } from '@/components/glossary'
import { SiteMap } from '@/components/maps'
import { PageShell, Section } from '@/components/section'
import { StatusLabel } from '@/components/status'
import { tablePage, termPage } from '@/lib/links'
import type { Harmonised, Json, MappingRow, Rule, SourceDoc, Step, YamlFile } from '@/lib/types'
import { cn } from '@/lib/utils'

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
        <Link to="/dossier/minetl/$slug" params={{ slug: harmonised }} hash={r.target} className="font-mono text-sm underline underline-offset-4">{r.target}</Link>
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

const LICENCE_PLAIN: [RegExp, string][] = [
  [/cc[- ]?by[- ]?4/i, 'Free to reuse with credit'],
  [/cc[- ]?by/i, 'Free to reuse with credit'],
  [/public domain|cc0/i, 'Public domain'],
  [/ogl|open government/i, 'Open Government Licence'],
]
const licencePlain = (l: string) => LICENCE_PLAIN.find(([re]) => re.test(l))?.[1] ?? (l === 'unknown' ? 'Licence not yet read' : l)

export function SourcePage({ s }: { s: SourceDoc }) {
  const o = s.overview
  const h = s.harmonised
  const [rawTable, harmonisedTable] = s.tables.map(tablePage) as [string, string]
  const where = [o.admin1_name, o.country_name].filter(Boolean).join(', ')
  const sites = h?.sites ?? s.rows.raw
  return (
    <PageShell>
      <header className="flex flex-col gap-8">
        <Crumbs items={[{ label: 'Sources', hash: 'sources' }, { label: o.name }]} />
        <div className="grid items-center gap-10 md:grid-cols-[1.05fr_1fr]">
          <div className="flex flex-col gap-5">
            <KindTag kind="source">{`Source · ${where}`}</KindTag>
            <h1 className="text-4xl font-semibold tracking-tight text-balance md:text-5xl">{o.name}</h1>
            <p className="max-w-xl text-lg text-pretty text-muted-foreground">
              Published by {o.publisher}.{' '}
              {h ? `minetl reads it and translates every record into one model: ${fmt(h.sites)} sites, each value traced to the column it came from.` : s.mapping.rows.length ? 'minetl has a mapping for it and will translate it into the model.' : 'Catalogued; minetl will read it in a later stage.'}
            </p>
            <Figures
              items={[
                { value: sites ? fmt(sites) : '—', label: h ? 'sites harmonised' : 'records' },
                { value: s.mapping.rows.length || '—', label: 'fields mapped' },
                { value: <StatusLabel status={o.status} className="text-base font-medium" />, label: 'status' },
              ]}
            />
            <div className="flex flex-wrap items-center gap-3">
              {h ? (
                <Button asChild>
                  <a href="#records">See a record translated</a>
                </Button>
              ) : null}
              {o.url ? (
                <Button asChild variant="outline">
                  <a href={o.url} rel="noreferrer">Publisher's site <ExternalLinkIcon data-icon="inline-end" /></a>
                </Button>
              ) : null}
              <Badge variant="secondary" className="font-normal" title={o.licence}>{licencePlain(o.licence)}</Badge>
            </div>
          </div>
          {s.map ? (
            <figure className="flex flex-col gap-2">
              <SiteMap map={s.map} label={`Map of ${fmt(s.map.points.length)} sampled sites of ${o.name}`} />
              <figcaption className="text-xs text-muted-foreground">{`A sample of ${fmt(s.map.points.length)} of its sites.`}</figcaption>
            </figure>
          ) : (
            <Empty className="border border-dashed">
              <EmptyHeader>
                <EmptyTitle>No map yet</EmptyTitle>
                <EmptyDescription>{o.status === 'planned' ? 'This source is planned: its sites appear here once minetl has read it.' : 'Its sites appear here once minetl has read them.'}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
        </div>
      </header>

      <Section title="What you get" lead={h ? <>The <Explain term="attribute">fields</Explain> this source fills in the <Explain term="ontology">model</Explain>, and for how many of its sites.</> : <>The <Explain term="attribute">fields</Explain> this source will fill in the <Explain term="ontology">model</Explain>.</>}>
        {h ? <Coverage h={h} /> : s.mapping.rows.length ? <MappedFields rows={s.mapping.rows} /> : <NoneYet title="No data yet" text={`This source is ${o.status === 'planned' ? 'planned' : 'being prepared'}: its mapping is written when its stage starts.`} />}
      </Section>

      {h?.records.length ? (
        <Section id="records" title="How a record is translated" lead={<>A real record: the publisher's columns on the left, what each becomes in the model on the right, and the step in between. <Explain term="derivation">Derived</Explain> values name their <Explain term="rule">rule</Explain>.</>}>
          <RecordFlow h={h} />
        </Section>
      ) : null}

      {h?.rules.length ? (
        <Section title="Rules at work" lead={<>Some values are not in a column of their own; a <Explain term="rule">rule</Explain> reads them from the publisher's text. Worked examples from this source:</>}>
          <div className="grid gap-4 md:grid-cols-2">
            {h.rules.map((r) => <RuleCard key={r.id} r={r} def={s.rules.find((x) => x.id === r.id)} />)}
          </div>
        </Section>
      ) : null}

      {h?.unmapped.length ? (
        <Section title="Words with no match yet" lead="Values the publisher uses that have no term in the model's vocabularies yet. They are kept as written and counted.">
          <div className="grid gap-4 md:grid-cols-2">
            {h.unmapped.map((u) => (
              <ElementCard key={u.field} kind="vocabulary" eyebrow="No match yet" title={u.field.replaceAll('_', ' ')} what={`${fmt(u.values)} distinct values in ${fmt(u.rows)} records.`}
                visual={<div className="flex flex-wrap gap-1">{Object.entries(u.most_common).map(([v, n]) => <Badge key={v} variant="outline" className="font-mono font-normal">{v} · {fmt(n)}</Badge>)}</div>} />
            ))}
          </div>
        </Section>
      ) : null}

      <Section title="How it works" lead="The mapping, the code and the paperwork behind this page, for those who want them.">
        <Accordion type="multiple" className="rounded-xl border px-4">
          {s.mapping.rows.length ? (
            <AccordionItem value="mapping">
              <AccordionTrigger>The mapping, field by field <span className="ml-auto pr-2 font-mono text-xs text-muted-foreground">{s.mapping.files.join(', ')}</span></AccordionTrigger>
              <AccordionContent className="flex flex-col gap-4">
                <DataTable noun="fields" columns={mappingColumns(harmonisedTable)} data={s.mapping.rows} search="Search fields" />
                {s.yaml.map((y) => <Yaml key={y.file} file={y} label="The mapping as written" />)}
              </AccordionContent>
            </AccordionItem>
          ) : null}
          {s.crosswalks.length || s.proposed.length ? (
            <AccordionItem value="crosswalks">
              <AccordionTrigger>Word lists drafted by a model, then reviewed</AccordionTrigger>
              <AccordionContent className="flex flex-col gap-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  {s.crosswalks.map((c) => (
                    <ElementCard key={c.file} kind="vocabulary" eyebrow="Crosswalk" title={c.field.replaceAll('_', ' ')}
                      what={`${Object.keys(c.authors).map((a) => a.replace('ama:', '')).join(', ')} drafted it; ${Object.entries(c.justification).map(([k, n]) => `${n} ${k.replace('semapv:', '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase()}`).join(', ')}.`}
                      figures={[{ value: fmt(c.rows), label: 'values matched' }, { value: fmt(c.no_term), label: 'with no term' }]} />
                  ))}
                </div>
                {s.proposed.map((y) => <Yaml key={y.file} file={y} label="Proposed, not yet in the catalogue" />)}
              </AccordionContent>
            </AccordionItem>
          ) : null}
          {s.rules.length ? (
            <AccordionItem value="rules">
              <AccordionTrigger>The rules as written</AccordionTrigger>
              <AccordionContent className="flex flex-col gap-3">
                {s.rules.map((r) => (
                  <div key={r.id} className="flex flex-col gap-1">
                    <p className="font-mono text-sm">{r.id} <span className="text-muted-foreground">→ {Array.isArray(r.output) ? r.output.join(', ') : r.output}</span></p>
                    <p className="font-mono text-xs leading-relaxed whitespace-pre-wrap break-words text-muted-foreground">{r.rule}</p>
                  </div>
                ))}
              </AccordionContent>
            </AccordionItem>
          ) : null}
          <AccordionItem value="ids">
            <AccordionTrigger>Identifiers, tables and licence</AccordionTrigger>
            <AccordionContent>
              <dl className="grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
                <Fact k={<Explain term="urn">URN</Explain>}><span className="font-mono text-xs break-all">{o.urn}</span></Fact>
                <Fact k="Protocol"><span className="font-mono text-xs">{o.protocol}</span>{o.cadence ? `, read ${o.cadence}` : ''}</Fact>
                <Fact k="Record id"><span className="font-mono text-xs">{o.native_id ?? 'none'}</span></Fact>
                <Fact k="Coordinates"><span className="font-mono text-xs">{o.crs ?? 'unknown'}</span></Fact>
                <Fact k={<Explain term="raw">As published</Explain>}><Link to="/dossier/minetl/$slug" params={{ slug: rawTable }} className="underline underline-offset-4">table of the records as served</Link></Fact>
                <Fact k={<Explain term="harmonised">Harmonised</Explain>}><Link to="/dossier/minetl/$slug" params={{ slug: harmonisedTable }} className="underline underline-offset-4">table in the model</Link></Fact>
                <Fact k="Licence">{o.licence_url ? <a href={o.licence_url} className="underline underline-offset-4">{o.licence}</a> : o.licence}{o.licence_evidence ? ` (${o.licence_evidence})` : ''}</Fact>
                {o.attribution ? <Fact k="Credit">{o.attribution}</Fact> : null}
                {o.licence_statement ? <Fact k="Licence statement" wide>{o.licence_statement}</Fact> : null}
                {h ? <Fact k="Read from" wide>{h.from === 'job' ? "minetl's harmonise job" : "minetl's harmonise step for this distribution, run at build over minetl's own extraction"}; {fmt(h.statements)} values.</Fact> : null}
              </dl>
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </Section>
    </PageShell>
  )
}

function Fact({ k, children, wide }: { k: ReactNode; children: ReactNode; wide?: boolean }) {
  return (
    <div className={cn('flex flex-col gap-0.5', wide && 'sm:col-span-2')}>
      <dt className="text-muted-foreground">{k}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function Coverage({ h }: { h: Harmonised }) {
  return (
    <ul className="grid gap-x-10 gap-y-3 sm:grid-cols-2">
      {h.coverage.filter((c) => !c.attribute.endsWith("_raw")).map((c) => {
        const share = h.sites ? c.sites / h.sites : 0
        return (
          <li key={c.attribute} className="flex flex-col gap-1.5">
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium first-letter:uppercase">{c.label}</span>
              <span className="tabular-nums text-muted-foreground">{fmt(c.sites)} sites · {Math.round(share * 100)}%</span>
            </div>
            <div className="flex h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
              <div className="h-full" style={{ width: `${((c.sites - c.derived) / Math.max(1, h.sites)) * 100}%`, background: 'var(--chart-5)' }} />
              <div className="h-full" style={{ width: `${(c.derived / Math.max(1, h.sites)) * 100}%`, background: 'var(--chart-2)' }} />
            </div>
          </li>
        )
      })}
      <li className="col-span-full flex gap-4 pt-1 text-xs text-muted-foreground" aria-hidden>
        <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: 'var(--chart-5)' }} />Stated by the publisher</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: 'var(--chart-2)' }} />Derived by a rule</span>
      </li>
    </ul>
  )
}

function MappedFields({ rows }: { rows: MappingRow[] }) {
  const labels = [...new Set(rows.filter((r) => !r.target.endsWith('_raw')).map((r) => r.label ?? r.target.replaceAll('_', ' ')))]
  return (
    <div className="flex flex-wrap gap-2">
      {labels.map((l) => <Badge key={l} variant="outline" className="px-3 py-1 text-sm font-normal first-letter:uppercase" style={{ borderColor: 'var(--chart-5)' }}>{l}</Badge>)}
    </div>
  )
}

/** How one step reads: the rule's name for a derived value, else what kind of step it is. */
function stepLabel(st: Step): string {
  if (st.rule) return st.rule.replace(/_v\d+$/, '').replaceAll('_', ' ')
  if (st.type === 'term') return st.match && st.match !== 'exact' ? `word list (${st.match})` : 'word list'
  if (st.type === 'number') return 'number'
  if (st.type === 'position') return 'position'
  if (st.type === 'period') return 'date'
  if (st.type === 'ref') return 'link'
  return 'copied'
}

interface Pair { key: string; from: string[]; raw: Json[]; label: string; attribute: string; values: string[]; step: string; derived: boolean; vocabulary: string | null; confidence: number | null }

function pairs(steps: Step[]): Pair[] {
  const out = new Map<string, Pair>()
  for (const st of steps) {
    if (st.attribute.endsWith('_raw')) continue
    const key = `${st.from.join(',')}>${st.attribute}>${st.rule ?? ''}`
    const p = out.get(key)
    if (p) {
      if (st.value !== null && !p.values.includes(st.value)) p.values.push(st.value)
    } else {
      out.set(key, { key, from: st.from, raw: st.raw, label: st.label, attribute: st.attribute, values: st.value === null ? [] : [st.value], step: stepLabel(st), derived: st.origin === 'derived', vocabulary: st.vocabulary, confidence: st.confidence })
    }
  }
  return [...out.values()]
}

function RecordFlow({ h }: { h: Harmonised }) {
  const [view, setView] = useState('flow')
  return (
    <Tabs defaultValue="0" className="gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <TabsList className="max-w-full overflow-x-auto">
          {h.records.map((r, i) => <TabsTrigger key={r.key} value={String(i)}>{r.name ?? `Record ${i + 1}`}</TabsTrigger>)}
        </TabsList>
        <ToggleGroup type="single" variant="outline" size="sm" value={view} onValueChange={(v) => v && setView(v)} aria-label="View">
          <ToggleGroupItem value="flow">Flow</ToggleGroupItem>
          <ToggleGroupItem value="table">Table</ToggleGroupItem>
        </ToggleGroup>
      </div>
      {h.records.map((r, i) => {
        const ps = pairs(r.steps)
        return (
          <TabsContent key={r.key} value={String(i)} className="flex flex-col gap-4">
            <div className="hidden grid-cols-[1fr_9rem_1fr] gap-4 text-xs font-medium tracking-wide text-muted-foreground uppercase md:grid">
              <KindTag kind="source">The publisher's record</KindTag>
              <span className="text-center"><KindTag kind="rule">Step</KindTag></span>
              <KindTag kind="ontology">In the model</KindTag>
            </div>
            {view === 'flow' ? (
              <ol className="flex flex-col gap-2">
                {ps.map((p) => (
                  <li key={p.key} className="grid items-stretch gap-2 md:grid-cols-[1fr_9rem_1fr] md:gap-4">
                    <div className="flex min-w-0 flex-col gap-1 rounded-lg border-l-4 bg-muted/40 px-3 py-2" style={{ borderColor: 'var(--chart-1)' }}>
                      <span className="font-mono text-xs text-muted-foreground">{p.from.join(' + ') || 'constant'}</span>
                      <span className="text-sm break-words">{p.raw.map(show).join(' · ') || '—'}</span>
                    </div>
                    <div className="flex items-center justify-center gap-1 md:flex-col">
                      <span className="hidden h-px flex-1 bg-border md:block md:h-auto md:w-px" aria-hidden />
                      <span className="rounded-full px-2.5 py-0.5 text-center text-xs font-medium text-white" style={{ background: p.derived ? 'var(--chart-2)' : 'color-mix(in oklab, var(--chart-2) 55%, var(--muted-foreground))' }}>
                        {p.step}
                      </span>
                      <ArrowRightIcon className="size-4 text-muted-foreground max-md:rotate-90" aria-hidden />
                    </div>
                    <div className="flex min-w-0 flex-col gap-1 rounded-lg border-l-4 bg-muted/40 px-3 py-2" style={{ borderColor: 'var(--chart-5)' }}>
                      <span className="text-xs font-medium text-muted-foreground first-letter:uppercase">{p.label}</span>
                      {p.vocabulary ? (
                        <span className="flex flex-wrap gap-1">
                          {p.values.map((v) => (
                            <Badge key={v} variant="outline" asChild className="font-mono font-normal">
                              <Link to="/dossier/minetl/$slug" params={{ slug: termPage(p.vocabulary as string, v) }}>{v}</Link>
                            </Badge>
                          ))}
                        </span>
                      ) : (
                        <span className="text-sm font-medium break-words">{p.values.join(' · ') || '—'}</span>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <div className="rounded-xl border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Publisher's column</TableHead>
                      <TableHead>Value</TableHead>
                      <TableHead>Step</TableHead>
                      <TableHead>Field in the model</TableHead>
                      <TableHead>Result</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {ps.map((p) => (
                      <TableRow key={p.key}>
                        <TableCell className="font-mono text-xs">{p.from.join(' + ')}</TableCell>
                        <TableCell className="max-w-64 whitespace-normal break-words">{p.raw.map(show).join(' · ')}</TableCell>
                        <TableCell>{p.step}</TableCell>
                        <TableCell className="first-letter:uppercase">{p.label}</TableCell>
                        <TableCell className="max-w-64 whitespace-normal break-words font-medium">{p.values.join(', ')}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            {r.unused.length ? (
              <p className="text-sm text-muted-foreground">
                Kept as published, not translated: <span className="font-mono text-xs">{r.unused.join(', ')}</span>
              </p>
            ) : null}
          </TabsContent>
        )
      })}
    </Tabs>
  )
}

function RuleCard({ r, def }: { r: Harmonised['rules'][number]; def?: Rule }) {
  const out = def ? (Array.isArray(def.output) ? def.output : [def.output]) : [...new Set(r.examples.map((e) => e.attribute))]
  const inputs = [...new Set(r.examples.map((e) => e.from).filter(Boolean))] as string[]
  return (
    <Card style={{ borderTop: '3px solid var(--chart-2)' }}>
      <CardHeader>
        <KindTag kind="rule">Rule · {def?.kind ?? 'derivation'}</KindTag>
        <CardTitle className="pt-1 text-lg first-letter:uppercase">{r.id.replace(/_v\d+$/, '').replaceAll('_', ' ')}</CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-1.5">
          {inputs.map((i) => <Badge key={i} variant="outline" className="font-mono font-normal" style={{ borderColor: 'var(--chart-1)' }}>{i}</Badge>)}
          <ArrowRightIcon className="size-3.5" aria-hidden />
          {out.map((o) => <Badge key={o} variant="outline" className="font-normal" style={{ borderColor: 'var(--chart-5)' }}>{o.replaceAll('_', ' ')}</Badge>)}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <ul className="flex flex-col gap-2">
          {r.examples.map((e, i) => (
            <li key={i} className="grid grid-cols-[1fr_auto_auto] items-center gap-3 rounded-lg bg-muted/40 px-3 py-2 text-sm">
              <span className="truncate font-mono text-xs" title={show(e.raw)}>{show(e.raw)}</span>
              <ArrowRightIcon className="size-3.5 text-muted-foreground" aria-hidden />
              <span className="font-medium whitespace-nowrap">{e.attribute.replaceAll('_', ' ')}: {e.value}</span>
            </li>
          ))}
        </ul>
        <div className="flex flex-col gap-1.5">
          <div className="flex justify-between text-xs text-muted-foreground"><span>{fmt(r.statements)} values from this source</span><span>confidence {Math.round(r.confidence * 100)}%</span></div>
          <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden><div className="h-full rounded-full" style={{ width: `${r.confidence * 100}%`, background: 'var(--chart-2)' }} /></div>
        </div>
      </CardContent>
    </Card>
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
