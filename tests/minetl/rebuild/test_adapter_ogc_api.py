"""The ogc_api connector through the adapter contract, over a fake OGC API with two collections."""

from __future__ import annotations

import asyncio
import json
import urllib.parse
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError, OptionsError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles

SOURCE = "no_test_ogc"
ROOT = "https://example.test/api/minerals"


def feature(fid: int, name: str) -> dict[str, Any]:
    point = {"type": "Point", "coordinates": [11.5, 63.0 + fid / 100]}
    return {"type": "Feature", "id": fid, "geometry": point, "properties": {"name": name}}


ROWS = {"points": [feature(n, f"mine {n}") for n in (1, 2, 3)], "areas": [feature(9, "field")]}


class FakeApi:
    """`limit` and `offset` over `ROWS`, with a `next` link while rows remain, as ldproxy serves them."""

    def __init__(self, next_host: str = ROOT) -> None:
        self.asked: list[str] = []
        self.next_host = next_host

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        parts = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(parts.query)) | {k: str(v) for k, v in (params or {}).items()}
        table = parts.path.split("/")[-2]
        limit, offset = int(query["limit"]), int(query.get("offset", 0))
        self.asked.append(f"{table}?limit={limit}&offset={offset}")
        rows = ROWS[table]
        links = []
        if offset + limit < len(rows):
            href = f"{self.next_host}/collections/{table}/items?f=json&limit={limit}&offset={offset + limit}"
            links.append({"rel": "next", "href": href})
        page = {"type": "FeatureCollection", "numberMatched": len(rows), "features": rows[offset : offset + limit]}
        return HttpResponse(200, {}, json.dumps({**page, "links": links}).encode())


class Down:
    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


def make(http: object, *, crs: str | None = None, limit: int | None = None) -> Connector:
    spec = ConnectorSpec(
        source_id=SOURCE, kind="ogc_api", url=ROOT, crs=crs, options={"collections": list(ROWS), "page_size": 2}
    )
    context = ConnectorContext(http=cast("HttpClient", http), staging=None)  # type: ignore[arg-type]
    return registry.build(spec, context, limit=limit)


def adapter(fake: object) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, make, cast("HttpClient", fake))


def test_the_ogc_api_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(lambda: adapter(FakeApi()), lambda: adapter(Down()), tmp_path, expect_columns=("name",))
    )


def test_every_next_link_is_followed_and_each_collection_is_a_table(tmp_path: Path) -> None:
    fake = FakeApi()
    connector = make(fake)
    expected = connector.decode(list(connector.pages()))
    assert fake.asked == ["points?limit=2&offset=0", "points?limit=2&offset=2", "areas?limit=2&offset=0"]
    assert {n: t.num_rows for n, t in expected.items()} == {"points": 3, "areas": 1}
    assert expected["points"]["feature_id"].to_pylist() == ["1", "2", "3"]
    assert connector.count() == 4

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(FakeApi()), raw)
        return adapter(Down()).parse([(u, await raw.open(SOURCE, u)) for u in snapshot.stored])

    tables = asyncio.run(go())
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)


def test_a_sample_stops_after_one_page_of_each_collection() -> None:
    fake = FakeApi()
    connector = make(fake, limit=1)
    assert {p.table for p in connector.pages()} == set(ROWS)
    assert fake.asked == ["points?limit=2&offset=0", "areas?limit=2&offset=0"]


def test_a_next_link_to_another_host_is_refused() -> None:
    with pytest.raises(ChangedShapeError, match="another host"):
        list(make(FakeApi(next_host="https://elsewhere.test/api")).pages())


def test_a_crs_the_service_would_swap_is_refused() -> None:
    with pytest.raises(OptionsError):
        make(FakeApi(), crs="EPSG:4258")


def test_a_feature_without_an_id_is_kept_and_its_table_has_no_row_key() -> None:
    connector = make(FakeApi())
    pages = list(connector.pages())
    body = json.loads(pages[-1].body)
    del body["features"][0]["id"]
    pages[-1] = pages[-1].model_copy(update={"body": json.dumps(body).encode()})
    tables = connector.decode(pages)
    assert tables["areas"]["feature_id"].to_pylist() == [None] and tables["areas"].num_rows == 1
    assert connector.row_key("areas") is None and connector.row_key("points") == "feature_id"
