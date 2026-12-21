// A data-service endpoint is one module under ./routes exporting `route = defineRoute({...})` (PLATFORM.md 3.11).
// The router, the OpenAPI document and the DataService binding's methods are all generated from that table.
import type { DataDeps } from './deps'

/** How a response may be cached: for good (content-addressed), briefly (follows the pointer), or not at all. */
export type CacheRule = 'immutable' | 'current' | 'none'

export const CACHE_CONTROL: Record<CacheRule, string> = {
  immutable: 'public, max-age=31536000, immutable',
  current: 'public, max-age=60, stale-while-revalidate=86400',
  none: 'no-store',
}

export interface Param { name: string; description: string }

export interface RouteDef<P extends Record<string, string>> {
  /** The method name on the DataService binding, and the OpenAPI operationId. */
  name: string
  method: 'GET' | 'POST'
  /** Under /dossier/minetl/data/v1. `:name` is one segment (it may follow a literal prefix, as in `@:edition`); `*name` is the rest. */
  path: string
  summary: string
  params: Param[]
  /** The JSON Schema name of the response (`schemas/<name>.schema.json`), or `file` for a file passed through. */
  response: string
  /** A JSON Schema for the response, when the service defines it (until the edition publishes schemas, DL2). */
  schema?: Record<string, unknown>
  cache: CacheRule
  handler: (params: P, deps: DataDeps, request: Request) => Promise<Response>
}

export type AnyRoute = RouteDef<Record<string, string>>

export const defineRoute = <P extends Record<string, string>>(r: RouteDef<P>): RouteDef<P> => r

export const json = (body: unknown, cache: CacheRule, status = 200, extra: Record<string, string> = {}) =>
  new Response(`${JSON.stringify(body, null, 2)}\n`, {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': status >= 400 ? 'no-store' : CACHE_CONTROL[cache], 'access-control-allow-origin': '*', ...extra },
  })

/** Compile `/:dataset/@:edition/*path` to a regular expression and its parameter names. */
export function compile(path: string): { re: RegExp; names: string[] } {
  const names: string[] = []
  const body = path.split('/').map((seg) => {
    const star = /^\*([a-z]+)$/.exec(seg)
    if (star) { names.push(star[1] as string); return '(.+)' }
    const m = /^([^:*]*):([a-z]+)$/.exec(seg)
    if (m) { names.push(m[2] as string); return `${escape(m[1] as string)}([^/]+)` }
    return escape(seg)
  }).join('/')
  return { re: new RegExp(`^${body}$`), names }
}
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
