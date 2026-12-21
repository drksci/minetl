"""Extractors: an original file (or a service dump) becomes tables, at stage time.

Every extractor yields `Extracted` tables: a name, rows as dicts, declared field kinds if the format has
them. Nothing is dropped here: what an extractor cannot read is reported in `skipped`.

Kinds are `string`, `int`, `float`, `bool`, `date` (see stage.py for how a value is fitted to a kind).
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import zipfile
from typing import Iterator

import pyarrow as pa
import shapely
import shapely.geometry
import zstandard

csv.field_size_limit(1 << 30)

NULL_SENTINEL = "\x1fNULL\x1f"  # what mdb-export prints for a NULL (`-0`), so "" and NULL stay different
MDB_TIMEOUT = 600


@dataclasses.dataclass
class Extracted:
    name: str  # table name relative to the original ("dir/file.csv", "dir/file.mdb/Company reports")
    columns: list[str] | None  # publisher's column order; None: derive from the rows
    rows: list[dict]
    kinds: dict[str, str] | None = None  # declared kind per column, where the format has types
    text_typed: bool = False  # values are text from a text format: infer types only where lossless
    expected_rows: int | None = None  # the tool's own count (mdb-count, layer feature count)
    geoms: list[bytes | None] | None = None  # WKB per row
    crs: str | None = None
    geometry_type: str | None = None
    ids: list | None = None  # the publisher's key per row (service tables)
    relationships: list[dict] = dataclasses.field(default_factory=list)
    notes: dict = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class Skipped:
    member: str
    reason: str


class ExtractError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------------------
# service tables (the evidence layer's ndjson.zst)


def esri_to_geojson(g: dict) -> dict | None:
    """An Esri JSON geometry (point, multipoint, polyline, polygon) as GeoJSON, coordinates unchanged.
    Esri polygons list rings: a clockwise ring is an outer ring, a counter-clockwise ring a hole of the outer ring that
    contains it (a hole with no outer ring is kept as an outer ring)."""
    if g.get("x") is not None and g.get("y") is not None:
        return {"type": "Point", "coordinates": [g["x"], g["y"], *([g["z"]] if g.get("z") is not None else [])]}
    if g.get("points"):
        return {"type": "MultiPoint", "coordinates": g["points"]}
    if g.get("paths"):
        paths = g["paths"]
        return (
            {"type": "LineString", "coordinates": paths[0]}
            if len(paths) == 1
            else {"type": "MultiLineString", "coordinates": paths}
        )
    if g.get("rings"):
        outers: list[list] = []
        holes: list[list] = []
        for ring in g["rings"]:
            ring = ring if ring[0] == ring[-1] else [*ring, ring[0]]
            area = sum((x2 - x1) * (y2 + y1) for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:]))  # > 0: clockwise
            (outers if area > 0 else holes).append(ring)
        if not outers:
            outers, holes = holes, []
        polys = [[o] for o in outers]
        for h in holes:
            pt = shapely.geometry.Point(h[0][0], h[0][1])
            owner = next((p for p in polys if shapely.geometry.Polygon(p[0]).contains(pt)), polys[0])
            owner.append(h)
        return (
            {"type": "Polygon", "coordinates": polys[0]}
            if len(polys) == 1
            else {"type": "MultiPolygon", "coordinates": polys}
        )
    return None


def read_service(blobs: list[bytes]) -> Extracted:
    """Rows of a service table: canonical JSON lines, in object order. A WFS row is {"id", "geometry" (GeoJSON),
    "properties"}; an ArcGIS row is {"attributes", "geometry" (Esri JSON)}."""
    rows: list[dict] = []
    ids: list = []
    geoms: list[bytes | None] = []
    types: set[str] = set()
    for blob in blobs:
        text = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob)).read().decode("utf-8")
        for line in text.splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            esri = "attributes" in rec
            rows.append(rec.get("attributes" if esri else "properties") or {})
            ids.append(rec.get("id"))
            g = rec.get("geometry")
            if g and esri:
                g = esri_to_geojson(g)
            if g:
                geom = shapely.geometry.shape(g)
                types.add(geom.geom_type)
                geoms.append(shapely.to_wkb(geom))
            else:
                geoms.append(None)
    return Extracted(
        name="",
        columns=None,
        rows=rows,
        ids=ids,
        geoms=geoms if any(g is not None for g in geoms) else None,
        geometry_type="/".join(sorted(types)) or None,
    )


# --------------------------------------------------------------------------------------------------
# dispatch


def extract_original(data: bytes, name: str, ext: str) -> tuple[list[Extracted], list[Skipped]]:
    """Tables of one original file. `name` is the publisher's file name, `ext` its extension."""
    with tempfile.TemporaryDirectory(prefix="ama-stage-") as tmp:
        root = pathlib.Path(tmp)
        if ext.lower() == "zip":
            members = _unzip(data, root)
        else:
            f = root / "original" / _clean_member(name or f"original.{ext}")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            members = [f]
        base = root / "original" if ext.lower() != "zip" else root / "unzipped"
        tables: list[Extracted] = []
        skipped: list[Skipped] = []
        _walk(base, members, tables, skipped, depth=0)
        return tables, skipped


