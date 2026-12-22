// Keeps an open tab, and the HTTP cache, on the deployed release. A release is the Worker's build and the data it
// reads; `_version` under the app's mount names the current one. A tab that finds another reloads at a safe moment:
// on its next navigation, or in place once nobody is using it.

export interface Release { build: string; data: string | null }

export const THROTTLE_MS = 60_000
export const POLL_MS = 5 * 60_000
export const IDLE_MS = 2 * 60_000
const TICK_MS = 30_000
const CLAIMS = 'release-reloaded'

/** Unknown data (nothing published, or the pointer not answering) is not a change. */
export const differs = (have: Release, now: Release): boolean =>
  have.build !== now.build || (have.data !== null && now.data !== null && have.data !== now.data)

/** The loop guard: a tab reloads for a target once. No storage, no automatic reload. */
export function claimReload(target: string): boolean {
  try {
    const seen = JSON.parse(sessionStorage.getItem(CLAIMS) ?? '[]') as string[]
    if (seen.includes(target)) return false
    sessionStorage.setItem(CLAIMS, JSON.stringify([...seen, target].slice(-20)))
    return true
  } catch {
    return false
  }
}

/** A page as the browser gets it: kept, but asked about every time, so a deploy is seen on the next load. */
export function forBrowser(request: Request, response: Response, etag: string | null): Response {
  const headers = new Headers(response.headers)
  headers.set('cache-control', 'no-cache')
  if (etag) headers.set('etag', etag)
  const strong = (v: string) => v.replace(/^W\//, '')
  const asked = request.headers.get('if-none-match')
  if (etag && asked && strong(asked) === strong(etag)) {
    headers.delete('content-length')
    return new Response(null, { status: 304, headers })
  }
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers })
}

const typing = () => {
  const el = document.activeElement as HTMLElement | null
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))
}

export interface Watch {
  /** The `_version` endpoint. */
  url: string
  /** The release this document was rendered from: the build in the bundle, the data the server named. */
  release: Release
  /** Calls `go` with the target URL of each client-side navigation; returns the unsubscribe. */
  onNavigate(go: (href: string) => void): () => void
}

export function watchRelease({ url, release, onNavigate }: Watch): () => void {
  let have = release
  let pending: string | null = null
  let asked = -Infinity
  let used = Date.now()
  const visible = () => document.visibilityState === 'visible'

  /** Spends the pending target's one reload; false (and nothing pending) when it was already spent. */
  const claim = () => {
    const ok = pending !== null && claimReload(pending)
    pending = null
    return ok
  }
  const reloadWhenIdle = () => {
    if (!pending || !visible() || Date.now() - used < IDLE_MS || typing() || document.querySelector('[role="dialog"]')) return
    if (claim()) window.location.reload()
  }
  const check = async () => {
    if (Date.now() - asked < THROTTLE_MS) return
    asked = Date.now()
    try {
      const res = await fetch(url, { cache: 'no-store' })
      if (!res.ok) return
      const now = (await res.json()) as Release
      if (typeof now.build !== 'string') return
      if (differs(have, now)) pending = `${now.build}.${now.data}`
      else have = { build: have.build, data: have.data ?? now.data }
    } catch {
      return // offline, or the Worker is not answering: the next check asks again
    }
    reloadWhenIdle()
  }

  const onShow = () => {
    if (!visible()) return
    reloadWhenIdle()
    void check()
  }
  const onUse = () => { used = Date.now() }
  // A hashed chunk of an earlier build is gone after a deploy: the import fails, and only a reload mends it.
  const onChunkError = () => {
    pending = `chunk:${have.build}`
    if (!typing() && claim()) window.location.reload()
  }
  const uses = ['keydown', 'pointerdown', 'pointermove', 'wheel', 'scroll', 'touchstart']
  for (const e of uses) window.addEventListener(e, onUse, { capture: true, passive: true })
  window.addEventListener('focus', onShow)
  window.addEventListener('vite:preloadError', onChunkError)
  document.addEventListener('visibilitychange', onShow)
  const timer = setInterval(() => {
    reloadWhenIdle()
    if (visible() && Date.now() - asked >= POLL_MS) void check()
  }, TICK_MS)
  const unsubscribe = onNavigate((href) => {
    if (!pending) return void check()
    if (!claim()) return
    // The router may already have written the URL.
    const at = window.location.pathname + window.location.search + window.location.hash
    if (at === href) window.location.reload()
    else window.location.assign(href)
  })
  void check()

  return () => {
    for (const e of uses) window.removeEventListener(e, onUse, { capture: true })
    window.removeEventListener('focus', onShow)
    window.removeEventListener('vite:preloadError', onChunkError)
    document.removeEventListener('visibilitychange', onShow)
    clearInterval(timer)
    unsubscribe()
  }
}
