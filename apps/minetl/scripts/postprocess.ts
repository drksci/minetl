// Build step after build_snapshot.py, run with Node's type stripping: names each source's country in English
// (the same countryName the slugs use) and adds Shiki-highlighted HTML for each YAML file a source page shows.
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { codeToHtml } from 'shiki'
import { countryName } from '../src/lib/ids.ts'

const DATA = new URL('../src/data/', import.meta.url)
const read = async (p: string) => JSON.parse(await readFile(new URL(p, DATA), 'utf8'))
const write = (p: string, v: unknown) => writeFile(new URL(p, DATA), JSON.stringify(v, null, 1) + '\n')
const docs = async (dir: string) => (await readdir(new URL(`${dir}/`, DATA))).filter((f) => f.endsWith('.json')).map((f) => `${dir}/${f}`)

const catalog = await read('catalog.json')
for (const s of catalog.sources) s.country_name = countryName(s.country)
await write('catalog.json', catalog)

let highlighted = 0
const sourceDocs = await docs('sources')
for (const f of sourceDocs) {
  const s = await read(f)
  s.overview.country_name = countryName(s.overview.country)
  for (const part of [...s.yaml, ...s.proposed]) {
    part.html = await codeToHtml(part.text, { lang: 'yaml', theme: 'github-light' })
    highlighted++
  }
  await write(f, s)
}
console.log(`highlighted ${highlighted} YAML files in ${sourceDocs.length} sources`)
