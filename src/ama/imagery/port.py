"""The imagery port (SPEC-IMAGERY section 2): one protocol, one adapter per kind of source.

`search` lists acquisitions over a bounding box and a date range; `read` returns one chip as COG bytes: a square of
`size_m` metres centred on a point, in the scene's own projection, aligned to its pixel grid, with the bands in the
order asked (the mask last by convention). The spec writes `read(scene, bounds, bands)`; a chip is defined by its
centre and size, so the port takes those and the bounds are recorded from the result.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import date
from typing import Iterable, Protocol


@dataclasses.dataclass(frozen=True)
class Scene:
    """One acquisition as the provider describes it."""

    source_id: str
    collection: str
    item_id: str
    item_href: str
    acquired_at: str  # ISO 8601, UTC, as the provider gives it
    platform: str
    instrument: str
    gsd_m: float
    cloud_cover: float | None  # the provider's scene-wide figure, percent
    bounds: tuple[float, float, float, float]  # lon/lat footprint bbox
    assets: dict  # band name -> href
    properties_hash: str  # hash of the provider's item document

    def covers(self, lon: float, lat: float) -> bool:
        w, s, e, n = self.bounds
        return w <= lon <= e and s <= lat <= n

    def row(self) -> dict:
        d = dataclasses.asdict(self)
        d["bounds"] = list(self.bounds)
        return d


class ImagerySource(Protocol):
    id: str

    def search(self, bounds: tuple[float, float, float, float], start: date, end: date) -> Iterable[Scene]: ...

    def read(self, scene: Scene, centre: tuple[float, float], size_m: float, bands: list[str]) -> bytes: ...


def properties_hash(item: dict) -> str:
    """A hash of what identifies the provider's processing of an item: its properties and asset hrefs."""
    doc = {
        "id": item.get("id"),
        "properties": item.get("properties", {}),
        "assets": {k: (v or {}).get("href") for k, v in sorted((item.get("assets") or {}).items())},
    }
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def write_cog(arrays: list, crs, transform, descriptions: list[str]) -> bytes:
    """Bands (2-D arrays of one shape) as COG bytes, deflate-compressed, int16. Deterministic for equal input."""
    import numpy as np
    from rasterio.io import MemoryFile

    stack = np.stack([np.asarray(a).astype("int16") for a in arrays])
    with MemoryFile() as mem:
        with mem.open(
            driver="COG",
            width=stack.shape[2],
            height=stack.shape[1],
            count=stack.shape[0],
            dtype="int16",
            crs=crs,
            transform=transform,
            compress="DEFLATE",
        ) as dst:
            dst.write(stack)
            for i, name in enumerate(descriptions, 1):
                dst.set_band_description(i, name)
        return mem.read()


@dataclasses.dataclass
class FakeSource:
    """An in-memory adapter for tests: scenes given up front, pixels from a function of (scene, band, shape)."""

    id: str
    scenes: list[Scene]
    pixels: object  # callable(scene, band, (rows, cols)) -> 2-D array
    crs: str = "EPSG:32755"
    searches: int = 0
    reads: int = 0

    def search(self, bounds, start, end):
        self.searches += 1
        w, s, e, n = bounds
        for sc in self.scenes:
            sw, ss, se, sn = sc.bounds
            if (
                start.isoformat() <= sc.acquired_at[:10] <= end.isoformat()
                and sw <= e
                and se >= w
                and ss <= n
                and sn >= s
            ):
                yield sc

    def read(self, scene, centre, size_m, bands):
        from rasterio.transform import from_origin
        from rasterio.warp import transform as warp

        self.reads += 1
        xs, ys = warp("EPSG:4326", self.crs, [centre[0]], [centre[1]])
        res = scene.gsd_m
        n = int(round(size_m / res))
        x0 = round((xs[0] - size_m / 2) / res) * res
        y0 = round((ys[0] + size_m / 2) / res) * res
        arrays = [self.pixels(scene, b, (n, n)) for b in bands]
        return write_cog(arrays, self.crs, from_origin(x0, y0, res, res), bands)
