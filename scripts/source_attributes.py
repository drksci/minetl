"""Attribute audit: every field each catalogued source publishes, and what AMA does with it.

    uv run python scripts/source_attributes.py             # offline: bronze, mappings, cached service fields
    uv run python scripts/source_attributes.py --refresh   # also re-read each service's own description
    uv run python scripts/source_attributes.py --refresh au_qld_minocc   # refresh some sources only

For every catalogued source (sites, and features when the catalogue has them) it lists the fields the
service itself describes (ArcGIS layer JSON, WFS DescribeFeatureType, the CSV header of a download)
and the fields in the committed bronze, with type, non-null share, distinct count and numeric range
from bronze. Each field is marked:

- `mapped`      read by the committed mapping (`catalog/mappings/<source>.yaml`), with its silver columns;
- `proposed`    read by a proposed block: the A1.4 ontology design (`docs/ontology-proposed/`) or the
                attribute design (`docs/attributes-proposed/`, SPEC-ATTRIBUTES);
- `bronze only` kept in bronze, used by nothing;
- `not fetched` described by the service but absent from bronze.

It also applies the proposed attribute rules (their reference implementation, ported in step A1.8a) to the committed bronze and reports coverage per attribute per source: those numbers are
the acceptance numbers of the build steps.

Writes `docs/SOURCE-ATTRIBUTES.md` and `docs/source-attributes.json` (machine-readable, for the site
later). Deterministic for a given repository state: the network is read only with --refresh, and the
service section of the JSON is cached between runs. No model inference anywhere.

Network rules (AGENTS.md rule 6, DECISIONS D65 and D70): plain GET requests, one at a time, a pause
between them, an honest User-Agent, TLS verified (the one pinned host goes through
`config.tls_context`). A refusal, challenge or error is recorded as "in progress" with what was
tried; it is never retried around and never called blocked.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import pathlib
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import duckdb
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ama import config  # noqa: E402

UA = "ama-attributes/0.1 (+https://github.com/drksci/ama)"
OUT_MD = ROOT / "docs" / "SOURCE-ATTRIBUTES.md"
OUT_JSON = ROOT / "docs" / "source-attributes.json"
PROPOSED_ONTOLOGY = ROOT / "docs" / "ontology-proposed" / "mappings"
PROPOSED_ATTRIBUTES = ROOT / "docs" / "attributes-proposed"
PAUSE_S = 1.0
RESERVED = {"_source_id", "_native_id", "_lon", "_lat"}

# Coarse category of a field by its name, for reading the tables only. First match wins.
CATEGORIES = [
    ("dimension", r"depth|length|leng$|width|^dip$|strike|minedleng|^rl$"),
    ("production", r"prod|gold_p|gold_ore|^ore$|ore_units"),
    ("resource", r"resource|reserve"),
    ("size", r"size|rescla"),
    ("date", r"date|year|_da$|start|end"),
    ("operator", r"owner|compan|operator|contact"),
    ("reference", r"ref|report|source|plan_nos|link|url|details|web|file|doc|image|specification"),
    ("workings", r"shaft|adit|decline|open_cut|sluic|dredg|meth|exposure|work_|operation_type|site_sub|in_situ"),
    ("remediation", r"rem_|rehab|hazard|recl"),
    ("description", r"comment|desc|summary"),
    ("status", r"status|stage|explore"),
    ("commodity", r"commo|comm|com_|^commod|target_com|species"),
    ("kind", r"class|type|categ|catgry|kind|feat"),
    ("geology", r"lith|strat|host|ore_|genetic|model|province|prvnce|region|age|form|gangue|cox|style|eon|era$|period|grain|weather|outcrop|control|contrl|metallogen|geol|geochem|mineral|environment|group"),
    ("location", r"lon|lat|easting|northing|zone|datum|map|sheet|locality|accura|elev|locn|loc_|position|observation|survey|svy|rot_angle|symbol|plottype|field_name|min_field"),
    ("identity", r"id$|_id|name|alias|synonym|code|_no$|^gid$|^oid$|objectid|title|identifier|number"),
]


def category(field: str) -> str:
    f = field.lower()
    for name, pattern in CATEGORIES:
        if re.search(pattern, f):
            return name
    return "other"


# ----------------------------------------------------------------------------------------------
# Catalogue, mappings and proposed blocks
# ----------------------------------------------------------------------------------------------

def catalogued() -> dict[str, dict]:
    """Every source of every entity (A1.3 adds `all_sources`; before it, `sources` is all of them)."""
    return getattr(config, "all_sources", config.sources)()


def _froms(spec: object) -> list[str]:
    if isinstance(spec, dict):
        spec = spec.get("from")
    if spec is None:
        return []
    return [spec] if isinstance(spec, str) else [s for s in spec if isinstance(s, str)]


def mapped_fields(sid: str, src: dict) -> dict[str, list[str]]:
    """bronze field -> the silver columns (or roles) the committed mapping derives from it."""
    out: dict[str, list[str]] = {}
    path = config.CATALOG / "mappings" / f"{sid}.yaml"
    m = yaml.safe_load(path.read_text()) if path.exists() else {}
    for target, spec in (m.get("fields") or {}).items():
        for f in _froms(spec):
            out.setdefault(f, []).append(target)
    for x in m.get("xref") or []:
        for f in _froms(x):
            out.setdefault(f, []).append(f"xref:{x.get('source')}")
    out.setdefault(str(src.get("native_id")), []).append("native_id")
    for axis, f in (src.get("coords") or {}).items():
        if isinstance(f, str) and axis in {"lon", "lat", "easting", "northing", "zone"}:
            out.setdefault(f, []).append("geometry")
    ref = src.get("site_ref") or {}
    if isinstance(ref, dict) and ref.get("field"):
        out.setdefault(ref["field"], []).append(f"site_ref:{ref.get('source')}")
    return {k: sorted(set(v)) for k, v in out.items()}


def proposed_ontology_fields(sid: str) -> dict[str, list[str]]:
    path = PROPOSED_ONTOLOGY / f"{sid}.yaml"
    if not path.exists():
        return {}
    m = yaml.safe_load(path.read_text()) or {}
    out: dict[str, list[str]] = {}
    for target, spec in (m.get("fields_add") or {}).items():
        for f in _froms(spec):
            out.setdefault(f, []).append(f"{target} (A1.4)")
    return out


def proposed_attributes(sid: str) -> dict:
    path = PROPOSED_ATTRIBUTES / "mappings" / f"{sid}.yaml"
    return (yaml.safe_load(path.read_text()) or {}).get("attributes") or {} if path.exists() else {}


def proposed_attribute_fields(block: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in block.get("facts") or []:
        for key in ("from", "unit_from", "commodity_from", "period_from_field", "period_to_field"):
            for f in _froms(line.get(key)):
                out.setdefault(f, []).append(f"{line['attribute']} ({line.get('step', '?')})")
    return {k: sorted(set(v)) for k, v in out.items()}


# ----------------------------------------------------------------------------------------------
# Bronze profile
# ----------------------------------------------------------------------------------------------

def _q(con: duckdb.DuckDBPyConnection, sql: str) -> list[tuple]:
    return con.execute(sql).fetchall()


def bronze_profile(con: duckdb.DuckDBPyConnection, sid: str) -> tuple[int, dict[str, dict]]:
    files = sorted((config.DATA / "bronze" / sid).glob("*.parquet"))
    if not files:
        return 0, {}
    rel = f"read_parquet({[str(f) for f in files]!r})"
    n = _q(con, f"SELECT count(*) FROM {rel}")[0][0]
    out: dict[str, dict] = {}
    for col, typ, *_ in _q(con, f"DESCRIBE SELECT * FROM {rel}"):
        if col in RESERVED:
            continue
        c = '"' + col.replace('"', '""') + '"'
        present = f"{c} IS NOT NULL" + (f" AND trim({c}) <> ''" if typ == "VARCHAR" else "")
        nonnull, distinct = _q(con, f"SELECT count(*) FILTER (WHERE {present}), count(DISTINCT {c}) FROM {rel}")[0]
        p = {"type": typ.lower(), "nonnull": nonnull, "coverage": round(nonnull / n, 4) if n else 0.0, "distinct": distinct}
        if typ in {"BIGINT", "INTEGER", "DOUBLE", "FLOAT", "HUGEINT"}:
            lo, hi, s999, zero = _q(con, f"SELECT min({c}), max({c}), count(*) FILTER (WHERE {c} = -999), count(*) FILTER (WHERE {c} = 0) FROM {rel}")[0]
            p.update({"min": lo, "max": hi, "n_minus999": s999, "n_zero": zero})
        out[col] = p
    return n, out


def bronze_rows(con: duckdb.DuckDBPyConnection, sid: str, cols: list[str]) -> list[dict]:
    files = sorted((config.DATA / "bronze" / sid).glob("*.parquet"))
    if not files or not cols:
        return []
    have = {r[0] for r in _q(con, f"DESCRIBE SELECT * FROM read_parquet({[str(f) for f in files]!r})")}
    sel = ", ".join('"' + c + '"' for c in sorted(set(cols) | {"_native_id"}) if c in have)
    res = con.execute(f"SELECT {sel} FROM read_parquet({[str(f) for f in files]!r}) ORDER BY _native_id")
    names = [d[0] for d in res.description]
    return [dict(zip(names, r)) for r in res.fetchall()]


# ----------------------------------------------------------------------------------------------
# The service's own description (--refresh only)
# ----------------------------------------------------------------------------------------------

class Polite:
    """One request at a time, a pause before each, TLS verified, nothing retried around a refusal."""

    def __init__(self) -> None:
        self.tried: list[dict] = []

    def get(self, url: str, limit: int | None = None) -> bytes:
        time.sleep(PAUSE_S)
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120, context=config.tls_context(url)) as r:
                body = r.read(limit) if limit else r.read()
                self.tried.append({"url": url, "status": r.status})
                return body
        except urllib.error.HTTPError as e:
            self.tried.append({"url": url, "status": e.code})
            raise
        except Exception as e:  # noqa: BLE001 - recorded, not retried
            self.tried.append({"url": url, "error": type(e).__name__})
            raise


def describe_arcgis(src: dict, http: Polite) -> dict:
    base = src["url"].rstrip("/")
    meta = json.loads(http.get(f"{base}?f=json"))
    if "error" in meta:
        raise RuntimeError(f"arcgis error {meta['error'].get('code')}")
    count = json.loads(http.get(f"{base}/query?" + urllib.parse.urlencode({"where": "1=1", "returnCountOnly": "true", "f": "json"})))
    fields = [{"name": f["name"], "type": f.get("type", "").replace("esriFieldType", "").lower(), "alias": f.get("alias") if f.get("alias") != f["name"] else None}
              for f in meta.get("fields") or [] if f.get("type") not in {"esriFieldTypeGeometry"}]
    return {
        "description_url": f"{base}?f=json",
        "reported_rows": count.get("count"),
        "max_record_count": meta.get("maxRecordCount"),
        "pages": f"resultOffset paging, at most {meta.get('maxRecordCount')} per request",
        "relationships": [{"id": r.get("id"), "name": r.get("name"), "related_table_id": r.get("relatedTableId"), "key": r.get("keyField")} for r in meta.get("relationships") or []],
        "fields": fields,
    }


_XS = "{http://www.w3.org/2001/XMLSchema}"


def describe_wfs(src: dict, http: Polite) -> dict:
    base, tn = src["url"], src["type_name"]
    common = {"service": "WFS", "version": "2.0.0", "typeNames": tn}
    durl = f"{base}?" + urllib.parse.urlencode({**common, "request": "DescribeFeatureType"})
    root = ET.fromstring(http.get(durl))
    fields = []
    for el in root.iter(f"{_XS}element"):
        name, typ = el.get("name"), el.get("type") or ""
        if name and el.get("substitutionGroup") is None and not (typ.startswith("gml:") and "Property" in typ) and ":" not in name:
            fields.append({"name": name, "type": typ.split(":")[-1].lower() or "complex", "alias": None})
    note = None
    if not fields:  # EarthResourceML-Lite schemas are imported, not inline: read one feature's properties
        one = json.loads(http.get(f"{base}?" + urllib.parse.urlencode({**common, "request": "GetFeature", "count": 1, "outputFormat": "application/json"})))
        props = ((one.get("features") or [{}])[0]).get("properties") or {}
        fields = [{"name": k, "type": type(v).__name__ if v is not None else "null", "alias": None} for k, v in sorted(props.items())]
        note = "field list from one GeoJSON feature: DescribeFeatureType imports its schema rather than listing fields"
    hits_q = {**common, "request": "GetFeature", "resultType": "hits", **({"cql_filter": src["cql_filter"]} if src.get("cql_filter") else {})}
    hits = ET.fromstring(http.get(f"{base}?" + urllib.parse.urlencode(hits_q)))
    matched = hits.get("numberMatched")
    return {
        "description_url": durl,
        "reported_rows": int(matched) if matched and matched.isdigit() else matched,
        "max_record_count": None,
        "pages": f"startIndex paging, sorted by the native id, {src.get('page_size')} per request (catalogue)",
        "relationships": [],
        "fields": fields,
        "note": note,
    }


def describe_csv_zip(src: dict, http: Polite) -> dict:
    body = http.get(src["url"])
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        members = sorted(z.namelist())
        text = z.read(src["member"]).decode(src.get("encoding", "utf-8"))
    rows = list(csv.reader(io.StringIO(text)))
    return {
        "description_url": src["url"],
        "reported_rows": max(len(rows) - 1, 0),
        "max_record_count": None,
        "pages": "one download, no paging",
        "relationships": [],
        "zip_members": members,
        "fields": [{"name": h, "type": "string", "alias": None} for h in rows[0]] if rows else [],
    }


DESCRIBERS = {"arcgis": describe_arcgis, "wfs": describe_wfs, "csv_zip": describe_csv_zip}


def describe(src: dict) -> dict:
    today = dt.date.today().isoformat()
    kind = src.get("kind")
    fn = DESCRIBERS.get(kind)
    if fn is None:
        return {"checked": today, "state": "not read", "note": f"kind {kind!r} has no describer here; bronze is the field list", "fields": [], "tried": []}
    http = Polite()
    try:
        out = fn(src, http)
        return {"checked": today, "state": "reachable", **{k: v for k, v in out.items() if v is not None}, "tried": http.tried}
    except Exception as e:  # noqa: BLE001
        return {"checked": today, "state": "in progress", "note": f"description not read: {type(e).__name__}: {str(e)[:120]}; retry later (D65)", "fields": [], "tried": http.tried}


# ----------------------------------------------------------------------------------------------
# Proposed attribute rules, applied to bronze (reference implementation; ported in step A1.8a)
# ----------------------------------------------------------------------------------------------

MASS_TO_T = {"t": 1.0, "kt": 1e3, "mt": 1e6, "kg": 1e-3, "g": 1e-6, "oz": 31.1034768e-6, "ozt": 31.1034768e-6, "lb": 0.45359237e-3}

_NUM = r"(\d+(?:\.\d+)?)"
_DIM = re.compile(
    r"(?P<q>[<>~]|ABOUT |APPROX\.? |UP TO |OVER )?" + _NUM + r"(?:\s*(?:-|TO)\s*" + _NUM + r")?\s*(?P<u>METRES|METRE|KM|M|FT|FEET)?\.?\s*"
    r"(?P<axis>LONG|LENGTH|WIDE|WIDTH|DEEP|DEPTH|HIGH|L|W|D)\b"
)
_AXIS = {"LONG": "length", "LENGTH": "length", "L": "length", "WIDE": "width", "WIDTH": "width", "W": "width",
         "DEEP": "depth", "DEPTH": "depth", "D": "depth", "HIGH": "height"}
_UNIT_M = {None: 1.0, "M": 1.0, "METRE": 1.0, "METRES": 1.0, "KM": 1000.0, "FT": 0.3048, "FEET": 0.3048}


def parse_dimensions(text: str | None) -> dict[str, dict]:
    """`dimensions_v1`: "12 LONG, 3 WIDE AND >5 DEEP" -> {length: 12, width: 3, depth: {min: 5}}.

    Metres unless the text says FT, FEET or KM; L, W and D abbreviate LONG, WIDE and DEEP. '>' and 'over' give a lower bound only (value_min);
    '~', 'about', 'approx' keep the value and mark it approximate; a range 'a-b' gives min and max.
    The first value per axis wins; everything else stays in `raw`."""
    out: dict[str, dict] = {}
    if not text:
        return out
    for m in _DIM.finditer(text.upper()):
        axis = _AXIS[m.group("axis")]
        if axis in out:
            continue
        factor = _UNIT_M[m.group("u")]
        a = float(m.group(2)) * factor
        b = float(m.group(3)) * factor if m.group(3) else None
        q = (m.group("q") or "").strip()
        if q in {">", "OVER"}:
            out[axis] = {"value_min": a, "value_num": a, "qualifier": "at_least"}
        elif b is not None:
            out[axis] = {"value_min": min(a, b), "value_max": max(a, b), "value_num": max(a, b), "qualifier": "range"}
        else:
            out[axis] = {"value_num": a, "qualifier": "approx" if q else None}
    return out


def _present(v: object) -> bool:
    return v is not None and not (isinstance(v, str) and not v.strip())


def _year(v: object, fmt: str | None) -> int | None:
    if not _present(v):
        return None
    try:
        if fmt == "epoch_ms":
            y = (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=int(v))).year
        elif fmt == "iso_date":
            y = int(str(v)[:4])
        else:
            y = int(float(v))
    except (ValueError, OverflowError):
        return None
    return y if 1800 <= y <= 2030 else None


def apply_line(line: dict, row: dict) -> list[dict]:
    """One proposed `facts` line on one bronze row -> zero or more facts (value fields only)."""
    op = line.get("op", "text")
    fields = _froms(line.get("from"))
    raw = row.get(fields[0]) if fields else None
    nulls = {str(x).strip().upper() for x in line.get("null_values") or []}
    if not _present(raw) or str(raw).strip().upper() in nulls:
        return []
    if op == "number":
        try:
            v = float(raw) * float(line.get("factor", 1.0))
        except ValueError:
            return []
        lo, hi = line.get("min_valid"), line.get("max_valid")
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            return []
        return [{"value_num": v}]
    if op == "flag":
        return [{"value_num": 1.0}] if str(raw).strip().upper() in {str(x).upper() for x in line.get("true_values", ["Y"])} else []
    if op == "year":
        y = _year(raw, line.get("format"))
        return [{"value_num": float(y)}] if y else []
    if op == "split":
        items = [s.strip() for s in str(raw).split(line.get("sep", ";")) if s.strip() and s.strip().upper() not in nulls]
        return [{"value_text": s} for s in dict.fromkeys(items)]
    if op == "parse":
        rule = line.get("rule")
        if rule == "dimensions_v1":
            got = parse_dimensions(str(raw)).get(line["select"])
            lo, hi = line.get("min_valid"), line.get("max_valid")
            if not got or (lo is not None and got["value_num"] < lo) or (hi is not None and got["value_num"] > hi):
                return []
            return [got]
        if rule == "contains_v1":
            return [{"value_text": line["term"]}] if re.search(line["pattern"], str(raw).upper()) else []
        raise ValueError(f"unknown rule {rule}")
    if op == "aligned":
        # parallel ';'-lists: value, unit, commodity (VIC MINSITE prod / prod_units / prod_comm)
        vals = str(raw).split(line.get("sep", ";"))
        units = str(row.get(line["unit_from"]) or "").split(line.get("sep", ";"))
        comms = str(row.get(line["commodity_from"]) or "").split(line.get("sep", ";")) if line.get("commodity_from") else []
        out = []
        for i, v in enumerate(vals):
            v = v.strip()
            if not v:
                continue
            try:
                num = float(v)
            except ValueError:
                continue
            u = (units[i] if i < len(units) else "").strip().lower()
            factor = (line.get("unit_map") or {}).get(u)
            if factor is None or num <= 0:
                continue
            c = (comms[i] if i < len(comms) else (comms[0] if comms else "")).strip()
            out.append({"value_num": num * float(factor), "commodity_raw": c or None})
        return out
    if op == "text":
        return [{"value_text": str(raw).strip()}]
    raise ValueError(f"unknown op {op}")


def preview(con: duckdb.DuckDBPyConnection, sid: str, block: dict, n_rows: int) -> dict:
    lines = block.get("facts") or []
    cols = sorted({f for ln in lines for k in ("from", "unit_from", "commodity_from") for f in _froms(ln.get(k))})
    rows = bronze_rows(con, sid, cols)
    by_attr: dict[str, dict] = {}
    for ln in lines:
        a = by_attr.setdefault(ln["attribute"], {"sites": set(), "facts": 0, "values": [], "fields": set(), "steps": set(), "source": set(), "derived": set()})
        prov = "derived" if ln.get("basis") == "PARSED" else "source"  # SPEC-UOD 4.1: a rule over text is derived
        a["fields"].update(_froms(ln.get("from")))
        a["steps"].add(ln.get("step", "?"))
        for r in rows:
            facts = apply_line(ln, r)
            if facts:
                a["sites"].add(r["_native_id"])
                a[prov].add(r["_native_id"])
                a["facts"] += len(facts)
                a["values"].extend(f["value_num"] for f in facts if f.get("value_num") is not None)
    out = {}
    for name, a in sorted(by_attr.items()):
        vals = sorted(a["values"])
        src_n = len(a["source"])
        der_n = len(a["derived"] - a["source"])  # a row with a source value is counted as source
        item = {"sites": len(a["sites"]), "share": round(len(a["sites"]) / n_rows, 4) if n_rows else 0.0, "facts": a["facts"], "fields": sorted(a["fields"]), "steps": sorted(a["steps"]),
                "provenance": {"source": src_n, "derived": der_n, "inferred": 0, "unknown": n_rows - src_n - der_n}}
        if vals and name not in {"PRODUCTION_RECORDED", "RESOURCE_RECORDED"}:
            item.update({"median": round(statistics.median(vals), 3), "p90": round(vals[int(0.9 * (len(vals) - 1))], 3), "max": round(vals[-1], 3)})
        out[name] = item
    return out


# ----------------------------------------------------------------------------------------------
# Assemble and write
# ----------------------------------------------------------------------------------------------

def field_rows(service: dict, bronze: dict[str, dict], mapped: dict, prop_ont: dict, prop_attr: dict) -> list[dict]:
    svc = {f["name"]: f for f in service.get("fields") or []}
    out = []
    for name in sorted(set(svc) | set(bronze), key=str.lower):
        b, s = bronze.get(name), svc.get(name)
        proposed = sorted(set(prop_ont.get(name, [])) | set(prop_attr.get(name, [])))
        if name in mapped:
            status = "mapped"
        elif proposed:
            status = "proposed"
        elif b is not None:
            status = "bronze only"
        else:
            status = "not fetched"
        row = {"field": name, "category": category(name), "status": status, "mapped_to": mapped.get(name, []), "proposed": proposed,
               "in_service": s is not None, "in_bronze": b is not None, "service_type": s.get("type") if s else None, "alias": s.get("alias") if s else None}
        if b:
            row.update({k: b[k] for k in ("type", "coverage", "distinct", "min", "max", "n_minus999", "n_zero") if k in b})
        out.append(row)
    return out


def build(refresh: set[str] | None) -> dict:
    previous = json.loads(OUT_JSON.read_text()) if OUT_JSON.exists() else {}
    prev_sources = previous.get("sources", {})
    con = duckdb.connect()
    vocab_path = PROPOSED_ATTRIBUTES / "attributes.yaml"
    vocab = yaml.safe_load(vocab_path.read_text()) if vocab_path.exists() else {}
    related_path = PROPOSED_ATTRIBUTES / "related.yaml"
    related = (yaml.safe_load(related_path.read_text()) or {}).get("tables", []) if related_path.exists() else []
    out_sources = {}
    for sid, src in sorted(catalogued().items()):
        if refresh is not None and (not refresh or sid in refresh):
            print(f"describe {sid} ...", file=sys.stderr)
            service = describe(src)
        else:
            service = prev_sources.get(sid, {}).get("service") or {"state": "not read", "note": "run with --refresh", "fields": [], "tried": []}
        n, bronze = bronze_profile(con, sid)
        block = proposed_attributes(sid)
        man = config.manifest(sid) or {}
        out_sources[sid] = {
            "title": src.get("title"),
            "publisher": src.get("publisher"),
            "entity": src.get("entity", "site"),
            "kind": src.get("kind"),
            "url": src.get("url") + (f" ({src['type_name']})" if src.get("type_name") else ""),
            "licence": src.get("licence"),
            "licence_evidence": src.get("licence_evidence"),
            "redistribute": src.get("redistribute"),
            "native_id": src.get("native_id"),
            "rows_bronze": n,
            "rows_manifest": man.get("rows"),
            "fetched_rows": man.get("fetched_rows"),
            "reported_rows_manifest": man.get("reported_rows"),
            "service": service,
            "fields": field_rows(service, bronze, mapped_fields(sid, src), proposed_ontology_fields(sid), proposed_attribute_fields(block)),
            "attributes": preview(con, sid, block, n) if block else {},
        }
    return {"schema": 1, "attribute_terms": [t["term"] for t in vocab.get("terms", [])], "sources": out_sources, "related": related}


def _pct(x: float | None) -> str:
    return "" if x is None else (f"{100 * x:.1f}%" if x < 0.9995 or x == 1 else "99.9%")


def _num(x: object) -> str:
    if x is None:
        return ""
    if isinstance(x, float):
        return f"{x:,.1f}" if abs(x) < 1e6 else f"{x:,.0f}"
    return f"{x:,}" if isinstance(x, int) else str(x)


def render(doc: dict) -> str:
    S = doc["sources"]
    L = ["# Source attributes", "",
         "**Generated** by `scripts/source_attributes.py` from the catalogue, the mappings, the committed bronze and each "
         "service's own description. Do not edit by hand: run `uv run python scripts/source_attributes.py` (add `--refresh` "
         "to re-read the services). The capture list that uses it is [SPEC-ATTRIBUTES.md](SPEC-ATTRIBUTES.md) (values stored per [SPEC-UOD.md](SPEC-UOD.md)); the machine-readable "
         "copy is [source-attributes.json](source-attributes.json).", "",
         "Field status: **mapped** (read by the committed mapping), **proposed** (read by a proposed block: A1.4 ontology or "
         "SPEC-ATTRIBUTES), **bronze only** (kept, used by nothing), **not fetched** (the service describes it, bronze lacks it). "
         "Coverage is the share of bronze rows with a non-blank value; for numbers it counts sentinels such as -999 and 0 as "
         "values, so read the range columns too.", ""]
    # attribute coverage by provenance (SPEC-UOD 4.1), from the proposed rules
    terms = doc.get("attribute_terms") or sorted({a for s in S.values() for a in s["attributes"]})
    rows = [(t, sid, S[sid]["attributes"][t]) for t in terms for sid in S if t in S[sid]["attributes"]]
    if rows:
        L += ["## Coverage of the proposed attributes, by provenance", "",
              "Records of each source (distinct native ids; **unknown** is the remainder of its bronze rows): **source** (a typed field says so), **derived** (a versioned rule over text computed it), "
              "**inferred** (a model proposed it: none yet, D53), **unknown** (nothing says). Provenance as SPEC-UOD section 4.1 defines it.", "",
              "| Attribute | Source | Fields | Step | source | derived | inferred | unknown | Share known |", "|---|---|---|---|---:|---:|---:|---:|---:|"]
        for t, sid, a in rows:
            p = a["provenance"]
            L.append(f"| {t} | `{sid}` | {', '.join('`' + x + '`' for x in a['fields'])} | {', '.join(a['steps'])} | {p['source']:,} | {p['derived']:,} | {p['inferred']:,} | {p['unknown']:,} | {_pct(a['share'])} |")
        L.append("")
    # source summary
    L += ["## Sources", "", "Fields per source: **upstream** (the service describes them), **captured** (in bronze), then of those: **mapped**, "
          "**proposed**, **captured, unused** (bronze only) and **dropped** (upstream but not in bronze).", "",
          "| Source | Entity | Licence | Bronze rows | Service count | Service | Upstream / captured | mapped | proposed | captured, unused | dropped |",
          "|---|---|---|---:|---:|---|---|---:|---:|---:|---:|"]
    for sid, s in S.items():
        f = s["fields"]
        cnt = {k: sum(1 for r in f if r["status"] == k) for k in ("mapped", "proposed", "bronze only", "not fetched")}
        svc = s["service"]
        L.append(f"| `{sid}` | {s['entity']} | {s['licence']} ({s['licence_evidence']}) | {s['rows_bronze']:,} | {_num(svc.get('reported_rows'))} | {svc.get('state')} | "
                 f"{sum(r['in_service'] for r in f)} / {sum(r['in_bronze'] for r in f)} | {cnt['mapped']} | {cnt['proposed']} | {cnt['bronze only']} | {cnt['not fetched']} |")
    L.append("")
    # per source
    for sid, s in S.items():
        svc = s["service"]
        L += [f"## `{sid}`", "", f"{s['title']}. {s['publisher']}. Licence {s['licence']} ({s['licence_evidence']}; redistribute {s['redistribute']}).", "",
              f"- Endpoint: `{s['url']}` ({s['kind']}); native id `{s['native_id']}`.",
              f"- Rows: bronze {s['rows_bronze']:,}; manifest {_num(s['rows_manifest'])}"
              + (f"; fetched {_num(s['fetched_rows'])} of reported {_num(s['reported_rows_manifest'])}" if s.get("reported_rows_manifest") is not None else "")
              + (f"; service count {_num(svc.get('reported_rows'))} on {svc.get('checked')}" if svc.get("reported_rows") is not None else "") + ".",
              f"- Service description: {svc.get('state')}" + (f" ({svc['pages']})" if svc.get("pages") else "") + (f". {svc['note']}" if svc.get("note") else "") + "."]
        if svc.get("relationships"):
            L.append("- Related tables declared by the service: " + ", ".join(f"{r['name']} (table {r['related_table_id']}, key {r['key']})" for r in svc["relationships"]) + ".")
        if svc.get("zip_members"):
            L.append("- Download contains: " + ", ".join(f"`{m}`" for m in svc["zip_members"]) + ".")
        if svc.get("state") == "in progress" and svc.get("tried"):
            L.append("- Tried: " + "; ".join(f"`{t['url']}` -> {t.get('status', t.get('error'))}" for t in svc["tried"]) + ".")
        if s["attributes"]:
            L += ["", "Proposed attributes on the committed bronze:", "", "| Attribute | Fields | Step | Sites | Share | Facts | Median | p90 | Max |", "|---|---|---|---:|---:|---:|---:|---:|---:|"]
            for t, a in s["attributes"].items():
                L.append(f"| {t} | {', '.join('`' + x + '`' for x in a['fields'])} | {', '.join(a['steps'])} | {a['sites']:,} | {_pct(a['share'])} | {a['facts']:,} | {_num(a.get('median'))} | {_num(a.get('p90'))} | {_num(a.get('max'))} |")
        L += ["", "| Field | Category | Type | Coverage | Distinct | Range | Status | Mapped to / proposed |", "|---|---|---|---:|---:|---|---|---|"]
        for r in s["fields"]:
            rng = ""
            if r.get("min") is not None:
                rng = f"{_num(r['min'])} to {_num(r['max'])}"
                if r.get("n_minus999"):
                    rng += f"; -999 x{r['n_minus999']:,}"
            where = ", ".join([*r["mapped_to"], *r["proposed"]])
            typ = r.get("type") or r.get("service_type") or ""
            L.append(f"| `{r['field']}` | {r['category']} | {typ} | {_pct(r.get('coverage')) if r['in_bronze'] else ''} | {_num(r.get('distinct'))} | {rng} | {r['status']} | {where} |")
        L.append("")
    if doc.get("related"):
        L += ["## Published but not fetched: related tables and layers (survey of 2026-12-13, from attributes-proposed/related.yaml)", "",
              "| Publisher | Table or layer | Endpoint | Rows | Pages | Joins to | Attributes | Licence | State |", "|---|---|---|---:|---|---|---|---|---|"]
        for t in doc["related"]:
            L.append(f"| {t.get('publisher', '')} | {t.get('name', '')} | `{t.get('endpoint', '')}` | {_num(t.get('rows'))} | {t.get('pages', '')} | {t.get('joins', '')} | {t.get('attributes', '')} | {t.get('licence', '')} | {t.get('state', '')} |")
        L.append("")
    return "\n".join(L).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--refresh", nargs="*", metavar="SOURCE", help="re-read service descriptions (all, or the named sources)")
    ap.add_argument("--check", action="store_true", help="exit 1 if the generated files differ from the committed ones")
    a = ap.parse_args(argv)
    doc = build(set(a.refresh) if a.refresh is not None else None)
    js = json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n"
    md = render(doc)
    if a.check:
        same = OUT_JSON.exists() and OUT_MD.exists() and OUT_JSON.read_text() == js and OUT_MD.read_text() == md
        print("source attributes current" if same else "source attributes out of date: run scripts/source_attributes.py")
        return 0 if same else 1
    OUT_JSON.write_text(js)
    OUT_MD.write_text(md)
    S = doc["sources"]
    print(f"{len(S)} sources; fields: " + ", ".join(f"{k} {sum(1 for s in S.values() for r in s['fields'] if r['status'] == k)}" for k in ("mapped", "proposed", "bronze only", "not fetched")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
