import { describe, expect, it } from 'vitest'
import { assetPath, esc, LONG_SECTION_ROWS, renderSite, UNKNOWN_BLOCK } from '../../src/site/render'
import { fixtures, OPTS } from './fixtures'

const ALL = fixtures()
const byId = (id: string) => ALL.find(([n]) => n === id)![1]

/** The JSON-LD of a page, parsed. */
function ldOf(html: string): any {
  const m = /<script type="application\/ld\+json">(.*?)<\/script>/s.exec(html)
  return m ? JSON.parse(m[1]) : undefined
}

describe('renderSite', () => {
  it.each(ALL)('%s matches its snapshot', async (name, payload) => {
    await expect(renderSite(payload, OPTS)).toMatchFileSnapshot(`__snapshots__/${name}.html`)
  })

  it.each(ALL)('%s is deterministic', (_, payload) => {
    expect(renderSite(structuredClone(payload), OPTS)).toBe(renderSite(payload, OPTS))
  })

  it.each(ALL)('%s has one h1, the safety notice, a canonical link on drksci.com; scripts only JSON-LD and the map', (_, payload) => {
    const html = renderSite(payload, OPTS)
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(html).toContain('<div class="notice" role="note"><b>Safety</b>')
    expect(html).toMatch(/<link rel="canonical" href="https:\/\/drksci\.com\/dossier-ama-[^"]+">/)
    const scripts = html.match(/<script[^>]*>/g) ?? []
    expect(scripts.length).toBe((html.includes('application/ld+json') ? 1 : 0) + (html.includes('id="livemap"') ? 1 : 0))
  })

  it('rich page: canonical, title, h1, crumbs, JSON-LD Place and BreadcrumbList, sources, nearby, explorer', () => {
    const html = renderSite(byId('AMA-H4RX4557EW'), OPTS)
    const here = 'https://drksci.com/dossier-ama-queensland-mount-morgan-gold-h4rx4557ew'
    expect(html).toContain(`<link rel="canonical" href="${here}">`)
    expect(html).toContain('<title>MOUNT MORGAN: abandoned gold mine, Queensland (also bismuth)</title>')
    expect(html).toContain('<h1>MOUNT MORGAN</h1>')
    expect(html).toContain('<span class="status tone-abandoned">Abandoned</span><span>Queensland</span>')
    expect(html).toContain('<p class="sub">Abandoned gold mine, Queensland (also bismuth)</p>')
    expect(html).toContain('<svg class="locator-map"')
    expect(html).toContain('<div class="livemap" id="livemap" hidden data-lat="-23.637039" data-lon="150.369186" data-assets="dossier-ama-assets"')
    expect(html).toContain('<section class="keyfacts" aria-label="Key facts"><dl class="tiles">')
    expect(html).not.toContain('noindex')
    const ld = ldOf(html)
    const place = ld['@graph'].find((g: any) => g['@type'] === 'Place')
    expect(place.geo).toEqual({ '@type': 'GeoCoordinates', latitude: -23.637039, longitude: 150.369186 })
    expect(place.containedInPlace.name).toBe('Queensland')
    const crumbs = ld['@graph'].find((g: any) => g['@type'] === 'BreadcrumbList').itemListElement
    expect(crumbs.map((c: any) => c.item)).toEqual([
      'https://drksci.com/dossier-ama', 'https://drksci.com/dossier-ama-queensland', 'https://drksci.com/dossier-ama-gold-in-queensland', here])
    expect(html).toContain('<li aria-current="page">MOUNT MORGAN</li>')
    expect(html).toContain('<a class="cta" href="/dossier-ama-explore?sel=AMA-H4RX4557EW">Open in the explorer</a>')
    expect(html).toContain('id="sources"')
    expect(html.match(/<ol class="near">.*?<\/ol>/s)![0].match(/<li>/g)).toHaveLength(8)
  })

  it('rich page: a section nav, and long sections collapsed under their headings', () => {
    const p = byId('AMA-H4RX4557EW')
    const html = renderSite(p, OPTS)
    const sections = p.sections as { id: string; blocks: { rows?: unknown[] }[] }[]
    const nav = html.match(/<nav class="toc".*?<\/nav>/s)![0]
    // every link lands on an id of the page; summary (the lede) and the first facts block (the key facts) have no section
    for (const [, target] of nav.matchAll(/href="#([^"]+)"/g)) expect(html).toContain(`id="${target}"`)
    expect(nav).not.toContain('#s-summary')
    for (const s of sections.slice(1)) {
      const rows = s.blocks.reduce((n, b) => n + (b.rows?.length ?? 0), 0)
      if (html.includes(`id="s-${s.id}"`)) expect(html.includes(`<details><summary><h2 id="s-${s.id}">`)).toBe(rows > LONG_SECTION_ROWS)
    }
    expect(html).toContain('<details><summary><h2 id="s-documents">Documents and reports</h2>')
    expect(html).not.toContain('<details><summary><h2 id="s-summary">')
  })

  it('doubtful values are marked with their note, never plain', () => {
    const html = renderSite(byId('AMA-A64E6TW247'), OPTS)
    // Twice: the key-fact tile (flagged, no note) and the facts row (flagged, with the note).
    const rows = [...html.matchAll(/<div class="fact doubtful">.*?<\/div>/gs)].map((m) => m[0])
    expect(rows).toHaveLength(2)
    for (const row of rows) expect(row).toContain('<span class="flag">Doubtful</span><span class="v">2,015 m</span>')
    expect(rows.filter((r) => r.includes('<span class="why">recorded as 2,015 m, doubtful: it fails the depth consistency check</span>'))).toHaveLength(1)
    expect(html).toContain('<ul class="notices" role="note"><li>A recorded value failed a consistency check')
  })

  it('sparse page: the thin notice, no section nav', () => {
    const html = renderSite(byId('AMA-223M7NBL5J'), OPTS)
    expect(html).toContain('Only a name and a position are recorded for this site.')
    expect(html).not.toContain('class="toc"')
    expect(html).toContain('<h1>Unnamed</h1>')
  })

  it('synthetic minimal page: empty slug gives /<base>-<id>, the site crumb is added, no empty sections', () => {
    const html = renderSite(byId('AMA-G4O3K42R22'), OPTS)
    expect(html).toContain('href="https://drksci.com/dossier-ama-g4o3k42r22"')
    expect(html).toContain('<li aria-current="page">1080</li>')
    expect(html).not.toContain('Nearby sites')
    expect(html).toContain('No source is recorded for this site.')
    expect(ldOf(html)['@graph'][0].geo).toBeUndefined()
  })

  it('noindex on any other host', () => {
    const html = renderSite(byId('AMA-H4RX4557EW'), { ...OPTS, noindex: true })
    expect(html).toContain('<meta name="robots" content="noindex">')
  })
})

