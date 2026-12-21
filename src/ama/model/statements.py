"""Statements, relations and entity tables (SPEC-MODEL 2 and 3): Arrow schemas, value constructors, ids, writing.

A statement has exactly one value family filled, as `value_type` says. The constructors return the family's columns
as a dict; `make` adds the common columns and returns a full row dict of `STATEMENT`.
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json

import numpy
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pyproj
import shapely
import shapely.ops
import pint

from .. import config
from .rules import names as _names

_S, _F, _I = pa.string(), pa.float64(), pa.int32()
_D = pa.dictionary(pa.int32(), pa.string())

RANKS = ("preferred", "normal", "deprecated")
PROVENANCE = ("source", "derived", "inferred")
FAMILIES = {
    "quantity": ["q_value", "q_min", "q_max", "q_unit", "q_qualifier", "q_si", "q_si_min", "q_si_max"],
    "time": ["t_from", "t_to", "t_precision", "t_label"],
    "name": ["n_text", "n_kind", "n_lang", "n_script", "n_folded"],
    "geometry": ["g_wkb", "g_crs", "g_wkb_wgs84", "g_accuracy_m", "g_represents"],
    "place_path": ["p_path"],
    "term": ["term_vocab", "term_code", "term_source_code", "term_match"],
    "text": ["x_text", "x_kind", "x_lang"],
    "flag": ["b_value"],
    "ref": ["r_id"],
}
FAMILY_OF = {
    "quantity": "quantity",
    "count": "quantity",
    "time": "time",
    "name": "name",
    "geometry": "geometry",
    "place_path": "place_path",
    "term": "term",
    "text": "text",
    "flag": "flag",
    "ref": "ref",
}

STATEMENT = pa.schema(
    [
        ("statement_id", _S),
        ("subject_id", _S),
        ("subject_kind", _D),
        ("attribute", _D),
        ("of_term", _S),
        ("emit_key", _S),
        ("rank", _D),
        ("reason", _S),
        ("value_type", _D),
        ("q_value", _F),
        ("q_min", _F),
        ("q_max", _F),
        ("q_unit", _S),
        ("q_qualifier", _D),
        ("q_si", _F),
        ("q_si_min", _F),
        ("q_si_max", _F),
        ("t_from", pa.date32()),
        ("t_to", pa.date32()),
        ("t_precision", _D),
        ("t_label", _S),
        ("n_text", _S),
        ("n_kind", _D),
        ("n_lang", _S),
        ("n_script", _S),
        ("n_folded", _S),
        ("g_wkb", pa.binary()),
        ("g_crs", _S),
        ("g_wkb_wgs84", pa.binary()),
        ("g_accuracy_m", _F),
        ("g_represents", _D),
        ("p_path", pa.list_(_S)),
        ("term_vocab", _S),
        ("term_code", _S),
        ("term_source_code", _S),
        ("term_match", _D),
        ("x_text", _S),
        ("x_kind", _D),
        ("x_lang", _S),
        ("b_value", pa.bool_()),
        ("r_id", _S),
        ("original", _S),
        ("note", _S),
        ("valid_from", pa.date32()),
        ("valid_to", pa.date32()),
        ("provenance", _D),
        ("confidence", pa.float32()),
        ("basis", _I),
        ("record_id", _S),
        ("evidence", _S),
        ("checks_failed", pa.list_(_S)),
    ]
)
STATEMENT_KEY = ["subject_id", "attribute", "of_term", "emit_key", "statement_id"]

RELATION = pa.schema(
    [
        ("relation_id", _S),
        ("relation", _D),
        ("from_id", _S),
        ("to_id", _S),
        ("role", _S),
        ("valid_from", pa.date32()),
        ("valid_to", pa.date32()),
        ("t_precision", _D),
        ("link_rule", _D),
        ("link_distance_m", _F),
        ("provenance", _D),
        ("confidence", pa.float32()),
        ("basis", _I),
        ("evidence", _S),
        ("record_id", _S),
        ("rank", _D),
    ]
)
RELATION_KEY = ["relation", "from_id", "to_id", "role", "relation_id"]

RECORD = pa.schema([("record_id", _S), ("_row", _S), ("subject_id", _S), ("kind", _S), ("stage", _S), ("reason", _S)])

_TYPES = {"string": _S, "float64": _F, "int32": _I, "binary": pa.binary(), "date32": pa.date32(), "bool": pa.bool_()}


def entity_schema(kind: str, registry=None) -> pa.Schema:
    """The core columns of an entity kind (kinds.yaml) as an Arrow schema."""
    from . import registry as _r

    reg = registry or _r.load()
    core = reg.kinds["entity_kinds"][kind]["core"]
    return pa.schema([(c["name"], _TYPES[c["type"]]) for c in core])


# ---------------------------------------------------------------------------------------------------------------
# units (pint with UCUM codes). A code the table does not know has no conversion: q_si stays null.

_UREG = pint.UnitRegistry()
for _d in (
    "Mt = 1e6 * tonne",
    "Mm3 = 1e6 * meter ** 3",
    "kL = 1 * kiloliter",
    "ML = 1 * megaliter",
    "ppm_ = 1e-6 * dimensionless",
):
    _UREG.define(_d)
# UCUM code -> (pint expression)
_UCUM = {
    "kg": "kilogram",
    "g": "gram",
    "t": "tonne",
    "Mt": "Mt",
    "m": "meter",
    "m2": "meter ** 2",
    "m3": "meter ** 3",
    "Mm3": "Mm3",
    "kL": "kiloliter",
    "ML": "megaliter",
    "L": "liter",
    "km": "kilometer",
    "[ft_i]": "foot",
    "[in_i]": "inch",
    "deg": "degree",
    "1": "dimensionless",
    "%": "percent",
}
# the registry's own unit of an attribute (attributes.yaml `unit`): what q_si is in
_DIM_OK = {
    "mass": ["kg", "g", "t", "Mt"],
    "length": ["m", "km", "[ft_i]", "[in_i]"],
    "volume": ["m3", "Mm3", "kL", "ML", "L"],
}


@functools.lru_cache(maxsize=None)
def _convert_factor(unit: str, target: str):
    """The factor taking a value in `unit` to `target` (UCUM codes), or None when the dimensions differ or a code is unknown."""
    if unit == target:
        return 1.0
    a, b = _UCUM.get(unit), _UCUM.get(target)
    if not a or not b:
        return None
    try:
        return float(_UREG.Quantity(1.0, a).to(b).magnitude)
    except pint.errors.DimensionalityError:
        return None


def to_si(value, unit: str | None, target: str | None):
    """`value` in `unit` expressed in `target` (the attribute's registry unit); None when there is no conversion."""
    if value is None or unit is None or target is None:
        return None
    f = _convert_factor(unit, target)
    return None if f is None else value * f


# ---------------------------------------------------------------------------------------------------------------
# value constructors: each returns (value_type, columns)


def quantity(
    value=None,
    unit: str | None = None,
    qualifier: str | None = None,
    unit_si: str | None = None,
    *,
    vmin=None,
    vmax=None,
    count=False,
):
    """A number or range with its stated unit (UCUM). `unit_si` is the registry unit: q_si is computed with pint, null
    when the dimensions differ (m3 of ore against a registry unit of t: no density is assumed)."""
    cols = {
        "q_value": value,
        "q_min": vmin,
        "q_max": vmax,
        "q_unit": unit,
        "q_qualifier": qualifier,
        "q_si": to_si(value, unit, unit_si),
        "q_si_min": to_si(vmin, unit, unit_si),
        "q_si_max": to_si(vmax, unit, unit_si),
    }
    return ("count" if count else "quantity", cols)


def time(t_from=None, t_to=None, precision: str = "day", label: str | None = None):
    return "time", {"t_from": t_from, "t_to": t_to, "t_precision": precision, "t_label": label}


def name(text: str, kind: str = "preferred", lang: str = "en", script: str = "Latn"):
    return "name", {
        "n_text": text,
        "n_kind": kind,
        "n_lang": lang,
        "n_script": script,
        "n_folded": _names.name_fold(text),
    }


def term(vocab: str, code: str | None, source_code: str | None = None, match: str = "exact"):
    return "term", {"term_vocab": vocab, "term_code": code, "term_source_code": source_code, "term_match": match}


def text(x: str, kind: str | None = None, lang: str = "en"):
    return "text", {"x_text": x, "x_kind": kind, "x_lang": lang}


def flag(value: bool):
    return "flag", {"b_value": bool(value)}


def ref(entity_id: str):
    return "ref", {"r_id": entity_id}


def place_path(path: list[str]):
    return "place_path", {"p_path": list(path)}


@functools.lru_cache(maxsize=None)
def _transformer(crs: str):
    return pyproj.Transformer.from_crs(crs, "EPSG:4326", always_xy=True)


def geometry(wkb: bytes, crs: str = "EPSG:4283", accuracy_m: float | None = None, represents: str | None = None):
    """WKB whole in the source reference system, and in EPSG:4326 (pyproj)."""
    geom = shapely.from_wkb(wkb)
    out = (
        shapely.to_wkb(
            shapely.transform(geom, lambda xy: numpy.column_stack(_transformer(crs).transform(xy[:, 0], xy[:, 1])))
        )
        if crs not in (None, "EPSG:4326")
        else wkb
    )
    return "geometry", {
        "g_wkb": wkb,
        "g_crs": crs,
        "g_wkb_wgs84": out,
        "g_accuracy_m": accuracy_m,
        "g_represents": represents,
    }


# ---------------------------------------------------------------------------------------------------------------
# ids and rows


def canonical_value(value_type: str, cols: dict) -> str:
    fam = {k: cols.get(k) for k in FAMILIES[FAMILY_OF[value_type]] if cols.get(k) is not None}
    return json.dumps(
        fam,
        sort_keys=True,
        ensure_ascii=False,
        default=lambda o: o.hex() if isinstance(o, bytes) else str(o),
        separators=(",", ":"),
    )


def statement_id(
    record_id: str, attribute: str, emit_key: str | None, of_term: str | None, value_type: str, cols: dict
) -> str:
    """First 16 hex of sha256 over (record_id, attribute, emit_key, of_term, canonical value); stable across rebuilds."""
    blob = "\x1f".join([record_id, attribute, emit_key or "", of_term or "", canonical_value(value_type, cols)])
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def make(
    *,
    record_id: str,
    subject_id: str,
    subject_kind: str,
    attribute: str,
    value,
    of_term: str | None = None,
    emit_key: str | None = None,
    rank: str = "normal",
    reason: str | None = None,
    original: str | None = None,
    note: str | None = None,
    valid_from=None,
    valid_to=None,
    provenance: str = "source",
    confidence: float = 1.0,
    basis: int = 0,
    evidence: str = "",
    checks_failed: list[str] | None = None,
) -> dict:
    """One full row of `STATEMENT`. `value` is what a constructor returned."""
    vt, cols = value
    if rank not in RANKS:
        raise ValueError(f"rank {rank!r}")
    if provenance not in PROVENANCE:
        raise ValueError(f"provenance {provenance!r} is not stored (unknown and not_applicable exist only in views)")
    row = {n: None for n in STATEMENT.names}
    row.update({k: v for k, v in cols.items() if k in STATEMENT.names})
    row.update(
        statement_id=statement_id(record_id, attribute, emit_key, of_term, vt, cols),
        subject_id=subject_id,
        subject_kind=subject_kind,
        attribute=attribute,
        of_term=of_term,
        emit_key=emit_key,
        rank=rank,
        reason=reason,
        value_type=vt,
        original=original,
        note=note,
        valid_from=valid_from,
        valid_to=valid_to,
        provenance=provenance,
        confidence=confidence,
        basis=basis,
        record_id=record_id,
        evidence=evidence,
        checks_failed=list(checks_failed or []),
    )
    return row


def table(rows: list[dict], schema: pa.Schema, key: list[str]) -> pa.Table:
    """Arrow table in the schema's column order, sorted by `key` (nulls last), deterministic."""
    t = pa.Table.from_pylist(rows, schema=schema) if rows else schema.empty_table()
    if t.num_rows:
        keys = pa.table({k: t.column(k).cast(pa.string()) for k in key})  # dictionary columns cannot be sorted directly
        t = t.take(pc.sort_indices(keys, sort_keys=[(k, "ascending") for k in key]))
    return t


def to_parquet_bytes(t: pa.Table) -> bytes:
    """zstd, statistics on, no timestamps or run ids (D37): the same table gives the same bytes."""
    import io

    buf = io.BytesIO()
    pq.write_table(t, buf, compression="zstd", write_statistics=True, row_group_size=1_000_000)
    return buf.getvalue()


def relation_id(relation: str, from_id: str, to_id: str, role: str | None, record_id: str) -> str:
    return hashlib.sha256("\x1f".join([relation, from_id, to_id, role or "", record_id]).encode()).hexdigest()[:16]


def parse_date(v) -> dt.date | None:
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    return v if isinstance(v, dt.date) else None
