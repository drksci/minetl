// Build step after build_snapshot.py, run with Node's type stripping: names countries the catalogue gives only as
// codes (Intl.DisplayNames), mints every page's slug with the one function in src/lib/ids.ts, writes those slugs
// into the JSON that links to the page, and adds Shiki-highlighted HTML for each YAML file a source page shows.
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { codeToHtml } from 'shiki'
import { slugIndex, type PageRef } from '../src/lib/ids.ts'

const DATA = new URL('../src/data/', import.meta.url)
const read = async (p: string) => JSON.parse(await readFile(new URL(p, DATA), 'utf8'))
const write = (p: string, v: unknown) => writeFile(new URL(p, DATA), JSON.stringify(v, null, 1) + '\n')
const docs = async (dir: string) => (await readdir(new URL(`${dir}/`, DATA))).filter((f) => f.endsWith('.json')).map((f) => `${dir}/${f}`)

// catalog/sources/xx.yaml: "xx = global".
const regions = new Intl.DisplayNames(['en'], { type: 'region' })
const countryName = (code: string, given?: string | null) => {
  if (given && given.toUpperCase() !== code.toUpperCase()) return given
  if (code.toUpperCase() === 'XX') return 'Global'
  const name = regions.of(code.toUpperCase())
  return name && name !== code.toUpperCase() ? name : code.toUpperCase()
}

const catalog = await read('catalog.json')
const ontology = await read('ontology.json')
for (const s of catalog.sources) s.country_name = countryName(s.country, s.country_name)
const names = new Map<string, string>(catalog.sources.map((s: { country: string; country_name: string }) => [s.country.toUpperCase(), s.country_name]))

const refs: PageRef[] = [
  ...catalog.sources.map((s: { id: string; urn: string }) => ({ kind: 'source', urn: s.urn, key: s.id })),
  ...catalog.datasets.map((d: { repo: string; urn: string }) => ({ kind: 'dataset', urn: d.urn, key: d.repo })),
  ...ontology.vocabularies.map((v: { urn_id: string }) => ({ kind: 'vocabulary', urn: `urn:minetl:vocabulary:${v.urn_id}`, key: v.urn_id })),
  ...catalog.tables.map((t: { id: string; urn: string }) => ({ kind: 'table', urn: t.urn, key: t.id })),
]
const pages = slugIndex(refs, { countryName: (code) => names.get(code) })
const slugOfUrn = new Map([...pages].map(([slug, ref]) => [ref.urn, slug]))
const slug = (urn: string) => {
  const s = slugOfUrn.get(urn)
  if (!s) throw new Error(`no page for ${urn}`)
  return s
}

for (const s of catalog.sources) s.slug = slug(s.urn)
for (const t of catalog.tables) t.slug = slug(t.urn)
for (const d of catalog.datasets) d.slug = slug(d.urn)
for (const v of ontology.vocabularies) v.slug = slug(`urn:minetl:vocabulary:${v.urn_id}`)
await write('catalog.json', catalog)
await write('ontology.json', ontology)
await write('pages.json', Object.fromEntries(pages))
await write('vocabulary-slugs.json', Object.fromEntries(ontology.vocabularies.map((v: { urn_id: string; slug: string }) => [v.urn_id, v.slug])))

const sourceSlug = new Map<string, string>(catalog.sources.map((s: { id: string; slug: string }) => [s.id, s.slug]))
for (const f of await docs('tables')) {
  const t = await read(f)
  t.slug = slug(t.urn)
  t.source_slug = t.source ? (sourceSlug.get(t.source) ?? null) : null
  t.dataset_slug = slug(`urn:minetl:dataset:${t.dataset}`)
  await write(f, t)
}
for (const f of await docs('vocabularies')) {
  const v = await read(f)
  v.slug = slug(`urn:minetl:vocabulary:${v.urn_id}`)
  await write(f, v)
}
let highlighted = 0
const sourceDocs = await docs('sources')
for (const f of sourceDocs) {
  const s = await read(f)
  s.overview.country_name = countryName(s.overview.country, s.overview.country_name)
  s.slug = slug(s.overview.urn)
  s.table_slugs = s.tables.map((id: string) => slug(`urn:minetl:table:${id}`))
  for (const part of [...s.yaml, ...s.proposed]) {
    part.html = await codeToHtml(part.text, { lang: 'yaml', theme: 'github-light' })
    highlighted++
  }
  await write(f, s)
}
const unnamed = [...new Set(catalog.sources.filter((s: { country: string; country_name: string }) => s.country_name === s.country.toUpperCase()).map((s: { country: string }) => s.country))]
console.log(`${pages.size} page slugs; ${unnamed.length} countries without an English name; highlighted ${highlighted} YAML files in ${sourceDocs.length} sources`)
