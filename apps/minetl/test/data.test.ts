import { describe, expect, it } from 'vitest'
import { load, refreshSha, SHA_TTL_MS } from '../src/lib/data'
import { fakeHf, makeDeps, MANIFEST, SHA, SHA2 } from './helpers'

describe('caching by sha', () => {
  it('fetches sha and manifest once within the TTL', async () => {
    const hf = fakeHf({ sha: SHA }); const { deps, clock } = makeDeps(hf.fetcher)
    await load(deps); clock.t += 60_000; await load(deps)
    expect(hf.calls).toHaveLength(2)
  })
  it('after the TTL serves the cached sha and revalidates in the background', async () => {
    const state = { sha: SHA as string | null }; const hf = fakeHf(state); const { deps, clock, flush } = makeDeps(hf.fetcher)
    await load(deps)
    state.sha = SHA2; clock.t += SHA_TTL_MS + 1
    expect((await load(deps)).sha).toBe(SHA)   // stale served at once
    await flush()
    expect((await load(deps)).sha).toBe(SHA2)  // next request sees the new sha
  })
  it('keeps serving the last data, with a stale-since time, when Hugging Face fails', async () => {
    const state = { sha: SHA as string | null, down: false }; const hf = fakeHf(state); const { deps, clock, flush } = makeDeps(hf.fetcher)
    await load(deps)
    state.down = true; clock.t += SHA_TTL_MS + 1
    await load(deps); await flush()
    const d = await load(deps)
    expect(d.origin).toBe('hf'); expect(d.sha).toBe(SHA); expect(d.staleSince).not.toBeNull()
  })
  it('falls back to the preview if the first ever lookup fails, and recovers', async () => {
    const state = { sha: SHA as string | null, down: true }; const hf = fakeHf(state); const { deps, clock } = makeDeps(hf.fetcher)
    expect((await load(deps)).origin).toBe('preview')
    state.down = false; clock.t += SHA_TTL_MS + 1
    await refreshSha(deps)
    const d = await load(deps)
    expect(d.origin).toBe('hf'); expect(d.staleSince).toBeNull()
  })
  it('an invalid manifest degrades to preview with a notice', async () => {
    const { deps } = makeDeps(fakeHf({ sha: SHA, manifest: { ...MANIFEST, product: 'x' } }).fetcher)
    const d = await load(deps)
    expect(d.origin).toBe('preview'); expect(d.notice).toContain('manifest')
  })
})
