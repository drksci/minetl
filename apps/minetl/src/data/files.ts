// Files of an allowed dataset at a commit: fetched from the Hub once, then served from the cache for good, because a
// (repository, sha, path) never changes (DELIVERY.md section 6). A "current" view is the same cached object found
// through the pointer, so a moved pointer changes what is served at once and nothing has to be purged.
import type { DataDeps, Dataset } from './deps'
import { encodePath, fileAt, NotFound } from './hub'

const TYPES: Record<string, string> = {
  json: 'application/json; charset=utf-8', md: 'text/markdown; charset=utf-8', txt: 'text/plain; charset=utf-8',
  svg: 'image/svg+xml', png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp', pdf: 'application/pdf', parquet: 'application/vnd.apache.parquet', pmtiles: 'application/vnd.pmtiles',
  fgb: 'application/octet-stream', csv: 'text/csv; charset=utf-8', yaml: 'text/yaml; charset=utf-8',
}
const typeOf = (path: string) => TYPES[path.slice(path.lastIndexOf('.') + 1).toLowerCase()] ?? 'application/octet-stream'

/** A path inside a repository: no empty, `.` or `..` segment, and nothing in the repository's own metadata. */
export function checkPath(path: string): string {
  const segs = path.split('/')
  if (!path || segs.some((s) => s === '' || s === '.' || s === '..') || segs[0] === '.git') throw new NotFound(`bad path ${JSON.stringify(path)}`)
  return path
}

const cacheKey = (repo: string, sha: string, path: string) => `https://data.minetl.invalid/${repo}/${sha}/${encodePath(path)}`

export const IMMUTABLE = 'public, max-age=31536000, immutable'

/**
 * The file's bytes with its content type, ETag and an immutable Cache-Control; the caller sets its own Cache-Control
 * for "current" views. A `range` request is passed to the Hub and not cached.
 */
export async function readFile(deps: DataDeps, ds: Dataset, sha: string, path: string, range?: string | null): Promise<Response> {
  checkPath(path)
  if (range) {
    const res = await fileAt(deps, ds.repo, sha, path, range)
    return new Response(res.body, { status: res.status, headers: passHeaders(res, path) })
  }
  const key = cacheKey(ds.repo, sha, path)
  const hit = await deps.cache.match(key)
  if (hit) return new Response(hit.body, { status: 200, headers: hit.headers })
  const res = await fileAt(deps, ds.repo, sha, path)
  const headers = passHeaders(res, path)
  const [a, b] = res.body ? res.body.tee() : [null, null]
  deps.defer(deps.cache.put(key, new Response(b, { status: 200, headers })))
  return new Response(a, { status: 200, headers })
}

function passHeaders(res: Response, path: string): Headers {
  const h = new Headers({ 'content-type': typeOf(path), 'cache-control': IMMUTABLE, 'access-control-allow-origin': '*' })
  // The Hub's ETag of an LFS or Xet file is its content hash; keep it (quoted) so clients revalidate with 304.
  const etag = res.headers.get('x-linked-etag') ?? res.headers.get('etag')
  if (etag) h.set('etag', etag.startsWith('"') || etag.startsWith('W/') ? etag : `"${etag}"`)
  for (const k of ['content-length', 'content-range', 'accept-ranges']) {
    const v = res.headers.get(k)
    if (v) h.set(k, v)
  }
  return h
}

/** JSON at a commit, through the same cache. */
export async function readJson<T>(deps: DataDeps, ds: Dataset, sha: string, path: string): Promise<T> {
  const res = await readFile(deps, ds, sha, path)
  return (await res.json()) as T
}
