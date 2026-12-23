"""The wfs connector on a GML-only service: a hand-made collection through the adapter contract."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# (shapely and pyarrow ship partial types)
import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import shapely
from test_minetl_wfs import URL

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec, Page
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter

SOURCE = "xx_test_gml"
FORMAT = "text/xml; subtype=gml/3.2.1"
SRS = "urn:ogc:def:crs:EPSG::4326"


def point(lat: str, lon: str, srs: str = SRS) -> str:
    return f'<gml:Point srsName="{srs}"><gml:pos>{lat} {lon}</gml:pos></gml:Point>'


def member(n: int, body: str, geometry: str) -> str:
    return f'<wfs:member><ms:mine gml:id="mine.{n}">{body}<ms:geom>{geometry}</ms:geom></ms:mine></wfs:member>'


def collection(members: list[str], matched: int) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection xmlns:ms="http://example.test/ms" '
        'xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" '
        f'numberMatched="{matched}" numberReturned="{len(members)}">{"".join(members)}</wfs:FeatureCollection>'
    ).encode()


MEMBERS = [
    member(2, "<ms:code>007</ms:code><ms:area>1.500</ms:area><ms:ore>tin</ms:ore>", point("70.5", "-50.25")),
    member(1, "<ms:code></ms:code><ms:area>12345678901234567890</ms:area>", point("abc", "-50")),
    member(3, "<ms:code>5</ms:code><ms:ore>tin</ms:ore><ms:ore>zinc</ms:ore>", point("71", "-51")),
]


class Served:
    def __init__(self, members: list[str] = MEMBERS) -> None:
        self.members = members
        self.requests: list[dict[str, Any]] = []

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        p = dict(params or {})
        self.requests.append(p)
        if p.get("resultType") == "hits":
            return HttpResponse(200, {}, collection([], len(self.members)))
        start, count = int(p["startIndex"]), int(p["count"])
        return HttpResponse(200, {}, collection(self.members[start : start + count], len(self.members)))


class Down:
    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


def build(http: object, crs: str = "EPSG:4326") -> Connector:
    spec = ConnectorSpec(
        source_id=SOURCE,
        kind="wfs",
        url=URL,
        crs=crs,
        options={"type_name": "ms:mine", "page_size": 2, "min_page_size": 1, "output_format": FORMAT},
    )
    return registry.build(spec, ConnectorContext(http=cast("HttpClient", http), staging=None))  # type: ignore[arg-type]


def adapter(fake: object) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, build, cast("HttpClient", fake))


def test_gml_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(Served()), lambda: adapter(Down()), tmp_path, expect_columns=("code", "geometry_wkb")
        )
    )


def test_pages_are_kept_as_served_and_values_stay_the_text_served() -> None:
    fake = Served()
    connector = build(fake)
    pages = list(connector.pages())
    assert [p.body for p in pages] == [collection(MEMBERS[:2], 3), collection(MEMBERS[2:], 3)]
    assert {r["outputFormat"] for r in fake.requests} == {FORMAT}
    table = connector.decode(pages)["data"]
    assert table["feature_id"].to_pylist() == ["mine.1", "mine.2", "mine.3"]
    assert table["code"].to_pylist() == [None, "007", "5"]
    assert table["area"].to_pylist() == ["12345678901234567890", "1.500", None]
    assert table["ore"].to_pylist() == [None, ["tin"], ["tin", "zinc"]]


def test_names_taken_twice_and_xml_attributes_are_kept() -> None:
    body = (
        "<ms:name>outer</ms:name><ms:zone><ms:name>inner</ms:name></ms:zone>"
        '<ms:use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="urn:x"/>'
    )
    connector = build(Served([member(1, body, point("70", "-50"))]))
    row = connector.decode(list(connector.pages()))["data"].to_pylist()[0]
    assert (row["name"], row["zone.name"], row["use_href"]) == ("outer", "inner", "urn:x")


def test_a_coordinate_that_is_not_a_number_is_null_with_the_reason() -> None:
    connector = build(Served())
    table = connector.decode(list(connector.pages()))["data"]
    assert table["geometry_error"].to_pylist() == ["a coordinate is not a number", None, None]
    wkb = table["geometry_wkb"].to_pylist()
    assert wkb[0] is None and wkb[1] == bytes(shapely.to_wkb(shapely.Point(-50.25, 70.5), byte_order=1))


def test_a_property_named_gml_id_is_kept_beside_the_feature_id() -> None:
    connector = build(Served([member(7, "<ms:gml_id>served.1</ms:gml_id>", point("70", "-50"))]))
    table = connector.decode(list(connector.pages()))["data"]
    assert (table["feature_id"].to_pylist(), table["gml_id"].to_pylist()) == (["mine.7"], ["served.1"])


def test_features_without_an_id_are_kept_in_order_and_the_table_has_no_row_key() -> None:
    members = [
        member(n, f"<ms:gml_id>served.{n}</ms:gml_id>", point("70", "-50")).replace(f' gml:id="mine.{n}"', "")
        for n in (2, 1)
    ]
    connector = build(Served(members))
    table = connector.decode(list(connector.pages()))["data"]
    assert table["feature_id"].to_pylist() == [None, None]
    assert table["gml_id"].to_pylist() == ["served.2", "served.1"]
    assert connector.row_key("data") is None


def test_gml_in_another_crs_is_refused() -> None:
    connector = build(Served(), crs="EPSG:25833")
    with pytest.raises(ChangedShapeError, match="EPSG::4326"):
        connector.decode(list(connector.pages()))


def test_an_exception_report_is_refused() -> None:
    connector = build(Served())
    with pytest.raises(ChangedShapeError):
        connector.decode([Page(index=0, body=b"<ows:ExceptionReport xmlns:ows='x'/>", media_type="")])
