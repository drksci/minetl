"""The `stac` kind on a catalogue written here: what it follows, what it stores and what its table says."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import shapely

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.contracts import ErrorClass
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing.check import check
from minetl.landing.connector import ConnectorAdapter
from rebuild.serving import parsed_from_store

pytestmark = pytest.mark.fast

ROOT = "https://x.test/stac/catalog.json"
CHILDREN = ["latest", "places", "place"]


def _catalog(name: str, *links: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Catalog", "stac_version": "1.1.0", "id": name, "description": name, "links": list(links)}


def _item(name: str) -> dict[str, Any]:
    ring = [[0, 0], [2, 0], [2, 1], [0, 1], [0, 0]]
    return {
        "type": "Feature",
        "stac_version": "1.1.0",
        "id": name,
        "collection": "place",
        "bbox": [0, 0, 2, 1],
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {"datetime": "2026-01-01T00:00:00Z", "rows": 5},
        "links": [{"rel": "self", "href": f"https://x.test/data/{name}/{name}.json"}],
        "assets": {"data": {"href": f"./{name}.parquet", "type": "application/vnd.apache.parquet"}},
    }


class Releases:
    """Two releases, the one named `latest` marked so; each holds one theme of one type with two items."""

    def __init__(self, latest: str = "r1") -> None:
        base = "https://x.test/stac"
        self.documents: dict[str, dict[str, Any]] = {
            ROOT: _catalog(
                "root",
                *(
                    {"rel": "child", "href": f"./{r}/catalog.json", **({"latest": True} if r == latest else {})}
                    for r in ("r1", "r2")
                ),
            )
        }
        for r in ("r1", "r2"):
            self.documents[f"{base}/{r}/catalog.json"] = _catalog(r, {"rel": "child", "href": "./places/catalog.json"})
            self.documents[f"{base}/{r}/places/catalog.json"] = _catalog(
                "places", {"rel": "child", "href": "./x/collection.json", "title": "place"}
            )
            self.documents[f"{base}/{r}/places/x/collection.json"] = _catalog(
                "place", *({"rel": "item", "href": f"./{r}-{n}.json"} for n in (1, 2))
            )
            for n in (1, 2):
                self.documents[f"{base}/{r}/places/x/{r}-{n}.json"] = _item(f"{r}-{n}")

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        return HttpResponse(200, {}, json.dumps(self.documents[url]).encode())


def make(http: object, children: list[str] = CHILDREN) -> ConnectorAdapter:
    spec = ConnectorSpec(source_id="xx_test_stac", kind="stac", url=ROOT, options={"children": children})

    def build(client: HttpClient) -> Any:
        return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

    return ConnectorAdapter(spec.source_id, build, cast("HttpClient", http))


def test_each_item_is_a_row_with_the_address_of_each_asset(tmp_path: Path) -> None:
    table = parsed_from_store(make(Releases()), make(Releases("r2")), tmp_path)["data"]
    first = table.to_pylist()[0]
    assert (table.num_rows, first["id"], first["collection"], first["datetime"]) == (
        2,
        "r1-1",
        "place",
        "2026-01-01T00:00:00Z",
    )
    (asset,) = first["assets"]
    assert (asset["name"], asset["href"]) == ("data", "https://x.test/data/r1-1/r1-1.parquet")
    assert json.loads(first["properties"])["rows"] == 5
    assert shapely.from_wkb(first["geometry_wkb"]).bounds == (0, 0, 2, 1)


def test_a_new_release_marked_latest_is_listed_with_no_change_to_the_entry(tmp_path: Path) -> None:
    before = parsed_from_store(make(Releases("r1")), make(Releases()), tmp_path / "one")["data"]
    after = parsed_from_store(make(Releases("r2")), make(Releases()), tmp_path / "two")["data"]
    assert before.column("id").to_pylist() == ["r1-1", "r1-2"] and after.column("id").to_pylist() == ["r2-1", "r2-2"]

    async def marks() -> list[str | None]:
        return [(await make(Releases(r)).probe()).value for r in ("r1", "r2")]

    one, two = asyncio.run(marks())
    assert one != two


def test_a_child_that_is_not_there_is_a_changed_shape_that_names_it() -> None:
    result = asyncio.run(check(make(Releases(), ["latest", "roads"])))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "'roads'" in result.detail
