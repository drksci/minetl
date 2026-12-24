"""Spatial joins of points against reference layers, on maintained libraries (shapely's STRtree, pyproj).

Pure: arrays in, pairs out. No source, place or layer is named here; a facet decides what is joined to what.

* `nearest`: the closest feature to each point, with its distance in metres, up to a cap.

Distances are measured in a metric projection (`METRIC_CRS`, GDA94 / Australian Albers by default): over the few
kilometres a site-to-stream distance spans, its error is well under 1%, and the projection is a parameter, so another
country passes its own.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely ships partial types)
from collections.abc import Sequence
from typing import Any, NamedTuple

import numpy as np
import shapely
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

METRIC_CRS = "EPSG:3577"


def _wkb(shape: BaseGeometry) -> bytes:
    """Little-endian on every machine, so that one shape is one set of bytes."""
    return bytes(shapely.to_wkb(shape, byte_order=1))


def box_wkb(west: float, south: float, east: float, north: float) -> bytes:
    """The WKB of a box."""
    return _wkb(shapely.box(west, south, east, north))


def geojson_wkb(geometry: dict[str, Any]) -> bytes:
    """The WKB of a GeoJSON geometry; one that cannot be read is a `ValueError`, `KeyError` or `TypeError`."""
    return _wkb(shape(geometry))


class Nearest(NamedTuple):
    point: int
    feature: int
    distance_m: float


def _geometries(wkb: Sequence[bytes | None]) -> np.ndarray:
    return shapely.from_wkb(np.array(list(wkb), dtype=object))


def nearest(
    lons: Sequence[float],
    lats: Sequence[float],
    features_wkb: Sequence[bytes | None],
    *,
    source_crs: str,
    max_distance_m: float,
    metric_crs: str = METRIC_CRS,
) -> list[Nearest]:
    """The nearest feature to each point within `max_distance_m` (points with none are absent), by metric distance."""
    to_metric = Transformer.from_crs(source_crs, metric_crs, always_xy=True)
    shapes = shapely.transform(
        _geometries(features_wkb), lambda xy: np.column_stack(to_metric.transform(xy[:, 0], xy[:, 1]))
    )
    xs, ys = to_metric.transform(np.asarray(lons, dtype=float), np.asarray(lats, dtype=float))
    points = shapely.points(xs, ys)
    tree = STRtree(shapes)
    pairs = tree.query_nearest(points, max_distance=max_distance_m, all_matches=False)  # (point, feature) rows
    return sorted(
        Nearest(p, f, float(shapely.distance(points[p], shapes[f])))
        for p, f in zip(pairs[0].tolist(), pairs[1].tolist(), strict=True)
    )
