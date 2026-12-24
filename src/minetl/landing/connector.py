"""Every existing `Connector` as an `Adapter`, unchanged.

The kind is sync and fetches while it lists, so `units` runs the driver it is given in a thread and
hands pages over a bounded queue: at most `Limits.buffer_units` page bodies wait in memory. A unit is one page as
served; its id is the page's place in the connector's stable order within its table and part (`<part>-<n>`), which is
all a connector says about a page.

What is kept of a source (`storage_of`) is applied here and no kind sees it. By reference, a kind whose units are not
themselves the publisher's listing is listed and not fetched: one stored unit of ours, the table `listing`, with the
address, size and version of each item, asking for an item's first byte only when its listing states neither.

A connector may need more than its pages to parse them (ArcGIS reads the layer's metadata for the column types).
It names those requests (`Kind.aux`), and each answer is kept as a unit of part `aux`, named by its request.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import tempfile
import threading
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.drive import AUX, Body, Getter, Want, aux_bodies, combined, cut, sample_cap
from minetl.connectors.kind import Kind
from minetl.connectors.pagecache import DirPageCache
from minetl.connectors.ports import GEOJSON, JSON, ConnectorContext, ConnectorSpec, Limits, Page, PageCache, Probe
from minetl.contracts import Storage, jcs, resource_name, sha256_hex, unit_id
from minetl.core.errors import UpstreamError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.ports import NOTHING_BEFORE, Before, Drive, FetchUnit, Kept, UnitRecord, Watermark, chunks_of
from minetl.landing.transport import Recording, Replay, request_key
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
    "application/octet-stream": "bin",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
LISTING = "listing"  # the one table of a source kept by reference, and the resource of its one unit
LISTING_SCHEMA = pa.schema(
    [("table", pa.string()), ("url", pa.string()), ("media_type", pa.string()), ("size_bytes", pa.int64()),
     ("version", pa.string())]
)  # fmt: skip
STOP_WAIT_S = 5.0  # for a listing left early; one stuck in a request is left to end by itself


def storage_of(kind: str, declared: str | None) -> Storage | None:
    """What is kept of a source: what its entry says, else its kind's first mode. None for a kind that is not built."""
    modes = registry.traits(kind).storage
    mode = declared or (modes[0] if modes else None)
    return None if mode is None else Storage(mode)


def ext_of(media_type: str) -> str:
    return EXTENSIONS.get(media_type.split(";")[0].strip().lower(), "bin")


