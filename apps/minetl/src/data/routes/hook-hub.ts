// POST /hooks/hub: the Hugging Face webhook (DELIVERY.md section 5). The secret is compared in constant time; a
// repeated Webhook-Id is ignored for a day; the body only says which repository to re-read, and the pointer moves
// to what that repository's head says now (pointer.ts), so a forged or out-of-order body changes nothing.
import { refresh } from '../pointer'
import { defineRoute, json } from '../route'

/** Constant-time string equality: compare SHA-256 digests byte by byte without early exit. */
export async function secretsEqual(a: string, b: string): Promise<boolean> {
  const enc = new TextEncoder()
  const [da, db] = await Promise.all([crypto.subtle.digest('SHA-256', enc.encode(a)), crypto.subtle.digest('SHA-256', enc.encode(b))])
  const x = new Uint8Array(da), y = new Uint8Array(db)
  let diff = 0
  for (let i = 0; i < x.length; i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0)
  return diff === 0
}

export const route = defineRoute<Record<string, never>>({
  name: 'hookHub',
  method: 'POST',
  path: '/hooks/hub',
  summary: 'Hugging Face webhook: re-read a dataset repository and move its pointer',
  params: [],
  response: 'hook',
  cache: 'none',
  handler: async (_p, deps, request) => {
    if (!deps.webhookSecret) return json({ error: 'webhook not configured' }, 'none', 503)
    if (!(await secretsEqual(request.headers.get('x-webhook-secret') ?? '', deps.webhookSecret))) return json({ error: 'unauthorized' }, 'none', 401)
    const id = request.headers.get('webhook-id')
    if (id) {
      if (await deps.kv.get(`hook/${id}`)) return json({ ignored: 'repeated delivery' }, 'none')
      await deps.kv.put(`hook/${id}`, '1', { expirationTtl: 86400 })
    }
    const body = (await request.json().catch(() => null)) as { repo?: { name?: unknown; type?: unknown; headSha?: unknown } } | null
    const repo = body?.repo?.name
    const owner = [...deps.datasets.values()].find((d) => d.repo === repo)
    if (!owner || body?.repo?.type !== 'dataset') return json({ ignored: 'not an allowed dataset' }, 'none', 202)
    // the commit the delivery names is where to look besides the head, when it is this dataset's own repository
    const pushed = owner.name === owner.editions && typeof body.repo?.headSha === 'string' ? body.repo.headSha : undefined
    const moved = await refresh(deps, owner.editions, pushed)
    return json({ moved: moved.map((p) => ({ dataset: p.dataset, edition: p.edition, sha: p.sha })) }, 'none')
  },
})
