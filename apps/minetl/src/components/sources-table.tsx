// The sources catalogue: TanStack Table with grouping (current work, then country, then region), faceted filters
// and a global search. Scales to hundreds of rows: large catalogues start with only the current work expanded.
import { useMemo, useState } from 'react'
import { Link } from '@tanstack/react-router'
import {
  type ColumnDef,
  type ExpandedState,
  type FilterFn,
  flexRender,
  getCoreRowModel,
  getExpandedRowModel,
  getFacetedUniqueValues,
  getFilteredRowModel,
  getGroupedRowModel,
  getSortedRowModel,
  useReactTable,
} from '@tanstack/react-table'
import { ChevronRightIcon } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { STATUS_LABEL, STATUS_ORDER, StatusDot, StatusLabel } from '@/components/status'
import { sourceSplat } from '@/lib/links'
import type { Status } from '@/lib/manifest'
import type { SourceRow } from '@/lib/types'
import { cn } from '@/lib/utils'

const ACTIVE: Status[] = ['live', 'in_progress', 'failed']
const CURRENT = 'Current work'
const EXPAND_ALL_BELOW = 80

type Row = SourceRow & { group: string; region: string }

const equals: FilterFn<Row> = (row, id, value) => value === undefined || value === 'all' || row.getValue(id) === value

const columns: ColumnDef<Row>[] = [
  // Group keys: "0|Current work" sorts before "1|<country>"; the prefix is never shown.
  { id: 'group', accessorFn: (r) => r.group, enableHiding: true },
  { id: 'region', accessorFn: (r) => r.region, enableHiding: true },
  {
    id: 'name',
    header: 'Source',
    accessorFn: (r) => `${r.name} ${r.id} ${r.publisher}`,
    cell: ({ row }) => (
      <div className="flex min-w-0 flex-col gap-0.5">
        <Link to="/dossier/minetl/sources/$" params={{ _splat: sourceSplat(row.original.id) }} className="font-medium underline-offset-4 hover:underline">
          {row.original.name}
        </Link>
        <span className="font-mono text-xs text-muted-foreground">{row.original.id}</span>
      </div>
    ),
  },
  { id: 'publisher', header: 'Publisher', accessorKey: 'publisher', meta: { className: 'max-md:hidden', cellClassName: 'whitespace-normal text-muted-foreground' } },
  { id: 'protocol', header: 'Protocol', accessorKey: 'protocol', meta: { className: 'max-lg:hidden', cellClassName: 'font-mono text-xs' } },
  { id: 'licence', header: 'Licence', accessorKey: 'licence', filterFn: equals, meta: { className: 'max-md:hidden whitespace-nowrap' } },
  { id: 'role', accessorKey: 'role', filterFn: equals },
  { id: 'country', accessorKey: 'country_name', filterFn: equals },
  {
    id: 'status',
    header: 'Status',
    accessorKey: 'status',
    filterFn: equals,
    sortingFn: (a, b) => STATUS_ORDER[a.original.status] - STATUS_ORDER[b.original.status] || a.original.name.localeCompare(b.original.name),
    cell: ({ row }) => <StatusLabel status={row.original.status} />,
  },
]

declare module '@tanstack/react-table' {
  interface ColumnMeta<TData, TValue> {
    /** On the header and the cells. */
    className?: string
    /** On the cells only. */
    cellClassName?: string
  }
}

const label = (group: string) => group.slice(2)

