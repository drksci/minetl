"""The bodies of raster sources, as collections: `cog_grid_files` and `arcgis_image_windows`.

Their listings (`cog_grid`, `arcgis_image`) say what a publisher has and are stored already; the entry's `envelopes` say
where. A unit is one listed thing at one envelope: a whole file of a grid whose footprint touches it, or the image a
service draws of it. Nothing is asked of the publisher to list them.

Both give one table, `raster`: a row for each stored body with what its GeoTIFF header states. The pixels stay in the
body, and nothing is worked out from them.
"""

from __future__ import annotations

import io
import math
import urllib.parse
from abc import abstractmethod
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar, cast

import pyarrow as pa
import shapely
from pyproj import CRS, Transformer

from minetl.connectors.arcgis_image import (
    CELL_SIZE,
    ITEM_FIELDS,
    MAX_PX,
    OBJECT_ID,
    SATELLITE,
    SERVICE,
    TIFF_STARTS,
    CatalogueUse,
    ImageInfo,
    ImageItem,
    ItemOptions,
    export_params,
    info_of,
    item_of,
    picked,
    pixel_params,
)
from minetl.connectors.arcgis_layer import arcgis_json
from minetl.connectors.kind import (
    LISTED,
    Ask,
    Body,
    Collection,
    CollectionOptions,
    Fetched,
    Get,
    Traits,
    Unit,
)
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, EnvelopedOptions, require_crs
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.errors import ChangedShapeError, MinetlError, OptionsError, UpstreamError
from minetl.core.spatial import box_wkb

RASTER = "raster"  # the one resource of both kinds
TIFF = "image/tiff"
WGS84 = 4326  # of the envelopes
_FOOTPRINT = "geometry_wkb"
RASTER_SCHEMA = pa.schema(
    [
        ("key", pa.string()),
        ("item_url", pa.string()),
        ("crs", pa.string()),
        added("geometry_wkb", pa.binary()),  # the extent the file states, in `crs`
        ("width", pa.int32()),
        ("height", pa.int32()),
        ("band_count", pa.int32()),
        ("pixel_type", pa.string()),
        ("nodata", pa.float64()),
        ("byte_count", pa.int64()),
        ("sha256", pa.string()),
    ]
)

Box = tuple[float, float, float, float]


class RasterOptions(CollectionOptions, EnvelopedOptions):
    select: None = None  # pyright: ignore[reportIncompatibleVariableOverride]
    """Not honoured: the envelopes choose."""


class Rasters(Collection):
    """What the two kinds share: the listed rows, the envelopes, and the table."""

    traits = Traits(storage=(Storage.KEEP,), reads_study_area=True)
    Options = RasterOptions
    options: RasterOptions  # pyright: ignore[reportIncompatibleVariableOverride]
    parse_version = "1"

    @property
    def _url(self) -> str:
        return self.spec.url.rstrip("/")

    def boxes(self) -> tuple[Box, ...]:
        """The envelopes in the entry's `crs`, which is that of the listing's footprints."""
        if not self.options.envelopes or not self.spec.crs:
            raise OptionsError(f"{self.spec.source_id}: options.envelopes (or study_area) and crs say what to fetch")
        project = Transformer.from_crs(WGS84, self.spec.crs, always_xy=True).transform
        return tuple((*project(*box[:2]), *project(*box[2:])) for box in self.options.envelopes)

    def crs(self, table: str, bodies: Iterable[Body]) -> str | None:
        return None  # each row has its image's own, in `crs`

    def rows(self) -> pa.Table:
        """The listing's rows, with the columns of `inputs` that it has."""
        tables = cast("Mapping[str, list[pa.Table]]", self.context.known[LISTED])
        return pa.concat_tables(tables[DATA])

    @abstractmethod
    def item_url(self, key: str) -> str:
        """The `url` of the listing's row that the unit of this key came from."""

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        """The body, once it is seen to be a whole GeoTIFF and the one asked for. One that is not is that unit's own
        failure: nothing of it is stored, and a later run asks again."""
        fetched = super().fetch(unit, get)
        (body,) = cast("tuple[bytes | Path]", fetched.bodies)
        if (header := _header(body, is_whole=True)) is None:
            raise self.instead(body)
        self.expect(unit, header, get)
        return fetched

    def instead(self, body: bytes | Path) -> Exception:
        """What an answer that is no whole GeoTIFF is."""
        return UpstreamError(f"no whole GeoTIFF was served ({_size(body)} bytes)")

    def expect(self, unit: Unit, header: Mapping[str, Any], get: Get) -> None:
        """Raise for an image that is not the one asked for."""
        return

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows = [
            {
                "key": body.key,
                "item_url": self.item_url(body.key),
                "byte_count": _size(body.data),
                "sha256": body.sha256,
                **(_header(body.data) or {}),
            }
            for body in bodies
        ]
        return {RASTER: pa.Table.from_pylist(rows, schema=RASTER_SCHEMA)}


