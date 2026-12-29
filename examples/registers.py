# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""What each register fills in: the share of its sites that have a value."""

import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"

# %% Ask
# A site joined from several registers counts for each of them, so `unnest` gives it
# one row a register. The average of a yes-or-no is a share.
rows = duckdb.execute(
    """
    WITH joined AS (SELECT unnest(sources) AS register, * FROM read_parquet(?))
    SELECT register, count(*) AS sites,
           avg((name IS NOT NULL)::int),
           avg((status IS NOT NULL)::int),
           avg((len(commodity_codes) > 0)::int),
           avg((depth_m IS NOT NULL)::int)
    FROM joined GROUP BY register ORDER BY sites DESC
    """,
    [SITES],
).fetchall()

# %% Print
# One line for each register.
print(f"{'register':20}{'sites':>8}{'name':>8}{'status':>8}{'metals':>8}{'depth':>8}")
for register, sites, *shares in rows:
    print(
        f"{register:20}{sites:8,}" + "".join(f"{share or 0:8.0%}" for share in shares)
    )
