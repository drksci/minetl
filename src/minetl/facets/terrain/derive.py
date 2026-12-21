"""Terrain products from one native elevation window, on maintained libraries (rasterio/GDAL, xarray-spatial).

Pure in its input: GeoTIFF bytes in, products and measurements out. The native surface is the product (D124): it is
kept as a Cloud-Optimised GeoTIFF with no resampling, and every view is derived from it, never from a resampled read.

Slope and hillshade are computed on the window with coordinates in local ground metres (projected units times the cosine
of the latitude for Web Mercator), so a cell is the size it really is. The elevation values are not changed.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false, reportAttributeAccessIssue=false
import math
from dataclasses import dataclass
from typing import Any, cast

import numpy as np
import xarray as xr
from rasterio.io import MemoryFile
from rasterio.shutil import copy as rio_copy
from xrspatial import hillshade, slope

from minetl.core.errors import ChangedShapeError

LIGHTS = (225, 270, 315, 360)  # azimuths of the multi-directional hillshade (catalog/imagery.yaml D89)
ALTITUDE = 45
MULTI_LIGHTS = (0, 60, 120, 180, 240, 300)  # six azimuths, 60 degrees apart, for the `hillshade_multi` product
MULTI_ALTITUDE = 35  # lower sun than `hillshade`: it throws longer shadows, which is what shows a small cut or mound
LOWPASS_M = (
    20.0  # the local relief model subtracts a Gaussian low-pass of the surface with this sigma, in ground metres
)
LRM_VIEW_RANGE_M = 1.5  # `lrm_view` maps -1.5 m..+1.5 m of local relief to 0..255
COG = {"driver": "COG", "compress": "DEFLATE", "blocksize": 512}
FLOAT_COG = {**COG, "predictor": 3}  # floating-point predictor: much smaller elevation and slope files


@dataclass(frozen=True)
class Product:
    name: str  # native | hillshade | hillshade_multi | slope | lrm | lrm_view
    data: bytes  # a Cloud-Optimised GeoTIFF
    dtype: str


@dataclass(frozen=True)
class Measurements:
    width: int
    height: int
    cell_x: float  # projected units
    cell_y: float
    ground_cell_m: float  # what a cell is on the ground (nominal: the cell the window was requested at)
    effective_resolution_m: (
        float  # what the surface actually resolves: slope is computed at this, never at the nominal cell
    )
    basis: (
        str  # native | duplicated_cells (stair-steps found) | source_resolution (the service's own stated resolution)
    )
    nodata_share: float
    elev_min_m: float | None
    elev_max_m: float | None
    elev_mean_m: float | None
    relief_m: float | None
    slope_mean_deg: float | None
    slope_max_deg: float | None


@dataclass(frozen=True)
class Derived:
    products: tuple[Product, ...]
    measurements: Measurements


def _cog(array: np.ndarray, profile: dict[str, object], *, nodata: float | None) -> bytes:
    prof = {**profile, "count": 1, "dtype": str(array.dtype), "nodata": nodata, "driver": "GTiff"}
    with MemoryFile() as tmp:
        with tmp.open(**cast("dict[str, Any]", prof)) as dst:
            dst.write(array, 1)
        with MemoryFile() as out:
            rio_copy(tmp.open(), out.name, **(FLOAT_COG if array.dtype.kind == "f" else COG))
            return out.read()


def local_relief(elevation: np.ndarray, sigma_px: float) -> np.ndarray:
    """The surface minus its own smoothed self, NaN where the surface has no data. The smoothing is a Gaussian
    low-pass normalised by the valid-cell weight, so no-data does not drag the edges toward zero."""
    from scipy.ndimage import gaussian_filter

    ok = np.isfinite(elevation)
    if not ok.any():
        return np.full(elevation.shape, np.nan, dtype="float32")
    # The window's best-fit plane is taken out first and the smoothing runs on what is left: a plane is its own
    # low-pass, but padding at the window's edge is not, and a hillside would otherwise show false relief there.
    rows, cols = np.indices(elevation.shape)
    design = np.column_stack([rows[ok], cols[ok], np.ones(int(ok.sum()))]).astype("float64")
    coef = np.linalg.lstsq(design, elevation[ok].astype("float64"), rcond=None)[0]
    residual = np.where(ok, elevation - (coef[0] * rows + coef[1] * cols + coef[2]), 0.0).astype("float64")
    weight = gaussian_filter(ok.astype("float64"), sigma_px, mode="nearest")
    total = gaussian_filter(residual, sigma_px, mode="nearest")
    smooth = np.divide(total, weight, out=np.full(elevation.shape, np.nan), where=weight > 1e-6)
    return np.where(ok, residual - smooth, np.nan).astype("float32")


def _stat(values: np.ndarray, fn: str) -> float | None:
    return float(getattr(np, fn)(values)) if values.size else None


def _step_period(band: np.ndarray, axis: int) -> tuple[int, int]:
    """(period, phase) of the stair-steps along an axis: columns where most rows change value are the step edges.

    A surface resampled from coarse cells repeats each value over `period` cells; a real surface changes at nearly every
    boundary (period 1)."""
    a = band if axis == 1 else band.T
    both = np.isfinite(a[:, 1:]) & np.isfinite(a[:, :-1])
    changed = (a[:, 1:] != a[:, :-1]) & both
    rows = both.sum(axis=0)
    share = np.divide(changed.sum(axis=0), rows, out=np.zeros(rows.shape), where=rows > 0)
    edges = np.flatnonzero(share >= 0.5 * max(share.max(initial=0.0), 1e-9))
    if share.max(initial=0.0) < 0.05 or edges.size < 3:
        return 1, 0
    return max(1, int(np.median(np.diff(edges)))), int(edges[0]) + 1


def _effective(band: np.ndarray, ground: float, source_res_m: float | None) -> tuple[int, str]:
    """How many cells make one truly resolved cell, and how that was decided."""
    kx, _ = _step_period(band, 1)
    ky, _ = _step_period(band, 0)
    k = min(kx, ky)
    if k >= 2:
        return k, "duplicated_cells"
    if source_res_m is not None and source_res_m >= 1.5 * ground:
        return max(2, round(source_res_m / ground)), "source_resolution"
    return 1, "native"


def derive_rgb(tiff: bytes, *, latitude: float) -> Derived:
    """An imagery window kept as the service drew it: one RGB COG, `rgb`, losslessly compressed. A cell with every band
    zero is no data (the service draws outside its coverage as black). Elevation measurements are None."""
    with MemoryFile(tiff) as mem, mem.open() as src:
        data = src.read()
        profile = dict(src.profile)
        transform, crs = src.transform, src.crs
    if data.shape[0] not in (3, 4):
        raise ChangedShapeError(f"an imagery window has three or four bands, this has {data.shape[0]}")
    blank = ~(data[:3] != 0).any(axis=0)
    prof = {**profile, "driver": "GTiff", "photometric": "RGB", "nodata": None}
    with MemoryFile() as tmp:
        with tmp.open(**cast("dict[str, Any]", prof)) as dst:
            dst.write(data)
        with MemoryFile() as out:
            rio_copy(tmp.open(), out.name, **COG, predictor=2)
            cog = out.read()
    cell_x, cell_y = abs(transform.a), abs(transform.e)
    stretch = math.cos(math.radians(latitude)) if crs is not None and crs.to_epsg() == 3857 else 1.0
    m = Measurements(
        width=data.shape[2],
        height=data.shape[1],
        cell_x=cell_x,
        cell_y=cell_y,
        ground_cell_m=float(cell_x * stretch),
        effective_resolution_m=float(cell_x * stretch),
        basis="native",
        nodata_share=float(blank.mean()),
        elev_min_m=None,
        elev_max_m=None,
        elev_mean_m=None,
        relief_m=None,
        slope_mean_deg=None,
        slope_max_deg=None,
    )
    return Derived((Product("rgb", cog, "uint8"),), m)


def derive_terrain(tiff: bytes, *, latitude: float, nodata: float | None, source_res_m: float | None = None) -> Derived:
    """The native COG, hillshade, slope and aspect of one window, with its measurements.

    `source_res_m` is the resolution the service says the surface came from. Where no LiDAR is held the service
    resamples coarse data to the requested cell, which makes slopes absurd: slope is computed on the surface at its
    effective resolution (found from stair-steps, else from the stated source resolution) and
    spread back over the cells."""
    with MemoryFile(tiff) as mem, mem.open() as src:
        if src.count != 1:
            raise ChangedShapeError(f"an elevation window has one band, this has {src.count}")
        band = src.read(1).astype("float32")
        profile = dict(src.profile)
        crs, transform = src.crs, src.transform
        no = src.nodata if src.nodata is not None else nodata
    invalid = ~np.isfinite(band) if no is None else (~np.isfinite(band)) | (band == no)
    elevation = np.where(invalid, np.nan, band).astype("float32")
    height, width = band.shape
    stretch = math.cos(math.radians(latitude)) if crs is not None and crs.to_epsg() == 3857 else 1.0
    cell_x, cell_y = abs(transform.a), abs(transform.e)
    ground = float(cell_x * stretch)
    xs = (transform.c + (np.arange(width) + 0.5) * transform.a) * stretch
    ys = (transform.f + (np.arange(height) + 0.5) * transform.e) * stretch
    agg = xr.DataArray(elevation, coords={"y": ys, "x": xs}, dims=("y", "x"))
    valid = elevation[~invalid]
    measurements_slope: np.ndarray | None = None
    slope_samples: np.ndarray | None = None
    factor, basis = 1, "native"
    products: list[Product] = [
        Product(
            "native",
            _cog(
                np.where(invalid, no if no is not None else -9999.0, band).astype("float32"),
                profile,
                nodata=no if no is not None else -9999.0,
            ),
            "float32",
        )
    ]
    if valid.size >= 9 and (~invalid).any():
        shade = np.mean([hillshade(agg, azimuth=a, angle_altitude=ALTITUDE).values for a in LIGHTS], axis=0)
        shade8 = np.where(np.isfinite(shade), np.clip(shade * 255.0, 0, 255), 0).astype("uint8")
        products.append(Product("hillshade", _cog(shade8, profile, nodata=None), "uint8"))
        multi = np.mean([hillshade(agg, azimuth=a, angle_altitude=MULTI_ALTITUDE).values for a in MULTI_LIGHTS], axis=0)
        multi8 = np.where(np.isfinite(multi), np.clip(multi * 255.0, 0, 255), 0).astype("uint8")
        products.append(Product("hillshade_multi", _cog(multi8, profile, nodata=None), "uint8"))
        factor, basis = _effective(elevation, ground, source_res_m)
        if factor > 1:
            h0, w0 = elevation.shape
            coarse = elevation[factor // 2 :: factor, factor // 2 :: factor]
            cagg = xr.DataArray(
                coarse,
                coords={"y": ys[factor // 2 :: factor], "x": xs[factor // 2 :: factor]},
                dims=("y", "x"),
            )
            cs = slope(cagg).values
            measurements_slope = np.repeat(np.repeat(cs, factor, axis=0), factor, axis=1)
            pad = ((factor // 2, 0), (factor // 2, 0))
            measurements_slope = np.pad(measurements_slope, pad, mode="edge")[:h0, :w0]
            slope_samples = cs
        else:
            measurements_slope = slope(agg).values
            slope_samples = measurements_slope
        products.append(
            Product(
                "slope",
                _cog(np.nan_to_num(measurements_slope, nan=-1.0).astype("float32"), profile, nodata=-1.0),
                "float32",
            )
        )
        lrm = local_relief(elevation, LOWPASS_M / ground)
        products.append(Product("lrm", _cog(np.nan_to_num(lrm, nan=-9999.0), profile, nodata=-9999.0), "float32"))
        view = np.where(np.isfinite(lrm), (np.clip(lrm / LRM_VIEW_RANGE_M, -1, 1) + 1) * 127.5, 0).astype("uint8")
        products.append(Product("lrm_view", _cog(view, profile, nodata=None), "uint8"))
    slopes = slope_samples[np.isfinite(slope_samples)] if slope_samples is not None else np.array([])
    m = Measurements(
        width=width,
        height=height,
        cell_x=cell_x,
        cell_y=cell_y,
        ground_cell_m=ground,
        effective_resolution_m=ground * factor,
        basis=basis,
        nodata_share=float(invalid.mean()),
        elev_min_m=_stat(valid, "min"),
        elev_max_m=_stat(valid, "max"),
        elev_mean_m=_stat(valid, "mean"),
        relief_m=float(valid.max() - valid.min()) if valid.size else None,
        slope_mean_deg=_stat(slopes, "mean"),
        slope_max_deg=_stat(slopes, "max"),
    )
    return Derived(tuple(products), m)
