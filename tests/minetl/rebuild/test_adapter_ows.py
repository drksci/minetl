"""The `wms` and `wmts` kinds, on capabilities documents written in `serving`: what their tables say, and that
OWSLib, which reads the stored document, sends nothing."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
import shapely

from minetl.connectors.ports import ConnectorSpec
from minetl.contracts import ErrorClass
from minetl.core.http import HttpResponse
from minetl.landing.check import CheckResult, check
from rebuild.serving import CAPABILITIES as BODIES
from rebuild.serving import TEMPLATE, WMTS, Served, adapter, no_network, parsed_from_store, source_spec, wms_document

pytestmark = [pytest.mark.fast, pytest.mark.usefixtures(no_network.__name__)]

URL = "https://x.test/tiles/service"


def entry(kind: str, *layers: str, url: str = URL) -> ConnectorSpec:
    return source_spec(kind, url, layers=list(layers))


def tables(kind: str, body: bytes, folder: Path) -> Mapping[str, pa.Table]:
    return parsed_from_store(adapter(entry(kind), Served(body)), adapter(entry(kind), Served(b"")), folder)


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
    (layer,) = tables("wms", wms_document(version), tmp_path)["layers"].to_pylist()
    assert (layer["name"], layer["addresses"], layer["crs"]) == (
        "sites",
        ["https://x.test/wms?"],
        ["EPSG:25833", "EPSG:4326"],
    )
    assert (layer["styles"], layer["fees"]) == (["point"], "no charge")
    assert shapely.from_wkb(layer["geometry_wkb"]).bounds == (4, 58, 31, 71)


@pytest.mark.parametrize("kind", BODIES)
def test_a_layer_the_service_no_longer_lists_is_a_changed_shape_that_names_it(kind: str) -> None:
    result: CheckResult = asyncio.run(check(adapter(entry(kind, "gone"), Served(BODIES[kind]))))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "'gone'" in result.detail


@pytest.mark.parametrize("body", [b"<html></html>", b"not xml", b"<ServiceExceptionReport/>"])
@pytest.mark.parametrize("kind", BODIES)
def test_an_answer_that_is_no_capabilities_is_a_changed_shape(kind: str, body: bytes) -> None:
    result = asyncio.run(check(adapter(entry(kind), Served(body))))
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

    spec = source_spec(kind, url)
    assert asyncio.run(check(adapter(spec, Asked(BODIES[kind])))).is_ok
    assert set(sent) == {asked or url}
