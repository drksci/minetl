"""What the connector tests share: clients that answer with one document or not at all, and a source landed by one
adapter and parsed by another."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa

from minetl.core.errors import TransientError
from minetl.core.http import HttpResponse
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles


class Served:
    """One document for every request."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        if to := kw.get("to"):
            to.write_bytes(self.body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, self.body)


class Down:
    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


def parsed_from_store(lands: ConnectorAdapter, parses: ConnectorAdapter, folder: Path) -> Mapping[str, pa.Table]:
    """The tables `parses` gives from the units `lands` stored."""

    async def go() -> Mapping[str, pa.Table]:
        raw = StoreRaw(FsFiles(f"file://{folder}"))
        snapshot = await land(lands, raw)
        return parses.parse([(u, await raw.open(lands.source, u)) for u in snapshot.stored])

    return asyncio.run(go())
