"""The gappy mode of the arcgis connector: attributes complete, geometry only where the server will give it."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping
from typing import Any

import pytest
from fakes import LAYER_URL, FakeArcgis, recorded_features

from minetl.connectors.arcgis import ArcgisConfig, ArcgisConnector
from minetl.connectors.pagecache import DirPageCache
from minetl.core.http import HttpResponse
from minetl.sources.arcgis_table import build_table


def _rows(n: int) -> list[dict[str, Any]]:
    base = recorded_features()
    rows: list[dict[str, Any]] = []
    for i in range(1, n + 1):
        f = copy.deepcopy(base[i % len(base)])
        f["attributes"]["objectid"] = i
        f["attributes"]["site_no"] = 1000 + i
        f["geometry"] = {"x": 140.0 + i / 100, "y": -20.0}
        rows.append(f)
    return rows


class GappyArcgis(FakeArcgis):
    """A layer whose server fails any query for the geometry of the object ids in `broken` (HTTP 200, error 400)."""

    def __init__(self, n: int, broken: range) -> None:
        super().__init__(_rows(n))
        self.broken = broken
        self.queries: list[dict[str, Any]] = []

    def _query(self, params: dict[str, str | int]) -> HttpResponse:
        self.queries.append(dict(params))
        if params.get("returnIdsOnly"):
            return self._reply({"objectIds": [f["attributes"]["objectid"] for f in self.features]})
        if params.get("returnCountOnly"):
            return self._reply({"count": len(self.features)})
        where = str(params["where"])
        low, high = (
            (int(x) for x in re.findall(r"-?\d+", where)[:2])
            if "AND" in where
            else (int(re.findall(r"-?\d+", where)[0]) + 1, 10**12)
        )
        wanted = [f for f in self.features if low <= f["attributes"]["objectid"] <= high]
        if params["returnGeometry"] == "true":
            if any(f["attributes"]["objectid"] in self.broken for f in wanted):
                return self._reply({"error": {"code": 400, "message": "Failed to execute query.", "details": []}})
            return self._reply(
                {
                    "features": [
                        {"attributes": {"objectid": f["attributes"]["objectid"]}, "geometry": f["geometry"]}
                        for f in wanted
                    ]
                }
            )
        size = min(int(params["resultRecordCount"]), self.max_per_page)
        rows = [{"attributes": f["attributes"]} for f in wanted[:size]]
        page: dict[str, Any] = {"features": rows}
        if len(wanted) > size:
            page["exceededTransferLimit"] = True
        return self._reply(page)

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        return super().get(url, params, **kw)


def connector(fake: GappyArcgis, **kw: Any) -> ArcgisConnector:
    config = ArcgisConfig(url=LAYER_URL, page_size=7, min_page_size=1, out_sr=4283, gappy=True, geometry_window=10)
    return ArcgisConnector(config, fake, log=lambda _m: None, **kw)


def table_of(fake: GappyArcgis) -> Any:
    c = connector(fake)
    return build_table(c.layer(), [p.body for p in c.pages()], [p.body for p in c.geometry_pages()])


def test_every_row_has_its_attributes_and_only_the_servable_ones_a_position() -> None:
    fake = GappyArcgis(40, broken=range(12, 33))
    table = table_of(fake)
    assert table.num_rows == 40 and table["objectid"].to_pylist() == list(range(1, 41))
    has = [x is not None for x in table["geometry_x"].to_pylist()]
    assert has == [not (12 <= i <= 32) for i in range(1, 41)]


def test_the_attribute_pass_asks_for_no_geometry_and_pages_by_object_id() -> None:
    fake = GappyArcgis(20, broken=range(0))
    list(connector(fake).pages())
    pages = [q for q in fake.queries if "resultRecordCount" in q]
    assert {q["returnGeometry"] for q in pages} == {"false"}
    assert [q["where"] for q in pages] == ["objectid>-1", "objectid>7", "objectid>14", "objectid>20"][: len(pages)]


def test_a_window_that_fails_as_a_whole_costs_five_probes_not_a_row_by_row_search() -> None:
    fake = GappyArcgis(30, broken=range(1, 31))
    assert [p for p in connector(fake).geometry_pages()] == []
    geometry = [q for q in fake.queries if q.get("returnGeometry") == "true"]
    assert len(geometry) <= 3 * (1 + 5)  # three windows of ten: the window, then its five probes


def test_a_row_that_never_had_a_position_is_not_given_one() -> None:
    table = table_of(GappyArcgis(15, broken=range(1, 16)))
    assert table["geometry_x"].null_count == 15 and table["geometry_y"].null_count == 15


def test_a_resumed_fetch_repeats_no_request(tmp_path: Any) -> None:
    fake = GappyArcgis(40, broken=range(12, 33))
    first = connector(fake)
    first.cache = DirPageCache(tmp_path)
    list(first.pages())
    list(first.geometry_pages())
    seen = len(fake.queries)
    again = connector(fake)
    again.cache = DirPageCache(tmp_path)
    list(again.pages())
    list(again.geometry_pages())
    assert [q for q in fake.queries[seen:] if q.get("returnGeometry")] == []  # ids only: pages and windows are cached


def test_a_geometry_window_naming_an_unknown_row_is_refused() -> None:
    fake = GappyArcgis(5, broken=range(0))
    c = connector(fake)
    bodies = [p.body for p in c.pages()]
    stray = json.dumps({"features": [{"attributes": {"objectid": 99}, "geometry": {"x": 1, "y": 2}}]}).encode()
    from minetl.core.errors import ChangedShapeError

    with pytest.raises(ChangedShapeError):
        build_table(c.layer(), bodies, [stray])
