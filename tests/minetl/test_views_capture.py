"""capture-views folds what it fetched into the table whatever stops the run."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.jobs import views


def test_an_interrupted_capture_leaves_its_tiles_in_the_table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "registry").mkdir()
    pq.write_table(
        pa.table({"site_id": ["AMA-1"], "lon": [145.0], "lat": [-17.0]}), tmp_path / "registry" / "sites.parquet"
    )
    view = SimpleNamespace(cell=5.0, tile_px=4)

    class Connector:
        calls = 0

        def info(self) -> Any:
            return SimpleNamespace(wkid=3857, nodata=-9999.0)

        def export_box(self, box: Any, px: int) -> Any:
            self.calls += 1
            if self.calls == 2:
                raise TimeoutError("the read operation timed out")
            return SimpleNamespace(tiff=b"")

    monkeypatch.setattr(views, "load_entry", lambda *_: SimpleNamespace(kind="arcgis_image", options={}, spec=None))
    monkeypatch.setattr(
        views.ArcgisImageOptions, "model_validate", classmethod(lambda cls, _o: SimpleNamespace(views=view))
    )
    monkeypatch.setattr(views.registry, "build", lambda *_: Connector())
    monkeypatch.setattr(views, "load_source_infos", lambda _c: {"src": SimpleNamespace(licence="CC-BY-4.0")})
    monkeypatch.setattr(views, "needed_tiles", lambda *_: [(0, 0), (1, 0), (2, 0)])
    monkeypatch.setattr(views, "_decode", lambda _tiff, _nodata: np.full((4, 4), 100.0, dtype="float32"))

    with pytest.raises(TimeoutError):
        views.capture_views(root=tmp_path, catalog_dir=tmp_path, source_id="src", http=None, staging=None)  # type: ignore[arg-type]

    table = pq.read_table(tmp_path / "imagery" / "elevation_tiles.parquet")
    assert [(r["tx"], r["ty"], r["status"]) for r in table.to_pylist()] == [(0, 0, "ok")]
    assert not (tmp_path / "imagery" / "elevation_tiles.parts").exists()


def test_compact_keeps_the_last_row_of_a_tile_across_files(tmp_path: Path):
    def rows(tx: list[int], elev: bytes) -> pa.Table:
        n = len(tx)
        return pa.Table.from_pylist(
            [
                {"source_id": "src", "wkid": 3857, "cell": 5.0, "tile_px": 4, "tx": x, "ty": 0, "status": "ok",
                 "nodata_share": 0.0, "elev_min_m": 0.0, "elev_max_m": 1.0, "elev_dm": elev, "licence": "CC-BY-4.0",
                 "commercial_use": True}
                for x in tx
            ][:n],
            schema=views.TILE_SCHEMA,
        )  # fmt: skip

    imagery = tmp_path / "imagery"
    (imagery / "elevation_tiles.parts").mkdir(parents=True)
    pq.write_table(rows([0, 1], b"old"), imagery / "elevation_tiles.parquet")
    pq.write_table(rows([1, 2], b"mid"), imagery / "elevation_tiles.parts" / "000000.parquet")
    pq.write_table(rows([2], b"new"), imagery / "elevation_tiles.parts" / "000001.parquet")

    assert views.compact(tmp_path) == 3
    table = pq.read_table(imagery / "elevation_tiles.parquet")
    assert {r["tx"]: r["elev_dm"] for r in table.to_pylist()} == {0: b"old", 1: b"mid", 2: b"new"}
    assert table.schema.metadata[b"minetl.table"] == b"imagery/elevation_tiles"
    assert not (imagery / "elevation_tiles.parts").exists()
