"""Landing over the fake ArcGIS layer: the adapter contract, and the new decode against the connector's own."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeArcgis, make_connector, transient

from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import AUX, ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Backoff, request_key
from minetl.store.files import FsFiles

SOURCE = "au_qld_minocc"


def adapter(fake: Any) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda http: make_connector(http), fake)


class Down(FakeArcgis):
    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        raise transient()


def test_the_arcgis_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(FakeArcgis()), lambda: adapter(Down()), tmp_path, expect_columns=("objectid",)
        )
    )


def test_stored_bodies_decode_to_what_the_connector_decodes(tmp_path: Path) -> None:
    connector = make_connector(FakeArcgis())
    expected = connector.decode(list(connector.pages()))

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(FakeArcgis()), raw)
        bodies = [(u, await raw.open(SOURCE, u.sha256, u.ext)) for u in snapshot.stored]
        return snapshot, adapter(Down()).parse(bodies)

    snapshot, tables = asyncio.run(go())
    assert [u.part for u in snapshot.units].count("rows") == 3
    assert any(u.part == AUX for u in snapshot.units), "the layer's metadata is kept, so decoding needs no network"
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)


def test_a_changed_page_gives_a_new_snapshot_whose_parent_is_the_last(tmp_path: Path) -> None:
    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        one = await land(adapter(FakeArcgis()), raw)
        changed = FakeArcgis()
        changed.features[0] = {**changed.features[0], "attributes": {**changed.features[0]["attributes"], "x": 1}}
        two = await land(adapter(changed), raw)
        return one, two

    one, two = asyncio.run(go())
    assert two.snapshot_id != one.snapshot_id and two.parent == one.snapshot_id
    statuses = {u.unit_id.rsplit(":", 1)[1]: u.status for u in two.units if u.part == "rows"}
    assert statuses == {"rows-000000": "landed", "rows-000001": "unchanged", "rows-000002": "unchanged"}


def test_backoff_overrides_only_what_a_source_names() -> None:
    assert Backoff.of(None) == Backoff()
    assert Backoff.of({"attempts": 2}).client_arguments()["retries"] == 2
    with pytest.raises(TypeError):
        Backoff.of({"no_such_setting": 1})


def test_a_request_key_ignores_parameter_order() -> None:
    assert request_key("https://x.test/a", {"a": 1, "b": "2"}) == request_key("https://x.test/a", {"b": 2, "a": "1"})
    assert request_key("https://x.test/a", None) != request_key("https://x.test/a", None, (0, 9))
