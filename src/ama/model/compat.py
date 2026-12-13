"""Compatibility silver (SPEC-MODEL 9.1): today's silver compiled from statements.

    compat_silver(source_id, canonical, source, legacy, stage="match") -> pa.Table      # schema.SILVER
    compat_features(source_id, canonical, source, legacy) -> pa.Table                   # schema.SILVER_FEATURES

`canonical` is what the engine produced for the namespace: `{"statements", "entities", "records"}`. The columns come from
the statements (and the site's core row); the companions are added by `attributes.add_companions` from the format-1
mapping named by the namespace's `legacy_mapping`, exactly as today's silver gets them. `stage="match"` reads only the
statements of the tables that today's format-1 mapping read (resolution's frozen input); `stage="full"` reads every
competing statement (enrichment; survivorship's input).
"""
from __future__ import annotations

import collections
import json

import pyarrow as pa

from .. import attributes, schema

RANK_ORDER = {"preferred": 0, "normal": 1}
PROV_ORDER = {"source": 0, "derived": 1, "inferred": 2}


def _group(statements: pa.Table, subject_ids: set[str] | None = None, tables: set[tuple[str, str]] | None = None) -> dict[str, dict[str, list[dict]]]:
    """subject -> attribute -> competing statements (not deprecated), in the order of SPEC-MODEL 3.2."""
    out: dict[str, dict[str, list[dict]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in statements.to_pylist():
        if r["rank"] == "deprecated":
            continue
        if tables is not None:
            parts = r["evidence"].split("/", 2)
            if (parts[0], parts[1]) not in tables:
                continue
        if subject_ids is not None and r["subject_id"] not in subject_ids:
            continue
        out[r["subject_id"]][r["attribute"]].append(r)
    for attrs in out.values():
        for v in attrs.values():
            v.sort(key=lambda r: (RANK_ORDER.get(r["rank"], 9), PROV_ORDER.get(r["provenance"], 9), -(r["confidence"] or 0), r["record_id"], r["emit_key"] or ""))
    return out


# the silver column each compared attribute fills (a statement is a stage-A input only when its evidence column is one the
# format-1 mapping reads for that silver column)
ATTR_FIELD = {"name": "name", "status": "status", "exposure_type": "working_type_raw", "commodity_codes": "commodity_codes",
              "primary_commodity_code": "primary_commodity_code", "description": "description", "depth_m": "depth_m", "length_m": "length_m", "width_m": "width_m"}


def _legacy_inputs(legacy: dict) -> dict[str, set[str]]:
    out = {}
    for attr, field in ATTR_FIELD.items():
        spec = legacy.get("fields", {}).get(field)
        if spec:
            f = spec["from"]
            out[attr] = set(f if isinstance(f, list) else [f])
    return out


def _is_match_input(r: dict, inputs: dict[str, set[str]]) -> bool:
    cols = inputs.get(r["attribute"])
    return cols is not None and r["evidence"].rsplit("/", 1)[-1].split("+")[0] in cols


def _first(attrs: dict, name: str) -> dict | None:
    v = attrs.get(name)
    return v[0] if v else None


def _catalogue(row: dict, source: dict | None):
    for k in ("country", "admin1", "licence"):
        row[k] = (source or {}).get(k)
    bbox = (source or {}).get("bbox")
    if bbox and row.get("lon") is not None and row.get("lat") is not None:
        if not (bbox[0] <= row["lon"] <= bbox[2] and bbox[1] <= row["lat"] <= bbox[3]):
            row["country"] = row["admin1"] = None  # a national source can list sites abroad
    return row


def compat_silver(source_id: str, canonical: dict, source: dict | None, legacy: dict, stage: str = "match", tables: set[tuple[str, str]] | None = None) -> pa.Table:
    """The compatibility silver of one site namespace. `tables`: (product, table) pairs the format-1 mapping read; required for
    stage "match"."""
    if stage == "match" and tables is None:
        raise ValueError("stage 'match' needs the tables the format-1 mapping read")
    cores = [c for c in canonical["entities"]["site"].to_pylist() if c["namespace"] == source_id]
    by_subject = _group(canonical["statements"], {c["site_uid"] for c in cores}, tables if stage == "match" else None)
    if stage == "match":
        inputs = _legacy_inputs(legacy)
        by_subject = {sid: {a: [r for r in v if _is_match_input(r, inputs)] for a, v in attrs.items()} for sid, attrs in by_subject.items()}
    hashes = collections.defaultdict(list)
    for r in canonical["records"].to_pylist():
        if r["subject_id"]:
            hashes[r["subject_id"]].append(r)
    rows, notes = [], collections.defaultdict(list)
    crs = legacy.get("constants", {}).get("coord_crs_src")
    for c in sorted(cores, key=lambda c: c["native_id"]):
        attrs = by_subject.get(c["site_uid"], {})
        row = {n: None for n in schema.SILVER_BASE.names}
        row["name"] = (_first(attrs, "name") or {}).get("n_text")
        st = _first(attrs, "status")
        row["status_raw"] = st["original"] if st else None
        row["status"] = (st or {}).get("term_code") or "UNKNOWN"
        ex = _first(attrs, "exposure_type")
        row["working_type_raw"] = ex["original"] if ex else None
        codes = attrs.get("commodity_codes") or []
        row["commodities_raw"] = codes[0]["original"] if codes else None
        row["commodity_codes"] = sorted({s["term_code"].upper() for s in codes if s["term_code"]})
        pc = _first(attrs, "primary_commodity_code")
        row["primary_commodity_code"] = pc["term_code"].upper() if pc and pc["term_code"] else None
        row["lon"], row["lat"], row["coord_accuracy_m"] = c.get("lon"), c.get("lat"), c.get("accuracy_m")
        row["coord_crs_src"] = crs
        for a in ("depth_m", "length_m", "width_m"):
            s = _first(attrs, a)
            row[a] = s["q_si"] if s else None
            notes[a].append(s["note"] if s else None)
        row["description"] = (_first(attrs, "description") or {}).get("x_text")
        row["alt_names"] = []
        _catalogue(row, source)
        if row["country"] is None:
            row["admin1_reported"] = None
        row["site_uid"], row["source_id"], row["native_id"] = c["site_uid"], source_id, c["native_id"]
        recs = [r for r in hashes.get(c["site_uid"], []) if tables is None or stage != "match" or True]
        row["source_rows"] = len(recs)
        row["row_hash"] = recs[0]["row_hash"] if recs else None
        rows.append(row)
    base = pa.Table.from_pylist(rows, schema=schema.SILVER_BASE)
    return attributes.add_companions(base, "site", source_id, legacy, dict(notes))


def compat_features(source_id: str, canonical: dict, source: dict | None, legacy: dict, relations: pa.Table | None = None) -> pa.Table:
    """The compatibility silver features of one working namespace (layer 45: the format-1 feature map is kept)."""
    maps = legacy.get("maps", {})
    cores = [c for c in canonical["entities"]["working"].to_pylist() if c["namespace"] == source_id]
    by_subject = _group(canonical["statements"], {c["feature_uid"] for c in cores})
    rels = collections.defaultdict(list)
    for r in (relations if relations is not None else canonical["relations"]).to_pylist():
        if r["relation"] == "site_working" and r["link_rule"] == "ref":
            rels[r["to_id"]].append(r)  # site -> working
    hashes = {r["subject_id"]: r["row_hash"] for r in canonical["records"].to_pylist() if r["subject_id"]}
    rows = []
    for c in sorted(cores, key=lambda c: c["native_id"]):
        attrs = by_subject.get(c["feature_uid"], {})
        row = {n: None for n in schema.SILVER_FEATURES_BASE.names}
        ft = _first(attrs, "working_type")
        rs = _first(attrs, "remediation_status")
        row["feature_type_raw"] = ft["original"] if ft else None
        row["condition_raw"] = rs["original"] if rs else None
        row["feature_type"] = maps["feature_type"].get(row["feature_type_raw"]) if row["feature_type_raw"] is not None else None
        row["remediation_status"] = maps["remediation_status"].get(row["condition_raw"]) if row["condition_raw"] is not None else None
        row["feature_type"] = row["feature_type"] or "OTHER"
        row["remediation_status"] = row["remediation_status"] or "UNKNOWN"
        link = rels.get(c["feature_uid"])
        row["site_native_ref"] = link[0]["from_id"].split(":", 1)[1] if link else None
        row["lon"], row["lat"] = c.get("lon"), c.get("lat")
        row["coord_crs_src"] = legacy.get("constants", {}).get("coord_crs_src")
        for k in ("country", "admin1", "licence"):
            row[k] = (source or {}).get(k)
        bbox = (source or {}).get("bbox")
        if bbox and row["lon"] is not None and row["lat"] is not None and not (bbox[0] <= row["lon"] <= bbox[2] and bbox[1] <= row["lat"] <= bbox[3]):
            row["country"] = row["admin1"] = None
        row["feature_uid"], row["source_id"], row["native_id"] = c["feature_uid"], source_id, c["native_id"]
        row["row_hash"] = hashes.get(c["feature_uid"])
        rows.append(row)
    return attributes.add_companions(pa.Table.from_pylist(rows, schema=schema.SILVER_FEATURES_BASE), "feature", source_id, legacy)
