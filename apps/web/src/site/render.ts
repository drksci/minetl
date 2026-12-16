// A site page (D87): one payload from a data shard to one complete HTML document. A plain string renderer, no React, so
// a request costs little CPU on the Workers free plan. Pure and deterministic: the same payload and options give the same
// bytes; no clock, no randomness. It knows block types, never attributes: every label and value arrives as a display string
// from the data step. It never throws: a payload of another version, or one it cannot read, renders a plain fallback page,
// and an unknown block renders a short note in its place. The frame, colour and type are those of the index pages
// (src/ama/pagehtml.py): the drksci tokens and the app's stylesheet, which the data step copies to `<assets>/pages.css`.
import { urlIdOf } from './bucket'
import { locatorSvg } from './locator'

export const PAYLOAD_VERSION = 1
export const SAFETY = 'Old mine workings are dangerous and recorded positions can be wrong. Not for navigation or safety decisions.'

export interface RenderOptions {
  base: string // `dossier-ama`: every page path starts `/<base>`
  assets: string // `dossier-ama-assets`
  host: string // the canonical host, `drksci.com`
  noindex: boolean // true on every host but the canonical one
}

/** The live map at the head of the page: Mapbox GL, centred on the site, satellite with labels and places, 3D terrain,
 * a relief (hillshade) view and a terrain map. It starts only when the explorer's `config.json` names Mapbox and carries
 * its public token (the explorer's own switch and token: AMA_MAP and MAPBOX_PUBLIC_TOKEN at build time); otherwise, and
 * without JavaScript, the band stays hidden and the inline locator shows where the site is. One map load per page view. */
export const MAPBOX_GL = 'v3.36.0' // as site/map.js

const MAP_SCRIPT = `(function(){var el=document.getElementById("livemap");if(!el||!window.fetch)return;
var lat=+el.getAttribute("data-lat"),lon=+el.getAttribute("data-lon"),assets=el.getAttribute("data-assets"),base="https://api.mapbox.com/mapbox-gl-js/${MAPBOX_GL}/";
fetch("/"+assets+"/explore/config.json",{cache:"no-cache"}).then(function(r){return r.json()}).then(function(c){
if(c.map!=="mapbox"||!c.mapboxToken)return;var l=document.createElement("link");l.rel="stylesheet";l.href=base+"mapbox-gl.css";document.head.appendChild(l);
var s=document.createElement("script");s.src=base+"mapbox-gl.js";s.onload=function(){try{start(c.mapboxToken)}catch(e){}};document.head.appendChild(s)}).catch(function(){});
var STYLES={satellite:"mapbox://styles/mapbox/satellite-streets-v12",relief:"mapbox://styles/mapbox/satellite-streets-v12",terrain:"mapbox://styles/mapbox/outdoors-v12"};
function start(token){var gl=window.mapboxgl;if(!gl)return;gl.accessToken=token;var view="satellite";
var m=new gl.Map({container:el.querySelector(".livemap-canvas"),style:STYLES[view],center:[lon,lat],zoom:14.5,pitch:50,bearing:-15,cooperativeGestures:true});
m.addControl(new gl.NavigationControl({visualizePitch:true}),"top-right");m.addControl(new gl.FullscreenControl(),"top-right");m.addControl(new gl.ScaleControl(),"bottom-left");
new gl.Marker({color:"#ff2e7e"}).setLngLat([lon,lat]).addTo(m);m.once("load",function(){el.hidden=false;m.resize()});
function dress(){if(!m.isStyleLoaded())return;try{if(!m.getSource("dem"))m.addSource("dem",{type:"raster-dem",url:"mapbox://mapbox.mapbox-terrain-dem-v1",tileSize:512,maxzoom:14});
m.setTerrain({source:"dem",exaggeration:view==="relief"?2:1.3});
if(view==="relief"&&!m.getLayer("relief"))m.addLayer({id:"relief",type:"hillshade",source:"dem",paint:{"hillshade-exaggeration":0.9,"hillshade-shadow-color":"#1b1b1b"}});
if(view!=="relief"&&m.getLayer("relief"))m.removeLayer("relief")}catch(e){}}
m.on("style.load",dress);
el.querySelectorAll("button[data-view]").forEach(function(b){b.addEventListener("click",function(){var v=b.getAttribute("data-view");if(v===view)return;
var same=STYLES[v]===STYLES[view];view=v;el.querySelectorAll("button[data-view]").forEach(function(x){x.setAttribute("aria-pressed",String(x===b))});
if(same)dress();else m.setStyle(STYLES[v])})})}})();`

