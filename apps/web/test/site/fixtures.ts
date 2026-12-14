import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

export const FIXTURES = join(import.meta.dirname, '..', 'fixtures', 'site')

/** Every fixture payload by file name (without .json), in name order. */
export function fixtures(): [string, Record<string, unknown>][] {
  return readdirSync(FIXTURES).filter((f) => f.endsWith('.json')).sort()
    .map((f) => [f.slice(0, -5), JSON.parse(readFileSync(join(FIXTURES, f), 'utf8'))])
}

export const OPTS = { base: 'dossier-ama', assets: 'dossier-ama-assets', host: 'drksci.com', noindex: false }
