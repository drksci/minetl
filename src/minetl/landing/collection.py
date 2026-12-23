"""A collection: a source that is many files, too many to be one listing fetched whole.

It is listed from tables the store already holds, fetched file by file and recorded as a chain of delta snapshots, one a
batch (`land.land_collection`). The connector says what to list and how to decode; this adapter does the reading and the
requests.
"""

from __future__ import annotations

import asyncio
import io
import uuid
from collections.abc import AsyncIterator, Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol, cast, runtime_checkable

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.contracts import table_resource, tables_prefix
from minetl.contracts.metadata import META_SNAPSHOT
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.ports import FetchUnit, UnitRecord, Watermark
from minetl.landing.transport import note_step
from minetl.store.files import Files

_PIECE = 1 << 20


@runtime_checkable
class CollectionConnector(Protocol):
    from_source: str  # the source whose stored tables list the files
    inputs: Mapping[str, tuple[str, ...]]  # resource -> the columns the listing reads
    parse_version: str  # part of the decode's input hash: a change decodes the stored files again
    max_bytes: int
    near: str | None  # the facet whose points order the files and, with `within_km`, bound them
    has: str | None  # a column of that facet a row needs a value above zero in
    within_km: float | None

    def listing(self, tables: Mapping[str, list[pa.Table]]) -> list[FetchUnit]: ...

    def decode_files(self, files: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]: ...


class CollectionAdapter:
    params: Mapping[str, Any] = {}

    def __init__(self, source: str, connector: CollectionConnector, http: HttpClient, files: Files | None) -> None:
        self.source = source
        self.parse_version = connector.parse_version
        self.from_source = connector.from_source
        self.near = connector.near
        self.has = connector.has
        self.within_km = connector.within_km
        self._connector = connector
        self._http = http
        self._files = files
        self._folder: Path | None = None
        self.steps: set[str] = set()  # `Snapshot.answered_by` of the files fetched since it was last cleared

    def download_into(self, folder: Path) -> None:
        self._folder = folder

    async def tables(self, columns: Mapping[str, tuple[str, ...]]) -> dict[str, list[pa.Table]]:
        """The listing source's stored tables, by resource."""
        if self._files is None:
            raise ValueError(f"{self.source}: listing needs the store")
        out: dict[str, list[pa.Table]] = {name: [] for name in columns}
        for path in await self._files.list(tables_prefix(self.from_source)):
            if path.endswith(".parquet") and (name := table_resource(path)) in out:
                local = self._files.local_path(path)
                source: Any = local or io.BytesIO(await self._files.read(path))
                out[name].append(pq.read_table(source, columns=list(columns[name])))
        missing = sorted(name for name, found in out.items() if not found)
        if missing:
            raise ValueError(f"{self.from_source}: its tables {missing} are not decoded yet")
        return out

    async def listing(self) -> list[FetchUnit]:
        return self._connector.listing(await self.tables(self._connector.inputs))

    async def probe(self) -> Watermark:
        """What the listing was read from: the snapshot of the listing source's tables."""
        found: set[str] = set()
        for tables in (await self.tables(self._connector.inputs)).values():
            found.update((t.schema.metadata or {}).get(META_SNAPSHOT.encode(), b"").decode() for t in tables)
        return Watermark(",".join(sorted(found - {""})) or None)

    async def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        """One file as served, downloaded to disk first, so that a large one is never held in memory."""
        folder = cast("Path", self._folder)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / uuid.uuid4().hex
        try:
            reply = await asyncio.to_thread(
                self._http.get,
                unit.urls[0],
                alternates=unit.urls[1:],
                max_bytes=self._connector.max_bytes,
                to=target,
            )
            note_step(self.steps, reply)
            with target.open("rb") as file:
                while chunk := file.read(_PIECE):
                    yield chunk
        finally:
            target.unlink(missing_ok=True)

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        return self._connector.decode_files(bodies)


def collection_of(
    spec: ConnectorSpec, http: HttpClient, staging: ObjectStore, files: Files | None = None
) -> CollectionAdapter | None:
    """The adapter of a catalogue entry that is a collection; None for any other kind."""
    built: object = registry.build(spec, ConnectorContext(http=http, staging=staging))
    if not isinstance(built, CollectionConnector):
        return None
    return CollectionAdapter(spec.source_id, built, http, files)
