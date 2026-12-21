// The page of anything the live edition publishes a card for and the bundled catalogue does not know: a new
// source, table, dataset, enrichment or edition. One generic rendering of the card's parts (ARCHITECTURE.md
// section 12), in its order, so a new kind of thing needs no new page.
import { Link } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { ExternalLinkIcon } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DataTable } from '@/components/data-table'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell, Section } from '@/components/section'
import type { Card, CardColumn, CardTable } from '@/lib/card'
import { IdError, slug } from '@/lib/ids'
import type { ElementKind } from '@/lib/kinds'

const KINDS: Record<string, ElementKind> = { source: 'source', dataset: 'dataset', table: 'table', vocabulary: 'vocabulary', term: 'term' }
const fmt = (n: number | null) => (n === null ? '—' : n.toLocaleString('en'))

function slugOf(urn: string): string | null {
  try { return slug(urn) } catch (e) { if (e instanceof IdError) return null; throw e }
}

const tableColumns: ColumnDef<CardTable>[] = [
  {
    id: 'table', header: 'Table', accessorKey: 'urn',
    cell: ({ row: { original: t } }) => {
      const s = slugOf(t.urn)
      const name = t.urn.split(':').slice(3).join(':')
      return s ? <Link to="/dossier/minetl/$slug" params={{ slug: s }} className="font-mono text-sm break-all underline-offset-4 hover:underline">{name}</Link> : <span className="font-mono text-sm">{name}</span>
    },
  },
  { id: 'rows', header: 'Rows', accessorKey: 'rows', cell: ({ row }) => <span className="tabular-nums">{fmt(row.original.rows)}</span> },
  { id: 'columns', header: 'Columns', accessorKey: 'columns', cell: ({ row }) => <span className="tabular-nums">{fmt(row.original.columns)}</span> },
]

const columnColumns: ColumnDef<CardColumn>[] = [
  { id: 'name', header: 'Column', accessorKey: 'name', cell: ({ row }) => <code className="font-mono text-sm">{row.original.name}</code> },
  { id: 'type', header: 'Type', accessorKey: 'type', cell: ({ row }) => <span className="font-mono text-xs text-muted-foreground">{row.original.type}</span> },
  { id: 'description', header: 'Meaning', accessorKey: 'description', cell: ({ row }) => <span className="whitespace-normal">{row.original.description || '—'}</span> },
]

export function CardPage({ c }: { c: Card }) {
  const hub = c.links.find((l) => l.url.startsWith('https://huggingface.co/'))
  return (
    <PageShell>
      <PageHeader
        kind={KINDS[c.kind] ?? 'dataset'}
        eyebrow={c.kind}
        crumbs={[{ label: 'This edition', hash: 'edition' }, { label: c.title }]}
        title={c.title}
        urn={c.urn}
        aside={hub ? <Button asChild variant="outline"><a href={hub.url} rel="noreferrer">{hub.label} <ExternalLinkIcon data-icon="inline-end" /></a></Button> : undefined}
      >
        {c.summary ? <p className="max-w-2xl text-lg text-muted-foreground">{c.summary}</p> : null}
        <Facts
          items={[
            ...(c.status ? [['Status', <Badge key="s" variant="secondary">{c.status}</Badge>] as [string, React.ReactNode]] : []),
            ...(c.edition ? [['Edition', c.edition] as [string, React.ReactNode]] : []),
            ...(c.data_version ? [['Data version', c.data_version] as [string, React.ReactNode]] : []),
            ...c.facts.map((f) => [f.label, f.value] as [string, React.ReactNode]),
          ]}
        />
      </PageHeader>

      {c.tables.length ? (
        <Section id="tables" title="Tables" lead={`${c.tables.length} in this edition.`}>
          <DataTable columns={tableColumns} data={c.tables} />
        </Section>
      ) : null}

      {c.columns.length ? (
        <Section id="columns" title="Columns" lead={`${c.columns.length} columns, as published.`}>
          <DataTable columns={columnColumns} data={c.columns} />
        </Section>
      ) : null}

      {c.changelog.length ? (
        <Section id="changes" title="Changes" lead="Newest first.">
          <ul className="flex flex-col gap-4">
            {c.changelog.map((ch) => (
              <li key={ch.edition} className="flex flex-col gap-1 border-l-2 pl-4">
                <p className="font-medium">{ch.edition}{ch.date ? ` · ${ch.date}` : ''}{ch.data_version ? ` · data version ${ch.data_version}` : ''}{ch.held ? ' · held' : ''}</p>
                {ch.lines.map((l, i) => <p key={i} className="text-sm text-muted-foreground">{l}</p>)}
                {ch.notes ? <p className="text-sm">{ch.notes}</p> : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      {c.licences.length ? (
        <Section id="licences" title="Licence and attribution">
          <ul className="flex flex-col gap-3 text-sm">
            {c.licences.map((l) => (
              <li key={`${l.source}-${l.licence}`}><span className="font-medium">{l.licence}</span> · {l.publisher}{l.attribution ? <span className="block text-muted-foreground">{l.attribution}</span> : null}</li>
            ))}
          </ul>
        </Section>
      ) : null}

      {c.links.length ? (
        <Section id="links" title="Links">
          <ul className="flex flex-wrap gap-3">
            {c.links.map((l) => <li key={l.url}><Button asChild variant="outline" size="sm"><a href={l.url} rel="noreferrer">{l.label} <ExternalLinkIcon data-icon="inline-end" /></a></Button></li>)}
          </ul>
        </Section>
      ) : null}
    </PageShell>
  )
}
