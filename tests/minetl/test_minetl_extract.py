"""Extraction end to end on a fake ArcGIS layer, with real CocoIndex state in a temp directory."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow.parquet as pq
import pytest
from fakes import LAYER_URL, FakeArcgis, transient

from minetl.core.errors import ChangedShapeError
from minetl.core.status import Outcome, RunRecord, SourceState, SourceStatus
from minetl.sources.extract import run_extract

SOURCE = "au_qld_minocc"
START = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)  # a Monday: ISO week 52


def _catalog(root: Path) -> Path:
    (root / "sources").mkdir(parents=True)
    (root / "sources" / "au.yaml").write_text(
        f"{SOURCE}:\n  kind: arcgis\n  url: {LAYER_URL}\n  country: AU\n  native_id: site_no\n"
        "  options: {page_size: 2}\n  crs: 'EPSG:4283'\n  cadence: weekly\n"
    )
    (root / "countries.yaml").write_text("AU:\n  bbox: [96.0, -55.0, 168.0, -8.0]\n")
    return root


class World:
    def __init__(self, tmp: Path) -> None:
        self.catalog = _catalog(tmp / "catalog")
        self.out = tmp / "out"
        self.fake = FakeArcgis()
        self.now = START

    def run(self, **kw: Any) -> RunRecord:
        return run_extract(
            out_dir=self.out,
            catalog_dir=self.catalog,
            source_ids=[SOURCE],
            http=self.fake,
            now=lambda: self.now,
            **kw,
        )

    def next_week(self) -> None:
        self.now += timedelta(days=8)

    @property
    def parquet(self) -> Path:
        return self.out / "source" / SOURCE / "data.parquet"

    def sha(self) -> str:
        return hashlib.sha256(self.parquet.read_bytes()).hexdigest()


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def _only(record: RunRecord) -> SourceStatus:
    assert len(record.statuses) == 1
    return record.statuses[0]


def test_first_run_writes_the_source_layer_and_a_run_record(world: World) -> None:
    record = world.run()
    status = _only(record)
    assert (record.outcome, status.state, status.rows, status.reported_rows) == (Outcome.OK, SourceState.OK, 6, 6)
    assert status.fields == 10  # nine attributes and the geometry
    assert world.fake.page_calls == [(0, 2), (2, 2), (4, 2)]
    table = pq.read_table(world.parquet)  # pyright: ignore[reportUnknownMemberType]
    oids = cast("list[int]", table["objectid"].to_pylist())
    assert oids == sorted(oids)
    assert status.content_sha256 == world.sha()
    written = RunRecord.model_validate_json(next((world.out / "runs").glob("*.json")).read_text())
    assert written.statuses[0].content_sha256 == world.sha()


def test_a_rerun_in_the_same_week_fetches_nothing(world: World) -> None:
    world.run()
    world.fake.calls.clear()
    record = world.run()
    status = _only(record)
    assert status.state is SourceState.UNCHANGED and status.detail == "probe fresh"
    assert world.fake.page_calls == [], "a fresh probe must not page the layer"


def test_a_weak_probe_refetches_once_per_cadence_period_and_identical_bytes_are_unchanged(world: World) -> None:
    world.run()
    first = world.sha()
    world.now = START + timedelta(days=8)  # the next ISO week; the count and etag have not moved
    world.fake.calls.clear()
    status = _only(world.run())
    assert world.fake.page_calls, "a new period refetches a weak source"
    assert (status.state, status.changed) == (SourceState.UNCHANGED, False)
    assert world.sha() == first, "identical input gives identical bytes"


def test_changed_data_changes_the_file_and_is_reported(world: World) -> None:
    world.run()
    before = world.sha()
    world.fake.features[0]["attributes"]["occur_name"] = "RENAMED"
    world.next_week()
    status = _only(world.run())
    assert (status.state, status.changed) == (SourceState.OK, True)
    assert world.sha() != before


def test_identical_input_gives_identical_bytes_in_separate_stores(tmp_path: Path) -> None:
    a, b = World(tmp_path / "a"), World(tmp_path / "b")
    a.run()
    b.now = START + timedelta(days=40)  # a different clock must not reach the file
    b.run()
    assert a.sha() == b.sha()


def _quarantine_cases() -> list[tuple[str, Any]]:
    def drop_rows(w: World) -> None:
        w.fake.features = w.fake.features[:3]  # 6 -> 3, a fall of 50 %

    def count_mismatch(w: World) -> None:
        w.fake.count_override = 7

    def missing_id(w: World) -> None:
        w.fake.features[2]["attributes"]["site_no"] = None

    def duplicate_oid(w: World) -> None:
        w.fake.features.append(dict(w.fake.features[-1]))
        w.fake.count_override = 7

    def out_of_bounds(w: World) -> None:
        for f in w.fake.features:
            f["geometry"] = {"x": 10.0, "y": 50.0}

    def removed_field(w: World) -> None:
        w.fake.layer["fields"] = [f for f in w.fake.layer["fields"] if f["name"] != "mine_status"]
        for f in w.fake.features:
            f["attributes"].pop("mine_status")

    def retyped(w: World) -> None:
        for f in w.fake.layer["fields"]:
            if f["name"] == "loc_accuracy":
                f["type"] = "esriFieldTypeDouble"

    return [
        ("row_drop", drop_rows),
        ("count_mismatch", count_mismatch),
        ("missing_native_id", missing_id),
        ("duplicate_native_id", duplicate_oid),
        ("out_of_bounds", out_of_bounds),
        ("schema_removed_field", removed_field),
        ("schema_retyped", retyped),
    ]


@pytest.mark.parametrize(("code", "breakage"), _quarantine_cases(), ids=[c for c, _ in _quarantine_cases()])
def test_a_fake_failing_each_check_is_quarantined_and_last_good_kept(
    world: World,
    code: str,
    breakage: Any,
) -> None:
    world.run()
    good = world.sha()
    breakage(world)
    world.next_week()  # a weak probe refetches in a new cadence period, so the check can refuse the candidate
    record = world.run()
    status = _only(record)
    assert (status.state, status.reason_code) == (SourceState.QUARANTINED, code)
    assert record.outcome is Outcome.FAILED  # one source, and it did not end well
    assert world.sha() == good, "the last good file must be untouched"
    report = world.out / "quarantine" / SOURCE / record.statuses[0].attempted_at.strftime("%Y-%m-%dt%H%M%Sz")
    assert (report / "report.json").exists() and (report / "data.parquet").exists()
    assert any(f.level.value == "fail" for f in status.findings)


def test_a_new_field_is_admitted_and_noted(world: World) -> None:
    world.run()
    world.fake.layer["fields"].append({"name": "remarks", "type": "esriFieldTypeString", "alias": "Remarks"})
    world.next_week()
    for f in world.fake.features:
        f["attributes"]["remarks"] = "x"
    status = _only(world.run())
    assert status.state is SourceState.OK and status.new_fields == ("remarks",)


def test_an_upstream_that_keeps_failing_is_failed_and_last_good_kept(world: World) -> None:
    world.run()
    good = world.sha()
    world.next_week()
    world.fake.fail_pages = [transient() for _ in range(20)]
    world.fake.max_per_page = 2
    record = world.run()
    status = _only(record)
    assert (status.state, status.reason_code) == (SourceState.FAILED, "transient")
    assert world.sha() == good


def test_a_failure_then_a_retry_resumes_from_the_pages_already_received(world: World) -> None:
    world.fake.fail_pages = []
    world.run()  # a first good run, so the layer is known
    world.next_week()
    world.fake.features[0]["attributes"]["occur_name"] = "CHANGED"
    world.fake.calls.clear()
    # pages 1 and 2 arrive; the third fails past every halving
    world.fake.fail_pages = []
    original_query = world.fake._query  # pyright: ignore[reportPrivateUsage]

    def flaky(params: dict[str, str | int]) -> Any:
        if not params.get("returnCountOnly") and int(params["resultOffset"]) >= 4 and not flaky.healed:  # type: ignore[attr-defined]
            raise transient()
        return original_query(params)

    flaky.healed = False  # type: ignore[attr-defined]
    world.fake._query = flaky  # type: ignore[method-assign]  # pyright: ignore[reportPrivateUsage]
    assert _only(world.run()).state is SourceState.FAILED
    flaky.healed = True  # type: ignore[attr-defined]
    world.fake.calls.clear()
    status = _only(world.run())
    assert status.state is SourceState.OK
    assert (0, 2) not in world.fake.page_calls and (2, 2) not in world.fake.page_calls, "cached pages are not refetched"
    assert json.loads(next((world.out / "runs").glob("*.json")).read_text())["statuses"]


def test_extracting_one_source_leaves_the_files_of_the_others(world: World) -> None:
    """Regression: sources shared one CocoIndex state, so a run of a subset deleted the others' declared files."""
    second = "au_qld_other"
    (world.catalog / "sources" / "au2.yaml").write_text(
        f"{second}:\n  kind: arcgis\n  url: {LAYER_URL}\n  country: AU\n  native_id: site_no\n"
        "  page_size: 2\n  crs: 'EPSG:4283'\n  cadence: weekly\n"
    )
    kw: dict[str, Any] = {
        "out_dir": world.out,
        "catalog_dir": world.catalog,
        "http": world.fake,
        "now": lambda: world.now,
    }
    run_extract(source_ids=[SOURCE, second], **kw)
    other = world.out / "source" / second / "data.parquet"
    assert world.parquet.exists() and other.exists()
    run_extract(source_ids=[second], **kw)
    assert world.parquet.exists() and other.exists()


def test_a_sampled_run_reads_few_rows_says_so_and_cannot_mix_with_a_full_run(world: World, tmp_path: Path) -> None:
    record = world.run(limit=3)
    assert record.sampled == 3 and _only(record).rows == 3
    assert world.fake.page_calls == [(0, 2), (2, 2)]  # two pages cover three rows; the third is never asked for
    assert (world.out / ".sampled").read_text().strip() == "3"
    with pytest.raises(ChangedShapeError, match="holds a sampled run"):
        world.run()
    full = World(tmp_path / "other")
    full.run()
    with pytest.raises(ChangedShapeError, match="holds a full run"):
        full.run(limit=3)
