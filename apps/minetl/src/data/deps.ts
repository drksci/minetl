// What the data service needs from its runtime, passed in so every module runs in the fast tests without Workers.
// Nothing under src/data imports from the page code (DELIVERY.md section 3; test/data-service.test.ts holds it).

/** The part of a KV namespace the service uses: the pointer (`current/<dataset>`) and webhook ids (`hook/<id>`). */
export interface Kv {
  get(key: string, options?: { cacheTtl?: number }): Promise<string | null>
  put(key: string, value: string, options?: { expirationTtl?: number }): Promise<void>
}

/** The part of a Cache the service uses (the Cache API, `caches.default`, in the Worker). */
export interface FileCache {
  match(key: string): Promise<Response | undefined>
  put(key: string, response: Response): Promise<void>
}

export type Fetch = (input: string, init?: RequestInit) => Promise<Response>

/** One allowed dataset: its Hub repository, and the dataset whose `editions/current.json` names its commit. */
export interface Dataset {
  name: string
  repo: string
  /** The dataset that publishes the editions this one belongs to; itself when omitted. */
  editions: string
}

export interface DataDeps {
  datasets: ReadonlyMap<string, Dataset>
  kv: Kv
  cache: FileCache
  fetch: Fetch
  now: () => number
  /** Run work after the response (ctx.waitUntil). */
  defer: (p: Promise<unknown>) => void
  /** Worker secret; unset => the webhook answers 503. */
  webhookSecret?: string
  /** A read-only Hub token, sent as the service's rate-limit identity (DELIVERY.md section 5). Optional. */
  hubToken?: string
}

/** The allow-list, from the Worker variable DATA_DATASETS: {"<name>": {"repo": "...", "editions": "<name>"?}}. */
export function parseDatasets(raw: string | undefined): Map<string, Dataset> {
  const out = new Map<string, Dataset>()
  if (!raw) return out
  const o = JSON.parse(raw) as Record<string, { repo?: unknown; editions?: unknown }>
  for (const [name, v] of Object.entries(o)) {
    if (!/^[a-z][a-z0-9-]*$/.test(name)) throw new Error(`DATA_DATASETS: bad dataset name ${JSON.stringify(name)}`)
    if (typeof v.repo !== 'string' || !/^drksci\/[A-Za-z0-9._-]+$/.test(v.repo)) throw new Error(`DATA_DATASETS.${name}: repo must be drksci/<name>`)
    const editions = typeof v.editions === 'string' ? v.editions : name
    out.set(name, { name, repo: v.repo, editions })
  }
  for (const d of out.values()) if (!out.has(d.editions)) throw new Error(`DATA_DATASETS.${d.name}: editions names an unknown dataset ${d.editions}`)
  return out
}
