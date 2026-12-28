"""The `arcgis_image` connector: an ArcGIS ImageServer read as native-resolution raster windows.

Any jurisdiction's elevation or imagery service of this protocol is read the same way (Queensland's two LiDAR services
are the first).

It is read by reference. `parse()` gives the table `data` from the publisher's own listing: a row for each item of the
service's catalogue (its attributes, footprint as `geometry_wkb` in the entry's `crs`, and address), paged by object id;
of a service with no catalogue (or `catalogue: none`) one row, the service, with its address, extent in its own system,
cell size and pixel type. No pixel is asked for.

The frozen pipeline's captures (`jobs/capture.py`, `jobs/views.py`) ask it beside that:

- `info()`: the service's own description (pixel type, no-data value, native cell, whether it has a catalogue).
- `items_at(lon, lat)`: the catalogue items (dated surfaces) under a point, newest first; `None` when the service has no
  catalogue to query (the caller then learns coverage from an export and a no-data count, and records that it did).
- `export(window, item)`: one window as a GeoTIFF **exactly as the server drew it**, in the service's own projection, at
  the cell size asked for, with nearest-neighbour sampling, so no pixel is averaged (D124). `item` locks the export to
  one catalogue item (one epoch) instead of the service's default mosaic.

Read-only; all traffic through the shared HTTP client; errors typed as in `connectors.arcgis`.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Literal, cast

import pyarrow as pa
from pydantic import BaseModel, ConfigDict
from pyproj import Transformer

from minetl.connectors.arcgis_layer import (
    ID_CHUNK,
    LayerInfo,
    copyright_texts,
    described,
    object_ids,
    query_params,
    require_rows,
)
from minetl.connectors.arcgis_layer import arcgis_json as _json
from minetl.connectors.arcgis_table import POLYGON, build_table
from minetl.connectors.kind import AUX, Ask, Body, Fetched, Get, Paged, Traits, Unit, beside
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import (
    DATA,
    JSON,
    ConnectorContext,
    ConnectorSpec,
    FilteredOptions,
    Options,
    Probe,
    ViewedOptions,
    own_name,
)
from minetl.connectors.ports import ViewOptions as ViewOptions  # the type of `options.views`
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, UpstreamError
from minetl.core.spatial import box_wkb

WEB_MERCATOR = 3857
MIN_CHUNK = 10  # items; a failing page of the listing is halved down to this (footprints can make 100 items 40 MB)
TIFF_STARTS = (b"II*\x00", b"MM\x00*")
CELL_SIZE, MAX_PX = "cell_size", "max_px"  # of the listing's table: the service's own cell, and pixels a side it draws
# the fields of a catalogue's item that are read, by the service's names
ITEM_FIELDS = (OBJECT_ID, NAME, YEAR, CAPTURE_START, CAPTURE_END, RESOLUTION, RESOLUTION_UNIT, TITLE, PLATFORM) = (
    *("objectid", "name", "year", "capturestart", "captureend", "res_value", "res_unit", "title"),
    "acq_platform",
)
SATELLITE = 2  # of `PLATFORM`
SERVICE = "service"  # the service's description, as an `aux` request and as the unit of a service with no catalogue
SERVICE_ROW = pa.schema(
    [
        ("url", pa.string()),
        ("name", pa.string()),
        ("pixel_type", pa.string()),
        (CELL_SIZE, pa.float64()),
        (MAX_PX, pa.int32()),
        ("band_count", pa.int32()),
        ("wkid", pa.int32()),  # of `geometry_wkb` and the cell size
        added("geometry_wkb", pa.binary()),
    ]
)


class ImageInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    pixel_type: str
    nodata: float | None
    native_cell: float  # in the service's projection units
    max_width: int
    max_height: int
    catalogue: bool  # the service answers catalogue queries (`Catalog` capability)
    wkid: int
    copyright: str = ""
    band_count: int | None = None

    @property
    def max_px(self) -> int:
        """Pixels a side of the largest square image the service draws."""
        return min(self.max_width, self.max_height)


class ImageItem(BaseModel):
    """One dated surface in a catalogue. The fields are the service's own; which exist differs by service."""

    model_config = ConfigDict(frozen=True)

    object_id: int
    name: str
    year: int | None = None
    capture_start_ms: int | None = None
    capture_end_ms: int | None = None
    res_m: float | None = None
    title: str = ""
    platform: int | None = None  # where the service has one (aerial 1, satellite 2)


