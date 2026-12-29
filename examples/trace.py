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


# %% Setup
# Two public datasets are read: the publishers' own tables, and the unified ones made
# from them. Every question here has one row for an answer.
def one(query: str, *values: object) -> tuple:
    return duckdb.execute(query, values).fetchall()[0]


# %% Value
# `site` has companion columns for every value. `depth_m__statement_id` names the
# statement that the depth was taken from.
name, depth, source, statement = one(
    f"""SELECT name, depth_m, depth_m__source_id, depth_m__statement_id
        FROM '{FACETS}/site/all/*.parquet' WHERE id = ?""",
    "AMA-DOKIVZNV3V",
)
print(f"site       {name}: {depth:.0f} m deep")

# %% Statement
# It names the row and the column. Its `origin` is `derived`, because the publisher
# never gave the depth as a number: a rule read it out of a sentence.
row, column, origin, rule = one(
    f"""SELECT source_row, source_column, origin, rule
        FROM '{FACETS}/statement/{source}/*.parquet' WHERE id = ?""",
    statement,
)
print(f"statement  {origin} by {rule}, from {source}, row {row}")

# %% Row
# The publisher's own table has the publisher's own words, unchanged.
(words,) = one(
    f"""SELECT {column}
        FROM read_parquet('{SOURCE}/tables/{source}/data/*.parquet',
                          file_row_number = true)
        WHERE file_row_number = ?""",
    row,
)
print(f"row        {column} = {words!r}")

# %% Bytes
# The response is stored as it was served. Its SHA-256 is worked out again, and looked
# for in the record of the fetch.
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
