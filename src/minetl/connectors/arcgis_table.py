"""ArcGIS query pages to the `source/` table (the `decode` of the `arcgis` connector).

The `source/` layer keeps what the publisher served: every attribute under its own name, typed from the
layer's own field list, nothing renamed, mapped or dropped. Two things are not "as served" and both are
lossless: a date arrives as milliseconds since the epoch and is stored as a UTC timestamp of the same
instant, and geometry becomes the one column `geometry_wkb` whatever its type (a point as WKB; Esri rings regrouped
into polygons and holes by their winding; no repair, no simplification, no reprojection beyond what the request
asked for). A row the server gave no geometry for (a gappy layer) has null there, never a guessed position.

Two things a publisher serves do not fit as declared, and neither is altered. A polygon with a ring of fewer than four
points has no WKB: its row keeps a null geometry and the reason in `geometry_error`, a column a table has only when a
row needs it (the rings stay in the raw page). A `Single` field that holds an integer beyond single precision is stored
as double, so the number is the one served.

A field of a type with no column type here (a raster) is left out and named in the snapshot; values a page carries for
it are ignored. A field with the name of one of our two columns keeps it, and ours is renamed (`own_name`).

Rows are sorted by object id, the schema comes from the layer's metadata and not from the data, and the file
carries no clock, so identical input gives identical bytes (checked by hash in the tests and on the live run).
When the retrieval time is needed it is in the run record, not in the file.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely and pyarrow ship partial types)
import base64
import json
from collections.abc import Callable, Iterable
from typing import Any, cast

import pyarrow as pa
import shapely
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon

from minetl.connectors.arcgis_layer import LayerField, LayerInfo
from minetl.connectors.ports import own_name
from minetl.core.arrow import added
from minetl.core.errors import ChangedShapeError

GEOMETRY_WKB = "geometry_wkb"
GEOMETRY_ERROR = "geometry_error"
_SINGLE_EXACT = 2**24  # the largest integer up to which every integer has a single-precision value
POINT = "esriGeometryPoint"
POLYLINE = "esriGeometryPolyline"
POLYGON = "esriGeometryPolygon"

_ARROW: dict[str, pa.DataType] = {
    "esriFieldTypeOID": pa.int64(),
    "esriFieldTypeInteger": pa.int32(),
    "esriFieldTypeSmallInteger": pa.int16(),
    "esriFieldTypeBigInteger": pa.int64(),
    "esriFieldTypeDouble": pa.float64(),
    "esriFieldTypeSingle": pa.float32(),
    "esriFieldTypeString": pa.string(),
    "esriFieldTypeGUID": pa.string(),
    "esriFieldTypeGlobalID": pa.string(),
    "esriFieldTypeDate": pa.timestamp("ms", tz="UTC"),
    "esriFieldTypeDateOnly": pa.string(),  # these three are served as ISO 8601 text and kept as it
    "esriFieldTypeTimeOnly": pa.string(),
    "esriFieldTypeTimestampOffset": pa.string(),  # a timestamp column would lose the offset
    "esriFieldTypeBlob": pa.binary(),  # served as base64 text; stored as the bytes
}
_INTS = frozenset({"esriFieldTypeOID", "esriFieldTypeInteger", "esriFieldTypeSmallInteger", "esriFieldTypeBigInteger"})
_FLOATS = frozenset({"esriFieldTypeDouble", "esriFieldTypeSingle"})
_BLOB = "esriFieldTypeBlob"
_GEOMETRY = "esriFieldTypeGeometry"


class ShortRingError(ChangedShapeError):
    """A polygon ring too short to be a ring: the row has no geometry, the layer is still read."""


def attribute_fields(layer: LayerInfo) -> tuple[LayerField, ...]:
    """The fields that become columns: those of a type this reader holds."""
    return tuple(f for f in layer.fields if f.type in _ARROW)


def left_out(layer: LayerInfo) -> tuple[str, ...]:
    """The fields the table does not have (a raster, say), as `<field> (<publisher's type>)`, for the snapshot."""
    return tuple(f"{f.name} ({f.type})" for f in layer.fields if f.type != _GEOMETRY and f.type not in _ARROW)


def arrow_schema(layer: LayerInfo) -> pa.Schema:
    if layer.geometry_type not in (None, POINT, POLYLINE, POLYGON):
        raise ChangedShapeError(f"geometry type {layer.geometry_type} is not supported yet by the arcgis table")
    columns: list[pa.Field] = [pa.field(f.name, _ARROW[f.type]) for f in attribute_fields(layer)]
    if layer.geometry_type is not None:
        columns.append(added(own_name(GEOMETRY_WKB, [f.name for f in columns]), pa.binary()))
    return pa.schema(columns)


def _checker(field: LayerField) -> Callable[[object], bool]:
    kind = field.type
    if kind in _INTS or kind == "esriFieldTypeDate":
        return lambda v: isinstance(v, int) and not isinstance(v, bool)
    if kind in _FLOATS:
        return lambda v: isinstance(v, int | float) and not isinstance(v, bool)
    return lambda v: isinstance(v, str)  # text types and blobs; the others were refused by arrow_schema


def _number(value: object) -> float | None:
    """A coordinate, or None for the `"NaN"` and nulls that a gappy layer serves in place of a geometry."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value == value:
        return float(value)
    return None