class Window(BaseModel):
    """A square on the ground centred on a position: `half_m` of ground each way, `cell` projected units a pixel."""

    model_config = ConfigDict(frozen=True)

    lon: float
    lat: float
    half_m: float
    cell: float


class Export(BaseModel):
    model_config = ConfigDict(frozen=True)

    tiff: bytes
    width: int
    height: int
    bbox: tuple[float, float, float, float]  # in the service's projection
    wkid: int


def window_bbox(window: Window, wkid: int) -> tuple[tuple[float, float, float, float], int]:
    """The box in the service's projection and its pixel count a side. Web Mercator stretches ground by 1/cos(lat), so
    the box is widened by that factor to cover `half_m` of real ground, and the pixel count follows from the cell."""
    x, y = Transformer.from_crs(4326, wkid, always_xy=True).transform(window.lon, window.lat)
    stretch = 1 / math.cos(math.radians(window.lat)) if wkid == WEB_MERCATOR else 1.0
    half = window.half_m * stretch
    size = round(2 * half / window.cell)
    return (x - half, y - half, x + half, y + half), size


class CatalogueUse(StrEnum):
    ITEMS = "items"
    NONE = "none"


class ItemPick(StrEnum):
    ALL = "all"
    FINEST = "finest"


class ItemOptions(Options):
    catalogue: CatalogueUse = CatalogueUse.ITEMS
    """`none`: the service answers no catalogue query, so coverage is decided by an export."""
    item_max_res_m: float | None = None
    """Items coarser than this (or of unknown cell) are not read."""
    item_pick: ItemPick = ItemPick.ALL
    """`all`: every item under the point; `finest`: the one finest, then newest, then lowest id."""


