import { BASE, permalinkOfUrn } from '../ids'
import type { Loaded } from '../data'
import { HF_ORG_URL, HF_REPO } from '../hf'
import type { Manifest, SourceEntry } from '../manifest'
import { html, type Safe } from './html'
import { lineageSvg } from './lineage'
import { chip, STATUS } from './status'

export const byStatus = (a: SourceEntry, b: SourceEntry) => STATUS[a.status].rank - STATUS[b.status].rank || a.name.localeCompare(b.name)

function latestEdition(m: Manifest): string | null {
  const eds = [...m.sources.map((s) => s.edition), ...m.datasets.map((d) => d.edition)].filter((e): e is string => e !== null)
  return eds.length ? eds.sort().at(-1) ?? null : null
}

const badge = (k: string, v: string) => html`<li><dl class="badge"><dt>${k}</dt><dd>${v}</dd></dl></li>`

function card(s: SourceEntry): Safe {
  return html`<li><article class="card s-${s.status}">
    <h3><a href="${permalinkOfUrn(s.urn)}">${s.name}</a></h3>
    <p class="meta">${s.jurisdiction} · ${s.publisher}</p>
    <div class="foot">${chip(s.status)}<span class="lic">${s.licence}</span></div>
  </article></li>`
}

const STEPS: [string, string][] = [
  ['CocoIndex pipeline', 'Declarative and incremental: each source is fetched, kept as raw bytes, then mapped through one ontology.'],
  ['Hugging Face', 'Raw and harmonised data live in versioned dataset repositories, each commit an immutable edition.'],
  ['Weekly Jobs', 'A scheduled Hugging Face Job reruns the pipeline; unchanged sources cost almost nothing.'],
]

export function landing(d: Loaded): Safe {
  const m = d.manifest
  const live = m.sources.filter((s) => s.status === 'live').length
  const edition = latestEdition(m)
  return html`
<header class="hero">
  <h1>mine<span class="dot">.</span>tl</h1>
  <p class="lede">Australian government mine-site data, harmonised once and published openly.</p>
  <ul class="badges" aria-label="Product status">
    ${badge('sources live', `${live}/${m.sources.length}`)}
    ${badge('latest edition', edition ?? 'none yet')}
    ${badge('updated', m.generated_at ? m.generated_at.slice(0, 10) : 'not yet')}
  </ul>
</header>
<section aria-labelledby="h-lineage">
  <h2 id="h-lineage">From agency to registry</h2>
  <div class="scroll" tabindex="0" role="region" aria-label="Lineage diagram, scrolls sideways on narrow screens">${lineageSvg(m)}</div>
  <p class="legend">Raw is what the agency served, byte for byte. Harmonised is the same records expressed in one ontology. Outlines: solid green live, amber in progress, dashed planned.</p>
</section>
<section aria-labelledby="h-sources">
  <h2 id="h-sources">Sources <small>${m.sources.length} catalogued</small></h2>
  <ul class="grid">${[...m.sources].sort(byStatus).map(card)}</ul>
</section>
<section aria-labelledby="h-built">
  <h2 id="h-built">How it's built</h2>
  <ol class="steps">${STEPS.map(([t, s]) => html`<li><strong>${t}</strong><span>${s}</span></li>`)}</ol>
  <ul class="links">
    <li><a href="${HF_ORG_URL}">drksci on Hugging Face</a></li>
    <li><a href="https://huggingface.co/datasets/${HF_REPO}">drksci/minetl (registry)</a></li>
    <li><a href="${BASE}/datasets/minetl-sources">minetl-sources (raw)</a></li>
  </ul>
</section>`
}
