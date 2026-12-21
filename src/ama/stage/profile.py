"""Column profiles of a staged table (SPEC-INGEST section 5).

Per column: type, fill, distinct count, min and max for numbers and dates, the length distribution of
text, the top value shapes with counts (digits to 9, letters to A, punctuation kept) and, only when the
column is a code (at most 200 distinct values, repeated, short, not a name), its top values with counts.
Free text and names are never dumped.
"""

from __future__ import annotations

import collections
import datetime as dt
import re

import pyarrow as pa
import pyarrow.compute as pc

MAX_TOP_VALUES = 200
TOP_SHAPES = 10
SHAPE_WIDTH = 40
MAX_VALUE_LENGTH = 60
NAMEY = re.compile(
    r"name|owner|operator|author|person|contact|company|lessee|holder|surname|email|phone|address|note|comment|remark|descr|text",
    re.I,
)
INTERNAL = ("_row", "_ord", "_geometry", "_crs", "_lon", "_lat")


def shape(value: str) -> str:
    """`99 LONG, 9 WIDE` -> `99 AAAA, 9 AAAA`; long shapes are cut at SHAPE_WIDTH."""
    out = []
    for ch in value:
        out.append("9" if ch.isdigit() else "A" if ch.isalpha() else ch)
    s = "".join(out)
    return s if len(s) <= SHAPE_WIDTH else s[:SHAPE_WIDTH] + "…"


def _length_buckets(lengths: list[int]) -> dict[str, int]:
    """Counts by power-of-two length bucket: "0", "1", "2-3", "4-7", ..."""
    c: collections.Counter[str] = collections.Counter()
    for n in lengths:
        if n == 0:
            c["0"] += 1
        else:
            lo = 1 << (n.bit_length() - 1)
            c[str(lo) if lo == 1 else f"{lo}-{2 * lo - 1}"] += 1
    return dict(sorted(c.items(), key=lambda kv: int(kv[0].split("-")[0])))


def _iso(v):
    return v.isoformat() if isinstance(v, (dt.datetime, dt.date)) else v


def _num(v):
    return None if v is None else (float(v) if isinstance(v, float) else v)


def profile_column(name: str, col: pa.ChunkedArray) -> dict:
    t = col.type
    n = len(col)
    fill = n - col.null_count
    out: dict = {"name": name, "type": str(t), "rows": n, "fill": fill}
    if fill == 0:
        out["distinct"] = 0
        return out
    uniq = pc.value_counts(col.combine_chunks() if col.num_chunks != 1 else col.chunk(0))
    values = uniq.field("values").to_pylist()
    counts = uniq.field("counts").to_pylist()
    out["distinct"] = sum(1 for v in values if v is not None)
    is_text = pa.types.is_string(t) or pa.types.is_large_string(t)
    if pa.types.is_integer(t) or pa.types.is_floating(t) or pa.types.is_timestamp(t) or pa.types.is_date(t):
        mm = pc.min_max(col).as_py()
        out["min"], out["max"] = _iso(_num(mm["min"])), _iso(_num(mm["max"]))
    if is_text:
        lengths = pc.utf8_length(col.combine_chunks() if col.num_chunks != 1 else col.chunk(0))
        ls = [x for x in lengths.to_pylist() if x is not None]
        out["empty"] = sum(c for v, c in zip(values, counts) if v is not None and not v.strip())
        out["length"] = {
            "min": min(ls),
            "max": max(ls),
            "mean": round(sum(ls) / len(ls), 2),
            "buckets": _length_buckets(ls),
        }
    # shapes: of the text of each distinct value, weighted by how often it occurs
    shapes: collections.Counter[str] = collections.Counter()
    for v, c in zip(values, counts):
        if v is not None:
            shapes[shape(v if is_text else str(_iso(v)))] += c
    top = sorted(shapes.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_SHAPES]
    out["shapes"] = [{"shape": s, "count": c} for s, c in top]
    out["shape_count"] = len(shapes)
    code_like = (
        out["distinct"] <= MAX_TOP_VALUES
        and fill >= 2 * out["distinct"]
        and not NAMEY.search(name)
        and (not is_text or all(len(v) <= MAX_VALUE_LENGTH for v in values if v is not None))
    )
    if code_like and not pa.types.is_floating(t):
        pairs = sorted(((v, c) for v, c in zip(values, counts) if v is not None), key=lambda vc: (-vc[1], str(vc[0])))
        out["top_values"] = [{"value": _iso(v), "count": c} for v, c in pairs]
    return out


def profile_table(table: pa.Table, geometry: dict | None = None) -> dict:
    """Profile of every publisher column (and its `__raw` sibling); internal columns are summarised, not profiled."""
    cols = [profile_column(n, table.column(n)) for n in table.column_names if n not in INTERNAL]
    out: dict = {"rows": table.num_rows, "columns": cols}
    if geometry:
        out["geometry"] = geometry
    return out


def summary(profile: dict) -> list[dict]:
    """The compact form kept in git (the stage manifest): counts, and the range of integer columns; no values."""
    out = []
    for c in profile["columns"]:
        e = {"name": c["name"], "type": c["type"], "fill": c["fill"], "distinct": c["distinct"]}
        if c["type"] == "int64" and "min" in c:
            e["min"], e["max"] = c["min"], c["max"]  # the range of an integer column is not a value of free text
        out.append(e)
    return out
