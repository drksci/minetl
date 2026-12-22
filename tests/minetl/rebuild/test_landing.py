"""Landing over the fake ArcGIS layer: the adapter contract, and the new decode against the connector's own."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from fakes import FakeArcgis, make_connector, transient

from minetl.contracts import sha256_hex, sizes
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import AUX, ConnectorAdapter
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Backoff, Limits, request_key
from minetl.store.files import FsFiles

SOURCE = "au_qld_minocc"


def adapter(fake: Any) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, lambda http: make_connector(http), fake)


class Down(FakeArcgis):
    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        raise transient()


def _grown() -> FakeArcgis:
    fake = FakeArcgis()
    last = fake.features[-1]
    fake.features.append({**last, "attributes": {**last["attributes"], "objectid": last["attributes"]["objectid"] + 1}})
    return fake


def test_the_arcgis_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(FakeArcgis()),
            lambda: adapter(Down()),
            tmp_path,
            expect_columns=("objectid",),
            make_grown=lambda: adapter(_grown()),
        )
    )


def test_stored_bodies_decode_to_what_the_connector_decodes(tmp_path: Path) -> None:
    connector = make_connector(FakeArcgis())
    expected = connector.decode(list(connector.pages()))

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(FakeArcgis()), raw)
        bodies = [(u, await raw.open(SOURCE, u)) for u in snapshot.stored]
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
    assert Limits.of({"page_rows": 500}).page_rows == 500 and Limits.of(None).requests_per_host is None


def test_a_request_key_ignores_parameter_order() -> None:
    assert request_key("https://x.test/a", {"a": 1, "b": "2"}) == request_key("https://x.test/a", {"b": 2, "a": "1"})
    assert request_key("https://x.test/a", None) != request_key("https://x.test/a", None, (0, 9))


def test_a_body_that_differs_only_in_its_wrapper_gives_the_same_table_and_no_new_work(tmp_path: Path) -> None:
    """A publisher that stamps each response (a time, a request id) gives new bodies; the decoded table is what
    later steps name as their input, so nothing downstream runs again and the first fetch time stands."""
    from minetl.landing.connector import adapter_of
    from minetl.runner.catalogue import Catalogue
    from minetl.runner.run import run

    catalog = Path(__file__).resolve().parents[3] / "catalog"
    spec = Catalogue(catalog).source(SOURCE).entry.spec

    class Stamped(FakeArcgis):
        stamp = 0

        def _reply(self, payload: Any, headers: Any = None) -> Any:
            if isinstance(payload, dict) and "features" in payload:
                Stamped.stamp += 1
                payload = {**payload, "timeStamp": Stamped.stamp}
            return super()._reply(payload, headers)

    async def go() -> Any:
        store = FsFiles(f"file://{tmp_path / 'store'}")
        raw = StoreRaw(store)
        none: Any = None
        one = await land(adapter_of(spec, Stamped(), none), raw)
        first = await run(store, raw, tmp_path / "work", catalog, [SOURCE])
        two = await land(adapter_of(spec, Stamped(), none), raw)
        second = await run(store, raw, tmp_path / "work", catalog, [SOURCE])
        return one, two, first, second

    one, two, first, second = asyncio.run(go())
    assert first.error is None and second.error is None
    assert two.snapshot_id != one.snapshot_id
    calls = {s.name: s.counts.total_calls for s in second.stages}
    assert calls == {"tables": 1, "base": 0, "derived": 0} and second.written == 0


def test_content_that_returns_after_a_change_is_a_new_snapshot_and_the_latest(tmp_path: Path) -> None:
    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        a = await land(adapter(FakeArcgis()), raw)
        changed = FakeArcgis()
        changed.features = changed.features[:-1]
        b = await land(adapter(changed), raw)
        back = await land(adapter(FakeArcgis()), raw)
        return a, b, back, await raw.snapshot(SOURCE)

    a, b, back, latest = asyncio.run(go())
    assert len({a.snapshot_id, b.snapshot_id, back.snapshot_id}) == 3 and back.parent == b.snapshot_id
    assert latest is not None and latest.snapshot_id == back.snapshot_id
    held = {u.sha256: u.pack for u in a.units}
    new = (f"{back.snapshot_id}-00000", f"{b.snapshot_id}-00000")
    assert all(u.pack in (held.get(u.sha256), *new) for u in back.units)


def test_a_fetch_far_smaller_than_the_last_is_held_until_accepted(tmp_path: Path) -> None:
    import pytest

    from minetl.landing.land import SuspiciousDropError

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        first = await land(adapter(FakeArcgis()), raw)
        gutted = FakeArcgis()
        gutted.features = gutted.features[:1]
        with pytest.raises(SuspiciousDropError):
            await land(adapter(gutted), raw)
        held = await raw.snapshot(SOURCE)
        accepted = await land(adapter(gutted), raw, accept_drop=True)
        return first, held, accepted

    first, held, accepted = asyncio.run(go())
    assert held is not None and held.snapshot_id == first.snapshot_id
    assert accepted.parent == first.snapshot_id


def test_packs_hold_no_more_than_a_part_and_one_body_reads_one_row_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sizes, "PACK_PART_BYTES", 1)  # every body is a part of its own

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(FakeArcgis()), raw)
        return snapshot, [sha256_hex(await raw.open(SOURCE, u)) for u in snapshot.units]

    snapshot, read = asyncio.run(go())
    assert read == [u.sha256 for u in snapshot.units]
    packs = sorted({u.pack for u in snapshot.units if u.pack})
    assert packs == [f"{snapshot.snapshot_id}-{n:05d}" for n in range(len(packs))] and len(packs) > 1
    assert all(pq.read_metadata(tmp_path / f"raw/{SOURCE}/{p}.parquet").num_rows == 1 for p in packs)
