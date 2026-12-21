// A card: the JSON the Job precomputes for one thing at `cards/<urn>.json` (D157). PROVISIONAL schema; every number is already computed.
export interface CardFact { label: string; value: string }
export interface Card { urn: string; summary: string | null; facts: CardFact[] }

export class CardError extends Error {}

export function parseCard(input: unknown, urn: string): Card {
  const o = input as { urn?: unknown; summary?: unknown; facts?: unknown } | null
  if (typeof o !== 'object' || o === null || o.urn !== urn) throw new CardError(`card is not for ${urn}`)
  if (o.summary !== undefined && o.summary !== null && typeof o.summary !== 'string') throw new CardError('card.summary: expected string')
  const facts = o.facts ?? []
  if (!Array.isArray(facts)) throw new CardError('card.facts: expected array')
  return {
    urn,
    summary: (o.summary as string | null | undefined) ?? null,
    facts: facts.map((f, i) => {
      const x = f as { label?: unknown; value?: unknown }
      if (typeof x?.label !== 'string' || typeof x.value !== 'string') throw new CardError(`card.facts[${i}]: expected {label, value} strings`)
      return { label: x.label, value: x.value }
    }),
  }
}
