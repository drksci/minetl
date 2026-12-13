// SPIKE ONLY. Stands in for the Python step that would write page data as JSON (SPEC-APP section 1).
// Copies the real explore file into public/, writes a landing summary and site-card shards.
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs'
import { execFileSync } from 'node:child_process'

const repo = new URL('../../../', import.meta.url).pathname
const local = repo + 'data/gold/explore/all.json'
const raw = existsSync(local)
  ? readFileSync(local, 'utf8')
  : execFileSync('git', ['-C', repo, 'show', 'origin/claude/m1-explorer-redesign:data/gold/explore/all.json'], { encoding: 'utf8', maxBuffer: 64 << 20 })
const j = JSON.parse(raw)
const out = new URL('../public/dossier-ama-assets/data/', import.meta.url).pathname
mkdirSync(out + 'explore', { recursive: true })
mkdirSync(out + 'cards', { recursive: true })
writeFileSync(out + 'explore/all.json', raw)

const slugWords = (parts) => {
  const words = []
  for (const p of parts) for (const w of (p || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').split('-')) if (w && !words.includes(w)) words.push(w)
  let s = ''
  for (const w of words) { if (s.length + w.length + (s ? 1 : 0) > 80) break; s += (s ? '-' : '') + w }
  return s
}
const cv = j.commodity.values
let off = 0
const shards = {}
const regionCount = new Map()
const sample = []
for (let i = 0; i < j.n; i++) {
  const id = j.id[i].toLowerCase()
  const a1 = j.admin1.i[i]
  const region = j.admin1.names[a1]
  const commodities = []
  for (let k = 0; k < j.commodity.n[i]; k++) { const v = cv[j.commodity.v[off + k]]; commodities.push(v.name || v.code) }
  off += j.commodity.n[i]
  const desc = slugWords([region, j.name[i], commodities[0]])
  const slug = (desc ? desc + '-' : '') + id
  const card = { id, slug, name: j.name[i] || '(unnamed)', status: j.status.labels[j.status.i[i]], region, year: j.year[i] || null, commodities, lon: j.lon[i], lat: j.lat[i] }
  ;(shards[id.slice(0, 2)] ||= {})[id] = card
  const code = j.admin1.values[a1]
  if (code) regionCount.set(code, (regionCount.get(code) || 0) + 1)
  if (i % 9000 === 0) sample.push({ slug, name: card.name })
}
for (const [k, v] of Object.entries(shards)) writeFileSync(out + `cards/${k}.json`, JSON.stringify(v))
const regions = [...regionCount].map(([code, n]) => ({ code, n, name: j.admin1.names[j.admin1.values.indexOf(code)] })).sort((a, b) => b.n - a.n)
mkdirSync(new URL('../src/generated/', import.meta.url).pathname, { recursive: true })
writeFileSync(new URL('../src/generated/summary.json', import.meta.url).pathname, JSON.stringify({ n: j.n, regions, sample }))
console.log(`explore file ${(raw.length / 1e6).toFixed(1)} MB, ${j.n} sites, ${Object.keys(shards).length} card shards`)
