// The index pages' drill-down (src/ama/pagehtml.py `_drill_html`) is styled only by the app's stylesheet, which the data
// step copies to `<assets>/pages.css`. These rules are what keeps it usable on a phone; guard them here.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const css = readFileSync(new URL('../src/styles/app.css', import.meta.url), 'utf8')
const rules = (sel: string) => css.split('\n').filter((l) => l.trimStart().startsWith(sel))

describe('the drill-down chips', () => {
  it('use the drksci tokens for colour, never a literal one (the mask gradient aside)', () => {
    const drill = css.split('\n').filter((l) => l.includes('.drill'))
    expect(drill.length).toBeGreaterThan(8)
    for (const line of drill) expect(line.replace(/mask-image:[^;]*;/g, '')).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(/i)
  })

  it('keep the grid column from growing to the width of a scrolling row (the note overflowed on a phone)', () => {
    expect(rules('.drill { display: grid;')[0]).toContain('grid-template-columns: minmax(0, 1fr)')
  })

  it('mark the current chip and give every chip a touch-sized box', () => {
    expect(css).toMatch(/\.drill li > a\[aria-current\] \{[^}]*background: var\(--ds-color-ink\)/)
    expect(css).toMatch(/\.drill li > a, \.drill li > span \{[^}]*min-height: 2\.5rem/)
  })

  it('scroll sideways in one row on a narrow screen instead of stacking', () => {
    const narrow = css.slice(css.indexOf('@media (max-width: 44rem)'))
    expect(narrow).toMatch(/\.drill ul \{ flex-wrap: nowrap; overflow-x: auto;/)
  })
})
