"""Zipped shapefiles and file geodatabases, read by GDAL (through `pyogrio`) from the zip as served.

One table a shapefile, or a geodatabase layer, named for it. Columns keep the type the format declares, and the
geometry is `geometry_wkb`. A geodatabase's object id is a column; a shapefile has none. Nothing is reprojected: a
layer in another CRS than the entry's is refused.

A text value that is not valid in the file's declared encoding is null, with the column named in `decode_error`. A
geometry GDAL could not read is null, with its warning in `geometry_error`. A number GDAL could read only in part
refuses the table, since GDAL gives a wrong number and does not say in which row.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyogrio and pyarrow ship partial types)
import warnings
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import pyarrow as pa
from pyproj import CRS

from minetl.connectors.access import slugs
from minetl.connectors.ports import Format, own_name
from minetl.core.errors import ChangedShapeError


def _datasets(archive: Path, kind: str) -> list[str]:
    try:
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
    except zipfile.BadZipFile:
        raise ChangedShapeError("the document is not a zip") from None
    if kind == Format.SHAPEFILE:
        return sorted(n for n in names if n.lower().endswith(".shp"))
    folders = (PurePosixPath(n).parts for n in names)
    return sorted({"/".join(p[: i + 1]) for p in folders for i, part in enumerate(p) if part.lower().endswith(".gdb")})


def require_crs(stored: object, crs: str, what: str) -> None:
    """Refuse `what` when the CRS it states is not the entry's, or it states none: nothing is reprojected."""
    if not stored:
        raise ChangedShapeError(f"{what} has no stated CRS, not the entry's {crs}")
    found = CRS.from_user_input(stored)
    if not found.equals(CRS.from_user_input(crs), ignore_axis_order=True):
        raise ChangedShapeError(f"{what} is in {found.name}, not the entry's {crs}")


def vector_tables(
    archive: Path,
    kind: Literal[Format.SHAPEFILE, Format.GDB],
    members: tuple[str, ...],
    crs: str | None,
    max_features: int | None = None,
) -> dict[str, pa.Table]:
    """`max_features`, for a sample: only the first so many features of each layer are read."""
    import pyogrio  # loaded here: see gml.py

    found = _datasets(archive, kind)
    if members:
        missing = sorted(set(members) - set(found))
        if missing:
            raise ChangedShapeError(f"the zip holds no {kind} {missing}")
        found = [n for n in found if n in members]
    if not found:
        raise ChangedShapeError(f"the zip holds no such {kind}")
    inside = f"/vsizip/{{{archive.resolve()}}}/"
    layers: list[tuple[str, str, str | None]] = []  # table name, dataset, layer
    for dataset in found:
        if kind == Format.SHAPEFILE:
            layers.append((PurePosixPath(dataset).stem, inside + dataset, None))
        else:
            layers.extend((str(n), inside + dataset, str(n)) for n, _ in pyogrio.list_layers(inside + dataset))
    names = [name for name, _, _ in layers]
    if len(set(names)) != len(names):
        raise ChangedShapeError("two layers of the zip have one name")
    slug = slugs(names)
    return {slug[name]: _layer(path, layer, kind, crs, max_features) for name, path, layer in layers}


def _layer(path: str, layer: str | None, kind: str, crs: str | None, max_features: int | None) -> pa.Table:
    import pyogrio

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RuntimeWarning)
        try:
            meta, table = pyogrio.read_arrow(
                path, layer=layer, return_fids=kind == Format.GDB, max_features=max_features
            )
        except Exception as exc:
            raise ChangedShapeError(f"the {kind} cannot be read: {exc}") from None
    said = sorted({str(w.message) for w in caught if issubclass(w.category, RuntimeWarning)})
    for message in said:
        if "parsed incompletely" in message or "out of range" in message:
            raise ChangedShapeError(f"a number cannot be read: {message}")
    geometry = str(meta.get("geometry_name") or "wkb_geometry")
    if geometry in table.column_names and crs:
        require_crs(meta.get("crs"), crs, "the layer")
    theirs = set(table.column_names) - {geometry, "OGC_FID"}
    fid = own_name(str(meta.get("fid_column") or "OBJECTID"), theirs)
    columns: dict[str, Any] = {}
    failed: dict[int, list[str]] = {}
    for name in table.column_names:
        column = table[name]
        if name == geometry:
            continue
        if pa.types.is_string(column.type) or pa.types.is_large_string(column.type):
            column = _text(name, column, failed)
        columns[fid if name == "OGC_FID" else name] = column
    if geometry in table.column_names:
        wkb = table[geometry].cast(pa.binary())
        columns[own_name("geometry_wkb", columns)] = wkb
        if said and wkb.null_count:  # asked first: a list of every geometry is large
            missing = wkb.is_null().to_pylist()
            columns[own_name("geometry_error", columns)] = pa.array(
                ["; ".join(said) if m else None for m in missing], type=pa.string()
            )
    if failed:
        columns[own_name("decode_error", columns)] = pa.array(
            [f"not valid text: {', '.join(failed[i])}" if i in failed else None for i in range(table.num_rows)],
            type=pa.string(),
        )
    return pa.table(columns)


def _text(name: str, column: pa.ChunkedArray[Any], failed: dict[int, list[str]]) -> Any:
    try:
        column.validate(full=True)
        return column
    except pa.ArrowInvalid:
        values: list[str | None] = []
        for i, raw in enumerate(column.cast(pa.binary()).to_pylist()):
            try:
                values.append(None if raw is None else raw.decode())
            except UnicodeDecodeError:
                values.append(None)
                failed.setdefault(i, []).append(name)
        return pa.array(values, type=pa.string())
