# Gaps

Before using a dataset, ask how full it is. This gives the share of sites that have each property, and who gave it.

<!-- figure: gaps -->

## Run

<!-- example: gaps -->

## Method

Every property has a column for its origin. `source` means that a publisher stated the value. Anything else was worked out by minetl: most of the
depths were read by a rule from one publisher's free text.

So 9% of the sites have a depth, and that is worth knowing before drawing a conclusion from depths. Filling the rest, for the sites that are worth
it, is the work of a [polyfill](../polyfill.md).

## Next

- Add `description`, `locality` or `width_m` to the list.
- The reason for a gap, one of seven, is [designed](../match.md#values).
