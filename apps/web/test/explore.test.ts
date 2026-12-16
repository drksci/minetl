// The explorer route's helpers (src/explore.ts): attribute names for React, and the ?query to #/?query move.
import { describe, expect, it } from 'vitest'
import { attrsToProps, moveQueryToHash, QUERY_TO_HASH } from '../src/explore'

describe('attrsToProps', () => {
  it('renames what React spells differently and keeps the rest', () => {
    expect(attrsToProps({ class: 'notice top', role: 'note', 'aria-label': 'Atlas', 'data-route': 'atlas', id: 'x', href: '#results' })).toEqual({
      className: 'notice top', role: 'note', 'aria-label': 'Atlas', 'data-route': 'atlas', id: 'x', href: '#results',
    })
  })
  it('turns a bare boolean attribute into true', () => {
    expect(attrsToProps({ id: 'page', hidden: '' })).toEqual({ id: 'page', hidden: true })
  })
  it('refuses inline styles and handlers', () => {
    expect(() => attrsToProps({ style: 'color:red' })).toThrow()
    expect(() => attrsToProps({ onclick: 'x()' })).toThrow()
  })
})

describe('moveQueryToHash', () => {
  const run = (pathname: string, search: string, hash: string) => {
    const calls: unknown[][] = []
    moveQueryToHash({ pathname, search, hash }, { replaceState: (...a: unknown[]) => void calls.push(a) } as Pick<History, 'replaceState'>)
    return calls
  }
  it('moves a plain query into the #/ state', () => {
    expect(run('/dossier-ama-explore', '?a1=AU-QLD&leg=0', '')).toEqual([[null, '', '/dossier-ama-explore#/?a1=AU-QLD&leg=0']])
  })
  it('leaves an address that already has a hash, or no query', () => {
    expect(run('/dossier-ama-explore', '?a1=AU-QLD', '#/sources')).toEqual([])
    expect(run('/dossier-ama-explore', '', '')).toEqual([])
  })
  it('the inline script does the same', () => {
    const calls: unknown[][] = []
    const location = { pathname: '/dossier-ama-explore', search: '?sel=AMA-ABCDEFGHIJ', hash: '' }
    const history = { replaceState: (...a: unknown[]) => void calls.push(a) }
    new Function('location', 'history', QUERY_TO_HASH)(location, history)
    expect(calls).toEqual([[null, '', '/dossier-ama-explore#/?sel=AMA-ABCDEFGHIJ']])
  })
})
