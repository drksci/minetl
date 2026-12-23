"""The `wms` and `wmts` kinds, on capabilities documents written here: what their tables say, and that OWSLib, which
reads the stored document, sends nothing."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
import requests
import shapely

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.contracts import ErrorClass
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing.check import CheckResult, check
from minetl.landing.connector import ConnectorAdapter
from rebuild.serving import Served, parsed_from_store

pytestmark = pytest.mark.fast

URL = "https://x.test/tiles/service"
TEMPLATE = "https://x.test/tiles/{TileMatrixSet}/{TileMatrix}/{TileRow}/{TileCol}.png"


def _matrix(level: int) -> str:
    return (
        f"<TileMatrix><ows:Identifier>{level}</ows:Identifier><ScaleDenominator>{5e8 / 2**level}</ScaleDenominator>"
        "<TopLeftCorner>-20037508 20037508</TopLeftCorner><TileWidth>256</TileWidth><TileHeight>256</TileHeight>"
        f"<MatrixWidth>{2**level}</MatrixWidth><MatrixHeight>{2**level}</MatrixHeight></TileMatrix>"
    )


WMTS = (
    '<?xml version="1.0"?><Capabilities xmlns="http://www.opengis.net/wmts/1.0" '
    'xmlns:ows="http://www.opengis.net/ows/1.1" version="1.0.0">'
    "<ows:ServiceIdentification><ows:Title>Mines</ows:Title><ows:Fees>none</ows:Fees>"
    "<ows:AccessConstraints>attribution</ows:AccessConstraints></ows:ServiceIdentification>"
    "<Contents><Layer><ows:Title>Entries</ows:Title><ows:Identifier>entries</ows:Identifier>"
    "<ows:WGS84BoundingBox><ows:LowerCorner>-6 50</ows:LowerCorner><ows:UpperCorner>2 56</ows:UpperCorner>"
    '</ows:WGS84BoundingBox><Style isDefault="true"><ows:Identifier>default</ows:Identifier></Style>'
    "<Format>image/png</Format><TileMatrixSetLink><TileMatrixSet>web</TileMatrixSet></TileMatrixSetLink>"
    f'<ResourceURL format="image/png" resourceType="tile" template="{TEMPLATE}"/></Layer>'
    "<TileMatrixSet><ows:Identifier>web</ows:Identifier><ows:SupportedCRS>urn:ogc:def:crs:EPSG::3857"
    f"</ows:SupportedCRS>{_matrix(0)}{_matrix(1)}{_matrix(2)}</TileMatrixSet></Contents></Capabilities>"
).encode()

_DRAW = (
    "<Capability><Request><GetMap><Format>image/png</Format><DCPType><HTTP><Get>"
    '<OnlineResource xlink:href="https://x.test/wms?"/></Get></HTTP></DCPType></GetMap></Request>'
)


def _wms(version: str) -> bytes:
    """A service of one named layer in a group, in the two spellings of the versions."""
    if version == "1.3.0":
        root, space, crs = "WMS_Capabilities", ' xmlns="http://www.opengis.net/wms"', "CRS"
        box = (
            "<EX_GeographicBoundingBox><westBoundLongitude>4</westBoundLongitude>"
            "<eastBoundLongitude>31</eastBoundLongitude><southBoundLatitude>58</southBoundLatitude>"
            "<northBoundLatitude>71</northBoundLatitude></EX_GeographicBoundingBox>"
        )
    else:
        root, space, crs = "WMT_MS_Capabilities", "", "SRS"
        box = '<LatLonBoundingBox minx="4" miny="58" maxx="31" maxy="71"/>'
    return (
        f'<?xml version="1.0"?><{root}{space} xmlns:xlink="http://www.w3.org/1999/xlink" version="{version}">'
        "<Service><Name>WMS</Name><Title>Sites</Title><Fees>no charge</Fees></Service>"
        f"{_DRAW}<Layer><Title>All</Title><{crs}>EPSG:4326</{crs}><{crs}>EPSG:25833</{crs}>"
        f"<Layer><Name>sites</Name><Title>Sites</Title>{box}<Style><Name>point</Name><Title>Point</Title></Style>"
        f"</Layer></Layer></Capability></{root}>"
    ).encode()


BODIES = {"wmts": WMTS, "wms": _wms("1.3.0")}


def make(kind: str, http: object, *layers: str) -> ConnectorAdapter:
    spec = ConnectorSpec(source_id=f"xx_test_{kind}", kind=kind, url=URL, options={"layers": list(layers)})

    def build(client: HttpClient) -> Any:
        return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

    return ConnectorAdapter(spec.source_id, build, cast("HttpClient", http))


def tables(kind: str, body: bytes, folder: Path) -> Mapping[str, pa.Table]:
    return parsed_from_store(make(kind, Served(body)), make(kind, Served(b"")), folder)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*_: Any, **__: Any) -> None:
        raise AssertionError("a request of its own was sent")

    monkeypatch.setattr(requests.sessions.Session, "request", refused)
    monkeypatch.setattr(socket.socket, "connect", refused)


def test_a_tile_service_gives_its_template_and_a_row_a_zoom_level(tmp_path: Path) -> None:
    found = tables("wmts", WMTS, tmp_path)
    (layer,) = found["layers"].to_pylist()
    assert (layer["name"], layer["addresses"], layer["tile_matrix_sets"]) == ("entries", [TEMPLATE], ["web"])
    assert (layer["formats"], layer["styles"], layer["access_constraints"]) == (
        ["image/png"],
        ["default"],
        "attribution",
    )
    assert shapely.from_wkb(layer["geometry_wkb"]).bounds == (-6, 50, 2, 56)
    matrices = found["tile_matrices"]
    assert matrices.column("tile_matrix").to_pylist() == ["0", "1", "2"]
    assert matrices.column("matrix_width").to_pylist() == [1, 2, 4]


@pytest.mark.parametrize("version", ["1.1.1", "1.3.0"])
def test_a_map_service_gives_its_named_layers_in_both_versions(version: str, tmp_path: Path) -> None:
    (layer,) = tables("wms", _wms(version), tmp_path)["layers"].to_pylist()
    assert (layer["name"], layer["addresses"], layer["crs"]) == (
        "sites",
        ["https://x.test/wms?"],
        ["EPSG:25833", "EPSG:4326"],
    )
    assert (layer["styles"], layer["fees"]) == (["point"], "no charge")
    assert shapely.from_wkb(layer["geometry_wkb"]).bounds == (4, 58, 31, 71)


@pytest.mark.parametrize("kind", BODIES)
def test_a_layer_the_service_no_longer_lists_is_a_changed_shape_that_names_it(kind: str) -> None:
    result: CheckResult = asyncio.run(check(make(kind, Served(BODIES[kind]), "gone")))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "'gone'" in result.detail


@pytest.mark.parametrize("body", [b"<html></html>", b"not xml", b"<ServiceExceptionReport/>"])
@pytest.mark.parametrize("kind", BODIES)
def test_an_answer_that_is_no_capabilities_is_a_changed_shape(kind: str, body: bytes) -> None:
    result = asyncio.run(check(make(kind, Served(body))))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value, result


@pytest.mark.parametrize(
    ("kind", "url", "asked"),
    [
        ("wmts", "https://x.test/a/WMTSCapabilities.xml", "https://x.test/a/WMTSCapabilities.xml"),
        ("wms", "https://x.test/s?request=GetCapabilities&service=WMS", None),
        (
            "wms",
            "https://x.test/WmsServer",
            "https://x.test/WmsServer?service=WMS&request=GetCapabilities&version=1.3.0",
        ),
    ],
)
def test_the_capabilities_are_asked_for_at_the_entrys_address(kind: str, url: str, asked: str | None) -> None:
    sent: list[str] = []

    class Asked(Served):
        def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
            sent.append(url)
            return super().get(url, params, **kw)

    spec = ConnectorSpec(source_id="xx_test_a", kind=kind, url=url)
    adapter = ConnectorAdapter(
        spec.source_id,
        lambda http: registry.build(spec, ConnectorContext(http=http, staging=None)),  # type: ignore[arg-type]
        cast("HttpClient", Asked(BODIES[kind])),
    )
    assert asyncio.run(check(adapter)).is_ok
    assert set(sent) == {asked or url}
