"""The `arcgis_image` and `cog_grid` kinds read by reference, on answers written here: only the listing is asked for."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
import shapely

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.contracts import ErrorClass
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing.check import check
from minetl.landing.connector import ConnectorAdapter
from rebuild.serving import Served, parsed_from_store

pytestmark = pytest.mark.fast

IMAGES = "https://x.test/Elevation/ImageServer"
GRID = "https://x.test/dem"
TILE = "Cell_{ns}{lat:02d}_{ew}{lon:03d}/Cell_{ns}{lat:02d}_{ew}{lon:03d}.tif"
CELLS = "".join(f"Cell_S{lat:02d}_E{lon:03d}\n" for lat in range(1, 11) for lon in range(140, 150)).encode()


class Images:
    """An image service of 150 dated items, or of none with a catalogue (`capabilities`)."""

    def __init__(self, capabilities: str = "Image,Catalog", drop: int = 0) -> None:
        self.capabilities, self.drop = capabilities, drop
        self.asked: list[str] = []

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        query = dict(params or {})
        self.asked.append(url)
        if url == IMAGES:
            answer: dict[str, Any] = {
                "name": "Elevation",
                "pixelType": "F32",
                "pixelSizeX": 0.5,
                "bandCount": 1,
                "maxImageWidth": 4000,
                "maxImageHeight": 4000,
                "maxRecordCount": 1000,
                "capabilities": self.capabilities,
                "extent": {"xmin": 0, "ymin": 0, "xmax": 10, "ymax": 5, "spatialReference": {"latestWkid": 3857}},
                "fields": [
                    {"name": "OBJECTID", "type": "esriFieldTypeOID"},
                    {"name": "captureend", "type": "esriFieldTypeDate"},
                    {"name": "res_value", "type": "esriFieldTypeDouble"},
                ],
            }
        elif query.get("returnIdsOnly"):
            answer = {"objectIds": list(range(1, 151))}
        else:
            assert url == f"{IMAGES}/query", "something other than the listing was asked for"
            ids = [int(i) for i in str(query["objectIds"]).split(",")][self.drop :]
            ring = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
            answer = {
                "features": [
                    {
                        "attributes": {"OBJECTID": i, "captureend": 1_600_000_000_000, "res_value": 1.0},
                        "geometry": {"rings": [ring]},
                    }
                    for i in ids
                ]
            }
        return HttpResponse(200, {}, json.dumps(answer).encode())


def make(kind: str, url: str, http: object, **options: Any) -> ConnectorAdapter:
    spec = ConnectorSpec(source_id=f"xx_test_{kind}", kind=kind, url=url, options=options)

    def build(client: HttpClient) -> Any:
        return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

    return ConnectorAdapter(spec.source_id, build, cast("HttpClient", http))


def table(kind: str, url: str, http: object, folder: Path, **options: Any) -> pa.Table:
    lands, parses = make(kind, url, http, **options), make(kind, url, Served(b""), **options)
    return parsed_from_store(lands, parses, folder)["data"]


def test_a_service_with_a_catalogue_gives_a_row_an_item_with_its_footprint_and_address(tmp_path: Path) -> None:
    service = Images()
    rows = table("arcgis_image", IMAGES, service, tmp_path)
    assert rows.num_rows == 150 and service.asked.count(f"{IMAGES}/query") == 3  # the ids, then two chunks
    first = rows.slice(0, 1).to_pylist()[0]
    assert (first["url"], first["res_value"], first["captureend"].year) == (f"{IMAGES}/1", 1.0, 2020)
    assert shapely.from_wkb(first["geometry_wkb"]).bounds == (0, 0, 1, 1)


@pytest.mark.parametrize(
    ("capabilities", "options"), [("Image", {}), ("Image,Catalog", {"catalogue": "none"})], ids=["none", "unused"]
)
def test_a_service_without_a_catalogue_gives_one_row_the_service(
    capabilities: str, options: dict[str, str], tmp_path: Path
) -> None:
    (row,) = table("arcgis_image", IMAGES, Images(capabilities), tmp_path, **options).to_pylist()
    assert (row["url"], row["pixel_type"], row["cell_size"], row["wkid"]) == (IMAGES, "F32", 0.5, 3857)
    assert shapely.from_wkb(row["geometry_wkb"]).bounds == (0, 0, 10, 5)


def test_a_chunk_that_is_short_of_an_item_is_a_changed_shape() -> None:
    result = asyncio.run(check(make("arcgis_image", IMAGES, Images(drop=1))))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "too few" in result.detail


def test_a_grid_of_a_hundred_cells_gives_each_its_file_and_footprint(tmp_path: Path) -> None:
    rows = table("cog_grid", GRID, Served(CELLS), tmp_path, tile=TILE, tile_list="cells.txt")
    assert rows.num_rows == 100
    (row,) = rows.slice(0, 1).to_pylist()
    assert (row["name"], row["url"]) == ("Cell_S01_E140", f"{GRID}/Cell_S01_E140/Cell_S01_E140.tif")
    assert shapely.from_wkb(row["geometry_wkb"]).bounds == (140, -1, 141, 0)


def test_a_line_that_is_no_cell_of_the_pattern_is_a_changed_shape() -> None:
    result = asyncio.run(check(make("cog_grid", GRID, Served(b"index.html\n"), tile=TILE, tile_list="cells.txt")))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "index.html" in result.detail


def test_a_grid_whose_entry_names_no_list_says_which_option_is_unset() -> None:
    result = asyncio.run(check(make("cog_grid", GRID, Served(CELLS), tile=TILE)))
    assert result.error_class == ErrorClass.INVALID.value and "options.tile_list" in result.detail
