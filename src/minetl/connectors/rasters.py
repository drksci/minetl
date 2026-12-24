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
    SERVICE,
    TIFF_STARTS,
    CatalogueUse,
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
from minetl.connectors.ports import DATA, EnvelopedOptions
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, OptionsError, UpstreamError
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
        ("geometry_wkb", pa.binary()),  # the extent the file states, in `crs`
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

    def rows(self) -> pa.Table:
        """The listing's rows, with the columns of `inputs` that it has."""
        tables = cast("Mapping[str, list[pa.Table]]", self.context.known[LISTED])
        return pa.concat_tables(tables[DATA])

    @abstractmethod
    def item_url(self, key: str) -> str:
        """The `url` of the listing's row that the unit of this key came from."""

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows = [
            {
                "key": body.key,
                "item_url": self.item_url(body.key),
                "byte_count": body.data.stat().st_size if isinstance(body.data, Path) else len(body.data),
                "sha256": body.sha256,
                **_header(body.data),
            }
            for body in bodies
        ]
        return {RASTER: pa.Table.from_pylist(rows, schema=RASTER_SCHEMA)}


def _header(data: bytes | Path) -> dict[str, Any]:
    """What a GeoTIFF states of itself; nothing when it cannot be read."""
    import rasterio
    from rasterio.errors import RasterioError

    tiff: Any = rasterio
    try:
        with tiff.open(data if isinstance(data, Path) else io.BytesIO(data), driver="GTiff") as src:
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
        return {}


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
    max_px: int = 2048
    """A window of more pixels a side than this is a square grid of equal images."""


@connector("arcgis_image_windows")
class ArcgisImageWindows(Rasters):
    """The images an ArcGIS image service draws of the envelopes, one for each item that `arcgis_image` lists there."""

    Options = WindowOptions
    options: WindowOptions  # pyright: ignore[reportIncompatibleVariableOverride]
    # an item's columns, by the service's names, and those of the one row of a service with no catalogue
    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {
        DATA: (
            _FOOTPRINT,
            *("objectid", "name", "year", "capturestart", "captureend", "res_value", "res_unit", "title"),
            "acq_platform",
            "cell_size",
        )
    }

    def units(self, get: Get) -> Iterator[Unit]:
        wkid = CRS.from_user_input(self.spec.crs).to_epsg() if self.spec.crs else None
        seen: set[str] = set()
        for box, item, cell in self._wanted():
            for piece, size in pieces(box, cell, self.options.max_px):
                edges = ",".join(f"{edge:.2f}" for edge in piece)
                key = f"{item.object_id if item else SERVICE}:{edges}@{cell:g}"
                if key in seen:
                    continue
                seen.add(key)
                params = export_params(piece, size, cast("int", wkid), item)
                ask = Ask(f"{self._url}/exportImage", params, max_bytes=self.options.max_bytes)
                captured = item.capture_end_ms if item else None
                yield Unit(RASTER, key, ask, TIFF, version=None if captured is None else str(captured))

    def _wanted(self) -> Iterator[tuple[Box, ImageItem | None, float]]:
        """Each envelope with each item to draw there, or with the service itself, and the cell to draw it at."""
        boxes, rows = self.boxes(), self.rows()
        has_items = "objectid" in rows.column_names
        if has_items is (self.options.catalogue is CatalogueUse.NONE):  # the service's own mosaic is drawn by neither
            raise ChangedShapeError(
                f"{self.spec.source_id}: options.catalogue is {self.options.catalogue.value}, and the listing "
                f"{'has items' if has_items else 'holds only the service itself'}"
            )
        if not has_items:
            cell = self.options.cell or float(rows["cell_size"][0].as_py())
            yield from ((box, None, cell) for box in boxes)
            return
        tree = shapely.STRtree(shapely.from_wkb(rows[_FOOTPRINT].to_pylist()))
        attributes = rows.drop_columns([_FOOTPRINT])
        for box in boxes:
            centre = shapely.Point((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            under = [int(i) for i in tree.query(centre, predicate="intersects")]
            items = [item_of(_as_served(row)) for row in attributes.take(under).to_pylist()]
            for item in picked(sorted(items, key=lambda i: i.object_id), self.options):
                cell = self.options.cell or item.res_m
                if not cell:
                    raise ChangedShapeError(f"{self.spec.source_id}: item {item.object_id} states no resolution")
                yield box, item, cell

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        """The window in the service's own pixel type. An answer that is no image is that window's failure."""
        info = info_of(get(Ask(self._url, {"f": "json"}, hold=True)).body)
        params = dict(unit.ask.params or {})
        if params["bboxSR"] != info.wkid:
            raise ChangedShapeError(f"{self.spec.source_id}: the service is in EPSG:{info.wkid}, not {self.spec.crs}")
        fetched = super().fetch(replace(unit, ask=replace(unit.ask, params=params | pixel_params(info))), get)
        (body,) = cast("tuple[bytes | Path]", fetched.bodies)
        if not _start(body).startswith(TIFF_STARTS):
            _raise_for(body.read_bytes() if isinstance(body, Path) else body)
        return fetched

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


def _start(body: bytes | Path) -> bytes:
    if isinstance(body, bytes):
        return body[:4]
    with body.open("rb") as file:
        return file.read(4)


def _raise_for(answer: bytes) -> None:
    """The ArcGIS error served in place of an image: a busy server and a refusal as they are, else this window's own."""
    try:
        arcgis_json(answer)
    except ChangedShapeError as error:
        raise UpstreamError(str(error)) from None
    raise UpstreamError(f"exportImage gave no image ({len(answer)} bytes)")
