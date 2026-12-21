import { load, loadCard, type Deps } from './data'
import type { Env } from './env'
import { BASE, IdError, makeUrn, parseUrn, permalink, refFromPath } from './ids'
import { page, CSS_PATH } from './render/layout'
import { landing } from './render/landing'
import { notFoundPage, sourcePage } from './render/source'
import { CSS } from './render/style'
import type { Safe } from './render/html'
import { handleWebhook } from './webhook'

const CSP = "default-src 'none'; style-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
const SECURITY = {
  'content-security-policy': CSP,
  'x-content-type-options': 'nosniff',
  'referrer-policy': 'strict-origin-when-cross-origin',
  'permissions-policy': 'interest-cohort=()',
} as const
const PAGE_CACHE = 'public, max-age=60, s-maxage=300, stale-while-revalidate=600'

function respond(req: Request, body: string, status: number, headers: Record<string, string>): Response {
  return new Response(req.method === 'HEAD' ? null : body, { status, headers: { ...SECURITY, ...headers } })
}

const htmlResponse = (req: Request, body: Safe, status = 200) =>
  respond(req, body.toString(), status, { 'content-type': 'text/html; charset=utf-8', 'cache-control': status === 200 ? PAGE_CACHE : 'public, max-age=60' })

const redirect = (req: Request, to: string) => respond(req, '', 301, { location: to, 'cache-control': 'public, max-age=86400' })

export async function route(req: Request, env: Env, deps: Deps): Promise<Response> {
  const url = new URL(req.url)
  const path = url.pathname
  const rest = path.slice(BASE.length) // '' | '/...'
  if (path !== BASE && !path.startsWith(`${BASE}/`)) return respond(req, 'not found\n', 404, { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' })

  if (rest === '/_hooks/hf') {
    if (req.method !== 'POST') return respond(req, 'method not allowed\n', 405, { allow: 'POST', 'content-type': 'text/plain; charset=utf-8' })
    const res = await handleWebhook(req, env, deps)
    for (const [k, v] of Object.entries(SECURITY)) res.headers.set(k, v)
    return res
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') return respond(req, 'method not allowed\n', 405, { allow: 'GET, HEAD', 'content-type': 'text/plain; charset=utf-8' })

  if (path === CSS_PATH) return respond(req, CSS, 200, { 'content-type': 'text/css; charset=utf-8', 'cache-control': 'public, max-age=31536000, immutable' })
  if (rest === '/') return redirect(req, BASE + url.search)

  const build = env.BUILD_COMMIT ?? 'dev'
  const render = async (title: string, description: string, canonical: string, body: (d: Awaited<ReturnType<typeof load>>) => Safe | null) => {
    const d = await load(deps)
    const inner = body(d)
    const opts = { title, description, canonical, build }
    return inner ? htmlResponse(req, page(opts, d, inner)) : htmlResponse(req, page({ ...opts, title: 'Not found · minetl' }, d, notFoundPage()), 404)
  }

  if (rest === '') return render('minetl · Australian mine-site data', 'Open Australian government mine-site data, harmonised and published on Hugging Face.', BASE, landing)

  if (rest.startsWith('/urn/')) {
    try {
      return redirect(req, permalink(parseUrn(decodeURIComponent(rest.slice('/urn/'.length)))))
    } catch (e) {
      if (!(e instanceof IdError) && !(e instanceof URIError)) throw e
      return render('Not found · minetl', 'Not found', path, () => null)
    }
  }

  const ref = refFromPath(rest)
  if (ref?.kind === 'source') {
    const d = await load(deps)
    // A versioned permalink is served only when it names the edition this source is at; older editions need edition manifests (not built yet).
    const s = d.manifest.sources.find((x) => x.urn === makeUrn({ kind: 'source', path: ref.path }) && (!ref.edition || x.edition === ref.edition))
    const opts = { title: s ? `${s.name} · minetl` : 'Not found · minetl', description: s ? `${s.name}, published by ${s.publisher}: status in minetl.` : 'Not found', canonical: path, build }
    return s ? htmlResponse(req, page(opts, d, sourcePage(s, d, await loadCard(deps, d, s.urn)))) : htmlResponse(req, page(opts, d, notFoundPage()), 404)
  }
  return render('Not found · minetl', 'Not found', path, () => null)
}

