"""A frozen edition of the old pipeline as the input and the expectation of the new path.

The old store keeps decoded source tables (`source/<id>/*.parquet`), not page bodies, so the like-for-like input is
those tables: they are imported as table resources, with the retrieval time the old run recorded. The previous
edition's sites and aliases are seeded as facets, because the registry reads them. Nothing is written to the old store.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import COMMON_COLUMNS, resource_name, table_path
from minetl.core.arrow import parquet_bytes
from minetl.engine.app import (
    META_CONTENT,
    META_INPUT,
    META_KIND,
    META_OUTPUT_VERSION,
    META_PRODUCER,
    META_VERSION,
    ROW_GROUP,
)
from minetl.engine.stamp import stamp, unstamp
from minetl.jobs.harmonise import retrieval_time
from minetl.producers.site import SITE
from minetl.producers.spec import Output
from minetl.producers.statement import TABLE_KEY
from minetl.runner.compact import published_path
from minetl.runner.run import ALL, META_FETCHED
from minetl.store.files import Files

IMPORT = "import"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def import_tables(store: Files, old: Path, source: str) -> int:
    """The old store's tables of one source as table resources. Returns the number of tables."""
    paths = sorted((old / "source" / source).glob("*.parquet"))
    if not paths:
        return 0
    fetched = retrieval_time(old, source, paths).isoformat()
    for path in paths:
        table = pq.read_table(path)
        digest = _sha(path)
        kept = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items() if not k.startswith(b"ARROW")}
        meta = {
            **kept,
            TABLE_KEY.decode(): path.stem,
            META_FETCHED: fetched,
            META_PRODUCER: IMPORT,
            META_VERSION: "1",
            META_INPUT: digest,
            META_CONTENT: digest,
            META_OUTPUT_VERSION: "1",
            META_KIND: "table",
        }
        data = parquet_bytes(table, meta, row_group_size=ROW_GROUP)
        await store.write(table_path(source, resource_name(path.stem), 1, 0), data)
    return len(paths)


async def seed_previous(store: Files, sites: Path, aliases: Path) -> None:
    """The previous edition's sites and aliases as the `site` and `site_alias` facets the registry reads."""
    for name, path in (("site", sites), ("site_alias", aliases)):
        output = SITE.output(name)
        digest = _sha(path)
        table, content = stamp(
            pq.read_table(path).replace_schema_metadata(None),
            output,
            producer=IMPORT,
            producer_version=1,
            input_hash=digest,
            source=None,
            licence=None,
        )
        meta = {
            META_PRODUCER: IMPORT,
            META_VERSION: "1",
            META_INPUT: digest,
            META_CONTENT: content,
            META_OUTPUT_VERSION: str(output.version),
            META_KIND: "facet",
        }
        await store.write(published_path(output, ALL), parquet_bytes(table, meta, row_group_size=ROW_GROUP))


def differences(new: pa.Table, old: pa.Table, output: Output, *, key: Sequence[str]) -> list[str]:
    """How a new facet differs from the old table once the engine's columns are set aside and `id` is read under
    the old name of the facet's identity: nothing when they hold the same rows. Rows are matched by `key`, so row
    order is not compared. A `key` that repeats is itself a difference."""
    keep = tuple(c for c in COMMON_COLUMNS if c in old.schema.names)
    new = unstamp(new, output, keep=keep).replace_schema_metadata(None)
    old = old.replace_schema_metadata(None)
    out: list[str] = []
    if new.schema.names != old.schema.names:
        gone = [c for c in old.schema.names if c not in new.schema.names]
        added = [c for c in new.schema.names if c not in old.schema.names]
        return [f"columns differ: missing {gone}, extra {added}" if gone or added else "column order differs"]
    if new.num_rows != old.num_rows:
        out.append(f"row count {new.num_rows} != {old.num_rows}")
    for name, table in (("new", new), ("old", old)):
        repeats = table.num_rows - table.group_by(list(key)).aggregate([]).num_rows
        if repeats:
            out.append(f"{repeats} {name} rows repeat the key {list(key)}: rows are not matched one to one")
    order: list[tuple[str, Literal["ascending", "descending"]]] = [(k, "ascending") for k in key]
    new, old = new.cast(old.schema).sort_by(order), old.sort_by(order)
    if new.num_rows == old.num_rows:
        out += [f"column {c} differs" for c in old.schema.names if not new[c].equals(old[c])]
    return out
