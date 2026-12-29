# Concepts

A usual pipeline is pushed. Somebody agrees the columns, loads everything, and hopes that it is what people will ask for.
**minetl is pulled.** It keeps what was said, and works out the meaning, the joins and the missing values as they are needed.

Four ideas make that possible, and each has a price. They are shown here with the [haunted houses](examples.md) of Acme County.

| Idea | What you gain | What you give up |
|---|---|---|
| [Layers](#layers) | no mistake is final | the data is stored twice |
| [Model](#model) | nobody has to agree on the columns first | the shared words change, so they carry versions |
| [Demand](#demand) | work is done only for what is asked | the first to ask waits |
| [Ripple](#ripple) | an update costs what changed, not what exists | every step must record what it was made from |

## Layers

**A wrong meaning can be mended. A lost record cannot.** So what a publisher said is kept apart from what it means, and is never changed. Everything above the bytes can be deleted and made again. There are no migrations, and any
value can be followed down to the bytes it came from.

<!-- figure: layers -->

<!-- figure: trace -->

## Model

**The columns are found, not designed.** The shared words, such as `ghosts`, are worked out from the columns that exist, and grow with each source. A new office cannot break the model: at worst its column is not understood yet, and is shown as a gap. An AI proposes what a column means, and a
test decides whether that is used. *Being built; today's are written by hand.* [Model](model.md), [map](map.md)

<!-- figure: vocabulary -->

## Demand

**Most of an archive is never opened, so reading all of it first is mostly waste.** The Ghost Society has 1,000 letters. To scan them all and have an AI read them takes a budget of 9,000. If people ask about 40 houses, with a letter each, it takes 360.

<!-- figure: fill -->

minetl collects what is cheap, notes where the rest is, and does the heavy work when somebody asks. Every value says how it came to be, so an application
can refuse an AI's guess. *Designed; today the tables are read as files.* [Polyfill](polyfill.md), [API](api.md)

## Ripple

**An update should cost what changed, not what exists.** When an office corrects one row, its table and the map areas it is in are made again, and nothing
else:

<!-- figure: at_ripple -->

The same holds when the meaning of a column changes, or a correction is added. *Built for the source layer; coarser than this in the unify layer
today.* [Ripple](ripple.md)
