# Write

> **Draft.** A first version is published. This is the design that replaces it, and it is being built. Today's tables are listed in [data](../data.md#unify).

What the unify layer produces, and how it goes live.

## Tables

| Table | One row is | Divided by |
|---|---|---|
| `statement` | one thing one record says: record, property, value, unit, origin, and the row it came from | source |
| `link` | two records that may be the same thing, with the evidence and the decision | map area |
| `member` | which thing a record belongs to | - |
| `cell` | the value shown for one property of one thing, or the reason there is none | map area |
| `house`, `document` … | one thing, with its shown values as columns | map area |
| `mapping`, `property`, `term` | the shared words, and how each column maps to them | - |
| `change` | one change to the shared words, with its evidence and its effect | - |

`statement` is the ground truth of this layer: every other table can be made again from it. A dash means the division is not decided yet.

## Choice

Where several values were stated, the choice is a sort, not a judgement, so anyone can repeat it:

```sql "DISTINCT ON (house, property)"
SELECT DISTINCT ON (house, property) house, property, value, source
FROM statement
ORDER BY house, property,
         rank_of_origin,        -- a person, then a publisher, then a rule, then a model
         rank_in_property,      -- the property's own rule: the largest height, the earliest year
         confidence DESC,
         retrieved_at DESC;
```

The names are simplified. The reasons for the order are on [Match](../match.md#values).

## Publishing

1. The files are sent first. Until they are named in a commit, no reader can see them.
2. The [checks](../match.md#proof) run over the whole build. If one fails, nothing goes live and the last build stays.
3. One commit names every file. Readers go from one whole version to the next.

Data under a licence that binds what is made from it, such as OpenStreetMap's, stays in files of its own, and takes no part in the choice.
