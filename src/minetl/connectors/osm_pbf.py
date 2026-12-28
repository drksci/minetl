"""The `osm_pbf` format of the `file` connector: tables of tagged objects from an OpenStreetMap extract.

Each table of `options.tables` keeps the objects whose tags `match` (every key, one of its values): `osm_id` (`n1`,
`w2`, `r3`), one text column for each tag of `keep`, and the geometry. `geometry: point` reads nodes, and ways and
relations that close an area as one point inside it (`lon`, `lat` beside `geometry_wkb`); `geometry: area` reads
closed areas only, as multipolygons. Which tags matter is the catalogue's to say; nothing here names a region.
"""

from __future__ import annotations

# pyosmium ships partial types: its objects are read as unknown here and nowhere else.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportAttributeAccessIssue=false, reportUnknownParameterType=false
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import shapely
from pydantic import BaseModel, ConfigDict

from minetl.connectors.ports import own_name
from minetl.core.arrow import added
from minetl.core.errors import ChangedShapeError


class OsmTable(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    match: Mapping[str, tuple[str, ...]]
    """Tag -> the values kept; an object must satisfy every tag."""
    keep: tuple[str, ...]
    """The tags that become columns."""
    geometry: Literal["point", "area"]
    """What geometry a kept object gives."""


def osm_tables(extract: Path, tables: Mapping[str, OsmTable]) -> dict[str, pa.Table]:
    import osmium

    if not tables:
        raise ChangedShapeError("options.format osm_pbf needs options.tables")
    rows: dict[str, list[dict[str, Any]]] = {name: [] for name in tables}
    wkb = osmium.geom.WKBFactory()
    # An object reaches Python only if it carries one of the values some table asks of its first tag.
    wanted = [(key, value) for t in tables.values() for key, values in list(t.match.items())[:1] for value in values]
    keys = osmium.filter.TagFilter(*wanted)
    # The reader takes a path: its in-memory buffer is many times slower on a country extract.
    _read(extract, keys, tables, rows, wkb)
    return {name: _table(rows[name], tables[name]) for name in tables}


def _read(
    path: Path, keys: Any, tables: Mapping[str, OsmTable], rows: dict[str, list[dict[str, Any]]], wkb: Any
) -> None:
    import osmium

    # Areas need every node's place. libosmium's own index in a file, not in memory: a country has hundreds of millions
    # of nodes, and a file's pages can be dropped by the system where an index in memory could only be swapped.
    try:
        with tempfile.TemporaryDirectory() as folder:
            index = f"sparse_file_array,{Path(folder) / 'nodes'}"
            objects = osmium.FileProcessor(osmium.io.File(str(path), "pbf")).with_locations(index)
            for obj in objects.with_areas(keys).with_filter(keys):
                for name, spec in tables.items():
                    if not all(obj.tags.get(k) in values for k, values in spec.match.items()):
                        continue
                    if obj.is_node() and spec.geometry == "point":
                        if not obj.location.valid():
                            continue
                        osm_id, point = f"n{obj.id}", shapely.Point(obj.location.lon, obj.location.lat)
                        rows[name].append(_row(osm_id, obj, spec, point))
                    elif obj.is_area():
                        osm_id = f"{'w' if obj.from_way() else 'r'}{obj.orig_id()}"
                        try:
                            shape = shapely.from_wkb(bytes.fromhex(wkb.create_multipolygon(obj)))
                        except RuntimeError:  # a broken ring: the mapper's error, not a row we can place
                            continue
                        if spec.geometry == "point":
                            shape = shapely.point_on_surface(shape)
                        rows[name].append(_row(osm_id, obj, spec, shape))
    except RuntimeError as exc:
        raise ChangedShapeError(f"not a readable OpenStreetMap extract: {exc}") from None


def _row(osm_id: str, obj: Any, spec: OsmTable, shape: Any) -> dict[str, Any]:
    row: dict[str, Any] = {own_name("osm_id", spec.keep): osm_id} | {tag: obj.tags.get(tag) for tag in spec.keep}
    if spec.geometry == "point":
        row |= {own_name("lon", spec.keep): round(shape.x, 7), own_name("lat", spec.keep): round(shape.y, 7)}
    row[own_name("geometry_wkb", spec.keep)] = shapely.to_wkb(shape)
    return row


def _table(rows: list[dict[str, Any]], spec: OsmTable) -> pa.Table:
    osm_id = own_name("osm_id", spec.keep)
    fields: list[pa.Field[Any]] = [pa.field(c, pa.string()) for c in (osm_id, *spec.keep)]
    if spec.geometry == "point":
        fields += [added(own_name(c, spec.keep), pa.float64()) for c in ("lon", "lat")]
    fields.append(added(own_name("geometry_wkb", spec.keep), pa.binary()))
    ordered = sorted(rows, key=lambda r: (r[osm_id][0], int(r[osm_id][1:])))
    return pa.Table.from_pylist(ordered, schema=pa.schema(fields))
