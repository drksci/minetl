// Screenshots of the landing and one source page at desktop (1280) and mobile (390), light and dark.
//   NODE_PATH=<dir with node_modules/playwright> node scripts/screenshots.mjs <base-url> <out-dir>
// Needs a Chromium Playwright can launch (AMA_BROWSER_CHANNEL=chrome uses the installed Chrome).
import { createRequire } from 'node:module'
import { mkdirSync } from 'node:fs'
const { chromium } = createRequire(import.meta.url)('playwright')

const [base, out] = process.argv.slice(2)
if (!base || !out) { console.error('usage: screenshots.mjs <base-url> <out-dir>'); process.exit(2) }
mkdirSync(out, { recursive: true })
const pages = { landing: '/dossier/minetl', source: '/dossier/minetl/sources/au/qld/minocc' }
const sizes = { desktop: { width: 1280, height: 900 }, mobile: { width: 390, height: 844 } }

const launch = { headless: true, ...(process.env.AMA_BROWSER_CHANNEL ? { channel: process.env.AMA_BROWSER_CHANNEL } : {}) }
const browser = await chromium.launch(launch)
try {
  for (const [pname, path] of Object.entries(pages)) for (const [sname, viewport] of Object.entries(sizes)) for (const scheme of ['light', 'dark']) {
    const ctx = await browser.newContext({ viewport, colorScheme: scheme, deviceScaleFactor: 1 })
    const page = await ctx.newPage()
    await page.goto(base + path, { waitUntil: 'load' })
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    await page.screenshot({ path: `${out}/${pname}-${sname}-${scheme}.png`, fullPage: true })
    console.log(`${pname} ${sname} ${scheme}: horizontal overflow ${overflow}px`)
    await ctx.close()
  }
} finally { await browser.close() }
