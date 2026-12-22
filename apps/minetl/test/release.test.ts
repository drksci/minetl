import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { IDLE_MS, POLL_MS, THROTTLE_MS, claimReload, differs, forBrowser, watchRelease } from '../src/lib/release'

let now: { build: string; data: string | null }
let store: Map<string, string>
let win: EventTarget & { location: Record<string, unknown> }
let doc: EventTarget & { visibilityState: string; activeElement: unknown; querySelector: () => unknown }
let fetched: ReturnType<typeof vi.fn>
const reload = vi.fn()
const assign = vi.fn()
let go: (href: string) => void
let stop: () => void

const start = () => {
  stop = watchRelease({ url: '/app/_version', release: { build: 'a', data: '1' }, onNavigate: (f) => { go = f; return () => {} } })
}
const settle = (ms = 0) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers()
  now = { build: 'a', data: '1' }
  store = new Map()
  reload.mockClear()
  assign.mockClear()
  win = Object.assign(new EventTarget(), { location: { pathname: '/app/here', search: '', hash: '', reload, assign } })
  doc = Object.assign(new EventTarget(), { visibilityState: 'visible', activeElement: null as unknown, querySelector: () => null })
  fetched = vi.fn(async () => Response.json(now))
  vi.stubGlobal('window', win)
  vi.stubGlobal('document', doc)
  vi.stubGlobal('fetch', fetched)
  vi.stubGlobal('sessionStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) })
})
afterEach(() => {
  stop?.()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('the version check', () => {
  it('a new build or new data differs; unknown data does not', () => {
    const have = { build: 'a', data: '1' }
    expect(differs(have, { build: 'b', data: '1' })).toBe(true)
    expect(differs(have, { build: 'a', data: '2' })).toBe(true)
    expect(differs(have, { build: 'a', data: null })).toBe(false)
  })

  it('does nothing while the release is the same, and asks at most once a minute', async () => {
    start()
    await settle()
    go('/app/next')
    win.dispatchEvent(new Event('focus'))
    await settle()
    expect(fetched).toHaveBeenCalledTimes(1)
    await settle(THROTTLE_MS)
    go('/app/next')
    expect(fetched).toHaveBeenCalledTimes(2)
    await settle(POLL_MS)
    expect(fetched.mock.calls.length).toBeGreaterThan(2)
    expect(reload).not.toHaveBeenCalled()
    expect(assign).not.toHaveBeenCalled()
  })

  it('loads the next navigation as a document', async () => {
    now = { build: 'b', data: '1' }
    start()
    await settle()
    expect(reload).not.toHaveBeenCalled()
    go('/app/next')
    expect(assign).toHaveBeenCalledWith('/app/next')
  })

  it('reloads in place once idle, but not while someone is typing', async () => {
    now = { build: 'a', data: '2' }
    doc.activeElement = { tagName: 'INPUT' }
    start()
    await settle(IDLE_MS * 2)
    expect(reload).not.toHaveBeenCalled()
    doc.activeElement = null
    await settle(30_000)
    expect(reload).toHaveBeenCalledTimes(1)
  })
})

describe('the reload-loop guard', () => {
  it('reloads for a release once, even if the reloaded tab still finds it', async () => {
    now = { build: 'b', data: '1' }
    start()
    await settle(IDLE_MS)
    expect(reload).toHaveBeenCalledTimes(1)
    stop()
    start() // the document after the reload, still stale
    await settle(IDLE_MS * 3)
    go('/app/next')
    expect(reload).toHaveBeenCalledTimes(1)
    expect(assign).not.toHaveBeenCalled()
  })

  it('reloads once for a missing chunk', async () => {
    start()
    win.dispatchEvent(new Event('vite:preloadError'))
    win.dispatchEvent(new Event('vite:preloadError'))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('never reloads by itself without session storage', () => {
    vi.stubGlobal('sessionStorage', { getItem: () => { throw new Error('denied') } })
    expect(claimReload('b.1')).toBe(false)
  })
})

describe('what the browser is told about a page', () => {
  const page = () => new Response('<html>', { headers: { 'cache-control': 'public, max-age=14400, s-maxage=300' } })

  it('revalidates every time, and answers 304 for the same release', async () => {
    const first = forBrowser(new Request('https://x/p'), page(), '"a.1"')
    expect(first.headers.get('cache-control')).toBe('no-cache')
    const again = forBrowser(new Request('https://x/p', { headers: { 'if-none-match': 'W/"a.1"' } }), page(), '"a.1"')
    expect(again.status).toBe(304)
    const newer = forBrowser(new Request('https://x/p', { headers: { 'if-none-match': '"a.1"' } }), page(), '"b.1"')
    expect(newer.status).toBe(200)
  })
})
