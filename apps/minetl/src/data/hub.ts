// The one Hub reader of the data service: a repository's head commit, and files at a commit (immutable).
// `resolve/<sha>/<path>` answers a redirect to the Hub's CDN; fetch follows it (two subrequests, DELIVERY.md section 2).
import type { DataDeps } from './deps'

const HUB = 'https://huggingface.co'
const TIMEOUT_MS = 10_000

/** The file or commit does not exist: a 404 for the caller, never cached. */
export class NotFound extends Error {}
/** The Hub failed or asked us to wait: a 503 for the caller, with Retry-After. */
export class Unavailable extends Error {
  constructor(message: string, readonly retryAfter = 60) { super(message) }
}

// After a 429 the service stops asking the Hub until this time (isolate memory; DELIVERY.md section 8).
let backoffUntil = 0

export const SHA = /^[0-9a-f]{40}$/

/** Each path segment encoded on its own, so `cards/urn:minetl:table:registry/sites.json` keeps its slashes. */
export const encodePath = (path: string) => path.split('/').map(encodeURIComponent).join('/')

export const resolveUrl = (repo: string, sha: string, path: string) => `${HUB}/datasets/${repo}/resolve/${sha}/${encodePath(path)}`

async function get(deps: DataDeps, url: string, headers: Record<string, string> = {}): Promise<Response> {
  if (deps.now() < backoffUntil) throw new Unavailable('the Hub asked us to wait', Math.ceil((backoffUntil - deps.now()) / 1000))
  const h: Record<string, string> = { ...headers }
  if (deps.hubToken) h.authorization = `Bearer ${deps.hubToken}`
  let res: Response
  try {
    res = await deps.fetch(url, { headers: h, redirect: 'follow', signal: AbortSignal.timeout(TIMEOUT_MS) })
  } catch (e) {
    throw new Unavailable(`${url}: ${e instanceof Error ? e.message : String(e)}`)
  }
  if (res.status === 404 || res.status === 401 || res.status === 403) {
    await res.body?.cancel()
    throw new NotFound(`${url}: ${res.status}`)
  }
  if (res.status === 429) {
    const wait = Number(res.headers.get('retry-after')) || 60
    backoffUntil = deps.now() + wait * 1000
    await res.body?.cancel()
    throw new Unavailable('the Hub answered 429', wait)
  }
  if (!res.ok && res.status !== 206) {
    await res.body?.cancel()
    throw new Unavailable(`${url}: HTTP ${res.status}`)
  }
  return res
}

/** The head commit of a branch of a dataset repository (`main` unless named). */
export async function headSha(deps: DataDeps, repo: string, branch = 'main'): Promise<string> {
  const res = await get(deps, `${HUB}/api/datasets/${repo}/revision/${branch}`, { accept: 'application/json' })
  const body = (await res.json().catch(() => null)) as { sha?: unknown } | null
  if (typeof body?.sha !== 'string' || !SHA.test(body.sha)) throw new Unavailable(`${repo}: the Hub named no head commit`)
  return body.sha
}

/** A file at a commit, as the Hub's CDN sends it. `range` is passed through for range reads. */
export function fileAt(deps: DataDeps, repo: string, sha: string, path: string, range?: string | null): Promise<Response> {
  return get(deps, resolveUrl(repo, sha, path), range ? { range } : {})
}

/** A JSON file at a commit. */
export async function jsonAt<T>(deps: DataDeps, repo: string, sha: string, path: string): Promise<T> {
  const res = await fileAt(deps, repo, sha, path)
  try {
    return (await res.json()) as T
  } catch {
    throw new Unavailable(`${repo}@${sha}/${path}: not JSON`)
  }
}

/** For tests: forget a 429. */
export function resetBackoff() { backoffUntil = 0 }
