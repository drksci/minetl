// Build step after build_snapshot.py, run with Node's type stripping: names each source's country in English
// (the same countryName the slugs use), draws the maps as SVG paths (d3-geo over Natural Earth from world-atlas),
// and adds Shiki-highlighted HTML for each YAML file a source page shows. The Worker ships markup, no map or
// highlighter code.
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { geoBounds, geoEqualEarth, geoMercator, geoPath, type GeoPermissibleObjects } from 'd3-geo'
import isoCountries from 'i18n-iso-countries'
import { codeToHtml } from 'shiki'
import { feature } from 'topojson-client'
import w110 from 'world-atlas/countries-110m.json' with { type: 'json' }
import w50 from 'world-atlas/countries-50m.json' with { type: 'json' }
import { countryName } from '../src/lib/ids.ts'

const DATA = new URL('../src/data/', import.meta.url)
const read = async (p: string) => JSON.parse(await readFile(new URL(p, DATA), 'utf8'))
const write = (p: string, v: unknown) => writeFile(new URL(p, DATA), JSON.stringify(v, null, 1) + '\n')
const docs = async (dir: string) => (await readdir(new URL(`${dir}/`, DATA))).filter((f) => f.endsWith('.json')).map((f) => `${dir}/${f}`)

const catalog = await read('catalog.json')
for (const s of catalog.sources) s.country_name = countryName(s.country)
await write('catalog.json', catalog)
const snapshot = await read('snapshot.json')
for (const s of snapshot.sources) s.country_name = countryName(s.country)
await write('snapshot.json', snapshot)

type Country = GeoJSON.Feature<GeoJSON.Geometry, { name: string }> & { id?: string }
// biome-ignore lint: topojson types are loose
const countriesOf = (topo: any): Country[] => (feature(topo, topo.objects.countries) as unknown as GeoJSON.FeatureCollection<GeoJSON.Geometry, { name: string }>).features as Country[]
const alpha2 = (c: Country) => (c.id ? isoCountries.numericToAlpha2(c.id) : undefined)

// The world, for the index: every country but Antarctica, Equal Earth.
{
  const land = countriesOf(w110).filter((c) => c.id !== '010')
  const width = 960
  const projection = geoEqualEarth().fitWidth(width, { type: 'FeatureCollection', features: land })
  const path = geoPath(projection).digits(0)
  const [[, y0], [, y1]] = path.bounds({ type: 'FeatureCollection', features: land })
  const height = Math.ceil(y1 - y0)
  projection.translate([projection.translate()[0], projection.translate()[1] - y0])
  await write('world.json', { width, height, countries: land.map((c) => ({ id: alpha2(c) ?? null, name: c.properties.name, d: path(c) ?? '' })) })
}

// A source's sites, for its page: the sampled positions over the land around them, Mercator fitted to the sites.
const detailed = countriesOf(w50)
function sourceMap(points: [number, number][]) {
  const width = 640
  const height = 440
  const sites: GeoPermissibleObjects = { type: 'MultiPoint', coordinates: points }
  const projection = geoMercator().fitExtent([[24, 24], [width - 24, height - 24]], sites)
  const path = geoPath(projection).digits(0)
  const [[w, s], [e, n]] = geoBounds(sites)
  const pad = 1
  const near = detailed.filter((c) => {
    const [[cw, cs], [ce, cn]] = geoBounds(c)
    return ce >= w - pad && cw <= e + pad && cn >= s - pad && cs <= n + pad
  })
  return {
    width, height,
    land: near.map((c) => path(c) ?? '').filter(Boolean),
    points: [...new Set(points.map((p) => (projection(p) ?? [0, 0]).map(Math.round).join(',')))].map((p) => p.split(',').map(Number)),
  }
}

let highlighted = 0
const sourceDocs = await docs('sources')
for (const f of sourceDocs) {
  const s = await read(f)
  s.overview.country_name = countryName(s.overview.country)
  s.map = s.positions?.length ? sourceMap(s.positions) : null
  delete s.positions
  for (const part of [...s.yaml, ...s.proposed]) {
    part.html = await codeToHtml(part.text, { lang: 'yaml', theme: 'github-light' })
    highlighted++
  }
  await write(f, s)
}
console.log(`highlighted ${highlighted} YAML files in ${sourceDocs.length} sources`)