function liveMap(assets: string, lat: number, lon: number, name: string): string {
  const views = [['satellite', 'Satellite'], ['relief', 'Relief'], ['terrain', 'Terrain map']]
  return `<div class="livemap" id="livemap" hidden data-lat="${lat}" data-lon="${lon}" data-assets="${esc(assets)}" role="region" aria-label="${esc(`Map of ${name}`)}">`
    + '<div class="livemap-canvas"></div>'
    + `<div class="livemap-views" role="group" aria-label="Map view">${views.map(([k, l], i) => `<button type="button" data-view="${k}" aria-pressed="${i === 0}">${l}</button>`).join('')}</div>`
    + `</div><script>${MAP_SCRIPT}</script>`
}

type Obj = Record<string, unknown>

const ESC: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

/** HTML-escape text for an element or a quoted attribute. */
export function esc(value: unknown): string {
  return str(value).replace(/[&<>"']/g, (c) => ESC[c])
}

/** A display string: strings as they are, finite numbers in their plain form, anything else empty. */
function str(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return ''
}

/** 12345 as 12,345, without locale data (the Workers runtime and Node must agree byte for byte). */
function thousands(n: number): string {
  return String(Math.trunc(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

function arr(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function obj(value: unknown): Obj {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Obj) : {}
}

function num(value: unknown): number | null {
  const n = typeof value === 'string' && value.trim() !== '' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}

/** A link target the page may carry: a path on this site or an http(s) URL. Anything else (javascript:, data:) is dropped. */
function safeHref(value: unknown): string {
  const h = str(value).trim()
  if (h.startsWith('/') && !h.startsWith('//')) return h
  return /^https?:\/\/[^\s]+$/i.test(h) ? h : ''
}

function link(href: unknown, text: string): string {
  const h = safeHref(href)
  return h ? `<a href="${esc(h)}">${text}</a>` : text
}

/** An id for a section heading: lower-case letters, digits and hyphens only. */
function anchor(value: unknown, i: number): string {
  const a = str(value).toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-+|-+$/g, '')
  return a ? `s-${a}` : `s-${i + 1}`
}

/** JSON for a script element: `<` and the two JavaScript line separators escaped, so no text can close the element. */
function ld(value: unknown): string {
  const json = JSON.stringify(value).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029')
  return `<script type="application/ld+json">${json}</script>`
}

function absolute(o: RenderOptions, href: string): string {
  return href.startsWith('/') ? `https://${o.host}${href}` : href
}

/** The canonical path of a site: `/<base>-<slug>-<id>`, or `/<base>-<id>` when the slug is empty. */
export function canonicalPath(base: string, slug: string, id: string): string {
  return slug ? `/${base}-${slug}-${id}` : `/${base}-${id}`
}

// ---- blocks ------------------------------------------------------------------------------------------------------

/** Fact rows as cards: label, value, and under it the note and where it is known from. A doubtful value is flagged and
 * shown with its note, never as a plain fact. `tiles` is the larger variant used for the key facts under the title. */
function factsHtml(b: Obj, variant: 'kv' | 'tiles'): string {
  const rows = arr(b.rows).map(obj).filter((r) => str(r.label) || str(r.value))
  if (!rows.length) return ''
  // one source (and date) for every row is said once under the cards, not on each
  const source = sameValue(rows.map((r) => str(r.source)))
  const date = source ? sameValue(rows.map((r) => str(r.date))) : ''
  const shared = [source, date].filter(Boolean).join(', ')
  const how = (r: Obj) => [source ? '' : str(r.source), date ? '' : str(r.date)].filter(Boolean).join(', ')
  // a note every row has (how the values are known) is said once too
  const common = rows.length > 1 ? sameValue(rows.map((r) => str(r.note))) : ''
  const items = rows.map((r) => {
    const doubtful = r.doubtful === true
    return `<div class="fact${doubtful ? ' doubtful' : ''}"><dt>${esc(r.label)}</dt><dd>`
      + (doubtful ? '<span class="flag">Doubtful</span>' : '')
      + `<span class="v${str(r.value).length > 18 ? ' long' : ''}">${esc(r.value)}</span>`
      + (str(r.note) && !common ? `<span class="why">${esc(r.note)}</span>` : '')
      + (how(r) ? `<span class="how">${esc(how(r))}</span>` : '')
      + '</dd></div>'
  }).join('')
  const foot = [common, shared ? `Source: ${shared}` : ''].filter(Boolean).join('. ')
  return `<dl class="${variant}">${items}</dl>${foot ? `<p class="note source">${esc(foot)}</p>` : ''}`
}

function facts(b: Obj): string {
  return factsHtml(b, 'kv')
}

/** The one value every entry has, or '' when they differ or are empty. */
function sameValue(values: string[]): string {
  const given = values.filter(Boolean)
  return given.length > 0 && given.every((v) => v === given[0]) ? given[0] : ''
}

function sourceNote(source: string): string {
  return source ? `<p class="note source">Source: ${esc(source)}</p>` : ''
}

function table(b: Obj): string {
  let columns = arr(b.columns)
  let rows = arr(b.rows).map(arr)
  if (!columns.length && !rows.length) return ''
  // a last "Source" column with one value in every row is said once under the table
  const last = columns.length - 1
  const isSource = last >= 0 && str(columns[last]).toLowerCase() === 'source' && rows.every((r) => r.length === columns.length)
  const shared = isSource ? sameValue(rows.map((r) => str(r[last]))) : ''
  // ... and an empty one is dropped
  if (shared || (isSource && rows.every((r) => !str(r[last])))) {
    columns = columns.slice(0, last)
    rows = rows.map((r) => r.slice(0, last))
  }
  const caption = str(b.caption)
  const head = columns.length ? `<thead><tr>${columns.map((c) => `<th scope="col">${esc(c)}</th>`).join('')}</tr></thead>` : ''
  const body = rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')
  const more = num(b.more)
  const label = caption ? ` aria-label="${esc(caption)}"` : ' aria-label="Table"'
  return `<div class="scroll" role="region" tabindex="0"${label}><table class="data">${caption ? `<caption>${esc(caption)}</caption>` : ''}${head}<tbody>${body}</tbody></table></div>`
    + (more !== null && more > 0 ? `<p class="note">And ${esc(thousands(more))} more not shown.</p>` : '') + sourceNote(shared)
}

/** Characters of a paragraph shown before "Read more"; a longer paragraph opens in place, without JavaScript. */
export const PARA_PREVIEW = 320

function para(p: string): string {
  // a paragraph that begins with its kind ("Remarks: ...") shows the kind as a small heading
  const m = /^([A-Z][A-Za-z ]{0,30}): (.+)$/s.exec(p)
  const kind = m ? `<span class="kind">${esc(m[1])}</span>` : ''
  const body = m ? m[2] : p
  if (body.length <= PARA_PREVIEW * 1.4) return `<div class="para">${kind}<p>${esc(body)}</p></div>`
  const cutAt = body.lastIndexOf(' ', PARA_PREVIEW)
  const preview = body.slice(0, cutAt > PARA_PREVIEW / 2 ? cutAt : PARA_PREVIEW)
  return `<details class="para">${kind ? `<summary>${kind}` : '<summary>'}<span class="preview">${esc(preview)}…</span><span class="more">Read more</span></summary><p>${esc(body)}</p></details>`
}

function text(b: Obj): string {
  const paras = arr(b.paras).map(str).filter(Boolean)
  const attribution = str(b.attribution)
  return paras.map(para).join('') + (attribution ? `<p class="note attribution">${esc(attribution)}</p>` : '')
}

function list(b: Obj): string {
  const items = arr(b.items).map(obj).filter((i) => str(i.text))
  return items.length ? `<ul class="chips">${items.map((i) => `<li>${link(i.href, esc(i.text))}</li>`).join('')}</ul>` : ''
}

function note(b: Obj): string {
  return str(b.text) ? `<p class="note">${esc(b.text)}</p>` : ''
}

/** A static asset of this atlas: a relative path of plain segments (`imagery/<id>/<file>.jpg`), never `..`, a scheme or a
 * query. Anything else is dropped, so a payload cannot point an image at another site. */
export function assetPath(value: unknown): string {
  const p = str(value)
  return /^imagery\/[A-Za-z0-9_-]+\/[A-Za-z0-9_.-]+\.(jpg|png)$/.test(p) && !p.includes('..') ? p : ''
}

/** Images with their captions and credits (the imagery chips and terrain views): served from `/<assets>/<src>`, lazily
 * loaded. */
function figures(b: Obj, o: RenderOptions): string {
  const items = arr(b.items).map(obj).map((i): Obj => ({ ...i, src: assetPath(i.src) })).filter((i) => str(i.src) && str(i.alt))
  if (!items.length) return ''
  const dims = (i: Obj) => {
    const w = num(i.width)
    const h = num(i.height)
    return w && h ? ` width="${w}" height="${h}"` : ''
  }
  const figs = items.map((i) => `<figure class="chip"><img src="/${esc(o.assets)}/${esc(i.src)}" alt="${esc(i.alt)}"${dims(i)} loading="lazy" decoding="async">`
    + `<figcaption>${esc(i.caption)}${str(i.credit) ? `<span class="credit">${esc(i.credit)}</span>` : ''}</figcaption></figure>`).join('')
  return `<div class="chips-row">${figs}</div>` + (str(b.note) ? `<p class="note">${esc(b.note)}</p>` : '')
}

/** A value a model inferred (SPEC-UOD section 7): marked as such, with its basis and confidence, and folded until the
 * reader opens it, since inferred values are opt-in. */
function inferred(b: Obj): string {
  const text = str(b.text)
  if (!text) return ''
  const label = str(b.label) || 'AI reading'
  const rows = arr(b.rows).map(arr).filter((r) => str(r[0]) && str(r[1]))
  const table = rows.length
    ? `<div class="scroll" role="region" tabindex="0" aria-label="${esc(label)}: features"><table class="data"><thead><tr><th scope="col">Feature</th><th scope="col">In the images</th><th scope="col">Note</th></tr></thead><tbody>`
      + rows.map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td>${esc(r[2])}</td></tr>`).join('') + '</tbody></table></div>'
    : ''
  const meta = [str(b.confidence) ? `Confidence: ${str(b.confidence)}` : '', str(b.basis)].filter(Boolean)
  return `<details class="inferred"><summary><span class="flag ai">${esc(label)}</span><span class="what">What a model reads in these images</span><span class="more">Show</span></summary>`
    + `<p>${esc(text)}</p>` + (str(b.change) ? `<p><span class="kind">Then and now</span> ${esc(b.change)}</p>` : '')
    + (str(b.terrain) ? `<p><span class="kind">Ground surface</span> ${esc(b.terrain)}</p>` : '') + table
    + meta.map((m) => `<p class="note how">${esc(m)}</p>`).join('')
    + (str(b.note) ? `<p class="note">${esc(b.note)}</p>` : '') + '</details>'
}

const BLOCKS: Record<string, (b: Obj, o: RenderOptions) => string> = { facts, table, text, list, note, figures, inferred }

export const UNKNOWN_BLOCK = '<p class="note">Part of this section cannot be shown on this page; it is in the explorer.</p>'

function block(value: unknown, o: RenderOptions): string {
  const b = obj(value)
  const t = typeof b.t === 'string' && Object.hasOwn(BLOCKS, b.t) ? BLOCKS[b.t] : null
  return t ? t(b, o) : UNKNOWN_BLOCK
}

// ---- page --------------------------------------------------------------------------------------------------------

interface Crumb { label: string; href: string }

function crumbsOf(p: Obj): Crumb[] {
  const crumbs = arr(p.breadcrumbs).map(obj).map((c) => ({ label: str(c.label), href: safeHref(c.href) })).filter((c) => c.label)
  if (!crumbs.length || crumbs[crumbs.length - 1].href) crumbs.push({ label: str(p.title) || 'Site', href: '' })
  return crumbs
}

function crumbsHtml(crumbs: Crumb[]): string {
  const items = crumbs.map((c) => (c.href ? `<li><a href="${esc(c.href)}">${esc(c.label)}</a></li>` : `<li aria-current="page">${esc(c.label)}</li>`)).join('')
  return `<nav class="crumbs" aria-label="Breadcrumb"><ol>${items}</ol></nav>`
}

function social(title: string, description: string, here: string): string {
  const og: [string, string][] = [['og:type', 'website'], ['og:site_name', 'Abandoned Mines Atlas'], ['og:title', title], ['og:description', description], ['og:url', here]]
  const tw: [string, string][] = [['twitter:card', 'summary'], ['twitter:title', title], ['twitter:description', description]]
  return og.map(([k, v]) => `<meta property="${k}" content="${esc(v)}">`).join('') + tw.map(([k, v]) => `<meta name="${k}" content="${esc(v)}">`).join('')
}

interface Doc { title: string; description: string; here: string; noindex: boolean; ld?: unknown; body: string; edition: string }

function documentHtml(o: RenderOptions, d: Doc): string {
  const home = `/${o.base}`
  const explore = `/${o.base}-explore`
  return '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
    + `<title>${esc(d.title)}</title>${d.description ? `<meta name="description" content="${esc(d.description)}">` : ''}`
    + `<link rel="canonical" href="${esc(d.here)}">${social(d.title, d.description, d.here)}`
    + (d.noindex ? '<meta name="robots" content="noindex">' : '') + '<link rel="icon" href="data:,">'
    + `<link rel="stylesheet" href="/${esc(o.assets)}/explore/tokens.css"><link rel="stylesheet" href="/${esc(o.assets)}/pages.css">`
    + (d.ld === undefined ? '' : ld(d.ld)) + '</head><body>'
    + `<div class="notice" role="note"><b>Safety</b><span>${esc(SAFETY)}</span></div>`
    + `<header class="top"><a class="brand" href="${esc(home)}" aria-label="Abandoned Mines Atlas, home">`
    + '<span class="brand-mark" aria-hidden="true">AMA</span><span class="brand-name">Abandoned Mines Atlas</span></a>'
    + `<nav aria-label="Main"><a href="${explore}">Explorer</a><a href="${explore}#/sources">Sources</a>`
    + `<a href="${explore}#/data">Data</a><a href="${explore}#/about">About</a></nav></header>`
    + `<main class="site" id="top">${d.body}</main>`
    + '<footer><p>Mine sites and mineral occurrences harmonised from open government datasets, each CC BY 4.0; attribution for every source '
    + `is on the <a href="${explore}#/sources">licences and sources</a> page. Not for navigation or safety decisions: old workings are `
    + `dangerous and positions can be wrong.${d.edition ? ` Data edition <span class="nowrap">${esc(d.edition)}</span>.` : ''} <a href="https://drksci.com">drksci.com</a></p></footer></body></html>\n`
}

function sourcesHtml(p: Obj): string {
  const items = arr(p.sources).map(obj).filter((s) => str(s.name)).map((s) => {
    const meta = [str(s.licence) ? `Licence ${esc(s.licence)}` : '', str(s.retrieved) ? `retrieved <span class="nowrap">${esc(s.retrieved)}</span>` : ''].filter(Boolean).join(', ')
    return `<li><span class="name">${link(s.url, esc(s.name))}</span>`
      + (str(s.attribution) ? `<span class="attr">${esc(s.attribution)}</span>` : '')
      + (meta ? `<span class="meta">${meta}</span>` : '') + '</li>'
  }).join('')
  return '<section class="card" aria-labelledby="attribution-h" id="sources"><h2 id="attribution-h">Sources and attribution</h2>'
    + (items ? `<ul class="attrib">${items}</ul>` : '<p class="note">No source is recorded for this site.</p>')
    + '<p class="note">Harmonised by the Abandoned Mines Atlas. Positions are as the sources record them and can be wrong; old workings are dangerous.</p></section>'
}

function distance(value: unknown): string {
  if (typeof value === 'number' && Number.isFinite(value)) return `${value.toFixed(1)} km`
  const s = str(value)
  return s && !/km$/i.test(s) ? `${s} km` : s
}

function nearbyHtml(p: Obj): string {
  const items = arr(p.nearby).map(obj).filter((n) => str(n.title))
  if (!items.length) return ''
  const kms = items.map((n) => num(typeof n.distance_km === 'string' ? n.distance_km.replace(/\s*km$/i, '') : n.distance_km))
  const far = Math.max(0, ...kms.map((k) => k ?? 0))
  const li = items.map((n, i) => {
    const d = distance(n.distance_km)
    const k = kms[i]
    // the bar's length is the distance against the farthest listed site
    const bar = k !== null && far > 0 ? `<span class="bar" aria-hidden="true"><span style="width:${Math.max(2, Math.round((k / far) * 100))}%"></span></span>` : ''
    return `<li>${link(n.href, esc(n.title))}${bar}${d ? `<span class="km">${esc(d)}</span>` : ''}</li>`
  }).join('')
  return `<section class="card" aria-labelledby="near-h"><h2 id="near-h">Nearby sites</h2><ol class="near">${li}</ol></section>`
}

/** The status tone (the status code in lower case) as a class; the stylesheet colours the ones it knows, others are neutral. */
function tone(value: unknown): string {
  const t = str(value).toLowerCase()
  return /^[a-z_]{1,24}$/.test(t) ? ` tone-${t}` : ''
}

/** Table and fact rows in a section: a section with more than this many is collapsed under its heading. */
export const LONG_SECTION_ROWS = 12

function rowsIn(s: Obj): number {
  return arr(s.blocks).reduce<number>((n, b) => n + arr(obj(b).rows).length, 0)
}

/** The page's name for its h1: the title without its `: <subtitle>` tail, when it has that tail. */
function nameOf(title: string, subtitle: string): string {
  const tail = `: ${subtitle}`
  return subtitle && title.length > tail.length && title.toLowerCase().endsWith(tail.toLowerCase()) ? title.slice(0, -tail.length) : title
}

function description(p: Obj, title: string): string {
  for (const s of arr(p.sections)) {
    for (const b of arr(obj(s).blocks)) {
      const first = str(arr(obj(b).paras)[0])
      if (obj(b).t === 'text' && first) return first
    }
  }
  return title
}

function renderV1(p: Obj, o: RenderOptions): string {
  const id = urlIdOf(str(p.id))
  const title = str(p.title) || 'Unnamed site'
  const subtitle = str(p.subtitle)
  const name = nameOf(title, subtitle)
  const path = canonicalPath(o.base, str(p.slug), id)
  const here = `https://${o.host}${path}`
  const crumbs = crumbsOf(p)
  const status = obj(p.status)
  const notices = arr(p.notices).map(str).filter(Boolean)
  const explorer = safeHref(p.explorer_href) || `/${o.base}-explore`

  const place = obj(p.place)
  const lat = num(place.lat)
  const lon = num(place.lon)
  const region = str(place.region)

  // The lede: the first section when it holds only text ("summary"), shown under the title, not as a section of its own.
  let all = arr(p.sections).map(obj)
  const firstBlocks = all.length ? arr(all[0].blocks).map(obj) : []
  const ledeParas = firstBlocks.length && firstBlocks.every((b) => b.t === 'text') ? firstBlocks.flatMap((b) => arr(b.paras).map(str)).filter(Boolean) : []
  if (ledeParas.length) all = all.slice(1)
  // The key facts: the page's first facts block, shown as tiles under the title and taken out of its section.
  // The payload's own `key_facts` (at most six) when it has them; otherwise the first facts block, taken out of its section.
  const given = arr(p.key_facts).map(obj).filter((r) => str(r.label) && str(r.value)).slice(0, 6)
  let keyFacts = given.length ? factsHtml({ rows: given }, 'tiles') : ''
  for (let i = 0; i < all.length && !keyFacts; i++) {
    const blocks = arr(all[i].blocks)
    const j = blocks.findIndex((b) => obj(b).t === 'facts' && arr(obj(b).rows).length > 0)
    if (j < 0) continue
    keyFacts = factsHtml(obj(blocks[j]), 'tiles')
    const rest = blocks.filter((_, k) => k !== j)
    all = rest.length ? all.map((s, k) => (k === i ? { ...s, blocks: rest } : s)) : all.filter((_, k) => k !== i)
  }

  const nav = all.length >= 4
    ? `<nav class="toc" aria-label="On this page"><ul>${all.map((s, i) => `<li><a href="#${anchor(s.id, i)}">${esc(str(s.title) || 'Details')}</a></li>`).join('')}<li><a href="#sources">Sources</a></li></ul></nav>`
    : ''
  const sections = all.map((s, i) => {
    const h = anchor(s.id, i)
    // an unknown block is noted once per section, however many there are
    const inner = arr(s.blocks).map((b) => block(b, o)).filter((h, j, all) => h !== UNKNOWN_BLOCK || all.indexOf(h) === j).join('')
    if (!inner) return ''
    const heading = esc(str(s.title) || 'Details')
    const rows = rowsIn(s)
    if (rows > LONG_SECTION_ROWS) {
      // long: collapsed under its heading, open with one click and without JavaScript
      return `<section class="card long" aria-labelledby="${h}"><details><summary><h2 id="${h}">${heading}</h2><span class="count">${esc(thousands(rows))} rows</span></summary>${inner}</details></section>`
    }
    // a section with a table, prose or many facts takes the full width; short ones pair up
    const wide = arr(s.blocks).some((b) => ['table', 'text', 'figures'].includes(str(obj(b).t))) || rows > 6
    return `<section class="card${wide ? ' wide' : ''}" aria-labelledby="${h}"><h2 id="${h}">${heading}</h2>${inner}</section>`
  }).join('')

  const coords = lat !== null && lon !== null ? `${Math.abs(lat).toFixed(4)}° ${lat < 0 ? 'S' : 'N'}, ${Math.abs(lon).toFixed(4)}° ${lon < 0 ? 'W' : 'E'}` : ''
  const map = lat !== null && lon !== null ? locatorSvg(lat, lon, esc(`Position of ${name} in Australia`)) : ''
  const locator = map
    ? `<figure class="locator">${map}<figcaption><span class="coords">${esc(coords)}</span>${region ? `<span>${esc(region)}</span>` : ''}<span class="note">Schematic outline; position as recorded.</span></figcaption></figure>`
    : ''
  const picture = lat !== null && lon !== null && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? liveMap(o.assets, lat, lon, name) : ''
  const hero = picture + '<header class="hero"><div class="hero-text">' + crumbsHtml(crumbs)
    + (str(status.label) || region ? `<p class="eyebrow">${str(status.label) ? `<span class="status${tone(status.tone)}">${esc(status.label)}</span>` : ''}${region ? `<span>${esc(region)}</span>` : ''}</p>` : '')
    + `<h1>${esc(name)}</h1>`
    + (subtitle ? `<p class="sub">${esc(subtitle)}</p>` : '')
    + ledeParas.map((t) => `<p class="lede">${esc(t)}</p>`).join('')
    + `<p class="actions"><a class="cta" href="${esc(explorer)}">Open in the explorer</a>${coords && !map ? `<span class="coords">${esc(coords)}</span>` : ''}</p>`
    + `</div>${locator}</header>`

  const body = hero
    + (notices.length ? `<ul class="notices" role="note">${notices.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>` : '')
    + (keyFacts ? `<section class="keyfacts" aria-label="Key facts">${keyFacts}</section>` : '')
    + nav + `<div class="sections">${sections}</div>` + nearbyHtml(p) + sourcesHtml(p)
    + (nav ? '<p class="totop"><a href="#top">Back to the top</a></p>' : '')

  const graph: Obj[] = []
  const placeLd: Obj = { '@type': 'Place', name, url: here }
  if (lat !== null && lon !== null) placeLd.geo = { '@type': 'GeoCoordinates', latitude: lat, longitude: lon }
  if (region) placeLd.containedInPlace = { '@type': 'AdministrativeArea', name: region }
  const based = arr(p.sources).map((s) => safeHref(obj(s).url)).filter((u) => u.startsWith('http'))
  if (based.length) placeLd.isBasedOn = based
  graph.push(placeLd, {
    '@type': 'BreadcrumbList',
    itemListElement: crumbs.map((c, i) => ({ '@type': 'ListItem', position: i + 1, name: c.label, item: c.href ? absolute(o, c.href) : here })),
  })

  return documentHtml(o, { title, description: description(p, title), here, noindex: o.noindex, ld: { '@context': 'https://schema.org', '@graph': graph }, body, edition: str(p.edition) })
}

/** The page for a payload this renderer cannot read: still a page, with the safety notice and a way into the explorer. */
export function renderFallback(payload: unknown, o: RenderOptions): string {
  const p = obj(payload)
  const id = urlIdOf(str(p.id))
  const name = str(p.title) || 'Site'
  const here = `https://${o.host}${id ? canonicalPath(o.base, str(p.slug), id) : `/${o.base}`}`
  const explorer = safeHref(p.explorer_href) || `/${o.base}-explore`
  const body = crumbsHtml([{ label: 'Atlas', href: `/${o.base}` }, { label: name, href: '' }]) + `<h1>${esc(name)}</h1>`
    + '<p class="lede">This page cannot be shown in full in this version of the atlas. The site is in the explorer.</p>'
    + `<a class="cta" href="${esc(explorer)}">Open in the explorer</a>`
  return documentHtml(o, { title: name, description: '', here, noindex: true, body, edition: str(p.edition) })
}

/** The page for one site payload. Never throws. */
export function renderSite(payload: unknown, o: RenderOptions): string {
  const p = obj(payload)
  if (p.v !== PAYLOAD_VERSION || !str(p.id)) return renderFallback(payload, o)
  try {
    return renderV1(p, o)
  } catch {
    return renderFallback(payload, o)
  }
}
