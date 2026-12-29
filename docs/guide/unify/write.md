# Write

> **Draft.** Designed, being built. The tables published today are listed in [data](../data.md#unify).

What the unify layer produces, how it is divided into files, and how it goes live.

## Tables

| Table | One row is | Divided by |
|---|---|---|
| `statement` | one thing one record says: record, property, value, unit, origin, and the row it came from | source |
| `link` | two records that may be the same thing, with the method, the evidence and the decision | map area |
| `member` | which site a record belongs to | - |
| `cell` | the value shown for one property of one thing, or the reason there is none | map area |
| `site`, `working`, `document` … | one thing, with its shown values as columns | map area |
| `mapping`, `property`, `term` | the ontology and how each column maps to it, as data | - |
| `change` | one change to the ontology, with its evidence and its effect | - |

`statement` is the ground truth of this layer: every other table can be made again from it. A dash means the division is not decided yet.

## Choice

A site shows one value where several were stated. The choice is a sort, not a judgement, so anyone can repeat it:

```sql
SELECT DISTINCT ON (site, property) site, property, value, source
FROM statement
ORDER BY site, property,
         rank_of_origin,        -- a person, then a publisher, then a rule, then a model
         rank_in_property,      -- the property's own rule: the largest depth, the earliest year
         confidence DESC,
         retrieved_at DESC;
```

That is its shape; the names are simplified. The reasons for the order are on [Match](../match.md#values).

## Publishing

1. The files are sent first. Until they are named in a commit, no reader can see them.
2. The [checks](../match.md#proof) run over the whole build. If one fails, nothing goes live and the last build stays.
3. One commit names every file, with a manifest. Readers go from one whole version to the next.

Data under a licence that binds what is made from it, such as OpenStreetMap's, stays in files of its own, and takes no part in the choice.
