# Map

> **Draft.** This page describes a design that is being built. What is published of this layer today is a first version, named in
> [data](data.md#unify).

A mapping says what each column means, and what has to be done to read it (schema mapping).

<!-- figure: mapping -->

## Rows

A table's mapping is one or more blocks of rows. Each row says that one column means one property, and the few facts needed to
read it: its unit, the text that means "nothing", the term a count is about. A second kind of row says that one code
means one term. A row holds no formula.

This is part of the mapping of a made-up register:

```yml
xx_egs_occurrences:
  data:
    aside: {OBJECTID: system}
    blocks:
      - record: {kind: site, key: OCC_ID, key_space: xx_survey}
        columns:
          OCC_NAME: name
          STATUS: {is: status, by: label}
          WKG_CND: not_understood
          DEPTH_FT: {is: depth_m, unit: "[ft_i]"}
          SHAFTS: {is: working_count, of: SHAFT}
```

## Expressions

No new language is invented for this. Each part uses one that exists:

| Part | Written in |
|---|---|
| this column is that property | rows, with the columns of [SSSOM](https://mapping-commons.github.io/sssom/) |
| units | [UCUM](https://ucum.org) codes, such as `[ft_i]` for feet |
| reshaping a table, and the scope of a [rule](polyfill.md#rules) | SQL, run by DuckDB |
| a depth inside a sentence | a named, tested Python function; a mapping can only refer to it |

[CEL](https://cel.dev), a small language for conditions, was considered. It would be a second language beside SQL that does the same work, so it is
kept for the day a condition has to be evaluated where DuckDB is not, such as in the API.

## Trial

Tried on all 36 mappings we have (71 tables): 31 tables need a query, 13 of them among the 19 tables of the hardest
source. So queries are not rare: most tables of an old database with notes in its cells, few or none of a flat
register. Compared with the statements made by today's code, the settled form gave 1,753,382 against 1,733,527. Each difference
was explained: some are faults in today's code, and most are choices of the design, such as how a unit is spelled. These
mappings were converted from ones that people wrote. How well a model writes them has not been measured.

## Coverage

- Every column of every table is accounted for: it has a meaning, is read by the block's query, is set aside with a reason, or is **not
  understood**. Nothing is dropped
  in silence, and a card shows the count of each.
- A block is the record its rows are about, the rows, and sometimes a short SQL query that reshapes the table first
  (one text cut across many rows, or a list in one cell). The block's rows then say what the query's columns mean.
  Most tables have one block. A table with plain columns and a list in a cell has two.
- A statement names the row that made it, and who wrote that row.
