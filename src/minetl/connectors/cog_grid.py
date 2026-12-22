"""The `cog_grid` connector: a raster published as Cloud-Optimised GeoTIFFs, one per cell of a longitude/latitude grid
and named by the cell's south-west corner, read over HTTP range requests (Copernicus DEM GLO-30 on AWS Open Data is the
first).

Like `arcgis_image` it answers `info()` and `export_box()` for `minetl capture-views`, and has no rows. A box is
sampled nearest-neighbour from the files' own pixels (none averaged), at the cell the caller asks for. Only the header
and the internal blocks a box touches are fetched, through the one HTTP client; decoded blocks are kept in memory, so
neighbouring boxes read them once. A cell with no file (open sea) has no data.
"""

from __future__ import annotations

import io
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, NamedTuple

import numpy as np
import pyarrow as pa
from pydantic import BaseModel, ConfigDict
from pyproj import Transformer

from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page, PageCache, Probe, ViewOptions
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, UpstreamError
from minetl.core.http import HttpClient

HEADER_BYTES = 65536  # a COG's directories lie at its start: the first request reads them all


class CogGridOptions(BaseModel):
    """The keys of `options:` this kind reads. Any other key is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # the file of a cell under `url`: {ns} {lat} {ew} {lon} name its south-west corner (N/S, degrees, E/W, degrees)
    tile: str
    cell_deg: int = 1
    grid_wkid: int = 3857  # the projected grid views are cut on
    views: ViewOptions | None = None


READ_AHEAD = 4 * 1024 * 1024
"""Bytes fetched by one ranged GET past the header: about two blocks of a GLO-30 file."""


class _Info(NamedTuple):
    wkid: int
    nodata: float | None


class _Window(NamedTuple):
    tiff: bytes


class _RangeFile(io.RawIOBase):
    """A read-only file over ranged GETs: the header once, then the bytes asked with what follows them. GDAL reads a
    block in many short reads, one after another; each ranged GET takes over a second, so a read past what is held
    fetches `READ_AHEAD` bytes and the next reads are served from them."""

    def __init__(self, http: HttpClient, url: str, head: bytes, size: int) -> None:
        self._http, self._url, self._head, self._size = http, url, head, size
        self._pos = 0
        self._at, self._held = 0, b""  # the last range fetched: its offset and bytes

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self._pos = offset + (0 if whence == 0 else self._pos if whence == 1 else self._size)
        return self._pos

    def read(self, size: int = -1) -> bytes:
        end = self._size if size < 0 else min(self._size, self._pos + size)
        start = self._pos
        if end <= start:
            return b""
        if end <= len(self._head):
            data = self._head[start:end]
        elif self._at <= start and end <= self._at + len(self._held):
            data = self._held[start - self._at : end - self._at]
        else:
            last = min(self._size, max(end, start + READ_AHEAD)) - 1
            self._at, self._held = start, self._http.get(self._url, byte_range=(start, last)).body
            data = self._held[: end - start]
        self._pos = start + len(data)
        return data


class _Cell:
    """One file of the grid: its dataset, held open while its blocks are read."""

    def __init__(self, http: HttpClient, url: str) -> None:
        import rasterio

        first = http.get(url, byte_range=(0, HEADER_BYTES - 1))
        total = first.headers.get("content-range", "").rpartition("/")[2]
        if not total.isdigit():
            raise UpstreamError(f"a range reply without a file size: {url}")
        head, size = first.body, int(total)

        def opener(path: str, mode: str = "rb") -> _RangeFile:
            if not path.endswith(".tif"):
                raise FileNotFoundError(path)  # GDAL probes for sidecar files; there are none
            return _RangeFile(http, url, head, size)

        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            self.src = rasterio.open(url.rsplit("/", 1)[-1], opener=opener)
        self.block_h, self.block_w = self.src.block_shapes[0]

    def block(self, bx: int, by: int) -> np.ndarray:
        from rasterio.windows import Window

        w = min(self.block_w, self.src.width - bx * self.block_w)
        h = min(self.block_h, self.src.height - by * self.block_h)
        window = Window(bx * self.block_w, by * self.block_h, w, h)  # pyright: ignore[reportCallIssue]  no stubs
        band = self.src.read(1, window=window).astype("float32")
        if self.src.nodata is not None:
            band[band == self.src.nodata] = np.nan
        return band


@connector("cog_grid")
class CogGridConnector:
    """A raster protocol: windows, not rows (`pages` and `decode` refuse, as for an image service)."""

    Options = CogGridOptions

    def __init__(self, spec: ConnectorSpec, options: CogGridOptions, context: ConnectorContext) -> None:
        self._url = spec.url.rstrip("/")
        self._http = context.http
        self.options = options
        self.cache: PageCache | None = None
        self._cells: OrderedDict[tuple[int, int], _Cell | None] = OrderedDict()
        self._blocks: OrderedDict[tuple[int, int, int, int], np.ndarray] = OrderedDict()
        self._to_lonlat = Transformer.from_crs(options.grid_wkid, 4326, always_xy=True)

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def row_key(self, table: str) -> str | None:
        return None

    def probe(self) -> Probe:
        return Probe(fingerprint=f"{self._url}/{self.options.tile}", strong=False)  # files of a release do not change

    def count(self) -> int | None:
        return None

    def pages(self) -> Iterator[Page]:
        raise ChangedShapeError("a raster grid is captured as windows (`minetl capture-views`), not extracted as rows")

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        raise ChangedShapeError("a raster grid has no tables")

    def info(self) -> _Info:
        return _Info(self.options.grid_wkid, None)

    def file_url(self, lon_sw: int, lat_sw: int) -> str:
        name = self.options.tile.format(
            ns="N" if lat_sw >= 0 else "S", lat=abs(lat_sw), ew="E" if lon_sw >= 0 else "W", lon=abs(lon_sw)
        )
        return f"{self._url}/{name}"

    def _cell(self, lon_sw: int, lat_sw: int) -> _Cell | None:
        key = (lon_sw, lat_sw)
        if key not in self._cells:
            try:
                self._cells[key] = _Cell(self._http, self.file_url(lon_sw, lat_sw))
            except UpstreamError as exc:
                if exc.status != 404:
                    raise
                self._cells[key] = None
            if len(self._cells) > 16:
                _, old = self._cells.popitem(last=False)
                if old is not None:
                    old.src.close()
        self._cells.move_to_end(key)
        return self._cells[key]

    def _block(self, cell: _Cell, key: tuple[int, int, int, int]) -> np.ndarray:
        if key not in self._blocks:
            self._blocks[key] = cell.block(key[2], key[3])
            if len(self._blocks) > 64:  # 64 blocks of 1024 x 1024 float32: 256 MiB
                self._blocks.popitem(last=False)
        self._blocks.move_to_end(key)
        return self._blocks[key]

    def sample(self, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
        """The files' own values at each position (nearest pixel), NaN where no file or no data."""
        out = np.full(lon.shape, np.nan, dtype="float32")
        d = self.options.cell_deg
        lon_sw, lat_sw = (np.floor(lon / d) * d).astype(int), (np.floor(lat / d) * d).astype(int)
        for key in sorted(set(zip(lon_sw.ravel().tolist(), lat_sw.ravel().tolist(), strict=True))):
            cell = self._cell(*key)
            if cell is None:
                continue
            here = (lon_sw == key[0]) & (lat_sw == key[1])
            t = cell.src.transform
            col = np.clip(np.floor((lon[here] - t.c) / t.a), 0, cell.src.width - 1).astype(int)
            row = np.clip(np.floor((lat[here] - t.f) / t.e), 0, cell.src.height - 1).astype(int)
            values = np.full(col.shape, np.nan, dtype="float32")
            bx, by = col // cell.block_w, row // cell.block_h
            for x, y in sorted(set(zip(bx.tolist(), by.tolist(), strict=True))):
                inside = (bx == x) & (by == y)
                block = self._block(cell, (*key, x, y))
                values[inside] = block[row[inside] - y * cell.block_h, col[inside] - x * cell.block_w]
            out[here] = values
        return out

    def export_box(self, bbox: tuple[float, float, float, float], size: int) -> _Window:
        """One square box of the views' grid, `size` pixels a side, north-up, as a one-band GeoTIFF."""
        from rasterio.io import MemoryFile
        from rasterio.transform import from_bounds

        x0, y0, x1, y1 = bbox
        step = (x1 - x0) / size
        x, y = np.meshgrid(x0 + (np.arange(size) + 0.5) * step, y1 - (np.arange(size) + 0.5) * step)
        lon, lat = self._to_lonlat.transform(x, y)
        band = self.sample(np.asarray(lon), np.asarray(lat))
        with MemoryFile() as mem:
            with mem.open(
                driver="GTiff", width=size, height=size, count=1, dtype="float32", crs=f"EPSG:{self.options.grid_wkid}",
                transform=from_bounds(x0, y0, x1, y1, size, size), nodata=float("nan"),
            ) as dst:  # fmt: skip
                dst.write(band, 1)
            return _Window(mem.read())
