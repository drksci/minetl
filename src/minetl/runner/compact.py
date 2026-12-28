"""Compaction: a stage's staging files become the published files of their partitions.

S1 has one step per partition and output, so a partition's published file is its staging file, byte for byte. Several
staging files of one partition are concatenated in the order of their keys. A partition whose content is already
published is not written again, but for a table whose rows are the same under a new input: its footer is rewritten
to say so, or the next run would decode it again. A table a source's whole listing no longer gives is removed.
"""

from __future__ import annotations

import io
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import facet_path, sha256_hex, table_path, tables_prefix
from minetl.contracts.metadata import (
    META_CONTENT,
    META_FETCHED,
    META_INPUT,
    META_PRODUCER,
    META_SNAPSHOT,
    META_VERSION,
)
from minetl.contracts.states import OutputKind
from minetl.core.arrow import is_spoiled, parquet_bytes
from minetl.engine.app import ROW_GROUP, Step
from minetl.producers.decode import DECODE
from minetl.producers.spec import Output
from minetl.store.files import Files
from minetl.store.tables import is_same_table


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
    """Whether what is published already says what `data` says. A table is the same when its rows and all it says of
    itself are: the first file to hold them, with its fetch time, stands. A facet must also come from the same
    producer, version and input, so a changed input that happens to give the same rows still updates the
    provenance it is found by."""
    if published == data:
        return True
    now = pq.read_schema(io.BytesIO(data))
    try:
        before = pq.read_schema(io.BytesIO(published))
    except Exception as exc:
        if not is_spoiled(exc):
            raise
        return False  # it says nothing any more: `data` takes its place
    if kind == OutputKind.TABLE:
        return is_same_table(before, now)
    old, new = before.metadata or {}, now.metadata or {}
    keys = (META_CONTENT, META_PRODUCER, META_VERSION, META_INPUT)
    return all(old.get(k.encode()) is not None and old.get(k.encode()) == new.get(k.encode()) for k in keys)


def _restamped(published: bytes, data: bytes) -> bytes | None:
    """`data` for a table that holds the same rows under a new input, with the fetch of the first file to hold them;
    None when the published footer already names this input."""
    old, new = (pq.read_schema(io.BytesIO(b)).metadata or {} for b in (published, data))
    if old.get(META_INPUT.encode()) == new.get(META_INPUT.encode()):
        return None
    kept = {k: old[k] for k in (META_FETCHED.encode(), META_SNAPSHOT.encode()) if k in old}
    table = pq.read_table(io.BytesIO(data))
    meta = {k.decode(): v.decode() for k, v in {**new, **kept}.items() if not k.startswith(b"ARROW")}
    return parquet_bytes(table, meta, row_group_size=ROW_GROUP)


async def compact(staging: Path, steps: Sequence[Step], store: Files, whole: Collection[str] = ()) -> list[Compacted]:
    """Publish each partition's staging files. `whole` are the sources whose decode reads their whole listing."""
    groups: dict[str, tuple[str, list[Path]]] = {}
    for step in steps:
        for output, file in step.staged_files(staging):
            groups.setdefault(published_path(output, step.partition, step.part), (output.kind, []))[1].append(file)
    for source in {s.partition for s in steps if s.producer.id == DECODE.id and s.partition in whole}:
        for path in await store.list(tables_prefix(source)):
            if path not in groups:  # before the writes: a run stopped between the two decodes again
                await store.delete(path)
    out: list[Compacted] = []
    for path, (kind, files) in sorted(groups.items()):
        data = _merge([f.read_bytes() for f in sorted(files)])
        published = await store.read(path) if await store.exists(path) else None
        same = published is not None and _same(published, data, kind)
        if not same:
            await store.write(path, data)
        elif kind == OutputKind.TABLE and (restamped := _restamped(published or data, data)):
            await store.write(path, restamped)
        out.append(Compacted(path, pq.read_metadata(io.BytesIO(data)).num_rows, sha256_hex(data), not same))
    return out
