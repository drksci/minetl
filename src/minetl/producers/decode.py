"""`decode`: a snapshot's stored bodies back into the source's tables, in the publisher's own columns, each saying what
is known of it: the CRS of its geometry, the column that names a row, and the publisher's words for its columns."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely and pyarrow ship partial types)
import json
from collections.abc import Mapping
from functools import cache
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import shapely
from pyproj import CRS

from minetl.contracts import resource_name
from minetl.contracts.metadata import META_CRS, META_GEO, META_KEY, META_KEY_FROM, META_TABLE, META_TABLES
from minetl.contracts.records import About
from minetl.contracts.states import Cost, KeyFrom
from minetl.core.arrow import is_added
from minetl.producers.spec import ProducerSpec

DECODE = ProducerSpec(id="decode", version=2, outputs=(), cost=Cost.FREE)  # its outputs are the source's own tables


def decode_tables(decoded: Mapping[str, pa.Table]) -> dict[str, pa.Table]:
    """What an adapter parsed, as resource name -> table. The publisher's name for the table is kept in the schema
    metadata, and the names of all the resources."""
    out: dict[str, pa.Table] = {}
    for name, table in decoded.items():
        meta = {**(table.schema.metadata or {}), META_TABLE.encode(): name.encode()}
        resource = resource_name(name)
        if resource in out:
            raise ValueError(f"two tables of the source are both the resource {resource!r}")
        out[resource] = table.replace_schema_metadata(meta)
    every = ",".join(sorted(out)).encode()
    return {
        r: t.replace_schema_metadata({**cast("dict[bytes, bytes]", t.schema.metadata), META_TABLES.encode(): every})
        for r, t in out.items()
    }


def identified(tables: Mapping[str, pa.Table], about: Mapping[str, About]) -> dict[str, pa.Table]:
    """The decoded tables, each with what is said of it (`about`, by the publisher's name) in its metadata."""
    out: dict[str, pa.Table] = {}
    for resource, table in tables.items():
        meta = cast("dict[bytes, bytes]", table.schema.metadata)
        said = about.get(meta[META_TABLE.encode()].decode(), About())
        known, key = _key(table, said)
        more = {META_KEY_FROM: str(known)} | ({META_KEY: key} if key else {})
        if said.geometry:
            table = _iso_wkb(table, said.geometry)
            name, projjson = _crs(said.crs) if said.crs else (None, None)
            more |= {META_GEO: _geo(said.geometry, projjson)} | ({META_CRS: name} if name else {})
        fields = [_told(f, said.fields[f.name]) if f.name in said.fields else f for f in table.schema]
        told = {**meta, **{k.encode(): v.encode() for k, v in more.items()}}
        out[resource] = table.cast(pa.schema(fields, metadata=told))
    return out


def _told(field: pa.Field[Any], said: Mapping[str, str]) -> pa.Field[Any]:
    return field.with_metadata((field.metadata or {}) | {k.encode(): v.encode() for k, v in said.items()})


MIN_KEY_ROWS = 20  # with fewer, columns are distinct by chance
_ONE_WORD = r"^\S{1,64}$"  # what an id looks like, and a name or a description does not
_NUMBER = r"^[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?$"
# with four digits for the year, or two after slashes: `4.2.10` is a number of a section, not a date
_DATE = r"^(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}|\d{1,2}/\d{1,2}/\d{2})([T ].*)?$"


def _key(table: pa.Table, said: About) -> tuple[KeyFrom, str | None]:
    """The column that names a row: the one the service states, else the first of the publisher's that could. One that
    is not filled and distinct on every row is none, whoever states it."""
    names = table.column_names
    if said.key_column in names:
        is_kept = _is_distinct(table[said.key_column])
        return (KeyFrom.STATED, said.key_column) if is_kept else (KeyFrom.NONE, None)
    if said.may_have_key and table.num_rows >= MIN_KEY_ROWS:
        for field in table.schema:
            if not is_added(field) and _is_like_an_id(table[field.name]) and _is_distinct(table[field.name]):
                return KeyFrom.FOUND, field.name
    return KeyFrom.NONE, None


def _is_distinct(column: pa.ChunkedArray[Any]) -> bool:
    """Whether every row has a value and none repeats. The whole column is sorted, since a set of 13 million texts takes
    2 GB; most columns are told by their first rows."""
    first = column.slice(0, 10_000)
    if column.null_count or pc.count_distinct(first).as_py() < len(first):
        return False
    held = column.combine_chunks()
    held = held.take(pc.sort_indices(held))
    return not pc.any(pc.equal(held[1:], held[:-1])).as_py()


def _is_like_an_id(column: pa.ChunkedArray[Any]) -> bool:
    """Whole numbers, or text that is one short word on every row and not a decimal number or a date throughout."""
    if pa.types.is_integer(column.type):
        return True
    if column.null_count or not (pa.types.is_string(column.type) or pa.types.is_large_string(column.type)):
        return False

    def every(pattern: str) -> bool:
        return bool(pc.all(pc.match_substring_regex(column, pattern)).as_py())

    if not every(_ONE_WORD) or every(_DATE):
        return False
    return not (every(_NUMBER) and pc.any(pc.match_substring_regex(column, "[.,]")).as_py())


@cache
def _crs(crs: str) -> tuple[str, dict[str, Any]]:
    """A CRS by its authority's name, and as PROJJSON."""
    found = CRS.from_user_input(crs)
    authority = found.to_authority()
    return ":".join(authority) if authority else found.to_string(), found.to_json_dict()


def _geo(column: str, projjson: Mapping[str, Any] | None) -> str:
    """The `geo` metadata of GeoParquet 1.1. A null `crs` says that it is not known, and no `geometry_types` that they
    are not listed."""
    said = {"encoding": "WKB", "geometry_types": [], "crs": projjson}
    return json.dumps({"version": "1.1.0", "primary_column": column, "columns": {column: said}}, sort_keys=True)


_EXTENDED = [bytes([flags]) for flags in range(0x20, 0x100, 0x20)]  # top byte of the type: Z, M, SRID


def _iso_wkb(table: pa.Table, name: str) -> pa.Table:
    """Shapes in the extended form that PostGIS made, which shapely writes for one with a height, in the ISO form that
    GeoParquet asks for. The coordinates are the same, and every other shape keeps its bytes."""
    column = table[name].combine_chunks()
    is_extended = pc.is_in(pc.binary_slice(column, 4, 5), pa.array(_EXTENDED, pa.binary()))  # all are little-endian
    if not pc.any(is_extended).as_py():
        return table
    shapes = shapely.from_wkb(column.filter(is_extended).to_numpy(zero_copy_only=False))
    iso = pa.array(shapely.to_wkb(shapes, byte_order=1, flavor="iso"), pa.binary())
    return table.set_column(
        table.column_names.index(name), table.schema.field(name), pc.replace_with_mask(column, is_extended, iso)
    )
