"""A body that cannot be read is quarantined and the last readable one stays current: through `fill`, over fake
publishers, with the decode never touching the network."""

from __future__ import annotations

import asyncio
import errno
from collections.abc import AsyncGenerator, AsyncIterator, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis
from test_minetl_wfs import URL, FakeWfs

from minetl.connectors import arcgis, wfs
from minetl.contracts import table_path
from minetl.contracts.records import RunRow
from minetl.contracts.states import Part
from minetl.core.errors import ChangedShapeError
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import adapter_of
from minetl.landing.land import land
from minetl.landing.ports import NOTHING_BEFORE, Before, Drive, FetchUnit, Snapshot, UnitRecord, Watermark
from minetl.landing.quarantine import is_unreadable, quarantine, quarantined_count
from minetl.landing.raw import StoreRaw
from minetl.runner.catalogue import Catalogue
from minetl.runner.fill import fill
from minetl.store.files import FsFiles
from rebuild.serving import resuming

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
SOURCE, LAYER = "au_test_wfs", "au_qld_minocc"
AT = datetime(2026, 12, 23, tzinfo=UTC)
LATER = timedelta(days=8)


def catalogue(folder: Path) -> Path:
    """A catalogue of two entries: a WFS of the test's own and the real ArcGIS layer."""
    (folder / "sources").mkdir(parents=True, exist_ok=True)
    (folder / "countries.yaml").write_text("AU:\n  name: Australia\n")
    real = yaml.load((CATALOG / "sources" / "au.yaml").read_text(), Loader=yaml.CSafeLoader)
    wfs = real["au_vic_minsite"] | {"url": URL, "options": {"type_name": "mines:all", "page_size": 2}}
    wfs.pop("native_id")
    (folder / "sources" / "au.yaml").write_text(yaml.safe_dump({SOURCE: wfs, LAYER: real[LAYER]}))
    return folder


def filled(tmp: Path, server: Any, at: datetime, source: str = SOURCE) -> RunRow:
    store = FsFiles(f"file://{tmp / 'store'}")
    none: Any = None
    [row] = asyncio.run(
        fill(
            store,
            StoreRaw(store, tmp / "work" / "scratch"),
            tmp / "work",
            catalogue(tmp / "catalog"),
            [source],
            http=lambda _: server,
            staging=none,
            run_id="urn:minetl:run:fill/test",
            now=lambda: at,
        )
    )
    return row


def names(tmp: Path) -> list[str]:
    table = pq.read_table(tmp / "store" / table_path(SOURCE, "data", 0))
    return sorted(cast("list[str]", table["name"].to_pylist()))


def latest(tmp: Path, source: str = SOURCE) -> tuple[Snapshot, int]:
    """The current snapshot and how many the source has."""
    raw = StoreRaw(FsFiles(f"file://{tmp / 'store'}"))
    found = asyncio.run(raw.snapshot(source))
    assert found is not None
    return found, len(list((tmp / "store" / "snapshots" / source).iterdir()))


def served(*, bad: tuple[int, ...] = (), renamed: str = "Mine") -> FakeWfs:
    """Six features, three pages. A feature whose id is not text is a body the reader cannot take."""
    fake = FakeWfs(6)
    for n, feature in enumerate(fake.features):
        feature["properties"]["name"] = f"{renamed} {n + 1}"
        if n + 1 in bad:
            feature["id"] = n + 1
    return fake


ORIGINAL = [f"Mine {n}" for n in range(1, 7)]
MIXED = ["Mine 3", "Mine 4", "New 1", "New 2", "New 5", "New 6"]


def test_the_good_source_passes_the_adapter_contract(tmp_path: Path) -> None:
    spec = Catalogue(catalogue(tmp_path / "catalog")).source(SOURCE).entry.spec
    none: Any = None
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter_of(spec, cast("Any", served()), none),
            lambda: adapter_of(spec, cast("Any", Down()), none),
            tmp_path / "contract",
            expect_columns=("name",),
        )
    )


