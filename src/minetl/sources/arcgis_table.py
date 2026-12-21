"""ArcGIS query pages to the `source/` table, and the table to deterministic Parquet bytes.

The `source/` layer keeps what the publisher served: every attribute under its own name, typed from the
layer's own field list, nothing renamed, mapped or dropped. Two things are not "as served" and both are
lossless: a date arrives as milliseconds since the epoch and is stored as a UTC timestamp of the same
instant, and a point's `x` and `y` become the columns `geometry_x` and `geometry_y`.

Rows are sorted by object id, the schema comes from the layer's metadata and not from the data, and the file
carries no clock, so identical input gives identical bytes (checked by hash in the tests and on the live run).
When the retrieval time is needed it is in the run record, not in the file.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Iterable
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.connectors.arcgis import LayerField, LayerInfo
from minetl.core.errors import ChangedShapeError

GEOMETRY_X = "geometry_x"
GEOMETRY_Y = "geometry_y"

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
}
_INTS = frozenset({"esriFieldTypeOID", "esriFieldTypeInteger", "esriFieldTypeSmallInteger", "esriFieldTypeBigInteger"})
_FLOATS = frozenset({"esriFieldTypeDouble", "esriFieldTypeSingle"})
_STRINGS = frozenset({"esriFieldTypeString", "esriFieldTypeGUID", "esriFieldTypeGlobalID"})
_GEOMETRY = "esriFieldTypeGeometry"


def attribute_fields(layer: LayerInfo) -> tuple[LayerField, ...]:
    return tuple(f for f in layer.fields if f.type != _GEOMETRY)


def arrow_schema(layer: LayerInfo) -> pa.Schema:
    if layer.geometry_type not in (None, "esriGeometryPoint"):
        raise ChangedShapeError(f"geometry type {layer.geometry_type} is not supported yet by the arcgis table")
    columns: list[pa.Field] = []
    for field in attribute_fields(layer):
        if field.type not in _ARROW:
            raise ChangedShapeError(f"field {field.name} has type {field.type}, which the arcgis table does not read")
        columns.append(pa.field(field.name, _ARROW[field.type]))
    if layer.geometry_type == "esriGeometryPoint":
        columns += [pa.field(GEOMETRY_X, pa.float64()), pa.field(GEOMETRY_Y, pa.float64())]
    return pa.schema(columns)


def _checker(field: LayerField) -> Callable[[object], bool]:
    kind = field.type
    if kind in _INTS or kind == "esriFieldTypeDate":
        return lambda v: isinstance(v, int) and not isinstance(v, bool)
    if kind in _FLOATS:
        return lambda v: isinstance(v, int | float) and not isinstance(v, bool)
    return lambda v: isinstance(v, str)  # _STRINGS; the others were refused by arrow_schema


def _number(value: object) -> float | None:
    """A coordinate, or None for the `"NaN"` and nulls that a gappy layer serves in place of a geometry."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value == value:
        return float(value)
    return None


def build_table(layer: LayerInfo, bodies: Iterable[bytes]) -> pa.Table:
    """The rows of every page, sorted by object id, in the schema the layer's metadata gives."""
    schema = arrow_schema(layer)
    fields = attribute_fields(layer)
    known = {f.name: _checker(f) for f in fields}
    rows: list[tuple[int, dict[str, Any], tuple[float | None, float | None]]] = []
    for body in bodies:
        page = cast("dict[str, Any]", json.loads(body))
        for feature in cast("list[dict[str, Any]]", page["features"]):
            attributes = cast("dict[str, Any]", feature.get("attributes") or {})
            for name, value in attributes.items():
                if name not in known:
                    raise ChangedShapeError(f"a feature has attribute {name!r}, which the layer's field list lacks")
                if value is not None and not known[name](value):
                    raise ChangedShapeError(f"attribute {name!r} holds a {type(value).__name__}, not its declared type")
            geometry = cast("dict[str, Any]", feature.get("geometry") or {})
            oid = attributes.get(layer.object_id_field)
            if not isinstance(oid, int):
                raise ChangedShapeError(f"a feature has no integer {layer.object_id_field}")
            rows.append((oid, attributes, (_number(geometry.get("x")), _number(geometry.get("y")))))
    rows.sort(key=lambda r: r[0])
    columns: dict[str, list[object]] = {name: [] for name in schema.names}
    for _, attributes, (x, y) in rows:
        for field in fields:
            columns[field.name].append(attributes.get(field.name))
        if GEOMETRY_X in columns:
            columns[GEOMETRY_X].append(x)
            columns[GEOMETRY_Y].append(y)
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
