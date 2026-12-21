"""Typed filters over Arrow tables. pyarrow's stubs do not accept a scalar in `pc.equal`; the one place that says so."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


def read_parquet(path: Path | pa.BufferReader) -> pa.Table:
    return pq.read_table(path)


def parquet_metadata(path: Path) -> dict[bytes, bytes]:
    """The key-value metadata of a Parquet file's Arrow schema."""
    return dict(pq.read_schema(path).metadata or {})


def where_equal(table: pa.Table, column: str, value: str) -> pa.Table:
    """The rows of `table` whose `column` equals `value`."""
    mask = pc.equal(table[column], pa.scalar(value))  # pyright: ignore[reportCallIssue, reportArgumentType]
    return table.filter(mask)  # pyright: ignore[reportArgumentType]


def where_in(table: pa.Table, column: str, values: list[str]) -> pa.Table:
    mask = pc.is_in(table[column], pa.array(values, pa.string()))
    return table.filter(mask)  # pyright: ignore[reportArgumentType]


def strings(table: pa.Table, column: str) -> list[str]:
    """The non-null values of a string column, in order."""
    return [v for v in table[column].to_pylist() if v is not None]


def strings_or_none(table: pa.Table, column: str) -> list[str | None]:
    """A string column as it is, nulls kept (rows stay aligned with another column)."""
    return list(table[column].to_pylist())


def distinct_strings(table: pa.Table, column: str) -> frozenset[str]:
    return frozenset(strings(table, column))
