import { Link } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { ExternalLinkIcon } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DataTable } from '@/components/data-table'
import { Facts, PageHeader } from '@/components/page-header'
import { PageShell, Section } from '@/components/section'
import { StatusLabel, STATUS_ORDER } from '@/components/status'
import { page } from '@/lib/links'
import type { DatasetDoc, TableRow } from '@/lib/types'

const columns: ColumnDef<TableRow>[] = [
  {
    id: 'table',
    header: 'Table',
    accessorFn: (t) => `${t.id} ${t.title}`,
    cell: ({ row: { original: t } }) => (
      <div className="flex flex-col gap-0.5 whitespace-normal">
        <Link to="/dossier/minetl/$slug" params={{ slug: page(t.urn) }} className="font-mono text-sm break-all underline-offset-4 hover:underline">{t.id}</Link>
        <span className="text-xs text-muted-foreground">{t.title}</span>
      </div>
    ),
  },
  { id: 'kind', header: 'Kind', accessorKey: 'kind', cell: ({ row }) => <Badge variant={row.original.kind === 'raw' ? 'outline' : 'secondary'}>{row.original.kind}</Badge> },
  { id: 'columns', header: 'Columns', accessorKey: 'columns', cell: ({ row }) => <span className="tabular-nums">{row.original.columns}</span> },
  {
    id: 'status',
    header: 'Status',
    accessorFn: (t) => STATUS_ORDER[t.status],
    enableSorting: true,
    cell: ({ row }) => <StatusLabel status={row.original.status} />,
  },
]

export function DatasetPage({ d }: { d: DatasetDoc }) {
  const tables = [...d.tables].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status])
  return (
    <PageShell>
      <PageHeader
        crumbs={[{ label: 'minetl', to: '/dossier/minetl' }, { label: 'Datasets', to: '/dossier/minetl', hash: 'datasets' }, { label: d.repo }]}
        title={d.title}
        urn={d.urn}
        aside={
          <Button asChild variant="outline">
            <a href={`https://huggingface.co/datasets/${d.repo}`} rel="noreferrer">On Hugging Face <ExternalLinkIcon data-icon="inline-end" /></a>
          </Button>
        }
      >
        <p className="max-w-2xl text-lg text-muted-foreground">{d.holds}</p>
        <Facts
          items={[
            ['Repository', <span key="r" className="font-mono text-xs">{d.repo}</span>],
            ['Kind', <Badge key="k" variant={d.kind === 'raw' ? 'outline' : 'secondary'}>{d.kind}</Badge>],
            ['Status', <StatusLabel key="s" status={d.status} />],
            ['Tables', tables.length.toLocaleString('en')],
          ]}
        />
      </PageHeader>
      <Section title="Tables" lead="Every table the dataset holds or will hold; those being built come first.">
        <DataTable noun="tables" columns={columns} data={tables} search="Search tables" rowId={(t) => page(t.urn)} />
      </Section>
    </PageShell>
  )
}
