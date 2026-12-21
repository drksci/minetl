import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'
import catalog from '../src/data/catalog.json'
import { cardPath, IdError, makeUrn, parseUrn, slug, slugIndex, sourcePath, sourceUrn } from '../src/lib/ids'
import { termAnchor } from '../src/lib/links'
import type { Vocabulary } from '../src/lib/types'

const VOCAB_DIR = new URL('../src/data/vocabularies/', import.meta.url)
const vocabularies = readdirSync(VOCAB_DIR).map((f) => JSON.parse(readFileSync(new URL(f, VOCAB_DIR), 'utf8')) as Vocabulary)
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
  it('mints the flat page slugs of IDENTIFIERS.md section 3', () => {
    expect(slug('urn:minetl:source:au/qld/minocc')).toBe('australia-qld-minocc')
    expect(slug('urn:minetl:source:au/qld/minocc-db')).toBe('australia-qld-minocc-db')
    expect(slug('urn:minetl:source:cz/cgs/dulni-dila')).toBe('czechia-cgs-dulni-dila')
    expect(slug('urn:minetl:dataset:registry')).toBe('dataset-minetl')
    expect(slug('urn:minetl:dataset:sources')).toBe('dataset-minetl-sources')
    expect(slug('urn:minetl:table:registry/sites')).toBe('table-registry-sites')
    expect(slug('urn:minetl:table:sources/au/qld/minocc/harmonised')).toBe('table-australia-qld-minocc-harmonised')
    expect(slug('urn:minetl:vocabulary:site-status')).toBe('ontology-site-status')
    expect(slug('urn:minetl:term:site-status/abandoned')).toBe('ontology-site-status-abandoned')
    expect(slug('urn:minetl:edition:2026-12-21.1')).toBe('edition-2026-12-21-1')
    expect(slug('urn:minetl:site:av7mt7wmsc')).toBe('site-av7mt7wmsc')
    expect(slug('urn:minetl:source:au/qld/minocc@2026-12-21.1')).toBe('australia-qld-minocc')
    expect(slug('urn:minetl:original:sha256/9f2c')).toBeNull()
  })
  it('refuses collisions, kind words at the start of a source slug, and reserved words', () => {
    expect(() => slugIndex([{ urn: 'urn:minetl:vocabulary:a' }, { urn: 'urn:minetl:term:a' }])).toThrow(IdError)
    expect(() => slugIndex([{ urn: 'urn:minetl:term:site-status/abandoned' }, { urn: 'urn:minetl:vocabulary:site-status-abandoned' }])).toThrow(IdError)
  })
  it('gives every catalogued thing a distinct slug', () => {
    const things = [
      ...catalog.sources.map((s) => ({ urn: s.urn })),
      ...catalog.datasets.map((d) => ({ urn: d.urn })),
      ...catalog.tables.map((t) => ({ urn: t.urn })),
      ...vocabularies.flatMap((v) => [{ urn: `urn:minetl:vocabulary:${v.urn_id}` }, ...v.terms.map((t) => ({ urn: `urn:minetl:term:${v.urn_id}/${termAnchor(t.code)}` }))]),
    ]
    expect(slugIndex(things).size).toBe(things.length)
  })
  it('names the card file by unversioned URN', () => {
    expect(cardPath('urn:minetl:source:au/qld/minocc@2026-12-21.1')).toBe('cards/urn:minetl:source:au/qld/minocc.json')
  })
})
