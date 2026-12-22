// The current-edition pointer (DELIVERY.md section 5): one KV key per dataset, `current/<dataset>`, holding the
// edition id, the commit sha its files are read at, and the edition manifest's hash. It is the only mutable thing the
// service reads. The webhook and the 15-minute cron move it; each isolate keeps a value for 60 seconds.
//
// Where a pointer comes from: the dataset that publishes editions (`editions` in DATA_DATASETS, itself by default)
// has `editions/current.json` at its head commit. For that dataset the pointer's sha is the head (it holds the
// edition's files, cards and manifest); for a dataset whose files live in another repository the sha is the one
// `commits` names for that repository. A `held` edition never becomes current (D117).
import type { DataDeps, Dataset } from './deps'
import { headSha, jsonAt, NotFound, SHA, Unavailable } from './hub'

export interface Pointer {
  dataset: string
  repo: string
  edition: string
  sha: string
  manifest_sha256: string | null
  moved_at: string
  /** Set by hand for a rollback (`wrangler kv key put`): the webhook and the cron then leave the pointer alone. */
  pinned?: boolean
}

/** `editions/current.json`, as minetl's Job and any consumer's build write it (only the fields read here). */
interface CurrentJson {
  edition?: unknown
  commits?: Record<string, unknown>
  manifest_sha256?: unknown
  held?: unknown
}

export const CURRENT_PATH = 'editions/current.json'
const MEMO_MS = 60_000
const key = (dataset: string) => `current/${dataset}`

const memo = new Map<string, { value: Pointer | null; at: number }>()
export function forgetPointers() { memo.clear() }

/** Edition ids order as (date, n, atlas revision): `2026-12-21.1` < `2026-12-21.2` < `2026-12-21.2+a1`. */
export function compareEditions(a: string, b: string): number {
  const parse = (s: string) => {
    const m = /^(\d{4}-\d{2}-\d{2})\.(\d+)(?:\+a(\d+))?$/.exec(s)
    return m ? [m[1] as string, Number(m[2]), Number(m[3] ?? 0)] as const : null
  }
  const x = parse(a), y = parse(b)
  if (!x || !y) return a === b ? 0 : a < b ? -1 : 1
  if (x[0] !== y[0]) return x[0] < y[0] ? -1 : 1
  return x[1] - y[1] || x[2] - y[2]
}

async function stored(deps: DataDeps, dataset: string): Promise<Pointer | null> {
  const raw = await deps.kv.get(key(dataset), { cacheTtl: 60 })
  return raw ? (JSON.parse(raw) as Pointer) : null
}

/** The datasets whose pointer one `editions/current.json` sets. */
export const followers = (deps: DataDeps, root: string): Dataset[] => [...deps.datasets.values()].filter((d) => d.editions === root)

/**
 * Re-read `editions/current.json` at the head of `root`'s repository and move the pointers it sets.
 * Returns the pointers that moved. The request that triggered this (a webhook body) is never trusted: what the Hub
 * holds is the only input, so a forged, repeated or out-of-order delivery changes nothing.
 *
 * `hint` is the commit a webhook says was just pushed. A delivery arrives the moment the commit lands, and the Hub's
 * `revision/main` can still name the commit before it: the pointer then stayed where it was until the cron, up to
 * 15 minutes later (editions 2026-12-22.7 and .9). The hint only says where else to look: `editions/current.json` is
 * read from the Hub at that commit too, and the newer edition of the two wins. A commit that is not in the
 * repository reads as nothing.
 */
export async function refresh(deps: DataDeps, root: string, hint?: string): Promise<Pointer[]> {
  const ds = deps.datasets.get(root)
  if (!ds) throw new NotFound(`unknown dataset ${root}`)
  const at = async (sha: string): Promise<{ sha: string; edition: string; current: CurrentJson } | null> => {
    const current = await jsonAt<CurrentJson>(deps, ds.repo, sha, CURRENT_PATH)
    return current.held === true || typeof current.edition !== 'string' ? null : { sha, edition: current.edition, current }
  }
  let found: Awaited<ReturnType<typeof at>> = null
  try {
    const top = await headSha(deps, ds.repo)
    found = await at(top)
    if (hint && SHA.test(hint) && hint !== top) {
      const hinted = await at(hint).catch((e) => { if (e instanceof NotFound) return null; throw e })
      if (hinted && (!found || compareEditions(hinted.edition, found.edition) > 0)) found = hinted
    }
  } catch (e) {
    if (e instanceof NotFound) return [] // no repository or no edition published yet: nothing to point at
    throw e
  }
  if (!found) return []
  const { sha: head, edition, current } = found
  const moved: Pointer[] = []
  for (const d of followers(deps, root)) {
    const sha = d.name === root ? head : current.commits?.[d.repo]
    if (typeof sha !== 'string' || !SHA.test(sha)) continue
    const prev = await stored(deps, d.name)
    if (prev?.pinned) continue
    if (prev && (compareEditions(edition, prev.edition) < 0 || (prev.edition === edition && prev.sha === sha))) {
      memo.set(d.name, { value: prev, at: deps.now() })
      continue
    }
    const next: Pointer = {
      dataset: d.name, repo: d.repo, edition, sha,
      manifest_sha256: typeof current.manifest_sha256 === 'string' ? current.manifest_sha256 : null,
      moved_at: new Date(deps.now()).toISOString(),
    }
    await deps.kv.put(key(d.name), JSON.stringify(next))
    memo.set(d.name, { value: next, at: deps.now() })
    moved.push(next)
  }
  return moved
}

/** Refresh every dataset that publishes editions (the cron backstop). Errors are per root, never thrown. */
export async function refreshAll(deps: DataDeps): Promise<{ moved: Pointer[]; failed: string[] }> {
  const roots = [...new Set([...deps.datasets.values()].map((d) => d.editions))]
  const moved: Pointer[] = [], failed: string[] = []
  for (const r of roots) {
    try { moved.push(...(await refresh(deps, r))) } catch { failed.push(r) }
  }
  return { moved, failed }
}

/**
 * The current pointer of a dataset: isolate memory (60 s), else KV, else read from the Hub once (first use, or KV
 * lost). Null when the dataset has published no edition. Throws Unavailable when neither KV nor the Hub answers.
 */
export async function pointer(deps: DataDeps, dataset: string): Promise<Pointer | null> {
  const ds = deps.datasets.get(dataset)
  if (!ds) throw new NotFound(`unknown dataset ${dataset}`)
  const hit = memo.get(dataset)
  if (hit && deps.now() - hit.at < MEMO_MS) return hit.value
  let value: Pointer | null = null
  try {
    value = await stored(deps, dataset)
  } catch {
    value = hit?.value ?? null // KV unavailable: the isolate's last value, then the Hub
  }
  if (!value) {
    try {
      await refresh(deps, ds.editions)
    } catch (e) {
      if (hit) return hit.value
      throw e instanceof Unavailable ? e : new Unavailable(String(e))
    }
    value = memo.get(dataset)?.value ?? null
  }
  memo.set(dataset, { value, at: deps.now() })
  return value
}
