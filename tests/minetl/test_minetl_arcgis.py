"""The arcgis connector against a fake layer: paging, ordering, probing, resuming, halving, typed errors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from fakes import FakeArcgis, make_connector, recorded_features, transient

from minetl.connectors.arcgis_layer import LayerInfo
from minetl.connectors.pagecache import DirPageCache
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError

connector = make_connector


def test_pages_come_in_offset_order_as_served() -> None:
    fake = FakeArcgis()
    pages = list(connector(fake).pages())
    assert [p.index for p in pages] == [0, 1, 2]
    assert fake.page_calls == [(0, 2), (2, 2), (4, 2)]
    assert [f["attributes"]["objectid"] for p in pages for f in json.loads(p.body)["features"]] == [
        f["attributes"]["objectid"] for f in recorded_features()
    ]
    assert all(p.media_type == "application/json" for p in pages)


def test_the_query_orders_by_the_object_id_and_asks_for_the_catalogue_crs() -> None:
    seen: list[dict[str, Any]] = []
    fake = FakeArcgis()
    original = fake.get

    def spy(url: str, params: Any = None, **kw: Any) -> Any:
        if params and "resultOffset" in params:
            seen.append(dict(params))
        return original(url, params, **kw)

    fake.get = spy  # type: ignore[method-assign]
    list(connector(fake).pages())
    assert {p["orderByFields"] for p in seen} == {"objectid"} and {p["outSR"] for p in seen} == {4283}
    assert {p["where"] for p in seen} == {"1=1"} and {p["f"] for p in seen} == {"json"}


def _page_params(**options: Any) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []
    fake = FakeArcgis()
    original = fake.get

    def spy(url: str, params: Any = None, **kw: Any) -> Any:
        if params and "resultOffset" in params:
            seen.append(dict(params))
        return original(url, params, **kw)

    fake.get = spy  # type: ignore[method-assign]
    list(connector(fake, **options).pages())
    return seen


def test_max_allowable_offset_is_sent_on_feature_pages_only_when_set() -> None:
    with_offset = _page_params(max_allowable_offset=0.0001)
    assert with_offset and {p["maxAllowableOffset"] for p in with_offset} == {"0.0001"}
    without = _page_params()
    assert without and all("maxAllowableOffset" not in p for p in without)


def test_a_server_limit_below_the_page_size_is_followed_by_what_arrived() -> None:
    fake = FakeArcgis()
    fake.max_per_page = 1
    pages = list(connector(fake, page_size=4).pages())
    assert len(pages) == 6 and [o for o, _ in fake.page_calls] == [0, 1, 2, 3, 4, 5]


def test_count_and_probe() -> None:
    fake = FakeArcgis()
    c = connector(fake)
    probe = c.probe()
    assert c.count() == 6 and probe.fingerprint is not None and probe.fingerprint.endswith("count=6")
    assert probe.strong is False
    assert connector(FakeArcgis()).probe() == probe, "equal layers give equal fingerprints"


def test_a_layer_with_an_edit_date_is_a_strong_probe() -> None:
    fake = FakeArcgis()
    fake.layer["editingInfo"] = {"lastEditDate": 1_766_000_000_000}
    probe = connector(fake).probe()
    assert probe.strong and probe.modified_at is not None and probe.modified_at.year == 2025


def test_the_probe_is_a_conditional_request_when_an_etag_is_known() -> None:
    fake = FakeArcgis()
    first = connector(fake)
    first.probe()
    second = connector(fake, known_etag=first.state["etags"]["data"], known_digest=first.state["digests"]["data"])
    again = second.probe()
    assert fake.not_modified == 1, "the second probe must have been answered 304"
    assert again.fingerprint == first.probe().fingerprint


def test_a_changed_field_list_changes_the_fingerprint() -> None:
    fake = FakeArcgis()
    before = connector(fake).probe().fingerprint
    fake.layer["fields"] = fake.layer["fields"][:-1]
    assert connector(fake).probe().fingerprint != before


def test_a_page_that_keeps_failing_is_halved_and_paging_resumes() -> None:
    fake = FakeArcgis()
    fake.fail_pages = [transient(), transient()]
    pages = list(connector(fake, page_size=4).pages())
    assert fake.page_calls == [(0, 4), (0, 2), (0, 1), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1)]
    assert sum(len(json.loads(p.body)["features"]) for p in pages) == 6


def test_halving_stops_at_the_minimum_and_raises_transient() -> None:
    fake = FakeArcgis()
    fake.fail_pages = [transient() for _ in range(10)]
    with pytest.raises(TransientError):
        list(connector(fake, page_size=2, min_page_size=2).pages())


def test_a_resumed_fetch_reads_cached_pages_first(tmp_path: Path) -> None:
    cache = DirPageCache(tmp_path / "partial")
    fake = FakeArcgis()
    gen = connector(fake, cache=cache).pages()
    next(gen)
    next(gen)  # two pages received, then the process dies
    fake.calls.clear()
    pages = list(connector(fake, cache=cache).pages())
    assert len(pages) == 3 and fake.page_calls == [(4, 2)], "only the missing page is requested"


def test_a_cached_page_older_than_the_limit_is_not_used(tmp_path: Path) -> None:
    now = [1000.0]
    cache = DirPageCache(tmp_path / "p", max_age=60, now=lambda: now[0])
    cache.put("k", b"x")
    import os

    os.utime(tmp_path / "p" / "k", (1000.0, 1000.0))
    assert cache.get("k") == b"x"
    now[0] = 1100.0
    assert cache.get("k") is None
    cache.clear()
    assert not (tmp_path / "p").exists()


@pytest.mark.parametrize(
    ("code", "error"), [(500, TransientError), (504, TransientError), (499, RefusedError), (400, ChangedShapeError)]
)
def test_an_error_body_served_with_status_200_is_typed(code: int, error: type[Exception]) -> None:
    fake = FakeArcgis()
    original = fake.get

    def broken(url: str, params: Any = None, **kw: Any) -> Any:
        reply = original(url, params, **kw)
        if params and "resultOffset" in params:
            return type(reply)(200, {}, json.dumps({"error": {"code": code, "message": "nope"}}).encode())
        return reply

    fake.get = broken  # type: ignore[method-assign]
    with pytest.raises(error):
        list(connector(fake, min_page_size=2).pages())


def test_a_body_that_is_not_json_is_transient() -> None:
    fake = FakeArcgis()
    original = fake.get

    def html(url: str, params: Any = None, **kw: Any) -> Any:
        reply = original(url, params, **kw)
        return type(reply)(200, {}, b"<html>proxy error</html>") if params and "resultOffset" in params else reply

    fake.get = html  # type: ignore[method-assign]
    with pytest.raises(TransientError):
        list(connector(fake, min_page_size=2).pages())


def test_layer_metadata_without_one_object_id_field_is_a_changed_shape() -> None:
    with pytest.raises(ChangedShapeError):
        LayerInfo.parse(json.dumps({"fields": [{"name": "a", "type": "esriFieldTypeString"}]}).encode(), None)
    with pytest.raises(ChangedShapeError):
        LayerInfo.parse(b'{"nofields": 1}', None)


def test_a_layer_that_cannot_page_is_read_whole_by_object_id_without_paging_parameters() -> None:
    fake = FakeArcgis()
    fake.layer["advancedQueryCapabilities"] = {"supportsPagination": False}
    fake.layer["maxRecordCount"] = 4
    rows = {f["attributes"]["objectid"]: f for f in fake.features}
    asked: list[list[int]] = []
    original = fake.get

    def unpaged(url: str, params: Any = None, **kw: Any) -> Any:
        if params and params.get("returnIdsOnly"):
            return fake._reply({"objectIds": list(rows)[::-1]})  # pyright: ignore[reportPrivateUsage]
        if params and "objectIds" in params:
            assert not {"resultOffset", "resultRecordCount"} & set(params)
            asked.append([int(i) for i in params["objectIds"].split(",")])
            return fake._reply({"features": [rows[i] for i in asked[-1]][: served[0]]})  # pyright: ignore[reportPrivateUsage]
        return original(url, params, **kw)

    fake.get = unpaged  # type: ignore[method-assign]
    served = [4]
    assert len(list(connector(fake).pages())) == 2
    assert [len(c) for c in asked] == [4, 2] and [i for c in asked for i in c] == sorted(rows)
    served = [3]  # the server cuts an answer short
    with pytest.raises(ChangedShapeError):
        list(connector(fake).pages())


@pytest.mark.parametrize(
    ("oid", "orders"),
    [("objectid", ["objectid"] * 3), ("SHAPE_FID", ["objectid", "SHAPE_FID", "SHAPE_FID", "SHAPE_FID"])],
)
def test_a_layer_is_ordered_by_its_object_id_only_when_it_refuses_the_default(oid: str, orders: list[str]) -> None:
    asked: list[str] = []
    fake = FakeArcgis()
    fake.layer = {**fake.layer, "objectIdField": oid}
    fields = cast("list[dict[str, Any]]", fake.layer["fields"])
    fake.layer["fields"] = [{**f, "name": oid} if f["type"] == "esriFieldTypeOID" else f for f in fields]
    original = fake.get

    def strict(url: str, params: Any = None, **kw: Any) -> Any:
        if params and "resultOffset" in params:
            asked.append(params["orderByFields"])
            if params["orderByFields"] != oid:
                return fake._reply({"error": {"code": 400, "message": "Invalid or missing input parameters."}}, {})  # pyright: ignore[reportPrivateUsage]
        return original(url, params, **kw)

    fake.get = strict  # type: ignore[method-assign]
    assert len(list(connector(fake).pages())) == 3 and asked == orders
