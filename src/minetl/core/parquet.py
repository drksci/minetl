"""Deterministic Parquet: fixed codec, row-group size and version, no clock, sorted schema metadata."""

from __future__ import annotations

import io

import pyarrow as pa
import pyarrow.parquet as pq


def parquet_bytes(table: pa.Table, metadata: dict[str, str]) -> bytes:
    table = table.replace_schema_metadata({k: metadata[k] for k in sorted(metadata)})
    sink = io.BytesIO()
    pq.write_table(  # pyright: ignore[reportUnknownMemberType]
        table,
        sink,
        compression="zstd",
        compression_level=9,
        row_group_size=50_000,
        version="2.6",
        data_page_version="2.0",
        use_dictionary=True,
        write_statistics=True,
        store_schema=True,  # keeps the key-value metadata and the UTC timestamps; the blob is deterministic
    )
    return sink.getvalue()
