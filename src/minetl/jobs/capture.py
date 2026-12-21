"""Capture native-resolution raster windows around the points of a study area (ES2, D124).

For any `arcgis_image` source.

A window larger than the service's export limit is read as a grid of exports (each kept as an original) laid edge to
edge into one raster, pixel for pixel; `tiles` says how many. `derive: none` keeps an RGB service's window as one COG
(`rgb`) instead of deriving terrain; `item_where`, `item_max_res_m` and `item_pick` select the catalogue items read.
For each point and each surface the service holds there (every dated catalogue item, or the default mosaic when
it has no catalogue), one window is exported **at the item's native cell with no resampling**, kept byte for byte as the
raw original (`originals/<sha256>.tif`, addressed by hash and recorded by request in `source/<id>/data.parquet`), and
the products are derived from it (`imagery/files/<point>/<source_id>/<item>/<product>.tif`, a COG each). One row per
point and surface goes in `imagery/terrain_products.parquet` with the bytes it cost, the share of no-data, and the
measurements. Coverage is decided from the service's catalogue when it has one, otherwise from the export itself, and
either way the row says which. A surface coarser than `lidar_max_res_m` is stored as a marked fallback, never as LiDAR.

The file carries no clock: the same service answers give the same bytes. The retrieval time is in the run record.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
import hashlib
import json
import math
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.arcgis_image import (
    ArcgisImageConnector,
    ArcgisImageOptions,
    Export,
    ImageInfo,
    ImageItem,
    Window,
    window_bbox,
)
from minetl.connectors.ports import ConnectorContext
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import MinetlError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.facets.terrain.derive import Derived, derive_rgb, derive_terrain
from minetl.sources.catalogue import SourceEntry, load_entry, load_source_infos
from minetl.sources.study import load_study_area

NO_DATA_ENOUGH = 0.999  # an export that is nearly all no-data means the service has nothing at that point

REQUEST_SCHEMA = pa.schema(
    [
        pa.field("point", pa.string()),
        pa.field("item_id", pa.int64()),
        pa.field("item_name", pa.string()),
        pa.field("params", pa.string()),
        pa.field("sha256", pa.string()),
        pa.field("bytes", pa.int64()),
        pa.field("media_type", pa.string()),
    ]
)
PRODUCT_SCHEMA = pa.schema(
    [
        pa.field("point", pa.string()),
        pa.field("source_id", pa.string()),
        pa.field("status", pa.string()),  # ok | no_data | no_coverage (the catalogue lists nothing at the point)
        pa.field("coverage_decided_by", pa.string()),  # catalogue | export
        pa.field("item_id", pa.int64()),
        pa.field("item_name", pa.string()),
        pa.field("epoch_year", pa.int32()),
        pa.field("capture_start", pa.string()),
        pa.field("capture_end", pa.string()),
        pa.field("native_res_m", pa.float64()),
        pa.field("request_cell", pa.float64()),
        pa.field("ground_cell_m", pa.float64()),
        pa.field("effective_resolution_m", pa.float64()),
        pa.field(
            "basis", pa.string()
        ),  # native | duplicated_cells | source_resolution: how effective resolution was decided
        pa.field("window_m", pa.float64()),
        pa.field("width_px", pa.int32()),
        pa.field("height_px", pa.int32()),
        pa.field("lidar", pa.bool_()),
        pa.field("fallback", pa.bool_()),
        pa.field("nodata_share", pa.float64()),
        pa.field("elev_min_m", pa.float64()),
        pa.field("elev_max_m", pa.float64()),
        pa.field("elev_mean_m", pa.float64()),
        pa.field("relief_m", pa.float64()),
        pa.field("slope_mean_deg", pa.float64()),
        pa.field("slope_max_deg", pa.float64()),
        pa.field("raw_sha256", pa.string()),
        pa.field("raw_bytes", pa.int64()),
        pa.field("product_bytes", pa.int64()),
        pa.field("products", pa.list_(pa.string())),
        pa.field("licence", pa.string()),
        pa.field("commercial_use", pa.bool_()),
        pa.field("note", pa.string()),  # why a point has no surface (what the service held and why it was passed over)
        pa.field("tiles", pa.int32()),  # exports a window needed when it exceeds the service's size limit
    ]
)


@dataclass(frozen=True)
class CaptureResult:
    source_id: str
    points: int
    surfaces: int  # rows with status ok
    raw_bytes: int
    product_bytes: int
    no_coverage: int
    requests: int


def _iso(ms: int | None) -> str | None:
    if ms is None:
        return None
    from datetime import UTC, datetime

    return datetime.fromtimestamp(ms / 1000, tz=UTC).date().isoformat()


def capture_windows(
    *,
    out_dir: Path,
    catalog_dir: Path,
    source_id: str,
    http: HttpClient,
    staging: ObjectStore,
    area_name: str | None = None,
    points: dict[str, tuple[float, float]] | None = None,
    window_m: float | None = None,
) -> CaptureResult:
    entry = load_entry(catalog_dir, source_id)
    if entry.kind != "arcgis_image":
        raise MinetlError(f"{source_id}: a capture needs kind arcgis_image")
    options = ArcgisImageOptions.model_validate(entry.options)
    options = options.model_copy(
        update={"window_m": window_m} if window_m is not None else {}
    )  # the command line overrides the entry's window
    if options.study_area is None and area_name is None:
        raise MinetlError(f"{source_id}: a capture needs options.study_area")
    area = load_study_area(catalog_dir, area_name or options.study_area)  # a run may name another area than the entry
    sites = dict(sorted((points or area.points).items()))
    connector = cast("ArcgisImageConnector", registry.build(entry.spec, ConnectorContext(http=http, staging=staging)))
    info = connector.info()
    info_licence = load_source_infos(catalog_dir)[source_id].licence or "unknown"
    licence = (info_licence, not info_licence.upper().startswith("CC-BY-NC"))
    requests: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    raw_dir = out_dir / "originals"
    raw_dir.mkdir(parents=True, exist_ok=True)

    for point, (lon, lat) in sites.items():
        items = connector.items_at(lon, lat)
        decided = "catalogue" if items is not None else "export"
        surfaces: list[ImageItem | None] = [None] if items is None else list(connector.select(items))
        row = partial(_row, entry=entry, decided=decided, licence=licence, window_m=options.window_m)
        if not surfaces:
            rows.append(row(point, status="no_coverage", note=_passed_over(connector, lon, lat, items)))
            continue
        for item in surfaces:
            native = item.res_m if item and item.res_m else None
            cell = native or info.native_cell
            window = Window(lon=lon, lat=lat, half_m=options.window_m / 2, cell=cell)
            exports, tiff = _export_window(connector, window, item, info)
            sha = _raw_sha(exports)
            for export in exports:
                tile_sha = hashlib.sha256(export.tiff).hexdigest()
                (raw_dir / f"{tile_sha}.tif").write_bytes(export.tiff)
                requests.append(
                    {
                        "point": point,
                        "item_id": item.object_id if item else None,
                        "item_name": item.name if item else None,
                        "params": json.dumps(
                            {"bbox": export.bbox, "size": [export.width, export.height], "cell": cell}
                        ),
                        "sha256": tile_sha,
                        "bytes": len(export.tiff),
                        "media_type": "image/tiff",
                    }
                )
            raw = (sha, sum(len(e.tiff) for e in exports))
            derived = (
                derive_rgb(tiff, latitude=lat)
                if options.derive == "none"
                else derive_terrain(tiff, latitude=lat, nodata=info.nodata, source_res_m=item.res_m if item else None)
            )
            m = derived.measurements
            # a service with no catalogue cannot say what it drew: its resolution at the point is unknown, not LiDAR
            lidar = None if item is None else (item.res_m or 99) <= options.lidar_max_res_m
            if m.nodata_share >= NO_DATA_ENOUGH:
                rows.append(row(point, status="no_data", item=item, raw=raw, tiles=len(exports)))
                continue
            folder = f"imagery/files/{point}/{source_id}/{item.object_id if item else 'default'}"
            names, nbytes = _write_products(out_dir, folder, derived)
            rows.append(
                row(
                    point,
                    status="ok",
                    item=item,
                    raw=raw,
                    cell=cell,
                    native=native,
                    measurements=m,
                    lidar=lidar,
                    products=(names, nbytes),
                    tiles=len(exports),
                )
            )
    return _write(out_dir, source_id, requests, rows, entry, len(sites))


def _write_products(out_dir: Path, folder: str, derived: Derived) -> tuple[list[str], int]:
    names: list[str] = []
    nbytes = 0
    for product in derived.products:
        target = out_dir / folder / f"{product.name}.tif"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(product.data)
        names.append(f"{folder}/{product.name}.tif")
        nbytes += len(product.data)
    return names, nbytes


def _raw_sha(exports: list[Export]) -> str:
    """The original's hash: the export's own when one export read the window; else the hash of the tiles' hashes in
    reading order (each tile is kept under its own hash in `originals/`)."""
    shas = [hashlib.sha256(e.tiff).hexdigest() for e in exports]
    return shas[0] if len(shas) == 1 else hashlib.sha256("\n".join(shas).encode()).hexdigest()


def _passed_over(connector: ArcgisImageConnector, lon: float, lat: float, kept: list[ImageItem] | None) -> str:
    """Say what the service held under a point when nothing was read: item names, cells and platforms, newest first."""
    options = connector.options
    unfiltered = connector.items_at(lon, lat, filtered=False) or []
    names = ", ".join(
        f"{i.name} ({'?' if i.res_m is None else format(i.res_m, 'g')} m{', satellite' if i.platform == 2 else ''})"
        for i in unfiltered[:8]
    )
    why = []
    if options.item_where:
        why.append(f"filter [{options.item_where}] left {len(kept or [])} of {len(unfiltered)}")
    if options.item_max_res_m is not None:
        why.append(f"none at {options.item_max_res_m:g} m or finer")
    return f"nothing read: {'; '.join(why) or 'no item under the point'}. under the point: {names or 'nothing'}"


def _export_window(
    connector: ArcgisImageConnector, window: Window, item: ImageItem | None, info: ImageInfo
) -> tuple[list[Export], bytes]:
    """The window's exports and the one raster they make. A window within the service's size limit is one export,
    returned as it came. A larger one is a grid of equal square exports at the same cell, laid edge to edge with no
    resampling and cropped to the window; each export is a window of its own, centred so its box is a whole tile."""
    import numpy as np
    from pyproj import Transformer
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin

    (x0, _, _, y1), size = window_bbox(window, info.wkid)
    limit = min(info.max_width, info.max_height)
    if size <= limit:
        one = connector.export(window, item)
        return [one], one.tiff
    k = math.ceil(size / limit)
    t = math.ceil(size / k)
    to_lonlat = Transformer.from_crs(info.wkid, 4326, always_xy=True)
    exports: list[Export] = []
    for r in range(k):
        for c in range(k):
            lon, lat = to_lonlat.transform(x0 + (c * t + t / 2) * window.cell, y1 - (r * t + t / 2) * window.cell)
            stretch = 1 / math.cos(math.radians(lat)) if info.wkid == 3857 else 1.0
            exports.append(
                connector.export(Window(lon=lon, lat=lat, half_m=t * window.cell / 2 / stretch, cell=window.cell), item)
            )
    canvas: np.ndarray | None = None
    crs = None
    for n, e in enumerate(exports):
        with MemoryFile(e.tiff) as mem, mem.open() as src:
            data = src.read()
            crs = src.crs
        if data.shape[1] != t or data.shape[2] != t:
            raise MinetlError(f"a tile came back {data.shape[2]}x{data.shape[1]}, not {t}x{t}")
        if canvas is None:
            canvas = np.zeros((data.shape[0], k * t, k * t), dtype=data.dtype)
        r, c = divmod(n, k)
        canvas[:, r * t : (r + 1) * t, c * t : (c + 1) * t] = data
    assert canvas is not None
    canvas = canvas[:, :size, :size]
    profile: dict[str, Any] = {
        "driver": "GTiff",
        "count": canvas.shape[0],
        "dtype": str(canvas.dtype),
        "width": size,
        "height": size,
        "crs": crs,
        "transform": from_origin(x0, y1, window.cell, window.cell),
        "nodata": info.nodata,
        "bigtiff": "IF_SAFER",
    }
    with MemoryFile() as out:
        with out.open(**profile) as dst:
            dst.write(canvas)
        return exports, out.read()


def _row(
    point: str,
    *,
    entry: SourceEntry,
    window_m: float,
    status: str,
    decided: str,
    licence: tuple[str, bool],
    note: str | None = None,
    tiles: int | None = None,
    item: ImageItem | None = None,
    raw: tuple[str, int] | None = None,
    cell: float | None = None,
    native: float | None = None,
    measurements: Any = None,
    lidar: bool | None = None,
    products: tuple[list[str], int] | None = None,
) -> dict[str, Any]:
    m = measurements
    return {
        "point": point,
        "source_id": entry.source_id,
        "status": status,
        "coverage_decided_by": decided,
        "item_id": item.object_id if item else None,
        "item_name": item.name if item else None,
        "epoch_year": item.year if item else None,
        "capture_start": _iso(item.capture_start_ms) if item else None,
        "capture_end": _iso(item.capture_end_ms) if item else None,
        "native_res_m": native,
        "request_cell": cell,
        "ground_cell_m": m.ground_cell_m if m else None,
        "effective_resolution_m": m.effective_resolution_m if m else None,
        "basis": m.basis if m else None,
        "window_m": window_m,
        "width_px": m.width if m else None,
        "height_px": m.height if m else None,
        "lidar": lidar,
        "fallback": (not lidar) if lidar is not None else None,
        "nodata_share": m.nodata_share if m else None,
        "elev_min_m": m.elev_min_m if m else None,
        "elev_max_m": m.elev_max_m if m else None,
        "elev_mean_m": m.elev_mean_m if m else None,
        "relief_m": m.relief_m if m else None,
        "slope_mean_deg": m.slope_mean_deg if m else None,
        "slope_max_deg": m.slope_max_deg if m else None,
        "raw_sha256": raw[0] if raw else None,
        "raw_bytes": raw[1] if raw else None,
        "product_bytes": products[1] if products else None,
        "products": products[0] if products else None,
        "licence": licence[0],
        "commercial_use": licence[1],
        "note": note,
        "tiles": tiles,
    }


def _write(
    out_dir: Path,
    source_id: str,
    requests: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    entry: SourceEntry,
    points: int,
) -> CaptureResult:
    meta = {"minetl.source_id": source_id, "minetl.url": entry.url, "minetl.entry_sha256": entry.entry_sha256}
    raw = pa.Table.from_pylist(requests, schema=REQUEST_SCHEMA)
    target = out_dir / "source" / source_id / "data.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(parquet_bytes(raw, meta))
    existing = out_dir / "imagery" / "terrain_products.parquet"
    existing.parent.mkdir(parents=True, exist_ok=True)
    kept = []
    if existing.exists():
        import pyarrow.parquet as pq

        old = pq.read_table(existing)  # pyright: ignore[reportUnknownMemberType]
        kept = [r for r in old.to_pylist() if r["source_id"] != source_id]
    merged = pa.Table.from_pylist(
        sorted(kept + rows, key=lambda r: (r["source_id"], r["point"], r["item_id"] or 0)), schema=PRODUCT_SCHEMA
    )
    existing.write_bytes(parquet_bytes(merged, {"minetl.table": "imagery/terrain_products"}))
    ok = [r for r in rows if r["status"] == "ok"]
    return CaptureResult(
        source_id=source_id,
        points=points,
        surfaces=len(ok),
        raw_bytes=sum(r["bytes"] for r in requests),
        product_bytes=sum(r["product_bytes"] or 0 for r in ok),
        no_coverage=sum(1 for r in rows if r["status"] != "ok"),
        requests=len(requests),
    )