def _wkb(geometry_type: str | None, geometry: dict[str, Any]) -> bytes | None:
    if geometry_type == POINT:
        x, y = _number(geometry.get("x")), _number(geometry.get("y"))
        return None if x is None or y is None else bytes(shapely.to_wkb(Point(x, y), byte_order=1))
    if geometry_type == POLYLINE:
        return polyline_wkb(geometry.get("paths"))
    return polygon_wkb(geometry.get("rings"))


def _points(part: object) -> list[tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in cast("list[list[float]]", part)]


def polyline_wkb(paths: object) -> bytes | None:
    """The WKB of an Esri polyline (`paths`): one line, or a multi-line when it has several parts. None when the
    server gave no paths. A part is kept as published."""
    if not isinstance(paths, list) or not paths:
        return None
    parts: list[LineString] = []
    for path in cast("list[Any]", paths):
        coords = _points(path)
        if len(coords) < 2:
            raise ChangedShapeError("a polyline path has fewer than two points")
        parts.append(LineString(coords))
    shape = parts[0] if len(parts) == 1 else MultiLineString(parts)
    return bytes(shapely.to_wkb(shape, byte_order=1))


def _area_is_clockwise(ring: Any) -> bool:
    """Which way a ring winds by the sign of its whole area (shoelace, from its first point)."""
    x0, y0 = ring.coords[0][:2]
    pairs = zip(ring.coords, ring.coords[1:], strict=False)
    return sum((a[0] - x0) * (b[1] - y0) - (b[0] - x0) * (a[1] - y0) for a, b in pairs) < 0


def polygon_wkb(rings: object) -> bytes | None:
    """The WKB of an Esri polygon (`rings`): clockwise rings are shells, counter-clockwise rings are holes, each hole
    goes to the shell that contains it. None when the server gave no rings. The shapes are kept as published, so an
    invalid polygon stays invalid.

    A ring that crosses itself can be judged counter-clockwise from a tiny loop at its top. Only when no ring at all
    is a shell, a ring whose area is mostly clockwise is taken as one."""
    if not isinstance(rings, list) or not rings:
        return None
    shells: list[Polygon] = []
    holes: list[Any] = []
    for ring in cast("list[Any]", rings):
        coords = _points(ring)
        if len(coords) < 4:
            raise ShortRingError("a polygon ring has fewer than four points")
        line = shapely.LinearRing(coords)
        if line.is_ccw:
            holes.append(line)
        else:
            shells.append(Polygon(line))
    if not shells:
        shells = [Polygon(hole) for hole in holes if _area_is_clockwise(hole)]
        holes = [hole for hole in holes if not _area_is_clockwise(hole)]
    if not shells:
        raise ChangedShapeError("a polygon has holes and no outer ring")
    parts = [(shell, []) for shell in shells]
    for hole in holes:
        point = Polygon(hole).representative_point()
        home = next((i for i, (shell, _) in enumerate(parts) if shell.contains(point)), 0)
        parts[home][1].append(hole)
    polygons = [Polygon(shell.exterior, inner) for shell, inner in parts]
    shape = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    return bytes(shapely.to_wkb(shape, byte_order=1))