class Down:
    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        raise ChangedShapeError("the network is off")


def test_a_malformed_page_is_quarantined_and_the_previous_body_stays_current(tmp_path: Path) -> None:
    first = filled(tmp_path, served(), AT)
    assert first.status == "ok" and names(tmp_path) == ORIGINAL

    row = filled(tmp_path, served(bad=(3,), renamed="New"), AT + LATER)
    assert (row.status, row.held_unit_count, row.unit_count, row.changed_unit_count) == ("ok", 1, 3, 2)
    assert row.message and "quarantined" in row.message and "string id" not in row.message
    assert names(tmp_path) == MIXED
    snapshot, count = latest(tmp_path)
    assert row.snapshot_id == snapshot.snapshot_id and count == 3, "first, as served, and as judged"
    page = [u for u in snapshot.units if u.unit_id.endswith("rows-000001")]
    assert [u.status for u in page] == ["quarantined", "unchanged"] and page[0].sha256 != page[1].sha256
    raw = StoreRaw(FsFiles(f"file://{tmp_path / 'store'}"))
    for unit in page:
        assert asyncio.run(raw.open(SOURCE, unit)), "both bodies are in the store"
    assert asyncio.run(raw.units(SOURCE))[page[0].unit_id].sha256 == page[1].sha256, "the later record wins"

    packs = sorted((tmp_path / "store" / "raw" / SOURCE).rglob("*.parquet"))
    again = filled(tmp_path, served(bad=(3,), renamed="New"), AT + LATER * 2)
    assert (again.status, again.held_unit_count) == ("unchanged", 1)
    assert latest(tmp_path) == (snapshot, count), "the same bad bytes make no new snapshot"
    assert sorted((tmp_path / "store" / "raw" / SOURCE).rglob("*.parquet")) == packs and names(tmp_path) == MIXED

    # another page changes while the bad one stays: the kept body is carried along, and stored no second time
    other = served(bad=(3,), renamed="New")
    other.features[0]["properties"]["name"] = "Newer 1"
    third = filled(tmp_path, other, AT + LATER * 3)
    assert (third.status, third.held_unit_count) == ("ok", 1)
    assert names(tmp_path) == sorted(["Newer 1", *MIXED[:2], *MIXED[3:]])

    healed = filled(tmp_path, served(renamed="New"), AT + LATER * 4)
    assert (healed.status, healed.held_unit_count) == ("ok", 0)
    assert names(tmp_path) == [f"New {n}" for n in range(1, 7)]


def test_when_no_body_can_be_read_the_source_fails_and_keeps_its_tables(tmp_path: Path) -> None:
    filled(tmp_path, served(), AT)
    for n in (1, 2):  # the second time the same bytes come: still a failure, never a success over old rows
        row = filled(tmp_path, served(bad=(1, 3, 5), renamed="New"), AT + LATER * n)
        assert (row.status, row.error_class, row.held_unit_count) == ("failed", "changed_shape", 3)
        assert row.message and row.message.startswith("decode:")
        assert names(tmp_path) == ORIGINAL
        snapshot, count = latest(tmp_path)
        assert is_unreadable(snapshot) and count == 3
        assert [u.status for u in snapshot.units] == ["quarantined", "unchanged"] * 3


def test_a_first_fetch_with_nothing_readable_publishes_no_table(tmp_path: Path) -> None:
    row = filled(tmp_path, served(bad=(1, 3, 5)), AT)
    assert (row.status, row.held_unit_count) == ("failed", 3)
    again = filled(tmp_path, served(bad=(1, 3, 5)), AT + LATER)
    assert again.status == "failed" and not (tmp_path / "store" / table_path(SOURCE, "data", 0)).exists()


def test_bodies_that_each_read_alone_quarantine_nothing(tmp_path: Path) -> None:
    filled(tmp_path, served(), AT)
    mixed = served(renamed="New")
    mixed.features[0]["properties"]["no"] = "one"  # text on one page, numbers on the others
    mixed.features[1]["properties"]["no"] = "two"
    row = filled(tmp_path, mixed, AT + LATER)
    assert (row.status, row.error_class, row.held_unit_count) == ("failed", "changed_shape", 0)
    assert names(tmp_path) == ORIGINAL and latest(tmp_path)[1] == 2


