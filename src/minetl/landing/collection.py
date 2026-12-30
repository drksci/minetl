"""A collection: a source that is many files, too many to be one listing fetched whole.

It is listed from tables the store already holds, fetched file by file and recorded as a chain of delta snapshots, one a
batch (`land.land_collection`). The kind (`connectors.kind.Collection`) says what to list, fetch and decode; this
adapter reads the store for it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import islice
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.drive import Body, Getter, Unit
from minetl.connectors.kind import LISTED, Collection
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, geometry_column, period_of, require_shapes_in
from minetl.contracts import unit_id
from minetl.contracts.metadata import META_SNAPSHOT
from minetl.contracts.records import About
from minetl.core.http import HttpClient, Validators
from minetl.core.objects import ObjectStore
from minetl.landing.ports import NOTHING_BEFORE, Before, Drive, FetchUnit, Kept, Patience, UnitRecord, Watermark
from minetl.landing.transport import Recording, to_its_end
from minetl.services.http import with_query
from minetl.store.files import Files
from minetl.store.tables import open_parts

_PIECE = 1 << 20


class CollectionAdapter:
    """A collection as an `Adapter`: each file a unit, fetched to disk so that a large one is never held in memory."""

    params: Mapping[str, Any] = {}
    request = ""  # what is held is told file by file, by its marker
    state: Mapping[str, Any] = {}
    left_out: Mapping[str, tuple[str, ...]] = {}

    def __init__(
        self,
        source: str,
        kind: Collection,
        known: dict[str, Any],
        http: HttpClient,
        files: Files | None,
        *,
        limit: int | None = None,
        max_scratch_bytes: int | None = None,
        deadline: datetime | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`known` is what the kind was built over: its listing source's tables are put there. `limit` lists only the
        first files. No file is asked for after `deadline`, though the first always is."""
        self.source = source
        self.options = kind.options
        self.parse_version = kind.parse_version
        self._kind, self._known, self._files, self._limit = kind, known, files, limit
        self._recording = Recording(http, max_scratch_bytes, deadline=deadline, now=now)
        self._get = Getter(self._recording)
        self._units: dict[str, Unit] = {}

    @property
    def steps(self) -> set[str]:
        """`Snapshot.answered_by` of the files fetched since it was last cleared."""
        return self._recording.steps

    @property
    def answered_by(self) -> tuple[str, ...]:
        return tuple(sorted(self.steps))

    def recall(self, state: Mapping[str, Any]) -> None:
        """Nothing is kept between runs but the files themselves."""

    def download_into(self, folder: Path, max_bytes: int) -> None:
        self._get.folder = folder
        self._recording.max_file_bytes = max_bytes

    async def tables(self, columns: Mapping[str, tuple[str, ...]]) -> dict[str, list[pa.Table]]:
        """The listing source's stored tables, by resource, with those of `columns` that each one has."""
        if self._files is None:
            raise ValueError(f"{self.source}: listing needs the store")
        out: dict[str, list[pa.Table]] = {}
        for name, wanted in columns.items():
            parts = await open_parts(self._files, self.options.from_source, name)
            out[name] = [p.read([c for c in wanted if c in p.schema_arrow.names]) for p in parts]
        missing = sorted(name for name, found in out.items() if not found)
        if missing:
            raise ValueError(f"{self.options.from_source}: its tables {missing} are not decoded yet")
        return out

    async def probe(self) -> Watermark:
        """What the listing was read from: the snapshot of the listing source's tables."""
        found: set[str] = set()
        for tables in (await self.tables(self._kind.inputs)).values():
            found.update((t.schema.metadata or {}).get(META_SNAPSHOT.encode(), b"").decode() for t in tables)
        return Watermark(",".join(sorted(found - {""})) or None)

    async def units(self, drive: Drive, before: Before = NOTHING_BEFORE) -> AsyncGenerator[FetchUnit, None]:
        """The files listed, none fetched, so there is nothing for a driver to do."""
        self._known[LISTED] = await self.tables(self._kind.inputs)
        for unit in islice(self._kind.units(self._get), self._limit):
            ident = unit_id(self.source, unit.table, "id", unit.key)
            self._units[ident] = unit
            yield FetchUnit(
                unit_id=ident,
                resource=unit.table,
                table=unit.table,
                media_type=unit.media_type,
                urls=(unit.ask.url, *unit.ask.alternates),
                marker=unit.version,
                size_bytes=unit.size_bytes,
                record=unit.at,
            )

    async def offered(self) -> Iterator[tuple[str, tuple[str, ...], str | None]]:
        """Each file listed as (unit id, the addresses it is asked at, its marker), one at a time and none of them kept:
        a listing has a million. None when the listing source's tables are not decoded. Nothing is asked of anyone."""
        columns = self._kind.inputs
        parts = [await open_parts(self._files, self.options.from_source, n) for n in columns] if self._files else []
        if not parts or not all(parts):
            return iter(())
        self._known[LISTED] = await self.tables(columns)
        return (
            (
                unit_id(self.source, unit.table, "id", unit.key),
                (with_query(unit.ask.url, unit.ask.params), *unit.ask.alternates),
                unit.version,
            )
            for unit in islice(self._kind.units(self._get), self._limit)
        )

    async def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        """One file as served."""
        if self._get.folder:
            self._get.folder.mkdir(parents=True, exist_ok=True)
        (body,) = (await asyncio.to_thread(self._kind.fetch, self._units[unit.unit_id], self._get)).bodies
        if isinstance(body, bytes):
            yield body
            return
        try:
            with body.open("rb") as file:
                while chunk := file.read(_PIECE):
                    yield chunk
        finally:
            body.unlink(missing_ok=True)

    @property
    def period(self) -> timedelta:
        """How long a file whose listing gives no marker is held before it is asked for again."""
        return period_of(self._kind.spec.cadence)

    @property
    def is_over(self) -> bool:
        """Whether the time to ask for files is up."""
        return self._recording.is_over

    def close(self) -> None:
        """Ask for nothing more."""
        self._recording.close()

    async def batch(
        self,
        drive: Drive,
        todo: Sequence[FetchUnit],
        batch_bytes: int,
        patience: Patience,
        fetched_at: Mapping[str, str],
        held: Mapping[str, UnitRecord],
    ) -> list[tuple[FetchUnit, Kept | Exception]]:
        """The next files of `todo`, about `batch_bytes` of them, and what became of each one that was asked for.

        `fetched_at` is when each stored file was last fetched. One without a marker has that time as its version, so
        that the driver takes it for another fetch than the last, and goes on with it after a kill. `held` are the
        stored files with a validator, which is sent: a 304 stands for the stored body."""
        if drive.files is None:
            raise ValueError(f"{self.source}: this driver fetches no collection")
        units = [self._units[u.unit_id] for u in todo]
        units = [
            replace(unit, version=f"@{fetched_at[u.unit_id]}")
            if unit.version is None and u.unit_id in fetched_at
            else unit
            for u, unit in zip(todo, units, strict=True)
        ]
        units = [
            replace(
                unit, ask=replace(unit.ask, validators=Validators(etag=old.etag)), stored=(old.sha256, old.byte_count)
            )
            if (old := held.get(u.unit_id))
            else unit
            for u, unit in zip(todo, units, strict=True)
        ]
        listed = {id(unit): u for u, unit in zip(todo, units, strict=True)}
        done = await to_its_end(self.close, drive.files, self._kind, self._get, units, batch_bytes, patience)
        self.steps.update(step for _, what in done if isinstance(what, Kept) for step in what.steps)
        return [(listed[id(unit)], what) for unit, what in done]

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        return self._kind.parse(
            Body(unit.resource, body, key=unit.unit_id.partition("/id:")[2], sha256=unit.sha256)
            for unit, body in sorted(bodies, key=lambda f: f[0].unit_id)
        )

    def about(self, tables: Mapping[str, pa.Table], bodies: object = None) -> Mapping[str, About]:
        """What the kind says of each table of one part. A file that changed is in two parts, so none names a key."""
        out: dict[str, About] = {}
        for name, table in tables.items():
            geometry = geometry_column(table.schema)
            crs = self._kind.crs(name, ()) if geometry else None
            if geometry and crs:
                require_shapes_in(table[geometry], crs, f"the table {name}")
            out[name] = About(geometry=geometry, crs=crs, may_have_key=False)
        return out


def collection_of(
    spec: ConnectorSpec,
    http: HttpClient,
    staging: ObjectStore,
    files: Files | None = None,
    *,
    limit: int | None = None,
    deadline: datetime | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> CollectionAdapter | None:
    """The adapter of a catalogue entry that is a collection; None for any other kind."""
    if not registry.is_collection(spec.kind):
        return None
    known: dict[str, Any] = {}
    built = registry.build(spec, ConnectorContext(http=http, staging=staging, known=known))
    return CollectionAdapter(
        spec.source_id,
        cast("Collection", built),
        known,
        http,
        files,
        limit=limit,
        max_scratch_bytes=spec.limits.max_scratch_bytes,
        deadline=deadline,
        now=now,
    )
