"""The `cog_grid` connector and the capture behind a finer source, on a synthetic GeoTIFF served by ranges."""

from __future__ import annotations

import io
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from minetl.connectors import registry
from minetl.connectors.cog_grid import CogGridConnector
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, ViewOptions
from minetl.core.errors import UpstreamError
from minetl.core.http import HttpResponse
from minetl.jobs.views import uncovered
from minetl.services.http import Client

URL = "https://dem.example.test"


def _cog() -> bytes:
    """One degree (150E to 151E, 34S to 33S), 360 pixels a side in 128-pixel blocks: the value is the column."""
    band = np.tile(np.arange(360, dtype="float32"), (360, 1))
    with MemoryFile() as mem:
        with mem.open(driver="GTiff", width=360, height=360, count=1, dtype="float32", crs="EPSG:4326", tiled=True,
                      blockxsize=128, blockysize=128, compress="deflate",
                      transform=from_origin(150, -33, 1 / 360, 1 / 360)) as dst:  # fmt: skip
            dst.write(band, 1)
        return mem.read()


class Served:
    def __init__(self) -> None:
        self.body = _cog()
        self.ranges: list[tuple[str, int, int]] = []

    def get(self, url: str, *a: Any, byte_range: tuple[int, int] | None = None, **k: Any) -> HttpResponse:
        assert byte_range is not None, "a cell is only ever read by ranges"
        if "S34_E150" not in url:
            raise UpstreamError("HTTP 404", status=404)
        first, last = byte_range
        self.ranges.append((url, first, last))
        part = self.body[first : last + 1]
        head = {"content-range": f"bytes {first}-{first + len(part) - 1}/{len(self.body)}"}
        return HttpResponse(206, head, part)


def _connector(http: Served) -> CogGridConnector:
    spec = ConnectorSpec(
        source_id="xx_yy_dem", kind="cog_grid", url=URL, options={"tile": "{ns}{lat:02d}_{ew}{lon:03d}.tif"}
    )
    built = registry.build(spec, ConnectorContext(http=http, staging=None))  # type: ignore[arg-type]
    assert isinstance(built, CogGridConnector)
    return built


def test_a_box_is_the_files_own_pixels_and_a_cell_with_no_file_has_no_data():
    http = Served()
    c = _connector(http)
    values = c.sample(np.array([150.001, 150.5, 150.999, 152.5]), np.array([-33.5, -33.5, -33.5, -33.5]))
    assert values[:3].tolist() == [0.0, 180.0, 359.0] and np.isnan(values[3])
    fetched = len(http.ranges)
    c.sample(np.array([150.5]), np.array([-33.5]))
    assert len(http.ranges) == fetched, "a block is read once"
    box = c.export_box((16_700_000, -3_990_000, 16_703_840, -3_986_160), 128)  # Web Mercator, inside the degree
    with rasterio.open(io.BytesIO(box.tiff)) as src:
        band = src.read(1)
    assert band.shape == (128, 128) and np.isfinite(band).all() and np.all(np.diff(band, axis=1) >= 0)


def test_only_the_sites_the_finer_source_does_not_cover_are_captured(tmp_path: Path):
    finer = ViewOptions(cell=5.0, tile_px=384)
    (tmp_path / "imagery").mkdir()
    row = {"source_id": "fine", "cell": 5.0, "tile_px": 384, "tx": 8413, "ty": -1, "status": "ok", "nodata_share": 0.0}
    rows = pa.Table.from_pylist([row, {**row, "tx": 8414, "nodata_share": 0.5}])
    pq.write_table(rows, tmp_path / "imagery" / "elevation_tiles.parquet")
    span = 5.0 * 384
    from pyproj import Transformer

    back = Transformer.from_crs(3857, 4326, always_xy=True)
    points = [
        (name, *back.transform((tx + 0.5) * span, -0.5 * span))
        for name, tx in (("held", 8413), ("holey", 8414), ("none", 9000))
    ]
    left = uncovered(tmp_path, "fine", finer, 3857, points, 360.0)
    assert [p[0] for p in left] == ["holey", "none"]


def test_a_byte_range_is_asked_for_and_must_be_served_as_one():
    seen: list[Mapping[str, str]] = []

    class Reply:
        def __init__(self, status: int) -> None:
            self.status, self.headers = status, {}

        def read(self, amt: int = -1) -> bytes:
            return b"abc"

        def __enter__(self) -> Reply:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    for status, ok in ((206, True), (200, False)):

        def opener(req: Any, timeout: float, status: int = status) -> Reply:
            seen.append(dict(req.header_items()))
            return Reply(status)

        client = Client(opener=opener, sleep=lambda _s: None)
        try:
            assert client.get(URL, byte_range=(2, 4)).body == b"abc" and ok
        except UpstreamError:
            assert not ok
    assert seen[0]["Range"] == "bytes=2-4"