export function SourcesTable({ sources }: { sources: SourceRow[] }) {
  const data = useMemo<Row[]>(
    () => sources.map((s) => ({
      ...s,
      group: ACTIVE.includes(s.status) ? `0|${CURRENT}` : `1|${s.country_name}`,
      region: s.admin1_name ?? 'National',
    })),
    [sources],
  )
  const [expanded, setExpanded] = useState<ExpandedState>(() => (sources.length < EXPAND_ALL_BELOW ? true : { [`group:0|${CURRENT}`]: true }))
  const [globalFilter, setGlobalFilter] = useState('')
  const table = useReactTable({
    data,
    columns,
    state: { expanded, globalFilter, columnVisibility: { group: false, region: false, role: false, country: false } },
    initialState: { grouping: ['group', 'region'], sorting: [{ id: 'group', desc: false }, { id: 'region', desc: false }, { id: 'status', desc: false }] },
    onExpandedChange: setExpanded,
    onGlobalFilterChange: setGlobalFilter,
    globalFilterFn: 'includesString',
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getFacetedUniqueValues: getFacetedUniqueValues(),
    getGroupedRowModel: getGroupedRowModel(),
    getExpandedRowModel: getExpandedRowModel(),
    getSortedRowModel: getSortedRowModel(),
    autoResetExpanded: false,
    groupedColumnMode: false,
  })

  const facet = (id: string) => [...new Set(sources.map((s) => String((s as unknown as Record<string, unknown>)[id] ?? '')))].filter(Boolean).sort()
  const leafColumns = table.getVisibleLeafColumns()
  const shown = table.getFilteredRowModel().flatRows.filter((r) => !r.getIsGrouped()).length

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          type="search"
          value={globalFilter}
          onChange={(e) => setGlobalFilter(e.target.value)}
          placeholder="Search sources and publishers"
          aria-label="Search sources and publishers"
          className="w-full sm:w-72"
        />
        <Facet label="Status" column="status" options={(['live', 'in_progress', 'failed', 'planned'] as Status[]).filter((s) => sources.some((x) => x.status === s)).map((s) => [s, STATUS_LABEL[s]])} table={table} />
        <Facet label="Country" column="country" options={facet('country_name').map((c) => [c, c])} table={table} />
        <Facet label="Role" column="role" options={facet('role').map((r) => [r, r === 'primary' ? 'Primary' : 'Enrichment'])} table={table} />
        <Facet label="Licence" column="licence" options={facet('licence').map((l) => [l, l])} table={table} />
        <span className="text-sm text-muted-foreground sm:ml-auto" aria-live="polite">
          {shown === sources.length ? `${sources.length} sources` : `${shown} of ${sources.length}`}
        </span>
      </div>
      <div className="rounded-md border">
        <Table>
          <TableHeader>
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id}>
                {hg.headers.map((h) => (
                  <TableHead key={h.id} className={h.column.columnDef.meta?.className}>
                    {flexRender(h.column.columnDef.header, h.getContext())}
                  </TableHead>
                ))}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.map((row) => {
              if (row.getIsGrouped()) {
                const top = row.groupingColumnId === 'group'
                const value = String(row.groupingValue)
                return (
                  <TableRow key={row.id} className={cn(top ? 'bg-muted/60 hover:bg-muted/60' : 'bg-muted/25 hover:bg-muted/25')}>
                    <TableCell colSpan={leafColumns.length} className="py-1.5">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={row.getToggleExpandedHandler()}
                        aria-expanded={row.getIsExpanded()}
                        className={cn('h-7 gap-1.5 px-1.5', !top && 'ml-5 font-normal')}
                      >
                        <ChevronRightIcon data-icon="inline-start" className={cn('transition-transform', row.getIsExpanded() && 'rotate-90')} />
                        {top ? label(value) : value}
                        <Badge variant="secondary" className="ml-1 tabular-nums">{row.getLeafRows().filter((r) => !r.getIsGrouped()).length}</Badge>
                      </Button>
                    </TableCell>
                  </TableRow>
                )
              }
              return (
                <TableRow key={row.id}>
                  {row.getVisibleCells().map((cell) => (
                    <TableCell key={cell.id} className={cn('align-top', cell.column.id === 'name' && 'pl-8 whitespace-normal md:pl-12', cell.column.columnDef.meta?.className, cell.column.columnDef.meta?.cellClassName)}>
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </TableCell>
                  ))}
                </TableRow>
              )
            })}
            {table.getRowModel().rows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={leafColumns.length} className="h-24 text-center text-muted-foreground">No source matches.</TableCell>
              </TableRow>
            ) : null}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}

function Facet({ label, column, options, table }: { label: string; column: string; options: [string, string][]; table: ReturnType<typeof useReactTable<Row>> }) {
  if (options.length < 2) return null
  const col = table.getColumn(column)
  const value = (col?.getFilterValue() as string | undefined) ?? 'all'
  return (
    <Select value={value} onValueChange={(v) => col?.setFilterValue(v === 'all' ? undefined : v)}>
      <SelectTrigger size="sm" aria-label={label} className="min-w-32">
        <SelectValue placeholder={label}>{value === 'all' ? label : (options.find(([v]) => v === value)?.[1] ?? value)}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        <SelectGroup>
          <SelectItem value="all">{`All ${label.toLowerCase()}`}</SelectItem>
          {options.map(([v, l]) => (
            <SelectItem key={v} value={v}>{l}</SelectItem>
          ))}
        </SelectGroup>
      </SelectContent>
    </Select>
  )
}

/** Sources per country as one bar each, split by status; the counts are printed beside it. */
export function CountrySummary({ sources }: { sources: SourceRow[] }) {
  const byCountry = useMemo(() => {
    const m = new Map<string, Record<Status, number>>()
    for (const s of sources) {
      const c = m.get(s.country_name) ?? { live: 0, in_progress: 0, failed: 0, planned: 0 }
      c[s.status]++
      m.set(s.country_name, c)
    }
    return [...m.entries()].map(([name, c]) => ({ name, c, total: c.live + c.in_progress + c.failed + c.planned })).sort((a, b) => b.total - a.total)
  }, [sources])
  const max = Math.max(1, ...byCountry.map((x) => x.total))
  const order: Status[] = ['live', 'in_progress', 'failed', 'planned']
  const fill: Record<Status, string> = { live: 'bg-status-live', in_progress: 'bg-status-progress', failed: 'bg-status-failed', planned: 'bg-chart-1' }
  return (
    <ul className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2" aria-label="Sources by country">
      {byCountry.slice(0, 12).map(({ name, c, total }) => (
        <li key={name} className="grid grid-cols-[8rem_1fr_auto] items-center gap-3">
          <span className="truncate">{name}</span>
          <span className="flex h-2 gap-0.5" style={{ width: `${(total / max) * 100}%` }} aria-hidden>
            {order.filter((s) => c[s] > 0).map((s) => (
              <span key={s} className={cn('h-full rounded-full', fill[s])} style={{ flexGrow: c[s] }} title={`${STATUS_LABEL[s]}: ${c[s]}`} />
            ))}
          </span>
          <span className="tabular-nums text-muted-foreground">
            {total}
            {c.in_progress + c.live > 0 ? <span className="sr-only">, {c.live} live and {c.in_progress} in progress</span> : null}
          </span>
        </li>
      ))}
      <li className="col-span-full flex flex-wrap gap-4 pt-1 text-xs text-muted-foreground" aria-hidden>
        {order.filter((s) => byCountry.some((x) => x.c[s] > 0)).map((s) => (
          <span key={s} className="inline-flex items-center gap-1.5">
            {s === 'planned' ? <span className="inline-block size-2 rounded-full bg-chart-1" /> : <StatusDot status={s} />}
            {STATUS_LABEL[s]}
          </span>
        ))}
      </li>
    </ul>
  )
}
