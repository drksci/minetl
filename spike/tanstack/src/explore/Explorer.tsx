import { useEffect, useMemo, useRef, useState } from 'react'
import { getRouteApi } from '@tanstack/react-router'
import { columnSizingFeature, createColumnHelper, tableFeatures, useTable } from '@tanstack/react-table'
import { useVirtualizer } from '@tanstack/react-virtual'

const route = getRouteApi('/dossier-ama-explore')
type Loaded = { n: number; ids: string[]; names: string[]; cols: { status: Uint8Array; admin1: Uint8Array; year: Uint16Array; ncom: Uint8Array }; meta: any; ms: any }

// v9: column sizing is an opt-in feature (getSize is not in the core)
const features = tableFeatures({ columnSizingFeature })
const helper = createColumnHelper<typeof features, number>()

let worker: Worker | null = null
function engine() {
  if (!worker) worker = new Worker(new URL('./engine.worker.ts', import.meta.url), { type: 'module' })
  return worker
}

export default function Explorer() {
  const search = route.useSearch()
  const navigate = route.useNavigate()
  const [X, setX] = useState<Loaded | null>(null)
  const [rows, setRows] = useState<number[]>([])
  const [tableMs, setTableMs] = useState<number | null>(null)

  useEffect(() => {
    const w = engine()
    w.onmessage = ({ data: m }) => {
      if (m.type === 'loaded') { document.body.dataset.engineMs = String(m.ms.total); setX(m) }
      if (m.type === 'result') { document.body.dataset.queryMs = String(m.ms); setRows(Array.from(m.rows)) }
    }
    w.postMessage({ type: 'load', url: new URL('dossier-ama-assets/data/explore/all.json', location.href).href })
  }, [])
  useEffect(() => { if (X) engine().postMessage({ type: 'query', a1: search.a1 ?? [], st: search.st ?? [] }) }, [X, search.a1?.join(), search.st?.join()])

  const columns = useMemo(() => X ? helper.columns([
    helper.accessor((i) => X.names[i] || '(unnamed)', { id: 'name', header: 'Name', size: 360 }),
    helper.accessor((i) => X.meta.status.labels[X.cols.status[i]], { id: 'status', header: 'Status', size: 160 }),
    helper.accessor((i) => X.meta.admin1.names[X.cols.admin1[i]] ?? '—', { id: 'region', header: 'Region', size: 200 }),
    helper.accessor((i) => X.cols.year[i] || '', { id: 'year', header: 'Year', size: 70 }),
    helper.accessor((i) => X.cols.ncom[i], { id: 'ncom', header: 'Commodities', size: 110 }),
  ]) : [], [X])

  const t0 = performance.now()
  const table = useTable({ features, columns, data: rows, getRowId: (i) => String(i) })
  const tableRows = table.getRowModel().rows
  const tBuild = performance.now() - t0
  useEffect(() => { if (rows.length) { setTableMs(Math.round(tBuild)); document.body.dataset.tableMs = String(Math.round(tBuild)) } }, [rows])

  const scrollRef = useRef<HTMLDivElement>(null)
  const v = useVirtualizer({ count: tableRows.length, getScrollElement: () => scrollRef.current, estimateSize: () => 32, overscan: 10 })

  useEffect(() => {
    if (tableRows.length && !document.body.dataset.firstRowMs) {
      requestAnimationFrame(() => { document.body.dataset.firstRowMs = String(Math.round(performance.now())) })
    }
  }, [tableRows.length])

  const regions: string[] = X ? X.meta.admin1.values.filter(Boolean) : []
  return (
    <main style={{ maxWidth: 'none' }}>
      <header style={{ display: 'flex', gap: 12, alignItems: 'baseline', flexWrap: 'wrap' }}>
        <a href="/dossier-ama">Atlas</a>
        <strong>{X ? `${rows.length.toLocaleString('en-AU')} of ${X.n.toLocaleString('en-AU')} sites` : 'Digging up…'}</strong>
        <select aria-label="Region" value={search.a1?.[0] ?? ''} onChange={(e) => navigate({ search: (s) => ({ ...s, a1: e.target.value ? [e.target.value] : undefined }) })}>
          <option value="">All regions</option>
          {regions.map((c, k) => <option key={c} value={c}>{X!.meta.admin1.names[k]}</option>)}
        </select>
        <small>table model {tableMs ?? '…'} ms</small>
      </header>
      <div role="table" style={{ fontVariantNumeric: 'tabular-nums' }}>
        <div role="row" style={{ display: 'flex', fontWeight: 600, borderBottom: '1px solid #8884' }}>
          {table.getHeaderGroups()[0]?.headers.map((h) => <div role="columnheader" key={h.id} style={{ width: h.column.getSize(), padding: '4px 6px' }}><table.FlexRender header={h} /></div>)}
        </div>
        <div ref={scrollRef} style={{ height: 'calc(100vh - 110px)', overflow: 'auto' }}>
          <div style={{ height: v.getTotalSize(), position: 'relative' }}>
            {v.getVirtualItems().map((it) => {
              const row = tableRows[it.index]
              return (
                <div role="row" data-row key={row.id} style={{ position: 'absolute', top: 0, transform: `translateY(${it.start}px)`, display: 'flex', height: 32, alignItems: 'center' }}>
                  {row.getAllCells().map((cell) => <div role="cell" key={cell.id} style={{ width: cell.column.getSize(), padding: '0 6px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}><table.FlexRender cell={cell} /></div>)}
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </main>
  )
}
