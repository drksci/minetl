"""Typed filters over Arrow tables. pyarrow's stubs do not accept a scalar in `pc.equal`; the one place that says so."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
from __future__ import annotations

import io
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

_ADDED = {b"minetl.added": b"true"}


def added(name: str, kind: pa.DataType) -> pa.Field[Any]:
    """The field of a column that a reader adds to a publisher's own, marked so."""
    return pa.field(name, kind, metadata=_ADDED)


def is_added(field: pa.Field[Any]) -> bool:
    return bool(field.metadata) and _ADDED.items() <= field.metadata.items()


def with_added(table: pa.Table, *names: str) -> pa.Table:
    """The table with the columns of these names marked as added, where it has them."""
    return table.cast(
        pa.schema([added(f.name, f.type) if f.name in names else f for f in table.schema], table.schema.metadata)
    )


def without_marks(table: pa.Table) -> pa.Table:
    fields = [f.remove_metadata() if is_added(f) else f for f in table.schema]
    return table.cast(pa.schema(fields, table.schema.metadata))


def read_parquet(path: Path | pa.BufferReader) -> pa.Table:
    return pq.read_table(path)


def read_parquet_bytes(data: bytes, schema: pa.Schema | None = None) -> pa.Table:
    return pq.read_table(io.BytesIO(data), schema=schema)


def read_parquet_matching(data: bytes, columns: tuple[str, ...], values: list[str]) -> pa.Table:
    """The rows in which any of `columns` holds one of `values`, in file order. The match is made inside Arrow, so
    only those rows ever become Python objects: a lookup in a large catalogue costs a scan, not a parse of it."""
    if not values:
        return pq.read_schema(io.BytesIO(data)).empty_table()
    wanted = sorted(set(values))
    return pq.read_table(io.BytesIO(data), filters=[[(column, "in", wanted)] for column in columns])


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


# deterministic Parquet: a fixed codec and version and no clock
_PARQUET: Mapping[str, Any] = {
    "compression": "zstd",
    "compression_level": 9,
    "version": "2.6",
    "data_page_version": "2.0",
    "use_dictionary": True,
    "write_statistics": True,
    "store_schema": True,  # keeps the key-value metadata and the UTC timestamps; the blob is deterministic
}


def _sorted(metadata: dict[str, str]) -> dict[str, str]:
    return {k: metadata[k] for k in sorted(metadata)}


def parquet_bytes(table: pa.Table, metadata: dict[str, str], *, row_group_size: int = 50_000) -> bytes:
    """Deterministic Parquet: fixed codec, row-group size and version, no clock, schema metadata sorted."""
    sink = io.BytesIO()
    pq.write_table(table.replace_schema_metadata(_sorted(metadata)), sink, row_group_size=row_group_size, **_PARQUET)
    return sink.getvalue()


def write_parquet(
    path: Path,
    schema: pa.Schema,
    batches: Iterable[pa.RecordBatch],
    metadata: dict[str, str],
    *,
    row_group_size: int = 50_000,
) -> None:
    """The file that `parquet_bytes` gives of the rows of `batches`, written a row group at a time."""
    schema = schema.with_metadata(_sorted(metadata))
    with pq.ParquetWriter(path, schema, **_PARQUET) as writer:
        held: list[pa.RecordBatch] = []
        rows = 0

        def write(count: int) -> None:
            nonlocal held, rows
            table = pa.Table.from_batches(held, schema)
            writer.write_table(table.slice(0, count).combine_chunks(), row_group_size=row_group_size)
            held, rows = table.slice(count).to_batches(), rows - count

        for batch in batches:
            held.append(batch.replace_schema_metadata(schema.metadata))
            rows += batch.num_rows
            while rows >= row_group_size:
                write(row_group_size)
        if rows:
            write(rows)
