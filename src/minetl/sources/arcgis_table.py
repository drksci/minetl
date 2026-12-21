"""ArcGIS query pages to the `source/` table, and the table to deterministic Parquet bytes.

The `source/` layer keeps what the publisher served: every attribute under its own name, typed from the
layer's own field list, nothing renamed, mapped or dropped. Two things are not "as served" and both are
lossless: a date arrives as milliseconds since the epoch and is stored as a UTC timestamp of the same
instant, and a point's `x` and `y` become the columns `geometry_x` and `geometry_y`. A polygon layer's geometry
becomes one WKB column, `geometry_wkb` (Esri rings regrouped into polygons and holes by their winding, no repair,
no simplification, no reprojection beyond what the request asked for). A row the server gave no geometry for
(a gappy layer) has nulls there, never a guessed position.

Rows are sorted by object id, the schema comes from the layer's metadata and not from the data, and the file
carries no clock, so identical input gives identical bytes (checked by hash in the tests and on the live run).
When the retrieval time is needed it is in the run record, not in the file.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely and pyarrow ship partial types)
import base64
import io
import json
from collections.abc import Callable, Iterable
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from shapely.geometry import MultiPolygon, Polygon

from minetl.connectors.arcgis import LayerField, LayerInfo
from minetl.core.errors import ChangedShapeError

GEOMETRY_X = "geometry_x"
GEOMETRY_Y = "geometry_y"
GEOMETRY_WKB = "geometry_wkb"
POINT = "esriGeometryPoint"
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
    "esriFieldTypeBlob": pa.binary(),  # served as base64 text; stored as the bytes
}
_INTS = frozenset({"esriFieldTypeOID", "esriFieldTypeInteger", "esriFieldTypeSmallInteger", "esriFieldTypeBigInteger"})
_FLOATS = frozenset({"esriFieldTypeDouble", "esriFieldTypeSingle"})
_STRINGS = frozenset({"esriFieldTypeString", "esriFieldTypeGUID", "esriFieldTypeGlobalID"})
_BLOB = "esriFieldTypeBlob"
_GEOMETRY = "esriFieldTypeGeometry"


def attribute_fields(layer: LayerInfo) -> tuple[LayerField, ...]:
    return tuple(f for f in layer.fields if f.type != _GEOMETRY)


def arrow_schema(layer: LayerInfo) -> pa.Schema:
    if layer.geometry_type not in (None, POINT, POLYGON):
        raise ChangedShapeError(f"geometry type {layer.geometry_type} is not supported yet by the arcgis table")
    columns: list[pa.Field] = []
    for field in attribute_fields(layer):
        if field.type not in _ARROW:
            raise ChangedShapeError(f"field {field.name} has type {field.type}, which the arcgis table does not read")
        columns.append(pa.field(field.name, _ARROW[field.type]))
    if layer.geometry_type == POINT:
        columns += [pa.field(GEOMETRY_X, pa.float64()), pa.field(GEOMETRY_Y, pa.float64())]
    elif layer.geometry_type == POLYGON:
        columns.append(pa.field(GEOMETRY_WKB, pa.binary()))
    return pa.schema(columns)


def _checker(field: LayerField) -> Callable[[object], bool]:
    kind = field.type
    if kind in _INTS or kind == "esriFieldTypeDate":
        return lambda v: isinstance(v, int) and not isinstance(v, bool)
    if kind in _FLOATS:
        return lambda v: isinstance(v, int | float) and not isinstance(v, bool)
    return lambda v: isinstance(v, str)  # _STRINGS and blobs; the others were refused by arrow_schema


def _number(value: object) -> float | None:
    """A coordinate, or None for the `"NaN"` and nulls that a gappy layer serves in place of a geometry."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value == value:
        return float(value)
    return None


def polygon_wkb(rings: object) -> bytes | None:
    """The WKB of an Esri polygon (`rings`): clockwise rings are shells, counter-clockwise rings are holes, each hole
    goes to the shell that contains it. None when the server gave no rings. The shapes are kept as published, so an
    invalid polygon stays invalid."""
    if not isinstance(rings, list) or not rings:
        return None
    shells: list[Polygon] = []
    holes: list[Any] = []
    for ring in cast("list[Any]", rings):
        coords = [(float(p[0]), float(p[1])) for p in cast("list[list[float]]", ring)]
        if len(coords) < 4:
            raise ChangedShapeError("a polygon ring has fewer than four points")
        line = shapely.LinearRing(coords)
        (holes if line.is_ccw else shells).append(line if line.is_ccw else Polygon(line))
    if not shells:
        raise ChangedShapeError("a polygon has holes and no outer ring")
    parts = [(shell, []) for shell in shells]
    for hole in holes:
        point = Polygon(hole).representative_point()
        home = next((i for i, (shell, _) in enumerate(parts) if shell.contains(point)), 0)
        parts[home][1].append(hole)
    polygons = [Polygon(shell.exterior, inner) for shell, inner in parts]
    shape = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
    return bytes(shapely.to_wkb(shape))


def build_table(layer: LayerInfo, bodies: Iterable[bytes], geometry_bodies: Iterable[bytes] = ()) -> pa.Table:
    """The rows of every page, sorted by object id, in the schema the layer's metadata gives.

    `geometry_bodies` are a gappy layer's geometry windows (`ArcgisConnector.geometry_pages`): each gives the geometry
    of rows whose attributes came in `bodies`.
    """
    schema = arrow_schema(layer)
    fields = attribute_fields(layer)
    known = {f.name: _checker(f) for f in fields}
    rows: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    for body in bodies:
        page = cast("dict[str, Any]", json.loads(body))
        for feature in cast("list[dict[str, Any]]", page["features"]):
            attributes = cast("dict[str, Any]", feature.get("attributes") or {})
            for name, value in attributes.items():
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
    for oid, attributes, own in rows:
        geometry = windowed.get(oid, own)
        for field in fields:
            value = attributes.get(field.name)
            columns[field.name].append(base64.b64decode(value) if field.type == _BLOB and value is not None else value)
        if GEOMETRY_X in columns:
            columns[GEOMETRY_X].append(_number(geometry.get("x")))
            columns[GEOMETRY_Y].append(_number(geometry.get("y")))
        if GEOMETRY_WKB in columns:
            columns[GEOMETRY_WKB].append(polygon_wkb(geometry.get("rings")))
    try:
        return pa.Table.from_arrays([pa.array(columns[f.name], type=f.type) for f in schema], schema=schema)
    except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError) as exc:
        raise ChangedShapeError(f"a value does not fit its declared column type: {exc}") from None


def parquet_bytes(table: pa.Table, metadata: dict[str, str]) -> bytes:
    """Deterministic Parquet: fixed codec, row-group size and version, no clock, schema metadata sorted."""
    table = table.replace_schema_metadata({k: metadata[k] for k in sorted(metadata)})
    sink = io.BytesIO()
    pq.write_table(  # pyright: ignore[reportUnknownMemberType]
        table,
        sink,
        compression="zstd",
        compression_level=9,
        row_group_size=50_000,
        version="2.6",
        data_page_version="2.0",
        use_dictionary=True,
        write_statistics=True,
        store_schema=True,  # keeps the key-value metadata and the UTC timestamps; the blob is deterministic,
    )
    return sink.getvalue()
