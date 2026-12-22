// The host site owns every path of drksci.com that the Worker's route does not name: a request the browser makes
// outside it is answered by the host's 404 page.
import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import config, { start } from '../vite.config'

const wrangler = readFileSync(new URL('../wrangler.jsonc', import.meta.url), 'utf8')
const route = wrangler.match(/"pattern": "drksci\.com(\/[^"*]*)\*"/)![1]

test('server functions and built files are under the production route', () => {
  expect(start.serverFns.base.startsWith(`${route}/`)).toBe(true)
  expect(`/${config.build!.assetsDir}`.startsWith(`${route}/`)).toBe(true)
})
