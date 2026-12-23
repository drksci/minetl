"""What the connector tests share: clients that answer with one document or not at all, and a source landed by one
adapter and parsed by another."""

from __future__ import annotations

import asyncio
import io
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import table_path
from minetl.contracts.metadata import META_SNAPSHOT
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


def docx(text: str) -> bytes:
    """A Word file with no time of writing in it, so two processes make the same bytes."""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = f"<w:document {ns}><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("word/document.xml"), body)
    return out.getvalue()


def listed_tables() -> Mapping[str, list[pa.Table]]:
    """The stored tables of a listing source with one record that has one Word file, as a collection reads them."""
    file = {
        "document_urn": "urn:d",
        "file_id": "7",
        "name": "a.docx",
        "format": "docx",
        "size_bytes": 10,
        "modified_at": "2026-01-01",
        "urls": ["https://x.test/a.docx"],
        "is_open": True,
    }
    return {
        "documents": [pa.Table.from_pylist([{"urn": "urn:d", "native_id": "cr1"}])],
        "document_files": [pa.Table.from_pylist([file])],
    }


def stored_listing(folder: Path, source: str = "xx_test_source") -> FsFiles:
    """A store that holds `listed_tables` as the tables of `source`."""
    for name, (table,) in listed_tables().items():
        path = folder / "listing" / table_path(source, name, 0)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table.replace_schema_metadata({META_SNAPSHOT: "a-snapshot"}), path)
    return FsFiles(f"file://{folder / 'listing'}")


def parsed_from_store(lands: ConnectorAdapter, parses: ConnectorAdapter, folder: Path) -> Mapping[str, pa.Table]:
    """The tables `parses` gives from the units `lands` stored."""

    async def go() -> Mapping[str, pa.Table]:
        raw = StoreRaw(FsFiles(f"file://{folder}"))
        snapshot = await land(lands, raw)
        return parses.parse([(u, await raw.open(lands.source, u)) for u in snapshot.stored])

    return asyncio.run(go())