class ArcgisImageOptions(FilteredOptions, ViewedOptions, ItemOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    study_area: str | None = None
    """The named places (`catalog/minetl/study_areas.yaml`) windows are captured around."""
    window_m: float = 900.0
    """Ground a side of a window; 900 m keeps 0.5 m cells under a service's 2,048-pixel height limit."""
    derive: Literal["terrain", "none"] = "terrain"
    """`terrain`: a one-band elevation window with hillshade, slope and relief; `none`: RGB kept as it is."""
    lidar_max_res_m: float = 2.0
    """A catalogue item at this cell or finer is LiDAR; coarser is a marked fallback."""


@dataclass(frozen=True)
class _Chunk:
    """A page of the listing: `size` of the catalogue's `count` ids from the place `start`."""

    oid: str  # the object id field
    start: int
    size: int
    count: int
    listed: str  # the hash of the ids: places in another list are other pages


@connector("arcgis_image")
class ArcgisImageConnector(Paged):
    """An image service, listed by its catalogue of items or else its description; its pixels are not fetched."""

    traits = Traits(
        storage=(Storage.REFERENCE, Storage.NEVER), is_listing=True, address=r"/rest/services/.*ImageServer"
    )
    Options = ArcgisImageOptions
    at_types = (_Chunk,)
    options: ArcgisImageOptions

    def __init__(self, spec: ConnectorSpec, options: ArcgisImageOptions, context: ConnectorContext) -> None:
        super().__init__(spec, options, context)
        self._url = spec.url.rstrip("/")
        self._info: ImageInfo | None = None

    def _service(self) -> Ask:
        return Ask(self._url, {"f": "json"}, hold=True)

    def _ids(self, get: Get) -> tuple[int, ...]:
        """The catalogue's items; none for a service that answers no catalogue query."""
        info = info_of(get(self._service()).body)
        if not info.catalogue or self.options.catalogue is CatalogueUse.NONE:
            return ()
        return object_ids(get, f"{self._url}/query", self.options.where or "1=1")

    def mark(self, get: Get) -> Mapping[str, Probe]:
        description, ids = get(self._service()).body, self._ids(get)
        fingerprint = f"service={sha256_hex(description)};items={sha256_hex(repr(ids).encode())}"
        return {DATA: Probe(fingerprint=fingerprint, strong=False)}  # an item can change and keep its id

    def units(self, get: Get) -> Iterable[Unit]:
        ids = self._ids(get)
        if not ids:
            yield Unit(DATA, SERVICE, self._service(), JSON)
            return
        layer = LayerInfo.parse(get(self._service()).body, None)
        size = min(ID_CHUNK, layer.max_record_count or ID_CHUNK)
        listed = sha256_hex(",".join(map(str, ids)).encode())
        yield self._page(_Chunk(layer.object_id_field, 0, size, len(ids), listed))

    def _page(self, at: _Chunk) -> Unit:
        """A page by its place. Its ids are filled in when it is fetched, from the listing's held answer."""
        params = query_params("", crs=self.spec.crs, order=at.oid)
        del params["where"]
        params["objectIds"] = ""
        return Unit(DATA, f"ids-{at.start:09d}", Ask(f"{self._url}/query", params, retries=2), JSON, at=at)

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        if unit.at is None:
            return Fetched((get(unit.ask).body,))
        at = cast("_Chunk", unit.at)
        return super().fetch(_naming(unit, self._ids(get)[at.start : at.start + at.size]), get)

    def smaller(self, unit: Unit, error: Exception) -> Unit | None:
        """The first half of the page; the pages after it keep that size."""
        at = cast("_Chunk", unit.at)
        if (size := at.size // 2) < MIN_CHUNK:
            return None
        self._log(f"  items from place {at.start} failed ({error}); trying {size} a page")
        return _naming(replace(unit, at=replace(at, size=size)), _named(unit)[:size])

    def after(self, unit: Unit, body: bytes) -> Unit | None:
        at = cast("_Chunk", unit.at)
        require_rows(body, at.oid, _named(unit))
        following = at.start + at.size
        return self._page(replace(at, start=following)) if following < at.count else None

    def aux(self) -> Mapping[str, Ask]:
        return {SERVICE: self._service()}

    def licences(self, get: Get, page: Body | None) -> Iterable[str]:
        return () if page else copyright_texts(get, self.aux().values())

    def described(self, table: str, bodies: Sequence[Body]) -> Mapping[str, Mapping[str, str]]:
        """Of the catalogue's fields, from the service's description."""
        return described(beside(bodies, SERVICE))

    def describes_late(self) -> bool:
        return True

    def late_descriptions(self, bodies: Sequence[Body]) -> Mapping[str, Mapping[str, Mapping[str, str]]]:
        try:
            if not info_of(beside(bodies, SERVICE)).catalogue:
                return {}  # its one row is ours (`SERVICE_ROW`), of no field the service describes
        except ChangedShapeError:
            return {}  # its decode says why
        said = self.described(DATA, bodies)
        return {DATA: said} if said else {}

    def crs(self, table: str, bodies: Iterable[Body]) -> str | None:
        """Of the items; the row of a service that lists none has its own `wkid`."""
        page = next((b for b in bodies if b.part != AUX), None)
        return self.spec.crs if page and "features" in _json(page.read()) else None

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        held = list(bodies)
        description = beside(held, SERVICE)
        pages = [b for b in held if b.part != AUX]  # each is read as its rows are built, not held: a listing is large
        if not pages or "features" not in _json(pages[0].read()):
            return {DATA: self._service_row(description)}
        return {DATA: self._items(description, (b.read() for b in pages))}

    def _items(self, description: bytes, pages: Iterable[bytes]) -> pa.Table:
        """A row an item, each with its address and the service's own cell and limit, which an export needs."""
        layer, info = LayerInfo.parse(description, None), info_of(description)
        table = build_table(layer.model_copy(update={"geometry_type": POLYGON}), pages)
        addresses = [f"{self._url}/{oid}" for oid in table.column(layer.object_id_field).to_pylist()]
        for name, column in (
            ("url", pa.array(addresses, type=pa.string())),
            (CELL_SIZE, pa.repeat(pa.scalar(info.native_cell, pa.float64()), table.num_rows)),
            (MAX_PX, pa.repeat(pa.scalar(info.max_px, pa.int32()), table.num_rows)),
        ):
            table = table.append_column(added(own_name(name, table.column_names), column.type), column)
        return table

    def _service_row(self, description: bytes) -> pa.Table:
        info, data = info_of(description), _json(description)
        extent = cast("dict[str, Any]", data["extent"])
        try:
            west, south, east, north = (float(extent[k]) for k in ("xmin", "ymin", "xmax", "ymax"))
        except (KeyError, TypeError, ValueError):
            raise ChangedShapeError("the image service states no extent") from None
        row = {
            "url": self._url,
            "name": data.get("name"),
            "pixel_type": info.pixel_type,
            CELL_SIZE: info.native_cell,
            MAX_PX: info.max_px,
            "band_count": data.get("bandCount"),
            "wkid": info.wkid,
            "geometry_wkb": box_wkb(west, south, east, north),
        }
        return pa.Table.from_pylist([row], schema=SERVICE_ROW)

    def info(self) -> ImageInfo:
        if self._info is None:
            self._info = info_of(self.context.http.get(self._url, {"f": "json"}).body)
        return self._info

    def select(self, items: list[ImageItem]) -> list[ImageItem]:
        return picked(items, self.options)

    def items_at(self, lon: float, lat: float, *, filtered: bool = True) -> list[ImageItem] | None:
        """The catalogue items under a point; `filtered=False` ignores `where` (to say what was passed over)."""
        info = self.info()
        if not info.catalogue:
            return None
        x, y = Transformer.from_crs(4326, info.wkid, always_xy=True).transform(lon, lat)
        reply = self.context.http.get(
            f"{self._url}/query",
            {
                "geometry": json.dumps({"x": x, "y": y, "spatialReference": {"wkid": info.wkid}}),
                "geometryType": "esriGeometryPoint",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "*",
                "returnGeometry": "false",
                "f": "json",
                **({"where": self.options.where} if filtered and self.options.where else {}),
            },
        )
        data = _json(reply.body)
        features = cast("list[dict[str, Any]]", data.get("features") or [])
        items = [item_of(cast("dict[str, Any]", f.get("attributes") or {})) for f in features]
        return sorted(items, key=lambda i: (-(i.capture_end_ms or 0), i.object_id))

    def export(self, window: Window, item: ImageItem | None = None) -> Export:
        bbox, size = window_bbox(window, self.info().wkid)
        return self.export_box(bbox, size, item)

    def export_box(self, bbox: tuple[float, float, float, float], size: int, item: ImageItem | None = None) -> Export:
        """One square box in the service's projection, `size` pixels a side, sampled nearest-neighbour: at a cell
        coarser than the native one this is a decimated view (every pixel a native sample, none averaged)."""
        info = self.info()
        if size > min(info.max_width, info.max_height):
            raise ChangedShapeError(
                f"a {size}-pixel window exceeds the service's {info.max_width}x{info.max_height} limit"
            )
        params = export_params(bbox, size, info.wkid, item) | pixel_params(info)
        reply = self.context.http.get(f"{self._url}/exportImage", params)
        if not reply.body.startswith(TIFF_STARTS):
            raise UpstreamError(f"exportImage did not return a TIFF ({len(reply.body)} bytes)")
        return Export(tiff=reply.body, width=size, height=size, bbox=bbox, wkid=info.wkid)


def _named(unit: Unit) -> list[int]:
    """The items a page of the listing asks for."""
    return [int(i) for i in str((unit.ask.params or {})["objectIds"]).split(",")]


def _naming(unit: Unit, ids: Iterable[int]) -> Unit:
    params = dict(unit.ask.params or {}) | {"objectIds": ",".join(str(i) for i in ids)}
    return replace(unit, ask=replace(unit.ask, params=params))


def picked(items: list[ImageItem], options: ItemOptions) -> list[ImageItem]:
    """The items to read: those at `item_max_res_m` or finer, then (`item_pick: finest`) the single best one."""
    cap = options.item_max_res_m
    kept = [i for i in items if cap is None or (i.res_m is not None and i.res_m <= cap)]
    if options.item_pick is ItemPick.FINEST:
        kept = sorted(kept, key=lambda i: (i.res_m or 99.0, -(i.capture_end_ms or 0), i.object_id))[:1]
    return kept


def export_params(
    bbox: tuple[float, float, float, float], size: int, wkid: int, item: ImageItem | None = None
) -> dict[str, str | int]:
    """What `exportImage` is asked for a square box, `size` pixels a side; `item` locks it to that one."""
    params: dict[str, str | int] = {
        "f": "image",
        "bbox": ",".join(f"{v:.6f}" for v in bbox),
        "bboxSR": wkid,
        "imageSR": wkid,
        "size": f"{size},{size}",
        "format": "tiff",
        "interpolation": "RSP_NearestNeighbor",
    }
    if item is not None:
        params["mosaicRule"] = json.dumps({"mosaicMethod": "esriMosaicLockRaster", "lockRasterIds": [item.object_id]})
    return params


def pixel_params(info: ImageInfo) -> dict[str, str | int]:
    """The service's own pixel type and no-data value, so that an export converts neither."""
    params: dict[str, str | int] = {"pixelType": info.pixel_type}
    if info.nodata is not None:
        params["noData"] = str(int(info.nodata)) if float(info.nodata).is_integer() else str(info.nodata)
    return params


def info_of(description: bytes) -> ImageInfo:
    data = _json(description)
    try:
        return ImageInfo(
            pixel_type=str(data["pixelType"]),
            nodata=cast("float | None", data.get("noDataValue")),
            native_cell=float(data["pixelSizeX"]),
            max_width=int(data["maxImageWidth"]),
            max_height=int(data["maxImageHeight"]),
            catalogue="Catalog" in str(data.get("capabilities", "")),
            wkid=int(cast("dict[str, Any]", data["extent"]["spatialReference"]).get("latestWkid", WEB_MERCATOR)),
            copyright=str(data.get("copyrightText", "")),
            band_count=cast("int | None", data.get("bandCount")),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ChangedShapeError(f"image service metadata is incomplete: {type(exc).__name__}: {exc}") from None


def item_of(a: dict[str, Any]) -> ImageItem:
    def whole(field: str) -> int | None:
        value = a.get(field)
        return value if isinstance(value, int) else None

    res = a.get(RESOLUTION)
    unit = {1: 0.001, 2: 0.01, 3: 1.0}.get(whole(RESOLUTION_UNIT) or 0, 1.0)
    return ImageItem(
        object_id=int(a[OBJECT_ID]),
        name=str(a.get(NAME, "")),
        year=whole(YEAR),
        capture_start_ms=whole(CAPTURE_START),
        capture_end_ms=whole(CAPTURE_END),
        res_m=float(res) * unit if isinstance(res, int | float) else None,
        title=str(a.get(TITLE, "")),
        platform=whole(PLATFORM),
    )
