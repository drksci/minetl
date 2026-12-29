# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""The sites nearest to a point."""

import sys

import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
lon, lat = map(float, sys.argv[1:3]) if len(sys.argv) > 2 else (140.0118, -20.7454)

near = duckdb.execute(
    """
    SELECT name, primary_commodity_code, len(sources),
           111.2 * sqrt((lat - $lat) ** 2
                        + ((lon - $lon) * cos(radians($lat))) ** 2) AS km
    FROM read_parquet($sites)
    WHERE lon BETWEEN $lon - 0.25 AND $lon + 0.25   -- the box cuts the rows,
      AND lat BETWEEN $lat - 0.25 AND $lat + 0.25   -- the distance sorts them
    ORDER BY km, name
    LIMIT 8
    """,
    {"sites": SITES, "lon": lon, "lat": lat},
).fetchall()

print(f"{'km':>4}  {'site':36} {'mined':6} sources")
for name, commodity, sources, km in near:
    print(f"{km:4.1f}  {(name or '(no name)')[:36]:36} {commodity or '-':6} {sources}")
