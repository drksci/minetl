import { BASE } from '../ids'
import type { Card } from '../card'
import type { Loaded } from '../data'
import type { SourceEntry } from '../manifest'
import { html, type Safe } from './html'
import { chip } from './status'

const fact = (k: string, v: Safe | string | number | null) => html`<dt>${k}</dt><dd>${v ?? '—'}</dd>`

export function sourcePage(s: SourceEntry, d: Loaded, card: Card | null): Safe {
  const live = s.status === 'live'
  return html`
<nav class="crumbs" aria-label="Breadcrumb"><a href="${BASE}">minetl</a> / sources / <span class="mono">${s.urn.replace('urn:minetl:source:', '')}</span></nav>
<header class="hero">
  <h1 style="font-size:var(--ds-step-2)">${s.name}</h1>
  <p>${chip(s.status)}</p>
</header>
<section aria-labelledby="h-facts">
  <h2 id="h-facts">What is known</h2>
  <dl class="facts">
    ${fact('Identifier', html`<code class="mono">${s.urn}</code>`)}
    ${fact('Catalogue id', html`<code class="mono">${s.id}</code>`)}
    ${fact('Publisher', s.publisher)}
    ${fact('Jurisdiction', s.jurisdiction)}
    ${fact('Connector', s.kind)}
    ${fact('Licence', s.licence)}
    ${fact('Edition', s.edition)}
    ${fact('Rows', s.rows === null ? null : s.rows.toLocaleString('en-AU'))}
    ${fact('Updated', s.updated)}
  </dl>
</section>
${card ? html`<section aria-labelledby="h-card"><h2 id="h-card">Card</h2>${card.summary ? html`<p>${card.summary}</p>` : ''}<dl class="facts">${card.facts.map((f) => fact(f.label, f.value))}</dl></section>` : ''}
<section>
  <p class="note">${live ? 'This source is live.' : s.status === 'in_progress' ? 'This source is being migrated to the new pipeline. Its full card (schema, edition history, quality checks) appears here when it goes live.' : 'This source is catalogued but not yet migrated to the new pipeline. Its full card appears here when it goes live.'}${d.origin === 'preview' ? ' Shown from the bundled catalogue.' : ''}</p>
</section>`
}

export function notFoundPage(): Safe {
  return html`<header class="hero"><h1 style="font-size:var(--ds-step-2)">Not found</h1><p class="lede">Nothing at this address. <a href="${BASE}">Back to minetl</a>.</p></header>`
}
