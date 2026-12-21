// Screenshots of the key pages at 1280 and 390 px wide (full page), for review and for the pull request.
// Usage: node scripts/screenshots.mjs [base URL, default http://localhost:4317] [names...]
import { chromium } from 'playwright'

const base = process.argv[2] ?? 'http://localhost:4317'
const only = process.argv.slice(3)
const PAGES = {
  index: '/dossier/minetl',
  ontology: '/dossier/minetl/ontology',
  vocabulary: '/dossier/minetl/vocabularies/site-status',
  table: '/dossier/minetl/tables/sources/au/qld/minocc/harmonised',
  source: '/dossier/minetl/sources/au/qld/minocc',
}
const out = new URL('../docs/screenshots/', import.meta.url)
// A local Chromium already on this machine may be used instead of the one this Playwright version pins: PW_CHROMIUM=<path>.
const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {})
for (const width of [1280, 390]) {
  const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 900 }, deviceScaleFactor: 1 })
  for (const [name, path] of Object.entries(PAGES)) {
    if (only.length && !only.includes(name)) continue
    const res = await page.goto(base + path, { waitUntil: 'networkidle' })
    await page.waitForTimeout(name === 'ontology' ? 4000 : 300)
    const file = new URL(`${name}-${width}${process.env.TOP ? '-top' : ''}.png`, process.env.TOP ? new URL(process.env.TOP) : out)
    await page.screenshot({ path: file.pathname, fullPage: !process.env.TOP })
    console.log(res?.status(), name, width, file.pathname)
  }
  await page.close()
}
await browser.close()
