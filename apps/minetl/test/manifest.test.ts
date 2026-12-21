import catalog from '../src/data/catalog.json'
import { describe, expect, it } from 'vitest'
import { ManifestError, parseManifest, SNAPSHOT } from '../src/lib/manifest'
import { sourceUrn } from '../src/lib/ids'
import { MANIFEST } from './helpers'

describe('manifest', () => {
  it('accepts a well-formed manifest', () => {
    expect(parseManifest(MANIFEST).sources[0]?.status).toBe('live')
  })
  it('names every problem', () => {
    const bad = { ...MANIFEST, sources: [{ ...MANIFEST.sources[0], status: 'done', rows: -1 }], datasets: 'x' }
    try { parseManifest(bad); expect.unreachable() } catch (e) {
      expect(e).toBeInstanceOf(ManifestError)
      const p = (e as ManifestError).problems.join('|')
      expect(p).toContain('sources[0].status'); expect(p).toContain('sources[0].rows'); expect(p).toContain('datasets')
    }
  })
  it('rejects a non-object and the wrong product', () => {
    expect(() => parseManifest(null)).toThrow(ManifestError)
    expect(() => parseManifest({ ...MANIFEST, product: 'ama' })).toThrow(/product/)
  })
  it('bundled snapshot covers the catalogue, urns agree with ids.ts, only minocc in progress', () => {
    expect(SNAPSHOT.sources).toHaveLength(catalog.sources.length)
    for (const s of SNAPSHOT.sources) expect(s.urn).toBe(sourceUrn(s.id))
    expect(SNAPSHOT.sources.filter((s) => s.status === 'in_progress').map((s) => s.id)).toEqual(['au_qld_minocc', 'au_qld_minocc_db'])
  })
})
