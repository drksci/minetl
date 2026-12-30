# Publisher

This example reads a real public server: the mineral occurrences of the Australian Capital Territory, which Geoscience Australia serves over WFS, a standard protocol for maps. It is a small list of 76 records. It takes five minutes, needs no account, and publishes nothing.

These lines are all that minetl has for it. They are in the catalogue already, shortened here:

```yaml "kind: wfs"
au_act_minocc:
  title: ACT Mineral Occurrences
  publisher: Geoscience Australia
  country: AU
  url: https://services.ga.gov.au/gis/earthresource/ows
  kind: wfs
  options: {type_name: "ama:MineralOccurrences", sort_by: ENO, cql_filter: "STATE='ACT'"}
  native_id: ENO
  cadence: weekly
  licence: CC-BY-4.0
```

## Check

Ask the server for one record. Nothing is stored:

```sh "check"
git clone --depth 1 https://github.com/drksci/minetl
cd minetl
uv run python -m minetl.runner check au_act_minocc
```

```text title="Output"
au_act_minocc: ok rows=1 ok
```

## Run

Fetch the whole list, and make a table of it on your own computer:

```sh "--no-publish"
uv run python -m minetl.runner run au_act_minocc --no-publish
```

```text title="Output" "rows=76"
au_act_minocc: ok rows=76 units=1 bytes=40928
stored 1
nothing was published and no facet was built: the next `run` does both with what is stored
due 1
due         au_act_minocc  not published yet
```

## Query

The table has the publisher's own columns, and any program that reads Parquet can open it. With [DuckDB](https://duckdb.org):

```sql "COMMODITY_NAMES"
SELECT COMMODITY_NAMES, count(*) AS records
FROM 'out/store/tables/au_act_minocc/data/part-*.parquet'
GROUP BY ALL
ORDER BY records DESC, COMMODITY_NAMES
LIMIT 3;
```

```text title="Output"
Gold | 32
Construction materials | 31
Copper | 2
```

## Yours

For a server that is not in the catalogue, [write an entry](../catalogue.md) like the one above. The [connectors](../connectors.md) page says which protocols are read, with an entry to copy for each. Please be kind to small servers: the [rules](../principles.md#access) are built in, so leave them on. The answers here are from 29 December 2026.
