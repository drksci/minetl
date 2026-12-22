"""Landing over the fake CKAN portal: the adapter contract for the `ckan` connector."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from test_minetl_documents import BASE, SOURCE, Web, client, options, package

from minetl.connectors.ckan import CkanConnector
from minetl.core.errors import TransientError
from minetl.core.http import HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles


class Down:
    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


def portal() -> Any:
    return client(Web([package(f"cr{i}", f"Report {i}", n_files=2) for i in range(5)]))


def adapter(http: Any) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda h: CkanConnector(SOURCE, BASE, options(rows=2), h), http)


def test_the_ckan_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(lambda: adapter(portal()), lambda: adapter(Down()), tmp_path, expect_columns=("urn",))
    )


def test_stored_bodies_decode_to_what_the_connector_decodes(tmp_path: Path) -> None:
    connector = CkanConnector(SOURCE, BASE, options(rows=2), portal())
    expected = connector.decode(list(connector.pages()))

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(portal()), raw)
        bodies = [(u, await raw.open(SOURCE, u.sha256, u.ext)) for u in snapshot.stored]
        return snapshot, adapter(Down()).parse(bodies)

    snapshot, tables = asyncio.run(go())
    assert [u.part for u in snapshot.units] == ["rows"] * 3
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)
