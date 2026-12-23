"""The `file` connector's KML format: a hand-made document through the adapter contract."""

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
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter

SOURCE = "xx_test_kml"
BODY = b"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Schema name="S" id="S"><SimpleField type="int" name="depth"/></Schema>
<Folder><name>Gold</name>
<Placemark id="p1"><name>One</name><description><![CDATA[<b>old</b> shaft]]></description><styleUrl>#a</styleUrl>
<ExtendedData><Data name="code"><value>007</value></Data><Data name="name"><value>other</value></Data></ExtendedData>
<Point><coordinates>-80.5,45,0</coordinates></Point></Placemark>
<Placemark><name>Two</name><ExtendedData><SchemaData schemaUrl="#S"><SimpleData name="depth">deep</SimpleData>
</SchemaData></ExtendedData>
<Polygon><outerBoundaryIs><LinearRing><coordinates>0,0 1,0 1,1</coordinates></LinearRing></outerBoundaryIs></Polygon>
</Placemark></Folder>
</Document></kml>"""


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


def build(http: object, crs: str = "EPSG:4326") -> Connector:
    spec = ConnectorSpec(source_id=SOURCE, kind="file", url=URL, crs=crs, options={"format": "kml"})
    return registry.build(spec, ConnectorContext(http=cast("HttpClient", http), staging=None))  # type: ignore[arg-type]


def adapter(fake: object) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, build, cast("HttpClient", fake))


def test_kml_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(Served(BODY)), lambda: adapter(Down()), tmp_path, expect_columns=("name", "geometry_wkb")
        )
    )


def test_every_value_is_the_text_served_and_a_bad_ring_is_null_with_the_reason() -> None:
    connector = build(Served(BODY))
    table = connector.decode(list(connector.pages()))["data"]
    rows = table.to_pylist()
    assert [r["feature_id"] for r in rows] == ["p1", None]
    assert [r["folder"] for r in rows] == ["Gold", "Gold"]
    assert rows[0]["description"] == "<b>old</b> shaft"
    assert (rows[0]["code"], rows[0]["name"], rows[0]["extended_name"]) == ("007", "One", "other")
    assert rows[1]["depth"] == "deep"
    assert shapely.from_wkb(rows[0]["geometry_wkb"]).equals(shapely.Point(-80.5, 45))
    assert rows[1]["geometry_wkb"] is None
    assert [r["geometry_error"] for r in rows] == [None, "a ring is under four points or not closed"]


def test_an_entry_in_another_crs_is_refused() -> None:
    connector = build(Served(BODY), crs="EPSG:3857")
    with pytest.raises(ChangedShapeError, match="EPSG:4326"):
        connector.decode(list(connector.pages()))
