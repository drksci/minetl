# Map

> **Draft.** A first version is published. This is the design that replaces it, and it is being built. Today's mappings were written by hand.

A mapping says what each column means, and what has to be done to read it (schema mapping). An AI proposes each one, a
trial decides whether it is used, and a person can change any.

<!-- figure: mapping -->

## Rows

A table's mapping is a list of short rows. Each says that one column means one property, with the few facts needed to read it: its unit, or the text that
means "nothing". A row holds no formula. This is the Town Hall's (`HOUSE_NO` is its own number for each house, left out of the drawings):

```yml
town_hall:
  data:
    aside: {HOUSE_NO: key}
    blocks:
      - record: {kind: house, key: HOUSE_NO, key_space: town_hall}
        columns:
          HOUSE_NM: name
          GHOST_CT: ghosts
          HT_FT: {is: height_m, unit: "[ft_i]"}
          STATUS: {is: status, by: label}
```

Some tables have to be reshaped first, such as one with a list in a cell. Their block starts with a short SQL query, and its rows say what the
query's columns mean.

## Completeness

Every column is accounted for. It has a meaning, is set aside with a reason, or is **not understood**. Nothing is dropped in silence, and
the table's card shows the count of each.

## Expressions

No new language is invented for this. Each part uses one that exists:

| Part | Written in |
|---|---|
| this column is that property | rows, with the columns of [SSSOM](https://mapping-commons.github.io/sssom/) |
| units | [UCUM](https://ucum.org) codes, such as `[ft_i]` for feet |
| reshaping a table, and the scope of a [rule](polyfill.md#rules) | SQL, run by DuckDB |
| a number inside a sentence | a named, tested Python function; a mapping can only refer to it |

[CEL](https://cel.dev), a small language for conditions, was considered. It would do the same work as SQL here, so it is kept for a place where
DuckDB is not, such as the API.

## Authors

An AI model proposes the rows, and a [trial](model.md#adaptation) decides whether they are used. A person can write or pin any of them. Each
statement names the row that made it, and who wrote that row.

## Examples

<!-- figure: at_map -->
