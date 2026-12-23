"""Landing over a fake document server: the adapter contract for the `file` connector, plain csv and zipped."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from test_minetl_wfs import CSV, URL, zipped

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles

SOURCE = "au_test_file"
GRID = {"easting": "E", "northing": "N", "zone": "Z", "epsg_base": 28300}
CASES: dict[str, tuple[dict[str, Any], bytes]] = {
    "csv": ({}, CSV.encode()),
    "geojson": (
        {"format": "geojson"},
        b'{"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": null, "properties": {"ID": 1}}]}',
    ),
    "zip": ({"archive": "zip", "member": "a.csv", "position": GRID}, zipped("a.csv", CSV)),
}


class Served:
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


def build(options: Mapping[str, Any], http: HttpClient) -> Connector:
    spec = ConnectorSpec(source_id=SOURCE, kind="file", url=URL, crs="EPSG:4283", options={"format": "csv", **options})
    return registry.build(spec, ConnectorContext(http=http, staging=None))  # type: ignore[arg-type]


def adapter(options: Mapping[str, Any], fake: Any) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda http: build(options, http), fake)


@pytest.mark.parametrize("case", CASES)
def test_the_file_connector_passes_the_adapter_contract(case: str, tmp_path: Path) -> None:
    options, body = CASES[case]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(options, Served(body)),
            lambda: adapter(options, Down()),
            tmp_path,
            expect_columns=("ID",),
        )
    )


@pytest.mark.parametrize("case", CASES)
def test_stored_bodies_decode_to_what_the_connector_decodes(case: str, tmp_path: Path) -> None:
    options, body = CASES[case]
    connector = build(options, Served(body))  # type: ignore[arg-type]
    expected = connector.decode(list(connector.pages()))

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(options, Served(body)), raw)
        bodies = [(u, await raw.open(SOURCE, u)) for u in snapshot.stored]
        return snapshot, adapter(options, Down()).parse(bodies)

    snapshot, tables = asyncio.run(go())
    assert [(u.part, u.ext) for u in snapshot.units] == [("rows", case)]
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)
