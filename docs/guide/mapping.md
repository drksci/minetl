# Mapping

> **Draft.** This page describes a design that is being built. What is published of this layer today is a first version, named in
> [data](data.md#unify).

A mapping says what each column means, and what has to be done to read it (schema mapping).

<!-- figure: mapping -->

## Rows

A table's mapping is one or more blocks of rows. Each row says that one column means one property, and the few facts needed to
read it: its unit, the text that means "nothing", the term a count is about. A second kind of row says that one code
means one term. A row holds no formula.

```yml
xx_egs_occurrences:
  data:
    aside: {OBJECTID: system}
    blocks:
      - record: {kind: site, key: OCC_ID}
        columns:
          OCC_NAME: name
          STATUS: status
          DEPTH_FT: {is: depth_m, unit: "[ft_i]"}
          SHAFTS: {is: working_count, of: SHAFT}
```

## Coverage

- Every column of every table has a row: a meaning, set aside with a reason, or **not understood**. Nothing is dropped
  in silence, and a card shows the count of each.
- A block is the record its rows are about, the rows, and sometimes a short SQL query that reshapes the table first
  (one text cut across many rows, or a list in one cell). The block's rows then say what the query's columns mean.
  Most tables have one block. A table with plain columns and a list in a cell has two.
- A statement names the row that made it, and who wrote that row.

## Trial

Tried on all 36 mappings we have (71 tables): 31 tables need a query, 13 of them among the 19 tables of the hardest
source. So queries are not rare: most tables of an old database with notes in its cells, few or none of a flat
register. Rows and queries together gave the values we publish today: of 2,425,309 statements, 788 came only from
the rows and 387 only from today's code, and each difference was traced to a fault in today's code.