def _size(data: bytes | Path) -> int:
    return data.stat().st_size if isinstance(data, Path) else len(data)


def _header(data: bytes | Path, *, is_whole: bool = False) -> dict[str, Any] | None:
    """What a GeoTIFF states of itself; None when it cannot be read, or with `is_whole` when any of its pixels, or of
    its overviews', cannot."""
    import rasterio
    from rasterio.errors import RasterioError

    if not _size(data):
        return None
    tiff: Any = rasterio

    def opened(**options: Any) -> Any:
        return tiff.open(data if isinstance(data, Path) else io.BytesIO(data), driver="GTiff", **options)

    def read_through(src: Any) -> None:
        for _, window in src.block_windows(1):
            src.read(window=window)

    try:
        with opened() as src:
            if is_whole:
                read_through(src)
                for level in range(len(src.overviews(1))):
                    with opened(OVERVIEW_LEVEL=level) as smaller:
                        read_through(smaller)
            return {
                "crs": src.crs.to_string() if src.crs else None,
                "geometry_wkb": box_wkb(*src.bounds),
                "width": src.width,
                "height": src.height,
                "band_count": src.count,
                "pixel_type": src.dtypes[0],
                "nodata": src.nodata,
            }
    except RasterioError:
        return None


@connector("cog_grid_files")
class CogGridFiles(Rasters):
    """Whole files of a grid that `cog_grid` lists: those whose footprint touches an envelope."""

    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {DATA: ("url", _FOOTPRINT)}

    def units(self, get: Get) -> Iterator[Unit]:
        boxes, rows = self.boxes(), self.rows()
        tree = shapely.STRtree(shapely.from_wkb(rows[_FOOTPRINT].to_pylist()))
        touched = {int(i) for box in boxes for i in tree.query(shapely.box(*box), predicate="intersects")}
        for i in sorted(touched):
            url = str(rows["url"][i].as_py())
            if not url.startswith(f"{self._url}/"):
                raise ChangedShapeError(f"{self.spec.source_id}: a listed file is not under the entry's address")
            key = urllib.parse.quote(url.removeprefix(f"{self._url}/"), safe="")  # a key holds no `/`
            # the address names the file, so one that is held is asked for again only under a new address
            yield Unit(RASTER, key, Ask(url, max_bytes=self.options.max_bytes), TIFF, version=url)

    def item_url(self, key: str) -> str:
        return f"{self._url}/{urllib.parse.unquote(key)}"


class WindowOptions(RasterOptions, ItemOptions):
    cell: float | None = None
    """Units of `crs` a pixel; absent: the item's own resolution, or the service's cell when it has no items."""
    satellite_items: bool = False
    """Items the service marks as satellite are drawn too; else they are passed over, whatever the listing let in."""


