// GET /jobs: how the last edition run ended. The scheduler keeps `status/jobs.json` on the `status` branch of the
// publishing dataset (ARCHITECTURE.md section 6.1), so writing it moves neither `main` nor any pointer; it is read at
// that branch's head, asked of the Hub at most once a minute per isolate.
import { readFile } from '../files'
import type { DataDeps } from '../deps'
import { headSha } from '../hub'
import { dataset } from './params'
import { CACHE_CONTROL, defineRoute } from '../route'

const BRANCH = 'status'
const PATH = 'status/jobs.json' // src/minetl/core/paths.py JOBS_STATUS

let known: { repo: string; sha: string; at: number } | null = null
async function head(deps: DataDeps, repo: string): Promise<string> {
  if (known && known.repo === repo && deps.now() - known.at < 60_000) return known.sha
  known = { repo, sha: await headSha(deps, repo, BRANCH), at: deps.now() }
  return known.sha
}

/** For tests: forget the head commit. */
export function forgetStatusHead() { known = null }

export const route = defineRoute<Record<string, never>>({
  name: 'jobs',
  method: 'GET',
  path: '/jobs',
  summary: 'How the last scheduled edition run ended',
  params: [],
  response: 'jobs',
  schema: {
    type: 'object',
    required: ['job', 'outcome', 'finished', 'trigger', 'reason'],
    properties: {
      job: { type: 'string' },
      outcome: { type: 'string', enum: ['ok', 'degraded', 'held', 'failed', 'error'] },
      edition: { type: ['string', 'null'], description: 'The last edition a run published (or held)' },
      reason: { type: 'string' },
      started: { type: 'string', format: 'date-time' },
      finished: { type: 'string', format: 'date-time' },
      seconds: { type: 'integer', description: 'How long the last run took' },
      trigger: { type: 'string', description: 'a: main moved; b: new request results (ab: both); c: six hours passed' },
      runs: {
        type: 'array',
        description: 'The last 20 runs, newest first',
        items: { type: 'object', properties: { started: { type: 'string' }, seconds: { type: 'integer' }, trigger: { type: 'string' }, outcome: { type: 'string' }, edition: { type: ['string', 'null'] } } },
      },
    },
  },
  cache: 'current',
  handler: async (_p, deps) => {
    const ds = dataset(deps, 'registry')
    const res = await readFile(deps, ds, await head(deps, ds.repo), PATH)
    const headers = new Headers(res.headers)
    headers.set('cache-control', CACHE_CONTROL.current)
    return new Response(res.body, { status: res.status, headers })
  },
})
