"""Capture native-resolution raster windows around the points of a study area (ES2, D124).

For any `arcgis_image` source.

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

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.arcgis_image import ArcgisImageConnector, ArcgisImageOptions, ImageItem, Window
from minetl.connectors.ports import ConnectorContext
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import MinetlError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.facets.terrain.derive import derive_terrain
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
) -> CaptureResult:
    entry = load_entry(catalog_dir, source_id)
    if entry.kind != "arcgis_image":
        raise MinetlError(f"{source_id}: a capture needs kind arcgis_image")
    options = ArcgisImageOptions.model_validate(entry.options)
    if options.study_area is None:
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
        surfaces: list[ImageItem | None] = [None] if items is None else list(items)
        if not surfaces:
            rows.append(_row(point, entry, status="no_coverage", decided=decided, licence=licence))
            continue
        for item in surfaces:
            native = item.res_m if item and item.res_m else None
            cell = native or info.native_cell
            window = Window(lon=lon, lat=lat, half_m=options.window_m / 2, cell=cell)
            export = connector.export(window, item)
            sha = hashlib.sha256(export.tiff).hexdigest()
            (raw_dir / f"{sha}.tif").write_bytes(export.tiff)
            requests.append(
                {
                    "point": point,
                    "item_id": item.object_id if item else None,
                    "item_name": item.name if item else None,
                    "params": json.dumps({"bbox": export.bbox, "size": [export.width, export.height], "cell": cell}),
                    "sha256": sha,
                    "bytes": len(export.tiff),
                    "media_type": "image/tiff",
                }
            )
            derived = derive_terrain(
                export.tiff, latitude=lat, nodata=info.nodata, source_res_m=item.res_m if item else None
            )
            m = derived.measurements
            # a service with no catalogue cannot say what it drew: its resolution at the point is unknown, not LiDAR
            lidar = None if item is None else (item.res_m or 99) <= options.lidar_max_res_m
            if m.nodata_share >= NO_DATA_ENOUGH:
                rows.append(
                    _row(
                        point,
                        entry,
                        status="no_data",
                        decided=decided,
                        item=item,
                        licence=licence,
                        raw=(sha, len(export.tiff)),
                    )
                )
                continue
            folder = f"imagery/files/{point}/{source_id}/{item.object_id if item else 'default'}"
            names: list[str] = []
            nbytes = 0
            for product in derived.products:
                target = out_dir / folder / f"{product.name}.tif"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(product.data)
                names.append(f"{folder}/{product.name}.tif")
                nbytes += len(product.data)
            rows.append(
                _row(
                    point,
                    entry,
                    status="ok",
                    decided=decided,
                    item=item,
                    licence=licence,
                    raw=(sha, len(export.tiff)),
                    cell=cell,
                    native=native,
                    measurements=m,
                    lidar=lidar,
                    products=(names, nbytes),
                )
            )
    return _write(out_dir, source_id, requests, rows, entry, len(sites))


def _row(
    point: str,
    entry: SourceEntry,
    *,
    status: str,
    decided: str,
    licence: tuple[str, bool],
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
        "window_m": ArcgisImageOptions.model_validate(entry.options).window_m,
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
