"""Elevation adapters for the terrain views (docs/SPEC-IMAGERY.md section 3a): each reads a small window of a bare-earth
elevation model around a point and returns it on one target grid, a north-up square in the site's UTM zone.

| kind           | source                                                      | how                                           |
|----------------|-------------------------------------------------------------|-----------------------------------------------|
| `arcgis_image` | Queensland's DEM ImageServer (LiDAR 1 m and 0.5 m DTMs)      | catalogue `query` at the point, `exportImage` |
| `ogc_wcs`      | Geoscience Australia's 5 m LiDAR DEM                         | WCS 1.0.0 `GetCoverage` as GeoTIFF            |
| `cog`          | Geoscience Australia's DEM-H (30 m), one national COG        | windowed range reads through a warped VRT     |

Every adapter answers `None` when it has nothing for the point (no item, or the window is mostly empty: the caller
measures cover), and otherwise a `DemWindow`: elevation in metres as float32 with NaN for no data, the grid, and the
provenance of the request (the exact URL, the item, the capture dates). HTTP is a function `get(url) -> bytes` so tests
need no network; the default is urllib with an honest user agent and backoff. rasterio and numpy are imported only when
used (optional `imagery` group). Nothing here reads a clock.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = "ama-imagery/0.1 (open-data research; small terrain windows)"


def http_get(url: str, tries: int = 4, timeout: int = 120) -> bytes:
    """GET with a user agent and backoff (3, 9, 27 s); the last error is raised."""
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
                return r.read()
        except Exception:  # noqa: BLE001 -- retried, then raised
            if i == tries - 1:
                raise
            time.sleep(3 ** (i + 1))
    raise AssertionError("unreachable")


def utm_epsg(lon: float, lat: float) -> int:
    """The WGS 84 UTM zone of a point (EPSG:326xx north, 327xx south): the chips' own kind of grid."""
    zone = min(60, int((lon + 180) // 6) + 1)
    return (32600 if lat >= 0 else 32700) + zone


@dataclasses.dataclass(frozen=True)
class Grid:
    """A north-up square of `n` x `n` pixels of `res_m` metres centred on (lon, lat), in the point's UTM zone."""

    lon: float
    lat: float
    size_m: float
    res_m: float

    @property
    def epsg(self) -> int:
        return utm_epsg(self.lon, self.lat)

    @property
    def crs(self) -> str:
        return f"EPSG:{self.epsg}"

    @property
    def n(self) -> int:
        return int(round(self.size_m / self.res_m))

    def centre_xy(self) -> tuple[float, float]:
        from rasterio.warp import transform as warp

        xs, ys = warp("EPSG:4326", self.crs, [self.lon], [self.lat])
        return xs[0], ys[0]

    def bounds(self) -> tuple[float, float, float, float]:
        """(left, bottom, right, top) in metres, the centre snapped to whole metres so equal inputs give equal grids."""
        x, y = self.centre_xy()
        x, y = round(x), round(y)
        h = self.n * self.res_m / 2
        return (x - h, y - h, x + h, y + h)

    def transform(self):
        from rasterio.transform import from_origin

        left, _, _, top = self.bounds()
        return from_origin(left, top, self.res_m, self.res_m)

    def lonlat_bounds(self, pad_px: int = 0) -> tuple[float, float, float, float]:
        from rasterio.warp import transform_bounds

        left, bottom, right, top = self.bounds()
        p = pad_px * self.res_m
        return transform_bounds(self.crs, "EPSG:4326", left - p, bottom - p, right + p, top + p, densify_pts=21)


@dataclasses.dataclass
class DemWindow:
    elev: object  # numpy float32 (n, n), NaN where there is no data
    grid: Grid
    source_id: str
    request_url: str
    item_id: str
    item_title: str
    captured_start: str
    captured_end: str
    native_res_m: float
    properties_hash: str  # of what identifies the provider's item (or the source config when it has no items)
    item: dict | None = None  # the provider's catalogue row, when it has one (a second read reuses it)


def warp_to_grid(data: bytes, grid: Grid, nodata: float | None = None, zero_is_nodata: bool = False):
    """A GeoTIFF (any CRS) resampled bilinearly onto the grid; no data, and 0 when the source marks gaps so, as NaN."""
    import numpy as np
    from rasterio.enums import Resampling
    from rasterio.io import MemoryFile
    from rasterio.warp import reproject

    out = np.full((grid.n, grid.n), np.nan, dtype="float32")
    with MemoryFile(data) as mem, mem.open() as src:
        a = src.read(1).astype("float32")
        nd = src.nodata if nodata is None else nodata
        if nd is not None:
            a[a == nd] = np.nan
        if zero_is_nodata:
            a[a == 0] = np.nan
        a[a < -1000] = np.nan  # float sentinels (-3.4e38, -9999) that a server forgot to declare
        reproject(
            a,
            out,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=np.nan,
            dst_transform=grid.transform(),
            dst_crs=grid.crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
    return out


def _hash(doc) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _iso_day(v) -> str:
    """An ArcGIS date (epoch milliseconds) or a string as an ISO day; '' when absent."""
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date().isoformat()
    return str(v)[:10]


class ArcGISImageDem:
    """An ArcGIS ImageServer of elevation tiles with a catalogue (Queensland's DEM time series). The item at the point
    is chosen from the catalogue (LiDAR resolution, newest capture), and `exportImage` is locked to that item so the
    pixels are the ones whose provenance is recorded."""

    def __init__(self, source_id: str, cfg: dict, get=http_get):
        self.id, self.cfg, self.get = source_id, cfg, get
        self.requests = 0

    def _url(self, op: str, **params) -> str:
        return f"{self.cfg['url'].rstrip('/')}/{op}?" + urllib.parse.urlencode(params)

    def item_at(self, lon: float, lat: float) -> dict | None:
        url = self._url(
            "query",
            geometry=f"{lon},{lat}",
            geometryType="esriGeometryPoint",
            inSR=4326,
            spatialRel="esriSpatialRelIntersects",
            where="1=1",
            returnGeometry="false",
            f="json",
            outFields="objectid,name,title,year,capturestart,captureend,res_value,category,product_type,is_public",
        )
        self.requests += 1
        rows = [f.get("attributes", {}) for f in json.loads(self.get(url)).get("features", [])]
        lidar = [
            r
            for r in rows
            if r.get("res_value") is not None
            and float(r["res_value"]) <= self.cfg["lidar_max_res_m"]
            and r.get("category") in (None, 1)
            and str(r.get("is_public", 1)) not in ("0", "N", "false", "False")
        ]
        if not lidar:
            return None
        # newest survey first, then the finest grid, then the lowest id (a stable tie-break)
        return sorted(lidar, key=lambda r: (-(r.get("captureend") or 0), float(r["res_value"]), r["objectid"]))[0]

    def window(self, lon: float, lat: float, size_m: float, res_m: float, item: dict | None = None) -> DemWindow | None:
        item = item or self.item_at(lon, lat)
        if item is None:
            return None
        native = float(item["res_value"])
        grid = Grid(lon, lat, size_m, max(res_m, native))
        left, bottom, right, top = grid.bounds()
        rule = {
            "mosaicMethod": "esriMosaicAttribute",
            "sortField": "ZOrder",
            "where": f"objectid={int(item['objectid'])}",
        }
        url = self._url(
            "exportImage",
            bbox=f"{left},{bottom},{right},{top}",
            bboxSR=grid.epsg,
            imageSR=grid.epsg,
            size=f"{grid.n},{grid.n}",
            format="tiff",
            pixelType="F32",
            noData=self.cfg.get("nodata", -9999),
            interpolation="RSP_BilinearInterpolation",
            mosaicRule=json.dumps(rule, separators=(",", ":")),
            f="image",
        )
        self.requests += 1
        elev = warp_to_grid(self.get(url), grid, nodata=self.cfg.get("nodata"))
        return DemWindow(
            elev,
            grid,
            self.id,
            url,
            f"objectid={item['objectid']}",
            str(item.get("title") or item.get("name") or ""),
            _iso_day(item.get("capturestart")),
            _iso_day(item.get("captureend")),
            native,
            _hash(item),
            item,
        )


class WcsDem:
    """An OGC WCS 1.0.0 coverage (Geoscience Australia's 5 m LiDAR DEM): GetCoverage over a lon/lat box padded around the
    target square, at about the native grid, then warped onto it locally."""

    def __init__(self, source_id: str, cfg: dict, get=http_get):
        self.id, self.cfg, self.get = source_id, cfg, get
        self.requests = 0
        self._coverage = cfg.get("coverage")

    def coverage(self) -> str:
        if self._coverage is None:
            url = f"{self.cfg['url']}?" + urllib.parse.urlencode(
                {"service": "WCS", "version": "1.0.0", "request": "GetCapabilities"}
            )
            self.requests += 1
            root = ET.fromstring(self.get(url))
            names = [
                c.text.strip()
                for b in root.iter()
                if b.tag.split("}")[-1] == "CoverageOfferingBrief"
                for c in b
                if c.tag.split("}")[-1] == "name" and c.text
            ]
            if not names:
                raise ValueError(f"{self.id}: GetCapabilities lists no coverage")
            self._coverage = names[0]
        return self._coverage

    def window(self, lon: float, lat: float, size_m: float, res_m: float) -> DemWindow | None:
        native = float(self.cfg["res_m"])
        grid = Grid(lon, lat, size_m, max(res_m, native))
        w, s, e, n = grid.lonlat_bounds(pad_px=2)
        dlat = native / 111_320
        dlon = native / (111_320 * math.cos(math.radians(lat)))
        width, height = max(2, math.ceil((e - w) / dlon)), max(2, math.ceil((n - s) / dlat))
        url = f"{self.cfg['url']}?" + urllib.parse.urlencode(
            {
                "service": "WCS",
                "version": "1.0.0",
                "request": "GetCoverage",
                "coverage": self.coverage(),
                "crs": self.cfg["crs"],
                "bbox": f"{w:.7f},{s:.7f},{e:.7f},{n:.7f}",
                "width": width,
                "height": height,
                "format": "GeoTIFF",
            }
        )
        self.requests += 1
        elev = warp_to_grid(self.get(url), grid, zero_is_nodata=self.cfg.get("zero_is_nodata", False))
        cap = self.cfg.get("captured", {})
        return DemWindow(
            elev,
            grid,
            self.id,
            url,
            f"coverage={self._coverage}",
            self.cfg["label"],
            str(cap.get("start", "")),
            str(cap.get("end", "")),
            native,
            _hash({"url": self.cfg["url"], "coverage": self._coverage, "captured": cap}),
        )


class CogDem:
    """One national Cloud Optimized GeoTIFF read by range requests through a warped VRT (DEM-H)."""

    def __init__(self, source_id: str, cfg: dict, env: dict | None = None):
        from .stac_cog import GDAL_ENV

        self.id, self.cfg, self.env = source_id, cfg, env if env is not None else GDAL_ENV
        self.requests = 0

    def window(self, lon: float, lat: float, size_m: float, res_m: float) -> DemWindow | None:
        import numpy as np
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.vrt import WarpedVRT

        native = float(self.cfg["res_m"])
        grid = Grid(lon, lat, size_m, max(res_m, native))
        self.requests += 1
        with rasterio.Env(**self.env), rasterio.open(self.cfg["url"]) as src:
            with WarpedVRT(
                src,
                crs=grid.crs,
                transform=grid.transform(),
                width=grid.n,
                height=grid.n,
                resampling=Resampling.bilinear,
                src_nodata=src.nodata,
                nodata=np.nan,
                dtype="float32",
            ) as vrt:
                elev = vrt.read(1).astype("float32")
        elev[elev < -1000] = np.nan
        cap = self.cfg.get("captured", {})
        return DemWindow(
            elev,
            grid,
            self.id,
            self.cfg["url"],
            "national",
            self.cfg["label"],
            str(cap.get("start", "")),
            str(cap.get("end", "")),
            native,
            _hash({"url": self.cfg["url"], "captured": cap}),
        )


@dataclasses.dataclass
class FakeDem:
    """For tests: elevation from a function of (source id, x, y in metres from the centre); `None` outside `covers`."""

    id: str
    cfg: dict
    surface: object  # callable(dx, dy) -> elevation array
    covers: object = None  # callable(lon, lat) -> bool; default everywhere
    requests: int = 0

    def window(self, lon, lat, size_m, res_m):
        import numpy as np

        self.requests += 1
        if self.covers is not None and not self.covers(lon, lat):
            return None
        grid = Grid(lon, lat, size_m, max(res_m, float(self.cfg["res_m"])))
        c = (np.arange(grid.n) + 0.5) * grid.res_m - grid.n * grid.res_m / 2
        dx, dy = np.meshgrid(c, -c)
        cap = self.cfg.get("captured", {})
        return DemWindow(
            np.asarray(self.surface(dx, dy), dtype="float32"),
            grid,
            self.id,
            f"fake://{self.id}",
            "fake",
            self.cfg.get("label", self.id),
            str(cap.get("start", "")),
            str(cap.get("end", "")),
            float(self.cfg["res_m"]),
            _hash({"fake": self.id}),
        )


ADAPTERS = {"arcgis_image": ArcGISImageDem, "ogc_wcs": WcsDem, "cog": CogDem}
