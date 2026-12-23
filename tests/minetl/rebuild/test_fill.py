"""The unattended fill: fair order, one source's failure is its own, a killed fetch resumes, history is kept."""

from __future__ import annotations

import asyncio
import fcntl
import shutil
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeArcgis, transient

from minetl.connectors import registry
from minetl.contracts import table_path
from minetl.contracts.records import RunRow
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Backoff
from minetl.runner.__main__ import _table_sources  # pyright: ignore[reportPrivateUsage]
from minetl.runner.fill import fill, next_try, status
from minetl.store.files import FsFiles

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
GOOD, BAD = "au_qld_minocc", "au_qld_mineopenings"  # both ArcGIS layers; the fake serves one of them
WEEK = timedelta(days=7)


class Server(FakeArcgis):
    """One host for two sources: the good layer answers, the other is down."""

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        if "MiningResources/MapServer/12" not in url:
            raise transient()
        return super().get(url, params, **kw)


def _fill(tmp: Path, server: Any, at: datetime, sources: tuple[str, ...] = (GOOD, BAD), **options: Any) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    none: Any = None
    return asyncio.run(
        fill(
            store,
            StoreRaw(store, tmp / "work" / "scratch"),
            tmp / "work",
            CATALOG,
            sources,
            http=lambda _: server,
            staging=none,
            run_id="urn:minetl:run:fill/test",
            now=lambda: at,
            **options,
        )
    )


def test_each_source_fails_or_fills_on_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    unknown = "au_qld_minobs"  # not in the catalogue; asked between the source that is down and the good one
    asked = (GOOD, unknown, BAD)

    def broken(_: Any) -> Any:
        raise ValueError("cannot decode")

    with monkeypatch.context() as patch:
        patch.setattr("minetl.runner.run.decode_tables", broken)
        rows = {r.source: r for r in _fill(tmp_path, Server(), at, asked)}
    assert set(rows) == set(asked) and {r.status for r in rows.values()} == {"failed"}
    assert list(rows).index(BAD) < list(rows).index(GOOD), "one host, one source at a time, in the fair order"
    assert rows[BAD].error_class == "transient" and "HTTP" not in (rows[BAD].message or "")
    assert rows[GOOD].snapshot_id and (rows[GOOD].message or "").startswith("decode:")
    assert not list((tmp_path / "work" / "scratch").glob("*/*")), "scratch is empty once a snapshot is committed"

    with (tmp_path / "work" / "fill.lock").open("a") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        assert _fill(tmp_path, Server(), at, asked) is None

    again = {r.source: r for r in _fill(tmp_path, Server(), at + timedelta(hours=1), asked)}
    assert again[GOOD].status == "unchanged" and again[GOOD].row_count > 0
    assert (tmp_path / "store" / table_path(GOOD, "data", 0)).is_file()

    shutil.rmtree(tmp_path / "work" / "decode")  # the engine's state is lost: what is published is not decoded again
    monkeypatch.setattr("minetl.runner.run.decode_tables", broken)
    later = {r.source: r for r in _fill(tmp_path, Server(), at + WEEK + timedelta(hours=2), asked)}
    assert later[GOOD].status == "unchanged" and later[GOOD].row_count == again[GOOD].row_count

    assert [r.source for r in _fill(tmp_path, Server(), at + WEEK + timedelta(hours=2, minutes=1), asked)] == []
    lines = status(tmp_path / "work", [GOOD, unknown, BAD])
    assert lines[0].startswith(f"{GOOD}: filled") and lines[3] == "filled 1 of 3 (33%)"
    assert "failing x3" in lines[1] and "failing x3 (transient)" in lines[2]


