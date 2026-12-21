"""Spatial helpers on shapely and pyproj for the `gis` executors (nothing hand-rolled)."""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import shapely
from pyproj import Geod
from shapely import STRtree
from shapely.geometry.base import BaseGeometry

GEOD = Geod(ellps="WGS84")
EARTH_KM = 6371.0088
_COMPASS = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")


def points(table: pa.Table, lon: str, lat: str) -> np.ndarray:
    """(n, 2) float array of lon, lat; NaN where either is missing."""
    x = np.array(table[lon].to_pylist(), dtype="float64") if table.num_rows else np.empty(0)
    y = np.array(table[lat].to_pylist(), dtype="float64") if table.num_rows else np.empty(0)
    return np.column_stack([x, y])


def haversine_km(lon1: float, lat1: float, lon2: np.ndarray, lat2: np.ndarray) -> np.ndarray:
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


def bearing(lon1: float, lat1: float, lon2: float, lat2: float) -> tuple[float, str]:
    """Initial bearing in degrees from point 1 to point 2, and its 16-point compass name."""
    azimuth, _, _ = GEOD.inv(lon1, lat1, lon2, lat2)
    deg = float(azimuth) % 360.0
    return round(deg, 1), _COMPASS[int((deg + 11.25) // 22.5) % 16]


def polygons_from_wkb(wkb: list[bytes | None]) -> tuple[list[BaseGeometry | None], STRtree]:
    shapes = [shapely.from_wkb(b) if b is not None else None for b in wkb]
    tree = STRtree([s if s is not None else shapely.Point() for s in shapes])
    return shapes, tree


def containing(tree: STRtree, shapes: list[BaseGeometry | None], lon: float, lat: float) -> list[int]:
    """Indexes of the polygons that contain the point (boundary points count: `covers`)."""
    pt = shapely.Point(lon, lat)
    return [int(i) for i in tree.query(pt, predicate="intersects") if shapes[int(i)] is not None]
