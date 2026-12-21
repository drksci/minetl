// The route table: every module under ./routes that exports `route`. Adding an endpoint is adding a module;
// the router, the OpenAPI document and the DataService methods follow from this list.
import type { AnyRoute } from './route'
import { compile, defineRoute, json } from './route'

const modules = import.meta.glob<{ route?: AnyRoute }>('./routes/*.ts', { eager: true })

export const BASE = '/dossier/minetl/data/v1'

const declared: AnyRoute[] = Object.keys(modules).sort().map((k) => modules[k]?.route).filter((r): r is AnyRoute => !!r)

/** The OpenAPI 3.1 document, generated from the table (PLATFORM.md 3.11). */
export function openapi(routes: AnyRoute[]): Record<string, unknown> {
  const paths: Record<string, Record<string, unknown>> = {}
  const schemas: Record<string, unknown> = {}
  for (const r of routes) {
    const p = r.path.replace(/\*([a-z]+)|:([a-z]+)/g, (_m, a, b) => `{${a ?? b}}`)
    if (r.schema) schemas[r.response] = r.schema
    const content = r.response === 'file'
      ? { '*/*': { schema: { type: 'string', format: 'binary' } } }
      : { 'application/json': { schema: r.schema ? { $ref: `#/components/schemas/${r.response}` } : { type: 'object' } } }
    ;(paths[p] ??= {})[r.method.toLowerCase()] = {
      operationId: r.name,
      summary: r.summary,
      parameters: r.params.map((x) => ({ name: x.name, in: 'path', required: true, description: x.description, schema: { type: 'string' } })),
      responses: {
        200: { description: `OK. Cache-Control: ${r.cache}`, content },
        404: { description: 'Unknown dataset, edition or path (never cached)' },
        503: { description: 'The Hub is unavailable; Retry-After says when to try again' },
      },
    }
  }
  return {
    openapi: '3.1.0',
    info: { title: 'minetl data service', version: '1', description: 'sha-pinned, cached reads of minetl editions and of consumer datasets built from them (docs/minetl/DELIVERY.md).' },
    servers: [{ url: `https://drksci.com${BASE}` }],
    paths,
    components: { schemas },
  }
}

const openapiRoute: AnyRoute = defineRoute({
  name: 'openapi',
  method: 'GET',
  path: '/openapi.json',
  summary: 'This document',
  params: [],
  response: 'openapi',
  cache: 'current',
  handler: async () => json(openapi(ROUTES), 'current'),
})

export const ROUTES: AnyRoute[] = [...declared, openapiRoute]

export const COMPILED = ROUTES.map((r) => ({ route: r, ...compile(r.path) }))
