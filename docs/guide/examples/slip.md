# Slip

The deepest mine in the joined table is Albion, an abandoned gold mine in Queensland, at 2,015 metres. That is hard to believe, because half of all recorded depths are 10 metres or less. This example follows the number back to the words it was read from. It needs only [DuckDB](https://duckdb.org), and takes five minutes.

```sql "depth_m__statement_id"
SELECT name, depth_m, length_m, width_m, depth_m__statement_id
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE depth_m IS NOT NULL
ORDER BY depth_m DESC
LIMIT 1;
```

```text title="Output" "2015.0" "53526be357f3b15b"
ALBION | 2015.0 | 115.0 | 15.0 | 53526be357f3b15b
```

## Statement

The last column leads to the statement behind the number: the list, the row, the column, and the rule that read it.

```sql "53526be357f3b15b"
SELECT source_id, source_row, source_column, rule
FROM 'hf://datasets/drksci/minetl-facets/facets/statement/au_qld_minocc/*.parquet'
WHERE id = '53526be357f3b15b';
```

```text title="Output" "work_extent"
au_qld_minocc | 17400 | work_extent | dimensions_v1
```

## Words

The publisher's own table is stored as it was served, so the cell can be read:

```sql "work_extent"
SELECT occur_name, work_extent
FROM 'hf://datasets/drksci/minetl-source/tables/au_qld_minocc/data/part-*.parquet'
WHERE occur_name = 'ALBION' AND work_extent LIKE '%2015%';
```

```text title="Output" "2015M DEEP"
ALBION | 115M LONG X 15M WIDE X 2015M DEEP
```

The rule read it correctly: the list does say 2015. Only somebody who knows the mine can say what was meant, so minetl does not guess. The list stays as it is, the number stays visible, and a person can draft an [erratum](../errata.md) for it; laying that over the joined table is a draft. The answers here are from 29 December 2026.