def test_a_hanging_fetch_holds_up_no_other_publisher_and_resumes_after_the_cap(tmp_path: Path) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    elsewhere = "nz_gns_germ"  # another host, later in the order than the source that hangs
    asked_elsewhere, release = threading.Event(), threading.Event()
    overlapped: list[bool] = []

    class Hanging(FakeArcgis):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if "govt.nz" in url:
                asked_elsewhere.set()
                return FakeArcgis().get(url, params, **kw)
            if int((params or {}).get("resultOffset", 0)) > 0:
                overlapped.append(asked_elsewhere.wait(10))
                release.wait(20)
            return super().get(url, params, **kw)

    server = Hanging()
    server.max_per_page = 2
    try:
        rows = {r.source: r for r in _fill(tmp_path, server, at, (GOOD, elsewhere), cap=timedelta(seconds=3))}
    finally:
        release.set()
    assert overlapped == [True] and rows[elsewhere].status == "ok"
    assert rows[GOOD].status == "failed" and rows[GOOD].error_class == "transient" and rows[GOOD].snapshot_id is None
    assert next_try([rows[GOOD]] * 9, Backoff(), WEEK) is None, "a capped fetch goes on in the next run"

    healthy = FakeArcgis()
    healthy.max_per_page = 2
    second = _fill(tmp_path, healthy, at + timedelta(minutes=15), (GOOD,))
    assert second[0].status == "ok"
    assert 0 not in [offset for offset, _ in healthy.page_calls], "the page already received was not asked for again"


def test_a_source_that_keeps_failing_is_tried_less_and_less_often() -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)

    def failed(n: int) -> list[RunRow]:
        return [RunRow("s", "r", "run", at.isoformat(), at.isoformat(), "failed", "transient") for _ in range(n)]

    assert next_try([], Backoff(), WEEK) is None
    assert next_try(failed(2), Backoff(), WEEK) is None
    assert next_try(failed(3), Backoff(), WEEK) == at + timedelta(minutes=15)
    assert next_try(failed(5), Backoff(), WEEK) == at + timedelta(hours=1)
    assert next_try(failed(30), Backoff(), WEEK) == at + timedelta(days=1)
    good = [RunRow("s", "r", "run", at.isoformat(), at.isoformat(), "ok")]
    assert next_try(good, Backoff(), WEEK) == at + WEEK


def test_a_fetch_held_for_its_drop_is_recorded_as_held_and_tried_again(tmp_path: Path) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    _fill(tmp_path, FakeArcgis(), at, (GOOD,))
    gutted = FakeArcgis()
    gutted.features = gutted.features[:1]
    held = _fill(tmp_path, gutted, at + WEEK, (GOOD,))[0]
    assert held.status == "held" and held.snapshot_id is None and "held" in (held.message or "")
    assert status(tmp_path / "work", [GOOD])[0].startswith(f"{GOOD}: held x1")
    assert [r.status for r in _fill(tmp_path, gutted, at + WEEK + timedelta(hours=1), (GOOD,))] == ["held"]
    assert next_try([held] * 3, Backoff(), WEEK) == at + WEEK + timedelta(minutes=15)
    assert [r.status for r in _fill(tmp_path, FakeArcgis(), at + WEEK * 2, (GOOD,))] == ["unchanged"]


def test_every_table_kind_is_filled_without_being_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Tables: ...

    class Raster:
        def export_box(self) -> None: ...

    class Collection:
        def decode_files(self) -> None: ...

    registry.kinds()  # load the built kinds before adding to them
    for kind, cls in (("new_tables", Tables), ("new_raster", Raster), ("new_collection", Collection)):
        monkeypatch.setitem(registry._KINDS, kind, cls)  # pyright: ignore[reportPrivateUsage]
    filled = registry.table_kinds()
    assert {"arcgis", "wfs", "file", "ckan", "new_tables"} <= filled
    assert not filled & {"arcgis_image", "cog_grid", "new_raster", "new_collection"}
    # `ckan_files` is a collection the runner registers, so it is there only once `runner.run` is imported
    left_out = {"arcgis_image", "cog_grid", "new_raster", "new_collection"}
    assert left_out <= registry.kinds() - filled <= left_out | {"ckan_files"}

    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "au.yaml").write_text("au_x_new: {kind: new_tables}\nau_x_raster: {kind: new_raster}\n")
    assert _table_sources(tmp_path) == ["au_x_new"]
