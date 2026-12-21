import type { ReactNode } from 'react'
import { createFileRoute, Link, notFound } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { Badge } from '@/components/ui/badge'
import { EnumChips, ProvenanceChips } from '@/components/chips'
import { DataTable } from '@/components/data-table'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell, Section } from '@/components/section'
import { StatusLabel } from '@/components/status'
import { getTable } from '@/lib/content.functions'
import { attributeAnchor, sourceSplat } from '@/lib/links'
import type { Column } from '@/lib/types'

export const Route = createFileRoute('/dossier/minetl/tables/$')({
  loader: async ({ params }) => {
    const t = await getTable({ data: params._splat ?? '' })
    if (!t) throw notFound()
    return t
  },
  head: ({ loaderData }) => ({ meta: loaderData ? [{ title: `${loaderData.id} · minetl table` }, { name: 'description', content: loaderData.about }] : [] }),
  component: TablePage,
})

const fmt = (n: number) => n.toLocaleString('en')
const range = (r: Column['range']) => (!r ? null : r[0] !== null && r[1] !== null ? `${r[0]} to ${r[1]}` : r[0] !== null ? `from ${r[0]}` : `up to ${r[1]}`)

const materialised: ColumnDef<Column>[] = [
  {
    id: 'name',
    header: 'Column',
    accessorFn: (c) => `${c.name} ${c.label ?? ''} ${c.attribute ?? ''}`,
    cell: ({ row: { original: c } }) => (
      <div className="flex flex-col gap-0.5">
        <span className="font-mono text-sm">{c.name}</span>
        {c.label ? <span className="text-xs text-muted-foreground">{c.label}</span> : null}
      </div>
    ),
  },
  { id: 'type', header: 'Type', accessorFn: (c) => c.type ?? '', cell: ({ getValue }) => <span className="font-mono text-xs">{String(getValue())}</span> },
  {
    id: 'constraints',
    header: 'Constraints',
    meta: { className: 'max-md:hidden', cellClassName: 'whitespace-normal' },
    cell: ({ row: { original: c } }) => (
      <div className="flex flex-wrap gap-1 text-xs">
        {c.role === 'key' ? <Badge variant="default">key, required</Badge> : null}
        {c.role === 'raw' ? <Badge variant="outline">publisher's text</Badge> : null}
        {c.role === 'meta' ? <Badge variant="outline">bookkeeping</Badge> : null}
        {c.unit ? <Badge variant="secondary">unit {c.unit}</Badge> : null}
        {c.unknown_value ? <Badge variant="secondary">unknown = {c.unknown_value}</Badge> : null}
      </div>
    ),
  },
  {
    id: 'values',
    header: 'Values',
    meta: { cellClassName: 'whitespace-normal min-w-48' },
    cell: ({ row: { original: c } }) =>
      c.vocabulary && c.enum ? <EnumChips vocabulary={c.vocabulary} values={c.enum} max={5} /> : range(c.range) ? <span className="font-mono text-xs">{range(c.range)}</span> : null,
  },
  {
    id: 'checks',
    header: 'Validation',
    meta: { className: 'max-lg:hidden', cellClassName: 'whitespace-normal' },
    cell: ({ row: { original: c } }) => (c.checks?.length ? <Link to="/dossier/minetl/ontology" hash={`check-${c.checks[0]}`} className="font-mono text-xs underline underline-offset-4">{c.checks.join(', ')}</Link> : null),
  },
  { id: 'provenance', header: 'Provenance', meta: { className: 'max-lg:hidden' }, cell: ({ row: { original: c } }) => <ProvenanceChips codes={c.provenance ?? []} /> },
  {
    id: 'attribute',
    header: 'Attribute',
    meta: { className: 'max-sm:hidden' },
    cell: ({ row: { original: c } }) =>
      c.attribute && c.entity ? (
        <Link to="/dossier/minetl/ontology" hash={attributeAnchor(c.entity, c.attribute)} className="font-mono text-xs underline underline-offset-4">{`${c.entity}.${c.attribute}`}</Link>
      ) : null,
  },
]

const raw: ColumnDef<Column>[] = [
  { id: 'name', header: 'Column', accessorKey: 'name', cell: ({ getValue }) => <span className="font-mono text-sm">{String(getValue())}</span> },
  { id: 'type', header: 'Type', accessorFn: (c) => c.type ?? '', cell: ({ getValue }) => <span className="font-mono text-xs">{String(getValue())}</span> },
  {
    id: 'role',
    header: 'Kept as',
    cell: ({ row: { original: c } }) => (c.role === 'meta' ? <Badge variant="outline">fetch bookkeeping</Badge> : <Badge variant="secondary">publisher's value</Badge>),
  },
  {
    id: 'maps_to',
    header: 'Harmonised as',
    accessorFn: (c) => (c.maps_to ?? []).join(' '),
    meta: { cellClassName: 'whitespace-normal' },
    cell: ({ row: { original: c } }) => (c.maps_to?.length ? <span className="font-mono text-xs">{c.maps_to.join(', ')}</span> : <span className="text-muted-foreground">kept only</span>),
  },
]

function TablePage() {
  const t = Route.useLoaderData()
  const isRaw = t.kind === 'raw'
  return (
    <PageShell>
      <PageHeader
        crumbs={[{ label: 'minetl', to: '/dossier/minetl' }, { label: 'Tables', to: '/dossier/minetl', hash: 'datasets' }, { label: t.id }]}
        title={t.title}
        urn={t.urn}
      >
        <p className="max-w-2xl text-lg text-muted-foreground">{t.about}</p>
        <Facts
          items={[
            ['Dataset', <a key="d" href={`https://huggingface.co/datasets/drksci/${t.dataset === 'registry' ? 'minetl' : 'minetl-sources'}`} className="font-mono text-xs underline underline-offset-4">{t.dataset === 'registry' ? 'drksci/minetl' : 'drksci/minetl-sources'}</a>],
            ['Kind', <Badge key="k" variant={isRaw ? 'outline' : 'secondary'}>{t.kind}</Badge>],
            ['Status', <StatusLabel key="s" status={t.status} />],
            ['Columns', t.columns],
            ['Rows', t.local_rows === null ? 'none yet' : `${fmt(t.local_rows)} in AMA's last import, not yet published`],
            ...(t.source ? [['Source', <Link key="src" to="/dossier/minetl/sources/$" params={{ _splat: sourceSplat(t.source) }} className="font-mono text-xs underline underline-offset-4">{t.source}</Link>] as [string, ReactNode]] : []),
          ]}
        />
      </PageHeader>
      <Section title="Schema" lead={isRaw ? 'The columns as the publisher serves them, and where each goes in the harmonised table.' : 'Each column with its type, constraints, allowed values, validation, allowed provenance and the ontology attribute it carries. Every attribute column has three companions, <column>__provenance, __confidence and __basis.'}>
        <DataTable noun="columns" columns={isRaw ? raw : materialised} data={t.column_list} search="Search columns" rowId={(c) => c.name} />
      </Section>
    </PageShell>
  )
}
