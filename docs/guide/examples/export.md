# Export

Every site where one commodity is recorded, as GeoJSON: ready for QGIS, [geojson.io](https://geojson.io) or a web map. It is shown here with uranium,
from Olympic Dam in South Australia to Mary Kathleen in Queensland.

<!-- figure: export -->

## Run

<!-- example: export -->

## Next

- Pass another code: `export.py AU` for gold, `export.py CU` for copper. All the [codes](../columns.md#commodities).
- For a million rows, write GeoParquet instead: `COPY … TO 'sites.parquet'`, with DuckDB's `spatial` extension.

A recorded position can be wrong, and old workings are dangerous. This is not for navigation.
