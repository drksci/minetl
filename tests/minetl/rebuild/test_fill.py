"""The unattended fill: fair order, one source's failure is its own, a killed fetch resumes, history is kept."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fakes import FakeArcgis, transient

from minetl.contracts import table_path
from minetl.contracts.records import RunRow
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Backoff
from minetl.runner.fill import fill, history, next_try, status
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


def _fill(tmp: Path, server: Any, at: datetime, sources: tuple[str, ...] = (GOOD, BAD)) -> list[RunRow]:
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
        )
    )


def test_one_source_fails_and_the_other_is_filled_and_both_are_recorded(tmp_path: Path) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    rows = {r.source: r for r in _fill(tmp_path, Server(), at)}
    assert rows[GOOD].status == "ok" and rows[GOOD].unit_count > 0 and rows[GOOD].byte_count > 0
    assert (
        rows[BAD].status == "failed"
        and rows[BAD].error_class == "transient"
        and "HTTP" not in (rows[BAD].message or "")
    )
    assert (tmp_path / "store" / table_path(GOOD, "data", 1, 0)).is_file()
    assert not list((tmp_path / "work" / "scratch").glob("*/*")), "scratch is empty once a snapshot is committed"

    again = _fill(tmp_path, Server(), at + timedelta(hours=1))
    assert [r.source for r in again] == [BAD], "a filled source is not asked again inside its cadence"
    later = {r.source: r.status for r in _fill(tmp_path, Server(), at + WEEK + timedelta(hours=2))}
    assert later[GOOD] == "unchanged"
    assert len(history(tmp_path / "work")) == 5
    lines = status(tmp_path / "work", [GOOD, BAD])
    assert (
        lines[0].startswith(f"{GOOD}: filled")
        and "failing x3 (transient)" in lines[1]
        and lines[2] == "filled 1 of 2 (50%)"
    )


def test_a_fetch_that_dies_part_way_resumes_from_the_pages_it_had(tmp_path: Path) -> None:
    at = datetime(2026, 12, 23, tzinfo=UTC)
    dying = FakeArcgis()
    dying.max_per_page = 2
    dying.fail_pages = [None, transient(), transient(), transient(), transient(), transient(), transient()]  # type: ignore[list-item]
    original = dying._query  # pyright: ignore[reportPrivateUsage]

    def query(params: dict[str, Any]) -> Any:
        if dying.fail_pages and dying.fail_pages[0] is None and "resultOffset" in params:
            dying.fail_pages.pop(0)
            dying.calls.append(("page", int(params["resultOffset"]), int(params["resultRecordCount"])))
            rows = dying.features[:2]
            return dying._reply({"features": rows, "exceededTransferLimit": True})  # pyright: ignore[reportPrivateUsage]
        return original(params)

    dying._query = query  # type: ignore[method-assign]
    first = _fill(tmp_path, dying, at, (GOOD,))
    assert first[0].status == "failed" and first[0].snapshot_id is None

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
