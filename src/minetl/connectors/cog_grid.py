"""The `cog_grid` connector: a raster published as Cloud-Optimised GeoTIFFs, one per cell of a longitude/latitude grid
and named by the cell's south-west corner, read over HTTP range requests (Copernicus DEM GLO-30 on AWS Open Data is the
first).

It is read by reference: `parse()` gives the table `data` from the publisher's list of files (`tile_list`, one cell
name a line), a row a cell with its `name`, the `url` of its file and its footprint as `geometry_wkb` (longitude and
latitude), both worked out from the `tile` pattern. No pixel is asked for.

Like `arcgis_image` it answers `info()` and `export_box()` for `minetl capture-views`. A box is
sampled nearest-neighbour from the files' own pixels (none averaged), at the cell the caller asks for. Only the header
and the internal blocks a box touches are fetched, through the one HTTP client; decoded blocks are kept in memory, so
neighbouring boxes read them once. A cell with no file (open sea) has no data.
"""

from __future__ import annotations

import io
import re
import string
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from typing import NamedTuple

import numpy as np
import pyarrow as pa
from pyproj import Transformer

from minetl.connectors.kind import Ask, Body, Get, Kind, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, ConnectorContext, ConnectorSpec, Probe, ViewedOptions
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, OptionsError, UpstreamError
from minetl.core.http import HttpClient
from minetl.core.spatial import box_wkb

TEXT = "text/plain"
LISTING = pa.schema([("name", pa.string()), ("url", pa.string()), added("geometry_wkb", pa.binary())])
_FIELDS = {"ns": "[NS]", "lat": r"\d+", "ew": "[EW]", "lon": r"\d+"}  # what a `tile` pattern names a cell by
HEADER_BYTES = 65536  # a COG's directories lie at its start: the first request reads them all


class CogGridOptions(ViewedOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    tile: str
    """The file of a cell under `url`: {ns} {lat} {ew} {lon} name its south-west corner."""
    cell_deg: int = 1
    """Degrees a side of a cell."""
    grid_wkid: int = 3857
    """The projected grid views are cut on."""
    tile_list: str | None = None
    """The file under `url` that names the grid's cells, one a line, by which the source is listed."""


def _named(tile: str) -> re.Pattern[str]:
    """What matches a line of the list: the `tile` pattern, or a part of its path, with or without its extension."""
    parts = [tile, *tile.split("/")]
    parts += [p.rsplit(".", 1)[0] for p in parts]
    patterns: list[str] = []
    for part in dict.fromkeys(parts):
        pattern, seen = "", set[str]()
        for literal, field, _, _ in string.Formatter().parse(part):
            pattern += re.escape(literal)
            if field in _FIELDS:
                pattern += (
                    f"(?P={field}_{len(patterns)})"
                    if field in seen
                    else f"(?P<{field}_{len(patterns)}>{_FIELDS[field]})"
                )
                seen.add(field)
        if seen == _FIELDS.keys():
            patterns.append(pattern)
    if not patterns:
        raise OptionsError(f"options.tile names a cell by {', '.join(_FIELDS)}, and {tile!r} does not")
    return re.compile("|".join(patterns))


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
class CogGridConnector(Kind):
    """A grid of Cloud-Optimised GeoTIFFs, listed by the publisher's list of files; its pixels are not fetched."""

    lists_files = (DATA,)
    traits = Traits(storage=(Storage.REFERENCE, Storage.NEVER), is_listing=True, needs_option="tile_list")
    Options = CogGridOptions
    options: CogGridOptions

    def __init__(self, spec: ConnectorSpec, options: CogGridOptions, context: ConnectorContext) -> None:
        super().__init__(spec, options, context)
        self._url = spec.url.rstrip("/")
        self._cells: OrderedDict[tuple[int, int], _Cell | None] = OrderedDict()
        self._blocks: OrderedDict[tuple[int, int, int, int], np.ndarray] = OrderedDict()
        self._to_lonlat = Transformer.from_crs(options.grid_wkid, 4326, always_xy=True)

    def _list(self) -> Ask:
        if not self.options.tile_list:
            raise OptionsError(f"{self.spec.source_id}: options.tile_list names the publisher's list of files; unset")
        return Ask(f"{self._url}/{self.options.tile_list}", hold=True)

    def mark(self, get: Get) -> Mapping[str, Probe]:
        return {DATA: Probe(fingerprint=sha256_hex(get(self._list()).body), strong=True)}

    def units(self, get: Get) -> Iterable[Unit]:
        yield Unit(DATA, "list", self._list(), TEXT)

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        named, degrees = _named(self.options.tile), self.options.cell_deg
        rows: list[dict[str, object]] = []
        for line in (ln.strip() for body in bodies for ln in body.read().decode().splitlines()):
            if not line:
                continue
            found = named.fullmatch(line)
            if found is None:
                raise ChangedShapeError(f"a line of the list is no cell of the `tile` pattern: {line[:80]!r}")
            said = {k.rsplit("_", 1)[0]: v for k, v in found.groupdict().items() if v is not None}
            lat, lon = int(said["lat"]), int(said["lon"])
            south = -lat if said["ns"] == "S" else lat
            west = -lon if said["ew"] == "W" else lon
            url = f"{self._url}/{self.options.tile.format(ns=said['ns'], lat=lat, ew=said['ew'], lon=lon)}"
            cell = box_wkb(west, south, west + degrees, south + degrees)
            rows.append({"name": line, "url": url, "geometry_wkb": cell})
        return {DATA: pa.Table.from_pylist(rows, schema=LISTING)}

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
                self._cells[key] = _Cell(self.context.http, self.file_url(lon_sw, lat_sw))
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