def _clean_member(name: str) -> str:
    p = pathlib.PurePosixPath(name.replace("\\", "/"))
    parts = [x for x in p.parts if x not in ("", ".", "..", "/")]
    if not parts:
        raise ExtractError(f"unusable member name {name!r}")
    return "/".join(parts)


def _unzip(data: bytes, root: pathlib.Path) -> list[pathlib.Path]:
    out = root / "unzipped"
    out.mkdir()
    files: list[pathlib.Path] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            if info.is_dir():
                continue
            target = out / _clean_member(info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            files.append(target)
    return files


SIDECARS = {
    ".dbf",
    ".shx",
    ".prj",
    ".cpg",
    ".sbn",
    ".sbx",
    ".qix",
    ".idx",
    ".dat",
    ".map",
    ".id",
    ".ind",
    ".mid",
    ".atx",
    ".fix",
}


def _walk(
    base: pathlib.Path, files: list[pathlib.Path], tables: list[Extracted], skipped: list[Skipped], depth: int
) -> None:
    gdb_roots = sorted(
        {
            base / pathlib.Path(*f.relative_to(base).parts[: i + 1])
            for f in files
            for i, part in enumerate(f.relative_to(base).parts[:-1])
            if part.lower().endswith(".gdb")
        }
    )
    handled_dirs = set(gdb_roots)
    for g in gdb_roots:
        rel = g.relative_to(base).as_posix()
        tables.extend(_ogr(g, rel))
    for f in sorted(files):
        if any(d in f.parents for d in handled_dirs):
            continue
        rel = f.relative_to(base).as_posix()
        ext = f.suffix.lower()
        try:
            if ext == ".zip":
                if depth >= 3:
                    skipped.append(Skipped(rel, "zip nested deeper than 3 levels"))
                    continue
                inner_root = f.with_name(f.name + ".d")
                inner_root.mkdir()
                with zipfile.ZipFile(f) as zf:
                    inner_files = []
                    for info in sorted(zf.infolist(), key=lambda i: i.filename):
                        if info.is_dir():
                            continue
                        t = inner_root / _clean_member(info.filename)
                        t.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info) as s, open(t, "wb") as d:
                            shutil.copyfileobj(s, d)
                        inner_files.append(t)
                sub_t: list[Extracted] = []
                sub_s: list[Skipped] = []
                _walk(inner_root, inner_files, sub_t, sub_s, depth + 1)
                for t in sub_t:
                    t.name = f"{rel}/{t.name}"
                for s in sub_s:
                    s.member = f"{rel}/{s.member}"
                tables.extend(sub_t)
                skipped.extend(sub_s)
            elif ext in (".csv", ".tsv"):
                tables.append(_csv(f, rel))
            elif ext in (".xlsx", ".xlsm"):
                tables.extend(_xlsx(f, rel))
            elif ext in (".mdb", ".accdb"):
                tables.extend(_access(f, rel))
            elif ext in (".shp", ".gpkg", ".tab", ".mif", ".fgb", ".geojson"):
                tables.extend(_ogr(f, rel))
            elif ext == ".dbf" and not f.with_suffix(".shp").exists() and not f.with_suffix(".SHP").exists():
                tables.extend(_ogr(f, rel))
            elif ext in SIDECARS:
                continue  # belongs to a dataset read through its main file
            else:
                skipped.append(Skipped(rel, f"no extractor for {ext or 'files without an extension'}"))
        except ExtractError as e:
            skipped.append(Skipped(rel, f"extractor failed: {e}"))


