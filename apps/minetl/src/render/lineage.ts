// The lineage figure, drawn from the manifest: publishers -> raw -> harmonised -> registry -> enrichment.
// Plain HTML (an ordered list), so it reads in order to assistive tech and reflows from a row to a column in CSS.
import type { Manifest, Status } from '../manifest'
import { html, type Safe } from './html'
import { STATUS } from './status'

interface Stage { title: string; phase: string | null; sub: string; meta: string; status: Status | null }

const plural = (n: number, one: string, many: string) => `${n.toLocaleString('en')} ${n === 1 ? one : many}`

export function stages(m: Manifest): Stage[] {
  const dataset = (kind: 'raw' | 'materialised') => m.datasets.find((d) => d.kind === kind)
  const n = m.sources.length
  const live = m.sources.filter((s) => s.status === 'live').length
  const countries = new Set(m.sources.map((s) => s.country)).size
  const harmonised: Status = live > 0 ? 'live' : m.sources.some((s) => s.status === 'in_progress') ? 'in_progress' : 'planned'
  return [
    { title: 'Publishers', phase: null, sub: 'Government agencies', meta: `${plural(n, 'source', 'sources')}, ${plural(countries, 'country', 'countries')}`, status: null },
    { title: 'Raw', phase: 'extract', sub: 'Each response kept as served', meta: dataset('raw')?.repo ?? 'drksci/minetl-sources', status: dataset('raw')?.status ?? 'planned' },
    { title: 'Harmonised', phase: 'transform', sub: 'Mapped to one ontology', meta: `${live} of ${n} sources`, status: harmonised },
    { title: 'Registry', phase: 'load', sub: 'One record per site', meta: dataset('materialised')?.repo ?? 'drksci/minetl', status: dataset('materialised')?.status ?? 'planned' },
    { title: 'Enrichment', phase: null, sub: 'Derived layers and joins', meta: 'After the registry', status: 'planned' },
  ]
}

export function lineage(m: Manifest): Safe {
  return html`<figure class="flow">
  <ol class="stages">${stages(m).map((s) => html`
    <li class="stage">
      <span class="node node-${s.status ?? 'source'}" aria-hidden="true"></span>
      <p class="phase">${s.phase ?? ''}</p>
      <h3>${s.title}</h3>
      <p class="stage-sub">${s.sub}</p>
      <p class="stage-meta"><span class="mono">${s.meta}</span>${s.status ? html`<span class="stage-status">${STATUS[s.status].label}</span>` : ''}</p>
    </li>`)}
  </ol>
  <figcaption>Raw is only ever added to. Every later stage is rebuilt from it, so any value can be traced to the bytes a publisher served.</figcaption>
</figure>`
}
