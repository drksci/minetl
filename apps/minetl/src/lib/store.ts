// A tiny string store over the Cache API (per-colo, free) with an in-isolate map in front, because the Cache API
// does nothing on workers.dev. Freshness is decided by timestamps inside the values, not by cache headers.
export interface Store {
  get(key: string): Promise<string | null>
  put(key: string, value: string, ttlSeconds: number): Promise<void>
}

export class MemoryStore implements Store {
  readonly map = new Map<string, string>()
  async get(key: string) { return this.map.get(key) ?? null }
  async put(key: string, value: string) { this.map.set(key, value) }
}

const url = (key: string) => `https://minetl.invalid/store/${key}`

export class CacheApiStore implements Store {
  private readonly memory = new MemoryStore()
  async get(key: string): Promise<string | null> {
    const hit = await this.memory.get(key)
    if (hit !== null) return hit
    const res = await caches.default.match(url(key))
    if (!res) return null
    const text = await res.text()
    await this.memory.put(key, text)
    return text
  }
  async put(key: string, value: string, ttlSeconds: number): Promise<void> {
    await this.memory.put(key, value)
    await caches.default.put(url(key), new Response(value, { headers: { 'cache-control': `public, max-age=${ttlSeconds}` } }))
  }
}
