# Export

One commodity as GeoJSON, ready for QGIS, [geojson.io](https://geojson.io) or a web map.

<!-- figure: export -->

## Run

<!-- example: export -->

## Method

Each site becomes a point that says which source its position came from. The file is plain GeoJSON in longitude and latitude, so nothing has to be
set when it is opened. Only sites whose *main* commodity is uranium are taken; 18% of the sites have one recorded.

## Next

- Pass another code: `export.py AU` for gold, `export.py CU` for copper.
- For a million rows, write GeoParquet instead: `COPY … TO 'sites.parquet'`, with DuckDB's `spatial` extension.

A recorded position can be wrong, and old workings are dangerous. This is not for navigation.
