# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb"]
# ///
"""Follow one published number back to the bytes that a government server sent."""

import hashlib
import json

import duckdb

SOURCE = "hf://datasets/drksci/minetl-source"
FACETS = "hf://datasets/drksci/minetl-facets/facets"


def one(query: str, *values: object) -> tuple:
    return duckdb.execute(query, values).fetchall()[0]


# 1. the value that is shown, and the statement it was taken from
name, depth, source, statement = one(
    f"""SELECT name, depth_m, depth_m__source_id, depth_m__statement_id
        FROM '{FACETS}/site/all/*.parquet' WHERE id = ?""",
    "AMA-DOKIVZNV3V",
)
print(f"site       {name}: {depth:.0f} m deep")

# 2. the statement: which row and column said so, and how the number was read
row, column, origin, rule = one(
    f"""SELECT source_row, source_column, origin, rule
        FROM '{FACETS}/statement/{source}/*.parquet' WHERE id = ?""",
    statement,
)
print(f"statement  {origin} by {rule}, from {source}, row {row}")

# 3. the publisher's own row
(words,) = one(
    f"""SELECT {column}
        FROM read_parquet('{SOURCE}/tables/{source}/data/*.parquet',
                          file_row_number = true)
        WHERE file_row_number = ?""",
    row,
)
print(f"row        {column} = {words!r}")

# 4. the response it came in, hashed again and compared with the record of the fetch
sha256, body = one(
    f"""SELECT sha256, body FROM '{SOURCE}/raw/{source}/*.parquet'
        WHERE contains(decode(body), ?)""",
    words,
)
(text,) = one(f"SELECT content FROM read_text('{SOURCE}/snapshots/{source}/*.json')")
snapshot = json.loads(text)
recorded = {unit["sha256"] for unit in snapshot["units"]}
print(f"bytes      {len(body):,} bytes, fetched {snapshot['fetched_at'][:10]}")
same = hashlib.sha256(body).hexdigest() in recorded
print(f"sha256     {sha256[:16]}…  {'unchanged' if same else 'DIFFERENT'}")
