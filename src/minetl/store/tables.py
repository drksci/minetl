"""The stored tables of a source: found and opened by name, one parquet file a part, and compared by what they say."""

from __future__ import annotations

import io

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import table_resource, tables_prefix
from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.metadata import META_CONTENT, META_CRS, META_KEY, META_KEY_FROM, META_TABLE, META_VERSION
from minetl.store.files import Files


async def part_paths(files: Files, source: str, table: str) -> list[str]:
    """The files of a source's stored table, in part order; none when it is not stored."""
    found = await files.list(tables_prefix(source))
    return sorted(p for p in found if p.endswith(".parquet") and table_resource(p) == table)


async def open_parts(files: Files, source: str, table: str) -> list[pq.ParquetFile]:
    """The same files, open: only their footers are read. A column that came later is missing from an earlier part."""
    paths = await part_paths(files, source, table)
    return [pq.ParquetFile(files.local_path(p) or io.BytesIO(await files.read(p))) for p in paths]


# What a table file says of its table. The rest of its metadata tells which fetch it came from, or, `geo`, says the CRS
# again in words that change with the version of PROJ.
_SAID = tuple(k.encode() for k in (META_CONTENT, META_CRS, META_KEY, META_KEY_FROM, META_TABLE, META_VERSION))


def is_same_table(a: pa.Schema, b: pa.Schema) -> bool:
    """Whether two files of a table say the same: columns, types, rows, CRS, key and the publisher's words."""

    def said(schema: pa.Schema) -> pa.Schema:
        return schema.with_metadata({k: v for k, v in (schema.metadata or {}).items() if k in _SAID})

    if META_CONTENT.encode() not in (a.metadata or {}):
        return False
    return said(a).equals(said(b), check_metadata=True)


def as_read(table: pa.Table) -> pa.Table:
    """A stored table as its connector read it: without the column of row hashes."""
    return table.drop_columns([SOURCE_ROW_HASH]) if SOURCE_ROW_HASH in table.column_names else table
