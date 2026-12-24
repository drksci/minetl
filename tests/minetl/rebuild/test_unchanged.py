"""`land` fetches nothing when a strong watermark says nothing changed, and only then."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import shutil
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from fakes import FakeArcgis, transient
from test_minetl_wfs import FakeWfs

from minetl.connectors import wfs
from minetl.connectors.ports import ConnectorSpec
from minetl.contracts.records import RunRow
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse, Validators
from minetl.engine.fetch import driver
from minetl.landing.connector import adapter_of
from minetl.landing.land import MAX_UNCHANGED, land
from minetl.landing.ports import FetchMark, LastFetch
from minetl.landing.raw import StoreRaw
from minetl.runner.catalogue import Catalogue
from minetl.runner.fill import BY_WATERMARK, fill
from minetl.store.files import FsFiles

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
SOURCE = "au_qld_minocc"
AT = datetime(2026, 12, 1, tzinfo=UTC)
ARCGIS = ConnectorSpec(
    source_id=SOURCE,
    kind="arcgis",
    url="https://example.test/arcgis/rest/services/x/MapServer/12",
    crs="EPSG:4283",
    options={"page_size": 100},
)
FILE = ConnectorSpec(source_id=SOURCE, kind="file", url="https://example.test/a.csv", options={"format": "csv"})


class Dated(FakeArcgis):
    """A layer that says when it was last edited, which the recorded one does not."""

    def __init__(self) -> None:
        super().__init__()
        self.layer = {**self.layer, "editingInfo": {"lastEditDate": 1_750_000_000_000}}


class History:
    """A store and what a caller keeps of it: the last real whole fetch."""

    def __init__(self, tmp: Path) -> None:
        self.raw = StoreRaw(FsFiles(f"file://{tmp}"))
        self.last: LastFetch | None = None


def fetch(
    history: History, spec: ConnectorSpec, fake: Any, at: datetime = AT, *, limit: int | None = None
) -> tuple[str, bool]:
    """Land once: the snapshot's id, and whether nothing was fetched."""
    marks: list[FetchMark] = []
    adapter = adapter_of(spec, cast("HttpClient", fake), None, limit=limit)  # type: ignore[arg-type]
    snapshot = asyncio.run(
        land(
            adapter,
            history.raw,
            driver(history.raw, lambda: at),
            is_complete=limit is None,
            now=lambda: at,
            last=history.last,
            on_mark=marks.append,
        )
    )
    if marks and marks[0].is_fetched:
        history.last = LastFetch(snapshot.snapshot_id, at.isoformat(), marks[0])
    return snapshot.snapshot_id, bool(marks) and not marks[0].is_fetched


def test_an_unchanged_edit_date_requests_no_page(tmp_path: Path) -> None:
    raw, again = History(tmp_path), Dated()
    first, _ = fetch(raw, ARCGIS, Dated())
    assert fetch(raw, ARCGIS, again, AT + timedelta(days=7)) == (first, True)
    assert not again.page_calls


def test_a_stuck_marker_is_not_believed_for_ever(tmp_path: Path) -> None:
    raw = History(tmp_path)
    first, _ = fetch(raw, ARCGIS, Dated())
    old, later = Dated(), Dated()
    assert fetch(raw, ARCGIS, old, AT + MAX_UNCHANGED) == (first, False)
    assert old.page_calls
    # the fetch that found nothing new counts from then on, so the next run skips again
    assert fetch(raw, ARCGIS, later, AT + MAX_UNCHANGED + timedelta(days=1)) == (first, True)


def test_a_change_to_what_is_asked_fetches(tmp_path: Path) -> None:
    raw, again = History(tmp_path), Dated()
    fetch(raw, ARCGIS, Dated())
    changed = ARCGIS.model_copy(update={"options": {"page_size": 50}})
    assert fetch(raw, changed, again)[1] is False
    assert again.page_calls


def test_a_sample_never_stands_for_a_whole_fetch(tmp_path: Path) -> None:
    raw, whole = History(tmp_path), Dated()
    fetch(raw, ARCGIS, Dated(), limit=1)
    assert fetch(raw, ARCGIS, whole)[1] is False
    assert whole.page_calls
    sample = Dated()
    assert fetch(raw, ARCGIS, sample, limit=1)[1] is False


def test_a_failed_fetch_is_not_unchanged(tmp_path: Path) -> None:
    raw, broken, after = History(tmp_path), Dated(), Dated()
    broken.fail_pages = [transient() for _ in range(20)]
    with contextlib.suppress(TransientError):
        fetch(raw, ARCGIS, broken)
    assert fetch(raw, ARCGIS, after)[1] is False
    assert after.page_calls


def test_a_count_alone_is_fetched_every_time(tmp_path: Path) -> None:
    spec = ConnectorSpec(
        source_id=SOURCE, kind="wfs", url="https://example.test/wfs", options={"type_name": "mines:all"}
    )
    raw, again = History(tmp_path), FakeWfs()
    fetch(raw, spec, FakeWfs())
    assert fetch(raw, spec, again)[1] is False
    assert [r for r in again.requests if "startIndex" in r]


