// Plain-English definitions of the words a newcomer meets, shown on hover or focus (shadcn HoverCard).
import type { ReactNode } from 'react'
import { HoverCard, HoverCardContent, HoverCardTrigger } from '@/components/ui/hover-card'

export const GLOSSARY = {
  ontology: ['Ontology', 'The one data model every source is translated into: what a mine site is, and what can be said about it.'],
  vocabulary: ['Vocabulary', 'A fixed list of allowed words for one field, such as the statuses a site can have.'],
  term: ['Term', 'One allowed word in a vocabulary, with its meaning.'],
  attribute: ['Field', 'One thing the model records about a site, such as its name, position or main commodity.'],
  mapping: ['Mapping', "How a publisher's columns are translated into the model's fields."],
  rule: ['Rule', "A small, versioned recipe that reads a value out of the publisher's text, for example a depth from a description."],
  derivation: ['Derived value', "A value a rule read from the publisher's own text, rather than one they stated in a field."],
  provenance: ['Provenance', 'Where a value came from: stated by the publisher, derived by a rule, or estimated.'],
  check: ['Check', 'An automatic test every edition must pass before it is published.'],
  edition: ['Edition', 'One published, unchangeable release of the data, named by its date.'],
  urn: ['URN', 'A permanent name for a thing in minetl, such as urn:minetl:source:au/qld/minocc. Links may change; the URN does not.'],
  raw: ['As published', "The publisher's records exactly as served, every column kept."],
  harmonised: ['Harmonised', 'The same records translated into the model, each value with its provenance.'],
  registry: ['Registry', 'One record per mine site across all sources, with a permanent id.'],
} as const satisfies Record<string, readonly [string, string]>

export type GlossaryKey = keyof typeof GLOSSARY

/** A word with its definition on hover; dotted underline so it reads as explained, not as a link. */
export function Explain({ term, children }: { term: GlossaryKey; children?: ReactNode }) {
  const [title, text] = GLOSSARY[term]
  return (
    <HoverCard openDelay={150} closeDelay={50}>
      <HoverCardTrigger asChild>
        <span tabIndex={0} className="cursor-help underline decoration-muted-foreground/50 decoration-dotted underline-offset-4">{children ?? title.toLowerCase()}</span>
      </HoverCardTrigger>
      <HoverCardContent className="w-72 text-sm">
        <p className="font-medium">{title}</p>
        <p className="text-muted-foreground">{text}</p>
      </HoverCardContent>
    </HoverCard>
  )
}
