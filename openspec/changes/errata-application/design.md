# Design

Section 6 of `errata/design.md`, moved here unchanged. The list, its operations, the guard, the states and what a
conflict is are in that change.

## Applying them

```python
def corrected(tables: Mapping[str, pa.Table], errata: pa.Table) -> tuple[dict[str, pa.Table], pa.Table]:
    """Copies of the tables as they are to be read, and a row of `erratum_use` for each erratum."""
```

`statement` calls it on what it has read, before the mapping. Its input hash gains the hash of that source's errata.
`site` takes `link` and `unlink` of `same_as` and `part_of`; the producer of `site_document` takes its own. Nothing is
written to `tables/`.

**The audit** is a facet, `erratum_use`, partitioned by source: `erratum_id`, `source`, `table`, `key`, `column`,
`value_served`, `value_used`, `state`, and the snapshots of the list and of the source. `statement` gains `erratum_id`,
and a statement that has one does not have the origin `source`. A site already names the statement behind each value
(`<attribute>__statement_id`), so any value goes from site to statement to erratum to the publisher's cell.

A `link` or `unlink` can change which record a site's id is made from. The existing alias and the existing hold on lost
ids (`MAX_GONE`) apply; nothing is added.
