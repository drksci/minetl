// The Worker's dependencies for src/lib/data.ts: Cache API store (one per isolate), fetch, clock, waitUntil.
import { waitUntil } from 'cloudflare:workers'
import type { Deps } from './data'
import { CacheApiStore } from './store'

let shared: Deps | null = null
export function deps(): Deps {
  shared ??= { store: new CacheApiStore(), fetch: (input, init) => fetch(input, init), now: () => Date.now(), defer: (p) => waitUntil(p) }
  return shared
}
