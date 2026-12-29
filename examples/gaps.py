# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""How complete is each property, and who gave it: a publisher, or a rule?"""

import duckdb

SITES = "hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet"
PROPERTIES = [
    "name",
    "site_kind",
    "status",
    "primary_commodity_code",
    "depth_m",
    "length_m",
]

# %% Ask
# Every property has a column for its origin. `source` means that a publisher stated
# the value; anything else was worked out by minetl.
counts = ", ".join(
    f"count(*) FILTER ({name}__origin = 'source') / count(*), "
    f"count(*) FILTER ({name}__origin <> 'source') / count(*)"
    for name in PROPERTIES
)
shares = duckdb.execute(f"SELECT {counts} FROM read_parquet(?)", [SITES]).fetchall()[0]

# %% Print
# Two shares and a bar for each property: full where a publisher said it, shaded where
# a rule worked it out.
print(f"{'':24}{'publisher':>10}{'worked out':>12}")
for name, said, derived in zip(PROPERTIES, shares[::2], shares[1::2], strict=True):
    bar = "█" * round(30 * said) + "▒" * round(30 * derived)
    print(f"{name:24}{said:>10.1%}{derived:>12.1%}  {bar:·<30}")
