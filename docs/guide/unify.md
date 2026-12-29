# Unify

> **Draft.** A first version is published. This is the design that replaces it, and it is being built.

The unify layer puts the same facts into shared words, with one record for each thing. It never overwrites a publisher: every value names its source,
and the answers that were not chosen are kept.

<!-- figure: unify -->

| Page | Answers |
|---|---|
| [Read](unify/read.md) | What does it take from the source layer? |
| [Ontology](ontology.md) | What are the shared words, and how do they grow? |
| [Map](map.md) | How does a publisher's column get its meaning? |
| [Match](match.md) | When are two records the same thing? |
| [Polyfill](polyfill.md) | How does a gap get a value, and within which budget? |
| [Write](unify/write.md) | Which tables come out, and how are they published? |
| [Ripple](ripple.md) | What is made again when something changes? |

These pages use the [haunted houses](examples.md) of Acme County. minetl itself is used for mine sites, where the main kind of thing is a `site`
instead of a `house`.