describe('escaping', () => {
  const html = renderSite(byId('AMA-XSSAAAAAA2'), OPTS)
  const outsideLd = html.replace(/<script type="application\/ld\+json">.*?<\/script>/s, '').replace(/<script>\(function\(\)\{var el=document\.getElementById\("livemap"\).*?<\/script>/s, '')

  it('escapes every text and attribute', () => {
    expect(esc(`<a href="x">'&'</a>`)).toBe('&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;')
    expect(outsideLd).not.toMatch(/<script|<img|<b>bold|<i>Unknown|<th>|<td>&amp;<\/td>/)
    expect(outsideLd).toContain('<h1>Tom&#39;s &lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;Sons&quot; Mine</h1>')
    expect(outsideLd).not.toContain('onmouseover')
  })

  it('drops links that are not a path or http(s)', () => {
    expect(html).not.toMatch(/javascript:|data:text|\/\/evil/)
    expect(html).toContain('<a class="cta" href="/dossier-ama-explore">')
  })

  it('JSON-LD cannot close its script element and still parses', () => {
    const scripts = html.match(/<script[^>]*>.*?<\/script>/gs)!
    expect(scripts).toHaveLength(2) // JSON-LD and the map's fixed script
    const ld = ldOf(html)
    expect(ld['@graph'][0].name).toBe(byId('AMA-XSSAAAAAA2').title)
    expect(ld['@graph'][0].geo.longitude).toBe(121.4)
  })
})

describe('unknown input', () => {
  it('an unknown block type renders a note in its place', () => {
    const html = renderSite(byId('AMA-WIDEAAAA77'), OPTS)
    expect(html.split(UNKNOWN_BLOCK)).toHaveLength(2) // {"t":"chart"} and {"nope":true} noted once; {"t":"facts"} with no rows renders nothing
    expect(html).toContain('<th scope="col">Commodities</th>')
  })

  it('a payload of another version renders the fallback page, noindex', () => {
    const html = renderSite(byId('AMA-VTWOAAAAA3'), OPTS)
    expect(html).toContain('cannot be shown in full')
    expect(html).toContain('<meta name="robots" content="noindex">')
    expect(html).toContain('href="/dossier-ama-explore?sel=AMA-VTWOAAAAA3"')
  })

  it.each([null, undefined, 42, 'x', [], {}, { v: 1 }, { v: 1, id: 'aaaaaaaaaa', sections: 'no', breadcrumbs: {}, sources: [null, 1], nearby: [[]], place: 7, status: [] },
    { v: 1, id: 'aaaaaaaaaa', sections: [{ blocks: [null, { t: 'facts', rows: [null, 3, { label: {}, value: [] }] }, { t: 'table', rows: [1, null], columns: 'x' }, { t: 'toString' }, { t: '__proto__' }] }] }])(
    'never throws on %j', (payload) => {
      expect(() => renderSite(payload, OPTS)).not.toThrow()
      expect(renderSite(payload, OPTS)).toMatch(/^<!doctype html>.*<\/html>\n$/s)
    })
})

describe('measure', () => {
  it('render time and size', () => {
    const rows: string[] = []
    for (const [name, payload] of ALL) {
      const n = 500
      const t0 = performance.now()
      let html = ''
      for (let i = 0; i < n; i++) html = renderSite(payload, OPTS)
      const ms = (performance.now() - t0) / n
      rows.push(`${name}: ${ms.toFixed(3)} ms/render, ${new TextEncoder().encode(html).byteLength} bytes`)
    }
    // a shard at the generator's ceiling (about 250 KB) made of the largest fixture: the parse a cold request pays
    const big = ALL.map(([, p]) => JSON.stringify(p)).sort((x, y) => y.length - x.length)[0]
    const copies = Math.max(1, Math.round(250_000 / big.length))
    const shard = `{${Array.from({ length: copies }, (_, i) => `"s${i}":${big}`).join(',')}}`
    const t0 = performance.now()
    for (let i = 0; i < 20; i++) JSON.parse(shard)
    rows.push(`shard of ${copies} x largest payload: ${shard.length} bytes, ${((performance.now() - t0) / 20).toFixed(2)} ms/parse`)
    console.log(`site renderer (Node, mean of 500):\n  ${rows.join('\n  ')}`)
  })
})

describe('sources said once', () => {
  it('a source shared by every fact row, or a Source column with one value, is a note under the table', () => {
    const facts = { t: 'facts', rows: [{ label: 'A', value: '1', source: 'S' }, { label: 'B', value: '2', source: 'S' }] }
    const table = { t: 'table', columns: ['Year', 'Source'], rows: [['1901', 'S'], ['1902', 'S']] }
    const mixed = { t: 'table', columns: ['Year', 'Source'], rows: [['1901', 'S'], ['1902', 'T']] }
    const html = renderSite({ v: 1, id: 'AMA-AAAAAAAAAA', slug: 'x', title: 'X', sections: [{ id: 'a', title: 'A', blocks: [facts, table, mixed] }] }, OPTS)
    expect(html).not.toContain('class="how"') // facts: no per-row source
    expect(html.match(/<p class="note source">Source: S<\/p>/g)).toHaveLength(2)
    expect(html).toContain('<td>1902</td><td>T</td>') // differing sources keep their column
  })

  it('the first, text-only section is the lede; a paragraph that begins with its kind shows the kind as a label', () => {
    const html = renderSite({ v: 1, id: 'AMA-AAAAAAAAAA', slug: 'x', title: 'X', sections: [{ id: 'lede', title: 'Summary', blocks: [{ t: 'text', paras: ['The lede.'] }] }, { id: 'a', title: 'A', blocks: [{ t: 'text', paras: ['Remarks: worked <1900>.', 'no kind: here'] }] }] }, OPTS)
    expect(html).toContain('<div class="para"><span class="kind">Remarks</span><p>worked &lt;1900&gt;.</p></div><div class="para"><p>no kind: here</p></div>')
  })
})

describe('shared source and date', () => {
  it('one source and one date for every fact row: no column, one note; an empty Source column is dropped', () => {
    const facts = { t: 'facts', rows: [{ label: 'A', value: '1', source: 'S', date: 'fetched D' }, { label: 'B', value: '2', source: 'S', date: 'fetched D' }] }
    const empty = { t: 'table', columns: ['Type', 'Source'], rows: [['Shaft', ''], ['Adit', '']] }
    const html = renderSite({ v: 1, id: 'AMA-AAAAAAAAAA', slug: 'x', title: 'X', sections: [{ id: 'a', title: 'A', blocks: [facts, empty] }] }, OPTS)
    expect(html).not.toContain('class="how"')
    expect(html).toContain('<p class="note source">Source: S, fetched D</p>')
    expect(html).toContain('<tr><td>Shaft</td></tr>')
  })
})

describe('key facts', () => {
  it('uses key_facts (at most six) when given, leaving the facts sections whole; derives them otherwise', () => {
    const facts = { id: 'facts', title: 'Facts', blocks: [{ t: 'facts', rows: [{ label: 'Depth', value: '20 m' }] }] }
    const base = { v: 1, id: 'AMA-AAAAAAAAAA', slug: 'x', title: 'X', sections: [facts] }
    const key = Array.from({ length: 8 }, (_, i) => ({ label: `K${i}`, value: `v${i}`, doubtful: i === 1 }))
    const html = renderSite({ ...base, key_facts: [...key, { label: '', value: 'no label' }] }, OPTS)
    const tiles = html.match(/<dl class="tiles">.*?<\/dl>/s)![0]
    expect(tiles.match(/<dt>/g)).toHaveLength(6)
    expect(tiles).toContain('<div class="fact doubtful"><dt>K1</dt>')
    expect(html).toContain('<h2 id="s-facts">Facts</h2><dl class="kv">')
    const derived = renderSite(base, OPTS)
    expect(derived.match(/<dl class="tiles">.*?<\/dl>/s)![0]).toContain('<dt>Depth</dt>')
    expect(derived).not.toContain('id="s-facts"')
  })
})

describe('the live map band', () => {
  it('keeps its canvas box filling the band when the map library styles the box `position: relative`', async () => {
    const { readFileSync } = await import('node:fs')
    const css = readFileSync(new URL('../../src/styles/app.css', import.meta.url), 'utf8')
    // mapbox-gl.css sets `.mapboxgl-map { position: relative }` on the container, loaded after the page's stylesheet: a rule
    // of the same weight loses and the canvas box collapses to no height (a blank band). This rule must outrank it.
    expect(css).toMatch(/\.livemap > \.livemap-canvas \{ position: absolute; inset: 0; \}/)
  })

  it('a failure to start the map (no WebGL) is caught, and the band stays hidden', () => {
    const html = renderSite(byId('AMA-FTJOFWZTZC'), OPTS)
    expect(html).toContain('<div class="livemap" id="livemap" hidden')
    expect(html).toContain('s.onload=function(){try{start(c.mapboxToken)}catch(e){}}')
  })
})

describe('imagery', () => {
  // AMA-AV7MT7WMSC: a real site with synthetic chips, terrain views drawn from a made-up ground surface and a
  // hand-written reading (tests/fixtures/imagery/display)
  const p = byId('AMA-AV7MT7WMSC')
  const html = renderSite(p, OPTS)

  it('shows the two chips from the assets directory, with dates and credits, as a full-width section', () => {
    expect(html).toContain('<section class="card wide" aria-labelledby="s-imagery"><h2 id="s-imagery">Imagery</h2>')
    const imgs = html.match(/<img [^>]+>/g) ?? []
    expect(imgs).toHaveLength(4)
    expect(imgs[0]).toContain('src="/dossier-ama-assets/imagery/AMA-AV7MT7WMSC/current-')
    expect(imgs[0]).toContain('loading="lazy"')
    expect(imgs[1]).toContain('alt="Early satellite image centred on the recorded position of VULCAN TIN, 2 Jul 1988"')
    expect(html).toContain('<figcaption>Recent: 14 Aug 2026, Sentinel-2C, 10 m pixels<span class="credit">')
  })

  it('shows the terrain hillshade and its detail beside the chips, saying what model they come from', () => {
    const imgs = html.match(/<img [^>]+>/g) ?? []
    expect(imgs[2]).toContain('src="/dossier-ama-assets/imagery/AMA-AV7MT7WMSC/hillshade-')
    expect(imgs[2]).toContain('alt="Terrain view: a hillshade of the ground surface centred on the recorded position of VULCAN TIN"')
    expect(imgs[3]).toContain('src="/dossier-ama-assets/imagery/AMA-AV7MT7WMSC/hillshade_detail-')
    expect(html).toContain('<figcaption>Terrain: hillshade of the LiDAR-derived 5 m elevation model (synthetic, not survey data), surveyed 2019<span class="credit">')
    expect(html).toContain('The terrain detail is the central 640 m, lit from four directions with the relief exaggerated twice.')
  })

  it('folds the AI reading under a marked summary, with its confidence, basis and the note on safety', () => {
    const m = /<details class="inferred">(.*?)<\/details>/s.exec(html)
    expect(m).not.toBeNull()
    expect(m![1]).toMatch(/^<summary><span class="flag ai">AI reading<\/span>/)
    expect(m![1]).toContain('Confidence: Medium')
    expect(m![1]).toContain('Model claude-opus-5-5, prompt imagery-terrain-2, read 16 Dec 2026')
    expect(m![1]).toMatch(/<p><span class="kind">Ground surface<\/span> A mound at the centre with a shaft beside it[^<]*\(read from the LiDAR ground model\)\.<\/p>/)
    expect(m![1]).toContain('<td>Shafts</td><td>Visible</td>')
    expect(m![1]).toContain('It says nothing about safety, access or who owns the land.')
    expect(html).not.toContain('<details class="inferred" open')
  })

  it('keeps an image inside the assets directory, whatever the payload says', () => {
    for (const bad of ['/etc/x.jpg', '../x.jpg', 'imagery/../../x.jpg', 'https://evil.example/x.jpg', 'imagery/a/b.svg', 'imagery/a/b.jpg?x=1', 'javascript:x'])
      expect(assetPath(bad)).toBe('')
    expect(assetPath('imagery/AMA-1/current-abc.jpg')).toBe('imagery/AMA-1/current-abc.jpg')
    const evil = structuredClone(p) as any
    evil.sections.at(-1).blocks[0].items[0].src = 'https://evil.example/x.jpg'
    evil.sections.at(-1).blocks[0].items[1].alt = '"><script>alert(1)</script>'
    const out = renderSite(evil, OPTS)
    expect(out).not.toContain('evil.example')
    expect(out).not.toContain('<script>alert(1)')
    expect((out.match(/<img [^>]+>/g) ?? [])).toHaveLength(3)   // the other chip and the two terrain views
  })
})
