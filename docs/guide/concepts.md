# Concepts

Four ideas carry the design: two layers, an ontology worked out from the data, work done on demand, and changes that travel only as
far as they matter. [Why](why.md) says what they are for.

## Layers

minetl keeps what was said apart from what it means.

| | Source | Unify |
|---|---|---|
| Holds | what each publisher served, byte for byte, and tables of it | the same facts in one vocabulary, one record for each site |
| [Mary Kathleen](why.md#problem), a real mine | five rows, in five tables | one site that names its five records |
| Changes a value | never | converts it in a table of its own, and names the source |
| State | built: 361 sources have tables | a first version joins 14 Australian sources; the [full design](ontology.md) is being built |

Because the lower layer is never changed, any value in the upper one can be followed down to the publisher's own row, and
the fetch that brought it. This is a real
one. The publisher never gave a depth as a number; a rule read it out of a sentence:

<!-- figure: origin -->

## Ontology

The upper layer needs a shared model of what exists (sites, workings, documents) and what can be said of it (`depth_m`, `status`): an
**ontology**. minetl does not take one as given. It is worked out from the columns that exist, laid beside open standards, and
grows as sources are added.

An AI model proposes what a column means. Whether the proposal is used is decided by a test on columns whose answer is known, not by
how sure the model says it is. *Designed, being built.* Today's mappings are written by hand. [Ontology](ontology.md),
[mapping](map.md)

## Demand

Most of this data is never looked at. In the unified site table, positions aside, 30% of the cells have a value. Many of the others could be filled, from a
scanned report or by a model, but doing that for every site would be slow and dear, and mostly wasted.

So the data stays **cold**, as files that need nothing to be left alone, and the heavy work is done only for what someone needs. This is
lazy evaluation, from the application back to the publisher:

<!-- figure: demand -->

Every value says how it came to be: `source` where a publisher stated it, `curated` where a person corrected it, `derived` where a rule
worked it out, `inferred` where a model
did, with its confidence. An application that must not show a model's guess says so, and is told what it is missing.
[Polyfill](polyfill.md), [API](api/read.md)

## Ripple

Everything in the upper layer is made from something below it. When a publisher corrects one row, only what was made from that row is made
again, and it is published together. The same holds when the meaning of a column changes, or a correction is
added. *Built for the source layer; coarser than this in the unify layer today.* [Ripple](ripple.md)

Next: the [architecture](architecture.md), the [examples](examples.md), or [read the data](data.md).
