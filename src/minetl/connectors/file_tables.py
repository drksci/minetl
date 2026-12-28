"""Tables of the document-shaped sources, as served: every name as the publisher spelled it.

CSV, XML and SPARQL answers hold text, so every field of theirs is a string. A GeoPackage and a GeoJSON document say
their types, which are kept. KML holds text.

`source/` keeps what was published (ARCHITECTURE section 2): nothing is typed, mapped or dropped here, so the
heritage XML, the CSVs and the SPARQL answer each become one table whose columns are the publisher's
own. Repeated XML elements become a list. Typing and meaning are the business of harmonise and facets.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (shapely and pyarrow ship partial types)
import csv
import io
import json
import sqlite3
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import IO, Any, NamedTuple, cast

import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from pydantic import BaseModel, ConfigDict
from pyproj import Transformer

from minetl.connectors.access import slugs
from minetl.connectors.gml import local_name
from minetl.connectors.ports import allow_field_size, own_name, require_crs
from minetl.connectors.wfs import build_table, typed_array
from minetl.core.arrow import added, with_added
from minetl.core.errors import ChangedShapeError

_Path = tuple[str, ...]  # the element names that lead from an XML record to a value
# an XML element's children by name, its attributes under `@name`; one with neither is its text, and `_TEXT` holds the
# text of one that has attributes
_Node = dict[str, list["_Node | str"]]
_TEXT = ""


_BATCH = 100_000  # the rows of a csv held as Python strings at a time


class Position(BaseModel):
    """Where a csv row's point is: `lon` and `lat` columns, or the `easting`, `northing` and `zone` of a grid
    (the zone added to `epsg_base`, 28300 for MGA94, is the grid's EPSG code)."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    lon: str | None = None
    """The longitude column."""
    lat: str | None = None
    """The latitude column."""
    easting: str | None = None
    """The easting column of a grid."""
    northing: str | None = None
    """The northing column of a grid."""
    zone: str | None = None
    """The grid's zone column."""
    epsg_base: int | None = None
    """Added to the zone for the grid's EPSG code (28300 for MGA94)."""


def _number(value: object) -> float | None:
    try:
        return float(str(value)) if value is not None else None
    except ValueError:
        return None


def point_column(table: pa.Table, position: Position, crs: str | None) -> pa.Array:
    """`geometry_wkb` for a csv table: a point per row, null where a coordinate is missing or not a number."""
    p = position

    def column(name: str) -> list[object]:
        return cast("list[object]", table[name].to_pylist())

    if p.lon and p.lat:
        xs, ys = [_number(v) for v in column(p.lon)], [_number(v) for v in column(p.lat)]
    elif p.easting and p.northing and p.zone and p.epsg_base and crs and crs.startswith("EPSG:"):
        east, north, zone = column(p.easting), column(p.northing), column(p.zone)
        xs, ys = [None] * table.num_rows, [None] * table.num_rows
        transformers: dict[int, Transformer] = {}
        for i in range(table.num_rows):
            e, n, z = _number(east[i]), _number(north[i]), _number(zone[i])
            if e is None or n is None or z is None:
                continue
            code = p.epsg_base + int(z)
            tr = transformers.setdefault(code, Transformer.from_crs(code, int(crs[5:]), always_xy=True))
            xs[i], ys[i] = tr.transform(e, n)
    else:
        raise ChangedShapeError(
            "options.position needs lon and lat, or easting, northing, zone and epsg_base with a crs"
        )
    return pa.array(
        [
            None if x is None or y is None else bytes(shapely.to_wkb(shapely.Point(x, y), byte_order=1))
            for x, y in zip(xs, ys, strict=True)
        ],
        type=pa.binary(),
    )


def _table(columns: dict[str, list[Any]], lists: set[str]) -> pa.Table:
    arrays = {
        name: pa.array(values, type=pa.list_(pa.string()) if name in lists else pa.string())
        for name, values in columns.items()
    }
    return pa.Table.from_pydict(arrays)


def csv_table(
    source: bytes | IO[bytes],
    *,
    size: int | None = None,
    encoding: str = "utf-8-sig",
    delimiter: str = ",",
    columns: Sequence[str] = (),
    quoting: bool = True,
) -> pa.Table:
    """The rows as served, read from a stream of `size` bytes a batch at a time, so that only the table is held.
    `columns` names those of a file with no header row; without `quoting` a quote is an ordinary character."""
    if isinstance(source, bytes):
        source, size = io.BytesIO(source), len(source)
    allow_field_size(size or sys.maxsize)
    text = io.TextIOWrapper(source, encoding=encoding, newline="")  # any line end, kept in a quoted cell
    reader = csv.reader(text, delimiter=delimiter, quoting=csv.QUOTE_MINIMAL if quoting else csv.QUOTE_NONE)
    header = list(columns) or next(reader, None)
    if header is None:
        raise ChangedShapeError("the CSV is empty")
    if len(set(header)) != len(header) or not all(header):
        raise ChangedShapeError("the CSV header has an empty or repeated column name")
    batch: list[list[str | None]] = [[] for _ in header]
    held: list[list[pa.Array]] = [[] for _ in header]

    def keep() -> None:
        for cells, arrays in zip(batch, held, strict=True):
            arrays.append(pa.array(cells, type=pa.string()))
            cells.clear()

    for row in reader:
        if not row:
            continue
        if len(row) != len(header):
            raise ChangedShapeError(f"a CSV row has {len(row)} cells, the header {len(header)}")
        for cells, cell in zip(batch, row, strict=True):
            cells.append(cell or None)
        if len(batch[0]) == _BATCH:
            keep()
    keep()
    table = pa.table({h: pa.chunked_array(a, pa.string()) for h, a in zip(header, held, strict=True)})
    if columns and not table.num_rows:
        raise ChangedShapeError("the CSV is empty")
    return table.combine_chunks()


def xml_table(source: bytes | IO[bytes], *, record_tag: str, attributes: bool = False) -> pa.Table:
    """One row per `record_tag` element. An element with text is a column named by the path of element names that
    leads to it from the record (`Contaminant.Name`), its text stripped; one that repeats anywhere makes a list, a
    list of lists where an element above it repeats too, so each value stays with the elements that held it. An
    element that mixes text and elements is one value, all its text. With `attributes`, an element's attributes are
    columns too: `@name` for the record's own, `path@name` below it, listed as their element is."""
    try:
        records = list(_records(io.BytesIO(source) if isinstance(source, bytes) else source, record_tag, attributes))
    except ET.ParseError as exc:
        raise ChangedShapeError(f"the XML does not parse: {exc}") from None
    if not records:
        raise ChangedShapeError(f"the XML has no <{record_tag}> elements")
    leaves: set[_Path] = set()
    parents: set[_Path] = set()
    texts: set[_Path] = set()
    repeated: set[_Path] = set()
    for record in records:
        _scan(record, (), leaves, parents, texts, repeated)
    # an element that is empty here and holds others elsewhere is no column of its own
    paths = sorted((_column(p), p) for p in leaves if p not in parents or p in texts)
    if len({name for name, _ in paths}) != len(paths):
        raise ChangedShapeError("two elements of the XML have one column name")
    columns: dict[str, pa.Array] = {}
    for name, path in paths:
        depth = sum(path[: i + 1] in repeated for i in range(len(path)))
        dtype = pa.string()
        for _ in range(depth):
            dtype = pa.list_(dtype)
        values = [_value(record, path, 0, repeated) for record in records]
        columns[name] = pa.array(values if depth else [v or None for v in values], type=dtype)
    return pa.Table.from_pydict(columns)


def _records(source: IO[bytes], record_tag: str, attributes: bool) -> Iterator[_Node]:
    """Every record of the document, in the order it starts. Parsed element by element, and each is let go of once it
    is read, so that the document is never held as a tree."""
    held: list[ET.Element] = []  # the elements still open
    inside = 0  # of them, how many are records
    for event, element in ET.iterparse(source, events=("start", "end")):
        is_record = local_name(element.tag) == record_tag
        if event == "start":
            held.append(element)
            inside += is_record
            continue
        held.pop()
        inside -= is_record
        if inside:
            continue
        if is_record:
            yield from (_node(e, attributes) for e in element.iter() if local_name(e.tag) == record_tag)
        if held:
            held[-1].remove(element)


def _node(element: ET.Element, attributes: bool) -> _Node:
    found = _attributes(element) if attributes else {}
    for child in element:
        mixed = (child.text or "").strip() or any((c.tail or "").strip() for c in child)
        value: _Node | str
        if len(child) and not mixed:
            value = _node(child, attributes)
        else:
            value = text = " ".join("".join(child.itertext()).split())
            if attributes and child.attrib:
                value = _attributes(child)
                value[_TEXT] = [text]
        found.setdefault(sys.intern(local_name(child.tag)), []).append(value)
    return found


def _attributes(element: ET.Element) -> _Node:
    found: _Node = {}
    for name, value in element.attrib.items():
        found.setdefault(sys.intern(f"@{local_name(name)}"), []).append(value)
    return found


def _column(path: _Path) -> str:
    """`Contaminant.Name`, and `Contaminant@code` for an attribute."""
    return "".join(n if n.startswith("@") or not i else f".{n}" for i, n in enumerate(path))


def _scan(
    node: _Node | str, at: _Path, leaves: set[_Path], parents: set[_Path], texts: set[_Path], repeated: set[_Path]
) -> None:
    """Note where `node`, at the path `at`, has values, elements and repeats."""
    if isinstance(node, str):
        leaves.add(at)
        if node:
            texts.add(at)
        return
    for name, values in node.items():
        if name == _TEXT:
            _scan(values[0], at, leaves, parents, texts, repeated)
        elif name.startswith("@"):
            leaves.add((*at, name))
        else:
            parents.add(at)
            if len(values) > 1:
                repeated.add((*at, name))
            for value in values:
                _scan(value, (*at, name), leaves, parents, texts, repeated)


def _value(node: _Node | str | None, path: _Path, i: int, repeated: set[_Path]) -> Any:
    """What the column of `path` holds under `node`, `i` names down it. An element that is not there where others are
    listed leaves a null in its place, so that item n of every list under one element is of the same one."""
    if i == len(path):
        if isinstance(node, dict):
            node = node[_TEXT][0] if _TEXT in node else None
        return node if isinstance(node, str) else None
    found = node.get(path[i], []) if isinstance(node, dict) else []
    if path[: i + 1] in repeated:
        return [_value(child, path, i + 1, repeated) for child in found]
    return _value(found[0] if found else None, path, i + 1, repeated)


def sparql_json_table(body: bytes) -> pa.Table:
    """One row per binding; each variable a column holding the bound value (a `uri` or a literal) as a string."""
    try:
        data = cast("dict[str, Any]", json.loads(body))
        variables = cast("list[str]", data["head"]["vars"])
        bindings = cast("list[dict[str, dict[str, Any]]]", data["results"]["bindings"])
    except (ValueError, KeyError) as exc:
        raise ChangedShapeError(f"not a SPARQL JSON result: {type(exc).__name__}") from None
    columns: dict[str, list[Any]] = {v: [] for v in variables}
    for b in bindings:
        for v in variables:
            columns[v].append(str(b[v]["value"]) if v in b else None)
    return _table(columns, set())


def geojson_table(body: bytes, crs: str | None) -> pa.Table:
    """A GeoJSON FeatureCollection as `wfs.build_table` types it; a feature's id is optional and not assumed unique.
    A `crs` the document names must be the entry's: nothing is reprojected."""
    try:
        data = cast("object", json.loads(body))
    except ValueError as exc:
        raise ChangedShapeError(f"the GeoJSON does not parse: {exc}") from None
    page = cast("dict[str, Any]", data) if isinstance(data, dict) else {}
    if page.get("type") != "FeatureCollection" or not isinstance(page.get("features"), list):
        raise ChangedShapeError("the document is not a GeoJSON FeatureCollection")
    member = cast("dict[str, Any]", page.get("crs") or {})
    name = str(cast("dict[str, Any]", member.get("properties") or {}).get("name") or "")
    if name and crs:
        code = "4326" if name.endswith("CRS84") else name.rsplit(":", 1)[-1]
        if f"EPSG:{code}" != crs.upper():
            raise ChangedShapeError(f"the GeoJSON is in {name}, not the entry's {crs}")
    return build_table(cast("list[dict[str, Any]]", page["features"]), require_id=False, unique_ids=False)


def parquet_table(body: bytes, crs: str | None) -> pa.Table:
    """A Parquet file with the types it declares. The primary geometry column of a GeoParquet is `geometry_wkb`, and
    the CRS the file states for it (CRS84 where it states none, as the format says) must be the entry's."""
    try:
        table = pq.ParquetFile(pa.BufferReader(body)).read()
    except pa.ArrowException as exc:
        raise ChangedShapeError(f"not a readable Parquet file: {exc}") from None
    geo = (table.schema.metadata or {}).get(b"geo")
    table = table.replace_schema_metadata(None)  # it would name the column by its old name
    if geo is None:
        return table
    try:
        said = cast("dict[str, Any]", json.loads(geo))
        name = str(said["primary_column"])
        column = cast("dict[str, Any]", said["columns"][name])
        at = table.column_names.index(name)
    except (ValueError, KeyError, TypeError) as exc:
        raise ChangedShapeError(f"the GeoParquet metadata cannot be read: {exc!r}") from None
    if column.get("encoding") != "WKB":
        raise ChangedShapeError(f"the GeoParquet geometry is encoded as {column.get('encoding')}, not WKB")
    if crs:
        require_crs(column.get("crs", "OGC:CRS84"), crs, "the GeoParquet geometry")
    renamed = own_name("geometry_wkb", [n for n in table.column_names if n != name])
    return table.set_column(at, added(renamed, pa.binary()), table[name].cast(pa.binary()))


_ENVELOPE = (0, 32, 48, 48, 64)  # bytes of a GeoPackage geometry header's envelope, by its indicator
_SQLITE = {
    "BOOLEAN": pa.bool_(),
    "TINYINT": pa.int64(),
    "SMALLINT": pa.int64(),
    "MEDIUMINT": pa.int64(),
    "INT": pa.int64(),
    "INTEGER": pa.int64(),
    "FLOAT": pa.float64(),
    "DOUBLE": pa.float64(),
    "REAL": pa.float64(),
    "BLOB": pa.binary(),
}


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _wkb_of(blob: object) -> bytes | None:
    """The WKB inside a GeoPackage geometry, as written: the header before it is dropped, nothing is re-encoded."""
    if blob is None:
        return None
    if not isinstance(blob, bytes) or blob[:2] != b"GP" or len(blob) < 8 or (blob[3] >> 1) & 7 >= len(_ENVELOPE):
        raise ChangedShapeError("a geometry is not a GeoPackage geometry")
    return None if blob[3] & 0x10 else blob[8 + _ENVELOPE[(blob[3] >> 1) & 7] :]  # 0x10: the empty geometry


def gpkg_tables(path: Path, crs: str | None) -> dict[str, pa.Table]:
    """Every feature and attribute table of a GeoPackage, typed by the column's declared type, the geometry as
    `geometry_wkb`. A `crs` the entry names must be the one the geometries are stored in: nothing is reprojected."""
    database = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        contents = database.execute(
            "SELECT table_name FROM gpkg_contents WHERE data_type IN ('features', 'attributes') ORDER BY table_name"
        ).fetchall()
        if not contents:
            raise ChangedShapeError("the GeoPackage holds no table")
        names = slugs([str(row[0]) for row in contents])
        return {slug: _gpkg_table(database, table, crs) for table, slug in names.items()}
    except sqlite3.Error as exc:
        raise ChangedShapeError(f"not a readable GeoPackage: {exc}") from None
    finally:
        database.close()


def _gpkg_table(database: sqlite3.Connection, table: str, crs: str | None) -> pa.Table:
    found = database.execute(
        "SELECT g.column_name, s.organization, s.organization_coordsys_id, g.srs_id FROM gpkg_geometry_columns g "
        "JOIN gpkg_spatial_ref_sys s ON s.srs_id = g.srs_id WHERE g.table_name = ?",
        (table,),
    ).fetchone()
    geometry = str(found[0]) if found else None
    declared = [(str(r[1]), str(r[2])) for r in database.execute(f"PRAGMA table_info({_quoted(table)})")]
    # 0 and -1 are the standard's "undefined": a layer so declared that holds no geometry is a table without one
    if found and found[3] in (0, -1):
        query = f"SELECT EXISTS(SELECT 1 FROM {_quoted(table)} WHERE {_quoted(str(found[0]))} IS NOT NULL)"
        if not database.execute(query).fetchone()[0]:
            declared = [d for d in declared if d[0] != geometry]
            found = geometry = None
    if found and crs and f"{found[1]}:{found[2]}".upper() != crs.upper():
        raise ChangedShapeError(f"{table} is stored in {found[1]}:{found[2]}, not the entry's {crs}")
    rows = database.execute(f"SELECT {', '.join(_quoted(n) for n, _ in declared)} FROM {_quoted(table)}").fetchall()
    arrays: list[pa.Array] = []
    fields: list[pa.Field[Any]] = []
    for i, (name, kind) in enumerate(declared):
        values: list[Any] = [row[i] for row in rows]
        dtype = _SQLITE.get(kind.split("(")[0].strip().upper(), pa.string())  # TEXT, DATE and DATETIME are text
        if is_shape := name == geometry:
            name = own_name("geometry_wkb", [n for n, _ in declared if n != geometry])
            dtype, values = pa.binary(), [_wkb_of(v) for v in values]
        elif pa.types.is_boolean(dtype):
            values = [None if v is None else bool(v) for v in values]
        arrays.append(typed_array(name, values, dtype))
        fields.append(added(name, dtype) if is_shape else pa.field(name, dtype))
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields))


