import { permalinkOfUrn } from '../ids'
import type { Loaded } from '../data'
import { HF_ORG_URL } from '../hf'
import type { DatasetEntry, Manifest, SourceEntry } from '../manifest'
import { html, type Safe } from './html'
import { lineage } from './lineage'
import { statusMark, STATUS } from './status'

const rank = (s: SourceEntry) => STATUS[s.status].rank
export const byStatus = (a: SourceEntry, b: SourceEntry) => rank(a) - rank(b) || a.name.localeCompare(b.name)

export function latestEdition(m: Manifest): string | null {
  const eds = [...m.sources.map((s) => s.edition), ...m.datasets.map((d) => d.edition)].filter((e): e is string => e !== null)
  return eds.sort().at(-1) ?? null
}

/** Where a source sits: its first-level subdivision, else the country as a whole. */
export const placeOf = (s: SourceEntry) => s.admin1_name ?? s.country_name

interface Group { key: string; label: string; sources: SourceEntry[] }
interface Country { code: string; name: string; groups: Group[]; count: number }

/**
 * Countries, then jurisdictions within each, from the data. Current work first at every level: a group's place is set
 * by its most advanced source, then the national group before subdivisions, then by name.
 */
export function groupSources(sources: SourceEntry[]): Country[] {
  const best = (xs: SourceEntry[]) => Math.min(...xs.map(rank))
  const countries = new Map<string, Map<string, Group>>()
  for (const s of sources) {
    const groups = countries.get(s.country) ?? new Map<string, Group>()
    countries.set(s.country, groups)
    const key = s.admin1 ?? s.country
    const g = groups.get(key) ?? { key, label: s.admin1 ? placeOf(s) : `${s.country_name}, national`, sources: [] }
    g.sources.push(s)
    groups.set(key, g)
  }
  const out = [...countries].map(([code, groups]): Country => {
    const gs = [...groups.values()]
    for (const g of gs) g.sources.sort(byStatus)
    gs.sort((a, b) => best(a.sources) - best(b.sources) || Number(a.key !== code) - Number(b.key !== code) || a.label.localeCompare(b.label))
    const all = gs.flatMap((g) => g.sources)
    return { code, name: all[0]?.country_name ?? code, groups: gs, count: all.length }
  })
  return out.sort((a, b) => best(a.groups.flatMap((g) => g.sources)) - best(b.groups.flatMap((g) => g.sources)) || a.name.localeCompare(b.name))
}

const hfDataset = (repo: string) => `https://huggingface.co/datasets/${repo}`
const count = (n: number) => n.toLocaleString('en')

function sourceRow(s: SourceEntry): Safe {
  return html`<li class="row">
        <a class="row-name" href="${permalinkOfUrn(s.urn)}">${s.name}</a>
        <span class="row-pub" title="${s.publisher}">${s.publisher}</span>
        <span class="row-lic mono">${s.licence}</span>
        ${statusMark(s.status)}
      </li>`
}

function sourcesList(m: Manifest): Safe {
  return html`${groupSources(m.sources).map((c) => html`
  <div class="country">
    <h3 class="country-name">${c.name} <span class="faint mono">${c.code} · ${count(c.count)}</span></h3>
    <div class="cols" aria-hidden="true"><span>Jurisdiction</span><span>Source</span><span>Publisher</span><span>Licence</span><span>Status</span></div>
    ${c.groups.map((g) => html`
    <section class="grp" aria-label="${g.label}">
      <h4>${g.label}</h4>
      <ul class="rows">
      ${g.sources.map(sourceRow)}
      </ul>
    </section>`)}
  </div>`)}`
}

function datasetRow(d: DatasetEntry, published: boolean): Safe {
  const what = d.kind === 'raw' ? 'Raw and harmonised, per source' : 'The registry: one record per site'
  return html`<li class="repo">
      ${published ? html`<a class="mono" href="${hfDataset(d.repo)}">${d.repo}</a>` : html`<span class="mono">${d.repo}</span>`}
      <span class="repo-what">${what}</span>
      ${statusMark(d.status)}
    </li>`
}

export function landing(d: Loaded): Safe {
  const m = d.manifest
  const live = m.sources.filter((s) => s.status === 'live').length
  const working = m.sources.filter((s) => s.status === 'in_progress').length
  const countries = new Set(m.sources.map((s) => s.country)).size
  const edition = latestEdition(m)
  const preview = d.origin === 'preview'
  const registry = m.datasets.find((x) => x.kind === 'materialised')
  const primary = !preview && registry ? hfDataset(registry.repo) : HF_ORG_URL
  return html`
<section class="hero" aria-labelledby="h-title">
  ${preview ? html`<p class="pill pill-quiet"><span class="dot dot-planned" aria-hidden="true"></span>Preview: datasets not yet published</p>` : ''}
  <h1 id="h-title">Open government mine-site data, in one&nbsp;ontology</h1>
  <p class="lede">minetl keeps each source exactly as its publisher served it, maps it to one shared schema, and publishes both on Hugging Face as versioned editions.</p>
  <p class="actions">
    <a class="btn btn-primary" href="${primary}">${preview ? 'drksci on Hugging Face' : 'Open on Hugging Face'}</a>
    <a class="btn btn-ghost" href="#sources">Browse sources</a>
  </p>
  <dl class="stats">
    <div><dt>Sources catalogued</dt><dd>${count(m.sources.length)}</dd><dd class="stat-sub">in ${countries === 1 ? '1 country' : `${count(countries)} countries`}</dd></div>
    <div><dt>Live</dt><dd>${count(live)}</dd><dd class="stat-sub">${working ? `${count(working)} in progress` : `of ${count(m.sources.length)}`}</dd></div>
    <div><dt>Latest edition</dt><dd${edition ? html` class="mono"` : ''}>${edition ?? 'None yet'}</dd><dd class="stat-sub">${m.generated_at ? `updated ${m.generated_at.slice(0, 10)}` : 'first edition pending'}</dd></div>
  </dl>
</section>

<section class="sec" aria-labelledby="h-flow">
  <header class="sec-head">
    <h2 id="h-flow">From publisher to registry</h2>
    <p>Extract, transform, load. Every stage after the publishers is a table on Hugging Face.</p>
  </header>
  ${lineage(m)}
</section>

<section class="sec" id="sources" aria-labelledby="h-sources">
  <header class="sec-head">
    <h2 id="h-sources">Sources</h2>
    <p>${count(m.sources.length)} catalogued, grouped by jurisdiction. Current work first.</p>
  </header>
  ${sourcesList(m)}
</section>

<section class="sec how" aria-labelledby="h-how">
  <header class="sec-head">
    <h2 id="h-how">How it works</h2>
    <p>Scheduled Jobs on Hugging Face fetch each source on its own cadence, keep the response, map it through the ontology and publish an edition when its checks pass. A source that has not changed is not processed again.</p>
  </header>
  <ul class="repos" aria-label="Datasets on Hugging Face">
    ${m.datasets.map((x) => datasetRow(x, !preview && x.status !== 'planned'))}
  </ul>
</section>`
}
