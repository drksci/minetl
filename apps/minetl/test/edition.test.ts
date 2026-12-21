import { beforeEach, describe, expect, it } from 'vitest'
import { resetBackoff } from '../src/data/hub'
import { forgetPointers } from '../src/data/pointer'
import { loadCard, loadLive, liveUrns } from '../src/lib/edition'
import { fakeHub, makeDeps, publish, SHA, SHA2, SRC_SHA, SRC_SHA2, type HubState } from './helpers'

let state: HubState
beforeEach(() => { forgetPointers(); resetBackoff(); state = { heads: {}, files: {} } })

describe('the live edition', () => {
  it('is preview data while nothing is published', async () => {
    const { deps } = makeDeps(fakeHub(state).fetcher)
    const l = await loadLive(deps)
    expect(l.origin).toBe('preview'); expect(l.staleSince).toBeNull()
  })
  it('says the Hub is unreachable when nothing is cached', async () => {
    state.down = true
    const { deps } = makeDeps(fakeHub(state).fetcher)
    const l = await loadLive(deps)
    expect(l.origin).toBe('preview'); expect(l.staleSince).not.toBeNull()
  })
  it('a table new in an edition gets a page from its card, with no code change', async () => {
    publish(state, '2026-12-21.1', SHA, SRC_SHA)
    const { deps, clock } = makeDeps(fakeHub(state).fetcher)
    const first = await loadLive(deps)
    expect(first.origin).toBe('hf'); expect(first.edition).toBe('2026-12-21.1')
    expect([...liveUrns(first).keys()]).not.toContain('table-gis-site-places')

    publish(state, '2026-12-22.1', SHA2, SRC_SHA2, { tables: ['urn:minetl:table:registry/sites', 'urn:minetl:table:gis/site-places'] })
    clock.t += 61_000 // the cron or the webhook moves the pointer; here the isolate's minute runs out and KV is re-read
    forgetPointers()
    const { deps: d2 } = makeDeps(fakeHub(state).fetcher)
    const next = await loadLive(d2)
    expect(next.edition).toBe('2026-12-22.1')
    expect(next.contents?.tables.map((t) => t.urn)).toContain('urn:minetl:table:gis/site-places')
    const urn = liveUrns(next).get('table-gis-site-places')
    expect(urn).toBe('urn:minetl:table:gis/site-places')
    const card = await loadCard(d2, next, urn as string)
    expect(card?.columns.map((c) => c.name)).toEqual(['site_id'])
    expect(card?.facts).toEqual([{ label: 'Rows', value: '10' }])
  })
})
