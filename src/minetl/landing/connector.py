"""Every existing `Connector` as an `Adapter`, unchanged.

The connector is sync and fetches while it lists, so `units` runs it in a thread and hands pages over a bounded
queue: at most two page bodies wait in memory. A unit is one page as served; its id is the page's place in the
connector's stable order (`<part>-<index>`), which is all a connector says about a page.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Any

import pyarrow as pa

from minetl.connectors.ports import Connector, Page
from minetl.contracts import resource_name, unit_id
from minetl.landing.ports import FetchUnit, UnitRecord, Watermark

EXTENSIONS = {
    "application/json": "json",
    "application/geo+json": "geojson",
    "text/csv": "csv",
    "application/xml": "xml",
    "text/xml": "xml",
    "application/zip": "zip",
    "application/vnd.apache.parquet": "parquet",
    "application/x-protobuf": "pbf",
}
_DONE = object()


def ext_of(media_type: str) -> str:
    return EXTENSIONS.get(media_type.split(";")[0].strip().lower(), "bin")


class ConnectorAdapter:
    def __init__(self, source: str, connector: Connector, params: Mapping[str, Any] | None = None) -> None:
        self.source = source
        self.params: Mapping[str, Any] = dict(params or {})
        self._connector = connector

    async def probe(self) -> Watermark:
        p = await asyncio.to_thread(self._connector.probe)
        return Watermark(p.fingerprint, p.strong, p.modified_at.isoformat() if p.modified_at else None)

    async def units(self) -> AsyncIterator[FetchUnit]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=2)

        def hand(item: Any) -> None:
            asyncio.run_coroutine_threadsafe(queue.put(item), loop).result()

        def pump() -> None:
            try:
                for page in self._connector.pages():
                    hand(page)
                hand(_DONE)
            except BaseException as exc:  # the consumer raises it: a failure in the thread is never lost
                hand(exc)

        pumping = loop.run_in_executor(None, pump)
        while True:
            item = await queue.get()
            if item is _DONE:
                break
            if isinstance(item, BaseException):
                raise item
            page: Page = item
            resource = resource_name(page.table)
            yield FetchUnit(
                unit_id=unit_id(self.source, resource, "page", f"{page.part}-{page.index:06d}"),
                resource=resource,
                table=page.table,
                media_type=page.media_type,
                part=page.part,
                index=page.index,
                body=page.body,
            )
        await pumping

    async def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        if unit.body is None:
            raise ValueError(f"{unit.unit_id}: a connector's page is fetched while it is listed")
        yield unit.body

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes]]) -> Mapping[str, pa.Table]:
        pages = [
            Page(index=u.index, body=body, media_type=u.media_type, table=u.table, part=u.part) for u, body in bodies
        ]
        return self._connector.decode(pages)
