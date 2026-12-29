# Quickstart

From nothing to a map in five minutes, and then the proof behind one number on it. You need [uv](https://docs.astral.sh/uv/), which fetches
Python and the rest. There is no account, no key and no download to manage: the data is read where it is published.

## Ask

Which mines are near Mary Kathleen, an old uranium mine in Queensland?

```sh
uv run https://raw.githubusercontent.com/drksci/minetl/main/examples/nearest.py
```

```text title="Output"
  km  site                                 mined  sources
 0.0  MARY KATHLEEN                        REE    5
 0.1  Mary Kathleen-Remnant ore (uranium)  -      1
 0.3  Mary Kathleen -Tailings Dump         -      1
```

Five official records were joined into the first line. For a place of your own, add its longitude and latitude to the command.

## Map

Write every site that has gold to a file:

```sh
uv run https://raw.githubusercontent.com/drksci/minetl/main/examples/export.py AU
```

Drop `AU.geojson` onto [geojson.io](https://geojson.io), or open it in QGIS. For another metal, use its [code](columns.md#commodities).

## Prove

One of those sites is said to be 230 m deep. Who says so?

```sh
uv run https://raw.githubusercontent.com/drksci/minetl/main/examples/trace.py
```

```text title="Output"
site       MARY KATHLEEN: 230 m deep
statement  derived by dimensions_v1, from au_qld_minocc, row 13676
row        work_extent = '300M LONG X 300M WIDE X 230M DEEP'
bytes      1,847,969 bytes, fetched 2026-12-22
sha256     6794ba34e82e1bc5…  unchanged
```

The number leads to a sentence in Queensland's register, and to the bytes its server sent, which have not changed since.
[How it works](examples/trace.md)

## Query

Everything is Parquet, so any question can be put in SQL. This one asks what was mined at the abandoned sites:

```python
# /// script
# dependencies = ["duckdb"]
# ///
import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
for code, sites in duckdb.sql(f"""
    SELECT unnest(commodity_codes) AS code, count(*) AS sites
    FROM '{SITES}'
    WHERE status = 'ABANDONED'
    GROUP BY code ORDER BY sites DESC LIMIT 3
""").fetchall():
    print(code, sites)
```

Save it as `mined.py` and run it with `uv run mined.py`:

```text title="Output"
AU 9127
CU 3929
SN 3654
```

The sites are Australian so far. The registers of other countries are published too, each in its own columns: see
[coverage](coverage.md), and [copper](examples/copper.md) for a first question across six of them.

Next: the [examples](examples.md), the [columns](columns.md) of the table, or [why](why.md) this exists.
