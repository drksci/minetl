/// <reference types="vite/client" />
declare const __BUILD_COMMIT__: string

// The Worker bindings and runtime APIs the app uses (wrangler.jsonc).
declare module 'cloudflare:workers' {
  export const env: { HF_WEBHOOK_SECRET?: string }
  export function waitUntil(promise: Promise<unknown>): void
}
interface CacheStorage {
  readonly default: Cache
}