# --------------------------------------------------------------------------------------------------
# csv


def _decode(raw: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"  # latin-1 cannot fail and keeps every byte


def unique_headers(raw: list) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for i, h in enumerate(raw, 1):
        h = ("" if h is None else str(h)).strip() or f"column_{i}"
        base, n = h, 2
        while h in seen:
            h, n = f"{base}_{n}", n + 1
        seen.add(h)
        out.append(h)
    return out


def _csv(path: pathlib.Path, name: str) -> Extracted:
    text, enc = _decode(path.read_bytes())
    sample = text[:65536]
    delim = ","
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        if path.suffix.lower() == ".tsv":
            delim = "\t"
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    try:
        header = next(reader)
    except StopIteration:
        return Extracted(name=name, columns=[], rows=[], text_typed=True, expected_rows=0, notes={"encoding": enc})
    columns = unique_headers(header)
    rows: list[dict] = []
    blank = 0
    for rec in reader:
        if not rec or all(c == "" for c in rec):
            blank += 1
            continue
        while len(columns) < len(rec):  # a longer row is never cut off
            columns.append(f"column_{len(columns) + 1}")
        rows.append({c: (v if v != "" else None) for c, v in zip(columns, rec)})
    notes = {"encoding": enc, "delimiter": delim}
    if blank:
        notes["blank_rows_skipped"] = blank
    return Extracted(name=name, columns=columns, rows=rows, text_typed=True, expected_rows=len(rows), notes=notes)


# --------------------------------------------------------------------------------------------------
# xlsx


def _xlsx(path: pathlib.Path, name: str) -> list[Extracted]:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:  # openpyxl raises many types for a bad file
        raise ExtractError(f"cannot open workbook: {type(e).__name__}") from e
    out: list[Extracted] = []
    try:
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            header = next(it, None)
            if header is None:
                out.append(Extracted(name=f"{name}/{ws.title}", columns=[], rows=[], expected_rows=0))
                continue
            width = max((i + 1 for i, h in enumerate(header) if h is not None), default=0)
            columns = unique_headers(list(header[:width]))
            rows: list[dict] = []
            blank = 0
            for rec in it:
                if rec is None or all(c is None or c == "" for c in rec):
                    blank += 1
                    continue
                while len(columns) < len(rec) and any(c is not None for c in rec[len(columns) :]):
                    columns.append(f"column_{len(columns) + 1}")
                rows.append({c: _xl_value(v) for c, v in zip(columns, rec)})
            notes = {"blank_rows_skipped": blank} if blank else {}
            out.append(
                Extracted(name=f"{name}/{ws.title}", columns=columns, rows=rows, expected_rows=len(rows), notes=notes)
            )
    finally:
        wb.close()
    return out


def _xl_value(v):
    if isinstance(v, dt.time):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return str(v)
    return v


# --------------------------------------------------------------------------------------------------
# access (mdbtools, run as separate programs: https://github.com/mdbtools/mdbtools)


def _mdb(args: list[str], *, text: bool = True):
    env = dict(os.environ, MDB_ICONV="UTF-8")
    try:
        p = subprocess.run(args, capture_output=True, timeout=MDB_TIMEOUT, env=env)
    except FileNotFoundError as e:
        raise ExtractError(f"{args[0]} is not installed (mdbtools)") from e
    except subprocess.TimeoutExpired as e:
        raise ExtractError(f"{args[0]} timed out") from e
    if p.returncode != 0:
        raise ExtractError(f"{args[0]} exited {p.returncode}: {p.stderr.decode('utf-8', 'replace')[:200]}")
    return p.stdout.decode("utf-8") if text else p.stdout


def mdb_table_names(path: pathlib.Path) -> list[str]:
    """User tables, one name per line (names contain spaces); system tables are skipped."""
    out = _mdb(["mdb-tables", "-1", "-t", "table", str(path)])
    return [n for n in out.split("\n") if n.strip() and not n.startswith("MSys")]


_KIND_WORDS = (
    ("bool", "bool"),
    ("yes/no", "bool"),
    ("bit", "bool"),
    ("datetime", "date"),
    ("date", "date"),
    ("time", "date"),
    ("long integer", "int"),
    ("integer", "int"),
    ("byte", "int"),
    ("autonumber", "int"),
    ("int", "int"),
    ("double", "float"),
    ("single", "float"),
    ("float", "float"),
    ("currency", "float"),
    ("numeric", "float"),
    ("decimal", "float"),
    ("real", "float"),
    ("money", "float"),
)


def access_kind(type_name: str) -> str:
    t = type_name.lower()
    if re.search(r"(?:numeric|decimal)\s*\(\s*\d+\s*,\s*0\s*\)", t):
        return "int"  # a numeric with scale 0 holds whole numbers (SITE_NO Numeric (6, 0))
    for word, kind in _KIND_WORDS:
        if word in t:
            return kind
    return "string"  # text, memo, hyperlink, guid, OLE (hex)


def parse_schema(text: str) -> tuple[dict[str, list[tuple[str, str]]], list[dict]]:
    """Columns and declared foreign keys from `mdb-schema --relations <file> access` output.

    Identifiers are quoted in `[...]` or `"..."`; table and column names may contain spaces."""
    ident = r'(?:\[([^\]]+)\]|"([^"]+)"|`([^`]+)`)'
    tables: dict[str, list[tuple[str, str]]] = {}
    for m in re.finditer(r"CREATE TABLE\s+" + ident + r"\s*\((.*?)\n\s*\)\s*;", text, re.S | re.I):
        name = next(g for g in m.groups()[:3] if g)
        cols: list[tuple[str, str]] = []
        for line in m.group(4).split("\n"):
            lm = re.match(r"\s*" + ident + r"\s+([^\n]*?)\s*(?:NOT NULL|DEFAULT.*)?,?\s*$", line, re.I)
            if lm:
                cols.append((next(g for g in lm.groups()[:3] if g), lm.group(4).strip()))
        tables[name] = cols
    rels: list[dict] = []
    fk = re.compile(
        r"ALTER TABLE\s+"
        + ident
        + r"\s+ADD CONSTRAINT\s+"
        + ident
        + r"\s+FOREIGN KEY\s*\(([^)]*)\)\s*REFERENCES\s+"
        + ident
        + r"\s*\(([^)]*)\)",
        re.I | re.S,
    )
    for m in fk.finditer(text):
        g = m.groups()
        child = next(x for x in g[0:3] if x)
        cname = next(x for x in g[3:6] if x)
        parent = next(x for x in g[7:10] if x)
        ccols = [c.strip().strip('[]"`') for c in g[6].split(",")]
        pcols = [c.strip().strip('[]"`') for c in g[10].split(",")]
        rels.append(
            {
                "name": cname,
                "origin": f"{parent}.{'+'.join(pcols)}",
                "destination": f"{child}.{'+'.join(ccols)}",
                "cardinality": "1:n",
                "declared_by": "access",
            }
        )
    return tables, rels


def schema_column_names(text: str) -> dict[str, list[str]]:
    """Every column name of every table in `mdb-schema` output, in order, whatever its type is written like
    (`Numeric (6, 0)` has a comma, which `parse_schema`'s type pattern does not read)."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r"CREATE TABLE\s+\[([^\]]+)\]\s*\((.*?)\n\s*\)\s*;", text, re.S | re.I):
        out[m.group(1)] = [c for c in re.findall(r"^\s*\[([^\]]+)\]", m.group(2), re.M)]
    return out


def parse_mdb_csv(text: str, declared: list[str] | None = None) -> tuple[list[str], list[dict]]:
    """Parse `mdb-export` output; a field equal to the NULL sentinel is None (an empty string stays "").

    `mdb-export` does not quote its header line, so a column name that contains a comma ("Map Name (100,000)") is split
    in two and every later value would land one column to the left. When the header is exactly the declared column
    names joined by commas (from `mdb-schema`), the declared names are the header."""
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration:
        return [], []
    if declared and len(header) > len(declared) and ",".join(header) == ",".join(declared):
        header = list(declared)
    cols = unique_headers(header)
    rows = []
    for rec in reader:
        if not rec:
            continue
        rows.append({c: (None if v == NULL_SENTINEL else v) for c, v in zip(cols, rec)})
    return cols, rows


def _access(path: pathlib.Path, name: str) -> list[Extracted]:
    names = mdb_table_names(path)
    try:
        schema_text = _mdb(
            ["mdb-schema", "--no-indexes", "--no-comments", "--no-drop-table", "--relations", str(path), "access"]
        )
        schema, rels = parse_schema(schema_text)
        names_by_table = schema_column_names(schema_text)
    except ExtractError:
        schema, rels, names_by_table = {}, [], {}
    out: list[Extracted] = []
    for tname in names:
        count = int(_mdb(["mdb-count", str(path), tname]).strip())
        raw = _mdb(
            [
                "mdb-export",
                "-D",
                "%Y-%m-%d %H:%M:%S",
                "-T",
                "%Y-%m-%d %H:%M:%S",
                "-0",
                NULL_SENTINEL,
                "-b",
                "hex",
                str(path),
                tname,
            ]
        )
        decl = schema.get(tname)
        cols, rows = parse_mdb_csv(raw, names_by_table.get(tname))
        kinds = {c: access_kind(t) for c, t in decl} if decl else None
        if kinds is not None:
            kinds = {c: kinds[c] for c in cols if c in kinds} or None
        out.append(
            Extracted(
                name=f"{name}/{tname}",
                columns=cols,
                rows=rows,
                kinds=kinds,
                text_typed=True,
                expected_rows=count,
                relationships=[
                    r for r in rels if r["destination"].split(".")[0] == tname or r["origin"].split(".")[0] == tname
                ],
            )
        )
    return out


# --------------------------------------------------------------------------------------------------
# ogr (file geodatabase, GeoPackage, shapefile, MapInfo, ...) through pyogrio, whose wheel carries GDAL


def _arrow_kind(t: pa.DataType) -> str:
    if pa.types.is_boolean(t):
        return "bool"
    if pa.types.is_integer(t):
        return "int"
    if pa.types.is_floating(t) or pa.types.is_decimal(t):
        return "float"
    if pa.types.is_date(t) or pa.types.is_timestamp(t):
        return "date"
    return "string"


def _ogr(path: pathlib.Path, name: str) -> list[Extracted]:
    import pyogrio
    from pyogrio.raw import read_arrow

    try:
        layers = pyogrio.list_layers(str(path))
    except Exception as e:
        raise ExtractError(f"cannot open dataset: {type(e).__name__}") from e
    multi = len(layers) > 1 or path.suffix.lower() in (".gdb", ".gpkg")
    out: list[Extracted] = []
    for lname, _gtype in layers:
        info = pyogrio.read_info(str(path), layer=lname, force_feature_count=True)
        meta, table = read_arrow(str(path), layer=lname)
        geom_col = meta.get("geometry_name") or "wkb_geometry"
        cols = [c for c in table.column_names if c != geom_col]
        kinds = {c: _arrow_kind(table.schema.field(c).type) for c in cols}
        pyrows = table.select(cols).to_pylist() if cols else [{} for _ in range(table.num_rows)]
        for r in pyrows:  # binary values become hex text; nothing is dropped
            for k, v in r.items():
                if isinstance(v, (bytes, bytearray)):
                    r[k] = bytes(v).hex()
        geoms = None
        gtype = info.get("geometry_type")
        if geom_col in table.column_names and gtype:
            geoms = [bytes(g) if g is not None else None for g in table.column(geom_col).to_pylist()]
        out.append(
            Extracted(
                name=f"{name}/{lname}" if multi else name,
                columns=cols,
                rows=pyrows,
                kinds=kinds or None,
                expected_rows=int(info.get("features", table.num_rows)),
                geoms=geoms,
                crs=_ogr_crs(meta.get("crs") or info.get("crs")),
                geometry_type=gtype if geoms else None,
            )
        )
    return out


def _ogr_crs(crs) -> str | None:
    if not crs:
        return None
    import pyproj

    try:
        c = pyproj.CRS.from_user_input(crs)
        auth = c.to_authority()
        return f"{auth[0]}:{auth[1]}" if auth else c.to_wkt()
    except Exception:
        return str(crs)
