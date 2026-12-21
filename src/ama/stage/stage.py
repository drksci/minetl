"""Stage: every table to Parquet without loss (SPEC-INGEST section 5).

Columns keep the publisher's names and order. A value that does not fit its column's type is never
dropped: the column holds null and a sibling `<name>__raw` holds the value as text. Added columns:
`_row` (stable row key), `_ord` (the publisher's row order within the original file, int64; null for service
tables, whose paging order is not the publisher's), and for tables with geometry `_geometry` (WKB), `_crs`, and for points `_lon`,
`_lat` (WGS84).
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re

import pyarrow as pa
import pyarrow.compute as pc
import shapely

from .. import transform
from . import MAX_PART_BYTES, STAGE_VERSION, Context, pretty, sha256_hex, table_dir
from . import extract, profile as profile_mod
from .manifest_reader import Unit

RESERVED = ("_row", "_ord", "_geometry", "_crs", "_lon", "_lat")
UTC = dt.timezone.utc
EPOCH = dt.datetime(1970, 1, 1, tzinfo=UTC)
INT_MIN, INT_MAX = -(2**63), 2**63 - 1
ARROW = {
    "string": pa.string(),
    "int": pa.int64(),
    "float": pa.float64(),
    "bool": pa.bool_(),
    "date": pa.timestamp("ms", tz="UTC"),
}
INT_TEXT = re.compile(r"-?(0|[1-9][0-9]{0,17})")
INT_LOOSE = re.compile(r"[+-]?[0-9]+")
FLOAT_CANON = re.compile(r"-?(0|[1-9][0-9]*)\.[0-9]*[1-9]")


# --------------------------------------------------------------------------------------------------
# kinds and fitting


def declared_kind(type_name: str) -> str | None:
    """The kind a publisher's type name says (ArcGIS `esriFieldTypeDouble`, XSD `xsd:int`, Access, ...)."""
    s = (type_name or "").lower()
    if not s:
        return None
    if "geometry" in s or s.startswith("gml:") or "gml" in s and "geom" in s:
        return "geometry"
    if any(
        w in s for w in ("string", "text", "char", "guid", "uuid", "xml", "uri", "memo", "varchar", "blob", "raster")
    ):
        return "string"
    if "bool" in s or s in ("bit",):
        return "bool"
    if "date" in s or "time" in s:
        return "date"
    if any(w in s for w in ("double", "float", "decimal", "number", "real", "single", "numeric", "currency")):
        return "float"
    if any(w in s for w in ("int", "short", "long", "oid", "byte", "serial")):
        return "int"
    return None


def raw_text(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, sort_keys=True, default=str, ensure_ascii=False)


