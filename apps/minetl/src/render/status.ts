import type { Status } from '../manifest'
import { html, type Safe } from './html'

/** Status is never colour alone: each state has a glyph and a word (colour only tints the glyph). */
export const STATUS: Record<Status, { label: string; glyph: string; rank: number }> = {
  live: { label: 'Live', glyph: '●', rank: 0 },
  in_progress: { label: 'In progress', glyph: '◐', rank: 1 },
  failed: { label: 'Failed', glyph: '✕', rank: 2 },
  planned: { label: 'Planned', glyph: '○', rank: 3 },
}

export const chip = (s: Status): Safe =>
  html`<span class="chip chip-${s}"><span class="glyph" aria-hidden="true">${STATUS[s].glyph}</span>${STATUS[s].label}</span>`
