import { refreshSha, type Deps } from './data'
import type { Env } from './env'

/** Constant-time string equality: compare SHA-256 digests byte by byte without early exit. */
export async function secretsEqual(a: string, b: string): Promise<boolean> {
  const enc = new TextEncoder()
  const [da, db] = await Promise.all([crypto.subtle.digest('SHA-256', enc.encode(a)), crypto.subtle.digest('SHA-256', enc.encode(b))])
  const x = new Uint8Array(da), y = new Uint8Array(db)
  let diff = 0
  for (let i = 0; i < x.length; i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0)
  return diff === 0
}

const text = (status: number, body: string) => new Response(body + '\n', { status, headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' } })

/** POST /_hooks/hf. Hugging Face sends the configured secret in the X-Webhook-Secret header. */
export async function handleWebhook(req: Request, env: Env, deps: Deps): Promise<Response> {
  if (!env.HF_WEBHOOK_SECRET) return text(503, 'webhook not configured')
  const given = req.headers.get('x-webhook-secret') ?? ''
  if (!(await secretsEqual(given, env.HF_WEBHOOK_SECRET))) return text(401, 'unauthorized')
  const entry = await refreshSha(deps)
  return text(200, entry.failingSince === null ? 'refreshed' : 'hugging face unreachable; kept previous sha')
}
