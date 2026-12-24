"""The stored tables of a source, found and opened by name: one parquet file a part."""

from __future__ import annotations

import io

import pyarrow.parquet as pq

from minetl.contracts import table_resource, tables_prefix
from minetl.store.files import Files


async def part_paths(files: Files, source: str, table: str) -> list[str]:
    """The files of a source's stored table, in part order; none when it is not stored."""
    found = await files.list(tables_prefix(source))
    return sorted(p for p in found if p.endswith(".parquet") and table_resource(p) == table)


async def open_parts(files: Files, source: str, table: str) -> list[pq.ParquetFile]:
    """The same files, open: only their footers are read. A column that came later is missing from an earlier part."""
    paths = await part_paths(files, source, table)
    return [pq.ParquetFile(files.local_path(p) or io.BytesIO(await files.read(p))) for p in paths]
