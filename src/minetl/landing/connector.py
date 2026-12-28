"""A connector kind that gives tables, as an `Adapter`.

The kind is sync, so `units` runs the driver it is given in worker threads, a page at a time: the next is asked for when
the last has been taken. A unit is one page as served; its id is the page's place in the connector's stable order within
its table and part (`<part>-<n>`), which is all a connector says about a page.

What is kept of a source (`storage_of`) is applied here and no kind sees it. By reference, a kind whose units are not
themselves the publisher's listing is listed and not fetched: one stored unit of ours, the table `listing`, with the
address, size and version of each item, asking for an item's first byte only when its listing states neither.

A connector may need more than its pages to parse them (ArcGIS reads the layer's metadata for the column types).
It names those requests (`Kind.aux`), and each answer is kept as a unit of part `aux`, named by its request.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.drive import AUX, Body, Getter, Want, aux_bodies, combined, cut, sample_cap
from minetl.connectors.kind import Kind
from minetl.connectors.ports import (
    GEOJSON,
    JSON,
    ConnectorContext,
    ConnectorSpec,
    Limits,
    Probe,
    geometry_column,
    require_shapes_in,
)
from minetl.contracts import Storage, UnitStatus, jcs, resource_name, sha256_hex, unit_id
from minetl.contracts.records import About
from minetl.contracts.rows import row_faults
from minetl.core.errors import ChangedShapeError, UpstreamError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.ports import NOTHING_BEFORE, Before, Drive, FetchUnit, Kept, UnitRecord, Watermark, chunks_of
from minetl.landing.transport import Recording, Replay, request_key, to_its_end
from minetl.services.http import with_query

EXTENSIONS = {
    JSON: "json",
    GEOJSON: "geojson",
    "text/csv": "csv",
    "application/xml": "xml",
    "text/xml": "xml",
    "application/zip": "zip",
    "application/vnd.apache.parquet": "parquet",
    "application/x-protobuf": "pbf",
    "image/tiff": "tif",
    "application/octet-stream": "bin",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
LISTING = "listing"  # the one table of a source kept by reference, and the resource of its one unit
LISTING_SCHEMA = pa.schema(
    [("table", pa.string()), ("url", pa.string()), ("media_type", pa.string()), ("size_bytes", pa.int64()),
     ("version", pa.string())]
)  # fmt: skip


ROWS_REFUSED = "rows refused"
FAULTS_SAID = 3  # of a refused table, in the message of its run; `errata --file` gives them all


class RowsRefusedError(ChangedShapeError):
    """A body with a row that is not what the entry's `row_schema` says. The message is our own words."""

    def __init__(self, faults: list[str]) -> None:
        more = f"; and {len(faults) - FAULTS_SAID} more" if len(faults) > FAULTS_SAID else ""
        super().__init__(f"{ROWS_REFUSED}: {'; '.join(faults[:FAULTS_SAID])}{more}")


def storage_of(kind: str, declared: str | None) -> Storage | None:
    """What is kept of a source: what its entry says, else its kind's first mode. None for a kind that is not built."""
    modes = registry.traits(kind).storage
    mode = declared or (modes[0] if modes else None)
    return None if mode is None else Storage(mode)


def ext_of(media_type: str) -> str:
    return EXTENSIONS.get(media_type.split(";")[0].strip().lower(), "bin")


def record_of(unit: FetchUnit, sha256: str, byte_count: int, status: UnitStatus, etag: str | None = None) -> UnitRecord:
    """How a snapshot records a unit whose body this is."""
    return UnitRecord(
        unit_id=unit.unit_id,
        sha256=sha256,
        byte_count=byte_count,
        status=status.value,
        resource=unit.resource,
        table=unit.table,
        media_type=unit.media_type,
        ext=ext_of(unit.media_type),
        part=unit.part,
        index=unit.index,
        marker=unit.marker,
        etag=etag,
    )