def _to_text(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    return raw_text(v)


def _parse_date(v):
    if isinstance(v, dt.datetime):
        d = v if v.tzinfo else v.replace(tzinfo=UTC)
    elif isinstance(v, dt.date):
        d = dt.datetime(v.year, v.month, v.day, tzinfo=UTC)
    elif isinstance(v, bool):
        return None
    elif isinstance(v, (int, float)):
        if isinstance(v, float) and not math.isfinite(v):
            return None
        try:
            d = EPOCH + dt.timedelta(milliseconds=v)  # ArcGIS dates are epoch milliseconds
        except OverflowError:
            return None
    elif isinstance(v, str):
        try:
            d = dt.datetime.fromisoformat(v.strip())
        except ValueError:
            return None
        d = d if d.tzinfo else d.replace(tzinfo=UTC)
    else:
        return None
    d = d.astimezone(UTC)
    return d if d.microsecond % 1000 == 0 else None  # sub-millisecond precision would be lost


def fit(kind: str, v):
    """(True, value) when `v` fits `kind` exactly, else (False, None)."""
    if kind == "string":
        return True, _to_text(v)
    if kind == "bool":
        if isinstance(v, bool):
            return True, v
        if isinstance(v, int) and v in (0, 1):
            return True, bool(v)
        if isinstance(v, str) and v.strip().lower() in ("true", "false", "1", "0"):
            return True, v.strip().lower() in ("true", "1")
        return False, None
    if kind == "int":
        if isinstance(v, bool):
            return False, None
        if isinstance(v, int):
            return (True, v) if INT_MIN <= v <= INT_MAX else (False, None)
        if isinstance(v, float):
            return (True, int(v)) if v.is_integer() and abs(v) < 2**63 else (False, None)
        if isinstance(v, str) and INT_LOOSE.fullmatch(v.strip()):
            n = int(v.strip())
            return (True, n) if INT_MIN <= n <= INT_MAX else (False, None)
        return False, None
    if kind == "float":
        if isinstance(v, bool):
            return False, None
        if isinstance(v, int):
            return (True, float(v)) if abs(v) <= 2**53 else (False, None)
        if isinstance(v, float):
            return True, v
        if isinstance(v, str):
            try:
                f = float(v.strip())
            except ValueError:
                return False, None
            return (True, f) if math.isfinite(f) else (False, None)
        return False, None
    if kind == "date":
        d = _parse_date(v)
        return (True, d) if d is not None else (False, None)
    raise ValueError(f"unknown kind {kind!r}")


def infer_kind(values: list, text_typed: bool) -> str:
    """The kind of a column with no declared type. From text, only where the text round-trips exactly."""
    nonnull = [v for v in values if v is not None]
    if not nonnull:
        return "string"
    if text_typed:
        if all(isinstance(v, str) and INT_TEXT.fullmatch(v) and v != "-0" for v in nonnull):
            return "int"
        if all(
            isinstance(v, str) and (INT_TEXT.fullmatch(v) or FLOAT_CANON.fullmatch(v)) and v != "-0" for v in nonnull
        ):
            return "float" if all(_float_roundtrips(v) for v in nonnull) else "string"
        return "string"
    cats: dict[str, int] = {}
    for v in nonnull:
        k = (
            "bool"
            if isinstance(v, bool)
            else "int"
            if isinstance(v, int)
            else "float"
            if isinstance(v, float)
            else "date"
            if isinstance(v, (dt.datetime, dt.date))
            else "string"
        )
        cats[k] = cats.get(k, 0) + 1
    if len(cats) == 1:
        return next(iter(cats))
    numeric = cats.get("int", 0) + cats.get("float", 0)
    groups = {
        "numeric": numeric,
        "string": cats.get("string", 0),
        "bool": cats.get("bool", 0),
        "date": cats.get("date", 0),
    }
    best = max(groups.values())
    winners = sorted(k for k, n in groups.items() if n == best)
    pick = "string" if "string" in winners else winners[0]
    if pick == "numeric":
        return "float" if cats.get("float") else "int"
    return pick


def _float_roundtrips(v: str) -> bool:
    try:
        f = float(v)
    except ValueError:
        return False
    return math.isfinite(f) and (
        repr(f) == v or (INT_TEXT.fullmatch(v) is not None and f == int(v) and abs(int(v)) <= 2**53)
    )


# --------------------------------------------------------------------------------------------------
# building the table


def column_plan(ex: extract.Extracted, unit: Unit | None) -> tuple[list[str], dict[str, str | None]]:
    """(publisher's columns in order, declared kind per column or None)."""
    declared: dict[str, str | None] = {}
    order: list[str] = []
    if unit is not None and unit.fields:
        for name, tname in unit.fields:
            k = declared_kind(tname)
            if k == "geometry":
                continue
            declared[name] = k
            order.append(name)
    if ex.columns is not None:
        for c in ex.columns:
            if c not in declared:
                order.append(c)
        if ex.kinds:
            for c, k in ex.kinds.items():
                declared.setdefault(c, k)
        order = list(dict.fromkeys(order))
    else:
        extra = sorted({k for r in ex.rows for k in r} - set(order))
        order += extra
    return order, declared


def _unique_name(name: str, taken: set[str]) -> str:
    while name in taken:
        name += "_"
    return name


def build(ex: extract.Extracted, unit: Unit | None) -> tuple[pa.Table, dict]:
    """The staged Arrow table (sorted by `_row`) and facts about it."""
    columns, declared = column_plan(ex, unit)
    n = len(ex.rows)
    out_cols: list[tuple[str, pa.Array, str]] = []
    raw_cols: list[tuple[str, pa.Array]] = []
    taken = set(columns)
    renamed: dict[str, str] = {}
    misfits: dict[str, int] = {}
    kinds: dict[str, str] = {}
    pub_names: dict[str, str] = {}
    for c in columns:
        out_name = c
        if c in RESERVED:
            out_name = _unique_name(c + "__src", taken)
            taken.add(out_name)
            renamed[c] = out_name
        pub_names[c] = out_name
    for c in columns:
        values = [r.get(c) for r in ex.rows]
        kind = declared.get(c) or infer_kind(values, ex.text_typed)
        kinds[c] = kind
        typed: list = []
        raws: list = []
        bad = 0
        for v in values:
            if v is None:
                typed.append(None)
                raws.append(None)
                continue
            ok, fv = fit(kind, v)
            if ok:
                typed.append(fv)
                raws.append(None)
            else:
                typed.append(None)
                raws.append(raw_text(v))
                bad += 1
        out_cols.append((pub_names[c], pa.array(typed, type=ARROW[kind]), kind))
        if bad:
            misfits[pub_names[c]] = bad
            raw_cols.append((_unique_name(pub_names[c] + "__raw", taken), pa.array(raws, type=pa.string())))
            taken.add(raw_cols[-1][0])
    # the row key
    row_keys, how = row_keys_for(ex, unit, columns, n)
    arrays = {name: arr for name, arr, _ in out_cols}
    ords = list(range(n)) if unit is None else [None] * n  # tables extracted from files keep the file's row order
    names = [name for name, _, _ in out_cols] + [n_ for n_, _ in raw_cols] + ["_row", "_ord"]
    data = (
        list(arrays.values())
        + [a for _, a in raw_cols]
        + [pa.array(row_keys, type=pa.string()), pa.array(ords, type=pa.int64())]
    )
    geo_meta: dict | None = None
    geometry_facts: dict | None = None
    if ex.geoms is not None:
        crs_text = ex.crs or (unit.crs if unit else None)
        names += ["_geometry", "_crs"]
        data += [pa.array(ex.geoms, type=pa.binary()), pa.array([crs_text] * n, type=pa.string())]
        lon, lat, facts = geometry_columns(ex.geoms, crs_text)
        names += ["_lon", "_lat"]
        data += [pa.array(lon, type=pa.float64()), pa.array(lat, type=pa.float64())]
        geo_meta = geoparquet_meta(ex.geoms, crs_text, facts)
        geometry_facts = {
            "crs": crs_text,
            "rows_with_geometry": facts["rows_with_geometry"],
            "types": facts["types"],
            "points_with_lonlat": facts["points_with_lonlat"],
        }
    table = pa.Table.from_arrays(data, names=names)
    table = table.take(pc.sort_indices(table.column("_row")))
    if geo_meta:
        table = table.replace_schema_metadata({"geo": json.dumps(geo_meta, sort_keys=True)})
    facts = {
        "row_key": how,
        "misfits": dict(sorted(misfits.items())),
        "renamed": renamed,
        "kinds": {pub_names[c]: k for c, k in kinds.items()},
        "geometry": geometry_facts,
    }
    return table, facts


def row_keys_for(ex: extract.Extracted, unit: Unit | None, columns: list[str], n: int) -> tuple[list[str], str]:
    """`_row`: the publisher's key if unique and non-null for every row, else a declared composite, else a hash."""
    if ex.ids is not None and n and all(i is not None for i in ex.ids):
        keys = [str(i) for i in ex.ids]
        if len(set(keys)) == n:
            return keys, "publisher_id"
    if unit is not None and unit.key_columns and n and all(c in columns for c in unit.key_columns):
        parts = [[r.get(c) for c in unit.key_columns] for r in ex.rows]
        if all(all(p is not None for p in ps) for ps in parts):
            keys = ["|".join(raw_text(p) for p in ps) for ps in parts]
            if len(set(keys)) == n:
                return keys, "declared:" + "+".join(unit.key_columns)
    seen: dict[str, int] = {}
    keys = []
    for i, r in enumerate(ex.rows):
        g = ex.geoms[i] if ex.geoms is not None else None
        blob = json.dumps(
            {"p": {c: r.get(c) for c in sorted(columns)}, "g": g.hex() if g else None},
            sort_keys=True,
            default=str,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        h = sha256_hex(blob)[:32]
        seen[h] = seen.get(h, 0) + 1
        keys.append(h if seen[h] == 1 else f"{h}-{seen[h]}")
    return keys, "hash"


def geometry_columns(geoms: list[bytes | None], crs_text: str | None) -> tuple[list, list, dict]:
    arr = shapely.from_wkb(geoms)
    ids = shapely.get_type_id(arr)
    present = [g is not None for g in geoms]
    types = sorted({_type_name(a) for a in arr if a is not None})
    lon: list = [None] * len(geoms)
    lat: list = [None] * len(geoms)
    pts = 0
    if crs_text:
        idx = [i for i, a in enumerate(arr) if a is not None and ids[i] == 0 and not shapely.is_empty(a)]
        if idx:
            xs = shapely.get_x(arr[idx])
            ys = shapely.get_y(arr[idx])
            xs, ys = to_wgs84(xs, ys, crs_text)
            for j, i in enumerate(idx):
                x, y = float(xs[j]), float(ys[j])
                if math.isfinite(x) and math.isfinite(y):
                    lon[i], lat[i] = x, y
                    pts += 1
    return lon, lat, {"rows_with_geometry": sum(present), "types": types, "points_with_lonlat": pts}


def _type_name(g) -> str:
    return g.geom_type + (" Z" if shapely.has_z(g) else "")


def to_wgs84(xs, ys, crs_text: str):
    import pyproj

    try:
        src = pyproj.CRS.from_user_input(crs_text)
    except Exception:
        nan = [float("nan")] * len(xs)
        return nan, nan
    if src.to_epsg() == 4326:
        return xs, ys
    tr = pyproj.Transformer.from_crs(src, "EPSG:4326", always_xy=True)
    return tr.transform(xs, ys)


def geoparquet_meta(geoms: list[bytes | None], crs_text: str | None, facts: dict) -> dict:
    import pyproj

    crs = None
    if crs_text:
        try:
            crs = pyproj.CRS.from_user_input(crs_text).to_json_dict()
        except Exception:
            crs = None
    col: dict = {"encoding": "WKB", "geometry_types": facts["types"], "crs": crs}
    arr = shapely.from_wkb([g for g in geoms if g is not None])
    if len(arr):
        b = shapely.total_bounds(arr)
        if all(math.isfinite(x) for x in b):
            col["bbox"] = [float(x) for x in b]
    return {"version": "1.1.0", "primary_column": "_geometry", "columns": {"_geometry": col}}


# --------------------------------------------------------------------------------------------------
# writing


def write_parts(ctx: Context, product: str, tdir: str, table: pa.Table) -> list[dict]:
    """Sorted rows to `stage/<product>/<tdir>/part-NNNN.parquet`, each under MAX_PART_BYTES, identical bytes
    on a re-run (an unchanged file is not rewritten). Stale parts of the table are removed."""
    n = table.num_rows
    pieces = 1
    while True:
        bounds = [round(i * n / pieces) for i in range(pieces + 1)]
        blobs = [transform.to_parquet(table.slice(bounds[i], bounds[i + 1] - bounds[i])) for i in range(pieces)]
        if all(len(b) <= MAX_PART_BYTES for b in blobs) or pieces >= max(n, 1):
            break
        pieces = max(pieces * 2, math.ceil(max(len(b) for b in blobs) / MAX_PART_BYTES * pieces))
    files = []
    for i, blob in enumerate(blobs):
        name = f"part-{i:04d}.parquet"
        uri = f"ama://stage/{product}/{tdir}/{name}"
        digest = sha256_hex(blob)
        if not (ctx.store.exists(uri) and ctx.store.etag(uri) == "sha256:" + digest):
            ctx.store.write(uri, blob)
        files.append({"name": name, "sha256": digest, "bytes": len(blob), "rows": bounds[i + 1] - bounds[i]})
    keep = {f["name"] for f in files}
    for key in list_keys(ctx, f"ama://stage/{product}/{tdir}"):
        if "/" not in key and key.startswith("part-") and key not in keep:
            ctx.store.delete(f"ama://stage/{product}/{tdir}/{key}")
    return files


def list_keys(ctx: Context, prefix_dir: str) -> list[str]:
    """Keys (relative to the directory) of every object under a directory uri, without reading them."""
    fs, base = ctx.store.resolve(prefix_dir)
    if not fs.exists(base):
        return []
    base = fs._strip_protocol(base).rstrip("/")
    return sorted(fs._strip_protocol(p)[len(base) :].lstrip("/") for p in fs.find(base))


# --------------------------------------------------------------------------------------------------
# one unit of evidence


def stage_unit(ctx: Context, unit: Unit) -> dict:
    """Read the evidence of a unit, stage and profile every table it holds, write the unit's result.

    Returns (and stores at `stage/<product>/_units/<key>.json`) the facts the aggregation needs."""
    blobs = [ctx.store.read(u) for u in unit.uris()]
    skipped: list[extract.Skipped] = []
    if unit.kind == "service":
        ex = extract.read_service(blobs)
        ex.name = unit.table or ""
        ex.expected_rows = unit.rows if unit.rows is not None else None
        ex.crs = unit.crs
        extracted = [ex]
        hash_verified = all(h in (sha256_hex(b), _decompressed_hash(b)) for b, h in zip(blobs, unit.objects))
    else:
        if sha256_hex(blobs[0]) != unit.objects[0]:
            raise ValueError(f"evidence object {unit.uris()[0]} does not match its hash")
        hash_verified = True
        extracted, skipped = extract.extract_original(
            blobs[0], unit.original_name or f"original.{unit.ext}", unit.ext or ""
        )
    tables = []
    for ex in extracted:
        tid = unit.table if unit.kind == "service" else unit.table_prefix + ex.name
        tdir = table_dir(tid)
        table, facts = build(ex, unit if unit.kind == "service" else None)
        prof = profile_mod.profile_table(table, facts["geometry"])
        prof["table"] = tid
        prof_bytes = pretty(prof).encode()
        ctx.store.write(f"ama://profile/{unit.product}/{tdir}.json", prof_bytes)
        files = write_parts(ctx, unit.product, tdir, table)
        # discovered: the publisher's own count where there is one; a tool's count for extracted tables
        discovered = (
            unit.publisher_rows if unit.kind == "service" and unit.publisher_rows is not None else ex.expected_rows
        )
        tables.append(
            {
                "table": tid,
                "dir": tdir,
                "unit": unit.key,
                "kind": unit.kind,
                "rows_read": len(ex.rows),
                "rows_staged": table.num_rows,
                "discovered": discovered,
                "fetched": unit.rows if unit.kind == "service" and unit.rows is not None else ex.expected_rows,
                "reason": unit.reason,
                "columns": profile_mod.summary(prof),
                "row_key": facts["row_key"],
                "misfits": facts["misfits"],
                "renamed": facts["renamed"],
                "geometry": facts["geometry"],
                "files": files,
                "profile_sha256": sha256_hex(prof_bytes),
                "notes": ex.notes,
                "relationships": ex.relationships,
            }
        )
    result = {
        "unit": unit.key,
        "product": unit.product,
        "stage_version": STAGE_VERSION,
        "objects": list(unit.objects),
        "hash_verified": hash_verified,
        "tables": tables,
        "skipped": [{"member": s.member, "reason": s.reason} for s in skipped],
    }
    ctx.store.write(f"ama://stage/{unit.product}/_units/{unit.key}.json", pretty(result).encode())
    return result


def _decompressed_hash(blob: bytes) -> str | None:
    import io
    import zstandard

    try:
        return sha256_hex(zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob)).read())
    except zstandard.ZstdError:
        return None
