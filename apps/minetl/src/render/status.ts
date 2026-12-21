import type { Status } from '../manifest'
import { html, type Safe } from './html'

/** Status is never colour alone: each state has a dot of its own shape (filled, half, ring, cross) and a word. */
export const STATUS: Record<Status, { label: string; rank: number }> = {
  live: { label: 'Live', rank: 0 },
  in_progress: { label: 'In progress', rank: 1 },
  failed: { label: 'Failed', rank: 2 },
  planned: { label: 'Planned', rank: 3 },
}

export const dot = (s: Status): Safe => html`<span class="dot dot-${s}" aria-hidden="true"></span>`

/** A dot and its word, for lists and tables. */
export const statusMark = (s: Status): Safe => html`<span class="status">${dot(s)}${STATUS[s].label}</span>`

/** The same, as a rounded pill for page headers. */
export const statusPill = (s: Status): Safe => html`<span class="pill">${dot(s)}${STATUS[s].label}</span>`