def build_table(layer: LayerInfo, bodies: Iterable[bytes], geometry_bodies: Iterable[bytes] = ()) -> pa.Table:
    """The rows of every page, sorted by object id, in the schema the layer's metadata gives.

    `geometry_bodies` are a gappy layer's geometry windows (`ArcgisConnector.geometry_pages`): each gives the geometry
    of rows whose attributes came in `bodies`.
    """
    schema = arrow_schema(layer)
    fields = attribute_fields(layer)
    known = {f.name: _checker(f) for f in fields}
    ignored = {f.name for f in layer.fields if f.type != _GEOMETRY} - known.keys()
    rows: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    for body in bodies:
        page = cast("dict[str, Any]", json.loads(body))
        for feature in cast("list[dict[str, Any]]", page["features"]):
            attributes = cast("dict[str, Any]", feature.get("attributes") or {})
            for name, value in attributes.items():
                if name in ignored:
                    continue
                if name not in known:
                    raise ChangedShapeError(f"a feature has attribute {name!r}, which the layer's field list lacks")
                if value is not None and not known[name](value):
                    raise ChangedShapeError(f"attribute {name!r} holds a {type(value).__name__}, not its declared type")
            oid = attributes.get(layer.object_id_field)
            if not isinstance(oid, int):
                raise ChangedShapeError(f"a feature has no integer {layer.object_id_field}")
            rows.append((oid, attributes, cast("dict[str, Any]", feature.get("geometry") or {})))
    windowed: dict[int, dict[str, Any]] = {}
    for body in geometry_bodies:
        for feature in cast("list[dict[str, Any]]", json.loads(body)["features"]):
            oid = cast("dict[str, Any]", feature.get("attributes") or {}).get(layer.object_id_field)
            if not isinstance(oid, int):
                raise ChangedShapeError(f"a geometry window gives a feature with no integer {layer.object_id_field}")
            windowed[oid] = cast("dict[str, Any]", feature.get("geometry") or {})
    if windowed and not windowed.keys() <= {oid for oid, _, _ in rows}:
        raise ChangedShapeError("a geometry window gives rows the attribute pages did not")
    rows.sort(key=lambda r: r[0])
    columns: dict[str, list[object]] = {name: [] for name in schema.names}
    wkb_name, error_name = own_name(GEOMETRY_WKB, known), own_name(GEOMETRY_ERROR, known)
    errors: list[str | None] = []
    for oid, attributes, own in rows:
        geometry = windowed.get(oid, own)
        for field in fields:
            value = attributes.get(field.name)
            columns[field.name].append(base64.b64decode(value) if field.type == _BLOB and value is not None else value)
        if layer.geometry_type is not None:
            error = None
            try:
                wkb = _wkb(layer.geometry_type, geometry)
            except ShortRingError as exc:
                wkb, error = None, str(exc)
            columns[wkb_name].append(wkb)
            errors.append(error)
    for i, field in enumerate(fields):
        if field.type == "esriFieldTypeSingle" and any(
            isinstance(v, int) and abs(v) > _SINGLE_EXACT for v in columns[field.name]
        ):
            schema = schema.set(i, pa.field(field.name, pa.float64()))
    if any(errors):
        schema = schema.append(added(error_name, pa.string()))
        columns[error_name] = list(errors)
    try:
        return pa.Table.from_arrays([pa.array(columns[f.name], type=f.type) for f in schema], schema=schema)
    except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError) as exc:
        raise ChangedShapeError(f"a value does not fit its declared column type: {exc}") from None
