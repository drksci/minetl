import { CacheApiStore } from './store'
import type { Env } from './env'
import { route } from './router'

// One store per isolate: its in-memory layer survives across requests.
const store = new CacheApiStore()

export default {
  fetch(req: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    return route(req, env, { store, fetch: (u, init) => fetch(u, init), now: Date.now, defer: (p) => ctx.waitUntil(p) })
  },
} satisfies ExportedHandler<Env>
