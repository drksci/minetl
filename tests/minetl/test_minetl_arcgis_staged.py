"""Staged layers of the `arcgis` kind (`options.staged`): copied by hash, read with no network, many layers a source."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
import zstandard
from fakes import FakeArcgis, recorded_features, recorded_layer

from minetl.connectors.arcgis import ArcgisConnector, ArcgisOptions
from minetl.connectors.arcgis_staged import LAYER_SUFFIX, ROWS_SUFFIX, LayerPin, StagedLayer, StagedOptions, acquire
from minetl.connectors.ports import ConnectorContext
from minetl.core.arrow import read_parquet
from minetl.core.errors import ChangedShapeError, RefusedError, StoreConflictError, UpstreamError
from minetl.core.paths import staged_path
from minetl.core.status import Outcome, SourceState
from minetl.publish.stores import LocalObjectStore
from minetl.sources.catalogue import load_entry
from minetl.sources.extract import run_extract

PRODUCT = "demo_product"
SOURCE = "xx_yy_demo"


def _pin(origin: LocalObjectStore, table: str, rows: list[dict[str, Any]]) -> LayerPin:
    layer = json.dumps(recorded_layer()).encode()
    ndjson = "".join(json.dumps(r) + "\n" for r in rows).encode()
    pin = LayerPin(layer=hashlib.sha256(layer).hexdigest(), rows=hashlib.sha256(ndjson).hexdigest())
    origin.put(staged_path(PRODUCT, table, pin.layer, LAYER_SUFFIX), layer)
    origin.put(staged_path(PRODUCT, table, pin.rows, ROWS_SUFFIX), zstandard.ZstdCompressor().compress(ndjson))
    return pin


def _two() -> dict[str, list[dict[str, Any]]]:
    rows = recorded_features()
    return {"1": rows[:3], "2": rows[3:]}


class World:
    def __init__(self, tmp: Path, groups: dict[str, list[dict[str, Any]]], **admission: Any) -> None:
        self.origin = LocalObjectStore(tmp / "origin")
        self.staging = LocalObjectStore(tmp / "root")
        self.root = tmp / "root"
        self.pins = {t: _pin(self.origin, t, rows) for t, rows in groups.items()}
        self.options = {
            "layers": list(groups),
            "staged": {"product": PRODUCT, "pins": {t: p.model_dump() for t, p in self.pins.items()}},
        }
        self.catalog = tmp / "catalog"
        (self.catalog / "sources").mkdir(parents=True)
        body = {
            "kind": "arcgis",
            "url": "https://example.test/MapServer",
            "options": self.options,
            "country": "AU",
            "native_id": "site_no",
            "crs": "EPSG:4283",
            "admission": admission,
        }
        (self.catalog / "sources" / "x.yaml").write_text(yaml.safe_dump({SOURCE: body}))
        (self.catalog / "countries.yaml").write_text("AU:\n  bbox: [96.0, -55.0, 168.0, -8.0]\n")

    def staged(self) -> StagedOptions:
        return StagedOptions.model_validate(self.options["staged"])

    def acquire(self) -> int:
        return acquire(PRODUCT, self.staged().pins, self.origin, self.staging)

    def run(self, day: int = 0) -> Any:
        return run_extract(
            out_dir=self.root,
            catalog_dir=self.catalog,
            source_ids=[SOURCE],
            http=FakeArcgis(),
            now=lambda: datetime(2026, 12, 21, 9, tzinfo=UTC) + timedelta(days=day),
        )


def test_acquire_stages_each_pinned_file_once_checked_by_hash(tmp_path: Path) -> None:
    w = World(tmp_path, _two())
    assert w.acquire() == 4 and w.acquire() == 0
    pin = w.pins["1"]
    assert w.staging.exists(staged_path(PRODUCT, "1", pin.rows, ROWS_SUFFIX))


def test_acquire_refuses_bytes_that_are_not_the_pin_and_stages_nothing(tmp_path: Path) -> None:
    w = World(tmp_path, _two())
    path = staged_path(PRODUCT, "1", w.pins["1"].layer, LAYER_SUFFIX)
    w.origin.put(path, b"{}", overwrite=True)
    with pytest.raises(ChangedShapeError):
        w.acquire()
    assert not w.staging.exists(path)


def test_acquire_names_a_file_the_origin_lacks(tmp_path: Path) -> None:
    w = World(tmp_path, _two())
    pins = {**w.staged().pins, "3": LayerPin(layer="0" * 64, rows="1" * 64)}
    with pytest.raises(UpstreamError):
        acquire(PRODUCT, pins, w.origin, w.staging)


def test_the_object_store_never_replaces_different_bytes(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    store.put("a/b", b"1")
    store.put("a/b", b"1")
    with pytest.raises(StoreConflictError):
        store.put("a/b", b"2")
    assert list(store.list("a/")) == ["a/b"] and store.get("missing") is None


def test_a_pinned_file_that_is_not_staged_is_refused_not_refetched(tmp_path: Path) -> None:
    w = World(tmp_path, {"1": recorded_features()[:2]})
    with pytest.raises(RefusedError):
        StagedLayer(w.staging, w.staged(), "1").probe()


def test_pages_come_in_file_order_with_the_features_as_served(tmp_path: Path) -> None:
    rows = recorded_features()
    w = World(tmp_path, {"1": rows})
    w.acquire()
    layer = StagedLayer(w.staging, w.staged(), "1", page_size=4)
    pages = list(layer.pages())
    assert [len(json.loads(p)["features"]) for p in pages] == [4, 2]
    assert [f for p in pages for f in json.loads(p)["features"]] == rows
    assert layer.probe().strong and layer.count() is None


def test_the_connector_decodes_each_layer_to_its_own_table(tmp_path: Path) -> None:
    w = World(tmp_path, _two())
    w.acquire()
    entry = load_entry(w.catalog, SOURCE)
    connector = ArcgisConnector(
        entry.spec,
        ArcgisOptions.model_validate(entry.options),
        ConnectorContext(http=FakeArcgis(), staging=w.staging),
    )
    tables = connector.decode(list(connector.pages()))
    assert {t: v.num_rows for t, v in tables.items()} == {"1": 3, "2": 3}


def test_a_two_layer_source_writes_a_file_a_layer_and_is_unchanged_on_the_next_run(tmp_path: Path) -> None:
    w = World(tmp_path, _two())
    w.acquire()
    first = w.run()
    status = first.statuses[0]
    assert (first.outcome, status.state, status.rows, status.requests) == (Outcome.OK, SourceState.OK, 6, 0)
    assert sorted(p.name for p in (w.root / "source" / SOURCE).iterdir()) == ["1.parquet", "2.parquet"]
    assert read_parquet(w.root / "source" / SOURCE / "2.parquet").num_rows == 3
    again = w.run(day=8)
    assert again.statuses[0].state is SourceState.UNCHANGED
    assert again.statuses[0].content_sha256 == status.content_sha256


def test_a_key_that_must_be_unique_across_layers_quarantines_the_source_when_it_repeats(tmp_path: Path) -> None:
    rows = recorded_features()
    w = World(tmp_path, {"1": rows[:3], "2": rows[:3]}, native_id_unique="source")
    w.acquire()
    record = w.run()
    assert record.statuses[0].state is SourceState.QUARANTINED
    assert record.statuses[0].reason_code == "repeated_native_id"
    assert not (w.root / "source" / SOURCE).exists()