class ConnectorAdapter:
    """`build` makes the `Kind` over a given HTTP client: the live one to list and fetch, a replay to parse. What lasts
    between calls is held here, never on the kind: the client with its held answers, a sample's cap
    and the download folder."""

    def __init__(
        self,
        source: str,
        build: Callable[[HttpClient], object],
        http: HttpClient,
        params: Mapping[str, Any] | None = None,
        limits: Limits | None = None,
        request: Callable[[], str] | None = None,
        known: dict[str, Any] | None = None,
        *,
        limit: int | None = None,
        to_end: bool = False,
        by_reference: bool = False,
        row_schema: str | None = None,
        deadline: datetime | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`request` hashes what is asked (without it the source is always fetched); `known` is the mapping `build`
        hands the kind as its remembered state, for a kind whose state is kept between runs. `limit` reads a sample,
        `to_end` one page past it (`drive.sample_cap`). `by_reference` lists and fetches no item. A table
        with a row that is not the record `row_schema` names is not read."""
        self._request, self._known = request, known
        self.source = source
        self.params: Mapping[str, Any] = dict(params or {})
        self._build = build
        self._limits = limits or Limits()
        self._recording = Recording(http, self._limits.max_scratch_bytes, deadline=deadline, now=now)
        self._live: tuple[Kind, Getter] | None = None
        self._limit, self._to_end = limit, to_end
        self._by_reference, self._row_schema = by_reference, row_schema
        self._listed: list[dict[str, Any]] | None = None  # by reference: asked once, for the marker and the unit
        self._left_out: Mapping[str, tuple[str, ...]] = {}
        self._marks: Mapping[str, Probe] = {}  # what `probe` found, by table
        self._folder: Path | None = None
        self._own: tempfile.TemporaryDirectory[str] | None = None  # for a caller that names no folder

    @property
    def left_out(self) -> Mapping[str, tuple[str, ...]]:
        return dict(self._left_out)

    @property
    def answered_by(self) -> tuple[str, ...]:
        return tuple(sorted(self._recording.steps))

    @property
    def is_over(self) -> bool:
        """Whether the time for its fetch is up."""
        return self._recording.is_over

    @property
    def request(self) -> str:
        return self._request() if self._request else ""

    @property
    def state(self) -> Mapping[str, Any]:
        if self._known is None or self._live is None or self._by_reference:
            return {}
        kind, get = self._live
        return dict(kind.remember(get))

    def recall(self, state: Mapping[str, Any]) -> None:
        if self._known is not None:
            self._known.update(state)

    def download_into(self, folder: Path, max_bytes: int) -> None:
        self._folder = folder
        self._recording.max_file_bytes = max_bytes
        if self._live is not None:
            self._spool(*self._live)

    def _downloads(self) -> Path:
        if self._folder is None:
            self._own = tempfile.TemporaryDirectory(prefix="minetl-download-")  # gone with the adapter
            self._folder = Path(self._own.name)
        self._folder.mkdir(parents=True, exist_ok=True)
        return self._folder

    def _kind(self, http: HttpClient) -> Kind:
        built = self._build(http)
        if not isinstance(built, Kind):
            raise TypeError(f"{self.source}: {type(built).__name__} is not a Kind")
        return built

    def _spool(self, kind: Kind, get: Getter) -> None:
        if kind.spools:
            get.folder = self._downloads()

    def _connected(self) -> tuple[Kind, Getter]:
        """The one live kind of this adapter and its client: what `probe` read is not asked for again by `units`."""
        if self._live is None:
            self._live = self._kind(self._recording), Getter(self._recording)
            self._spool(*self._live)
        return self._live

    def _listing(self) -> list[dict[str, Any]]:
        """The items of a source kept by reference. Size and version are what the listing states; where it states
        neither one nor the other, the headers of a request for the item's first byte."""
        if self._listed is None:
            kind, get = self._connected()
            rows: list[dict[str, Any]] = []
            for unit in kind.units(get):
                size, version = unit.size_bytes, unit.version
                if size is None or version is None:
                    try:
                        head = get(replace(unit.ask, byte_range=(0, 0), hold=False)).headers
                        total = head.get("content-range", "").rpartition("/")[2]
                    except UpstreamError as error:
                        if error.status != 200:  # 200: the server ignores ranges, and its headers say the same
                            raise
                        head, total = error.headers, error.headers.get("content-length", "")
                    size = int(total) if size is None and total.isdigit() else size
                    version = version or head.get("etag") or head.get("last-modified")
                rows.append(
                    {
                        "table": unit.table,
                        "url": with_query(unit.ask.url, unit.ask.params),
                        "media_type": unit.media_type,
                        "size_bytes": size,
                        "version": version,
                    }
                )
            self._listed = rows
        return self._listed

    async def probe(self) -> Watermark:
        if self._by_reference:
            rows = await to_its_end(self._recording.close, self._listing)
            return Watermark(sha256_hex(jcs(rows)), all(r["version"] for r in rows), None)

        def mark() -> Probe:
            kind, get = self._connected()
            self._marks = kind.mark(get)
            return combined(self._marks)

        p = await to_its_end(self._recording.close, mark)
        return Watermark(p.fingerprint, p.strong, p.modified_at.isoformat() if p.modified_at else None)

    def _want(self, kind: Kind, before: Before) -> Want:
        """A marker that can stay equal while the data changes holds only until the next whole fetch, so the time of
        the last one is part of the version."""

        def version(mark: Probe) -> str:
            is_enough = mark.strong and before.is_believed
            return (mark.fingerprint or "") + ("" if is_enough else f"@{before.fetched_at or ''}")

        source = combined(self._marks)
        return Want(
            cap=sample_cap(kind, self._limit, to_end=self._to_end) if self._limit else None,
            request=self.request,
            version=version(source),
            versions={table: version(mark) for table, mark in self._marks.items()},
            weak=frozenset(
                version(m) for m in (source, *self._marks.values()) if not (m.strong and before.is_believed)
            ),
            may_be_empty=before.may_be_empty,
        )

    async def units(self, drive: Drive, before: Before = NOTHING_BEFORE) -> AsyncGenerator[FetchUnit, None]:
        if self._by_reference:
            yield FetchUnit(
                unit_id=unit_id(self.source, LISTING, "request", LISTING),
                resource=LISTING,
                table=LISTING,
                media_type=JSON,
                body=jcs(await to_its_end(self._recording.close, self._listing)),
            )
            return
        kind, get = self._connected()
        close = self._recording.close
        pages = iter(drive.go(kind, get, self._want(kind, before)))
        seen: dict[tuple[str, str], int] = {}
        is_done = False
        try:
            while (page := await to_its_end(close, next, pages, None)) is not None:
                if isinstance(page, Kept):  # one of an attempt before this one was asked for then
                    self._recording.steps.update(page.steps)
                resource = resource_name(page.table)
                n = seen[(page.table, page.part)] = seen.get((page.table, page.part), -1) + 1
                yield FetchUnit(
                    unit_id=unit_id(self.source, resource, "page", f"{page.part}-{n:06d}"),
                    resource=resource,
                    table=page.table,
                    media_type=page.media_type,
                    part=page.part,
                    index=page.index,
                    body=None if page.path else page.body,
                    path=page.path,
                    kept=(page.sha256, page.byte_count) if isinstance(page, Kept) else None,
                )
            beside = await to_its_end(close, self._beside, kind, get)
            is_done = True
        finally:
            if not is_done:  # a listing that is left early asks for nothing more
                close()
        for key in sorted(beside):
            yield FetchUnit(
                unit_id=unit_id(self.source, AUX, "request", key),
                resource=AUX,
                table=key,
                media_type="application/octet-stream",
                part=AUX,
                body=beside[key],
            )

    def _beside(self, kind: Kind, get: Getter) -> dict[str, bytes]:
        """What `parse` reads beside the pages, by request: a layer's metadata is held, so it is not asked again."""
        asks, found = kind.aux(), list(aux_bodies(kind, get))
        self._left_out = kind.left_out_of(found)
        return {request_key(asks[body.table].url, asks[body.table].params): body.read() for body in found}

    async def counted(self, *, again: bool = False) -> int | None:
        """The publisher's own number of records, as asked for with the change marker or `again`; None when it gives
        none, and for a sample or a listing, which are not the whole of it."""
        if self._limit or self._by_reference:
            return None
        kind, get = self._connected()
        return await to_its_end(self._recording.close, kind.total, Getter(self._recording) if again else get)

    def records(self, unit: UnitRecord, body: bytes | Path) -> int | frozenset[int] | None:
        """How many of those a body holds (`Kind.records`). One that cannot be read is for the parse to refuse."""
        try:
            return self._connected()[0].records(Body(unit.table, body, unit.part, unit.media_type))
        except ChangedShapeError:
            return None

    def licences(self, unit: UnitRecord | None = None, body: bytes | Path = b"") -> tuple[str, ...]:
        """The licence texts that the answers received so far state or, given a unit, its body (`Kind.licences`)."""
        if self._live is None or self._by_reference:
            return ()
        kind, get = self._live
        page = None if unit is None else Body(unit.table, body, unit.part, unit.media_type)
        try:
            return tuple(kind.licences(get, page))
        except ChangedShapeError:  # for the parse to refuse
            return ()

    async def absent(self, bodies: Sequence[tuple[UnitRecord, bytes | Path]]) -> tuple[str, ...]:
        """The publisher's ids of the records that none of these holds (`Kind.absent`); none when it does not say."""
        kind = self._connected()[0]
        given = [Body(u.table, body, u.part, u.media_type) for u, body in bodies]
        try:
            return await to_its_end(self._recording.close, kind.absent, Getter(self._recording), given)
        except (ChangedShapeError, UpstreamError):  # the fetch fails whether or not they can be named
            return ()

    def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        body = unit.path or unit.body
        if body is None:
            raise ValueError(f"{unit.unit_id}: a connector's page is fetched while it is listed")
        return chunks_of(body)

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        if self._by_reference:
            rows = [r for _, body in bodies for r in json.loads(body.read_bytes() if isinstance(body, Path) else body)]
            return {LISTING: pa.Table.from_pylist(rows, schema=LISTING_SCHEMA)}
        kind = self._kind(Replay({}))  # `parse` makes no request
        tables = kind.parse(self._stored(kind, bodies))
        for table in tables.values() if self._row_schema else ():
            if faults := row_faults(str(self._row_schema), table.column_names, table.to_pylist()):
                raise RowsRefusedError(faults)
        return cut(tables, self._limit) if self._limit else tables

    @property
    def may_say_late(self) -> bool:
        """`Kind.describes_late`; not of a listing kept by reference."""
        return not self._by_reference and self._kind(Replay({})).describes_late()

    def said(self, bodies: Sequence[tuple[UnitRecord, bytes | Path]]) -> str | None:
        """A hash of what these bodies say of columns that a kind reads only since their tables may have been decoded
        (`Kind.late_descriptions`); None: nothing."""
        if self._by_reference:
            return None
        kind = self._kind(Replay({}))
        found = kind.late_descriptions(list(self._stored(kind, bodies)))
        return sha256_hex(jcs(found)) if found else None

    def about(
        self, tables: Mapping[str, pa.Table], bodies: Sequence[tuple[UnitRecord, bytes | Path]]
    ) -> Mapping[str, About]:
        """What the kind says of each table that `parse` gave from these bodies."""
        if self._by_reference:
            return {}
        kind = self._kind(Replay({}))
        beside = list(self._stored(kind, [(u, b) for u, b in bodies if u.part == AUX]))
        words = list(self._stored(kind, bodies)) if kind.describes_from_pages else beside
        out: dict[str, About] = {}
        for name, table in tables.items():
            geometry = geometry_column(table.schema)
            crs = kind.crs(name, self._stored(kind, bodies)) if geometry else None
            if geometry and crs:
                require_shapes_in(table[geometry], crs, f"the table {name}")
            out[name] = About(
                geometry=geometry,
                crs=crs,
                key_column=kind.key_column(name, table, beside),
                fields=kind.described(name, words),
            )
        return out

    @staticmethod
    def _stored(kind: Kind, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Iterator[Body]:
        """Stored bodies as the kind is given them: an answer beside the pages has the name `aux` gave its request."""
        names = {request_key(ask.url, ask.params): name for name, ask in kind.aux().items()}

        for unit, body in bodies:
            if isinstance(body, Path) and (unit.part == AUX or not kind.spools):
                body = body.read_bytes()
            table = names.get(unit.table, unit.table) if unit.part == AUX else unit.table
            yield Body(table, body, unit.part, unit.media_type)


def adapter_of(
    spec: ConnectorSpec,
    http: HttpClient,
    staging: ObjectStore,
    *,
    limit: int | None = None,
    to_end: bool = False,
    row_schema: str | None = None,
    deadline: datetime | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> ConnectorAdapter:
    """The adapter of a catalogue entry. `limit` reads a sample (a pin): it is recorded in the snapshot's parameters,
    so a parse later builds the same connector. `to_end`, for a check, reads one page past the sample.
    `row_schema` is the entry's: it decides what is read and not what is asked. After `deadline` no more
    requests are made."""

    # Only a kind that says so has its state handed back: its ETag saves the body. ArcGIS given its own would answer 304
    # and report no edit date, which makes its marker weak.
    known: dict[str, Any] | None = {} if registry.traits(spec.kind).keeps_validators else None

    def build(client: HttpClient) -> object:
        context = ConnectorContext(
            http=client, staging=staging, known=dict(known or {}), sample=limit, halves_short=True
        )
        return registry.build(spec, context)

    return ConnectorAdapter(
        spec.source_id,
        build,
        http,
        {"limit": limit} if limit else {},
        spec.limits,
        lambda: _request_hash(spec, limit),
        known,
        limit=limit,
        to_end=to_end,
        by_reference=storage_of(spec.kind, spec.storage) is Storage.REFERENCE
        and not registry.traits(spec.kind).is_listing,
        row_schema=row_schema,
        deadline=deadline,
        now=now,
    )


def _request_hash(spec: ConnectorSpec, limit: int | None) -> str:
    """What decides the requests: the entry's address, CRS and options, a sample's limit, and the connector module's
    `REQUESTS` (1 when it declares none). Raise it when a change alters the requests an existing entry sends or the
    bytes it stores; any other edit to a connector leaves the hash as it was, so nothing is fetched again."""
    module = sys.modules[registry.options_model(spec.kind).__module__]
    asked = [spec.kind, spec.url, spec.crs, dict(spec.options), limit, getattr(module, "REQUESTS", 1)]
    mode = storage_of(spec.kind, spec.storage)
    if mode is not None and mode != storage_of(spec.kind, None):  # the default is not said: no stored hash changes
        asked.append(mode.value)
    return hashlib.sha256(json.dumps(asked, sort_keys=True, default=str).encode()).hexdigest()
