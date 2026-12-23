"""Every existing `Connector` as an `Adapter`, unchanged.

The connector is sync and fetches while it lists, so `units` runs it in a thread and hands pages over a bounded
queue: at most `Limits.buffer_units` page bodies wait in memory. A unit is one page as served; its id is the
page's place in the connector's stable order within its table and part (`<part>-<n>`), which is all a connector says
about a page.

A connector may need more than its pages to decode them (ArcGIS reads the layer's metadata for the column types).
Each such request is kept as a unit of part `aux`, named by its request, so `parse` runs the same connector against
the stored bytes with no network.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import tempfile
import threading
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.pagecache import DirPageCache
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec, Page, spool_into
from minetl.contracts import resource_name, unit_id
from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.ports import FetchUnit, FileBody, UnitRecord, Watermark
from minetl.landing.transport import Limits, Needed, Recording, Replay

EXTENSIONS = {
    "application/json": "json",
    "application/geo+json": "geojson",
    "text/csv": "csv",
    "application/xml": "xml",
    "text/xml": "xml",
    "application/zip": "zip",
    "application/vnd.apache.parquet": "parquet",
    "application/x-protobuf": "pbf",
    "application/octet-stream": "bin",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
AUX = "aux"  # a unit that is not a page of a table: a request the connector needs again to decode
_DONE = object()
STOP_WAIT_S = 5.0  # for a listing left early; one stuck in a request is left to end by itself


def ext_of(media_type: str) -> str:
    return EXTENSIONS.get(media_type.split(";")[0].strip().lower(), "bin")


class ConnectorAdapter:
    """`build` makes the connector over a given HTTP client: the live one to list and fetch, a replay to parse."""

    def __init__(
        self,
        source: str,
        build: Callable[[HttpClient], Connector],
        http: HttpClient,
        params: Mapping[str, Any] | None = None,
        limits: Limits | None = None,
        request: Callable[[], str] | None = None,
        known: dict[str, Any] | None = None,
    ) -> None:
        """`request` hashes what is asked (without it the source is always fetched); `known` is the mapping `build`
        hands the connector as its remembered state, for a connector whose state is kept between runs."""
        self._request, self._known = request, known
        self.source = source
        self.params: Mapping[str, Any] = dict(params or {})
        self._build = build
        self._limits = limits or Limits()
        self._recording = Recording(http, self._limits.max_scratch_bytes)
        self._live: Connector | None = None
        self._folder: Path | None = None
        self._own: tempfile.TemporaryDirectory[str] | None = None  # for a caller that names no folder

    @property
    def left_out(self) -> Mapping[str, tuple[str, ...]]:
        return dict(getattr(self._live, "left_out", {}))

    @property
    def answered_by(self) -> tuple[str, ...]:
        return tuple(sorted(self._recording.steps))

    @property
    def request(self) -> str:
        return self._request() if self._request else ""

    @property
    def state(self) -> Mapping[str, Any]:
        return dict(self._live.state) if self._known is not None and self._live is not None else {}

    def recall(self, state: Mapping[str, Any]) -> None:
        if self._known is not None:
            self._known.update(state)

    def download_into(self, folder: Path, max_bytes: int) -> None:
        self._folder = folder
        self._recording.max_file_bytes = max_bytes
        if self._live is not None:
            spool_into(self._live, self._downloads())

    def _downloads(self) -> Path:
        if self._folder is None:
            self._own = tempfile.TemporaryDirectory(prefix="minetl-download-")  # gone with the adapter
            self._folder = Path(self._own.name)
        self._folder.mkdir(parents=True, exist_ok=True)
        return self._folder

    def _connector(self) -> Connector:
        """The one live connector of this adapter: what `probe` read is not asked for again by `units`."""
        if self._live is None:
            self._live = self._build(self._recording)
            spool_into(self._live, self._downloads())
        return self._live

    async def probe(self) -> Watermark:
        p = await asyncio.to_thread(lambda: self._connector().probe())
        return Watermark(p.fingerprint, p.strong, p.modified_at.isoformat() if p.modified_at else None)

    async def units(self) -> AsyncGenerator[FetchUnit, None]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=self._limits.buffer_units)
        stop = threading.Event()
        recording = self._recording
        needed = Needed(recording)
        connector = self._connector()

        def hand(item: Any) -> None:
            if not stop.is_set():
                asyncio.run_coroutine_threadsafe(queue.put(item), loop).result()

        def pump() -> None:
            try:
                for page in connector.pages():
                    if stop.is_set():
                        return
                    if page.path is None:
                        recording.forget(page.body)
                    hand(page)
                # A trial decode of nothing shows what the connector reads to decode (layer metadata). A connector
                # that cannot decode nothing reads nothing more; the contract test (parse with no network) fails
                # for one that needs more than this keeps.
                try:
                    self._build(needed).decode([])
                except (TransientError, RefusedError, UpstreamError):
                    raise  # a request the decode needs failed: the listing is not complete
                except Exception:
                    pass
                hand(_DONE)
            except BaseException as exc:  # the consumer raises it: a failure in the thread is never lost
                hand(exc)

        pumping = threading.Thread(target=pump, name=f"minetl-list-{self.source}", daemon=True)
        pumping.start()  # its own thread: the shared executor's workers stay free for the store
        seen: dict[tuple[str, str], int] = {}
        is_done = False
        try:
            while True:
                item = await queue.get()
                if item is _DONE:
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
                )
            for key in sorted(needed.keys & set(recording.bodies)):
                yield FetchUnit(
                    unit_id=unit_id(self.source, AUX, "request", key),
                    resource=AUX,
                    table=key,
                    media_type="application/octet-stream",
                    part=AUX,
                    body=recording.bodies[key],
                )
        finally:
            stop.set()  # a listing that is left early lets the thread end instead of waiting on a full queue
            recording.is_closed = not is_done
            while not queue.empty():
                queue.get_nowait()
            await asyncio.to_thread(pumping.join, STOP_WAIT_S)

    def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        if unit.path is not None:
            return FileBody(unit.path)
        if unit.body is None:
            raise ValueError(f"{unit.unit_id}: a connector's page is fetched while it is listed")
        return _one(unit.body)

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        held: list[tuple[UnitRecord, bytes | Path]] = []
        aux: dict[str, bytes] = {}
        for unit, body in bodies:
            if unit.part == AUX:
                aux[unit.table] = body.read_bytes() if isinstance(body, Path) else body
            else:
                held.append((unit, body))
        connector = self._build(Replay(aux))
        takes_files = spool_into(connector, self._folder or Path(tempfile.gettempdir()))  # nothing is written
        pages: list[Page] = []
        for unit, body in held:
            if isinstance(body, Path) and not takes_files:
                body = body.read_bytes()
            pages.append(
                Page(
                    index=unit.index,
                    body=b"" if isinstance(body, Path) else body,
                    path=body if isinstance(body, Path) else None,
                    media_type=unit.media_type,
                    table=unit.table,
                    part=unit.part,
                )
            )
        return connector.decode(pages)


async def _one(body: bytes) -> AsyncIterator[bytes]:
    yield body


def adapter_of(
    spec: ConnectorSpec,
    http: HttpClient,
    staging: ObjectStore,
    *,
    limit: int | None = None,
    to_end: bool = False,
    limits: Limits | None = None,
    resume: Path | None = None,
) -> ConnectorAdapter:
    """The adapter of a catalogue entry. `limit` reads a sample (a pin): it is recorded in the snapshot's parameters,
    so a parse later builds the same connector. `to_end`, for a check, reads one page past the sample. `resume` is a
    scratch folder for pages already received, so a fetch that was interrupted goes on from where it stopped."""

    # Only a kind that says so has its state handed back: its ETag saves the body. ArcGIS given its own would answer 304
    # and report no edit date, which makes its marker weak.
    known: dict[str, Any] | None = {} if registry.traits(spec.kind).keeps_validators else None

    def build(client: HttpClient) -> Connector:
        context = ConnectorContext(http=client, staging=staging, known=dict(known or {}))
        connector = registry.build(spec, context)
        if limit:
            if hasattr(connector, "max_features"):  # before it is wrapped: the reader itself stops there
                connector.max_features = limit  # pyright: ignore[reportAttributeAccessIssue]
            connector = cast("Connector", registry.Sampled(connector, limit, to_end=to_end))
        if resume is not None:
            connector.cache = DirPageCache(resume)
        return connector

    params = {"limit": limit} if limit else {}
    return ConnectorAdapter(spec.source_id, build, http, params, limits, lambda: _request_hash(spec, limit), known)


def _request_hash(spec: ConnectorSpec, limit: int | None) -> str:
    """What decides the requests: the entry's address, CRS and options, a sample's limit, and the connector module's
    `REQUESTS` (1 when it declares none). Raise it when a change alters the requests an existing entry sends or the
    bytes it stores; any other edit to a connector leaves the hash as it was, so nothing is fetched again."""
    module = sys.modules[registry.options_model(spec.kind).__module__]
    asked = [spec.kind, spec.url, spec.crs, dict(spec.options), limit, getattr(module, "REQUESTS", 1)]
    return hashlib.sha256(json.dumps(asked, sort_keys=True, default=str).encode()).hexdigest()
