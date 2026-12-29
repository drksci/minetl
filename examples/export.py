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

# %% Choose
# `commodity_codes` holds everything that any register names for a site.
# `primary_commodity_code` holds only the main one, which four of the seven states and
# territories hardly ever give: a map made from it would leave most of the country
# empty.
code = sys.argv[1] if len(sys.argv) > 1 else "U"
rows = duckdb.execute(
    """
    SELECT id, name, lon, lat, position__source_id, commodity_codes
    FROM read_parquet(?)
    WHERE list_contains(commodity_codes, ?) AND lon IS NOT NULL
    ORDER BY id
    """,
    [SITES, code],
).fetchall()

# %% Convert
# One point for each site, which says what is there and which register its position
# came from.
features = [
    {
        "type": "Feature",
        "id": site,
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "name": name,
            "commodities": ", ".join(codes),
            "position_from": source,
        },
    }
    for site, name, lon, lat, source, codes in rows
]

# %% Save
# GeoJSON is always in longitude and latitude, so a map opens it with nothing to set.
file = Path(f"{code}.geojson")
file.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
print(f"{len(features):,} sites in {file}, {file.stat().st_size // 1024} KB")
