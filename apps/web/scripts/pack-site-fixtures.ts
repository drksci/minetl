// Local development only: pack the site fixtures (test/fixtures/site and site-synthetic, one payload each) into data
// shards and their index under public/, where the data step writes the real ones, so `npm run build` and a local preview
// serve the fixture pages.   node scripts/pack-site-fixtures.ts
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { bucketOf, indexPath, shardPath } from '../src/site/bucket.ts'

const N = 7
const root = join(import.meta.dirname, '..')
const summary = JSON.parse(readFileSync(join(root, 'public', 'dossier-ama-assets', 'data', 'pages', 'summary.json'), 'utf8'))
const assets = `${summary.base}-assets`
const files = new Map<string, Record<string, unknown>>()
let sites = 0
for (const d of ['site', 'site-synthetic']) {
  const dir = join(root, 'test', 'fixtures', d)
  for (const f of readdirSync(dir).filter((n) => n.endsWith('.json')).sort()) {
    const p = JSON.parse(readFileSync(join(dir, f), 'utf8'))
    const path = shardPath(assets, bucketOf(p.id, N)!)
    files.set(path, { ...files.get(path), [p.id]: p })
    sites++
  }
}
files.set(indexPath(assets), { v: 1, n: N, edition: 'fixtures', sites })
for (const [path, data] of files) {
  const out = join(root, 'public', path)
  mkdirSync(join(out, '..'), { recursive: true })
  writeFileSync(out, JSON.stringify(data))
}
console.log(`packed ${sites} fixtures into ${files.size - 1} shards of ${N}`)