_KML_GEOMETRIES = ("Point", "LineString", "LinearRing", "Polygon", "MultiGeometry", "Model", "Track", "MultiTrack")
_KML_STYLING = ("Style", "StyleMap", "LookAt", "Camera", "Region")  # how to draw a placemark, not what it is


class Placemark(NamedTuple):
    """One `Placemark` as served: its id, the names of the folders that hold it, and each of its own elements and
    `ExtendedData` values as text. A geometry that cannot be read is null, with the reason."""

    feature_id: str | None
    folder: str
    values: dict[str, list[str]]
    wkb: bytes | None
    error: str | None


def kml_root(body: bytes) -> ET.Element:
    try:
        return ET.fromstring(body)
    except (ET.ParseError, ValueError, LookupError) as exc:  # the last two: an encoding that cannot be read
        raise ChangedShapeError(f"the KML does not parse: {exc}") from None


def placemarks(root: ET.Element, crs: str | None) -> list[Placemark]:
    """Every placemark of a document. No ring is closed and no coordinate guessed."""
    if crs and crs.upper() != "EPSG:4326":
        raise ChangedShapeError(f"KML is in EPSG:4326, not the entry's {crs}")
    out: list[Placemark] = []
    for folders, placemark in _placemarks(root, ()):
        theirs: dict[str, list[str]] = {}
        shape: bytes | None = None
        error: str | None = None
        for child in placemark:
            tag = local_name(child.tag)
            if tag in _KML_GEOMETRIES:
                try:
                    shape = bytes(shapely.to_wkb(_kml_geometry(child), byte_order=1))
                except (ValueError, shapely.errors.GEOSException) as exc:
                    error = str(exc)
            elif tag == "ExtendedData":
                for name, value in _extended(child):
                    # a placemark has a `name` and a `description` of its own
                    theirs.setdefault(f"extended_{name}" if name in ("name", "description") else name, []).append(value)
            elif tag not in _KML_STYLING:
                for leaf in [e for e in child.iter() if len(e) == 0]:  # a TimeStamp's `when`, say
                    theirs.setdefault(local_name(leaf.tag), []).append(leaf.text or "")
        out.append(Placemark(placemark.get("id"), "/".join(folders), theirs, shape, error))
    return out


