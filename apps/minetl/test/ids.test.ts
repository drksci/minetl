import { describe, expect, it } from 'vitest'
import { cardPath, IdError, makeUrn, parseUrn, permalink, permalinkOfUrn, refFromPath, sourceMachineId, sourcePath, sourceUrn } from '../src/lib/ids'
import { SNAPSHOT } from '../src/lib/manifest'

describe('ids', () => {
  it('derives the source path: first two underscores become slashes, later ones hyphens', () => {
    expect(sourcePath('au_qld_minocc')).toBe('au/qld/minocc')
    expect(sourcePath('au_qld_minocc_db')).toBe('au/qld/minocc-db')
    expect(sourceUrn('au_qld_minocc')).toBe('urn:minetl:source:au/qld/minocc')
  })
  it('rejects ids that do not fit', () => {
    expect(() => sourcePath('minocc')).toThrow(IdError)
    expect(() => makeUrn({ kind: 'source', path: 'au/../x' })).toThrow(IdError)
    expect(() => makeUrn({ kind: 'source', path: 'au/qld/minocc_db' })).toThrow(IdError) // no underscores in a URN
    expect(() => parseUrn('urn:minetl:edition:yesterday')).toThrow(IdError)
    expect(() => parseUrn('urn:other:source:a/b')).toThrow(IdError)
    expect(() => parseUrn('urn:minetl:thing:a')).toThrow(IdError)
  })
  it('maps URNs to permalinks and back', () => {
    expect(permalinkOfUrn('urn:minetl:source:au/qld/minocc')).toBe('/dossier/minetl/sources/au/qld/minocc')
    expect(permalinkOfUrn('urn:minetl:dataset:sources')).toBe('/dossier/minetl/datasets/sources')
    const ref = refFromPath('/sources/au/qld/minocc')
    expect(ref).toEqual({ kind: 'source', path: 'au/qld/minocc' })
    expect(permalink(ref!)).toBe('/dossier/minetl/sources/au/qld/minocc')
    expect(refFromPath('/sources')).toBeNull()
    expect(refFromPath('/widgets/x')).toBeNull()
    expect(refFromPath('/sources/A/B')).toBeNull()
  })
  it('every catalogued source id round-trips through its URN path', () => {
    for (const s of SNAPSHOT.sources) expect(sourceMachineId(sourcePath(s.id))).toBe(s.id)
  })
  it('knows the ratified kinds and the @edition pin', () => {
    const urn = 'urn:minetl:site:av7mt7wmsc@2026-12-21.1'
    expect(parseUrn(urn)).toEqual({ kind: 'site', path: 'av7mt7wmsc', edition: '2026-12-21.1' })
    expect(permalinkOfUrn(urn)).toBe('/dossier/minetl/sites/av7mt7wmsc@2026-12-21.1')
    expect(permalinkOfUrn('urn:minetl:edition:2026-12-21.1')).toBe('/dossier/minetl/editions/2026-12-21.1')
    expect(permalinkOfUrn('urn:minetl:original:sha256/9f2c')).toBe('/dossier/minetl/originals/sha256/9f2c')
    expect(permalinkOfUrn('urn:minetl:report:irvinebank')).toBe('/dossier/minetl/reports/irvinebank')
    expect(refFromPath('/sites/av7mt7wmsc@2026-12-21.1')).toEqual({ kind: 'site', path: 'av7mt7wmsc', edition: '2026-12-21.1' })
  })
  it('names the card file by unversioned URN', () => {
    expect(cardPath('urn:minetl:source:au/qld/minocc@2026-12-21.1')).toBe('cards/urn:minetl:source:au/qld/minocc.json')
  })
})
