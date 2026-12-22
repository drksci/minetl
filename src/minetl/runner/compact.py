"""Compaction: a stage's staging files become the published files of their partitions.

S1 has one step per partition and output, so a partition's published file is its staging file, byte for byte. Several
staging files of one partition are concatenated in the order of their keys. A partition whose content is already
published is not written again. History files (withdrawn and superseded rows) arrive with S2.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import facet_path, sha256_hex, table_path
from minetl.core.arrow import parquet_bytes
from minetl.engine.app import META_CONTENT, ROW_GROUP, Step
from minetl.producers.spec import Output
from minetl.store.files import Files


@dataclass(frozen=True)
class Compacted:
    path: str
    row_count: int
    sha256: str
    is_written: bool


def published_path(output: Output, partition: str) -> str:
    if output.kind == "table":
        return table_path(partition, output.name, output.version, 0)
    return facet_path(output.name, output.version, partition, 0)


def _merge(blobs: Sequence[bytes]) -> bytes:
    if len(blobs) == 1:
        return blobs[0]
    tables = [pq.read_table(io.BytesIO(b)) for b in blobs]
    meta = {k.decode(): v.decode() for k, v in (tables[0].schema.metadata or {}).items() if not k.startswith(b"ARROW")}
    return parquet_bytes(pa.concat_tables(tables), meta, row_group_size=ROW_GROUP)


def _content(data: bytes) -> str | None:
    meta = pq.read_schema(io.BytesIO(data)).metadata or {}
    value = meta.get(META_CONTENT.encode())
    return value.decode() if value else None


async def compact(staging: Path, steps: Sequence[Step], store: Files) -> list[Compacted]:
    """Publish each partition's staging files. A partition whose content is already published is left as it is:
    the same rows are not written again, so the first file to hold them, with its fetch time, stands."""
    groups: dict[str, list[Path]] = {}
    for step in steps:
        for output in step.writes:
            groups.setdefault(published_path(output, step.partition), []).append(staging / step.staged(output))
    out: list[Compacted] = []
    for path, files in sorted(groups.items()):
        data = _merge([f.read_bytes() for f in sorted(files)])
        same = False
        if await store.exists(path):
            published = await store.read(path)
            same = published == data or (len(files) == 1 and _content(published) == _content(data))
        if not same:
            await store.write(path, data)
        out.append(Compacted(path, pq.read_metadata(io.BytesIO(data)).num_rows, sha256_hex(data), not same))
    return out
