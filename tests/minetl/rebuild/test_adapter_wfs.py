"""The wfs connector through the adapter contract, over the fake GeoServer."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

from test_minetl_wfs import URL, FakeWfs

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles

SOURCE = "au_test_wfs"


def make_connector(http: HttpClient) -> Connector:
    spec = ConnectorSpec(
        source_id=SOURCE,
        kind="wfs",
        url=URL,
        crs="EPSG:4283",
        options={"type_name": "mines:all", "page_size": 2, "min_page_size": 1, "sort_by": "no"},
    )
    return registry.build(spec, ConnectorContext(http=http, staging=None))  # type: ignore[arg-type]


def adapter(fake: FakeWfs) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, make_connector, cast("HttpClient", fake))  # FakeWfs.get predates byte_range


class Down(FakeWfs):
    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        raise TransientError("503")


def test_the_wfs_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(lambda: adapter(FakeWfs()), lambda: adapter(Down()), tmp_path, expect_columns=("name",))
    )


def test_stored_bodies_decode_to_what_the_connector_decodes(tmp_path: Path) -> None:
    connector = make_connector(cast("HttpClient", FakeWfs()))
    expected = connector.decode(list(connector.pages()))

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(FakeWfs()), raw)
        return adapter(Down()).parse([(u, await raw.open(SOURCE, u)) for u in snapshot.stored])

    tables = asyncio.run(go())
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)


def test_a_sample_asks_for_one_page() -> None:
    fake = FakeWfs()
    spec = ConnectorSpec(source_id=SOURCE, kind="wfs", url=URL, options={"type_name": "mines:all", "page_size": 2})
    context = ConnectorContext(http=cast("HttpClient", fake), staging=None)  # type: ignore[arg-type]
    connector = registry.build(spec, context, limit=1)
    assert connector.decode(list(connector.pages()))["data"].num_rows == 1
    assert [p["startIndex"] for p in fake.requests if "startIndex" in p] == [0]
