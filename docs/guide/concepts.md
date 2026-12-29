# Concepts

Four ideas carry the design. Each is shown with the [haunted houses](examples.md) of Acme County.

## Layers

minetl keeps what was said apart from what it means.

<!-- figure: layers -->

The lower layer is never changed, so any value in the upper one can be followed down to the bytes that said it:

<!-- figure: trace -->

## Ontology

The upper layer needs shared words: `ghosts`, whatever each office calls it. Such a list of things and what can be said of them is an **ontology**. minetl
does not start from a finished one. It is worked out from the columns that exist, and grows as sources are added.

<!-- figure: vocabulary -->

An AI model proposes what a column means, and a test decides whether the proposal is used. *Being built; today's are written by hand.*
[Ontology](ontology.md), [map](map.md)

## Demand

Most of this data is never looked at, and some answers take work to find. So minetl takes what is cheap, notes where the rest is, and does the heavy work for what
somebody asks for (lazy evaluation).

<!-- figure: demand -->

Every value says how it came to be. An application that must not show a model's guess says so, and is told what it is missing.
[Polyfill](polyfill.md), [API](api.md)

## Ripple

When an office corrects one row, only its table and the map areas it is in are made again. The same holds when the meaning of a column changes, or a correction is
added. *Built for the source layer; coarser than this in the unify layer today.* [Ripple](ripple.md)

Next: the [architecture](architecture.md), or the [examples](examples.md).
