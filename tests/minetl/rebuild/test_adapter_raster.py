"""The `arcgis_image` and `cog_grid` kinds read by reference, on answers written here: only the listing is asked for."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
import shapely

from minetl.contracts import ErrorClass
from minetl.landing.check import check
from rebuild.serving import CELLS, GRID, IMAGES, TILE, Images, Served, adapter, parsed_from_store, source_spec

pytestmark = pytest.mark.fast


def table(kind: str, url: str, http: object, folder: Path, **options: Any) -> pa.Table:
    spec = source_spec(kind, url, **options)
    lands, parses = adapter(spec, http), adapter(spec, Served(b""))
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
    result = asyncio.run(check(adapter(source_spec("arcgis_image", IMAGES), Images(drop=1))))
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "too few" in result.detail


def test_a_grid_of_a_hundred_cells_gives_each_its_file_and_footprint(tmp_path: Path) -> None:
    rows = table("cog_grid", GRID, Served(CELLS), tmp_path, tile=TILE, tile_list="cells.txt")
    assert rows.num_rows == 100
    (row,) = rows.slice(0, 1).to_pylist()
    assert (row["name"], row["url"]) == ("Cell_S01_E140", f"{GRID}/Cell_S01_E140/Cell_S01_E140.tif")
    assert shapely.from_wkb(row["geometry_wkb"]).bounds == (140, -1, 141, 0)


def test_a_line_that_is_no_cell_of_the_pattern_is_a_changed_shape() -> None:
    result = asyncio.run(
        check(adapter(source_spec("cog_grid", GRID, tile=TILE, tile_list="cells.txt"), Served(b"index.html\n")))
    )
    assert result.error_class == ErrorClass.CHANGED_SHAPE.value and "index.html" in result.detail


def test_a_grid_whose_entry_names_no_list_says_which_option_is_unset() -> None:
    result = asyncio.run(check(adapter(source_spec("cog_grid", GRID, tile=TILE), Served(CELLS))))
    assert result.error_class == ErrorClass.INVALID.value and "options.tile_list" in result.detail
