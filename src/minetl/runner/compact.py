"""Compaction: a stage's staging files become the published files of their partitions.

S1 has one step per partition and output, so a partition's published file is its staging file, byte for byte. Several
staging files of one partition are concatenated in the order of their keys. A partition whose content is already
published is not written again.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import facet_path, sha256_hex, table_path
from minetl.contracts.metadata import META_CONTENT, META_INPUT, META_PRODUCER, META_VERSION
from minetl.contracts.states import OutputKind
from minetl.core.arrow import parquet_bytes
from minetl.engine.app import ROW_GROUP, Step
from minetl.producers.spec import Output
from minetl.store.files import Files


@dataclass(frozen=True)
class Compacted:
    path: str
    row_count: int
    sha256: str
    is_written: bool


def published_path(output: Output, partition: str, part: int = 0) -> str:
    if output.kind == OutputKind.TABLE:
        return table_path(partition, output.name, part)
    return facet_path(output.name, partition, part)


def _merge(blobs: Sequence[bytes]) -> bytes:
    if len(blobs) == 1:
        return blobs[0]
    tables = [pq.read_table(io.BytesIO(b)) for b in blobs]
    meta = {k.decode(): v.decode() for k, v in (tables[0].schema.metadata or {}).items() if not k.startswith(b"ARROW")}
    return parquet_bytes(pa.concat_tables(tables), meta, row_group_size=ROW_GROUP)


def _same(published: bytes, data: bytes, kind: str) -> bool:
    """Whether what is published already says what `data` says. A table is the same when its content is: the first
    file to hold these rows, with its fetch time, stands. A facet must also come from the same producer, version
    and input, so a changed input that happens to give the same rows still updates the provenance it is found by."""
    if published == data:
        return True
    old = pq.read_schema(io.BytesIO(published)).metadata or {}
    new = pq.read_schema(io.BytesIO(data)).metadata or {}
    keys = (META_CONTENT,) if kind == OutputKind.TABLE else (META_CONTENT, META_PRODUCER, META_VERSION, META_INPUT)
    return all(old.get(k.encode()) is not None and old.get(k.encode()) == new.get(k.encode()) for k in keys)


async def compact(staging: Path, steps: Sequence[Step], store: Files) -> list[Compacted]:
    """Publish each partition's staging files; a partition that is already published is left as it is."""
    groups: dict[str, tuple[str, list[Path]]] = {}
    for step in steps:
        for output, file in step.staged_files(staging):
            groups.setdefault(published_path(output, step.partition, step.part), (output.kind, []))[1].append(file)
    out: list[Compacted] = []
    for path, (kind, files) in sorted(groups.items()):
        data = _merge([f.read_bytes() for f in sorted(files)])
        same = await store.exists(path) and _same(await store.read(path), data, kind)
        if not same:
            await store.write(path, data)
        out.append(Compacted(path, pq.read_metadata(io.BytesIO(data)).num_rows, sha256_hex(data), not same))
    return out
