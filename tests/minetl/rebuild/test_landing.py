"""Landing over the fake ArcGIS layer: the adapter contract, and the new decode against the connector's own."""

from __future__ import annotations

import asyncio
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import Message
from pathlib import Path
from typing import Any, cast

import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis, make_connector, recorded_features, transient
from test_minetl_arcgis_staged import World as Pinned

from minetl.connectors import registry
from minetl.connectors.arcgis import ArcgisConnector
from minetl.connectors.arcgis_layer import arcgis_json
from minetl.connectors.arcgis_staged import LayerPin, StagedLayer, StagedOptions
from minetl.connectors.kind import Kind
from minetl.connectors.ports import Backoff, ConnectorContext, ConnectorSpec
from minetl.contracts import ErrorClass, raw_path, sha256_hex, sizes
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.check import NO_MARKER, check, classify
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Recording, request_key
from minetl.publish.stores import LocalObjectStore
from minetl.runner.catalogue import Catalogue
from minetl.services.http import Client
from minetl.store.files import FsFiles
from rebuild import serving
from rebuild.serving import resuming, source_spec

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


def test_backoff_overrides_only_what_a_source_names() -> None:
    assert Backoff.of(None) == Backoff()
    assert Backoff.of({"attempts": 2}).client_arguments()["retries"] == 1
    with pytest.raises(TypeError):
        Backoff.of({"no_such_setting": 1})


@pytest.mark.parametrize(
    ("setting", "key"),
    [
        ({"backoff": {"pause_s": 1}}, "pause_s"),
        ({"limits": {"requests_per_host": 2}}, "requests_per_host"),
        ({"limits": {"page_rows": 500}}, "page_rows"),
        ({"limits": {"cpu_workers": 2}}, "cpu_workers"),
        ({"backoff": {"attempts": 0}}, "attempts"),
    ],
)
def test_a_setting_that_would_do_nothing_is_refused_by_name(setting: dict[str, Any], key: str, tmp_path: Path) -> None:
    entry = {"title": "A layer", "publisher": "A Survey", "country": "AU", "kind": "arcgis", "url": "https://x.test/1"}
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "au.yaml").write_text(yaml.safe_dump({SOURCE: entry | setting}))
    with pytest.raises(ChangedShapeError, match=key):
        Catalogue(tmp_path).source(SOURCE)


class Twice(FakeArcgis):
    """A layer whose first two pages are the same bytes."""

    def __init__(self, padding: int) -> None:
        one = recorded_features()[0]
        super().__init__([{**one, "attributes": {**one["attributes"], "padding": "x" * padding}}] * 3)
        self.max_per_page = 1


@pytest.mark.parametrize("padding", [0, sizes.TARGET_UNIT_BYTES], ids=["packed", "a file of its own"])
def test_two_units_with_identical_bytes_are_one_stored_body(padding: int, tmp_path: Path) -> None:
    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter(Twice(padding)), raw, resuming(raw))
        pages = [u for u in snapshot.units if u.unit_id.endswith(("rows-000000", "rows-000001"))]
        return pages, [sha256_hex(await raw.open(SOURCE, u)) for u in pages]

    (first, second), read = asyncio.run(go())
    assert first.sha256 == second.sha256 and read == [first.sha256] * 2 and first.pack == second.pack
    assert (first.byte_count >= sizes.TARGET_UNIT_BYTES) == bool(padding)
    own = tmp_path / raw_path(SOURCE, first.sha256, first.ext)
    packed = [
        sha
        for pack in (tmp_path / "raw" / SOURCE).rglob("*.parquet")
        if pack != own
        for sha in pq.read_table(pack, columns=["sha256"]).column("sha256").to_pylist()
        if sha == first.sha256
    ]
    assert (own.is_file(), len(packed)) == ((True, 0) if padding else (False, 1))


def test_a_publisher_that_gives_no_change_marker_still_passes_and_is_said_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ArcgisConnector, "mark", Kind.mark)  # a kind need give none
    result = asyncio.run(check(adapter(FakeArcgis())))
    assert result.is_ok and result.reason == NO_MARKER and result.watermark is not None
    assert result.watermark.value is None
    asyncio.run(assert_adapter_contract(lambda: adapter(FakeArcgis()), lambda: adapter(Down()), tmp_path))


def test_a_marker_request_that_fails_fails_the_check() -> None:
    class NoMetadata(FakeArcgis):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if not url.endswith("/query"):
                raise transient()
            return super().get(url, params, **kw)

    result = asyncio.run(check(adapter(NoMetadata())))
    assert not result.is_ok and result.error_class == ErrorClass.TRANSIENT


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
        one = await land(adapter_of(spec, Stamped(), none), raw, resuming(raw))
        first = await run(store, raw, tmp_path / "work", catalog, [SOURCE])
        two = await land(adapter_of(spec, Stamped(), none), raw, resuming(raw))
        second = await run(store, raw, tmp_path / "work", catalog, [SOURCE])
        return one, two, first, second

    one, two, first, second = asyncio.run(go())
    assert first.error is None and second.error is None
    assert two.snapshot_id != one.snapshot_id
    calls = {s.name: s.counts.total_calls for s in second.stages}
    assert calls == {"tables": 1, "base": 0, "site": 0} and second.written == 0


