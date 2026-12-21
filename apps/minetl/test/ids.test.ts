import { describe, expect, it } from 'vitest'
import { cardPath, IdError, makeUrn, parseUrn, slugIndex, slugOf, sourcePath, sourceUrn, type PageRef } from '../src/lib/ids'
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
  it('every catalogued source id makes a valid URN', () => {
    for (const s of SNAPSHOT.sources) expect(parseUrn(sourceUrn(s.id)).kind).toBe('source')
  })
  it('knows the ratified kinds and the @edition pin', () => {
    expect(parseUrn('urn:minetl:site:av7mt7wmsc@2026-12-21.1')).toEqual({ kind: 'site', path: 'av7mt7wmsc', edition: '2026-12-21.1' })
    expect(parseUrn('urn:minetl:original:sha256/9f2c')).toEqual({ kind: 'original', path: 'sha256/9f2c' })
  })
  it('mints flat page slugs from URNs and catalogue names', () => {
    const names = { countryName: (c: string) => ({ AU: 'Australia', CZ: 'Czechia' })[c] }
    expect(slugOf('urn:minetl:source:au/qld/minocc', names)).toBe('australia-qld-minocc')
    expect(slugOf('urn:minetl:source:au/qld/minocc-db', names)).toBe('australia-qld-minocc-db')
    expect(slugOf('urn:minetl:source:zz/x/y', names)).toBe('zz-x-y')
    expect(slugOf('urn:minetl:vocabulary:site-status')).toBe('ontology-site-status')
    expect(slugOf('urn:minetl:table:sources/au/qld/minocc/harmonised', names)).toBe('table-australia-qld-minocc-harmonised')
    expect(slugOf('urn:minetl:table:registry/sites')).toBe('table-registry-sites')
    expect(slugOf('urn:minetl:dataset:registry')).toBe('dataset-minetl')
    expect(slugOf('urn:minetl:dataset:sources')).toBe('dataset-minetl-sources')
    expect(slugOf('urn:minetl:source:au/qld/minocc@2026-12-21.1', names)).toBe('australia-qld-minocc')
  })
  it('keeps slugs unique across kinds by appending the kind', () => {
    const refs: PageRef[] = [
      { kind: 'source', urn: 'urn:minetl:source:au/qld/minocc', key: 'au_qld_minocc' },
      { kind: 'table', urn: 'urn:minetl:table:au/qld/minocc', key: 'x' },
    ]
    const index = slugIndex(refs, { countryName: () => 'Australia' })
    expect([...index.keys()]).toEqual(['australia-qld-minocc', 'table-au-qld-minocc'])
    const clash = slugIndex([{ kind: 'source', urn: 'urn:minetl:source:on/to/logy', key: 'a' }, { kind: 'vocabulary', urn: 'urn:minetl:vocabulary:to-logy', key: 'b' }], { countryName: () => 'Ontology' })
    expect([...clash.keys()]).toEqual(['ontology-to-logy', 'ontology-to-logy-vocabulary'])
  })
  it('names the card file by unversioned URN', () => {
    expect(cardPath('urn:minetl:source:au/qld/minocc@2026-12-21.1')).toBe('cards/urn:minetl:source:au/qld/minocc.json')
  })
})