def test_a_fault_in_our_reader_on_bytes_it_read_before_is_a_failure_not_a_smaller_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    filled(tmp_path, served(), AT)
    built = wfs.build_table

    def faulty(features: list[dict[str, Any]], **options: Any) -> pa.Table:
        if any(f["id"] == "mines.3" for f in features):
            raise ChangedShapeError("a fault in our reader")
        return built(features, **options)

    monkeypatch.setattr(wfs, "build_table", faulty)
    other = served()
    other.features[0]["properties"]["name"] = "New 1"  # another page changes; the one the fault hits does not
    row = filled(tmp_path, other, AT + LATER)
    assert (row.status, row.error_class, row.held_unit_count) == ("failed", "changed_shape", 0)
    snapshot, count = latest(tmp_path)
    assert names(tmp_path) == ORIGINAL and count == 2 and quarantined_count(snapshot) == 0, "nothing was set aside"


@pytest.mark.parametrize(
    "limit", [MemoryError(), OSError(errno.ENOSPC, "No space left on device")], ids=["memory", "disk"]
)
def test_a_decode_this_machine_cannot_finish_quarantines_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: Exception
) -> None:
    filled(tmp_path, served(), AT)
    built = wfs.build_table

    def short(features: list[dict[str, Any]], **options: Any) -> pa.Table:
        # only the new body of one page: were it the body's fault, it would be set aside and the old one kept
        if any(f["properties"]["name"] == "New 3" for f in features):
            raise limit
        return built(features, **options)

    monkeypatch.setattr(wfs, "build_table", short)
    row = filled(tmp_path, served(renamed="New"), AT + LATER)
    assert (row.status, row.error_class, row.held_unit_count) == ("failed", "resource", 0)
    snapshot, count = latest(tmp_path)
    assert count == 2 and quarantined_count(snapshot) == 0, "the fetch's own snapshot and no other"
    assert names(tmp_path) == ORIGINAL


def test_a_mended_reader_takes_back_what_it_quarantined_without_a_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def layer() -> FakeArcgis:
        fake = FakeArcgis()
        fake.max_per_page = 2
        fake.layer["editingInfo"] = {"lastEditDate": 1_700_000_000_000}  # a strong watermark
        return fake

    built = arcgis.build_table
    refused = layer().features[2]["attributes"]["objectid"]

    def faulty(*args: Any) -> pa.Table:
        table = built(*args)
        if refused in table["objectid"].to_pylist():
            raise ChangedShapeError("a fault in our reader")
        return table

    with monkeypatch.context() as patch:
        patch.setattr(arcgis, "build_table", faulty)
        first = filled(tmp_path, layer(), AT, LAYER)  # the first ever: there is no earlier body to keep
        assert (first.status, first.held_unit_count, first.row_count) == ("ok", 1, 4)
        still = layer()
        second = filled(tmp_path, still, AT + LATER, LAYER)
        assert (second.status, second.held_unit_count) == ("unchanged", 1) and not still.page_calls

    mended = layer()
    third = filled(tmp_path, mended, AT + LATER * 2, LAYER)
    assert (third.status, third.held_unit_count, third.row_count) == ("ok", 0, 6) and not mended.page_calls
    assert quarantined_count(latest(tmp_path, LAYER)[0]) == 0


