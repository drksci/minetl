// Local development only: pack the site fixtures (test/fixtures/site/*.json, one payload each) into data shards under
// public/, where the data step writes the real ones, so `npm run build` and `wrangler dev` serve the fixture pages.
//   node scripts/pack-site-fixtures.ts
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { bucketOf, shardPath } from '../src/site/bucket.ts'

const root = join(import.meta.dirname, '..')
const dir = join(root, 'test', 'fixtures', 'site')
const summary = JSON.parse(readFileSync(join(root, 'public', 'dossier-ama-assets', 'data', 'pages', 'summary.json'), 'utf8'))
const assets = `${summary.base}-assets`
const shards = new Map<string, Record<string, unknown>>()
for (const f of readdirSync(dir).filter((n) => n.endsWith('.json')).sort()) {
  const p = JSON.parse(readFileSync(join(dir, f), 'utf8'))
  const path = shardPath(assets, bucketOf(p.id)!)
  shards.set(path, { ...shards.get(path), [p.id]: p })
}
for (const [path, data] of shards) {
  const out = join(root, 'public', path)
  mkdirSync(join(out, '..'), { recursive: true })
  writeFileSync(out, JSON.stringify(data))
}
console.log(`packed ${[...shards.values()].reduce((n, s) => n + Object.keys(s).length, 0)} fixtures into ${shards.size} shards`)
