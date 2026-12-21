// GET /blobs/<sha256>.<ext>: a content-addressed file of the documents store (figures, plan sheets, page images).
// The name is the file's sha256, so the bytes behind it never change: immutable at the edge whatever the commit.
import { readFile } from '../files'
import type { DataDeps } from '../deps'
import { headSha, NotFound } from '../hub'
import { dataset } from './params'
import { defineRoute } from '../route'

const NAME = /^([0-9a-f]{64})\.(png|jpg|webp|svg|pdf|json)$/

/** The repository path of a blob: `blobs/<first two hex>/<sha256>.<ext>` (src/minetl/publish/layout.py `blob_path`). */
export const blobPath = (sha: string, ext: string) => `blobs/${sha.slice(0, 2)}/${sha}.${ext}`

// The documents store has no editions: blobs are read at its head commit, asked of the Hub at most once a minute per
// isolate. A blob added since is found at the next ask; one never removed stays at every later commit.
let known: { repo: string; sha: string; at: number } | null = null
async function head(deps: DataDeps, repo: string): Promise<string> {
  if (known && known.repo === repo && deps.now() - known.at < 60_000) return known.sha
  known = { repo, sha: await headSha(deps, repo), at: deps.now() }
  return known.sha
}

/** For tests: forget the head commit. */
export function forgetHead() { known = null }

export const route = defineRoute<{ name: string }>({
  name: 'blob',
  method: 'GET',
  path: '/blobs/:name',
  summary: 'A content-addressed file (a dossier figure or plan sheet) by its sha256',
  params: [{ name: 'name', description: '<sha256>.<ext>: the file\'s SHA-256 in hex and its extension (png, jpg, webp, svg, pdf, json)' }],
  response: 'file',
  cache: 'immutable',
  handler: async (p, deps, request) => {
    const m = NAME.exec(p.name)
    if (!m) throw new NotFound('bad blob name')
    const ds = dataset(deps, 'documents')
    return readFile(deps, ds, await head(deps, ds.repo), blobPath(m[1] as string, m[2] as string), request.headers.get('range'))
  },
})
