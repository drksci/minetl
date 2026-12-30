"""An area in slices, so that one step of the choice holds a bounded number of things (change `choose-in-slices`).

A slice is some of the area's things with all of their members: give its members to `choose.cells` and
`kinds.kind_table`, with `targets` whole, and they give its rows. `together` makes the area's rows of them.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import duckdb
import pyarrow as pa

from minetl.unify.choose import ID_SCHEMA, Rows, view

SLICE_THINGS = 45_000  # the things chosen at once: 128,334 took 2.46 GB and 725 s of 900
_BATCH = 100_000


def parts(sizes: str, order: str, things: int, size_bytes: int | None = None) -> str:
    """The query that cuts things into parts, numbered from 0 in the order `order`, each of at most `things` things and,
    where `size_bytes` is given, about that many bytes. A thing is in one part. `sizes` is a relation of one row a
    thing: `thing_id` and `size`, its bytes, which may be null. Without `size_bytes` the parts are the things over
    `things`, rounded up."""
    by_size = "" if size_bytes is None else f"CAST(before // {size_bytes} AS BIGINT), "
    return f"""
    SELECT thing_id, dense_rank() OVER (ORDER BY {by_size}place // {things}) - 1 AS part
    FROM (
        SELECT thing_id, row_number() OVER w - 1 AS place, sum(coalesce(size, 0)) OVER w - coalesce(size, 0) AS before
        FROM {sizes}
        WINDOW w AS (ORDER BY {order} ROWS UNBOUNDED PRECEDING)
    )
"""


def _things(con: duckdb.DuckDBPyConnection, members: Rows) -> str:
    view(con, "slices_members", members, ID_SCHEMA)
    return "(SELECT DISTINCT thing_id, 0 AS size FROM slices_members)"


def slice_count(con: duckdb.DuckDBPyConnection, members: Rows, *, things: int = SLICE_THINGS) -> int:
    """The slices of the area of `members`: its things over `things`, rounded up, so none for an area with none."""
    con = con.cursor()
    cut = parts(_things(con, members), "thing_id", things)
    [(count,)] = con.execute(f"SELECT coalesce(max(part) + 1, 0) FROM ({cut})").fetchall()
    return count


def slice_members(
    con: duckdb.DuckDBPyConnection, members: Rows, number: int, *, things: int = SLICE_THINGS
) -> pa.Table:
    """`id` and `thing_id` of the members of slice `number` (from 0), of `slice_count` with the same `things`.

    The things are cut in the order of their ids' hashes, so a slice is a mix of the sources and no one source's large
    things fill it. The hash is DuckDB's: the slices of one area are to be read by one version of it."""
    con = con.cursor()
    cut = parts(_things(con, members), "hash(thing_id), thing_id", things)
    return (
        con.sql(f"""
            SELECT id, thing_id FROM slices_members
            SEMI JOIN (SELECT thing_id FROM ({cut}) WHERE part = {int(number)}) USING (thing_id)
        """)
        .to_arrow_table()
        .cast(ID_SCHEMA)
    )


def together(
    con: duckdb.DuckDBPyConnection, slices: Sequence[Path], schema: pa.Schema, order: str
) -> pa.RecordBatchReader:
    """The rows of one of the area's files from the Parquet files of its slices, in `order`: `choose.CELL_ORDER` for
    `cell`, `kinds.KIND_ORDER` for a kind's table. DuckDB sorts within its memory limit and spills the rest.

    Read an area of one slice through here too: a written file's bytes can follow how its rows were batched, and here
    that depends on the rows alone."""
    con = con.cursor()
    view(con, "slices_rows", slices, schema)
    reader = con.sql(f"SELECT * FROM slices_rows ORDER BY {order}").to_arrow_reader(_BATCH)
    return pa.RecordBatchReader.from_batches(schema, (batch.cast(schema) for batch in reader))