def test_a_fetch_far_smaller_than_the_last_is_held_until_accepted(tmp_path: Path) -> None:
    import pytest

    from minetl.landing.land import SuspiciousDropError

    async def go() -> Any:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        first = await land(adapter(FakeArcgis()), raw, resuming(raw))
        gutted = FakeArcgis()
        gutted.features = gutted.features[:1]
        with pytest.raises(SuspiciousDropError):
            await land(adapter(gutted), raw, resuming(raw))
        held = await raw.snapshot(SOURCE)
        accepted = await land(adapter(gutted), raw, resuming(raw), accept_drop=True)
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
        snapshot = await land(adapter(FakeArcgis()), raw, resuming(raw))
        return snapshot, [sha256_hex(await raw.open(SOURCE, u)) for u in snapshot.units]

    snapshot, read = asyncio.run(go())
    assert read == [u.sha256 for u in snapshot.units]
    packs = sorted({u.pack for u in snapshot.units if u.pack})
    assert packs == [f"{snapshot.snapshot_id}-{n:05d}" for n in range(len(packs))] and len(packs) > 1
    assert all(pq.read_metadata(tmp_path / f"raw/{SOURCE}/{p}.parquet").num_rows == 1 for p in packs)


class Recorded(FsFiles):
    """A store that notes every write, and can die as the first snapshot is written."""

    def __init__(self, root: Path, *, dies: bool = False) -> None:
        super().__init__(f"file://{root}")
        self.written: list[str] = []
        self.dies = dies

    async def write(self, path: str, data: bytes) -> None:
        if self.dies and path.startswith("snapshots/"):
            self.dies = False
            raise OSError("killed")
        await super().write(path, data)
        self.written.append(path)


def test_a_source_over_time_keeps_every_body_and_writes_no_file_twice(tmp_path: Path) -> None:
    changed = FakeArcgis()
    changed.features[0] = {**changed.features[0], "attributes": {**changed.features[0]["attributes"], "x": 1}}

    async def go() -> None:
        store = Recorded(tmp_path / "a", dies=True)
        raw = StoreRaw(store)
        with pytest.raises(OSError):
            await land(adapter(FakeArcgis()), raw, resuming(raw))
        packs = list(store.written)
        assert packs and await raw.snapshot(SOURCE) is None

        other = Recorded(tmp_path / "b")
        fresh = StoreRaw(other)
        await land(adapter(FakeArcgis()), fresh, resuming(fresh))  # the same commit, from nothing: the same packs
        for path in packs:
            assert await other.read(path) == await store.read(path)

        a = await land(adapter(FakeArcgis()), raw, resuming(raw))  # replayed over what the crash left
        writes = len(store.written)
        assert (await land(adapter(FakeArcgis()), raw, resuming(raw))).snapshot_id == a.snapshot_id
        assert len(store.written) == writes, "an unchanged refresh writes nothing"

        b = await land(adapter(changed), raw, resuming(raw))
        first, second = (next(u for u in s.units if u.unit_id.endswith("rows-000000")) for s in (a, b))
        assert b.parent == a.snapshot_id and second.sha256 != first.sha256
        assert second.pack == f"{b.snapshot_id}-00000" and second.status == "landed"
        assert pq.read_metadata(tmp_path / "a" / f"raw/{SOURCE}/{second.pack}.parquet").num_rows == 1
        held = {u.unit_id: u.pack for u in a.units}
        assert all(u.pack == held[u.unit_id] for u in b.units if u.unit_id != second.unit_id)

        back = await land(adapter(FakeArcgis()), raw, resuming(raw))
        latest = await raw.snapshot(SOURCE)
        assert len({a.snapshot_id, b.snapshot_id, back.snapshot_id}) == 3 and back.parent == b.snapshot_id
        assert latest is not None and latest.snapshot_id == back.snapshot_id
        for unit in back.units:
            assert sha256_hex(await raw.open(SOURCE, unit)) == unit.sha256
        assert len(store.written) == len(set(store.written))

    asyncio.run(go())


class _Reply:
    status = 200

    def __init__(self) -> None:
        self.headers: dict[str, str] = {}

    def __enter__(self) -> _Reply:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self, amt: int = -1, /) -> bytes:
        return b"ab"


def _over_the_cap(tmp_path: Path) -> None:
    Client(opener=lambda *_: _Reply(), pause=0).get("https://x.test/a", max_bytes=1)


