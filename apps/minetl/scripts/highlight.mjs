// Build step after build_snapshot.py: adds Shiki-highlighted HTML for each YAML file shown on a source page,
// so the Worker sends ready markup and ships no highlighter. Run from the repository root or apps/minetl.
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { codeToHtml } from 'shiki'

const dir = fileURLToPath(new URL('../src/data/sources/', import.meta.url))
const files = (await readdir(dir)).filter((f) => f.endsWith('.json'))
let n = 0
for (const f of files) {
  const doc = JSON.parse(await readFile(dir + f, 'utf8'))
  for (const part of [...doc.yaml, ...doc.proposed]) {
    part.html = await codeToHtml(part.text, { lang: 'yaml', theme: 'github-light' })
    n++
  }
  await writeFile(dir + f, JSON.stringify(doc, null, 1) + '\n')
}
console.log(`highlighted ${n} YAML files in ${files.length} sources`)
