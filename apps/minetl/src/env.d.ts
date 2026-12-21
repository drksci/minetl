/// <reference types="vite/client" />
declare const __BUILD_COMMIT__: string

// The Worker bindings and runtime APIs the app uses (wrangler.jsonc).
declare module 'cloudflare:workers' {
  export const env: {
    /** The data service's allow-list: {"<dataset>": {"repo": "drksci/<name>", "editions": "<dataset>"?}} (src/data/deps.ts). */
    DATA_DATASETS?: string
    /** KV: the current-edition pointers and webhook delivery ids (DELIVERY.md section 5). */
    DATA_KV: import('./data/deps').Kv
    /** Worker secret; unset => the webhook answers 503. */
    HF_WEBHOOK_SECRET?: string
    /** Worker secret, optional: a read-only Hub token, the service's rate-limit identity. */
    HF_TOKEN?: string
  }
  export function waitUntil(promise: Promise<unknown>): void
  export abstract class WorkerEntrypoint {
    protected ctx: unknown
    protected env: unknown
    fetch?(request: Request): Promise<Response>
  }
}
interface CacheStorage {
  readonly default: Cache
}
