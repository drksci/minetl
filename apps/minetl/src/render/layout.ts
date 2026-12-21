import { BASE } from '../ids'
import type { Loaded } from '../data'
import { html, type Safe } from './html'
import { CSS_VERSION } from './style'

export const CSS_PATH = `${BASE}/_assets/app.${CSS_VERSION}.css`

export interface PageOpts { title: string; description: string; canonical: string; build: string }

const when = (iso: string) => iso.replace('T', ' ').replace(/:\d\d(\.\d+)?Z$/, ' UTC')

function banners(d: Loaded): Safe {
  return html`${d.origin === 'preview' ? html`<div class="banner" role="note"><div class="frame"><strong>Preview data.</strong> The minetl datasets are not published on Hugging Face yet; this page is built from the source catalogue, and every source is shown as catalogued, not yet ingested.${d.notice ? ` ${d.notice}` : ''}</div></div>` : ''}${d.staleSince ? html`<div class="banner banner-stale" role="status"><div class="frame"><strong>Stale since ${when(d.staleSince)}.</strong> Hugging Face did not answer; this is the last data we had.</div></div>` : ''}`
}

export function page(opts: PageOpts, d: Loaded, body: Safe): Safe {
  return html`<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${opts.title}</title>
<meta name="description" content="${opts.description}">
<link rel="canonical" href="https://drksci.com${opts.canonical}">
<meta name="color-scheme" content="light dark">
<link rel="stylesheet" href="${CSS_PATH}">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
${banners(d)}
<main id="main" class="frame">${body}</main>
<footer><div class="frame">
<p>minetl is an independent open data product by <a href="https://drksci.com">drksci</a>. Data on <a href="https://huggingface.co/drksci">Hugging Face</a>, licences as stated per source.</p>
<p class="mono">build ${opts.build} · data ${d.sha ? d.sha.slice(0, 12) : 'preview (bundled catalogue)'}</p>
</div></footer>
</body>
</html>`
}
