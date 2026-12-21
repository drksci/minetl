// The shadcn data-table pattern: TanStack Table rendered with shadcn's Table, with an optional search box.
import { type ReactNode, useState } from 'react'
import { type ColumnDef, flexRender, getCoreRowModel, getFilteredRowModel, getSortedRowModel, type SortingState, useReactTable } from '@tanstack/react-table'
import { ArrowUpDownIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'

export function DataTable<T>({ columns, data, search, rowId, toolbar, empty = 'Nothing matches.', noun = 'rows' }: {
  columns: ColumnDef<T, any>[]
  data: T[]
  search?: string
  rowId?: (row: T) => string
  toolbar?: ReactNode
  empty?: string
  /** What a row is, for the count: terms, columns, fields. */
  noun?: string
}) {
  const [globalFilter, setGlobalFilter] = useState('')
  const [sorting, setSorting] = useState<SortingState>([])
  const table = useReactTable({
    data,
    columns,
    state: { globalFilter, sorting },
    onGlobalFilterChange: setGlobalFilter,
    onSortingChange: setSorting,
    globalFilterFn: 'includesString',
    getRowId: rowId,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
  })
  const shown = table.getRowModel().rows.length
  return (
    <div className="flex flex-col gap-3">
      {search || toolbar ? (
        <div className="flex flex-wrap items-center gap-2">
          {search ? <Input type="search" value={globalFilter} onChange={(e) => setGlobalFilter(e.target.value)} placeholder={search} aria-label={search} className="w-full sm:w-72" /> : null}
          {toolbar}
          <span className="text-sm text-muted-foreground sm:ml-auto" aria-live="polite">{shown === data.length ? `${data.length} ${noun}` : `${shown} of ${data.length} ${noun}`}</span>
        </div>
      ) : null}
      <div className="rounded-md border">
        <Table>
          <TableHeader>
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id}>
                {hg.headers.map((h) => (
                  <TableHead key={h.id} className={h.column.columnDef.meta?.className}>
                    {h.column.getCanSort() && h.column.columnDef.enableSorting ? (
                      <Button variant="ghost" size="sm" className="-ml-2 h-7 px-2" onClick={h.column.getToggleSortingHandler()}>
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        <ArrowUpDownIcon data-icon="inline-end" />
                      </Button>
                    ) : (
                      flexRender(h.column.columnDef.header, h.getContext())
                    )}
                  </TableHead>
                ))}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.map((row) => (
              <TableRow key={row.id} id={rowId ? row.id : undefined} className="scroll-mt-20 target:bg-muted">
                {row.getVisibleCells().map((cell) => (
                  <TableCell key={cell.id} className={cn('align-top', cell.column.columnDef.meta?.className, cell.column.columnDef.meta?.cellClassName)}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
            ))}
            {shown === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length} className="h-20 text-center text-muted-foreground">{empty}</TableCell>
              </TableRow>
            ) : null}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}