@connector("arcgis_image_windows")
class ArcgisImageWindows(Rasters):
    """The images an ArcGIS image service draws of the envelopes, one for each item that `arcgis_image` lists there."""

    Options = WindowOptions
    options: WindowOptions  # pyright: ignore[reportIncompatibleVariableOverride]
    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {DATA: (_FOOTPRINT, *ITEM_FIELDS, CELL_SIZE, MAX_PX)}

    def units(self, get: Get) -> Iterator[Unit]:
        wkid = CRS.from_user_input(self.spec.crs).to_epsg() if self.spec.crs else None
        seen: set[str] = set()
        rows = self.rows()
        for box, item, cell in self._wanted(rows):
            for piece, size in pieces(box, cell, rows[MAX_PX][0].as_py()):
                edges = ",".join(f"{edge:.2f}" for edge in piece)
                key = f"{item.object_id if item else SERVICE}:{edges}@{cell:g}"
                if key in seen:
                    continue
                seen.add(key)
                params = export_params(piece, size, cast("int", wkid), item)
                ask = Ask(f"{self._url}/exportImage", params, max_bytes=self.options.max_bytes)
                captured = item.capture_end_ms if item else None
                yield Unit(RASTER, key, ask, TIFF, version=None if captured is None else str(captured))

    def _wanted(self, rows: pa.Table) -> Iterator[tuple[Box, ImageItem | None, float]]:
        """Each envelope with each item to draw there, or with the service itself, and the cell to draw it at. An
        envelope with no such item gives nothing: the listing's own footprints say that nothing is there."""
        boxes = self.boxes()
        has_items = OBJECT_ID in rows.column_names
        if has_items is (self.options.catalogue is CatalogueUse.NONE):  # the service's own mosaic is drawn by neither
            raise ChangedShapeError(
                f"{self.spec.source_id}: options.catalogue is {self.options.catalogue.value}, and the listing "
                f"{'has items' if has_items else 'holds only the service itself'}"
            )
        own_cell = float(rows[CELL_SIZE][0].as_py())
        if not has_items:
            yield from ((box, None, self.options.cell or own_cell) for box in boxes)
            return
        tree = shapely.STRtree(shapely.from_wkb(rows[_FOOTPRINT].to_pylist()))
        attributes = rows.drop_columns([_FOOTPRINT])
        for box in boxes:
            centre = shapely.Point((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            under = pa.array(tree.query(centre, predicate="intersects"), type=pa.int64())
            items = [item_of(_as_served(row)) for row in attributes.take(under).to_pylist()]
            items = [i for i in items if self.options.satellite_items or i.platform != SATELLITE]  # D90
            for item in picked(sorted(items, key=lambda i: i.object_id), self.options):
                yield box, item, self.options.cell or item.res_m or own_cell

    def _info(self, get: Get) -> ImageInfo:
        """The service's description, asked for once a run."""
        return info_of(get(Ask(self._url, {"f": "json"}, hold=True)).body)

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        """The window in the service's own pixel type."""
        info, params = self._info(get), dict(unit.ask.params or {})
        if params["bboxSR"] != info.wkid:
            raise ChangedShapeError(f"{self.spec.source_id}: the service is in EPSG:{info.wkid}, not {self.spec.crs}")
        return super().fetch(replace(unit, ask=replace(unit.ask, params=params | pixel_params(info))), get)

    def instead(self, body: bytes | Path) -> Exception:
        """A busy server and a refusal as they are, else this window's own failure."""
        answer = body.read_bytes() if isinstance(body, Path) else body
        if not answer.startswith(TIFF_STARTS):
            try:
                arcgis_json(answer)
            except ChangedShapeError as error:
                return UpstreamError(str(error))
            except MinetlError as error:
                return error
        return super().instead(body)

    def expect(self, unit: Unit, header: Mapping[str, Any], get: Get) -> None:
        params, bands = dict(unit.ask.params or {}), self._info(get).band_count
        box, size = [float(edge) for edge in str(params["bbox"]).split(",")], str(params["size"])
        if f"{header['width']},{header['height']}" != size:
            raise UpstreamError(f"an image of {header['width']},{header['height']} pixels was served, not {size}")
        if bands is not None and header["band_count"] != bands:
            raise UpstreamError(f"an image of {header['band_count']} bands was served, not {bands}")
        try:
            require_crs(header["crs"], cast("str", self.spec.crs), "the image")
        except ChangedShapeError as error:
            raise UpstreamError(str(error)) from None  # this window's own failure: the others may be right
        half_a_pixel = (box[2] - box[0]) / header["width"] / 2
        served = cast("Any", shapely.from_wkb(header["geometry_wkb"])).bounds
        if any(abs(got - edge) > half_a_pixel for got, edge in zip(served, box, strict=True)):
            raise UpstreamError(f"an image of another place was served: {served}, not {box}")

    def item_url(self, key: str) -> str:
        item = key.partition(":")[0]
        return self._url if item == SERVICE else f"{self._url}/{item}"


def pieces(box: Box, cell: float, max_px: int) -> Iterator[tuple[Box, int]]:
    """The square images that cover a square box, with their pixels a side: the box itself, or when it is over
    `max_px` a square grid of equal ones, edge to edge from its north-west corner."""
    west, south, east, north = box
    size = round((east - west) / cell)
    if size != round((north - south) / cell):
        raise OptionsError(f"an envelope is not square in the entry's crs: {east - west:.2f} by {north - south:.2f}")
    if size <= max_px:
        yield box, size
        return
    count = math.ceil(size / max_px)
    px = math.ceil(size / count)
    span = px * cell
    for row in range(count):
        for column in range(count):
            left, top = west + column * span, north - row * span
            yield (left, top - span, left + span, top), px


def _as_served(row: dict[str, Any]) -> dict[str, Any]:
    """A stored item with its dates as the service gave them, in milliseconds."""
    return {k: round(v.timestamp() * 1000) if isinstance(v, datetime) else v for k, v in row.items()}
