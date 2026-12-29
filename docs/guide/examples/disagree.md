# Disagree

One government department, two of its own datasets, and two answers to "what was mined here?".

<!-- figure: disagree -->

## Run

<!-- example: disagree -->

## Method

minetl does not settle the matter in silence. `site` shows one value, chosen by a [rule that anyone can repeat](../match.md#values), and
`site_conflict` keeps every other answer with its source.

Nearly all of these are between a map service and a database of the same department. Many are not errors: a deposit can hold both zinc and
tin, and each dataset names one first.

## Next

- Change the property to `status` or `name` for the longer lists.
- When a record is plainly wrong, an [erratum](../errata.md) says so without changing it.
