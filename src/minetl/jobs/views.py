"""Decimated elevation views for every site: the surface of each site's 3D scene (`minetl capture-views`).

For any raster source whose entry sets `options.views` (an image service, a grid of Cloud-Optimised GeoTIFFs). Where
`minetl capture` keeps native windows around a few study points (D124), this covers every site of the registry
cheaply: the source's grid is cut into a fixed grid
of square tiles (`views.tile_px` pixels of `views.cell` projected units), and each tile that some site's view
window touches is exported once, sampled nearest-neighbour (every pixel a native sample, none averaged). Tiles are
keyed by grid index, so neighbouring sites share them and a rerun fetches only tiles it does not hold yet. A source
with `views.beyond` fills in behind a finer one: only the sites the finer source's held tiles do not cover.

Output: `imagery/elevation_tiles.parquet`, one row a tile, the elevations as little-endian int16 decimetres,
north-up, row-major, -32768 where the service has no data (0.1 m is far finer than a view's cell). While a run is going it appends part files beside the table
(`imagery/elevation_tiles.parts/`) and folds them in at the end, so an interrupted run keeps what it fetched.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from pyproj import Transformer

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ViewOptions
from minetl.core.errors import MinetlError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.sources.catalogue import load_entry, load_source_infos

TABLE = "imagery/elevation_tiles"
NO_DATA_ENOUGH = 0.999
NODATA_DM = -32768
COVERED_NODATA = 0.05
"""A finer source's tile with more no-data than this does not count as covering a site (`views.beyond`)."""
BLOCK_TILES = 32
"""Tiles are fetched one square of this many a side at a time, so a source that reads in blocks reads each once."""
TILE_SCHEMA = pa.schema(
    [
        pa.field("source_id", pa.string()),
        pa.field("wkid", pa.int32()),
        pa.field("cell", pa.float64()),
        pa.field("tile_px", pa.int32()),
        pa.field("tx", pa.int64()),
        pa.field("ty", pa.int64()),
        pa.field("status", pa.string()),  # ok | no_data
        pa.field("nodata_share", pa.float64()),
        pa.field("elev_min_m", pa.float64()),
        pa.field("elev_max_m", pa.float64()),
        pa.field("elev_dm", pa.binary()),  # int16 LE decimetres, north-up, row-major, NODATA_DM; null when no_data
        pa.field("licence", pa.string()),
        pa.field("commercial_use", pa.bool_()),
    ]
)

TileKey = tuple[int, int]


class _Info(Protocol):
    wkid: int
    nodata: float | None


class _Export(Protocol):
    tiff: bytes


class RasterSource(Protocol):
    """What a connector serving `options.views` answers: its grid's projection, and one box of it as a GeoTIFF."""

    def info(self) -> _Info: ...

    def export_box(self, bbox: tuple[float, float, float, float], size: int) -> _Export: ...


@dataclass(frozen=True)
class ViewsResult:
    source_id: str
    sites: int
    tiles_needed: int
    tiles_fetched: int
    tiles_held: int
    no_data: int


def tile_span(view: ViewOptions) -> float:
    return view.cell * view.tile_px


def tiles_for(x: float, y: float, half: float, view: ViewOptions) -> list[TileKey]:
    """The grid tiles a square of `half` projected units each way around (x, y) touches."""
    span = tile_span(view)
    xs = range(math.floor((x - half) / span), math.floor((x + half) / span) + 1)
    ys = range(math.floor((y - half) / span), math.floor((y + half) / span) + 1)
    return [(tx, ty) for tx in xs for ty in ys]


