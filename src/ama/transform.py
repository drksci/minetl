"""Pure functions: raw NDJSON bucket -> bronze table, bronze rows -> silver table.

No I/O, no clock, no randomness: the same inputs always give byte-identical Parquet.
"""

from __future__ import annotations

import hashlib
import io
import json
import re

import pyarrow as pa
import pyarrow.parquet as pq

from . import attributes, measure, schema

_PA = {"int": pa.int64(), "float": pa.float64(), "bool": pa.bool_(), "string": pa.string(), "null": pa.string()}


def to_parquet(table: pa.Table) -> bytes:
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd", write_statistics=True)
    return buf.getvalue()


def parse_bucket(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line]


def bronze_table(source_id: str, records: list[dict], field_types: dict[str, str]) -> pa.Table:
    """Source-faithful: every source column, source names, plus four _ama columns."""
    cols: dict[str, list] = {"_source_id": [], "_native_id": [], "_lon": [], "_lat": []}
    for f in field_types:
        cols[f] = []
    for r in records:
        g = r.get("geometry") or [None, None]
        cols["_source_id"].append(source_id)
        cols["_native_id"].append(r["id"])
        cols["_lon"].append(g[0])
        cols["_lat"].append(g[1])
        p = r["properties"]
        for f, t in field_types.items():
            v = p.get(f)
            if v is not None and t == "string" and not isinstance(v, str):
                v = json.dumps(v)
            cols[f].append(v)
    fields = [("_source_id", pa.string()), ("_native_id", pa.string()), ("_lon", pa.float64()), ("_lat", pa.float64())]
    fields += [(f, _PA[t]) for f, t in field_types.items()]
    return pa.table(cols, schema=pa.schema(fields))


def _clean(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _apply(spec: dict, props: dict, maps: dict):
    src = spec["from"]
    if spec.get("op") == "join":  # every non-null value, in the listed order
        parts = [
            x for x in (_clean(props.get(k)) for k in src) if x is not None and x not in spec.get("null_values", ())
        ]
        return spec["sep"].join(str(x) for x in parts) if parts else None
    if isinstance(src, list):  # first non-null wins
        v = next((x for x in (_clean(props.get(k)) for k in src) if x is not None), None)
    else:
        v = _clean(props.get(src))
    if v is not None and v in spec.get("null_values", ()):  # placeholders such as "Unnamed" are not values
        v = None
    op = spec.get("op")
    if op is None:
        return v
    if op == "split":
        if v is None:
            return []
        return sorted({x.strip() for x in str(v).split(spec["sep"]) if x.strip()})
    if op == "codes":
        # Leading run of letters of each separated part (surrounding quotes removed), upper-cased: "Au(vs);Ag(vs)" -> AU, AG.
        if v is None:
            return []
        parts = (re.match(r"[A-Za-z]+", x.strip().strip('"')) for x in str(v).split(spec["sep"]))
        return sorted({m.group().upper() for m in parts if m})
    if op == "map":
        return None if v is None else maps[spec["map"]].get(v)
    if op == "lookup":  # like map, but a value without an entry is null, not an error (regions)
        return None if v is None else maps[spec["map"]].get(v)
    if op == "yn":
        return {"Y": True, "N": False}.get(v)
    if op in ("int", "float"):
        if v is None:
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if f != f or f in (float("inf"), float("-inf")):
            return None
        if ("min_valid" in spec and f < spec["min_valid"]) or ("max_valid" in spec and f > spec["max_valid"]):
            return None  # outside what the attribute can be (VIC depth -1, a slip such as 99999): not a value
        return int(f) if op == "int" else f
    if op == "upper":
        return None if v is None else str(v).upper()
    raise ValueError(f"unknown op {op!r}")


def silver_features_table(source_id: str, records: list[dict], mapping: dict, source: dict | None = None) -> pa.Table:
    """The feature entity (SPEC section 9): one row per native id, `schema.SILVER_FEATURES`.
    A value the mapping cannot place is OTHER (feature_type) or UNKNOWN (remediation_status), never dropped:
    the `*_raw` columns keep what the source said. A row with no usable position keeps null lon/lat."""
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["id"], []).append(r)
    rows = []
    for nid in sorted(groups):
        grp = groups[nid]
        g = grp[0].get("geometry") or [None, None]
        props = {**grp[0]["properties"], "_lon": g[0], "_lat": g[1]}
        row = {name: None for name in schema.SILVER_FEATURES_BASE.names}
        for name, spec in mapping["fields"].items():
            row[name] = _apply(spec, props, mapping.get("maps", {}))
        row.update(mapping.get("constants", {}))
        for k in ("country", "admin1", "licence"):
            row[k] = (source or {}).get(k)
        bbox = (source or {}).get("bbox")
        if bbox and row["lon"] is not None and row["lat"] is not None:
            if not (bbox[0] <= row["lon"] <= bbox[2] and bbox[1] <= row["lat"] <= bbox[3]):
                row["country"] = row["admin1"] = None
        if row["site_native_ref"] is not None:
            row["site_native_ref"] = str(
                int(row["site_native_ref"])
                if isinstance(row["site_native_ref"], float) and row["site_native_ref"].is_integer()
                else row["site_native_ref"]
            )
        row["feature_type"] = row["feature_type"] or "OTHER"
        row["remediation_status"] = row["remediation_status"] or "UNKNOWN"
        row["feature_uid"] = f"{source_id}:{nid}"
        row["source_id"] = source_id
        row["native_id"] = nid
        blob = json.dumps(grp, sort_keys=True, ensure_ascii=False).encode()
        row["row_hash"] = hashlib.sha256(blob).hexdigest()[:16]
        rows.append(row)
    return attributes.add_companions(
        pa.Table.from_pylist(rows, schema=schema.SILVER_FEATURES_BASE), "feature", source_id, mapping
    )


