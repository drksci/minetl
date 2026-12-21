import { BASE } from '../ids'
import type { Loaded } from '../data'
import { HF_ORG_URL } from '../hf'
import { html, type Safe } from './html'
import { CSS_VERSION } from './style'

export const CSS_PATH = `${BASE}/_assets/app.${CSS_VERSION}.css`

export interface PageOpts { title: string; description: string; canonical: string; build: string }

const when = (iso: string) => iso.replace('T', ' ').replace(/:\d\d(\.\d+)?Z$/, ' UTC')

/** mine + ETL: the overlap is the point, so "etl" is set apart in the mono face. */
export const wordmark = html`<span class="wm" aria-hidden="true">min<span class="wm-etl">etl</span></span>`

const external = html`<svg class="ext" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M4.5 2.5h5v5M9.5 2.5 3 9" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round"/></svg>`

function alerts(d: Loaded): Safe {
  return html`${d.staleSince ? html`<div class="frame"><p class="alert" role="status"><strong>Stale since ${when(d.staleSince)}.</strong> Hugging Face did not answer; this is the last data the page had.</p></div>` : ''}${d.notice ? html`<div class="frame"><p class="alert" role="status">${d.notice} Showing the bundled catalogue.</p></div>` : ''}`
}

export function page(opts: PageOpts, d: Loaded, body: Safe): Safe {
  const preview = d.origin === 'preview'
  return html`<!doctype html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${opts.title}</title>
<meta name="description" content="${opts.description}">
<link rel="canonical" href="https://drksci.com${opts.canonical}">
<meta name="color-scheme" content="light">
<meta name="theme-color" content="#ffffff">
<link rel="stylesheet" href="${CSS_PATH}">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="frame top-in">
  <a class="brand" href="${BASE}" aria-label="minetl, home">${wordmark}</a>
  <nav aria-label="Primary"><a href="${BASE}#sources">Sources</a><a href="${HF_ORG_URL}">Hugging Face${external}</a></nav>
</div></header>
${alerts(d)}
<main id="main" class="frame">${body}</main>
<footer class="foot"><div class="frame foot-in">
  <p>An open data project by <a href="https://drksci.com">drksci</a>. Each source keeps its publisher's licence.${preview ? ' Preview: the Hugging Face datasets are not published yet, so this page shows the source catalogue bundled with the build.' : ''}</p>
  <p class="mono foot-build">build ${opts.build} · data ${d.sha ? d.sha.slice(0, 12) : 'preview'}</p>
</div></footer>
</body>
</html>`
}