class Parts:
    """An adapter with a page of rows and a window of geometry; a body that says `bad` cannot be read."""

    source = "au_test_parts"
    params: Mapping[str, Any] = {}
    left_out: Mapping[str, tuple[str, ...]] = {}

    def __init__(self, rows: bytes, geometry: bytes) -> None:
        self.bodies = {"rows": rows, "geometry": geometry}
        self.parsed: list[list[str]] = []

    def download_into(self, folder: Path, max_bytes: int) -> None:
        pass

    @property
    def request(self) -> str:
        return ""

    @property
    def answered_by(self) -> tuple[str, ...]:
        return ()

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def recall(self, state: Mapping[str, Any]) -> None:
        pass

    async def probe(self) -> Watermark:
        return Watermark()

    async def units(self, drive: Drive, before: Before = NOTHING_BEFORE) -> AsyncGenerator[FetchUnit, None]:
        for part, body in self.bodies.items():
            uid = f"{self.source}/data/page:{part}-000000"
            yield FetchUnit(uid, "data", "data", "application/json", part, body=body)

    async def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        yield cast("bytes", unit.body)

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        held = list(bodies)
        self.parsed.append([u.part for u, _ in held])
        if any(b"bad" in cast("bytes", body) for _, body in held) or "rows" not in [u.part for u, _ in held]:
            raise ChangedShapeError("cannot read")
        return {"data": pa.table({"n": [len(held)]})}


def test_another_part_is_judged_with_the_readable_rows_and_an_unjudged_snapshot_is_not_trusted(tmp_path: Path) -> None:
    good, broken = Parts(b"rows 1", b"geometry 1"), Parts(b"rows 2", b"geometry bad")

    async def go() -> tuple[Snapshot, Snapshot, Snapshot]:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        first = await land(good, raw, resuming(raw))
        await land(broken, raw, resuming(raw))  # a run that ended before it judged: the bad body is recorded as landed
        unjudged = await land(broken, raw, resuming(raw))
        judged = await quarantine(broken, raw, unjudged)
        assert await quarantine(broken, raw, judged) == judged
        return first, unjudged, judged

    first, unjudged, judged = asyncio.run(go())
    assert judged.parent == unjudged.snapshot_id and not is_unreadable(judged)
    rows, bad, kept = judged.units
    assert (rows.status, bad.status, kept.status) == ("landed", "quarantined", "unchanged")
    assert kept.sha256 == first.units[1].sha256 and kept.pack == first.units[1].pack
    assert ["rows", "geometry"] in broken.parsed, "a window of geometry is never judged on its own"


class _Held(bytes):
    """A body that is counted for as long as anything holds it."""

    alive = 0

    def __del__(self) -> None:
        _Held.alive -= 1


def test_a_source_of_rows_alone_is_judged_one_body_at_a_time(tmp_path: Path) -> None:
    """Rows are kept beside the other parts of a source. One that has none holds the body it judges and the one
    before it, never all of them: a source of many pages is judged in the memory of two."""
    assert filled(tmp_path, FakeWfs(12), AT).status == "ok"  # six pages of rows, and no other part
    snapshot, _ = latest(tmp_path)
    spec = Catalogue(tmp_path / "catalog").source(SOURCE).entry.spec
    none: Any = None
    adapter = adapter_of(spec, cast("Any", Down()), none)
    _Held.alive = 0
    made = most = 0

    class Watched:
        def __init__(self, raw: StoreRaw) -> None:
            self._raw = raw

        def __getattr__(self, name: str) -> Any:
            return getattr(self._raw, name)

        async def body(self, source: str, unit: UnitRecord) -> bytes | Path:
            nonlocal made
            data = await self._raw.body(source, unit)
            if unit.part != Part.ROWS or isinstance(data, Path):
                return data
            made += 1
            _Held.alive += 1
            return _Held(data)

    class Counting:
        def __getattr__(self, name: str) -> Any:
            return getattr(adapter, name)

        def parse(self, bodies: Any) -> Any:
            nonlocal most
            most = max(most, _Held.alive)
            return adapter.parse(bodies)

    raw = Watched(StoreRaw(FsFiles(f"file://{tmp_path / 'store'}")))
    judged = asyncio.run(quarantine(cast("Any", Counting()), cast("Any", raw), snapshot))
    assert judged == snapshot and made == 6, "every page was read, and nothing was set aside"
    assert most <= 2, f"{most} bodies of rows were held at once"
