// SPIKE: bytes per column group of the explore file, raw and brotli (quality 5 and 11), to size a split.
import { readFileSync } from 'node:fs'
import { brotliCompressSync, constants } from 'node:zlib'
const j = JSON.parse(readFileSync(new URL('../public/dossier-ama-assets/data/explore/all.json', import.meta.url)))
const br = (s, q) => brotliCompressSync(Buffer.from(s), { params: { [constants.BROTLI_PARAM_QUALITY]: q } }).length
const groups = {
  'map + counts core (lon, lat, status, admin1, country, legacy)': ['lon', 'lat', 'status', 'admin1', 'country', 'legacy'],
  'facets (year, production, working_type, commodity)': ['year', 'production', 'working_type', 'commodity'],
  'id': ['id'],
  'name': ['name'],
}
const kib = (n) => (n / 1024).toFixed(0)
console.log('| group | raw KiB | brotli q5 KiB | brotli q11 KiB |\n|---|---:|---:|---:|')
let all = 0
for (const [g, keys] of Object.entries(groups)) {
  const s = JSON.stringify(Object.fromEntries(keys.map((k) => [k, j[k]])))
  all += s.length
  console.log(`| ${g} | ${kib(s.length)} | ${kib(br(s, 5))} | ${kib(br(s, 11))} |`)
}
const whole = JSON.stringify(j)
console.log(`| whole file | ${kib(whole.length)} | ${kib(br(whole, 5))} | ${kib(br(whole, 11))} |`)
