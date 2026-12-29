# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""Sites whose official records name different main commodities, and who said which."""

import duckdb

FACETS = "hf://datasets/drksci/minetl-facets/facets"

rows = duckdb.sql(f"""
    SELECT s.name, c.values, c.sources
    FROM '{FACETS}/site_conflict/*/*.parquet' AS c
    JOIN '{FACETS}/site/all/*.parquet' AS s ON s.id = c.site_id
    WHERE c.attribute = 'primary_commodity_code' AND c.cross_source
    ORDER BY s.name
""").fetchall()

for name, values, sources in rows:
    print(f"{name:28} {' or '.join(values):14} {', '.join(sources)}")
