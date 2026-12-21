import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'
import catalog from '../src/data/catalog.json'
import { cardPath, IdError, makeUrn, parseUrn, slug, slugIndex, sourcePath, sourceUrn } from '../src/lib/ids'
import { termAnchor } from '../src/lib/links'
import type { Vocabulary } from '../src/lib/types'

const FIXTURE = JSON.parse(readFileSync(new URL('../../../tests/fixtures/slugs.json', import.meta.url), 'utf8')) as { pairs: [string, string | null][] }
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
  it('mints the flat page slugs of IDENTIFIERS.md section 3, as the Python side does', () => {
    for (const [urn, expected] of FIXTURE.pairs) expect(slug(urn), urn).toBe(expected)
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