def kml_table(body: bytes, crs: str | None) -> pa.Table:
    """One row per `Placemark`, with a column for each of its values, `geometry_wkb` and, when one cannot be read,
    `geometry_error`. A value of the publisher's with the name of one of our columns keeps it, and ours is renamed
    (`own_name`)."""
    found = placemarks(kml_root(body), crs)
    if not found:
        raise ChangedShapeError("the KML has no placemarks")
    wkb, errors = [p.wkb for p in found], [p.error for p in found]
    taken = {name for p in found for name in p.values}
    id_name, folder_name = own_name("feature_id", taken), own_name("folder", taken)
    rows: list[dict[str, list[str]]] = []
    for fid, folder, theirs, *_ in found:
        ours = ({id_name: [fid]} if fid else {}) | ({folder_name: [folder]} if folder else {})
        rows.append(ours | theirs)
    names = dict.fromkeys([id_name, *(n for r in rows for n in r)])
    repeated = {n for r in rows for n, v in r.items() if len(v) > 1}
    columns: dict[str, list[Any]] = {
        n: [r.get(n, []) if n in repeated else (r[n][0] or None) if n in r else None for r in rows] for n in names
    }
    table = with_added(_table(columns, repeated), id_name, folder_name)
    table = table.append_column(added(own_name("geometry_wkb", taken), pa.binary()), pa.array(wkb, type=pa.binary()))
    if not any(errors):
        return table
    return table.append_column(
        added(own_name("geometry_error", taken), pa.string()), pa.array(errors, type=pa.string())
    )


