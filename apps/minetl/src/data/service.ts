// The data service as the Worker runs it: real dependencies, the `DataService` entrypoint for service bindings
// (drksci-prospect, drksci-stope), and the cron backstop. The only file under src/data that imports the runtime.
import { env, waitUntil, WorkerEntrypoint } from 'cloudflare:workers'
import { parseDatasets, type DataDeps } from './deps'
import { refreshAll } from './pointer'
import { handle } from './router'
import { BASE, ROUTES } from './table'

let shared: DataDeps | null = null

export function dataDeps(): DataDeps {
  shared ??= {
    datasets: parseDatasets(env.DATA_DATASETS),
    kv: env.DATA_KV,
    cache: { match: (k) => caches.default.match(k), put: (k, r) => caches.default.put(k, r) },
    fetch: (input, init) => fetch(input, init),
    now: () => Date.now(),
    defer: (p) => waitUntil(p),
    webhookSecret: env.HF_WEBHOOK_SECRET,
    hubToken: env.HF_TOKEN,
  }
  return shared
}

export const isDataRequest = (url: URL) => url.pathname === BASE || url.pathname.startsWith(`${BASE}/`)

export const handleData = (request: Request) => handle(request, dataDeps())

/** Cron Trigger, every 15 minutes: re-read every publishing dataset's `editions/current.json` (the webhook's backstop). */
export async function scheduled(): Promise<void> {
  const { moved, failed } = await refreshAll(dataDeps())
  console.log(JSON.stringify({ cron: 'pointer', moved: moved.map((p) => `${p.dataset}@${p.edition}`), failed }))
}

/**
 * Service binding entrypoint. `fetch` takes any data-service URL (the host is ignored); each GET route is also a
 * method of the same name taking its path parameters, generated from the route table.
 */
export class DataService extends WorkerEntrypoint {
  override async fetch(request: Request): Promise<Response> {
    const url = new URL(request.url)
    const path = isDataRequest(url) ? url.pathname : `${BASE}${url.pathname}`
    return handleData(new Request(new URL(path + url.search, 'https://drksci.com'), request))
  }
}
for (const r of ROUTES) {
  if (r.method !== 'GET') continue
  Object.defineProperty(DataService.prototype, r.name, {
    value(this: DataService, params: Record<string, string> = {}): Promise<Response> {
      const path = r.path.replace(/\*([a-z]+)|:([a-z]+)/g, (_m, a, b) => params[a ?? b] ?? '')
      return handleData(new Request(`https://drksci.com${BASE}${path}`))
    },
  })
}
