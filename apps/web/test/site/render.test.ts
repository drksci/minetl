import { describe, expect, it } from 'vitest'
import { esc, renderSite, UNKNOWN_BLOCK } from '../../src/site/render'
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

  it.each(ALL)('%s has one h1, the safety notice, a canonical link on drksci.com and no script but JSON-LD', (_, payload) => {
    const html = renderSite(payload, OPTS)
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(html).toContain('<div class="notice" role="note"><b>Safety</b>')
    expect(html).toMatch(/<link rel="canonical" href="https:\/\/drksci\.com\/dossier-ama-[^"]+">/)
    expect(html.match(/<script/g)?.length ?? 0).toBe(html.includes('application/ld+json') ? 1 : 0)
  })

  it('full page: canonical, crumbs, JSON-LD Place and BreadcrumbList, sources, nearby, explorer', () => {
    const html = renderSite(byId('2t645rto4x'), OPTS)
    expect(html).toContain('<link rel="canonical" href="https://drksci.com/dossier-ama-queensland-burra-west-gold-shaft-2t645rto4x">')
    expect(html).toContain('<title>Burra West: abandoned gold shaft, Queensland</title>')
    expect(html).not.toContain('noindex')
    const ld = ldOf(html)
    const place = ld['@graph'].find((g: any) => g['@type'] === 'Place')
    expect(place.geo).toEqual({ '@type': 'GeoCoordinates', latitude: -20.07412, longitude: 146.26431 })
    expect(place.isBasedOn).toHaveLength(2)
    const crumbs = ld['@graph'].find((g: any) => g['@type'] === 'BreadcrumbList').itemListElement
    expect(crumbs.map((c: any) => c.item)).toEqual([
      'https://drksci.com/dossier-ama', 'https://drksci.com/dossier-ama-queensland', 'https://drksci.com/dossier-ama-gold-in-queensland',
      'https://drksci.com/dossier-ama-queensland-burra-west-gold-shaft-2t645rto4x'])
    expect(html).toContain('<li aria-current="page">Burra West</li>')
    expect(html).toContain('<a class="cta" href="/dossier-ama-explore?sel=AMA-2T645RTO4X">Open in the explorer</a>')
    expect(html).toContain('id="sources"')
    expect(html.match(/<ol class="sites">.*?<\/ol>/s)![0].match(/<li>/g)).toHaveLength(8)
    expect(html).toContain('<p class="note">And 12 more not shown.</p>')
    expect(html).toContain('<div class="scroll" role="region" tabindex="0" aria-label="Production by year">')
  })

  it('doubtful values are marked with their note, never plain', () => {
    const html = renderSite(byId('2t645rto4x'), OPTS)
    const row = html.match(/<tr class="doubtful">.*?<\/tr>/s)![0]
    expect(row).toContain('<span class="flag">Doubtful</span> <span class="v">182 m</span>')
    expect(row).toContain('<span class="why">A 1902 report gives 240 m; the register&#39;s figure is shown.</span>')
    expect(html.match(/class="doubtful"/g)).toHaveLength(1)
  })

  it('minimal page: empty slug gives /<base>-<id>, the site crumb is added, no empty sections', () => {
    const html = renderSite(byId('g4o3k42r22'), OPTS)
    expect(html).toContain('href="https://drksci.com/dossier-ama-g4o3k42r22"')
    expect(html).toContain('<li aria-current="page">1080</li>')
    expect(html).not.toContain('Nearby sites')
    expect(html).toContain('No source is recorded for this site.')
    expect(ldOf(html)['@graph'][0].geo).toBeUndefined()
  })

  it('noindex on any other host', () => {
    const html = renderSite(byId('2t645rto4x'), { ...OPTS, noindex: true })
    expect(html).toContain('<meta name="robots" content="noindex">')
  })
})

describe('escaping', () => {
  const html = renderSite(byId('xssaaaaaa2'), OPTS)
  const outsideLd = html.replace(/<script type="application\/ld\+json">.*?<\/script>/s, '')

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
    expect(scripts).toHaveLength(1)
    const ld = ldOf(html)
    expect(ld['@graph'][0].name).toBe(byId('xssaaaaaa2').title)
    expect(ld['@graph'][0].geo.longitude).toBe(121.4)
  })
})

describe('unknown input', () => {
  it('an unknown block type renders a note in its place', () => {
    const html = renderSite(byId('wideaaaa77'), OPTS)
    expect(html.split(UNKNOWN_BLOCK)).toHaveLength(2) // {"t":"chart"} and {"nope":true} noted once; {"t":"facts"} with no rows renders nothing
    expect(html).toContain('<th scope="col">Commodities</th>')
  })

  it('a payload of another version renders the fallback page, noindex', () => {
    const html = renderSite(byId('vtwoaaaaa3'), OPTS)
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
    // a shard of 135 sites (the mean at two id characters) as large as the largest fixture: the parse a cold request pays
    const big = ALL.map(([, p]) => JSON.stringify(p)).sort((x, y) => y.length - x.length)[0]
    const shard = `{${Array.from({ length: 135 }, (_, i) => `"s${i}":${big}`).join(',')}}`
    const t0 = performance.now()
    for (let i = 0; i < 20; i++) JSON.parse(shard)
    rows.push(`shard of 135 x largest payload: ${shard.length} bytes, ${((performance.now() - t0) / 20).toFixed(2)} ms/parse`)
    console.log(`site renderer (Node, mean of 500):\n  ${rows.join('\n  ')}`)
  })
})
