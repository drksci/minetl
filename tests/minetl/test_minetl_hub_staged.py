"""The `hub_staged` connector and a multi-layer source through extraction: staged by hash, read with no network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
import yaml
import zstandard
from fakes import FakeArcgis, recorded_features, recorded_layer

from minetl.connectors.hub_staged import HubStagedConnector, acquire
from minetl.connectors.staged import LAYER_SUFFIX, ROWS_SUFFIX, LayerPin, layer_path, staged_sha256
from minetl.core.errors import ChangedShapeError, RefusedError, UpstreamError
from minetl.core.status import Outcome, SourceState
from minetl.sources.extract import run_extract

PRODUCT = "demo_product"


def _pin(bucket: dict[str, bytes], table: str, rows: list[dict[str, Any]]) -> LayerPin:
    layer = json.dumps(recorded_layer()).encode()
    ndjson = "".join(json.dumps(r) + "\n" for r in rows).encode()
    pin = LayerPin(layer=hashlib.sha256(layer).hexdigest(), rows=hashlib.sha256(ndjson).hexdigest())
    bucket[f"{PRODUCT}/{table}/{pin.layer}{LAYER_SUFFIX}"] = layer
    bucket[f"{PRODUCT}/{table}/{pin.rows}{ROWS_SUFFIX}"] = zstandard.ZstdCompressor().compress(ndjson)
    return pin


class FakeBucket:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.downloads: list[str] = []

    def download(self, path: str, dest: Path) -> None:
        if path not in self.files:
            raise UpstreamError(f"no file {path}", status=404)
        self.downloads.append(path)
        dest.write_bytes(self.files[path])


def _world(tmp: Path, groups: dict[str, list[dict[str, Any]]], **entry: Any) -> tuple[Path, Path, FakeBucket]:
    files: dict[str, bytes] = {}
    pins = {t: _pin(files, t, rows) for t, rows in groups.items()}
    catalog = tmp / "catalog"
    (catalog / "sources").mkdir(parents=True)
    body = {
        "kind": "hub_staged",
        "url": "https://example.test/MapServer/1",
        "country": "AU",
        "native_id": "site_no",
        "product": PRODUCT,
        "tables": list(groups),
        "pins": {t: p.model_dump() for t, p in pins.items()},
        "crs": "EPSG:4283",
        **entry,
    }
    (catalog / "sources" / "x.yaml").write_text(yaml.safe_dump({"xx_yy_demo": body}))
    (catalog / "countries.yaml").write_text("AU:\n  bbox: [96.0, -55.0, 168.0, -8.0]\n")
    return tmp / "root", catalog, FakeBucket(files)


def _two() -> dict[str, list[dict[str, Any]]]:
    rows = recorded_features()
    return {"1": rows[:3], "2": rows[3:]}


def test_acquire_stages_each_pinned_file_once_checked_by_hash(tmp_path: Path) -> None:
    root, catalog, bucket = _world(tmp_path, _two())
    from minetl.sources.catalogue import load_entry

    entry = load_entry(catalog, "xx_yy_demo")
    assert acquire(root, PRODUCT, entry.pins, bucket) == 4
    assert acquire(root, PRODUCT, entry.pins, bucket) == 0 and len(bucket.downloads) == 4
    pin = entry.pins["1"]
    assert staged_sha256(layer_path(root, PRODUCT, "1", pin.rows, ROWS_SUFFIX), ROWS_SUFFIX) == pin.rows


def test_acquire_refuses_bytes_that_are_not_the_pin(tmp_path: Path) -> None:
    root, catalog, bucket = _world(tmp_path, _two())
    from minetl.sources.catalogue import load_entry

    entry = load_entry(catalog, "xx_yy_demo")
    key = f"{PRODUCT}/1/{entry.pins['1'].layer}{LAYER_SUFFIX}"
    bucket.files[key] = b"{}"
    with pytest.raises(ChangedShapeError):
        acquire(root, PRODUCT, entry.pins, bucket)
    assert not layer_path(root, PRODUCT, "1", entry.pins["1"].layer, LAYER_SUFFIX).exists()


def test_a_pinned_file_that_is_not_staged_is_refused_not_refetched(tmp_path: Path) -> None:
    root, _catalog, _bucket = _world(tmp_path, {"1": recorded_features()[:2]})
    pin = LayerPin(layer="0" * 64, rows="1" * 64)
    with pytest.raises(RefusedError):
        HubStagedConnector(root, PRODUCT, "1", pin).probe()


def test_pages_come_in_file_order_with_the_features_as_served(tmp_path: Path) -> None:
    rows = recorded_features()
    root, catalog, bucket = _world(tmp_path, {"1": rows})
    from minetl.sources.catalogue import load_entry

    entry = load_entry(catalog, "xx_yy_demo")
    acquire(root, PRODUCT, entry.pins, bucket)
    reader = HubStagedConnector(root, PRODUCT, "1", entry.pins["1"], page_size=4)
    pages = list(reader.pages())
    assert [len(json.loads(p.body)["features"]) for p in pages] == [4, 2]
    assert [f for p in pages for f in json.loads(p.body)["features"]] == rows
    assert reader.probe().strong and reader.count() is None


def _run(root: Path, catalog: Path, bucket: FakeBucket, when: int = 0) -> Any:
    from datetime import UTC, datetime, timedelta

    return run_extract(
        out_dir=root, catalog_dir=catalog, source_ids=["xx_yy_demo"], http=FakeArcgis(),
        now=lambda: datetime(2026, 12, 21, 9, tzinfo=UTC) + timedelta(days=when),
    )  # fmt: skip


def test_a_two_layer_source_writes_a_file_a_layer_and_is_unchanged_on_the_next_run(tmp_path: Path) -> None:
    root, catalog, bucket = _world(tmp_path, _two())
    from minetl.sources.catalogue import load_entry

    acquire(root, PRODUCT, load_entry(catalog, "xx_yy_demo").pins, bucket)
    first = _run(root, catalog, bucket)
    status = first.statuses[0]
    assert (first.outcome, status.state, status.rows, status.requests) == (Outcome.OK, SourceState.OK, 6, 0)
    assert sorted(p.name for p in (root / "source" / "xx_yy_demo").iterdir()) == ["1.parquet", "2.parquet"]
    assert pq.read_metadata(root / "source" / "xx_yy_demo" / "2.parquet").num_rows == 3
    again = _run(root, catalog, bucket, when=8)
    assert (
        again.statuses[0].state is SourceState.UNCHANGED and again.statuses[0].content_sha256 == status.content_sha256
    )


def test_a_key_that_must_be_unique_across_layers_quarantines_the_source_when_it_repeats(tmp_path: Path) -> None:
    rows = recorded_features()
    root, catalog, bucket = _world(tmp_path, {"1": rows[:3], "2": rows[:3]}, native_id_scope="source")
    from minetl.sources.catalogue import load_entry

    acquire(root, PRODUCT, load_entry(catalog, "xx_yy_demo").pins, bucket)
    record = _run(root, catalog, bucket)
    assert record.statuses[0].state is SourceState.QUARANTINED
    assert record.statuses[0].reason_code == "repeated_native_id"
    assert not (root / "source" / "xx_yy_demo").exists()
