"""The ogc_api connector through the adapter contract, over a fake OGC API with two collections."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from minetl.connectors.ports import Connector
from minetl.core.errors import ChangedShapeError, OptionsError
from minetl.harness.adapter_contract import assert_adapter_contract
from rebuild.serving import API_ROOT as ROOT
from rebuild.serving import CASES, ROWS, Down, FakeApi, adapter, connector, source_spec


def make(http: object, *, crs: str | None = None, limit: int | None = None) -> Connector:
    spec = source_spec("ogc_api", ROOT, crs, collections=list(ROWS), page_size=2)
    return connector(spec, http, limit=limit)


def test_the_ogc_api_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    case = CASES["ogc_api"]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(case.spec, case.serve()),
            lambda: adapter(case.spec, Down()),
            tmp_path,
            expect_columns=(case.column,),
        )
    )


def test_every_next_link_is_followed_and_each_collection_is_a_table() -> None:
    fake = FakeApi()
    reading = make(fake)
    expected = reading.decode(list(reading.pages()))
    assert fake.asked == ["points?limit=2&offset=0", "points?limit=2&offset=2", "areas?limit=2&offset=0"]
    assert {n: t.num_rows for n, t in expected.items()} == {"points": 3, "areas": 1}
    assert expected["points"]["feature_id"].to_pylist() == ["1", "2", "3"]
    assert reading.count() == 4


def test_a_sample_stops_after_one_page_of_each_collection() -> None:
    fake = FakeApi()
    assert {p.table for p in make(fake, limit=1).pages()} == set(ROWS)
    assert fake.asked == ["points?limit=2&offset=0", "areas?limit=2&offset=0"]


def test_a_next_link_to_another_host_is_refused() -> None:
    with pytest.raises(ChangedShapeError, match="another host"):
        list(make(FakeApi(next_host="https://elsewhere.test/api")).pages())


def test_a_crs_the_service_would_swap_is_refused() -> None:
    with pytest.raises(OptionsError):
        make(FakeApi(), crs="EPSG:4258")


def test_a_feature_without_an_id_is_kept_and_its_table_has_no_row_key() -> None:
    reading = make(FakeApi())
    pages = list(reading.pages())
    body = json.loads(pages[-1].body)
    del body["features"][0]["id"]
    pages[-1] = pages[-1].model_copy(update={"body": json.dumps(body).encode()})
    tables = reading.decode(pages)
    assert tables["areas"]["feature_id"].to_pylist() == [None] and tables["areas"].num_rows == 1
    assert reading.row_key("areas") is None and reading.row_key("points") == "feature_id"
