import { describe, expect, it } from 'vitest'
import { IdError, makeUrn, parseUrn, permalink, permalinkOfUrn, refFromPath, sourcePath, sourceUrn } from '../src/ids'

describe('ids', () => {
  it('derives the source path by splitting on the first two underscores', () => {
    expect(sourcePath('au_qld_minocc')).toBe('au/qld/minocc')
    expect(sourcePath('au_qld_minocc_db')).toBe('au/qld/minocc_db')
    expect(sourceUrn('au_qld_minocc')).toBe('urn:minetl:source:au/qld/minocc')
  })
  it('rejects ids that do not fit', () => {
    expect(() => sourcePath('minocc')).toThrow(IdError)
    expect(() => makeUrn('source', 'au/../x')).toThrow(IdError)
    expect(() => parseUrn('urn:other:source:a/b')).toThrow(IdError)
    expect(() => parseUrn('urn:minetl:thing:a')).toThrow(IdError)
  })
  it('maps URNs to permalinks and back', () => {
    expect(permalinkOfUrn('urn:minetl:source:au/qld/minocc')).toBe('/dossier/minetl/sources/au/qld/minocc')
    expect(permalinkOfUrn('urn:minetl:dataset:minetl-sources')).toBe('/dossier/minetl/datasets/minetl-sources')
    const ref = refFromPath('/sources/au/qld/minocc')
    expect(ref).toEqual({ kind: 'source', path: 'au/qld/minocc' })
    expect(permalink(ref!)).toBe('/dossier/minetl/sources/au/qld/minocc')
    expect(refFromPath('/sources')).toBeNull()
    expect(refFromPath('/widgets/x')).toBeNull()
    expect(refFromPath('/sources/A/B')).toBeNull()
  })
})