def _bad_certificate(tmp_path: Path) -> None:
    def opener(*_: object) -> _Reply:
        raise urllib.error.URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))

    Client(opener=opener, pause=0).get("https://x.test/a")


def _not_staged(tmp_path: Path) -> None:
    pins = StagedOptions(product="p", pins={"1": LayerPin(layer="a" * 64, rows="b" * 64)})
    StagedLayer(LocalObjectStore(tmp_path), pins, "1").layer()


def _html(tmp_path: Path) -> None:
    arcgis_json(b"<!DOCTYPE html><title>a portal</title>")


def _unsupported_option(tmp_path: Path) -> None:
    spec = ConnectorSpec(source_id="au_test_file", kind="file", url="https://x.test/a", options={"format": "mdb"})
    registry.build(spec, ConnectorContext(http=None, staging=None))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("fail", "kind"),
    [
        (_over_the_cap, ErrorClass.RESOURCE),
        (_not_staged, ErrorClass.INVALID),
        (_html, ErrorClass.CHANGED_SHAPE),
        (_unsupported_option, ErrorClass.INVALID),
        (_bad_certificate, ErrorClass.TRANSIENT),
    ],
)
def test_a_failure_is_recorded_as_what_happened(fail: Callable[[Path], None], kind: ErrorClass, tmp_path: Path) -> None:
    with pytest.raises(Exception) as raised:
        fail(tmp_path)
    assert classify(raised.value) is kind


def test_check_says_what_was_raised_without_the_query_string(tmp_path: Path) -> None:
    class Gone(FakeArcgis):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            raise RuntimeError("no answer from https://x.test/a?token=secret")

    result = asyncio.run(check(adapter(Gone())))
    assert result.detail == "RuntimeError: no answer from https://x.test/a"


def test_the_key_of_a_request_is_the_one_stored_snapshots_hold() -> None:
    """An `aux` unit id is this key: non-ASCII parameters, a number and a range, as keyed before the `Kind` contract."""
    params: dict[str, str | int] = {"where": "name = 'Łódź, Åsgård 鉱山'", "resultRecordCount": 2000}
    assert (
        request_key("https://example.test/a/MapServer/1", params, (0, 65535))
        == "4039daafec0d7bd9e72540d211400db0eaab4fe9d4f38f5a14e9ec53c9f55ce5"
    )


@pytest.mark.parametrize(("status", "asked"), [(503, 3), (403, 1)])
def test_nothing_more_is_sent_after_the_deadline(status: int, asked: int) -> None:
    """A server that answers 503 is tried again until the deadline and not after it, and the wait before a retry ends
    with it; one that refuses just before it is not asked by the next step of the ladder."""
    at, clock, sent = datetime(2026, 12, 24, tzinfo=UTC), [0.0], list[float]()

    def opener(req: urllib.request.Request, timeout: float) -> Any:
        sent.append(clock[0])
        clock[0] += 6 if status == 503 else 20
        raise urllib.error.HTTPError(req.full_url, status, "no", Message(), None)

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    inner = Client(opener=opener, clock=lambda: clock[0], sleep=sleep, rand=lambda: 1.0, pause=0.0, log=lambda _: None)
    now = lambda: at + timedelta(seconds=clock[0])  # noqa: E731
    http = Recording(inner, deadline=at + timedelta(seconds=20), now=now)
    with pytest.raises(TransientError):
        http.get("https://x.test/a", alternates=("https://y.test/a",))
    assert len(sent) == asked and max(sent) < 20 and clock[0] <= 26
    assert http.is_over


def test_pinned_copies_pass_the_adapter_contract_without_a_request(tmp_path: Path) -> None:
    rows = recorded_features()
    pinned = Pinned(tmp_path, {"1": rows[:3], "2": rows[3:]})
    pinned.acquire()
    spec = source_spec("arcgis", "https://x.test/MapServer", "EPSG:4283", **pinned.options)

    def copies(staging: Path) -> ConnectorAdapter:
        return adapter_of(spec, cast("HttpClient", serving.Down()), LocalObjectStore(staging))

    asyncio.run(
        assert_adapter_contract(
            lambda: copies(pinned.root), lambda: copies(tmp_path / "empty"), tmp_path, expect_columns=("objectid",)
        )
    )

    async def tables() -> dict[str, list[object]]:
        raw, source = StoreRaw(FsFiles(f"file://{tmp_path / 'store'}")), copies(pinned.root)
        snapshot = await land(source, raw, resuming(raw))
        stored = [(u, await raw.open(spec.source_id, u)) for u in snapshot.stored]
        parsed = copies(tmp_path / "empty").parse(stored)  # from the store alone, without the staging folder
        return {name: table["objectid"].to_pylist() for name, table in parsed.items()}

    ids = [row["attributes"]["objectid"] for row in rows]
    assert sorted(asyncio.run(tables()).values()) == sorted([ids[:3], ids[3:]])
