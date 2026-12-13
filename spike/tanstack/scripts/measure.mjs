// SPIKE: time to first results row, cold, in headless Chromium, for the spike and for the current
// explorer (#35) served by the same brotli server. Usage: node scripts/measure.mjs <baseline site dir>
import { createRequire } from 'node:module'
// the sandbox's preinstalled Playwright (not a dependency of the spike)
const { chromium } = createRequire(import.meta.url)('playwright')
import { serve } from './serve.mjs'
import { writeFileSync } from 'node:fs'

const baselineDir = process.argv[2]
const PROFILES = {
  unthrottled: null,
  // a mid-range phone on 4G: 9 Mbit/s down, 1.5 up, 60 ms RTT, CPU 4x slower than this host
  '4g-cpu4x': { down: 9e6 / 8, up: 1.5e6 / 8, rtt: 60, cpu: 4 },
}
const RUNS = 3
const targets = [
  { name: 'spike (TanStack Start, client route)', port: 4310, root: 'dist/client', path: '/dossier-ama-explore', row: '[data-row]', region: { select: 'select[aria-label=Region]', count: 'header strong' } },
  ...(baselineDir ? [{ name: 'current explorer (#35, vanilla)', port: 4311, root: baselineDir, path: '/', row: '.vl-rows [data-i]' }] : []),
]
const servers = await Promise.all(targets.map((t) => serve(t.root, t.port)))
const browser = await chromium.launch()
const out = []
for (const t of targets) for (const [pname, prof] of Object.entries(PROFILES)) for (let run = 0; run < RUNS; run++) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } })
  const page = await ctx.newPage()
  let bytes = 0
  page.on('response', async (r) => { const l = Number(r.headers()['content-length'] || 0); bytes += l })
  const cdp = await ctx.newCDPSession(page)
  if (prof) {
    await cdp.send('Network.enable')
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: prof.rtt, downloadThroughput: prof.down, uploadThroughput: prof.up })
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: prof.cpu })
  }
  await page.addInitScript((sel) => {
    new MutationObserver((_, o) => { if (document.querySelector(sel)) { (window).__firstRow = performance.now(); o.disconnect() } }).observe(document, { childList: true, subtree: true })
  }, t.row)
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`http://localhost:${t.port}${t.path}`, { waitUntil: 'commit' })
  try { await page.waitForFunction(() => (window).__firstRow, null, { timeout: 120000, polling: 50 }) } catch { errors.push('timeout') }
  // a filter change through the URL to the table on screen (the spike's stand-in for a facet update)
  let filterMs = null
  if (t.region) {
    filterMs = await page.evaluate(async (sel) => {
      const el = document.querySelector(sel.select), out = document.querySelector(sel.count)
      const before = out.textContent, t0 = performance.now()
      el.value = 'AU-QLD'; el.dispatchEvent(new Event('change', { bubbles: true }))
      while (out.textContent === before) await new Promise((r) => requestAnimationFrame(r))
      await new Promise((r) => requestAnimationFrame(r))
      return Math.round(performance.now() - t0)
    }, t.region)
  }
  const m = await page.evaluate(() => ({ firstRow: Math.round((window).__firstRow || -1), fcp: Math.round(performance.getEntriesByName('first-contentful-paint')[0]?.startTime || -1), ds: { ...document.body.dataset } }))
  out.push({ target: t.name, profile: pname, run, filterMs, ...m, kib: Math.round(bytes / 1024), errors: errors.slice(0, 2) })
  console.log(JSON.stringify(out.at(-1)))
  await ctx.close()
}
await browser.close()
servers.forEach((s) => s.close())
writeFileSync(new URL('../measurements/first-row.json', import.meta.url), JSON.stringify(out, null, 1))
