"""The `arcgis_image` connector: an ArcGIS ImageServer read as native-resolution raster windows.

Any jurisdiction's elevation or imagery service of this protocol is read the same way (Queensland's two LiDAR services
are the first). Contract, beside `connectors.ports.Connector`:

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
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Literal, cast

import pyarrow as pa
from pydantic import BaseModel, ConfigDict
from pyproj import Transformer

from minetl.connectors.arcgis_layer import arcgis_json as _json
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page, PageCache, Probe
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, UpstreamError

WEB_MERCATOR = 3857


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
    platform: int | None = None  # `acq_platform` where the service has one (aerial 1, satellite 2)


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


class ViewOptions(BaseModel):
    """Decimated elevation views on a fixed grid of the service's projection, for every site (`minetl capture-views`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cell: float = 5.0  # projected units a pixel (Web Mercator: about 4.5 m of ground in Queensland)
    tile_px: int = 384  # pixels a tile side; tiles are keyed by their grid index, so a tile is fetched once


class ArcgisImageOptions(BaseModel):
    """The keys of `options:` this kind reads. Any other key is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    study_area: str | None = None  # the named places (`catalog/minetl/study_areas.yaml`) windows are captured around
    window_m: float = 900.0  # ground a side; 900 m keeps 0.5 m cells under a service's 2,048-pixel height limit
    derive: Literal["terrain", "none"] = (
        "terrain"  # `terrain`: a one-band elevation window with hillshade, slope, relief; `none`: RGB kept as is
    )
    item_where: str | None = (
        None  # a service-side filter on catalogue items (D90: ortho aerial, never the satellite fill)
    )
    item_max_res_m: float | None = None  # items coarser than this (or of unknown cell) are not read
    item_pick: Literal["all", "finest"] = (
        "all"  # `all`: every item under the point; `finest`: the one finest, then newest, then lowest id
    )
    lidar_max_res_m: float = 2.0  # a catalogue item at this cell or finer is LiDAR; coarser is a marked fallback
    catalogue: str = "items"  # `none`: the service answers no catalogue query, so coverage is decided by an export
    views: ViewOptions | None = None  # set when the service also serves the per-site elevation views


@connector("arcgis_image")
class ArcgisImageConnector:
    """A raster protocol: windows, not rows. It satisfies the connector port's identity (`probe`, `state`) and leaves
    `pages`/`decode` to refuse, because bytes of a raster are captured by `jobs/capture.py`, never tabulated."""

    Options = ArcgisImageOptions

    def __init__(self, spec: ConnectorSpec, options: ArcgisImageOptions, context: ConnectorContext) -> None:
        self._url = spec.url.rstrip("/")
        self._http = context.http
        self.options = options
        self.cache: PageCache | None = None
        self._info: ImageInfo | None = None

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def row_key(self, table: str) -> str | None:
        return None

    def probe(self) -> Probe:
        info = self.info()
        return Probe(fingerprint=f"{info.native_cell};{info.wkid}", strong=False)

    def count(self) -> int | None:
        return None

    def pages(self) -> Iterator[Page]:
        raise ChangedShapeError("an image service is captured as windows (`minetl capture`), not extracted as rows")

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        raise ChangedShapeError("an image service has no tables")

    def info(self) -> ImageInfo:
        if self._info is None:
            data = _json(self._http.get(self._url, {"f": "json"}).body)
            try:
                cell = float(data["pixelSizeX"])
                self._info = ImageInfo(
                    pixel_type=str(data["pixelType"]),
                    nodata=cast("float | None", data.get("noDataValue")),
                    native_cell=cell,
                    max_width=int(data["maxImageWidth"]),
                    max_height=int(data["maxImageHeight"]),
                    catalogue="Catalog" in str(data.get("capabilities", "")),
                    wkid=int(
                        cast("dict[str, Any]", data["extent"]["spatialReference"]).get("latestWkid", WEB_MERCATOR)
                    ),
                    copyright=str(data.get("copyrightText", "")),
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise ChangedShapeError(f"image service metadata is incomplete: {type(exc).__name__}: {exc}") from None
        return self._info

    def select(self, items: list[ImageItem]) -> list[ImageItem]:
        """The items to read: those at `item_max_res_m` or finer, then (`item_pick: finest`) the single best one."""
        cap = self.options.item_max_res_m
        kept = [i for i in items if cap is None or (i.res_m is not None and i.res_m <= cap)]
        if self.options.item_pick == "finest":
            kept = sorted(kept, key=lambda i: (i.res_m or 99.0, -(i.capture_end_ms or 0), i.object_id))[:1]
        return kept

    def items_at(self, lon: float, lat: float, *, filtered: bool = True) -> list[ImageItem] | None:
        """The catalogue items under a point; `filtered=False` ignores `item_where` (to say what was passed over)."""
        info = self.info()
        if not info.catalogue:
            return None
        x, y = Transformer.from_crs(4326, info.wkid, always_xy=True).transform(lon, lat)
        reply = self._http.get(
            f"{self._url}/query",
            {
                "geometry": json.dumps({"x": x, "y": y, "spatialReference": {"wkid": info.wkid}}),
                "geometryType": "esriGeometryPoint",
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "*",
                "returnGeometry": "false",
                "f": "json",
                **({"where": self.options.item_where} if filtered and self.options.item_where else {}),
            },
        )
        data = _json(reply.body)
        features = cast("list[dict[str, Any]]", data.get("features") or [])
        items = [_item(cast("dict[str, Any]", f.get("attributes") or {})) for f in features]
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
        params: dict[str, str | int] = {
            "f": "image",
            "bbox": ",".join(f"{v:.6f}" for v in bbox),
            "bboxSR": info.wkid,
            "imageSR": info.wkid,
            "size": f"{size},{size}",
            "format": "tiff",
            "pixelType": info.pixel_type,
            "interpolation": "RSP_NearestNeighbor",
        }
        if info.nodata is not None:
            params["noData"] = str(int(info.nodata)) if float(info.nodata).is_integer() else str(info.nodata)
        if item is not None:
            params["mosaicRule"] = json.dumps(
                {"mosaicMethod": "esriMosaicLockRaster", "lockRasterIds": [item.object_id]}
            )
        reply = self._http.get(f"{self._url}/exportImage", params)
        if not reply.body.startswith((b"II*\x00", b"MM\x00*")):
            raise UpstreamError(f"exportImage did not return a TIFF ({len(reply.body)} bytes)")
        return Export(tiff=reply.body, width=size, height=size, bbox=bbox, wkid=info.wkid)


def _item(a: dict[str, Any]) -> ImageItem:
    res = a.get("res_value")
    unit = {1: 0.001, 2: 0.01, 3: 1.0}.get(a["res_unit"], 1.0) if isinstance(a.get("res_unit"), int) else 1.0
    return ImageItem(
        object_id=int(a["objectid"]),
        name=str(a.get("name", "")),
        year=a.get("year") if isinstance(a.get("year"), int) else None,
        capture_start_ms=a.get("capturestart") if isinstance(a.get("capturestart"), int) else None,
        capture_end_ms=a.get("captureend") if isinstance(a.get("captureend"), int) else None,
        res_m=float(res) * unit if isinstance(res, int | float) else None,
        title=str(a.get("title", "")),
        platform=a.get("acq_platform") if isinstance(a.get("acq_platform"), int) else None,
    )