def _placemarks(element: ET.Element, folders: tuple[str, ...]) -> Iterator[tuple[tuple[str, ...], ET.Element]]:
    for child in element:
        tag = local_name(child.tag)
        if tag == "Placemark":
            yield folders, child
        elif tag == "Folder":
            name = next((c.text or "" for c in child if local_name(c.tag) == "name"), "")
            yield from _placemarks(child, (*folders, name))
        else:
            yield from _placemarks(child, folders)


def _extended(data: ET.Element) -> Iterator[tuple[str, str]]:
    for element in data.iter():
        tag, name = local_name(element.tag), element.get("name")
        if tag == "SimpleData" and name:
            yield name, element.text or ""
        elif tag == "Data" and name:
            yield name, next((c.text or "" for c in element if local_name(c.tag) == "value"), "")


def _points(element: ET.Element) -> list[tuple[float, ...]]:
    text = next((c.text or "" for c in element if local_name(c.tag) == "coordinates"), "")
    try:
        points = [tuple(float(v) for v in token.split(",")) for token in text.split()]
    except ValueError:
        raise ValueError("a coordinate is not a number") from None
    if not points or any(len(p) not in (2, 3) for p in points) or len({len(p) for p in points}) > 1:
        raise ValueError("the coordinates are not lon,lat or lon,lat,altitude")
    return points


