# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""Whom to credit for the sites in a box, and under which licence."""

import sys

import duckdb

FACETS = "hf://datasets/drksci/minetl-facets/facets"

# %% Choose
# The box is west, south, east and north, in degrees. Without one, it is the country
# around Mary Kathleen.
box = [float(n) for n in sys.argv[1:5]] or [139.5, -21.0, 140.5, -20.5]

# %% Credit
# `sources` lists every register that a site was joined from, so `unnest` gives one
# row for each. The catalogue of sources has the publisher, the licence, and the
# credit line where the publisher asks for a particular one.
rows = duckdb.execute(
    f"""
    WITH used AS (
        SELECT unnest(sources) AS id
        FROM '{FACETS}/site/all/*.parquet'
        WHERE lon BETWEEN $1 AND $3 AND lat BETWEEN $2 AND $4
    )
    SELECT c.publisher, c.title, c.licence, c.attribution, count(*) AS sites
    FROM used JOIN '{FACETS}/catalog_source/all/*.parquet' AS c USING (id)
    GROUP BY ALL
    ORDER BY sites DESC, c.title
    """,
    box,
).fetchall()

# %% Print
# One entry for each register, ready for a caption, a README or a list of references.
for publisher, title, licence, attribution, sites in rows:
    print(f"{title} ({sites:,} sites)\n  {attribution or publisher}\n  {licence}\n")
