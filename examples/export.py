# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""One commodity as GeoJSON, for QGIS, geojson.io or a web map."""

import json
import sys
from pathlib import Path

import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
code = sys.argv[1] if len(sys.argv) > 1 else "U"

rows = duckdb.execute(
    """
    SELECT id, name, lon, lat, position__source_id
    FROM read_parquet(?)
    WHERE primary_commodity_code = ? AND lon IS NOT NULL
    ORDER BY id
    """,
    [SITES, code],
).fetchall()

features = [
    {
        "type": "Feature",
        "id": site,
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"name": name, "position_from": source},
    }
    for site, name, lon, lat, source in rows
]
file = Path(f"{code}.geojson")
file.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
print(f"{len(features)} sites in {file}, {file.stat().st_size // 1024} KB")
