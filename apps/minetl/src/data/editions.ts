// Edition id -> the commit its files are read at, from the edition manifest `editions/<edition>.json` that the
// publishing dataset keeps for every edition (its `commits` map). Immutable once known, so kept per isolate.
import type { DataDeps, Dataset } from './deps'
import { jsonAt, NotFound, SHA } from './hub'
import { pointer } from './pointer'

const known = new Map<string, string>()

export async function editionSha(deps: DataDeps, ds: Dataset, edition: string): Promise<string | null> {
  if (!/^[0-9A-Za-z.+-]+$/.test(edition)) return null
  const k = `${ds.name}@${edition}`
  const hit = known.get(k)
  if (hit) return hit
  const root = deps.datasets.get(ds.editions) as Dataset
  const rootPtr = await pointer(deps, root.name)
  if (!rootPtr) return null
  const own = await pointer(deps, ds.name)
  let sha: string | null = own && own.edition === edition ? own.sha : null
  if (!sha) {
    try {
      const m = await jsonAt<{ commits?: Record<string, unknown> }>(deps, root.repo, rootPtr.sha, `editions/${edition}.json`)
      const c = m.commits?.[ds.repo]
      sha = typeof c === 'string' && SHA.test(c) ? c : null
    } catch (e) {
      if (!(e instanceof NotFound)) throw e
    }
  }
  if (sha) known.set(k, sha)
  return sha
}