def silver_table(source_id: str, records: list[dict], mapping: dict, source: dict | None = None) -> pa.Table:
    """`source` is the catalogue entry (country, admin1, licence). One row per native id. Where a source repeats an id, the first row in raw order
    (canonical JSON order) supplies the values and `source_rows` counts the rest."""
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["id"], []).append(r)
    rows = []
    notes: dict[str, list] = {}
    for nid in sorted(groups):
        grp = groups[nid]
        g = grp[0].get("geometry") or [None, None]
        # `_lon` / `_lat` are reserved mapping inputs: the record geometry from the fetcher.
        props = {**grp[0]["properties"], "_lon": g[0], "_lat": g[1]}
        row = {name: None for name in schema.SILVER_BASE.names}
        for name, spec in mapping["fields"].items():
            if (
                spec.get("op") == "parse"
            ):  # a rule reads a value out of text and says how it qualified it (a bound, approximate)
                row[name], note = measure.parse_field(spec, _clean(props.get(spec["from"])))
                notes.setdefault(name, []).append(note)
            else:
                row[name] = _apply(spec, props, mapping.get("maps", {}))
        row.update(mapping.get("constants", {}))
        for k in ("country", "admin1", "licence"):  # provenance comes from the catalogue
            row[k] = (source or {}).get(k)
        bbox = (source or {}).get("bbox")
        if bbox and row["lon"] is not None and row["lat"] is not None:
            if not (bbox[0] <= row["lon"] <= bbox[2] and bbox[1] <= row["lat"] <= bbox[3]):
                # A national source can list sites abroad: they are not in this country.
                row["country"] = row["admin1"] = None
        if row["country"] is None:
            row["admin1_reported"] = None  # abroad: no region of this country
        if row["status"] is None:
            row["status"] = "UNKNOWN"
        row["commodity_codes"] = sorted({c.upper() for c in row["commodity_codes"] or []})
        if row["primary_commodity_code"]:
            row["primary_commodity_code"] = row["primary_commodity_code"].upper()
        row["alt_names"] = row["alt_names"] or []
        row["site_uid"] = f"{source_id}:{nid}"
        row["source_id"] = source_id
        row["native_id"] = nid
        row["source_rows"] = len(grp)
        blob = json.dumps(grp, sort_keys=True, ensure_ascii=False).encode()
        row["row_hash"] = hashlib.sha256(blob).hexdigest()[:16]
        rows.append(row)
    return attributes.add_companions(
        pa.Table.from_pylist(rows, schema=schema.SILVER_BASE), "site", source_id, mapping, notes
    )
