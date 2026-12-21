"""Chips of a captured raster for a model to read: north-up crops centred on a site at several window sizes, the
site's recorded position drawn as a cross and other recorded openings as labelled circles. Pure: raster bytes in, PNG
bytes out, deterministic. Ground metres are measured on the ground (a Web Mercator window is stretched by the
cosine of the latitude), so the label's window size is what a reader can scale from."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

CHIP_PX = 1024


@dataclass(frozen=True)
class Point:
    lon: float
    lat: float
    label: str
    subject: bool = False


@dataclass(frozen=True)
class Chip:
    window_m: float
    png: bytes
    metres_per_px: float
    native_cell_m: float


def _stretch(band: np.ndarray, nodata: float | None) -> np.ndarray:
    data = band.astype("float64")
    mask = np.isfinite(data) if nodata is None else (data != nodata) & np.isfinite(data)
    if band.dtype == np.uint8 or not mask.any():
        return np.where(mask, data, 0).clip(0, 255).astype("uint8")
    lo, hi = np.percentile(data[mask], [2, 98])
    scaled = (data - lo) / max(hi - lo, 1e-9) * 255
    return np.where(mask, scaled, 0).clip(0, 255).astype("uint8")


def render_chips(
    data: bytes, lon: float, lat: float, windows_m: Sequence[float], points: Sequence[Point], *, px: int = CHIP_PX
) -> list[Chip]:
    import rasterio
    from PIL import Image, ImageDraw
    from pyproj import Transformer
    from rasterio.windows import Window

    out: list[Chip] = []
    with rasterio.MemoryFile(data) as mem, mem.open() as src:
        to_src = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
        stretch = math.cos(math.radians(lat)) if src.crs and src.crs.to_epsg() == 3857 else 1.0
        cell = abs(src.transform.a) * stretch  # ground metres a pixel
        cx, cy = to_src.transform(lon, lat)
        col, row = ~src.transform * (cx, cy)
        bands = min(src.count, 3)
        for window_m in windows_m:
            half = window_m / cell / 2
            win = Window(col - half, row - half, 2 * half, 2 * half)  # pyright: ignore[reportCallIssue]
            arr = src.read(list(range(1, bands + 1)), window=win, boundless=True, fill_value=src.nodata or 0)
            if arr.size == 0 or not np.any(arr):
                continue
            chans = [_stretch(arr[i], src.nodata) for i in range(bands)]
            img = Image.fromarray(chans[0] if bands == 1 else np.dstack(chans), mode="L" if bands == 1 else "RGB")
            size = min(px, max(256, int(2 * half * 2)))  # never enlarge more than twice the native cells
            img = img.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
            scale = size / (2 * half)  # chip pixels per source pixel
            draw = ImageDraw.Draw(img)
            for p in points:
                px_, py_ = to_src.transform(p.lon, p.lat)
                pc, pr = ~src.transform * (px_, py_)
                x, y = (pc - (col - half)) * scale, (pr - (row - half)) * scale
                if not (0 <= x < size and 0 <= y < size):
                    continue
                if p.subject:
                    draw.line([(x - 12, y), (x + 12, y)], fill=(255, 0, 0), width=2)
                    draw.line([(x, y - 12), (x, y + 12)], fill=(255, 0, 0), width=2)
                else:
                    draw.ellipse([(x - 6, y - 6), (x + 6, y + 6)], outline=(255, 200, 0), width=2)
                    draw.text((x + 8, y - 8), p.label[:24], fill=(255, 200, 0))
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            out.append(Chip(window_m, buf.getvalue(), window_m / size, cell))
    return out
