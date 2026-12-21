// The lineage diagram, drawn from the manifest: publishers -> raw -> harmonised -> registry -> enrichment.
// Colours come from CSS classes over the --ds-* tokens, so light and dark follow prefers-color-scheme.
import type { Manifest, Status } from '../manifest'
import { html, raw, type Safe } from './html'
import { STATUS } from './status'

interface Node { title: string; sub: string; status: Status | null; count?: string }

const W = 176, H = 104, GAP = 36, PAD = 12

type Orientation = 'h' | 'v'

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

/** One drawing, two orientations: left to right on wide screens, top to bottom on narrow ones (CSS shows one). */
function drawing(ns: Node[], o: Orientation): Safe {
  const step = (o === 'h' ? W : H) + GAP
  const width = o === 'h' ? PAD * 2 + ns.length * W + (ns.length - 1) * GAP : PAD * 2 + W
  const height = o === 'h' ? PAD * 2 + H : PAD * 2 + ns.length * H + (ns.length - 1) * GAP
  const boxes = ns.map((n, i) => {
    const x = PAD + (o === 'h' ? i * step : 0)
    const y = PAD + (o === 'v' ? i * step : 0)
    let arrow: Safe | '' = ''
    if (i < ns.length - 1) {
      arrow = o === 'h'
        ? html`<path class="edge" d="M${x + W + 4} ${y + H / 2} H${x + W + GAP - 5}" /><path class="edge" d="M${x + W + GAP - 11} ${y + H / 2 - 5} L${x + W + GAP - 4} ${y + H / 2} L${x + W + GAP - 11} ${y + H / 2 + 5}" />`
        : html`<path class="edge" d="M${x + W / 2} ${y + H + 4} V${y + H + GAP - 5}" /><path class="edge" d="M${x + W / 2 - 5} ${y + H + GAP - 11} L${x + W / 2} ${y + H + GAP - 4} L${x + W / 2 + 5} ${y + H + GAP - 11}" />`
    }
    return html`<g class="node ${n.status ? `n-${n.status}` : 'n-source'}">
      <rect x="${x}" y="${y}" width="${W}" height="${H}" rx="6" />
      <text class="t-title" x="${x + 14}" y="${y + 28}">${n.title}</text>
      <text class="t-sub" x="${x + 14}" y="${y + 47}">${n.sub}</text>
      <text class="t-meta" x="${x + 14}" y="${y + 72}">${n.count ?? ''}</text>
      ${n.status ? html`<text class="t-meta" x="${x + 14}" y="${y + 91}">${STATUS[n.status].glyph} ${STATUS[n.status].label.toLowerCase()}</text>` : ''}
    </g>${arrow}`
  })
  const hidden = o === 'h' ? '' : ' aria-hidden="true"'
  return html`<svg class="lineage lineage-${o}"${raw(hidden)} viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">${boxes}</svg>`
}

export function lineageSvg(m: Manifest): Safe {
  const ns = nodes(m)
  const desc = ns.map((n) => `${n.title}${n.status ? ` (${STATUS[n.status].label.toLowerCase()})` : ''}`).join(', then ')
  // role=img on a wrapper so the two drawings read as one image; the vertical copy is hidden from assistive tech.
  return html`<figure class="lineage-fig" role="img" aria-label="How minetl data flows: ${desc}. Each stage after the publishers is a separate Hugging Face repository or table.">${drawing(ns, 'h')}${drawing(ns, 'v')}</figure>`
}
