// Every table of the live edition, as its edition card lists it: generated, so a new table appears with no code change.
import { Link } from '@tanstack/react-router'
import type { ColumnDef } from '@tanstack/react-table'
import { DataTable } from '@/components/data-table'
import type { EditionTable } from '@/lib/edition'
import { IdError, slug } from '@/lib/ids'

const fmt = (n: number | null) => (n === null ? '—' : n.toLocaleString('en'))
const slugOf = (urn: string) => { try { return slug(urn) } catch (e) { if (e instanceof IdError) return null; throw e } }

const columns: ColumnDef<EditionTable>[] = [
  {
    id: 'table', header: 'Table', accessorKey: 'title',
    cell: ({ row: { original: t } }) => {
      const s = slugOf(t.urn)
      return s ? <Link to="/dossier/minetl/$slug" params={{ slug: s }} className="font-mono text-sm break-all underline-offset-4 hover:underline">{t.title}</Link> : <span className="font-mono text-sm">{t.title}</span>
    },
  },
  { id: 'dataset', header: 'Dataset', accessorKey: 'dataset' },
  { id: 'rows', header: 'Rows', accessorKey: 'rows', cell: ({ row }) => <span className="tabular-nums">{fmt(row.original.rows)}</span> },
  { id: 'columns', header: 'Columns', accessorKey: 'columns', cell: ({ row }) => <span className="tabular-nums">{fmt(row.original.columns)}</span> },
]

export function EditionTables({ tables }: { tables: EditionTable[] }) {
  return <DataTable columns={columns} data={tables} />
}
