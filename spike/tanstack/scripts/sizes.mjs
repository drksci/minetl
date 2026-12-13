// SPIKE: JS per route, raw / gzip / brotli (brotli quality 11, as Cloudflare serves at best).
import { readFileSync, readdirSync } from 'node:fs'
import { gzipSync, brotliCompressSync, constants } from 'node:zlib'
const dir = new URL('../dist/client/dossier-ama-assets/_app/', import.meta.url).pathname
const files = readdirSync(dir).filter((f) => f.endsWith('.js'))
const size = (f) => { const b = readFileSync(dir + f); return { raw: b.length, gz: gzipSync(b, { level: 9 }).length, br: brotliCompressSync(b, { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }).length } }
const S = Object.fromEntries(files.map((f) => [f, size(f)]))
const pick = (re) => files.filter((f) => re.test(f))
const routes = {
  'landing /dossier-ama (prerendered)': pick(/^(index-[^.]+|dossier-ama-[A-Za-z0-9_]{8})\.js$/),
  'explorer /dossier-ama-explore (client route)': pick(/^(index|dossier-ama-explore|Explorer|engine\.worker)-/),
  'site page /dossier-ama-{slug} (on request)': pick(/^(index|dossier-ama-__slug_)-/),
}
const kb = (n) => (n / 1024).toFixed(1)
console.log('| file | raw KiB | gzip KiB | brotli KiB |\n|---|---:|---:|---:|')
for (const f of files) console.log(`| ${f} | ${kb(S[f].raw)} | ${kb(S[f].gz)} | ${kb(S[f].br)} |`)
console.log('\n| route | files | raw KiB | gzip KiB | brotli KiB |\n|---|---|---:|---:|---:|')
for (const [r, fs] of Object.entries(routes)) {
  const t = fs.reduce((a, f) => ({ raw: a.raw + S[f].raw, gz: a.gz + S[f].gz, br: a.br + S[f].br }), { raw: 0, gz: 0, br: 0 })
  console.log(`| ${r} | ${fs.join(', ')} | ${kb(t.raw)} | ${kb(t.gz)} | ${kb(t.br)} |`)
}
const srv = readFileSync(new URL('../dist/server/index.js', import.meta.url))
console.log(`\nWorker bundle dist/server/index.js: ${kb(srv.length)} KiB raw, ${kb(gzipSync(srv, { level: 9 }).length)} KiB gzip`)