class ConnectorAdapter:
    """`build` makes the `Kind` over a given HTTP client: the live one to list and fetch, a replay to parse. What lasts
    between calls is held here, never on the kind: the client with its held answers, the resume cache, a sample's cap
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
        cache: PageCache | None = None,
        by_reference: bool = False,
        deadline: datetime | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`request` hashes what is asked (without it the source is always fetched); `known` is the mapping `build`
        hands the kind as its remembered state, for a kind whose state is kept between runs. `limit` reads a sample,
        `to_end` one page past it (`drive.sample_cap`). `by_reference` lists and fetches no item."""
        self._request, self._known = request, known
        self.source = source
        self.params: Mapping[str, Any] = dict(params or {})
        self._build = build
        self._limits = limits or Limits()
        self._recording = Recording(http, self._limits.max_scratch_bytes, deadline=deadline, now=now)
        self._live: tuple[Kind, Getter] | None = None
        self._limit, self._to_end, self._cache = limit, to_end, cache
        self._by_reference = by_reference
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
            rows = await asyncio.to_thread(self._listing)
            return Watermark(sha256_hex(jcs(rows)), all(r["version"] for r in rows), None)

        def mark() -> Probe:
            kind, get = self._connected()
            self._marks = kind.mark(get)
            return combined(self._marks)

        p = await asyncio.to_thread(mark)
        return Watermark(p.fingerprint, p.strong, p.modified_at.isoformat() if p.modified_at else None)

    def _want(self, kind: Kind, before: Before) -> Want:
        """A marker that can stay equal while the data changes holds only until the next whole fetch, so the time of
        the last one is part of the version."""

        def version(mark: Probe) -> str:
            is_enough = mark.strong and before.is_believed
            return (mark.fingerprint or "") + ("" if is_enough else f"@{before.fetched_at or ''}")

        source = combined(self._marks)
        return Want(
            cache=self._cache,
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
                body=jcs(await asyncio.to_thread(self._listing)),
            )
            return
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=self._limits.buffer_units)
        stop = threading.Event()
        recording = self._recording
        kind, get = self._connected()

        def hand(item: Any) -> None:
            if not stop.is_set():
                asyncio.run_coroutine_threadsafe(queue.put(item), loop).result()

        def pump() -> None:
            try:
                for page in drive.go(kind, get, self._want(kind, before)):
                    if stop.is_set():
                        return
                    hand(page)
                # then what `parse` reads beside the pages: a layer's metadata is held, so it is not asked again
                asks, found = kind.aux(), list(aux_bodies(kind, get))
                self._left_out = kind.left_out_of(found)
                hand({request_key(asks[b.table].url, asks[b.table].params): b.read() for b in found})
            except BaseException as exc:  # the consumer raises it: a failure in the thread is never lost
                hand(exc)

        pumping = threading.Thread(target=pump, name=f"minetl-list-{self.source}", daemon=True)
        pumping.start()  # its own thread: the shared executor's workers stay free for the store
        seen: dict[tuple[str, str], int] = {}
        is_done = False
        try:
            while True:
                item = await queue.get()
                if isinstance(item, dict):  # the listing is complete
                    is_done = True
                    break
                if isinstance(item, BaseException):
                    raise item
                page: Page = item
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
            beside = cast("dict[str, bytes]", item)
            for key in sorted(beside):
                yield FetchUnit(
                    unit_id=unit_id(self.source, AUX, "request", key),
                    resource=AUX,
                    table=key,
                    media_type="application/octet-stream",
                    part=AUX,
                    body=beside[key],
                )
        finally:
            stop.set()  # a listing that is left early lets the thread end instead of waiting on a full queue
            recording.is_closed = not is_done
            while not queue.empty():
                queue.get_nowait()
            # one that resumes is waited for: what it keeps is not opened again while a request of it is under way
            await asyncio.to_thread(pumping.join, None if drive.is_resumable else STOP_WAIT_S)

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

        names = {request_key(ask.url, ask.params): name for name, ask in kind.aux().items()}

        def stored() -> Iterable[Body]:
            for unit, body in bodies:
                if isinstance(body, Path) and (unit.part == AUX or not kind.spools):
                    body = body.read_bytes()
                table = names.get(unit.table, unit.table) if unit.part == AUX else unit.table
                yield Body(table, body, unit.part, unit.media_type)

        tables = kind.parse(stored())
        return cut(tables, self._limit) if self._limit else tables


def adapter_of(
    spec: ConnectorSpec,
    http: HttpClient,
    staging: ObjectStore,
    *,
    limit: int | None = None,
    to_end: bool = False,
    resume: Path | None = None,
    deadline: datetime | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> ConnectorAdapter:
    """The adapter of a catalogue entry. `limit` reads a sample (a pin): it is recorded in the snapshot's parameters,
    so a parse later builds the same connector. `to_end`, for a check, reads one page past the sample. `resume` is a
    scratch folder for pages already received, so a fetch that was interrupted goes on from where it stopped. After
    `deadline` no more requests are made."""

    # Only a kind that says so has its state handed back: its ETag saves the body. ArcGIS given its own would answer 304
    # and report no edit date, which makes its marker weak.
    known: dict[str, Any] | None = {} if registry.traits(spec.kind).keeps_validators else None

    def build(client: HttpClient) -> object:
        context = ConnectorContext(http=client, staging=staging, known=dict(known or {}), sample=limit)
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
        cache=None if resume is None else DirPageCache(resume),
        by_reference=storage_of(spec.kind, spec.storage) is Storage.REFERENCE
        and not registry.traits(spec.kind).is_listing,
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