def needed_tiles(
    points: Iterable[tuple[str, float, float]], wkid: int, view: ViewOptions, window_px: int, first: Sequence[str] = ()
) -> list[TileKey]:
    """Every tile a site's window touches, in a stable order: the tiles of `first` sites, then by grid index."""
    to_xy = Transformer.from_crs(4326, wkid, always_xy=True)
    half = window_px / 2 * view.cell
    wanted = set(first)
    early: dict[TileKey, None] = {}
    rest: set[TileKey] = set()
    for site_id, lon, lat in points:
        x, y = cast("tuple[float, float]", to_xy.transform(lon, lat))
        for key in tiles_for(x, y, half, view):
            if site_id in wanted:
                early[key] = None
            else:
                rest.add(key)
    return list(early) + sorted(rest - set(early), key=lambda k: (k[0] // BLOCK_TILES, k[1] // BLOCK_TILES, k))


def _decode(tiff: bytes, nodata: float | None) -> np.ndarray:
    from rasterio.io import MemoryFile

    with MemoryFile(tiff) as mem, mem.open() as src:
        band = src.read(1).astype("float32")
        nd = src.nodata if src.nodata is not None else nodata
    if nd is not None:
        band[band == nd] = np.nan
    band[~np.isfinite(band)] = np.nan
    return band


def encode_dm(band: np.ndarray) -> bytes:
    dm = np.where(np.isfinite(band), np.round(np.nan_to_num(band) * 10), NODATA_DM)
    return np.clip(dm, NODATA_DM, 32767).astype("<i2").tobytes()


def decode_dm(data: bytes, size: int) -> np.ndarray:
    """Metres as float32, NaN where no data."""
    dm = np.frombuffer(data, dtype="<i2").reshape(size, size)
    out = dm.astype("float32") / 10
    out[dm == NODATA_DM] = np.nan
    return out


def _held(root: Path, source_id: str, view: ViewOptions) -> set[TileKey]:
    keys: set[TileKey] = set()
    for path in [root / f"{TABLE}.parquet", *sorted((root / f"{TABLE}.parts").glob("*.parquet"))]:
        if not path.exists():
            continue
        t = pq.read_table(path, columns=["source_id", "cell", "tile_px", "tx", "ty"])  # pyright: ignore[reportUnknownMemberType]
        for r in t.to_pylist():
            if r["source_id"] == source_id and r["cell"] == view.cell and r["tile_px"] == view.tile_px:
                keys.add((int(r["tx"]), int(r["ty"])))
    return keys


def uncovered(
    root: Path, finer_id: str, finer: ViewOptions, wkid: int, points: Sequence[tuple[str, float, float]], half: float
) -> list[tuple[str, float, float]]:
    """The points whose window (`half` projected units each way) is not wholly on held tiles of the finer source."""
    main = root / f"{TABLE}.parquet"
    covered: set[TileKey] = set()
    if main.exists():
        t = pq.read_table(main, columns=["source_id", "cell", "tile_px", "tx", "ty", "status", "nodata_share"])  # pyright: ignore[reportUnknownMemberType]
        for r in t.to_pylist():
            key = (r["source_id"], r["cell"], r["tile_px"], r["status"])
            if key == (finer_id, finer.cell, finer.tile_px, "ok") and r["nodata_share"] <= COVERED_NODATA:
                covered.add((int(r["tx"]), int(r["ty"])))
    to_xy = Transformer.from_crs(4326, wkid, always_xy=True)
    out: list[tuple[str, float, float]] = []
    for site_id, lon, lat in points:
        x, y = cast("tuple[float, float]", to_xy.transform(lon, lat))
        if not set(tiles_for(x, y, half, finer)) <= covered:
            out.append((site_id, lon, lat))
    return out


def compact(root: Path) -> int:
    """Fold the part files into the table (a tile is one row: a later part's row wins). Returns the row count.

    One row group is in memory at a time: a national capture is several gigabytes of elevations, more than one Arrow
    binary array holds (2 GiB) and more than the host should be asked for."""
    main = root / f"{TABLE}.parquet"
    parts = sorted((root / f"{TABLE}.parts").glob("*.parquet"))
    if not parts:
        return pq.read_metadata(main).num_rows if main.exists() else 0  # pyright: ignore[reportUnknownMemberType]
    files = ([main] if main.exists() else []) + parts
    key_columns = ["source_id", "cell", "tile_px", "tx", "ty"]
    last: dict[tuple[Any, ...], tuple[int, int]] = {}  # key -> (file, row) of the row that wins
    for f, path in enumerate(files):
        keys = pq.read_table(path, columns=key_columns)  # pyright: ignore[reportUnknownMemberType]
        for i, key in enumerate(zip(*(keys[c].to_pylist() for c in key_columns), strict=True)):
            last[key] = (f, i)
    keep: dict[int, list[int]] = {}
    for f, i in last.values():
        keep.setdefault(f, []).append(i)
    tmp = main.with_suffix(".parquet.tmp")
    main.parent.mkdir(parents=True, exist_ok=True)
    schema = TILE_SCHEMA.with_metadata({"minetl.table": TABLE})  # pyright: ignore[reportUnknownMemberType]
    with pq.ParquetWriter(tmp, schema, compression="zstd", compression_level=6, version="2.6") as writer:
        for f, path in enumerate(files):
            if f not in keep:
                continue
            rows = np.asarray(sorted(keep[f]))
            source = pq.ParquetFile(path)
            start = 0
            for g in range(source.num_row_groups):
                group = source.read_row_group(g)  # pyright: ignore[reportUnknownMemberType]
                here = rows[(rows >= start) & (rows < start + group.num_rows)] - start
                start += group.num_rows
                if here.size:
                    table = group.cast(TILE_SCHEMA).take(pa.array(here, pa.int64()))
                    writer.write_table(table.replace_schema_metadata(schema.metadata), row_group_size=256)
    tmp.replace(main)
    for p in parts:
        p.unlink()
    (root / f"{TABLE}.parts").rmdir()
    return len(last)


def capture_views(
    *,
    root: Path,
    catalog_dir: Path,
    source_id: str,
    http: HttpClient,
    staging: ObjectStore,
    window_px: int = 128,
    first: Sequence[str] = (),
    limit: int | None = None,
    flush_every: int = 200,
    log: Callable[[str], None] = lambda _m: None,
) -> ViewsResult:
    entry = load_entry(catalog_dir, source_id)
    connector = registry.build(entry.spec, ConnectorContext(http=http, staging=staging))
    view = cast("ViewOptions | None", getattr(getattr(connector, "options", None), "views", None))
    if view is None:
        raise MinetlError(f"{source_id}: the entry sets no options.views")
    raster = cast("RasterSource", connector)
    window_px = getattr(view, "window_px", None) or window_px
    sites_path = root / "registry" / "sites.parquet"
    if not sites_path.exists():
        raise MinetlError(f"no registry at {sites_path}: views are cut around the registry's sites")
    sites = pq.read_table(sites_path, columns=["site_id", "lon", "lat"]).to_pylist()  # pyright: ignore[reportUnknownMemberType]
    points = [(str(r["site_id"]), float(r["lon"]), float(r["lat"])) for r in sites if r["lon"] is not None]
    info = raster.info()
    licence = load_source_infos(catalog_dir)[source_id].licence or "unknown"
    commercial = not licence.upper().startswith("CC-BY-NC")
    finer_id = getattr(view, "beyond", None)
    if finer_id:
        finer = ViewOptions.model_validate(load_entry(catalog_dir, finer_id).options["views"])
        points = uncovered(root, finer_id, finer, info.wkid, points, window_px / 2 * view.cell)
    order = needed_tiles(points, info.wkid, view, window_px, first)
    held = _held(root, source_id, view)
    todo = [k for k in order if k not in held]
    if limit is not None:
        todo = todo[:limit]
    log(f"{source_id}: sites={len(points)} tiles_needed={len(order)} held={len(held)} to_fetch={len(todo)}")
    parts_dir = root / f"{TABLE}.parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    seq = len(list(parts_dir.glob("*.parquet")))
    batch: list[dict[str, Any]] = []
    fetched = no_data = 0
    span = tile_span(view)

    def flush() -> None:
        nonlocal seq, batch
        if batch:
            pq.write_table(pa.Table.from_pylist(batch, schema=TILE_SCHEMA), parts_dir / f"{seq:06d}.parquet")  # pyright: ignore[reportUnknownMemberType]
            seq, batch = seq + 1, []

    # Whatever stops the run (an upstream that times out, an interrupt), what was fetched is folded into the table:
    # site_scene reads the table, never the parts, so tiles left in parts are tiles no scene has.
    try:
        for n, (tx, ty) in enumerate(todo, 1):
            box = (tx * span, ty * span, (tx + 1) * span, (ty + 1) * span)
            band = _decode(raster.export_box(box, view.tile_px).tiff, info.nodata)
            valid = band[np.isfinite(band)]
            share = 1.0 - valid.size / band.size
            ok = share < NO_DATA_ENOUGH
            no_data += 0 if ok else 1
            fetched += 1
            batch.append(
                {
                    "source_id": source_id,
                    "wkid": info.wkid,
                    "cell": view.cell,
                    "tile_px": view.tile_px,
                    "tx": tx,
                    "ty": ty,
                    "status": "ok" if ok else "no_data",
                    "nodata_share": share,
                    "elev_min_m": float(valid.min()) if ok else None,
                    "elev_max_m": float(valid.max()) if ok else None,
                    "elev_dm": encode_dm(band) if ok else None,
                    "licence": licence,
                    "commercial_use": commercial,
                }
            )
            if len(batch) >= flush_every:
                flush()
                log(f"{source_id}: {n}/{len(todo)} tiles, no_data={no_data}")
    finally:
        flush()
        rows = compact(root)
        log(f"{source_id}: table rows={rows}")
    return ViewsResult(source_id, len(points), len(order), fetched, len(held), no_data)
