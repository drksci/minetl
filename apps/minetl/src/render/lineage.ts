// The lineage diagram, drawn from the manifest: publishers -> raw -> harmonised -> registry -> enrichment.
// Colours come from CSS classes over the --ds-* tokens, so light and dark follow prefers-color-scheme.
import type { Manifest, Status } from '../manifest'
import { html, type Safe } from './html'
import { STATUS } from './status'

interface Node { title: string; sub: string; status: Status | null; count?: string }

const W = 176, H = 92, GAP = 36, PAD = 12

function nodes(m: Manifest): Node[] {
  const dataset = (kind: 'raw' | 'materialised') => m.datasets.find((d) => d.kind === kind)?.status ?? 'planned'
  const live = m.sources.filter((s) => s.status === 'live').length
  return [
    { title: 'Publishers', sub: 'state and national agencies', status: null, count: `${m.sources.length} sources` },
    { title: 'Raw', sub: 'upstream bytes, immutable', status: dataset('raw'), count: 'minetl-sources' },
    { title: 'Harmonised', sub: 'one ontology, per source', status: live > 0 ? 'live' : m.sources.some((s) => s.status === 'in_progress') ? 'in_progress' : 'planned', count: `${live} of ${m.sources.length} live` },
    { title: 'Registry', sub: 'the front door', status: dataset('materialised'), count: 'drksci/minetl' },
    { title: 'Enrichment', sub: 'joins and derived layers', status: 'planned', count: 'later' },
  ]
}

export function lineageSvg(m: Manifest): Safe {
  const ns = nodes(m)
  const width = PAD * 2 + ns.length * W + (ns.length - 1) * GAP
  const height = H + PAD * 2
  const desc = ns.map((n) => `${n.title}${n.status ? ` (${STATUS[n.status].label.toLowerCase()})` : ''}`).join(', then ')
  const boxes = ns.map((n, i) => {
    const x = PAD + i * (W + GAP)
    const arrow = i < ns.length - 1
      ? html`<path class="edge" d="M${x + W + 4} ${PAD + H / 2} H${x + W + GAP - 6}" /><path class="edge-head" d="M${x + W + GAP - 12} ${PAD + H / 2 - 5} L${x + W + GAP - 4} ${PAD + H / 2} L${x + W + GAP - 12} ${PAD + H / 2 + 5}" />`
      : ''
    return html`<g class="node ${n.status ? `n-${n.status}` : 'n-source'}">
      <rect x="${x}" y="${PAD}" width="${W}" height="${H}" rx="6" />
      <text class="t-title" x="${x + 14}" y="${PAD + 28}">${n.title}</text>
      <text class="t-sub" x="${x + 14}" y="${PAD + 48}">${n.sub}</text>
      <text class="t-meta" x="${x + 14}" y="${PAD + 74}">${n.status ? `${STATUS[n.status].glyph} ` : ''}${n.count ?? ''}${n.status ? ` · ${STATUS[n.status].label.toLowerCase()}` : ''}</text>
    </g>${arrow}`
  })
  return html`<svg class="lineage" role="img" aria-labelledby="lin-t lin-d" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">
    <title id="lin-t">How minetl data flows</title>
    <desc id="lin-d">${desc}. Each stage is a separate Hugging Face repository except the publishers, who are the upstream agencies.</desc>
    ${boxes}
  </svg>`
}
