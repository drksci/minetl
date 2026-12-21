// GET /current: every allowed dataset's current edition and commit, and the sha-pinned Hub base URL that range
// readers (QGIS, DuckDB, a PMTiles map) use directly, around the Worker (DELIVERY.md section 5).
import { resolveUrl } from '../hub'
import { pointer } from '../pointer'
import { defineRoute, json } from '../route'

export const route = defineRoute<Record<string, never>>({
  name: 'current',
  method: 'GET',
  path: '/current',
  summary: 'The current edition of every allowed dataset',
  params: [],
  response: 'current',
  schema: {
    type: 'object',
    additionalProperties: {
      type: 'object',
      required: ['repo', 'edition', 'sha'],
      properties: {
        repo: { type: 'string' }, edition: { type: 'string' }, sha: { type: 'string', pattern: '^[0-9a-f]{40}$' },
        manifest_sha256: { type: ['string', 'null'] }, moved_at: { type: 'string', format: 'date-time' },
        hub: { type: 'string', format: 'uri', description: 'Base URL of the files at this commit on the Hub, for range reads' },
      },
    },
  },
  cache: 'current',
  handler: async (_p, deps) => {
    const out: Record<string, unknown> = {}
    for (const name of deps.datasets.keys()) {
      const p = await pointer(deps, name)
      if (p) out[name] = { repo: p.repo, edition: p.edition, sha: p.sha, manifest_sha256: p.manifest_sha256, moved_at: p.moved_at, hub: resolveUrl(p.repo, p.sha, '') }
    }
    return json(out, 'current')
  },
})
