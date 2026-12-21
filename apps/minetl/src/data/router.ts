// The data service's one request handler, for HTTP under /dossier/minetl/data/v1 and for the service binding.
// Every miss and error is `no-store` (AMA's incident R4: a cached miss).
import type { DataDeps } from './deps'
import { NotFound, Unavailable } from './hub'
import { json } from './route'
import { BASE, COMPILED } from './table'

export async function handle(request: Request, deps: DataDeps): Promise<Response> {
  const url = new URL(request.url)
  const rest = url.pathname.startsWith(BASE) ? url.pathname.slice(BASE.length) : url.pathname
  let path: string
  try { path = decodeURIComponent(rest) } catch { return json({ error: 'bad path' }, 'none', 404) }
  const method = request.method === 'HEAD' ? 'GET' : request.method
  for (const { route, re, names } of COMPILED) {
    const m = re.exec(path)
    if (!m) continue
    if (route.method !== method) return json({ error: `use ${route.method}` }, 'none', 405, { allow: route.method })
    const params = Object.fromEntries(names.map((n, i) => [n, m[i + 1] as string]))
    try {
      const res = await route.handler(params, deps, request)
      return conditional(request, res)
    } catch (e) {
      if (e instanceof NotFound) return json({ error: 'not found' }, 'none', 404)
      if (e instanceof Unavailable) return json({ error: 'the Hub is unavailable', detail: e.message }, 'none', 503, { 'retry-after': String(e.retryAfter) })
      throw e
    }
  }
  return json({ error: 'not found' }, 'none', 404)
}

/** 304 when the client already has these bytes; HEAD without a body. */
function conditional(request: Request, res: Response): Response {
  const etag = res.headers.get('etag')
  const inm = request.headers.get('if-none-match')
  if (res.status === 200 && etag && inm && inm.split(',').map((s) => s.trim()).includes(etag)) {
    void res.body?.cancel()
    return new Response(null, { status: 304, headers: res.headers })
  }
  if (request.method === 'HEAD') {
    void res.body?.cancel()
    return new Response(null, { status: res.status, headers: res.headers })
  }
  return res
}
