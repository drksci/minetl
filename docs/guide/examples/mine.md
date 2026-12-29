# Mine

Mount Morgan, in Queensland, was one of Australia's great gold and copper mines. It is on five public lists, by two agencies, and they don't agree on where it is, what it is, or what to call its status. This example follows it through the real, published data. It needs only [DuckDB](https://duckdb.org), and takes five minutes.

## Site

In the joined table it is one row:

```sql "AMA-H4RX4557EW"
SELECT name, status_raw, lon, lat, len(sources) AS lists, n_members AS records
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE id = 'AMA-H4RX4557EW';
```

```text title="Output" "ABANDONED MINE"
MOUNT MORGAN | ABANDONED MINE | 150.369186 | -23.637039 | 5 | 6
```

## Records

Six records were joined into that row. The next query asks why each of them is there:

```sql "basis" "distance_m"
SELECT source_id, key, basis, round(distance_m) AS metres
FROM 'hf://datasets/drksci/minetl-facets/facets/site_member/**/*.parquet'
WHERE site_id = 'AMA-H4RX4557EW'
ORDER BY metres NULLS FIRST, source_id;
```

```text title="Output" "615" "706"
au_qld_minocc      | 494270 | anchor        | -
au_qld_minocc_db   | 494270 | key           | -
au_nat_deposits    | 333486 | position_name | 615
au_nat_mineview    | 333486 | position_name | 615
au_nat_occurrences | 333486 | position_name | 615
au_nat_occurrences | 338862 | position_name | 706
```

The first two are lists by the state of Queensland, which use the same number for the mine. The others are by Geoscience Australia, the national agency, which has numbers of its own. They were joined because the name is the same and the points are within a kilometre: [the rules](../match.md#today). For two points of one mine 615 metres is far, so the distance is kept, and you can set a stricter limit in your own query.

## Conflicts

Where the lists disagree, every answer is kept:

```sql "site_conflict"
SELECT attribute, "values"
FROM 'hf://datasets/drksci/minetl-facets/facets/site_conflict/**/*.parquet'
WHERE site_id = 'AMA-H4RX4557EW' AND attribute IN ('status_raw', 'site_kind', 'position');
```

```text title="Output" "historic mine"
status_raw | ABANDONED MINE; historic mine
site_kind  | MINE; DEPOSIT; OCCURRENCE
position   | -23.637039, 150.369186; -23.635600, 150.375000; -23.637100, 150.376100
```

The state's own list comes first, because it is the register, and the national lists are compiled from others. So its position and its words are shown. An `id` in the `statement` table leads from any of these values to the list, the row and the column it was read from, and from there to the [file as it was served](../data.md#lineage).

These answers are from 29 December 2026. The lists change, and so may the rows. A status is the publisher's word about its record, and says nothing about whether a place may be entered.
