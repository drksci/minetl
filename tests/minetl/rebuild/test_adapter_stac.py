"""The `stac` kind on a catalogue written here: what it follows, what it stores and what its table says."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
import shapely

from minetl.contracts import ErrorClass
from minetl.landing.check import check
from minetl.landing.connector import ConnectorAdapter
from rebuild.serving import CHILDREN, Releases, adapter, parsed_from_store, source_spec
from rebuild.serving import STAC_ROOT as ROOT

pytestmark = pytest.mark.fast


def make(http: object, children: list[str] = CHILDREN) -> ConnectorAdapter:
    return adapter(source_spec("stac", ROOT, children=children), http)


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