class Document:
    """One csv with an ETag, answering 304 to it."""

    def __init__(self) -> None:
        self.answers: list[int] = []

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        to: Path | None = None,
        **kw: Any,
    ) -> HttpResponse:
        if validators and validators.etag == '"v1"':
            self.answers.append(304)
            return HttpResponse(304, {}, b"")
        self.answers.append(200)
        if to:
            to.write_bytes(b"ID\n1\n")
        return HttpResponse(200, {"etag": '"v1"'}, b"" if to else b"ID\n1\n")


def test_a_file_is_asked_with_its_etag_and_a_304_keeps_the_snapshot(tmp_path: Path) -> None:
    raw, again = History(tmp_path), Document()
    first, _ = fetch(raw, FILE, Document())
    assert fetch(raw, FILE, again, AT + timedelta(days=7)) == (first, True)
    assert again.answers == [304]
    old = Document()
    assert fetch(raw, FILE, old, AT + MAX_UNCHANGED)[1] is False
    assert old.answers == [200], "past the age bound the request is not conditional"


def filled(tmp: Path, at: datetime) -> tuple[RunRow, FakeArcgis]:
    """One `fill` of one source over the dated layer: its run row and what it was asked."""
    files, fake = FsFiles(f"file://{tmp / 'store'}"), Dated()
    rows = asyncio.run(
        fill(
            files,
            StoreRaw(files, tmp / "work" / "scratch"),
            tmp / "work",
            CATALOG,
            (SOURCE,),
            http=lambda _: cast("HttpClient", fake),
            staging=None,  # type: ignore[arg-type]
            run_id="urn:minetl:run:fill/test",
            now=lambda: at,
        )
    )
    assert rows is not None
    return rows[0], fake


def test_the_run_history_says_that_nothing_was_fetched_and_a_skip_renews_nothing(tmp_path: Path) -> None:
    first, _ = filled(tmp_path, AT)
    assert (first.status, first.message) == ("ok", None)
    assert first.watermark is not None and first.watermark["is_strong"] and first.watermark["is_fetched"]
    for days in (8, 16, 24):
        row, fake = filled(tmp_path, AT + timedelta(days=days))
        assert (row.status, row.message, row.changed_unit_count) == ("unchanged", BY_WATERMARK, 0)
        assert row.watermark is not None and row.watermark["value"] == first.watermark["value"]
        assert row.row_count == first.row_count > 0 and not fake.page_calls
    old, fake = filled(tmp_path, AT + timedelta(days=32))
    assert (old.status, old.message) == ("unchanged", None) and fake.page_calls


def test_a_lost_history_means_one_full_fetch(tmp_path: Path) -> None:
    filled(tmp_path, AT)
    (tmp_path / "store" / "runs.jsonl").unlink()
    shutil.rmtree(tmp_path / "work")  # with the records of the fetch, from which it would go on
    row, fake = filled(tmp_path, AT + timedelta(days=8))
    assert (row.status, row.error_class, row.message) == ("unchanged", None, None) and fake.page_calls


class Portal:
    """A CKAN portal of one record, with or without the publisher's stamp."""

    def __init__(self, record: Mapping[str, str]) -> None:
        self.record = record

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        reply = {"success": True, "result": {"count": 1, "results": [dict(self.record)]}}
        return HttpResponse(200, {}, json.dumps(reply).encode())


def test_a_portal_without_a_stamp_is_weak() -> None:
    spec = Catalogue(CATALOG).source("au_qld_gsq_reports").entry.spec
    for record, strong in (({"metadata_modified": "2026-11-01T00:00:00"}, True), ({}, False)):
        adapter = adapter_of(spec, cast("HttpClient", Portal(record)), None)  # type: ignore[arg-type]
        assert asyncio.run(adapter.probe()).is_strong is strong


def test_a_layer_with_no_edit_date_is_fetched_every_time(tmp_path: Path) -> None:
    raw, again = History(tmp_path), FakeArcgis()
    fetch(raw, ARCGIS, FakeArcgis())
    assert fetch(raw, ARCGIS, again)[1] is False
    assert again.page_calls


def test_only_a_declared_change_of_requests_changes_what_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = ConnectorSpec(
        source_id="au_test_wfs", kind="wfs", url="https://example.test/wfs", options={"type_name": "a"}
    )

    def asked() -> str:
        return adapter_of(spec, cast("HttpClient", FakeWfs()), None).request  # type: ignore[arg-type]

    def reworded(*_: object) -> str:
        return "# the same code under another comment"

    before = asked()
    monkeypatch.setattr(inspect, "getsource", reworded)
    assert asked() == before
    monkeypatch.setattr(wfs, "REQUESTS", 2, raising=False)
    assert asked() != before
