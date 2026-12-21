"""Typed filters over Arrow tables. pyarrow's stubs do not accept a scalar in `pc.equal`; the one place that says so."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
from __future__ import annotations

import io
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


def read_parquet(path: Path | pa.BufferReader) -> pa.Table:
    return pq.read_table(path)


def read_parquet_bytes(data: bytes, schema: pa.Schema | None = None) -> pa.Table:
    return pq.read_table(io.BytesIO(data), schema=schema)


def parquet_bytes(table: pa.Table) -> bytes:
    """A table as one Parquet file (zstd), for an object store."""
    sink = io.BytesIO()
    pq.write_table(table, sink, compression="zstd")
    return sink.getvalue()


def parquet_metadata(path: Path) -> dict[bytes, bytes]:
    """The key-value metadata of a Parquet file's Arrow schema."""
    return dict(pq.read_schema(path).metadata or {})


def sort_by(table: pa.Table, columns: tuple[str, ...]) -> pa.Table:
    """The rows ordered ascending by `columns`."""
    return table.sort_by([(c, "ascending") for c in columns])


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


def parquet_bytes(table: pa.Table, metadata: dict[str, str], *, row_group_size: int = 50_000) -> bytes:
    """Deterministic Parquet: fixed codec, row-group size and version, no clock, schema metadata sorted."""
    table = table.replace_schema_metadata({k: metadata[k] for k in sorted(metadata)})
    sink = io.BytesIO()
    pq.write_table(
        table,
        sink,
        compression="zstd",
        compression_level=9,
        row_group_size=row_group_size,
        version="2.6",
        data_page_version="2.0",
        use_dictionary=True,
        write_statistics=True,
        store_schema=True,  # keeps the key-value metadata and the UTC timestamps; the blob is deterministic
    )
    return sink.getvalue()
