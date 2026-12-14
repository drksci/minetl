import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const ROOT = join(import.meta.dirname, '..', 'fixtures')
// site/: real payloads written by the data step (ama.sitepayload); site-synthetic/: edge cases written for these tests
export const DIRS = [join(ROOT, 'site'), join(ROOT, 'site-synthetic')]

/** Every fixture payload by its atlas id, real ones first, each group in id order. */
export function fixtures(dirs = DIRS): [string, Record<string, unknown>][] {
  return dirs.flatMap((d) => readdirSync(d).filter((f) => f.endsWith('.json')).sort()
    .map((f): [string, Record<string, unknown>] => [f.slice(0, -5), JSON.parse(readFileSync(join(d, f), 'utf8'))]))
}

export const REAL = fixtures([DIRS[0]])

export const OPTS = { base: 'dossier-ama', assets: 'dossier-ama-assets', host: 'drksci.com', noindex: false }