def _ring(boundary: ET.Element) -> list[tuple[float, ...]]:
    rings = [c for c in boundary if local_name(c.tag) == "LinearRing"]
    if len(rings) != 1:
        raise ValueError("a polygon boundary is not one ring")
    points = _points(rings[0])
    if len(points) < 4 or points[0] != points[-1]:
        raise ValueError("a ring is under four points or not closed")
    return points


def _kml_geometry(element: ET.Element) -> shapely.Geometry:
    tag = local_name(element.tag)
    if tag == "Point":
        points = _points(element)
        if len(points) != 1:
            raise ValueError("a point has more than one position")
        return shapely.Point(points[0])
    if tag in ("LineString", "LinearRing"):
        return shapely.LineString(_points(element))
    if tag == "Polygon":
        outer = [c for c in element if local_name(c.tag) == "outerBoundaryIs"]
        if len(outer) != 1:
            raise ValueError("a polygon has no single outer boundary")
        holes = [_ring(c) for c in element if local_name(c.tag) == "innerBoundaryIs"]
        return shapely.Polygon(_ring(outer[0]), holes)
    if tag == "MultiGeometry":
        parts = [_kml_geometry(c) for c in element if local_name(c.tag) in _KML_GEOMETRIES]
        kinds = {type(p) for p in parts}
        if kinds == {shapely.Point}:
            return shapely.MultiPoint(cast("list[shapely.Point]", parts))
        if kinds == {shapely.LineString}:
            return shapely.MultiLineString(cast("list[shapely.LineString]", parts))
        if kinds == {shapely.Polygon}:
            return shapely.MultiPolygon(cast("list[shapely.Polygon]", parts))
        return shapely.GeometryCollection(parts)
    raise ValueError(f"a {tag} geometry is not read")
